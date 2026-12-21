from __future__ import annotations

import asyncio
import html
import logging
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime
from typing import Any
from urllib.parse import quote

import httpx

from ..config import Settings
from ..errors import SearchError

logger = logging.getLogger(__name__)

ATOM_NS = {
    "a": "http://www.w3.org/2005/Atom",
    "arxiv": "http://arxiv.org/schemas/atom",
}

TAG_RE = re.compile(r"<[^>]+>")
WHITESPACE_RE = re.compile(r"\s+")
VERSION_RE = re.compile(r"v\d+$")
_SOURCE_LOCKS: dict[str, asyncio.Lock] = {}
_SOURCE_LAST_REQUEST: dict[str, float] = {}


async def _throttle_source(source: str, min_interval: float) -> None:
    interval = max(0.0, float(min_interval or 0.0))
    if interval <= 0:
        return
    lock = _SOURCE_LOCKS.setdefault(source, asyncio.Lock())
    async with lock:
        now = time.monotonic()
        wait = interval - (now - _SOURCE_LAST_REQUEST.get(source, 0.0))
        if wait > 0:
            await asyncio.sleep(wait)
        _SOURCE_LAST_REQUEST[source] = time.monotonic()


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def clean_text(value: Any) -> str:
    if value is None:
        return ""
    text = str(value)
    text = html.unescape(TAG_RE.sub(" ", text))
    return WHITESPACE_RE.sub(" ", text).strip()


def normalize_doi(value: Any) -> str | None:
    if not value:
        return None
    text = str(value).strip()
    text = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", text, flags=re.IGNORECASE)
    text = text.strip().strip("/")
    return text.lower() or None


def normalize_arxiv_id(value: Any) -> str | None:
    if not value:
        return None
    text = str(value).strip()
    text = text.rsplit("/abs/", 1)[-1]
    text = text.rsplit("/pdf/", 1)[-1]
    text = text.removesuffix(".pdf")
    return VERSION_RE.sub("", text)


def reconstruct_abstract(inverted_index: Any) -> str:
    if not isinstance(inverted_index, dict):
        return ""
    positions: list[tuple[int, str]] = []
    for word, indexes in inverted_index.items():
        if not isinstance(indexes, list):
            continue
        for position in indexes:
            if isinstance(position, int):
                positions.append((position, str(word)))
    positions.sort(key=lambda item: item[0])
    return WHITESPACE_RE.sub(" ", " ".join(word for _, word in positions)).strip()


def paper_key(paper: dict[str, Any]) -> str:
    doi = normalize_doi(paper.get("doi"))
    if doi:
        return f"doi:{doi}"
    arxiv_id = normalize_arxiv_id(paper.get("arxiv_id"))
    if arxiv_id:
        return f"arxiv:{arxiv_id}"
    title = clean_text(paper.get("title", "")).lower()
    year = paper.get("year") or ""
    return f"title:{title}:{year}"


