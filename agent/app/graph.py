from __future__ import annotations

from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from .nodes import (
    confirm_outline_node,
    dedupe_rank_node,
    extract_notes_node,
    fetch_fulltext_node,
    finalize_node,
    outline_node,
    query_expand_node,
    repair_claims_node,
    retrieve_evidence_node,
    retrieve_section_evidence_node,
    search_node,
    verify_citations_node,
    write_node,
)
from .services.context import AgentContext


class ResearchState(TypedDict, total=False):
    task_id: str
    question: str
    keywords: list[str]
    queries: list[str]
    papers: list[dict[str, Any]]
    ranked_papers: list[dict[str, Any]]
    notes: list[dict[str, Any]]
    fulltexts: dict[str, str]
    evidence: list[dict[str, Any]]
    section_evidence: dict[str, list[dict[str, Any]]]
    outline: str
    outline_review: dict[str, Any]
    warnings: list[str]
    report_body: str
    report_markdown: str
    citation_report: list[dict[str, Any]]
    claim_report: list[dict[str, Any]]
    claim_repair: dict[str, Any]
    critic_report: dict[str, Any]
    artifacts: list[dict[str, Any]]
    model_usage: dict[str, Any]


def build_graph(run: Any, ctx: AgentContext, checkpointer: Any = None):
    async def node_query_expand(state: ResearchState) -> dict[str, Any]:
        return await query_expand_node(state, run, ctx)

    async def node_search(state: ResearchState) -> dict[str, Any]:
        return await search_node(state, run, ctx)

    async def node_rank(state: ResearchState) -> dict[str, Any]:
        return await dedupe_rank_node(state, run, ctx)

    async def node_fulltext(state: ResearchState) -> dict[str, Any]:
        return await fetch_fulltext_node(state, run, ctx)

    async def node_extract(state: ResearchState) -> dict[str, Any]:
        return await extract_notes_node(state, run, ctx)

    async def node_retrieve(state: ResearchState) -> dict[str, Any]:
        return await retrieve_evidence_node(state, run, ctx)

    async def node_outline(state: ResearchState) -> dict[str, Any]:
        return await outline_node(state, run, ctx)

    async def node_confirm_outline(state: ResearchState) -> dict[str, Any]:
        return await confirm_outline_node(state, run, ctx)

    async def node_section_retrieve(state: ResearchState) -> dict[str, Any]:
        return await retrieve_section_evidence_node(state, run, ctx)

    async def node_write(state: ResearchState) -> dict[str, Any]:
        return await write_node(state, run, ctx)

    async def node_verify(state: ResearchState) -> dict[str, Any]:
        return await verify_citations_node(state, run, ctx)

    async def node_repair_claims(state: ResearchState) -> dict[str, Any]:
        return await repair_claims_node(state, run, ctx)

    async def node_finalize(state: ResearchState) -> dict[str, Any]:
        return await finalize_node(state, run, ctx)

    graph = StateGraph(ResearchState)
    graph.add_node("query_expand", node_query_expand)
    graph.add_node("search", node_search)
    graph.add_node("dedupe_rank", node_rank)
    graph.add_node("fetch_fulltext", node_fulltext)
    graph.add_node("extract_notes", node_extract)
    graph.add_node("retrieve_evidence", node_retrieve)
    graph.add_node("outline", node_outline)
    graph.add_node("confirm_outline", node_confirm_outline)
    graph.add_node("retrieve_section_evidence", node_section_retrieve)
    graph.add_node("write", node_write)
    graph.add_node("verify_citations", node_verify)
    graph.add_node("repair_claims", node_repair_claims)
    graph.add_node("finalize", node_finalize)

    graph.add_edge(START, "query_expand")
    graph.add_edge("query_expand", "search")
    graph.add_edge("search", "dedupe_rank")
    graph.add_edge("dedupe_rank", "fetch_fulltext")
    graph.add_edge("fetch_fulltext", "extract_notes")
    graph.add_edge("extract_notes", "retrieve_evidence")
    graph.add_edge("retrieve_evidence", "outline")
    graph.add_edge("outline", "confirm_outline")
    graph.add_edge("confirm_outline", "retrieve_section_evidence")
    graph.add_edge("retrieve_section_evidence", "write")
    graph.add_edge("write", "verify_citations")
    graph.add_edge("verify_citations", "repair_claims")
    graph.add_edge("repair_claims", "finalize")
    graph.add_edge("finalize", END)

    return graph.compile(checkpointer=checkpointer)
