from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
from typing import Any

from .errors import AgentError, ArtifactError, BudgetError, ModelError, SearchError
from langgraph.types import interrupt

from .prompts import (
    format_authors,
    is_cjk,
    outline_messages,
    query_expansion_messages,
    write_messages,
)
from .services.context import AgentContext
from .services.search import dedupe_papers, now_iso

logger = logging.getLogger(__name__)

CITATION_RE = re.compile(r"\[(\d+(?:\s*[,，]\s*\d+)*)\]")
REFERENCE_HEADING_RE = re.compile(
    r"(?im)^\s{0,3}#{1,3}\s*(?:参考文献|references|bibliography)\s*$"
)
TITLE_RE = re.compile(r"^\s*#\s+")
CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")
QUERY_TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9_-]{2,}|[\u4e00-\u9fff]{2,}")
FULLTEXT_SECTION_RE = re.compile(
    r"(?im)^\s*(?:\d+(?:\.\d+)*\.?[ \t]+)?"
    r"(abstract|introduction|background|related work|literature review|"
    r"methods?|methodology|materials and methods|data and methods|"
    r"results?|findings|discussion|limitations?|conclusions?|future work)\s*$"
)
QUERY_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "into", "over", "under",
    "about", "between", "through", "using", "based", "can", "how", "what", "which",
    "when", "where", "why", "are", "is", "was", "were", "has", "have", "had", "not",
    "their", "there", "these", "those", "its", "our", "you", "your", "than", "then",
    "also", "more", "most", "some", "such", "may", "might", "will", "would", "could",
    "should",
}

PROGRESS = {
    "query_expand_start": 4,
    "query_expand_end": 12,
    "search_start": 12,
    "search_end": 30,
    "rank_start": 30,
    "rank_end": 42,
    "fulltext_start": 43,
    "fulltext_end": 49,
    "extract_start": 50,
    "extract_end": 56,
    "retrieve_start": 56,
    "retrieve_end": 62,
    "outline_start": 63,
    "outline_end": 68,
    "outline_confirm": 69,
    "write_start": 70,
    "write_end": 90,
    "verify_start": 90,
    "verify_end": 96,
    "finalize_start": 96,
    "finalize_end": 98,
}

REFERENCE_COUNT_MIN = 2
REFERENCE_COUNT_MAX = 200


def _reference_limit(run: Any, settings: Any) -> int:
    """Return the effective paper/reference count for this run.

    The global AGENT_MAX_PAPERS value is the default. A task can override it
    with options.reference_count (or the max_references alias) for that run
    only; values are clamped to the same safe range accepted by the API.
    """
    options = getattr(run, "options", None) or {}
    raw = options.get("reference_count")
    if raw is None:
        raw = options.get("max_references")
    if raw is None:
        return max(REFERENCE_COUNT_MIN, int(settings.agent_max_papers))
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return max(REFERENCE_COUNT_MIN, int(settings.agent_max_papers))
    return max(REFERENCE_COUNT_MIN, min(REFERENCE_COUNT_MAX, value))


def _start(run: Any, node: str, agent: str, task_status: str, progress: int, message: str) -> None:
    run.emit(
        event_type="node.started",
        node=node,
        agent=agent,
        status="running",
        data={
            "task_status": task_status,
            "progress": progress,
            "message": message,
        },
    )


def _complete(
    run: Any,
    node: str,
    agent: str,
    task_status: str,
    progress: int,
    message: str,
    **extra: Any,
) -> None:
    data = {
        "task_status": task_status,
        "progress": progress,
        "message": message,
    }
    data.update({key: value for key, value in extra.items() if value is not None})
    run.emit(
        event_type="node.completed",
        node=node,
        agent=agent,
        status="completed",
        data=data,
    )


def _merged_warnings(state: dict[str, Any], *messages: Any) -> list[str]:
    result = list(state.get("warnings") or [])
    for message in messages:
        if not message:
            continue
        if isinstance(message, (list, tuple, set)):
            candidates = message
        else:
            candidates = [message]
        for candidate in candidates:
            text = str(candidate).strip()
            if text and text not in result:
                result.append(text)
    return result


def _usage_total_tokens(model_usage: dict[str, Any] | None) -> int:
    total = 0
    for entry in (model_usage or {}).values():
        if not isinstance(entry, dict):
            continue
        usage = entry.get("usage") or {}
        if not isinstance(usage, dict):
            continue
        value = usage.get("total_tokens")
        if isinstance(value, (int, float)):
            total += int(value)
            continue
        prompt = usage.get("prompt_tokens")
        completion = usage.get("completion_tokens")
        total += int(prompt) if isinstance(prompt, (int, float)) else 0
        total += int(completion) if isinstance(completion, (int, float)) else 0
    return total


def _merge_usage_numbers(target: dict[str, Any], source: dict[str, Any] | None) -> None:
    if not isinstance(source, dict):
        return
    for key, value in source.items():
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            target[key] = int(target.get(key, 0)) + int(value)
        elif key not in target:
            target[key] = value


def _record_model_usage(
    model_usage: dict[str, Any],
    key: str,
    node: str,
    kind: str,
    model: str | None,
    usage: dict[str, Any] | None,
) -> None:
    entry = model_usage.get(key)
    if not isinstance(entry, dict):
        entry = {"node": node, "kind": kind, "model": model, "usage": {}}
        model_usage[key] = entry
    target = entry.get("usage")
    if not isinstance(target, dict):
        target = {}
        entry["usage"] = target
    if model:
        entry["model"] = model
    _merge_usage_numbers(target, usage)


