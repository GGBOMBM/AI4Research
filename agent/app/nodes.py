from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import math
import re
from typing import Any

from .errors import AgentError, ArtifactError, BudgetError, ModelError, SearchError
from langgraph.types import interrupt

from .prompts import (
    claim_repair_messages,
    claim_support_messages,
    critic_messages,
    critic_revision_messages,
    format_authors,
    is_cjk,
    outline_messages,
    outline_review_messages,
    outline_revision_messages,
    query_expansion_messages,
    section_write_messages,
    write_messages,
)
from .services.context import AgentContext
from .services.search import dedupe_papers, now_iso, paper_key

logger = logging.getLogger(__name__)

CITATION_RE = re.compile(r"\[(\d+(?:\s*[,，]\s*\d+)*)\]")
CLAIM_RISK_RE = re.compile(
    r"\b(?:always|never|first|only|best|prove|proves|significant|significantly|"
    r"increase|decrease|because|therefore|must|all|none|most)\b|"
    r"[0-9]+(?:\.[0-9]+)?%?|显著|证明|唯一|首次|必须|因此|所有|从不",
    re.IGNORECASE,
)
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
    "section_retrieve_start": 69,
    "section_retrieve_end": 70,
    "write_start": 70,
    "write_end": 90,
    "verify_start": 90,
    "verify_end": 96,
    "claim_repair_start": 95,
    "claim_repair_end": 96,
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
    _enforce_usage_budget(state.get("model_usage") or {}, settings)


def _enforce_usage_budget(model_usage: dict[str, Any], settings: Any) -> None:
    limit = int(getattr(settings, "agent_token_budget", 0) or 0)
    if limit <= 0:
        return
    total = _usage_total_tokens(model_usage)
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


def _text_word_count(text: str) -> int:
    words = len(re.findall(r"[A-Za-z0-9]+", text))
    cjk = len(re.findall(r"[\u4e00-\u9fff]", text))
    return words + cjk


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


def _renumber_citations(text: str, mapping: dict[int, int]) -> str:
    def replace(match: re.Match[str]) -> str:
        numbers: list[int] = []
        for part in re.split(r"\s*[,，]\s*", match.group(1)):
            if not part.strip().isdigit():
                continue
            mapped = mapping.get(int(part))
            if mapped is not None and mapped not in numbers:
                numbers.append(mapped)
        if not numbers:
            return ""
        if len(numbers) == 1:
            return f"[{numbers[0]}]"
        return "[" + ", ".join(str(number) for number in numbers) + "]"

    return CITATION_RE.sub(replace, text)


def _extract_claims(body: str, limit: int) -> list[dict[str, Any]]:
    claims: list[dict[str, Any]] = []
    for part in re.split(r"(?<=[。！？!?])|\n+|(?<=[.!?])\s+", body or ""):
        text = re.sub(r"^\s*[-*+]\s+", "", str(part or "")).strip()
        if not text or text.startswith("#"):
            continue
        numbers: list[int] = []
        for match in CITATION_RE.finditer(text):
            for token in re.split(r"\s*[,，]\s*", match.group(1)):
                if token.strip().isdigit():
                    number = int(token)
                    if number not in numbers:
                        numbers.append(number)
        if not numbers:
            continue
        claims.append(
            {
                "claim_id": f"c{len(claims) + 1}",
                "text": text[:2000],
                "citations": numbers,
            }
        )
        if len(claims) >= max(1, limit):
            break
    return claims