def dedupe_papers(papers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    for paper in papers:
        key = paper_key(paper)
        if not key or key == "title::":
            continue
        if key not in merged:
            merged[key] = paper
            continue
        existing = merged[key]
        if not existing.get("abstract") and paper.get("abstract"):
            existing["abstract"] = paper["abstract"]
        if not existing.get("pdf_url") and paper.get("pdf_url"):
            existing["pdf_url"] = paper["pdf_url"]
        sources = list(dict.fromkeys((existing.get("sources") or [existing.get("source")]) + (paper.get("sources") or [paper.get("source")])) )
        existing["sources"] = [source for source in sources if source]
    return list(merged.values())


def search_result_counts(target_papers: int | None) -> tuple[int, int, int]:
    """Per-query result budgets for OpenAlex, Crossref and arXiv.

    Small requests keep the original small budgets. Larger per-task reference
    targets fetch progressively more candidates; the caps keep the external
    API load bounded.
    """
    if target_papers is None or target_papers <= 16:
        return 4, 3, 3
    openalex = max(4, min(200, (target_papers + 1) // 2))
    crossref = max(3, min(100, (target_papers + 3) // 4))
    arxiv = max(3, min(100, (target_papers + 3) // 4))
    return openalex, crossref, arxiv


class SearchService:
    """Hard-coded academic source adapters returning a normalized paper structure."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.user_agent = "AI4Research/0.1 (academic literature research agent)"

    async def search(
        self,
        queries: list[str],
        keywords: list[str],
        target_papers: int | None = None,
    ) -> tuple[list[dict[str, Any]], list[str]]:
        max_queries = max(1, min(10, int(getattr(self.settings, "agent_max_queries", 6) or 6)))
        generated_queries: list[str] = []
        for query in queries:
            text = clean_text(query)[:250]
            if text and text not in generated_queries:
                generated_queries.append(text)
            if len(generated_queries) >= max_queries:
                break

        keyword_queries: list[str] = []
        for keyword in keywords:
            text = clean_text(keyword)[:250]
            if text and text not in keyword_queries:
                keyword_queries.append(text)
            if len(keyword_queries) >= 2:
                break

        clean_queries: list[str] = []
        for text in generated_queries + keyword_queries:
            if text and text not in clean_queries:
                clean_queries.append(text)
            if len(clean_queries) >= max_queries:
                break
        if not clean_queries:
            raise SearchError("没有可用的检索关键词")

        # arXiv's query grammar is fragile with boolean expressions produced by a model;
        # use concise keywords and generated queries, then sanitize.
        arxiv_queries = []
        for text in keyword_queries[:2] + generated_queries[:2]:
            cleaned = self._arxiv_query(text)
            if cleaned and cleaned not in arxiv_queries:
                arxiv_queries.append(cleaned)
        arxiv_limit = max(
            1, min(10, int(getattr(self.settings, "agent_arxiv_query_limit", 4) or 4))
        )
        arxiv_queries = arxiv_queries[:arxiv_limit]
        if not arxiv_queries:
            arxiv_queries = [self._arxiv_query(clean_queries[0])]
        openalex_limit = min(
            max_queries,
            max(
                1,
                min(
                    10,
                    int(
                        getattr(
                            self.settings,
                            "agent_openalex_query_limit",
                            3,
                        )
                        or 3
                    ),
                ),
            ),
        )
        crossref_limit = min(
            max_queries,
            max(
                1,
                min(
                    10,
                    int(
                        getattr(
                            self.settings,
                            "agent_crossref_query_limit",
                            6,
                        )
                        or 6
                    ),
                ),
            ),
        )

        warnings: list[str] = []
        failures: dict[str, int] = {}
        all_papers: list[dict[str, Any]] = []
        openalex_count, crossref_count, arxiv_count = search_result_counts(target_papers)
        timeout = httpx.Timeout(float(self.settings.search_timeout_seconds), connect=10.0)
        headers = {"User-Agent": self.user_agent}
        if self.settings.openalex_email:
            headers["User-Agent"] = f"{self.user_agent} (mailto:{self.settings.openalex_email})"

        semaphore = asyncio.Semaphore(4)

        async def guarded(label: str, query: str, coro: Any) -> tuple[str, str, Any]:
            async with semaphore:
                try:
                    return label, query, await coro
                except Exception as exc:  # Source-specific failure is degraded, not fatal.
                    logger.warning("Search source %s failed for one query: %s", label, exc.__class__.__name__)
                    return label, query, exc

        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True, headers=headers) as client:
            tasks = []
            for query in clean_queries[:openalex_limit]:
                tasks.append(
                    guarded("openalex", query, self._openalex(client, query, openalex_count))
                )
            for query in clean_queries[:crossref_limit]:
                tasks.append(
                    guarded("crossref", query, self._crossref(client, query, crossref_count))
                )
            for query in arxiv_queries:
                tasks.append(guarded("arxiv", query, self._arxiv(client, query, arxiv_count)))
            outcomes = await asyncio.gather(*tasks)

        for label, query, result in outcomes:
            if isinstance(result, Exception):
                failures[label] = failures.get(label, 0) + 1
                continue
            all_papers.extend(result)

        if failures.get("openalex"):
            warnings.append("OpenAlex 检索部分失败，已使用其余来源结果")
        if failures.get("arxiv"):
            warnings.append("arXiv 检索部分失败，已使用其余来源结果")
        if failures.get("crossref"):
            warnings.append("Crossref 检索失败（可能限流），已跳过该来源")

        unique = dedupe_papers(all_papers)
        if not unique:
            raise SearchError("未检索到相关论文，请尝试更具体的关键词或调整研究问题")
        if getattr(self.settings, "agent_citation_expansion_enabled", True):
            try:
                expanded, expansion_warnings = await self._semantic_scholar_expand(unique)
                if expanded:
                    unique = dedupe_papers(unique + expanded)
                warnings.extend(expansion_warnings)
            except Exception as exc:
                logger.warning(
                    "Citation expansion failed: %s", exc.__class__.__name__
                )
                warnings.append("引用图扩展不可用，已使用原始检索结果")
        return unique, warnings

    async def _semantic_scholar_expand(
        self, papers: list[dict[str, Any]]
    ) -> tuple[list[dict[str, Any]], list[str]]:
        seed_limit = max(
            1, int(getattr(self.settings, "agent_citation_seed_limit", 2) or 2)
        )
        per_seed = max(
            1,
            int(getattr(self.settings, "agent_citation_results_per_seed", 5) or 5),
        )
        seeds: list[str] = []
        for paper in sorted(
            papers,
            key=lambda item: int(item.get("citation_count") or 0),
            reverse=True,
        ):
            doi = normalize_doi(paper.get("doi"))
            arxiv_id = normalize_arxiv_id(paper.get("arxiv_id"))
            seed = f"DOI:{doi}" if doi else (f"ARXIV:{arxiv_id}" if arxiv_id else "")
            if seed and seed not in seeds:
                seeds.append(seed)
            if len(seeds) >= seed_limit:
                break
        if not seeds:
            return [], []

        timeout = httpx.Timeout(float(self.settings.search_timeout_seconds), connect=10.0)
        headers = {"User-Agent": self.user_agent}
        if self.settings.semantic_scholar_api_key:
            headers["x-api-key"] = self.settings.semantic_scholar_api_key
        fields = (
            "paperId,title,abstract,year,venue,authors,externalIds,"
            "openAccessPdf,citationCount"
        )
        semaphore = asyncio.Semaphore(2)
        warnings: list[str] = []

        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True, headers=headers) as client:
            async def fetch(seed: str, direction: str) -> list[dict[str, Any]]:
                async with semaphore:
                    await _throttle_source(
                        "semantic_scholar",
                        float(
                            getattr(
                                self.settings,
                                "agent_semantic_scholar_min_interval_seconds",
                                1.0,
                            )
                            or 0.0
                        ),
                    )
                    response = await self._get(
                        client,
                        "https://api.semanticscholar.org/graph/v1/paper/"
                        f"{quote(seed, safe='')}/{direction}",
                        {"fields": fields, "limit": per_seed},
                    )
                    body = response.json()
                papers: list[dict[str, Any]] = []
                for entry in body.get("data") or []:
                    if not isinstance(entry, dict):
                        continue
                    key = "citedPaper" if direction == "references" else "citingPaper"
                    normalized = self._semantic_scholar_paper(entry.get(key))
                    if normalized:
                        papers.append(normalized)
                return papers

            outcomes = await asyncio.gather(
                *(
                    fetch(seed, direction)
                    for seed in seeds
                    for direction in ("references", "citations")
                ),
                return_exceptions=True,
            )
        expanded: list[dict[str, Any]] = []
        failures = 0
        for outcome in outcomes:
            if isinstance(outcome, Exception):
                failures += 1
                continue
            expanded.extend(outcome)
        if failures:
            warnings.append("Semantic Scholar 引用图扩展部分失败，已使用其余结果")
        return expanded, warnings

    def _semantic_scholar_paper(self, item: Any) -> dict[str, Any] | None:
        if not isinstance(item, dict):
            return None
        title = clean_text(item.get("title"))
        if not title:
            return None
        external = item.get("externalIds") if isinstance(item.get("externalIds"), dict) else {}
        doi = normalize_doi(external.get("DOI"))
        arxiv_id = normalize_arxiv_id(external.get("ArXiv"))
        s2_id = clean_text(item.get("paperId"))
        if doi:
            paper_id = f"doi:{doi}"
        elif arxiv_id:
            paper_id = f"arxiv:{arxiv_id}"
        elif s2_id:
            paper_id = f"s2:{s2_id}"
        else:
            return None
        authors = [
            clean_text(author.get("name"))
            for author in (item.get("authors") or [])
            if isinstance(author, dict)
        ]
        authors = [author for author in authors if author][:20]
        year = item.get("year")
        if not isinstance(year, int):
            year = 0
        pdf = item.get("openAccessPdf") if isinstance(item.get("openAccessPdf"), dict) else {}
        pdf_url = clean_text(pdf.get("url"))
        url = (
            f"https://www.semanticscholar.org/paper/{s2_id}"
            if s2_id
            else (f"https://doi.org/{doi}" if doi else "")
        )
        return {
            "paper_id": paper_id,
            "title": title,
            "abstract": clean_text(item.get("abstract"))[:5000],
            "year": year,
            "venue": clean_text(item.get("venue")),
            "authors": authors,
            "doi": doi,
            "arxiv_id": arxiv_id,
            "source": "semantic_scholar",
            "source_id": s2_id,
            "sources": ["semantic_scholar"],
            "url": url,
            "pdf_url": pdf_url or None,
            "citation_count": int(item.get("citationCount") or 0),
            "fetched_at": now_iso(),
            "evidence_level": "abstract",
        }

    @staticmethod
    def _arxiv_query(query: str) -> str:
        cleaned = str(query or "")
        cleaned = re.sub(r'["\'()]', " ", cleaned)
        cleaned = re.sub(r"\b(?:AND|OR|NOT)\b", " ", cleaned, flags=re.IGNORECASE)
        cleaned = WHITESPACE_RE.sub(" ", cleaned).strip()
        return cleaned[:200]

    async def _get(self, client: httpx.AsyncClient, url: str, params: dict[str, Any] | None = None) -> httpx.Response:
        attempts = 5
        for attempt in range(attempts):
            response = await client.get(url, params=params)
            if response.status_code == 200:
                return response
            if response.status_code in {429, 500, 502, 503, 504} and attempt < attempts - 1:
                delay = 1.5 * (2 ** attempt)
                retry_after = response.headers.get("Retry-After")
                if retry_after:
                    try:
                        delay = max(delay, float(retry_after))
                    except ValueError:
                        pass
                await asyncio.sleep(min(delay, 20.0))
                continue
            raise SearchError(f"外部数据源返回 HTTP {response.status_code}")
        raise SearchError("外部数据源请求失败")

    async def _openalex(
        self,
        client: httpx.AsyncClient,
        query: str,
        per_page: int = 4,
    ) -> list[dict[str, Any]]:
        params: dict[str, Any] = {
            "search": query,
            "per-page": max(1, min(200, per_page)),
        }
        if self.settings.openalex_email:
            params["mailto"] = self.settings.openalex_email
        if getattr(self.settings, "openalex_api_key", ""):
            params["api_key"] = self.settings.openalex_api_key
        await _throttle_source(
            "openalex",
            float(
                getattr(self.settings, "agent_openalex_min_interval_seconds", 0.6)
                or 0.0
            ),
        )
        response = await self._get(client, "https://api.openalex.org/works", params)
        body = response.json()
        papers: list[dict[str, Any]] = []
        for item in body.get("results", []):
            if not isinstance(item, dict):
                continue
            title = clean_text(item.get("display_name"))
            if not title:
                continue
            doi = normalize_doi(item.get("doi"))
            openalex_url = item.get("id") or ""
            openalex_id = openalex_url.rsplit("/", 1)[-1] if openalex_url else None
            primary = item.get("primary_location") or {}
            source_info = primary.get("source") or {}
            venue = clean_text(source_info.get("display_name"))
            authors = [
                clean_text(author.get("author", {}).get("display_name"))
                for author in (item.get("authorships") or [])
                if isinstance(author, dict)
            ]
            authors = [author for author in authors if author][:20]
            open_access = item.get("open_access") or {}
            url = (
                clean_text(primary.get("landing_page_url"))
                or (f"https://doi.org/{doi}" if doi else "")
                or clean_text(openalex_url)
            )
            abstract = reconstruct_abstract(item.get("abstract_inverted_index"))
            year = item.get("publication_year")
            if not isinstance(year, int):
                year = 0
            papers.append(
                {
                    "paper_id": f"doi:{doi}" if doi else f"openalex:{openalex_id or ''}",
                    "title": title,
                    "abstract": abstract[:5000],
                    "year": year,
                    "venue": venue,
                    "authors": authors,
                    "doi": doi,
                    "arxiv_id": None,
                    "source": "openalex",
                    "source_id": openalex_id,
                    "sources": ["openalex"],
                    "url": url,
                    "pdf_url": primary.get("pdf_url") or open_access.get("oa_url"),
                    "citation_count": int(item.get("cited_by_count") or 0),
                    "fetched_at": now_iso(),
                    "evidence_level": "abstract",
                }
            )
        return papers

    async def _arxiv(
        self,
        client: httpx.AsyncClient,
        query: str,
        max_results: int = 3,
    ) -> list[dict[str, Any]]:
        safe_query = self._arxiv_query(query)
        if not safe_query:
            return []
        params = {
            "search_query": f'all:"{safe_query}"',
            "start": 0,
            "max_results": max(1, min(2000, max_results)),
            "sortBy": "relevance",
            "sortOrder": "descending",
        }
        await _throttle_source(
            "arxiv",
            float(
                getattr(self.settings, "agent_arxiv_min_interval_seconds", 0.5)
                or 0.0
            ),
        )
        response = await self._get(client, "https://export.arxiv.org/api/query", params)
        root = ET.fromstring(response.text)
        papers: list[dict[str, Any]] = []
        for entry in root.findall("a:entry", ATOM_NS):
            title = clean_text(entry.findtext("a:title", default="", namespaces=ATOM_NS))
            if not title:
                continue
            summary = clean_text(entry.findtext("a:summary", default="", namespaces=ATOM_NS))
            id_url = clean_text(entry.findtext("a:id", default="", namespaces=ATOM_NS))
            arxiv_id = normalize_arxiv_id(id_url)
            doi = normalize_doi(entry.findtext("arxiv:doi", default="", namespaces=ATOM_NS))
            authors = [
                clean_text(author.findtext("a:name", default="", namespaces=ATOM_NS))
                for author in entry.findall("a:author", ATOM_NS)
            ]
            authors = [author for author in authors if author][:20]
            published = clean_text(entry.findtext("a:published", default="", namespaces=ATOM_NS))
            year = int(published[:4]) if len(published) >= 4 and published[:4].isdigit() else 0
            journal_ref = clean_text(entry.findtext("arxiv:journal_ref", default="", namespaces=ATOM_NS))
            pdf_url = None
            for link in entry.findall("a:link", ATOM_NS):
                title_attr = link.attrib.get("title", "")
                if title_attr == "pdf":
                    pdf_url = link.attrib.get("href")
                    break
            papers.append(
                {
                    "paper_id": f"doi:{doi}" if doi else f"arxiv:{arxiv_id or ''}",
                    "title": title,
                    "abstract": summary[:5000],
                    "year": year,
                    "venue": journal_ref or "arXiv",
                    "authors": authors,
                    "doi": doi,
                    "arxiv_id": arxiv_id,
                    "source": "arxiv",
                    "source_id": arxiv_id,
                    "sources": ["arxiv"],
                    "url": id_url,
                    "pdf_url": pdf_url,
                    "fetched_at": now_iso(),
                    "evidence_level": "abstract",
                }
            )
        return papers

    async def _crossref(
        self,
        client: httpx.AsyncClient,
        query: str,
        rows: int = 3,
    ) -> list[dict[str, Any]]:
        params: dict[str, Any] = {"query": query, "rows": max(1, min(1000, rows))}
        if self.settings.crossref_mailto:
            params["mailto"] = self.settings.crossref_mailto
        await _throttle_source(
            "crossref",
            float(
                getattr(self.settings, "agent_crossref_min_interval_seconds", 0.4)
                or 0.0
            ),
        )
        response = await self._get(client, "https://api.crossref.org/works", params)
        body = response.json()
        message = body.get("message") or {}
        papers: list[dict[str, Any]] = []
        for item in message.get("items", []):
            if not isinstance(item, dict):
                continue
            titles = item.get("title") or []
            title = clean_text(titles[0] if titles else "")
            if not title:
                continue
            doi = normalize_doi(item.get("DOI"))
            authors: list[str] = []
            for author in item.get("author") or []:
                if not isinstance(author, dict):
                    continue
                name = " ".join(
                    part for part in (author.get("given"), author.get("family")) if part
                ).strip()
                if name:
                    authors.append(clean_text(name))
            issued = item.get("issued") or {}
            date_parts = issued.get("date-parts") or []
            year = 0
            if date_parts and isinstance(date_parts[0], list) and date_parts[0]:
                try:
                    year = int(date_parts[0][0])
                except (TypeError, ValueError):
                    year = 0
            container = item.get("container-title") or []
            venue = clean_text(container[0] if container else "")
            abstract = clean_text(item.get("abstract"))
            papers.append(
                {
                    "paper_id": f"doi:{doi}" if doi else "",
                    "title": title,
                    "abstract": abstract[:5000],
                    "year": year,
                    "venue": venue,
                    "authors": authors[:20],
                    "doi": doi,
                    "arxiv_id": None,
                    "source": "crossref",
                    "source_id": doi,
                    "sources": ["crossref"],
                    "url": clean_text(item.get("URL")) or (f"https://doi.org/{doi}" if doi else ""),
                    "pdf_url": None,
                    "citation_count": int(item.get("is-referenced-by-count") or 0),
                    "fetched_at": now_iso(),
                    "evidence_level": "abstract",
                }
            )
        return papers