def _budget_summary(state: dict[str, Any], settings: Any) -> dict[str, Any]:
    limit = int(getattr(settings, "agent_token_budget", 0) or 0)
    total = _usage_total_tokens(state.get("model_usage") or {})
    return {
        "token_limit": limit,
        "total_tokens": total,
        "exceeded": limit > 0 and total > limit,
    }


def _enforce_token_budget(state: dict[str, Any], settings: Any) -> None:
    limit = int(getattr(settings, "agent_token_budget", 0) or 0)
    if limit <= 0:
        return
    total = _usage_total_tokens(state.get("model_usage") or {})
    if total >= limit:
        raise BudgetError(f"本任务已达到模型 token 预算（{total}/{limit}），无法继续生成")


def _load_json_value(text: str) -> Any:
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```[a-zA-Z0-9_-]*\s*", "", stripped)
        stripped = re.sub(r"\s*```$", "", stripped)
    try:
        return json.loads(stripped)
    except json.JSONDecodeError:
        pass
    candidates = [index for index, char in enumerate(stripped) if char in "[{"]
    decoder = json.JSONDecoder()
    for start in candidates:
        try:
            value, _ = decoder.raw_decode(stripped[start:])
            return value
        except json.JSONDecodeError:
            continue
    return None


def _parse_queries(text: str, limit: int) -> list[str]:
    value = _load_json_value(text)
    candidates: list[Any] = []
    if isinstance(value, dict) and isinstance(value.get("queries"), list):
        candidates = value["queries"]
    elif isinstance(value, list):
        candidates = value
    queries: list[str] = []
    for item in candidates:
        if not isinstance(item, str):
            continue
        cleaned = re.sub(r"\s+", " ", item).strip()
        if 2 <= len(cleaned) <= 250 and cleaned not in queries:
            queries.append(cleaned)
        if len(queries) >= limit:
            break
    return queries


def _fallback_queries(question: str, keywords: list[str], limit: int) -> list[str]:
    candidates = [question, *keywords]
    result: list[str] = []
    for candidate in candidates:
        cleaned = re.sub(r"\s+", " ", str(candidate)).strip()[:250]
        if cleaned and cleaned not in result:
            result.append(cleaned)
        if len(result) >= limit:
            break
    return result


def _paper_text_key(paper: dict[str, Any]) -> str:
    paper_id = paper.get("paper_id")
    if paper_id:
        return str(paper_id)
    return "index:" + str(paper.get("index") or "")


def _query_terms(question: str, keywords: list[str]) -> list[str]:
    text = (str(question or "") + " " + " ".join(str(item) for item in keywords)).lower()
    terms: list[str] = []
    for token in QUERY_TOKEN_RE.findall(text):
        if token in QUERY_STOPWORDS or token in terms:
            continue
        terms.append(token)
        if len(terms) >= 40:
            break
    return terms


def _split_fulltext_sections(text: str) -> list[tuple[str, str]]:
    sections: list[tuple[str, list[str]]] = [("fulltext", [])]
    for line in (text or "").splitlines():
        match = FULLTEXT_SECTION_RE.match(line)
        if match:
            name = re.sub(r"[^a-z]+", "_", match.group(1).lower()).strip("_")
            sections.append((f"fulltext:{name}", []))
            continue
        sections[-1][1].append(line)
    result: list[tuple[str, str]] = []
    for name, lines in sections:
        body = "\n".join(lines).strip()
        if body:
            result.append((name, body))
    return result or [("fulltext", text)]


def _select_fulltext_chunks(
    text: str,
    question: str,
    keywords: list[str],
    limit: int,
) -> list[tuple[int, str, str]]:
    sections = _split_fulltext_sections(text)
    # Keep the front-matter label for the opening text but expose meaningful
    # PDF section headings as structured evidence labels.
    chunks: list[tuple[int, str, str]] = []
    for section_name, section_text in sections:
        for chunk in _chunk_text(section_text, max_chars=1500):
            if len(chunks) >= 200:
                break
            chunks.append((len(chunks), section_name, chunk))
    if not chunks:
        return []
    terms = _query_terms(question, keywords)
    scored: list[tuple[int, int, str, str]] = []
    for index, section_name, chunk in chunks:
        lower = chunk.lower()
        score = sum(lower.count(term) for term in terms) if terms else 0
        scored.append((score, index, section_name, chunk))
    if any(score > 0 for score, _, _, _ in scored):
        selected = sorted(scored, key=lambda item: (-item[0], item[1]))[:limit]
    else:
        selected = sorted(scored, key=lambda item: item[1])[:limit]
    selected.sort(key=lambda item: item[1])
    return [(index, section_name, chunk) for _, index, section_name, chunk in selected]


def _chunk_text(text: str, max_chars: int = 1500) -> list[str]:
    text = re.sub(r"\s+", " ", text or "").strip()
    if not text:
        return []
    if len(text) <= max_chars:
        return [text]
    sentences = re.split(r"(?<=[。！？.!?])\s*", text)
    chunks: list[str] = []
    current: list[str] = []
    current_length = 0
    for sentence in sentences:
        if not sentence:
            continue
        if len(sentence) > max_chars:
            if current:
                chunks.append(" ".join(current).strip())
                current = []
                current_length = 0
            for start in range(0, len(sentence), max_chars):
                segment = sentence[start:start + max_chars].strip()
                if segment:
                    chunks.append(segment)
            continue
        addition = len(sentence) + (1 if current else 0)
        if current_length + addition > max_chars and current:
            chunks.append(" ".join(current).strip())
            current = [sentence]
            current_length = len(sentence)
        else:
            current.append(sentence)
            current_length += addition
    if current:
        chunks.append(" ".join(current).strip())
    return [chunk for chunk in chunks if chunk]