def _claim_sources(
    claim: dict[str, Any],
    papers_by_index: dict[int, dict[str, Any]],
    evidence_by_paper: dict[int, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    sources: list[dict[str, Any]] = []
    claim_terms = _query_terms(str(claim.get("text") or ""), [])
    cited = []
    for value in claim.get("citations") or []:
        number = int(value)
        if number not in cited:
            cited.append(number)
    # First give every cited paper at least one source so a multi-citation
    # claim is not marked unsupported merely because earlier papers filled
    # the context budget.
    for index in cited:
        paper = papers_by_index.get(index)
        if not paper:
            continue
        title = str(paper.get("title") or "")[:300]
        abstract = str(paper.get("abstract") or "").strip()
        if abstract:
            sources.append(
                {
                    "paper_index": index,
                    "evidence_id": f"abstract-{index}",
                    "title": title,
                    "text": abstract[:1200],
                }
            )
            continue
        chunks = evidence_by_paper.get(index) or []
        if chunks:
            item = chunks[0]
            sources.append(
                {
                    "paper_index": index,
                    "evidence_id": str(item.get("chunk_id") or f"evidence-{index}"),
                    "title": title,
                    "text": str(item.get("text") or "")[:1000],
                }
            )
    # Then add the most claim-relevant chunk(s) while keeping the context
    # bounded.
    for index in cited:
        if len(sources) >= 8:
            break
        paper = papers_by_index.get(index)
        if not paper:
            continue
        chunks = evidence_by_paper.get(index) or []
        if not chunks:
            continue
        selected_chunks = [note for _, _, note in _bm25_order(chunks, claim_terms, 2)]
        if not selected_chunks:
            selected_chunks = chunks[:2]
        title = str(paper.get("title") or "")[:300]
        for item in selected_chunks:
            if len(sources) >= 8:
                break
            sources.append(
                {
                    "paper_index": index,
                    "evidence_id": str(item.get("chunk_id") or f"evidence-{index}"),
                    "title": title,
                    "text": str(item.get("text") or "")[:1000],
                }
            )
    return sources[:8]


def _remove_unsupported_claim_text(
    body: str,
    claim_report: list[dict[str, Any]],
    limit: int,
) -> tuple[str, int, int]:
    attempted = 0
    removed = 0
    for item in claim_report:
        if item.get("supported") is not False:
            continue
        if attempted >= max(0, limit):
            break
        attempted += 1
        text = str(item.get("text") or "").strip()
        if not text or text not in body:
            continue
        body = body.replace(text, "", 1)
        removed += 1
    if removed:
        body = re.sub(r"[ \t]{2,}", " ", body)
        body = re.sub(r"\n{3,}", "\n\n", body).strip()
    return body, attempted, removed


async def _verify_claim_support(
    body: str,
    papers: list[dict[str, Any]],
    evidence: list[dict[str, Any]],
    ctx: AgentContext,
    model_usage: dict[str, Any],
    *,
    reviewer_mode: str = "auto",
) -> tuple[list[dict[str, Any]], list[str]]:
    settings = ctx.settings
    if not getattr(settings, "agent_claim_verification_enabled", True):
        return [], []
    limit = int(getattr(settings, "agent_claim_verification_max_claims", 30) or 30)
    claims = _extract_claims(body, limit)
    if not claims:
        return [], []

    papers_by_index = {
        int(paper.get("index")): paper
        for paper in papers
        if paper.get("index") is not None
    }
    evidence_by_paper: dict[int, list[dict[str, Any]]] = {}
    for item in evidence:
        index = int(item.get("paper_index") or 0)
        if index:
            evidence_by_paper.setdefault(index, []).append(item)

    payloads = {
        claim["claim_id"]: {
            **claim,
            "sources": _claim_sources(claim, papers_by_index, evidence_by_paper),
        }
        for claim in claims
    }

    def rule_supported(claim: dict[str, Any]) -> dict[str, Any] | None:
        if not getattr(settings, "agent_claim_prefilter_enabled", True):
            return None
        citations = claim.get("citations") or []
        if len(citations) > int(getattr(settings, "agent_claim_prefilter_max_citations", 1)):
            return None
        text = CITATION_RE.sub("", str(claim.get("text") or ""))
        if CLAIM_RISK_RE.search(text):
            return None
        sources = payloads[claim["claim_id"]].get("sources") or []
        source_text = " ".join(str(source.get("text") or "") for source in sources).lower()
        terms = _query_terms(text, [])
        overlap = (
            sum(1 for term in terms if term in source_text) / len(terms)
            if terms
            else 0.0
        )
        if overlap < float(getattr(settings, "agent_claim_prefilter_min_overlap", 0.5)):
            return None
        return {
            **claim,
            "supported": True,
            "confidence": float(
                getattr(settings, "agent_claim_prefilter_confidence", 0.75)
            ),
            "reason": f"规则预筛：关键词重合度 {overlap:.2f}",
            "used_evidence_ids": [
                str(source.get("evidence_id") or "") for source in sources
            ],
            "verified_by": "rule",
            "escalated": False,
        }

    warnings: list[str] = []
    token_limit = int(getattr(settings, "agent_token_budget", 0) or 0)
    escalation_confidence = float(
        getattr(settings, "agent_claim_escalation_confidence", 0.8) or 0.8
    )

    async def review_batch(
        batch: list[dict[str, Any]], tier: str
    ) -> list[dict[str, Any]]:
        payload = [payloads[claim["claim_id"]] for claim in batch]
        if tier == "fast":
            result = await ctx.model.fast_review_chat(
                claim_support_messages(payload),
                temperature=0.0,
            )
        else:
            result = await ctx.model.review_chat(
                claim_support_messages(payload),
                temperature=0.0,
            )
        _record_model_usage(
            model_usage,
            f"claim_verification.{tier}",
            "verify_citations",
            "chat",
            result.model,
            result.usage,
        )
        parsed = _load_json_value(result.content)
        items = parsed.get("results") if isinstance(parsed, dict) else parsed
        if not isinstance(items, list):
            raise ModelError()
        by_id = {
            str(item.get("claim_id")): item
            for item in items
            if isinstance(item, dict) and item.get("claim_id") is not None
        }
        batch_reports: list[dict[str, Any]] = []
        for claim in batch:
            item = by_id.get(claim["claim_id"], {})
            raw_supported = item.get("supported")
            supported = raw_supported if isinstance(raw_supported, bool) else None
            confidence = item.get("confidence")
            try:
                confidence = max(0.0, min(1.0, float(confidence)))
            except (TypeError, ValueError):
                confidence = None
            used = item.get("used_evidence_ids")
            batch_reports.append(
                {
                    **claim,
                    "supported": supported,
                    "confidence": confidence,
                    "reason": str(item.get("reason") or "")[:500],
                    "used_evidence_ids": [str(value) for value in used]
                    if isinstance(used, list)
                    else [],
                    "verified_by": tier,
                    "escalated": False,
                }
            )
        return batch_reports

    def unavailable(claim: dict[str, Any]) -> dict[str, Any]:
        return {
            **claim,
            "supported": None,
            "confidence": None,
            "reason": "verification unavailable",
            "used_evidence_ids": [],
            "verified_by": None,
            "escalated": False,
        }

    reports_by_id: dict[str, dict[str, Any]] = {}
    target_claims = claims
    if reviewer_mode != "reasoning":
        for claim in claims:
            rule_report = rule_supported(claim)
            if rule_report is not None:
                reports_by_id[claim["claim_id"]] = rule_report
        target_claims = [
            claim
            for claim in claims
            if claim["claim_id"] not in reports_by_id
        ]
    target_batches = [
        target_claims[start:start + 10]
        for start in range(0, len(target_claims), 10)
    ]
    fast_enabled = bool(getattr(settings, "agent_fast_reviewer_enabled", False))
    if reviewer_mode == "reasoning" or not fast_enabled:
        for batch in target_batches:
            if token_limit > 0 and _usage_total_tokens(model_usage) >= token_limit:
                warnings.append("模型 token 预算不足，已跳过剩余 claim-level 引用核验")
                break
            try:
                batch_reports = await review_batch(batch, "reasoning")
            except Exception as exc:
                logger.warning("Claim verification failed: %s", exc.__class__.__name__)
                warnings.append("claim-level 引用支撑核验不可用，已保留编号核验结果")
                batch_reports = [unavailable(claim) for claim in batch]
            for report in batch_reports:
                reports_by_id[report["claim_id"]] = report
    else:
        for batch in target_batches:
            if token_limit > 0 and _usage_total_tokens(model_usage) >= token_limit:
                warnings.append("模型 token 预算不足，已跳过剩余 claim-level 引用核验")
                break
            try:
                batch_reports = await review_batch(batch, "fast")
            except Exception as fast_exc:
                logger.warning(
                    "Fast claim verification failed: %s", fast_exc.__class__.__name__
                )
                warnings.append("快速 claim 核验不可用，已回退 reasoning Reviewer")
                try:
                    batch_reports = await review_batch(batch, "reasoning")
                except Exception as exc:
                    logger.warning(
                        "Claim verification fallback failed: %s", exc.__class__.__name__
                    )
                    batch_reports = [unavailable(claim) for claim in batch]
            for report in batch_reports:
                reports_by_id[report["claim_id"]] = report

        escalated = [
            claim
            for claim in target_claims
            if reports_by_id.get(claim["claim_id"], {}).get("verified_by") == "fast"
            and (
                reports_by_id[claim["claim_id"]].get("supported") is not True
                or reports_by_id[claim["claim_id"]].get("confidence") is None
                or reports_by_id[claim["claim_id"]].get("confidence") < escalation_confidence
            )
        ]
        for start in range(0, len(escalated), 10):
            batch = escalated[start:start + 10]
            if token_limit > 0 and _usage_total_tokens(model_usage) >= token_limit:
                warnings.append("模型 token 预算不足，已跳过剩余 claim reasoning 升级")
                break
            try:
                batch_reports = await review_batch(batch, "reasoning")
                for report in batch_reports:
                    report["escalated"] = True
                    reports_by_id[report["claim_id"]] = report
            except Exception as exc:
                logger.warning(
                    "Claim reasoning escalation failed: %s", exc.__class__.__name__
                )
                warnings.append("部分 claim 的 reasoning 复核不可用，已保留快速核验结果")

    reports = [
        reports_by_id.get(claim["claim_id"]) or unavailable(claim)
        for claim in claims
    ]
    unsupported = sum(1 for item in reports if item.get("supported") is False)
    missing = sum(1 for item in reports if item.get("supported") is None)
    if unsupported:
        warnings.append(f"发现 {unsupported} 条引用未得到来源支持")
    if missing:
        warnings.append(f"有 {missing} 条引用未完成语义支撑核验")
    return reports, warnings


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
            query_expansion_messages(question, keywords, limit=limit),
            model=settings.llm_reasoning_model or settings.llm_chat_model,
            max_tokens=600,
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


def _select_ranked_papers(
    scored: list[tuple[dict[str, Any], float]],
    limit: int,
    pdf_reserve_min: int,
) -> list[dict[str, Any]]:
    if limit <= 0 or not scored:
        return []
    chosen = list(scored[:limit])
    reserve_min = min(max(0, int(pdf_reserve_min or 0)), limit)
    if reserve_min <= 0:
        return [paper for paper, _ in chosen]
    pdf_count = sum(1 for paper, _ in chosen if paper.get("pdf_url"))
    if pdf_count >= reserve_min:
        return [paper for paper, _ in chosen]
    replaceable = [
        paper for paper, _ in reversed(chosen) if not paper.get("pdf_url")
    ]
    outside_pdf = [
        paper for paper, _ in scored[limit:] if paper.get("pdf_url")
    ]
    for extra in outside_pdf:
        if pdf_count >= reserve_min or not replaceable:
            break
        old = replaceable.pop(0)
        old_key = paper_key(old)
        chosen = [
            item for item in chosen if paper_key(item[0]) != old_key
        ]
        chosen.append((extra, 0.0))
        pdf_count += 1
    chosen_keys = {paper_key(paper) for paper, _ in chosen}
    return [paper for paper, _ in scored if paper_key(paper) in chosen_keys][:limit]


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
    pdf_reserve_min = int(getattr(settings, "agent_pdf_reserve_min", 2) or 0)
    extra_candidates = (
        int(getattr(settings, "agent_rerank_extra_candidates", 6) or 0)
        if pdf_reserve_min > 0
        else 0
    )
    rerank_top_n = min(len(candidates), reference_limit + extra_candidates)
    try:
        rerank_result = await ctx.model.rerank_with_usage(
            rr_query,
            documents,
            top_n=rerank_top_n,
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
        if not scored:
            raise ModelError()
    except AgentError as exc:
        logger.warning("Rerank failed, falling back to retrieval order: %s", exc.__class__.__name__)
        warnings.append("Rerank 服务不可用，已按检索顺序选取文献")
        scored = [(paper, 0.0) for paper in candidates[:reference_limit]]

    selected = _select_ranked_papers(scored, reference_limit, pdf_reserve_min)
    if not selected:
        raise SearchError("没有筛选出可用文献")
    selected = selected[:reference_limit]
    score_by_key = {paper_key(paper): score for paper, score in scored}
    for index, paper in enumerate(selected, start=1):
        paper["index"] = index
        paper["rank_score"] = score_by_key.get(paper_key(paper), 0.0)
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
        candidate_limit = max(
            settings.agent_max_fulltext_papers,
            int(getattr(settings, "agent_fulltext_candidate_papers", 4) or 4),
        )
        for paper in papers:
            pdf_url = str(paper.get("pdf_url") or "").strip()
            if not pdf_url or pdf_url in seen_urls:
                continue
            seen_urls.add(pdf_url)
            candidates.append(paper)
            if len(candidates) >= candidate_limit:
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
        successful = 0
        for paper, text, error in results:
            if error is None and text:
                if successful >= settings.agent_max_fulltext_papers:
                    continue
                successful += 1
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


def _note_hit(note: dict[str, Any]) -> dict[str, Any]:
    return {
        "chunk_id": note.get("chunk_id"),
        "paper_id": note.get("paper_id"),
        "paper_index": note.get("paper_index"),
        "title": note.get("title") or "",
        "section": note.get("section") or "abstract",
        "chunk_index": note.get("chunk_index"),
        "year": note.get("year") or 0,
        "doi": note.get("doi"),
        "source": note.get("source"),
        "text": note.get("text") or "",
        "score": 0.0,
    }


def _bm25_order(
    notes: list[dict[str, Any]],
    terms: list[str],
    limit: int,
) -> list[tuple[float, int, dict[str, Any]]]:
    if not notes or not terms:
        return []
    term_set = set(terms)
    documents: list[list[str]] = []
    document_frequency: dict[str, int] = {}
    for note in notes:
        tokens = QUERY_TOKEN_RE.findall(str(note.get("text") or "").lower())
        documents.append(tokens)
        for token in set(tokens):
            if token in term_set:
                document_frequency[token] = document_frequency.get(token, 0) + 1
    total = len(documents)
    average_length = sum(len(tokens) for tokens in documents) / max(1, total) or 1.0
    ranked: list[tuple[float, int, dict[str, Any]]] = []
    for index, note in enumerate(notes):
        tokens = documents[index]
        counts: dict[str, int] = {}
        for token in tokens:
            if token in term_set:
                counts[token] = counts.get(token, 0) + 1
        if not counts:
            continue
        score = 0.0
        for term, frequency in counts.items():
            df = document_frequency.get(term, 0)
            idf = math.log(1 + (total - df + 0.5) / (df + 0.5))
            denominator = frequency + 1.5 * (
                1 - 0.75 + 0.75 * len(tokens) / average_length
            )
            score += idf * (frequency * 2.5 / denominator)
        ranked.append((score, index, note))
    ranked.sort(key=lambda item: (-item[0], item[1]))
    return ranked[:limit]


def _cosine_similarity(left: list[float], right: list[float]) -> float:
    if not left or not right or len(left) != len(right):
        return 0.0
    dot = sum(a * b for a, b in zip(left, right))
    left_norm = math.sqrt(sum(value * value for value in left))
    right_norm = math.sqrt(sum(value * value for value in right))
    if left_norm == 0 or right_norm == 0:
        return 0.0
    return dot / (left_norm * right_norm)


def _mmr_select(
    items: list[dict[str, Any]],
    vectors: dict[str, list[float]],
    limit: int,
    diversity: float,
) -> list[dict[str, Any]]:
    if not items:
        return []
    limit = max(1, min(limit, len(items)))
    scores = [float(item.get("score") or 0.0) for item in items]
    low, high = min(scores), max(scores)
    relevance = [
        (score - low) / (high - low) if high > low else 1.0
        for score in scores
    ]
    selected: list[int] = [max(range(len(items)), key=lambda index: relevance[index])]
    remaining = [index for index in range(len(items)) if index not in selected]
    while remaining and len(selected) < limit:
        best_index = remaining[0]
        best_score = -1e9
        for index in remaining:
            item_vector = vectors.get(str(items[index].get("chunk_id") or ""), [])
            similarity = max(
                (
                    _cosine_similarity(
                        item_vector,
                        vectors.get(str(items[other].get("chunk_id") or ""), []),
                    )
                    for other in selected
                ),
                default=0.0,
            )
            score = diversity * relevance[index] - (1 - diversity) * similarity
            if score > best_score:
                best_score = score
                best_index = index
        selected.append(best_index)
        remaining.remove(best_index)
    return [items[index] for index in selected]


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
        query_texts = [query_text]
        query_limit = int(
            getattr(settings, "agent_evidence_query_limit", 7) or 7
        )
        for item in state.get("queries") or []:
            text = str(item or "").strip()[:500]
            if text and text not in query_texts:
                query_texts.append(text)
            if len(query_texts) >= query_limit:
                break
        query_result = await ctx.model.embed_with_usage(query_texts)
        _record_model_usage(
            model_usage,
            "retrieve_evidence.embedding",
            "retrieve_evidence",
            "embedding",
            query_result.model,
            query_result.usage,
        )
        if len(query_result.vectors) != len(query_texts):
            raise ModelError()
        note_vectors_by_chunk = {
            str(note.get("chunk_id")): vector
            for note, vector in zip(notes, note_vectors)
        }
        dense_lists: list[list[dict[str, Any]]] = []
        for query_vector in query_result.vectors:
            try:
                dense_lists.append(
                    await ctx.vectors.search(
                        run.user_id,
                        run.task_id,
                        query_vector,
                        limit=settings.agent_evidence_candidates,
                    )
                )
            except AgentError as exc:
                logger.warning("Vector query search failed: %s", exc.__class__.__name__)
                warnings.append("部分查询的向量检索失败，已使用其余结果")
        lexical = _bm25_order(
            notes,
            _query_terms(" ".join(query_texts), []),
            settings.agent_evidence_candidates,
        )
        fused_scores: dict[str, float] = {}
        hit_map: dict[str, dict[str, Any]] = {}

        def add_ranked(ranked_hits: list[dict[str, Any]]) -> None:
            for rank, hit in enumerate(ranked_hits, start=1):
                chunk_id = str(hit.get("chunk_id") or "")
                if not chunk_id:
                    continue
                fused_scores[chunk_id] = fused_scores.get(chunk_id, 0.0) + 1.0 / (60 + rank)
                hit_map.setdefault(chunk_id, hit)

        for ranked_hits in dense_lists:
            add_ranked(ranked_hits)
        for _, _, note in lexical:
            add_ranked([_note_hit(note)])
        combined: list[dict[str, Any]] = []
        for chunk_id, score in sorted(
            fused_scores.items(), key=lambda item: -item[1]
        )[: settings.agent_evidence_candidates]:
            item = hit_map.get(chunk_id)
            if item is not None:
                combined.append({**item, "score": score})

        if combined:
            try:
                rerank_result = await ctx.model.rerank_with_usage(
                    query_text,
                    [hit["text"] for hit in combined],
                    top_n=min(settings.agent_evidence_rerank_top_n, len(combined)),
                )
                _record_model_usage(
                    model_usage,
                    "retrieve_evidence.rerank",
                    "retrieve_evidence",
                    "rerank",
                    rerank_result.model,
                    rerank_result.usage,
                )
                reranked: list[dict[str, Any]] = []
                seen: set[int] = set()
                for item in rerank_result.items:
                    if item.index in seen or item.index < 0 or item.index >= len(combined):
                        continue
                    seen.add(item.index)
                    selected_hit = dict(combined[item.index])
                    selected_hit["score"] = item.score
                    reranked.append(selected_hit)
                if not reranked:
                    raise ModelError()
                evidence = _mmr_select(
                    reranked,
                    note_vectors_by_chunk,
                    settings.agent_evidence_top_k,
                    settings.agent_evidence_mmr_lambda,
                )
            except AgentError as exc:
                logger.warning(
                    "Evidence rerank failed, keeping fused order: %s", exc.__class__.__name__
                )
                warnings.append("证据片段 Rerank 不可用，已按多查询融合结果排序")
                evidence = _mmr_select(
                    combined[: settings.agent_evidence_rerank_top_n],
                    note_vectors_by_chunk,
                    settings.agent_evidence_top_k,
                    settings.agent_evidence_mmr_lambda,
                )
        else:
            warnings.append("向量检索未召回证据，已回退使用摘要片段")
            evidence = [_note_hit(note) for note in notes[: settings.agent_evidence_top_k]]
    except AgentError as exc:
        logger.warning("Vector evidence retrieval unavailable: %s", exc.__class__.__name__)
        warnings.append("向量检索服务不可用，已回退使用摘要片段")
        evidence = [_note_hit(note) for note in notes[: settings.agent_evidence_top_k]]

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


async def retrieve_section_evidence_node(
    state: dict[str, Any], run: Any, ctx: AgentContext
) -> dict[str, Any]:
    settings = ctx.settings
    _start(
        run,
        "retrieve_section_evidence",
        "Retriever",
        "READING",
        PROGRESS["section_retrieve_start"],
        "按章节检索证据",
    )
    outline = str(state.get("outline") or "")
    notes = list(state.get("notes") or [])
    warnings: list[str] = []
    model_usage = dict(state.get("model_usage") or {})
    section_evidence: dict[str, list[dict[str, Any]]] = {}

    if (
        getattr(settings, "agent_section_retrieval_enabled", True)
        and notes
        and outline
    ):
        _, sections = _parse_outline_sections(outline)
        max_sections = max(
            2, int(getattr(settings, "agent_max_write_sections", 8) or 8)
        )
        max_sections = min(max_sections, 10)
        if 2 <= len(sections) <= max_sections:
            query_items: list[tuple[str, str]] = []
            for section in sections:
                heading = str(section.get("heading") or "").strip()
                if not heading:
                    continue
                text = " ".join(
                    [heading, *[str(item) for item in section.get("bullets") or []]]
                ).strip()[:600]
                if text:
                    query_items.append((heading, text))
            if query_items:
                try:
                    embed_result = await ctx.model.embed_with_usage(
                        [text for _, text in query_items]
                    )
                    _record_model_usage(
                        model_usage,
                        "section_retrieve.embedding",
                        "retrieve_section_evidence",
                        "embedding",
                        embed_result.model,
                        embed_result.usage,
                    )
                    if len(embed_result.vectors) != len(query_items):
                        raise ModelError()
                    candidate_limit = int(
                        getattr(
                            settings,
                            "agent_section_retrieval_candidates",
                            12,
                        )
                        or 12
                    )
                    top_k = max(
                        2, int(getattr(settings, "agent_section_evidence", 8) or 8)
                    )
                    for (heading, query_text), vector in zip(
                        query_items, embed_result.vectors
                    ):
                        dense_hits: list[dict[str, Any]] = []
                        try:
                            dense_hits = await ctx.vectors.search(
                                run.user_id,
                                run.task_id,
                                vector,
                                limit=candidate_limit,
                            )
                        except AgentError as exc:
                            logger.warning(
                                "Section vector search failed: %s",
                                exc.__class__.__name__,
                            )
                        lexical = _bm25_order(
                            notes,
                            _query_terms(query_text, []),
                            candidate_limit,
                        )
                        fused_scores: dict[str, float] = {}
                        hit_map: dict[str, dict[str, Any]] = {}
                        for rank, hit in enumerate(dense_hits, start=1):
                            chunk_id = str(hit.get("chunk_id") or "")
                            if not chunk_id:
                                continue
                            fused_scores[chunk_id] = fused_scores.get(chunk_id, 0.0) + 1.0 / (60 + rank)
                            hit_map.setdefault(chunk_id, hit)
                        for rank, (_, _, note) in enumerate(lexical, start=1):
                            chunk_id = str(note.get("chunk_id") or "")
                            if not chunk_id:
                                continue
                            fused_scores[chunk_id] = fused_scores.get(chunk_id, 0.0) + 1.0 / (60 + rank)
                            hit_map.setdefault(chunk_id, _note_hit(note))
                        section_hits: list[dict[str, Any]] = []
                        for chunk_id, score in sorted(
                            fused_scores.items(), key=lambda item: -item[1]
                        )[:top_k]:
                            item = hit_map.get(chunk_id)
                            if item is not None:
                                section_hits.append({**item, "score": score})
                        if section_hits:
                            if getattr(settings, "agent_section_retrieval_rerank", True):
                                try:
                                    rerank_result = await ctx.model.rerank_with_usage(
                                        query_text,
                                        [hit["text"] for hit in section_hits],
                                        top_n=min(top_k, len(section_hits)),
                                    )
                                    _record_model_usage(
                                        model_usage,
                                        "section_retrieve.rerank",
                                        "retrieve_section_evidence",
                                        "rerank",
                                        rerank_result.model,
                                        rerank_result.usage,
                                    )
                                    reranked: list[dict[str, Any]] = []
                                    seen_indexes: set[int] = set()
                                    for item in rerank_result.items:
                                        if (
                                            item.index in seen_indexes
                                            or item.index < 0
                                            or item.index >= len(section_hits)
                                        ):
                                            continue
                                        seen_indexes.add(item.index)
                                        item_hit = dict(section_hits[item.index])
                                        item_hit["score"] = item.score
                                        reranked.append(item_hit)
                                    if reranked:
                                        section_hits = reranked
                                except AgentError as exc:
                                    logger.warning(
                                        "Section evidence rerank failed: %s",
                                        exc.__class__.__name__,
                                    )
                                    warnings.append("部分章节证据 Rerank 不可用，已按融合排序")
                            section_evidence[heading] = section_hits
                except AgentError as exc:
                    logger.warning(
                        "Section evidence retrieval failed: %s", exc.__class__.__name__
                    )
                    warnings.append("章节级证据检索不可用，已回退全局证据")

    _complete(
        run,
        "retrieve_section_evidence",
        "Retriever",
        "READING",
        PROGRESS["section_retrieve_end"],
        f"已为 {len(section_evidence)} 个章节补充证据",
        section_count=len(section_evidence),
        warnings=warnings,
    )
    return {
        "section_evidence": section_evidence,
        "model_usage": model_usage,
        "warnings": _merged_warnings(state, warnings),
    }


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

    auto_confirm = bool(getattr(settings, "agent_auto_confirm_outline", False))
    _complete(
        run,
        "outline",
        "Planner",
        "OUTLINING",
        PROGRESS["outline_end"],
        "大纲已生成，等待自动审稿" if auto_confirm else "大纲已生成，等待确认",
        outline_chars=len(outline),
        warnings=warnings,
    )
    run.emit(
        event_type="outline.ready",
        node="outline",
        agent="Planner",
        status="outlining" if auto_confirm else "awaiting_confirmation",
        data={
            "task_status": "OUTLINING",
            "progress": PROGRESS["outline_end"],
            "message": "大纲已生成，将由 Reviewer 模型自动审稿"
            if auto_confirm
            else "大纲已生成，请在确认后继续撰写",
            "outline": outline,
            "auto_confirm": auto_confirm,
        },
    )
    return {
        "outline": outline,
        "model_usage": model_usage,
        "warnings": _merged_warnings(state, warnings),
    }


async def _review_outline(
    question: str,
    keywords: list[str],
    outline: str,
    ctx: AgentContext,
    model_usage: dict[str, Any],
) -> tuple[str, dict[str, Any], list[str]]:
    settings = ctx.settings
    warnings: list[str] = []
    report: dict[str, Any] = {
        "reviewer_model": getattr(settings, "fast_reviewer_llm_model", None),
        "reviewer_tier": "fast",
        "approved": None,
        "overall_score": None,
        "issues": [],
        "revised": False,
    }
    try:
        _enforce_usage_budget(model_usage, settings)
        if getattr(settings, "agent_fast_reviewer_enabled", False):
            try:
                result = await ctx.model.fast_review_chat(
                    outline_review_messages(question, keywords, outline),
                    temperature=0.0,
                )
                usage_key = "outline.review"
            except Exception as fast_exc:
                logger.warning(
                    "Fast outline review failed: %s", fast_exc.__class__.__name__
                )
                warnings.append("大纲快速审稿不可用，已回退 reasoning Reviewer")
                result = await ctx.model.review_chat(
                    outline_review_messages(question, keywords, outline),
                    temperature=0.0,
                )
                usage_key = "outline.review.reasoning"
                report["reviewer_tier"] = "reasoning"
                report["reviewer_model"] = getattr(settings, "reviewer_llm_model", None)
        else:
            result = await ctx.model.review_chat(
                outline_review_messages(question, keywords, outline),
                temperature=0.0,
            )
            usage_key = "outline.review.reasoning"
            report["reviewer_tier"] = "reasoning"
            report["reviewer_model"] = getattr(settings, "reviewer_llm_model", None)
        _record_model_usage(
            model_usage,
            usage_key,
            "outline",
            "chat",
            result.model,
            result.usage,
        )
        report["reviewer_model"] = result.model
        parsed = _load_json_value(result.content)
        if not isinstance(parsed, dict):
            raise ModelError()
        report["approved"] = parsed.get("approved") if isinstance(parsed.get("approved"), bool) else None
        report["issues"] = [
            item for item in (parsed.get("issues") or []) if isinstance(item, dict)
        ]
        try:
            report["overall_score"] = max(
                0.0, min(1.0, float(parsed.get("overall_score")))
            )
        except (TypeError, ValueError):
            report["overall_score"] = None
    except AgentError as exc:
        logger.warning("Outline review failed: %s", exc.__class__.__name__)
        warnings.append("大纲自动审稿不可用，已按原大纲继续")
        return outline, report, warnings

    blockers = [
        item
        for item in report["issues"]
        if str(item.get("severity") or "").lower() in {"high", "medium"}
    ]
    if report.get("approved") is not False and not blockers:
        return outline, report, warnings
    if not blockers:
        blockers = [{"severity": "high", "comment": "reviewer did not approve the outline"}]
    try:
        _enforce_usage_budget(model_usage, settings)
        revision = await ctx.model.chat(
            outline_revision_messages(question, keywords, outline, blockers),
            model=settings.llm_chat_model,
            max_tokens=1200,
            temperature=0.2,
            stream=False,
        )
        revised = _strip_outer_code_fence(revision.content).strip()
        if not revised:
            raise ModelError()
        _record_model_usage(
            model_usage,
            "outline.revision",
            "outline",
            "chat",
            revision.model,
            revision.usage,
        )
        report["revised"] = True
        warnings.append("大纲自动审稿未通过，已使用修订后的大纲")
        return revised, report, warnings
    except AgentError as exc:
        logger.warning("Outline revision failed: %s", exc.__class__.__name__)
        warnings.append("大纲自动修订不可用，已按原大纲继续")
        return outline, report, warnings


async def confirm_outline_node(state: dict[str, Any], run: Any, ctx: AgentContext) -> dict[str, Any]:
    settings = ctx.settings
    original = str(state.get("outline") or "")
    warnings: list[str] = []
    model_usage = dict(state.get("model_usage") or {})
    outline_review: dict[str, Any] = {}
    if getattr(settings, "agent_auto_confirm_outline", False):
        outline, outline_review, warnings = await _review_outline(
            str(state.get("question") or ""),
            list(state.get("keywords") or []),
            original,
            ctx,
            model_usage,
        )
        if not outline.strip():
            outline = original
        outline = _ensure_outline_title(outline, str(state.get("question") or ""))
        outline = outline[: settings.agent_outline_max_chars]
        run.emit(
            event_type="outline.confirmed",
            node="outline",
            agent="Reviewer",
            status="completed",
            data={
                "task_status": "OUTLINING",
                "progress": PROGRESS["outline_confirm"],
                "message": "大纲已自动审稿并确认，继续撰写",
                "auto_confirmed": True,
                "outline_review": outline_review,
            },
        )
        return {
            "outline": outline,
            "outline_review": outline_review,
            "model_usage": model_usage,
            "warnings": _merged_warnings(state, warnings),
        }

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
    outline = outline[: settings.agent_outline_max_chars]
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


def _parse_outline_sections(outline: str) -> tuple[str, list[dict[str, Any]]]:
    title = ""
    sections: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for raw in (outline or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("# ") and not title:
            title = line
            continue
        if line.startswith("## "):
            if current is not None:
                sections.append(current)
            current = {"heading": line, "bullets": []}
            continue
        if current is not None:
            current["bullets"].append(line)
    if current is not None:
        sections.append(current)
    return title, [section for section in sections if section.get("bullets") or section.get("heading")]


def _section_context(
    section: dict[str, Any],
    papers: list[dict[str, Any]],
    evidence: list[dict[str, Any]],
    settings: Any,
    prefetched_evidence: list[dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    text = " ".join(
        [str(section.get("heading") or ""), *[str(item) for item in section.get("bullets") or []]]
    )
    terms = _query_terms(text, [])
    paper_notes = [
        {
            "chunk_id": str(paper.get("index")),
            "text": f"{paper.get('title') or ''}\n{str(paper.get('abstract') or '')[:3000]}",
        }
        for paper in papers
    ]
    paper_by_id = {str(paper.get("index")): paper for paper in papers}
    ranked_papers = _bm25_order(
        paper_notes,
        terms,
        max(2, int(getattr(settings, "agent_section_source_papers", 8) or 8)),
    )
    section_papers = [
        paper_by_id[str(note["chunk_id"])]
        for _, _, note in ranked_papers
        if str(note.get("chunk_id")) in paper_by_id
    ]
    if not section_papers:
        section_papers = papers[: max(2, int(getattr(settings, "agent_section_source_papers", 8) or 8))]
    if prefetched_evidence:
        indexed_papers = {
            int(paper.get("index") or 0): paper for paper in papers
        }
        merged_papers: list[dict[str, Any]] = []
        seen_paper_indexes: set[int] = set()
        for item in prefetched_evidence:
            index = int(item.get("paper_index") or 0)
            paper = indexed_papers.get(index)
            if paper is not None and index not in seen_paper_indexes:
                merged_papers.append(paper)
                seen_paper_indexes.add(index)
        for paper in section_papers:
            index = int(paper.get("index") or 0)
            if index not in seen_paper_indexes:
                merged_papers.append(paper)
                seen_paper_indexes.add(index)
        section_papers = merged_papers[
            : max(2, int(getattr(settings, "agent_section_source_papers", 8) or 8))
        ]
        return section_papers, prefetched_evidence[
            : max(2, int(getattr(settings, "agent_section_evidence", 8) or 8))
        ]
    selected_indexes = {int(paper.get("index") or 0) for paper in section_papers}
    evidence_pool = [
        item
        for item in evidence
        if int(item.get("paper_index") or 0) in selected_indexes
    ] or evidence
    ranked_evidence = _bm25_order(
        evidence_pool,
        terms,
        max(2, int(getattr(settings, "agent_section_evidence", 8) or 8)),
    )
    section_evidence = [note for _, _, note in ranked_evidence]
    if not section_evidence:
        section_evidence = evidence_pool[: max(2, int(getattr(settings, "agent_section_evidence", 8) or 8))]
    return section_papers, section_evidence


async def _write_sections(
    state: dict[str, Any],
    ctx: AgentContext,
    papers: list[dict[str, Any]],
    evidence: list[dict[str, Any]],
    question: str,
    keywords: list[str],
    outline: str,
    model_usage: dict[str, Any],
    section_evidence_map: dict[str, list[dict[str, Any]]] | None = None,
) -> tuple[str | None, list[str]]:
    settings = ctx.settings
    title, sections = _parse_outline_sections(outline)
    section_evidence_map = section_evidence_map or {}
    warnings: list[str] = []
    max_tokens = max(
        300,
        int(getattr(settings, "agent_section_write_max_tokens", 800) or 800),
    )
    max_sections = max(2, int(getattr(settings, "agent_max_write_sections", 8) or 8))
    if len(sections) < 2 or len(sections) > max_sections:
        return None, warnings
    parts: list[str] = []
    if title:
        parts.append(title)
    semaphore = asyncio.Semaphore(
        max(1, int(getattr(settings, "agent_section_concurrency", 2) or 2))
    )

    async def write_one(
        index: int, section: dict[str, Any]
    ) -> tuple[str, str, bool]:
        async with semaphore:
            _enforce_usage_budget(model_usage, settings)
            heading = str(section.get("heading") or "")
            section_papers, section_evidence = _section_context(
                section,
                papers,
                evidence,
                settings,
                prefetched_evidence=section_evidence_map.get(heading),
            )
            result = await ctx.model.chat(
                section_write_messages(
                    question,
                    keywords,
                    str(section.get("heading") or ""),
                    [str(item) for item in section.get("bullets") or []],
                    section_papers,
                    section_evidence,
                    section_index=index,
                    section_count=len(sections),
                ),
                model=settings.llm_chat_model,
                max_tokens=max_tokens,
                temperature=0.25,
                stream=False,
            )
            content = _strip_outer_code_fence(result.content).strip()
            if not content:
                raise ModelError()
            heading = str(section.get("heading") or "").strip()
            if heading and content.startswith(heading):
                content = content[len(heading):].lstrip()
            _record_model_usage(
                model_usage,
                "write",
                "write",
                "chat",
                result.model,
                result.usage,
            )
            return heading, content, result.finish_reason == "length"

    results = await asyncio.gather(
        *(write_one(index, section) for index, section in enumerate(sections, start=1))
    )
    truncated = sum(1 for _, _, was_truncated in results if was_truncated)
    if truncated:
        warnings.append(f"有 {truncated} 个章节输出达到最大长度，可能被截断")
    for heading, content, _ in results:
        parts.append(heading)
        parts.append(content)
    return "\n\n".join(parts).strip(), warnings


async def _critic_revision(
    question: str,
    outline: str,
    draft: str,
    model_usage: dict[str, Any],
    ctx: AgentContext,
) -> tuple[dict[str, Any], str, list[str]]:
    settings = ctx.settings
    if not getattr(settings, "agent_critic_enabled", True):
        return {}, draft, []
    warnings: list[str] = []
    report: dict[str, Any] = {
        "reviewer_model": getattr(settings, "fast_reviewer_llm_model", None),
        "reviewer_tier": "fast",
        "issues": [],
        "revised": False,
        "critic_review_failed": False,
        "critic_revision_failed": False,
        "revision_rejected": False,
    }
    try:
        _enforce_usage_budget(model_usage, settings)
        if getattr(settings, "agent_fast_reviewer_enabled", False):
            try:
                result = await ctx.model.fast_review_chat(
                    critic_messages(question, outline, draft),
                    temperature=0.0,
                )
                usage_key = "critic"
            except Exception as fast_exc:
                logger.warning(
                    "Fast critic review failed: %s", fast_exc.__class__.__name__
                )
                warnings.append("critic 快速审稿不可用，已回退 reasoning Reviewer")
                result = await ctx.model.review_chat(
                    critic_messages(question, outline, draft),
                    temperature=0.0,
                )
                usage_key = "critic.reasoning"
                report["reviewer_tier"] = "reasoning"
                report["reviewer_model"] = getattr(settings, "reviewer_llm_model", None)
        else:
            result = await ctx.model.review_chat(
                critic_messages(question, outline, draft),
                temperature=0.0,
            )
            usage_key = "critic.reasoning"
            report["reviewer_tier"] = "reasoning"
            report["reviewer_model"] = getattr(settings, "reviewer_llm_model", None)
        _record_model_usage(
            model_usage,
            usage_key,
            "write",
            "chat",
            result.model,
            result.usage,
        )
        report["reviewer_model"] = result.model
        parsed = _load_json_value(result.content)
        if not isinstance(parsed, dict):
            raise ModelError()
        issues = parsed.get("issues") if isinstance(parsed.get("issues"), list) else []
        report["issues"] = [item for item in issues if isinstance(item, dict)]
        try:
            report["overall_score"] = max(0.0, min(1.0, float(parsed.get("overall_score"))))
        except (TypeError, ValueError):
            report["overall_score"] = None
    except AgentError as exc:
        logger.warning("Critic review failed: %s", exc.__class__.__name__)
        report["critic_review_failed"] = True
        warnings.append("critic 审稿不可用，已保留原稿")
        return report, draft, warnings

    blockers = [
        item
        for item in report["issues"]
        if str(item.get("severity") or "").lower() in {"high", "medium"}
    ]
    if not blockers:
        return report, draft, warnings
    try:
        _enforce_usage_budget(model_usage, settings)
        revision = await ctx.model.chat(
            critic_revision_messages(question, draft, blockers),
            model=settings.llm_chat_model,
            max_tokens=max(
                800,
                int(
                    getattr(settings, "agent_critic_revision_max_tokens", 2600)
                    or 2600
                ),
            ),
            temperature=0.2,
            stream=False,
        )
        revised = _strip_outer_code_fence(revision.content).strip()
        if not revised:
            raise ModelError()
        draft_words = _text_word_count(draft)
        revised_words = _text_word_count(revised)
        if (
            revised_words > draft_words * 1.25
            and revised_words > draft_words + 300
        ):
            report["revision_rejected"] = True
            warnings.append("critic 修订显著增加篇幅，已保留原稿")
            return report, draft, warnings
        _record_model_usage(
            model_usage,
            "write.revision",
            "write",
            "chat",
            revision.model,
            revision.usage,
        )
        report["revised"] = True
        return report, revised, warnings
    except AgentError as exc:
        logger.warning("Critic revision failed: %s", exc.__class__.__name__)
        report["critic_revision_failed"] = True
        warnings.append("critic 修订不可用，已保留原稿")
        return report, draft, warnings


async def write_node(state: dict[str, Any], run: Any, ctx: AgentContext) -> dict[str, Any]:
    settings = ctx.settings
    _start(run, "write", "Writer", "WRITING", PROGRESS["write_start"], "基于证据撰写文献综述")
    papers = list(state.get("ranked_papers") or [])
    evidence = list(state.get("evidence") or [])
    question = str(state.get("question") or "").strip()
    keywords = list(state.get("keywords") or [])
    outline = str(state.get("outline") or "")
    section_evidence_map = dict(state.get("section_evidence") or {})
    warnings: list[str] = []
    model_usage = dict(state.get("model_usage") or {})
    _enforce_token_budget(state, settings)

    content = ""
    sectioned = False
    if getattr(settings, "agent_section_writing_enabled", True):
        try:
            content, section_warnings = await _write_sections(
                state,
                ctx,
                papers,
                evidence,
                question,
                keywords,
                outline,
                model_usage,
                section_evidence_map=section_evidence_map,
            )
            content = content or ""
            warnings.extend(section_warnings)
            sectioned = bool(content)
        except Exception as exc:
            logger.warning("Section writing failed: %s", exc.__class__.__name__)
            warnings.append("分章节写作不可用，已回退整篇写作")
            content = ""
    if not content:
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

    critic_report: dict[str, Any] = {}
    if getattr(settings, "agent_critic_enabled", True):
        critic_report, content, critic_warnings = await _critic_revision(
            question, outline, content, model_usage, ctx
        )
        warnings.extend(critic_warnings)
    _complete(
        run,
        "write",
        "Writer",
        "WRITING",
        PROGRESS["write_end"],
        "综述初稿撰写完成",
        report_chars=len(content),
        sectioned=sectioned,
        critic_issues=len(critic_report.get("issues") or []),
        critic_revised=bool(critic_report.get("revised")),
        warnings=warnings,
    )
    return {
        "report_body": content,
        "critic_report": critic_report,
        "model_usage": model_usage,
        "warnings": _merged_warnings(state, warnings),
    }


async def verify_citations_node(state: dict[str, Any], run: Any, ctx: AgentContext) -> dict[str, Any]:
    _start(run, "verify_citations", "Verifier", "VERIFYING", PROGRESS["verify_start"], "回查引用编号并生成参考文献")
    papers = list(state.get("ranked_papers") or [])
    evidence = list(state.get("evidence") or [])
    body = _strip_generated_references(str(state.get("report_body") or ""))
    valid = {int(paper.get("index") or 0) for paper in papers if paper.get("index")}
    body, invalid_numbers = _sanitize_citations(body, valid)
    cited = _cited_numbers(body, valid)
    chinese = is_cjk(str(state.get("question") or ""))
    model_usage = dict(state.get("model_usage") or {})
    if not TITLE_RE.match(body):
        title = "文献综述" if chinese else "Literature Review"
        body = f"# {title}\n\n{body}"

    if cited:
        ordered = sorted(cited)
        mapping = {old: new for new, old in enumerate(ordered, start=1)}
        body = _renumber_citations(body, mapping)
        papers_by_index = {
            int(paper.get("index")): paper
            for paper in papers
            if paper.get("index") is not None
        }
        papers = [
            {**papers_by_index[old], "index": mapping[old]}
            for old in ordered
            if old in papers_by_index
        ]
        evidence = [
            {**item, "paper_index": mapping[int(item.get("paper_index") or 0)]}
            for item in evidence
            if int(item.get("paper_index") or 0) in mapping
        ]
        cited = set(mapping.values())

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
    claim_report, claim_warnings = await _verify_claim_support(
        body, papers, evidence, ctx, model_usage
    )
    warnings.extend(claim_warnings)

    _complete(
        run,
        "verify_citations",
        "Verifier",
        "VERIFYING",
        PROGRESS["verify_end"],
        f"引用核验完成：{len(cited)}/{len(papers)} 篇被引用",
        cited_count=len(cited),
        warnings=warnings,
    )
    return {
        "report_markdown": report_markdown,
        "citation_report": citation_report,
        "claim_report": claim_report,
        "ranked_papers": papers,
        "evidence": evidence,
        "model_usage": model_usage,
        "warnings": _merged_warnings(state, warnings),
    }


async def _rewrite_unsupported_claims(
    body: str,
    claims: list[dict[str, Any]],
    papers: list[dict[str, Any]],
    evidence: list[dict[str, Any]],
    ctx: AgentContext,
    model_usage: dict[str, Any],
    *,
    max_claims: int,
    max_deletions: int,
) -> tuple[str, int, int, int, list[str]]:
    settings = ctx.settings
    papers_by_index = {
        int(paper.get("index")): paper
        for paper in papers
        if paper.get("index") is not None
    }
    evidence_by_paper: dict[int, list[dict[str, Any]]] = {}
    for item in evidence:
        index = int(item.get("paper_index") or 0)
        if index:
            evidence_by_paper.setdefault(index, []).append(item)
    attempted = 0
    rewritten = 0
    removed = 0
    warnings: list[str] = []
    for item in claims:
        if item.get("supported") is not False:
            continue
        if attempted >= max(0, max_claims):
            break
        text = str(item.get("text") or "").strip()
        if not text or text not in body:
            continue
        attempt = dict(item)
        sources = _claim_sources(attempt, papers_by_index, evidence_by_paper)
        try:
            result = await ctx.model.chat(
                claim_repair_messages(text, list(item.get("citations") or []), sources),
                model=settings.llm_chat_model,
                max_tokens=400,
                temperature=0.2,
                stream=False,
            )
            _record_model_usage(
                model_usage,
                "claim_repair",
                "repair_claims",
                "chat",
                result.model,
                result.usage,
            )
        except AgentError as exc:
            logger.warning("Claim rewrite failed: %s", exc.__class__.__name__)
            warnings.append("部分 Claim 改写不可用，已保留原句")
            break
        attempted += 1
        replacement = _strip_outer_code_fence(result.content).strip()
        if replacement.upper() == "DELETE":
            if removed < max(0, max_deletions):
                body = body.replace(text, "", 1)
                removed += 1
            continue
        if replacement and replacement != text:
            body = body.replace(text, replacement[:2000], 1)
            rewritten += 1
    if removed:
        body = re.sub(r"[ \t]{2,}", " ", body)
        body = re.sub(r"\n{3,}", "\n\n", body).strip()
    return body, attempted, rewritten, removed, warnings


async def repair_claims_node(
    state: dict[str, Any], run: Any, ctx: AgentContext
) -> dict[str, Any]:
    settings = ctx.settings
    _start(
        run,
        "repair_claims",
        "Verifier",
        "VERIFYING",
        PROGRESS["claim_repair_start"],
        "清理未得到来源支持的 Claim",
    )
    claims = list(state.get("claim_report") or [])
    if not getattr(settings, "agent_claim_repair_enabled", True) or not claims:
        return {
            "claim_repair": {
                "attempted": 0,
                "rewritten": 0,
                "removed": 0,
                "remaining_unsupported": sum(
                    1 for item in claims if item.get("supported") is False
                ),
            }
        }
    limit = max(
        0, int(getattr(settings, "agent_claim_repair_max_claims", 8) or 8)
    )
    max_deletions = max(
        0, int(getattr(settings, "agent_claim_repair_max_deletions", 2) or 0)
    )
    if limit <= 0:
        return {
            "claim_repair": {
                "attempted": 0,
                "rewritten": 0,
                "removed": 0,
                "remaining_unsupported": sum(
                    1 for item in claims if item.get("supported") is False
                ),
            }
        }
    report = str(state.get("report_markdown") or "")
    body = _strip_generated_references(report)
    papers = list(state.get("ranked_papers") or [])
    evidence = list(state.get("evidence") or [])
    model_usage = dict(state.get("model_usage") or {})
    body, attempted, rewritten, removed, repair_warnings = await _rewrite_unsupported_claims(
        body,
        claims,
        papers,
        evidence,
        ctx,
        model_usage,
        max_claims=limit,
        max_deletions=max_deletions,
    )
    if attempted == 0 or (rewritten == 0 and removed == 0):
        return {
            "claim_repair": {
                "attempted": attempted,
                "rewritten": rewritten,
                "removed": removed,
                "remaining_unsupported": sum(
                    1 for item in claims if item.get("supported") is False
                ),
            }
        }

    valid = {int(paper.get("index") or 0) for paper in papers if paper.get("index")}
    body, invalid_numbers = _sanitize_citations(body, valid)
    cited = _cited_numbers(body, valid)
    chinese = is_cjk(str(state.get("question") or ""))
    if not TITLE_RE.match(body):
        title = "文献综述" if chinese else "Literature Review"
        body = f"# {title}\n\n{body}"
    if cited:
        ordered = sorted(cited)
        mapping = {old: new for new, old in enumerate(ordered, start=1)}
        body = _renumber_citations(body, mapping)
        papers_by_index = {
            int(paper.get("index")): paper
            for paper in papers
            if paper.get("index") is not None
        }
        papers = [
            {**papers_by_index[old], "index": mapping[old]}
            for old in ordered
            if old in papers_by_index
        ]
        evidence = [
            {**item, "paper_index": mapping[int(item.get("paper_index") or 0)]}
            for item in evidence
            if int(item.get("paper_index") or 0) in mapping
        ]
        cited = set(mapping.values())

    citation_report: list[dict[str, Any]] = []
    for paper in papers:
        index = int(paper.get("index") or 0)
        if not index:
            continue
        verified = bool(paper.get("doi") or paper.get("url") or paper.get("arxiv_id"))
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
    new_warnings: list[str] = list(repair_warnings)
    if invalid_numbers:
        new_warnings.append(f"修复 Claim 后移除 {len(set(invalid_numbers))} 处无效引用编号")
    if rewritten:
        new_warnings.append(f"已改写 {rewritten} 条未得到来源支持的 Claim 句子")
    if removed:
        new_warnings.append(f"已移除 {removed} 条未得到来源支持的 Claim 句子")
    final_claims, claim_warnings = await _verify_claim_support(
        body, papers, evidence, ctx, model_usage
    )
    new_warnings.extend(claim_warnings)
    remaining = sum(1 for item in final_claims if item.get("supported") is False)
    stats = {
        "attempted": attempted,
        "rewritten": rewritten,
        "removed": removed,
        "remaining_unsupported": remaining,
    }
    _complete(
        run,
        "repair_claims",
        "Verifier",
        "VERIFYING",
        PROGRESS["claim_repair_end"],
        f"已改写 {rewritten} 条、移除 {removed} 条无支撑 Claim",
        rewritten_count=rewritten,
        removed_count=removed,
        remaining_unsupported=remaining,
        warnings=new_warnings,
    )
    return {
        "report_markdown": report_markdown,
        "citation_report": citation_report,
        "claim_report": final_claims,
        "ranked_papers": papers,
        "evidence": evidence,
        "model_usage": model_usage,
        "claim_repair": stats,
        "warnings": _merged_warnings(state, new_warnings),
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
    claim_report = list(state.get("claim_report") or [])
    critic_report = dict(state.get("critic_report") or {})
    claim_repair = dict(state.get("claim_repair") or {})
    outline_review = dict(state.get("outline_review") or {})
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

    supported_claims = sum(1 for item in claim_report if item.get("supported") is True)
    unsupported_claims = sum(1 for item in claim_report if item.get("supported") is False)
    unverified_claims = sum(1 for item in claim_report if item.get("supported") is None)
    quality_metrics = {
        "query_count": len(state.get("queries") or []),
        "candidate_paper_count": len(state.get("papers") or []),
        "selected_paper_count": len(papers),
        "fulltext_paper_count": sum(
            1 for paper in papers if paper.get("evidence_level") == "fulltext"
        ),
        "evidence_chunk_count": len(evidence),
        "reference_count": len(papers),
        "claim_count": len(claim_report),
        "supported_claim_count": supported_claims,
        "unsupported_claim_count": unsupported_claims,
        "unverified_claim_count": unverified_claims,
        "claim_support_rate": (
            supported_claims / len(claim_report) if claim_report else None
        ),
        "claim_escalated_count": sum(
            1 for item in claim_report if item.get("escalated")
        ),
        "claim_reasoning_count": sum(
            1 for item in claim_report if item.get("verified_by") == "reasoning"
        ),
        "claim_rule_count": sum(
            1 for item in claim_report if item.get("verified_by") == "rule"
        ),
        "claim_repair_attempted": int(claim_repair.get("attempted") or 0),
        "claim_rewritten_count": int(claim_repair.get("rewritten") or 0),
        "claim_removed_count": int(claim_repair.get("removed") or 0),
        "claim_repair_remaining_unsupported": int(
            claim_repair.get("remaining_unsupported") or 0
        ),
        "critic_issue_count": len(critic_report.get("issues") or []),
        "critic_revised": bool(critic_report.get("revised")),
        "critic_review_failed": bool(critic_report.get("critic_review_failed")),
        "critic_revision_failed": bool(critic_report.get("critic_revision_failed")),
        "critic_revision_rejected": bool(critic_report.get("revision_rejected")),
        "critic_reviewer_tier": critic_report.get("reviewer_tier"),
        "report_word_count": _text_word_count(str(state.get("report_markdown") or "")),
        "outline_reviewed": bool(outline_review),
        "outline_revised": bool(outline_review.get("revised")),
        "section_retrieved_count": len(state.get("section_evidence") or {}),
        "warning_count": len(warnings),
    }

    result = {
        "schema_version": 1,
        "task_id": run.task_id,
        "question": state.get("question"),
        "keywords": state.get("keywords") or [],
        "queries": state.get("queries") or [],
        "outline": state.get("outline") or "",
        "papers": result_papers,
        "citation_report": citation_report,
        "claim_report": claim_report,
        "claim_repair": claim_repair,
        "critic_report": critic_report,
        "outline_review": outline_review,
        "quality_metrics": quality_metrics,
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
            "reviewer": getattr(ctx.settings, "reviewer_llm_model", None),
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
