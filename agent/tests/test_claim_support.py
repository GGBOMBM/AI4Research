from __future__ import annotations

import json
import unittest
from types import SimpleNamespace

from app.nodes import (
    _claim_sources,
    _extract_claims,
    _remove_unsupported_claim_text,
    _renumber_citations,
    _verify_claim_support,
    verify_citations_node,
)
from app.services.model_gateway import ChatResult


class FakeReviewer:
    def __init__(self, results, fast_results=None):
        self.results = results
        self.fast_results = results if fast_results is None else fast_results

    async def fast_review_chat(self, messages, *, max_tokens=4000, temperature=0.0):
        return ChatResult(
            content=json.dumps({"results": self.fast_results}),
            usage={"total_tokens": 5},
            finish_reason="stop",
            model="fake-fast-reviewer",
        )

    async def review_chat(self, messages, *, max_tokens=1200, temperature=0.0):
        return ChatResult(
            content=json.dumps({"results": self.results}),
            usage={"total_tokens": 12},
            finish_reason="stop",
            model="fake-reviewer",
        )


class ClaimSupportTest(unittest.IsolatedAsyncioTestCase):
    def context(self, results, fast_results=None, prefilter=False):
        settings = SimpleNamespace(
            agent_claim_verification_enabled=True,
            agent_claim_verification_max_claims=30,
            agent_claim_escalation_confidence=0.8,
            agent_claim_prefilter_enabled=prefilter,
            agent_claim_prefilter_min_overlap=0.5,
            agent_claim_prefilter_max_citations=1,
            agent_claim_prefilter_confidence=0.75,
            agent_fast_reviewer_enabled=True,
            agent_token_budget=0,
        )
        return SimpleNamespace(
            settings=settings,
            model=FakeReviewer(results, fast_results=fast_results),
        )

    def test_renumbers_and_extracts_claims_with_citations(self):
        body = "First claim [1]. Second claim [2, 4]. No citation here.\n## Heading [1]"
        mapping = {1: 1, 2: 2}
        renumbered = _renumber_citations(body, mapping)
        self.assertIn("First claim [1]", renumbered)
        self.assertIn("Second claim [2]", renumbered)
        claims = _extract_claims(renumbered, 10)
        self.assertEqual([claim["citations"] for claim in claims], [[1], [2]])

    def test_removes_unsupported_claim_sentences(self):
        body = "Supported claim [1]. Unsupported claim [2]. Another claim [3]."
        claims = [
            {"supported": True, "text": "Supported claim [1]."},
            {"supported": False, "text": "Unsupported claim [2]."},
            {"supported": False, "text": "Another claim [3]."},
        ]
        cleaned, attempted, removed = _remove_unsupported_claim_text(body, claims, 1)
        self.assertEqual(attempted, 1)
        self.assertEqual(removed, 1)
        self.assertIn("Supported claim [1]", cleaned)
        self.assertNotIn("Unsupported claim [2]", cleaned)
        self.assertIn("Another claim [3]", cleaned)

    def test_claim_sources_select_the_most_relevant_chunk(self):
        claim = {"text": "RAG reduces hallucination by grounding answers.", "citations": [1]}
        papers = {1: {"index": 1, "title": "RAG", "abstract": "abstract"}}
        evidence = {
            1: [
                {"chunk_id": "unrelated", "text": "A study about cooking recipes."},
                {"chunk_id": "relevant", "text": "RAG reduces hallucination by grounding answers."},
            ]
        }
        sources = _claim_sources(claim, papers, evidence)
        self.assertEqual(sources[0]["evidence_id"], "abstract-1")
        self.assertIn("relevant", [source["evidence_id"] for source in sources])

    async def test_supported_claim_is_recorded_with_reviewer_usage(self):
        context = self.context(
            [{"claim_id": "c1", "supported": True, "confidence": 0.91, "reason": "direct", "used_evidence_ids": ["c1"]}]
        )
        papers = [{"index": 1, "title": "Paper", "abstract": "RAG evidence"}]
        evidence = [{"paper_index": 1, "chunk_id": "c1", "text": "RAG improves retrieval quality"}]
        model_usage = {}

        reports, warnings = await _verify_claim_support(
            "RAG improves retrieval quality [1].",
            papers,
            evidence,
            context,
            model_usage,
        )

        self.assertEqual(len(reports), 1)
        self.assertTrue(reports[0]["supported"])
        self.assertEqual(reports[0]["used_evidence_ids"], ["c1"])
        self.assertTrue(reports[0]["verified_by"] == "fast")
        self.assertEqual(warnings, [])
        self.assertEqual(model_usage["claim_verification.fast"]["usage"]["total_tokens"], 5)

    async def test_low_risk_claim_uses_rule_prefilter_without_reviewer(self):
        context = self.context([], fast_results=[], prefilter=True)
        papers = [{"index": 1, "title": "Paper", "abstract": "RAG improves retrieval quality"}]
        evidence = [{"paper_index": 1, "chunk_id": "c1", "text": "RAG improves retrieval quality"}]
        model_usage = {}

        reports, warnings = await _verify_claim_support(
            "RAG improves retrieval quality [1].",
            papers,
            evidence,
            context,
            model_usage,
        )

        self.assertEqual(reports[0]["verified_by"], "rule")
        self.assertTrue(reports[0]["supported"])
        self.assertEqual(model_usage, {})
        self.assertEqual(warnings, [])

    async def test_low_confidence_claim_escalates_to_reasoning(self):
        context = self.context(
            [{"claim_id": "c1", "supported": True, "confidence": 0.95, "reason": "reasoned", "used_evidence_ids": ["c1"]}],
            fast_results=[
                {"claim_id": "c1", "supported": True, "confidence": 0.4, "reason": "uncertain", "used_evidence_ids": []}
            ],
        )
        papers = [{"index": 1, "title": "Paper", "abstract": "RAG evidence"}]
        evidence = [{"paper_index": 1, "chunk_id": "c1", "text": "RAG improves retrieval quality"}]
        model_usage = {}

        reports, _ = await _verify_claim_support(
            "RAG improves retrieval quality [1].",
            papers,
            evidence,
            context,
            model_usage,
        )

        self.assertTrue(reports[0]["escalated"])
        self.assertEqual(reports[0]["verified_by"], "reasoning")
        self.assertEqual(reports[0]["confidence"], 0.95)
        self.assertIn("claim_verification.fast", model_usage)
        self.assertIn("claim_verification.reasoning", model_usage)

    async def test_cited_only_references_are_renumbered(self):
        class FakeRun:
            events = []

            def emit(self, **kwargs):
                self.events.append(kwargs)

        settings = SimpleNamespace(
            agent_claim_verification_enabled=False,
            agent_claim_verification_max_claims=30,
            agent_token_budget=0,
        )
        context = SimpleNamespace(settings=settings, model=None)
        papers = [
            {"index": 1, "title": "Cited One", "paper_id": "p1"},
            {"index": 2, "title": "Uncited Two", "paper_id": "p2"},
            {"index": 3, "title": "Cited Three", "paper_id": "p3"},
        ]
        result = await verify_citations_node(
            {
                "ranked_papers": papers,
                "evidence": [{"paper_index": 3, "chunk_id": "c3", "text": "evidence"}],
                "report_body": "First claim [1]. Second claim [3].",
                "question": "How?",
                "model_usage": {},
                "warnings": [],
            },
            FakeRun(),
            context,
        )
        self.assertIn("First claim [1]", result["report_markdown"])
        self.assertIn("Second claim [2]", result["report_markdown"])
        self.assertEqual([paper["title"] for paper in result["ranked_papers"]], ["Cited One", "Cited Three"])
        self.assertEqual([paper["index"] for paper in result["ranked_papers"]], [1, 2])
        self.assertEqual([paper["index"] for paper in result["citation_report"]], [1, 2])
        self.assertEqual(result["claim_report"], [])

    async def test_unsupported_claims_produce_a_warning(self):
        context = self.context(
            [{"claim_id": "c1", "supported": False, "confidence": 0.2, "reason": "missing", "used_evidence_ids": []}]
        )
        papers = [{"index": 1, "title": "Paper", "abstract": "RAG evidence"}]
        evidence = [{"paper_index": 1, "chunk_id": "c1", "text": "unrelated snippet"}]

        reports, warnings = await _verify_claim_support(
            "A strong unsupported claim [1].",
            papers,
            evidence,
            context,
            {},
        )

        self.assertTrue(reports[0]["supported"] is False)
        self.assertTrue(any("未得到来源支持" in warning for warning in warnings))


if __name__ == "__main__":
    unittest.main()