def _escape_markdown_text(value: Any) -> str:
    text = str(value or "")
    text = re.sub(r"([\\`*_{}\[\]()#+!<>|])", r"\\\1", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def _strip_outer_code_fence(text: str) -> str:
    stripped = text.strip()
    if not stripped.startswith("```"):
        return stripped
    lines = stripped.splitlines()
    if len(lines) >= 2 and lines[-1].strip() == "```":
        return "\n".join(lines[1:-1]).strip()
    return stripped


def _strip_generated_references(text: str) -> str:
    matches = list(REFERENCE_HEADING_RE.finditer(text))
    if not matches:
        return text.strip()
    return text[:matches[-1].start()].rstrip()


def _sanitize_citations(text: str, valid: set[int]) -> tuple[str, list[int]]:
    invalid: list[int] = []

    def replace(match: re.Match[str]) -> str:
        numbers = [
            int(part)
            for part in re.split(r"\s*[,，]\s*", match.group(1))
            if part.strip().isdigit()
        ]
        kept = []
        for number in numbers:
            if number in valid:
                if number not in kept:
                    kept.append(number)
            else:
                invalid.append(number)
        if not kept:
            return ""
        if len(kept) == 1:
            return f"[{kept[0]}]"
        return "[" + ", ".join(str(number) for number in kept) + "]"

    return CITATION_RE.sub(replace, text), invalid


def _cited_numbers(text: str, valid: set[int]) -> set[int]:
    cited: set[int] = set()
    for match in CITATION_RE.finditer(text):
        for part in re.split(r"\s*[,，]\s*", match.group(1)):
            if part.strip().isdigit():
                number = int(part)
                if number in valid:
                    cited.add(number)
    return cited


async def query_expand_node(state: dict[str, Any], run: Any, ctx: AgentContext) -> dict[str, Any]:
    settings = ctx.settings
    _start(run, "query_expand", "Planner", "PLANNING", PROGRESS["query_expand_start"], "生成检索策略")
    question = str(state.get("question") or "").strip()
    keywords = list(state.get("keywords") or [])
    warnings: list[str] = []
    queries: list[str] = []
    model_usage = dict(state.get("model_usage") or {})
    limit = settings.agent_max_queries
    _enforce_token_budget(state, settings)

    try:
        result = await ctx.model.chat(
            query_expansion_messages(question, keywords),
            model=settings.llm_reasoning_model or settings.llm_chat_model,
            max_tokens=320,
            temperature=0.1,
        )
        model_usage["query_expand"] = {"model": result.model, "usage": result.usage}
        queries = _parse_queries(result.content, limit)
    except AgentError as exc:
        logger.warning("Query expansion failed, using fallback: %s", exc.__class__.__name__)
        warnings.append("检索式规划模型不可用，已使用规则回退生成检索式")
    except Exception as exc:
        logger.warning("Query expansion failed unexpectedly: %s", exc.__class__.__name__)
        warnings.append("检索式规划模型不可用，已使用规则回退生成检索式")

    if not queries:
        queries = _fallback_queries(question, keywords, limit)
        if not warnings:
            warnings.append("模型未返回有效检索式，已使用规则回退生成检索式")
    queries = queries[:limit]
    if not queries:
        raise SearchError("无法生成检索式")

    _complete(
        run,
        "query_expand",
        "Planner",
        "PLANNING",
        PROGRESS["query_expand_end"],
        f"已生成 {len(queries)} 条检索式",
        queries=queries,
        warnings=warnings,
    )
    return {"queries": queries, "warnings": _merged_warnings(state, warnings), "model_usage": model_usage}


async def search_node(state: dict[str, Any], run: Any, ctx: AgentContext) -> dict[str, Any]:
    _start(run, "search", "Searcher", "SEARCHING", PROGRESS["search_start"], "检索 OpenAlex、arXiv 与 Crossref")
    queries = list(state.get("queries") or [])
    keywords = list(state.get("keywords") or [])
    reference_limit = _reference_limit(run, ctx.settings)
    papers, search_warnings = await ctx.search.search(
        queries,
        keywords,
        target_papers=reference_limit,
    )
    papers = papers[: max(30, reference_limit)]
    warnings = _merged_warnings(state, search_warnings)
    _complete(
        run,
        "search",
        "Searcher",
        "SEARCHING",
        PROGRESS["search_end"],
        f"检索到 {len(papers)} 篇候选论文",
        candidate_count=len(papers),
        warnings=search_warnings,
    )
    return {"papers": papers, "warnings": warnings}


async def dedupe_rank_node(state: dict[str, Any], run: Any, ctx: AgentContext) -> dict[str, Any]:
    settings = ctx.settings
    _start(run, "dedupe_rank", "Ranker", "SEARCHING", PROGRESS["rank_start"], "去重并按相关性排序")
    candidates = dedupe_papers(list(state.get("papers") or []))
    if not candidates:
        raise SearchError("没有可排序的论文")
    reference_limit = _reference_limit(run, settings)
    candidates = candidates[: max(16, reference_limit)]
    keywords = list(state.get("keywords") or [])
    rr_query = (str(state.get("question") or "") + " " + " ".join(keywords)).strip()[:500]
    documents = [
        f"{paper.get('title', '')}\n{str(paper.get('abstract') or '')[:1500]}"
        for paper in candidates
    ]
    warnings: list[str] = []
    selected: list[dict[str, Any]] = []
    scored: list[tuple[dict[str, Any], float]] = []
    model_usage = dict(state.get("model_usage") or {})
    try:
        rerank_result = await ctx.model.rerank_with_usage(
            rr_query,
            documents,
            top_n=reference_limit,
        )
        _record_model_usage(
            model_usage,
            "dedupe_rank.rerank",
            "dedupe_rank",
            "rerank",
            rerank_result.model,
            rerank_result.usage,
        )
        used_indexes: set[int] = set()
        for item in rerank_result.items:
            if item.index in used_indexes or item.index < 0 or item.index >= len(candidates):
                continue
            used_indexes.add(item.index)
            scored.append((candidates[item.index], item.score))
        selected = [paper for paper, _ in scored]
        if not selected:
            raise ModelError()
    except AgentError as exc:
        logger.warning("Rerank failed, falling back to retrieval order: %s", exc.__class__.__name__)
        warnings.append("Rerank 服务不可用，已按检索顺序选取文献")
        selected = candidates[:reference_limit]
        scored = [(paper, 0.0) for paper in selected]

    selected = selected[:reference_limit]
    if not selected:
        raise SearchError("没有筛选出可用文献")
    for index, (paper, score) in enumerate(scored[: len(selected)], start=1):
        paper["index"] = index
        paper["rank_score"] = score
    _complete(
        run,
        "dedupe_rank",
        "Ranker",
        "SEARCHING",
        PROGRESS["rank_end"],
        f"筛选出 {len(selected)} 篇重点文献",
        selected_count=len(selected),
        warnings=warnings,
    )
    return {
        "ranked_papers": selected,
        "warnings": _merged_warnings(state, warnings),
        "model_usage": model_usage,
    }


async def fetch_fulltext_node(state: dict[str, Any], run: Any, ctx: AgentContext) -> dict[str, Any]:
    settings = ctx.settings
    _start(
        run,
        "fetch_fulltext",
        "Reader",
        "READING",
        PROGRESS["fulltext_start"],
        "尝试抓取开放获取 PDF 全文",
    )
    papers = list(state.get("ranked_papers") or [])
    warnings: list[str] = []
    fulltexts: dict[str, str] = {}
    candidates: list[dict[str, Any]] = []
    seen_urls: set[str] = set()
    if settings.agent_max_fulltext_papers > 0:
        for paper in papers:
            pdf_url = str(paper.get("pdf_url") or "").strip()
            if not pdf_url or pdf_url in seen_urls:
                continue
            seen_urls.add(pdf_url)
            candidates.append(paper)
            if len(candidates) >= settings.agent_max_fulltext_papers:
                break
    if not candidates:
        warnings.append("候选文献没有可用的开放获取 PDF，继续使用摘要证据")
    else:
        semaphore = asyncio.Semaphore(2)

        async def fetch_one(paper: dict[str, Any]) -> tuple[dict[str, Any], str, str | None]:
            async with semaphore:
                try:
                    text = await ctx.pdf.fetch_text(
                str(paper.get("pdf_url")),
                user_id=run.user_id,
                task_id=run.task_id,
            )
                    return paper, text, None
                except Exception as exc:
                    logger.warning(
                        "Fulltext unavailable for paper index=%s: %s",
                        paper.get("index"),
                        exc.__class__.__name__,
                    )
                    return paper, "", exc.__class__.__name__

        results = await asyncio.gather(*(fetch_one(paper) for paper in candidates))
        failed = 0
        for paper, text, error in results:
            if error is None and text:
                fulltexts[_paper_text_key(paper)] = text
                paper["evidence_level"] = "fulltext"
                paper["fulltext_chars"] = len(text)
            else:
                failed += 1
        if failed:
            warnings.append(f"有 {failed} 篇开放获取 PDF 无法解析，已回退使用摘要证据")

    message = (
        f"已解析 {len(fulltexts)} 篇 PDF 全文"
        if fulltexts
        else "未获取到 PDF 全文，继续使用摘要证据"
    )
    _complete(
        run,
        "fetch_fulltext",
        "Reader",
        "READING",
        PROGRESS["fulltext_end"],
        message,
        fulltext_count=len(fulltexts),
        warnings=warnings,
    )
    return {
        "ranked_papers": papers,
        "fulltexts": fulltexts,
        "warnings": _merged_warnings(state, warnings),
    }


async def extract_notes_node(state: dict[str, Any], run: Any, ctx: AgentContext) -> dict[str, Any]:
    settings = ctx.settings
    _start(run, "extract_notes", "Reader", "READING", PROGRESS["extract_start"], "解析摘要/全文并切分证据片段")
    papers = list(state.get("ranked_papers") or [])
    fulltexts = dict(state.get("fulltexts") or {})
    question = str(state.get("question") or "")
    keywords = list(state.get("keywords") or [])
    notes: list[dict[str, Any]] = []
    fulltext_papers = 0
    for paper in papers:
        title = str(paper.get("title") or "").strip()
        abstract = str(paper.get("abstract") or "").strip()
        paper_id = str(paper.get("paper_id") or "")
        fulltext = fulltexts.get(_paper_text_key(paper))
        chunk_specs: list[tuple[int, str, str]] = []
        if fulltext:
            selected = _select_fulltext_chunks(
                fulltext,
                question,
                keywords,
                settings.agent_fulltext_chunks_per_paper,
            )
            if selected:
                chunk_specs = selected
                fulltext_papers += 1
        if not chunk_specs:
            body = f"{title}\n\n{abstract}".strip()
            chunk_specs = [
                (index, "abstract", chunk)
                for index, chunk in enumerate(
                    _chunk_text(body)[: settings.agent_max_chunks_per_paper]
                )
            ]
        for chunk_index, section, text in chunk_specs:
            chunk_id = "c_" + hashlib.sha1(
                f"{run.task_id}:{paper_id}:{section}:{chunk_index}:{text}".encode("utf-8")
            ).hexdigest()
            notes.append(
                {
                    "note_id": chunk_id,
                    "chunk_id": chunk_id,
                    "paper_id": paper_id,
                    "paper_index": int(paper.get("index") or 0),
                    "title": title,
                    "year": int(paper.get("year") or 0),
                    "doi": paper.get("doi"),
                    "source": paper.get("source"),
                    "url": paper.get("url"),
                    "section": section,
                    "chunk_index": chunk_index,
                    "text": text,
                }
            )
    if not notes:
        raise SearchError("没有可用的摘要或全文证据")
    _complete(
        run,
        "extract_notes",
        "Reader",
        "READING",
        PROGRESS["extract_end"],
        f"生成 {len(notes)} 个证据片段（{fulltext_papers} 篇使用 PDF 全文）",
        chunk_count=len(notes),
        fulltext_paper_count=fulltext_papers,
    )
    return {"notes": notes}


async def retrieve_evidence_node(state: dict[str, Any], run: Any, ctx: AgentContext) -> dict[str, Any]:
    settings = ctx.settings
    _start(run, "retrieve_evidence", "Retriever", "READING", PROGRESS["retrieve_start"], "Embedding 并召回证据片段")
    notes = list(state.get("notes") or [])
    warnings: list[str] = []
    evidence: list[dict[str, Any]] = []
    query_text = (
        str(state.get("question") or "") + " " + " ".join(state.get("keywords") or [])
    ).strip()[:500]
    model_usage = dict(state.get("model_usage") or {})

    try:
        embed_result = await ctx.model.embed_with_usage([note["text"] for note in notes])
        _record_model_usage(
            model_usage,
            "retrieve_evidence.embedding",
            "retrieve_evidence",
            "embedding",
            embed_result.model,
            embed_result.usage,
        )
        note_vectors = embed_result.vectors
        if len(note_vectors) != len(notes):
            raise ModelError()
        rows: list[dict[str, Any]] = []
        for note, vector in zip(notes, note_vectors):
            rows.append(
                {
                    "chunk_id": str(note["chunk_id"])[:64],
                    "embedding": vector,
                    "user_id": int(run.user_id),
                    "task_id": run.task_id,
                    "paper_id": str(note.get("paper_id") or "")[:128],
                    "paper_index": int(note.get("paper_index") or 0),
                    "title": str(note.get("title") or "")[:1024],
                    "section": str(note.get("section") or "abstract")[:64],
                    "chunk_index": int(note.get("chunk_index") or 0),
                    "year": int(note.get("year") or 0),
                    "doi": str(note.get("doi") or "")[:256],
                    "source": str(note.get("source") or "")[:32],
                    "text": str(note.get("text") or "")[:8192],
                }
            )
        await ctx.vectors.replace_task_chunks(run.user_id, run.task_id, rows)
        query_result = await ctx.model.embed_one_with_usage(query_text)
        _record_model_usage(
            model_usage,
            "retrieve_evidence.embedding",
            "retrieve_evidence",
            "embedding",
            query_result.model,
            query_result.usage,
        )
        query_vector = query_result.vectors[0]
        hits = await ctx.vectors.search(run.user_id, run.task_id, query_vector, limit=16)
        if hits:
            try:
                rerank_result = await ctx.model.rerank_with_usage(
                    query_text,
                    [hit["text"] for hit in hits],
                    top_n=8,
                )
                _record_model_usage(
                    model_usage,
                    "retrieve_evidence.rerank",
                    "retrieve_evidence",
                    "rerank",
                    rerank_result.model,
                    rerank_result.usage,
                )
                seen: set[int] = set()
                for item in rerank_result.items:
                    if item.index in seen or item.index < 0 or item.index >= len(hits):
                        continue
                    seen.add(item.index)
                    selected_hit = dict(hits[item.index])
                    selected_hit["score"] = item.score
                    evidence.append(selected_hit)
                if not evidence:
                    raise ModelError()
            except AgentError as exc:
                logger.warning("Evidence rerank failed, keeping vector order: %s", exc.__class__.__name__)
                warnings.append("证据片段 Rerank 不可用，已按向量相似度排序")
                evidence = hits[:8]
        else:
            warnings.append("向量检索未召回证据，已回退使用摘要片段")
            evidence = [
                {
                    "chunk_id": note.get("chunk_id"),
                    "paper_id": note.get("paper_id"),
                    "paper_index": note.get("paper_index"),
                    "chunk_index": note.get("chunk_index"),
                    "text": note.get("text"),
                    "score": 0.0,
                }
                for note in notes[:8]
            ]
    except AgentError as exc:
        logger.warning("Vector evidence retrieval unavailable: %s", exc.__class__.__name__)
        warnings.append("向量检索服务不可用，已回退使用摘要片段")
        evidence = [
            {
                "chunk_id": note.get("chunk_id"),
                "paper_id": note.get("paper_id"),
                "paper_index": note.get("paper_index"),
                "chunk_index": note.get("chunk_index"),
                "text": note.get("text"),
                "score": 0.0,
            }
            for note in notes[:8]
        ]

    _complete(
        run,
        "retrieve_evidence",
        "Retriever",
        "READING",
        PROGRESS["retrieve_end"],
        f"召回 {len(evidence)} 个证据片段",
        evidence_count=len(evidence),
        warnings=warnings,
    )
    return {
        "evidence": evidence,
        "warnings": _merged_warnings(state, warnings),
        "model_usage": model_usage,
    }


def _fallback_outline(question: str) -> str:
    chinese = is_cjk(question)
    if chinese:
        return (
            f"# {question.strip()[:120] or '文献综述'}\n\n"
            "## 1. 研究背景与核心问题\n"
            "- 说明研究问题的背景、范围与重要性\n"
            "- 界定核心概念、关键术语与主要研究目标\n\n"
            "## 2. 主要方法与研究路径\n"
            "- 归纳主要的检索、检索增强生成或证据综合方法\n"
            "- 比较不同方法的设计思路与适用场景\n\n"
            "## 3. 关键证据与主要发现\n"
            "- 总结现有研究中最有代表性的发现\n"
            "- 对照不同研究结论及其证据强度\n\n"
            "## 4. 争议、局限与证据质量\n"
            "- 讨论方法、数据与评价指标上的争议\n"
            "- 说明证据覆盖、可信度与适用范围的限制\n\n"
            "## 5. 研究空白与未来方向\n"
            "- 指出尚未充分回答的问题\n"
            "- 提出后续研究可验证的方向\n\n"
            "## 6. 结论\n"
            "- 概括主要结论\n"
            "- 说明对研究与实践的含义"
        )
    return (
        f"# {question.strip()[:160] or 'Literature Review'}\n\n"
        "## 1. Background and Research Question\n"
        "- Explain the background, scope, and significance of the question\n"
        "- Define key concepts, terminology, and objectives\n\n"
        "## 2. Main Approaches and Research Paths\n"
        "- Summarize the main retrieval, retrieval-augmented generation, or evidence synthesis approaches\n"
        "- Compare design choices and applicable settings\n\n"
        "## 3. Key Evidence and Findings\n"
        "- Synthesize the most representative findings\n"
        "- Contrast conclusions and the strength of supporting evidence\n\n"
        "## 4. Debates, Limitations, and Evidence Quality\n"
        "- Discuss debates about methods, data, and evaluation metrics\n"
        "- Explain limits of evidence coverage, credibility, and generalizability\n\n"
        "## 5. Research Gaps and Future Directions\n"
        "- Identify questions that remain insufficiently answered\n"
        "- Propose testable directions for future work\n\n"
        "## 6. Conclusion\n"
        "- Summarize the main conclusions\n"
        "- State implications for research and practice"
    )


def _ensure_outline_title(outline: str, question: str) -> str:
    if TITLE_RE.match(outline):
        return outline
    fallback_title = question.strip()[:160] or ("文献综述" if is_cjk(question) else "Literature Review")
    return f"# {fallback_title}\n\n{outline}"


async def outline_node(state: dict[str, Any], run: Any, ctx: AgentContext) -> dict[str, Any]:
    settings = ctx.settings
    _start(run, "outline", "Planner", "OUTLINING", PROGRESS["outline_start"], "生成可编辑的综述大纲")
    question = str(state.get("question") or "").strip()
    keywords = list(state.get("keywords") or [])
    papers = list(state.get("ranked_papers") or [])
    evidence = list(state.get("evidence") or [])
    warnings: list[str] = []
    model_usage = dict(state.get("model_usage") or {})
    outline = ""
    _enforce_token_budget(state, settings)
    try:
        result = await ctx.model.chat(
            outline_messages(question, keywords, papers, evidence),
            model=settings.llm_reasoning_model or settings.llm_chat_model,
            max_tokens=800,
            temperature=0.2,
            stream=True,
        )
        model_usage["outline"] = {"model": result.model, "usage": result.usage}
        outline = _strip_outer_code_fence(result.content).strip()
        if not outline:
            raise ModelError()
    except AgentError as exc:
        logger.warning("Outline generation failed, using fallback: %s", exc.__class__.__name__)
        warnings.append("大纲生成模型不可用，已使用标准大纲")
    except Exception as exc:
        logger.warning("Outline generation failed unexpectedly: %s", exc.__class__.__name__)
        warnings.append("大纲生成模型不可用，已使用标准大纲")

    if not outline:
        if not warnings:
            warnings.append("模型未返回有效大纲，已使用标准大纲")
        outline = _fallback_outline(question)
    outline = _ensure_outline_title(outline, question)[: settings.agent_outline_max_chars]

    _complete(
        run,
        "outline",
        "Planner",
        "OUTLINING",
        PROGRESS["outline_end"],
        "大纲已生成，等待确认",
        outline_chars=len(outline),
        warnings=warnings,
    )
    run.emit(
        event_type="outline.ready",
        node="outline",
        agent="Planner",
        status="awaiting_confirmation",
        data={
            "task_status": "OUTLINING",
            "progress": PROGRESS["outline_end"],
            "message": "大纲已生成，请在确认后继续撰写",
            "outline": outline,
        },
    )
    return {
        "outline": outline,
        "model_usage": model_usage,
        "warnings": _merged_warnings(state, warnings),
    }


async def confirm_outline_node(state: dict[str, Any], run: Any, ctx: AgentContext) -> dict[str, Any]:
    original = str(state.get("outline") or "")
    value = interrupt({"outline": original})
    if isinstance(value, dict):
        edited = value.get("outline")
    else:
        edited = value
    outline = str(edited).strip() if edited is not None else ""
    if not outline:
        outline = original.strip()
    if not outline:
        raise ModelError("大纲为空，无法继续撰写")
    outline = _ensure_outline_title(outline, str(state.get("question") or ""))
    outline = outline[: ctx.settings.agent_outline_max_chars]
    run.emit(
        event_type="outline.confirmed",
        node="outline",
        agent="Planner",
        status="completed",
        data={
            "task_status": "OUTLINING",
            "progress": PROGRESS["outline_confirm"],
            "message": "大纲已确认，继续撰写",
        },
    )
    return {"outline": outline}


async def write_node(state: dict[str, Any], run: Any, ctx: AgentContext) -> dict[str, Any]:
    settings = ctx.settings
    _start(run, "write", "Writer", "WRITING", PROGRESS["write_start"], "基于证据撰写文献综述")
    papers = list(state.get("ranked_papers") or [])
    evidence = list(state.get("evidence") or [])
    question = str(state.get("question") or "").strip()
    keywords = list(state.get("keywords") or [])
    outline = str(state.get("outline") or "")
    warnings: list[str] = []
    model_usage = dict(state.get("model_usage") or {})
    _enforce_token_budget(state, settings)

    result = await ctx.model.chat(
        write_messages(question, keywords, papers, evidence, outline=outline),
        model=settings.llm_chat_model,
        max_tokens=4000,
        temperature=0.25,
        stream=True,
    )
    content = _strip_outer_code_fence(result.content)
    if not content:
        raise ModelError()
    model_usage["write"] = {"model": result.model, "usage": result.usage}
    if result.finish_reason == "length":
        warnings.append("模型输出达到最大长度，综述可能被截断")
    _complete(
        run,
        "write",
        "Writer",
        "WRITING",
        PROGRESS["write_end"],
        "综述初稿撰写完成",
        report_chars=len(content),
        warnings=warnings,
    )
    return {
        "report_body": content,
        "model_usage": model_usage,
        "warnings": _merged_warnings(state, warnings),
    }


async def verify_citations_node(state: dict[str, Any], run: Any, ctx: AgentContext) -> dict[str, Any]:
    _start(run, "verify_citations", "Verifier", "VERIFYING", PROGRESS["verify_start"], "回查引用编号并生成参考文献")
    papers = list(state.get("ranked_papers") or [])
    body = _strip_generated_references(str(state.get("report_body") or ""))
    valid = {int(paper.get("index") or 0) for paper in papers if paper.get("index")}
    body, invalid_numbers = _sanitize_citations(body, valid)
    cited = _cited_numbers(body, valid)
    chinese = is_cjk(str(state.get("question") or ""))
    if not TITLE_RE.match(body):
        title = "文献综述" if chinese else "Literature Review"
        body = f"# {title}\n\n{body}"

    citation_report: list[dict[str, Any]] = []
    for paper in papers:
        index = int(paper.get("index") or 0)
        if not index:
            continue
        doi = paper.get("doi")
        url = paper.get("url")
        arxiv_id = paper.get("arxiv_id")
        verified = bool(doi or url or arxiv_id)
        citation_report.append(
            {
                "index": index,
                "paper_id": paper.get("paper_id"),
                "title": paper.get("title"),
                "cited": index in cited,
                "verified": verified,
            }
        )

    references = _build_reference_list(papers, chinese)
    report_markdown = f"{body.rstrip()}\n\n{references}".strip() + "\n"
    warnings: list[str] = []
    if invalid_numbers:
        warnings.append(f"已移除 {len(set(invalid_numbers))} 处无效引用编号")
    if not cited:
        warnings.append("正文中没有检测到有效引用编号，请检查综述证据覆盖情况")

    _complete(
        run,
        "verify_citations",
        "Verifier",
        "VERIFYING",
        PROGRESS["verify_end"],
        f"引用核验完成：{len(cited)}/{len([paper for paper in papers if paper.get('index')])} 篇被引用",
        cited_count=len(cited),
        warnings=warnings,
    )
    return {
        "report_markdown": report_markdown,
        "citation_report": citation_report,
        "warnings": _merged_warnings(state, warnings),
    }


def _build_reference_list(papers: list[dict[str, Any]], chinese: bool) -> str:
    heading = "## 参考文献" if chinese else "## References"
    entries: list[str] = []
    for paper in sorted(papers, key=lambda item: int(item.get("index") or 0)):
        index = int(paper.get("index") or 0)
        if not index:
            continue
        authors = _escape_markdown_text(format_authors(paper.get("authors")))
        title = _escape_markdown_text(paper.get("title"))
        venue = _escape_markdown_text(paper.get("venue"))
        year = paper.get("year")
        doi = paper.get("doi")
        url = paper.get("url")
        link = f"https://doi.org/{doi}" if doi else (str(url) if url else "")
        if link:
            link = link.replace(" ", "").replace("<", "").replace(">", "")
        parts: list[str] = [f"[{index}] "]
        if authors:
            parts.append(authors + ". ")
        parts.append(title + ". ")
        if venue:
            parts.append(venue + ", ")
        if isinstance(year, int) and year > 0:
            parts.append(f"{year}. ")
        if link:
            parts.append(link)
        entries.append("".join(parts).strip())
    if not entries:
        return heading
    # A blank line between reference entries is required: GFM treats a single
    # newline as a soft break, so Pandoc would otherwise merge all references
    # into one paragraph in Markdown, DOCX, and PDF output.
    return heading + "\n\n" + "\n\n".join(entries)


async def finalize_node(state: dict[str, Any], run: Any, ctx: AgentContext) -> dict[str, Any]:
    _start(run, "finalize", "Finalizer", "VERIFYING", PROGRESS["finalize_start"], "保存综述与引用产物")
    papers = list(state.get("ranked_papers") or [])
    citation_report = list(state.get("citation_report") or [])
    citation_map = {int(item["index"]): item for item in citation_report if item.get("index")}
    evidence = list(state.get("evidence") or [])

    result_papers: list[dict[str, Any]] = []
    for paper in papers:
        index = int(paper.get("index") or 0)
        citation = citation_map.get(index, {})
        result_papers.append(
            {
                "index": index,
                "paper_id": paper.get("paper_id"),
                "title": paper.get("title"),
                "authors": paper.get("authors") or [],
                "year": paper.get("year") or 0,
                "venue": paper.get("venue") or "",
                "doi": paper.get("doi"),
                "arxiv_id": paper.get("arxiv_id"),
                "source": paper.get("source"),
                "sources": paper.get("sources") or [],
                "url": paper.get("url"),
                "pdf_url": paper.get("pdf_url"),
                "abstract": paper.get("abstract") or "",
                "evidence_level": paper.get("evidence_level") or "abstract",
                "fulltext_chars": paper.get("fulltext_chars"),
                "cited": bool(citation.get("cited")),
                "verified": bool(citation.get("verified")),
            }
        )

    budget = _budget_summary(state, ctx.settings)
    warnings = list(state.get("warnings") or [])
    if budget["exceeded"]:
        warnings.append(
            f"模型 token 用量超过预算（{budget['total_tokens']}/{budget['token_limit']}）"
        )

    result = {
        "schema_version": 1,
        "question": state.get("question"),
        "keywords": state.get("keywords") or [],
        "queries": state.get("queries") or [],
        "outline": state.get("outline") or "",
        "papers": result_papers,
        "citation_report": citation_report,
        "evidence": [
            {
                "paper_index": item.get("paper_index"),
                "chunk_index": item.get("chunk_index"),
                "chunk_id": item.get("chunk_id"),
                "section": item.get("section"),
                "score": item.get("score"),
                "text": item.get("text"),
            }
            for item in evidence
        ],
        "warnings": warnings,
        "model": {
            "chat": ctx.settings.llm_chat_model,
            "reasoning": ctx.settings.llm_reasoning_model,
            "embedding": ctx.settings.embedding_model,
            "embedding_dim": ctx.settings.embedding_dim,
            "rerank": ctx.settings.rerank_model,
            "graph_version": ctx.settings.graph_version,
            "prompt_version": ctx.settings.prompt_version,
        },
        "model_usage": state.get("model_usage") or {},
        "budget": budget,
        "generated_at": now_iso(),
    }
    report_markdown = str(state.get("report_markdown") or "")
    if not report_markdown.strip():
        raise ModelError("综述正文为空")

    prefix = f"users/{run.user_id}/tasks/{run.task_id}/"
    review_key = prefix + "review.md"
    result_key = prefix + "result.json"
    artifacts = [
        {
            "kind": "review_md",
            "object_key": review_key,
            "content_type": "text/markdown; charset=utf-8",
        },
        {
            "kind": "result_json",
            "object_key": result_key,
            "content_type": "application/json; charset=utf-8",
        },
    ]

    try:
        await ctx.artifacts.upload_text(review_key, report_markdown, artifacts[0]["content_type"])
        await ctx.artifacts.upload_text(
            result_key,
            json.dumps(result, ensure_ascii=False, indent=2),
            artifacts[1]["content_type"],
        )
    except ArtifactError:
        raise
    except Exception as exc:
        logger.warning("Artifact upload failed: %s", exc.__class__.__name__)
        raise ArtifactError() from exc

    for artifact in artifacts:
        run.emit(
            event_type="artifact.created",
            node="finalize",
            agent="Finalizer",
            status="completed",
            data={
                "task_status": "VERIFYING",
                "progress": 97,
                "message": f"已保存产物 {artifact['kind']}",
                "kind": artifact["kind"],
                "object_key": artifact["object_key"],
                "content_type": artifact["content_type"],
            },
        )
    _complete(
        run,
        "finalize",
        "Finalizer",
        "VERIFYING",
        PROGRESS["finalize_end"],
        "综述与引用产物已保存",
    )
    return {"artifacts": artifacts}
