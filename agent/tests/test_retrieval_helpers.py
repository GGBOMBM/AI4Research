from __future__ import annotations

import unittest
from types import SimpleNamespace

from app.nodes import (
    _bm25_order,
    _mmr_select,
    _section_context,
    _select_ranked_papers,
)
from app.services.search import SearchService


class RetrievalHelperTest(unittest.TestCase):
    def test_bm25_prefers_lexically_relevant_chunk(self) -> None:
        notes = [
            {"chunk_id": "a", "text": "Retrieval augmented generation improves evidence grounding."},
            {"chunk_id": "b", "text": "Cooking recipes and travel notes."},
        ]
        ranked = _bm25_order(notes, ["retrieval", "generation", "evidence"], 2)
        self.assertTrue(ranked)
        self.assertEqual(ranked[0][2]["chunk_id"], "a")

    def test_rank_selection_reserves_pdf_capable_paper(self) -> None:
        scored = [
            ({"title": "A", "year": 2024, "pdf_url": None}, 0.95),
            ({"title": "B", "year": 2024, "pdf_url": None}, 0.90),
            ({"title": "C", "year": 2024, "pdf_url": "https://example.org/c.pdf"}, 0.70),
        ]
        selected = _select_ranked_papers(scored, 2, 1)
        self.assertEqual([paper["title"] for paper in selected], ["A", "C"])

    def test_section_context_uses_prefetched_section_evidence(self) -> None:
        settings = SimpleNamespace(
            agent_section_source_papers=8,
            agent_section_evidence=8,
        )
        papers = [
            {"index": 1, "title": "First", "abstract": "retrieval evidence"},
            {"index": 2, "title": "Second", "abstract": "other"},
        ]
        section = {"heading": "## Methods", "bullets": ["- Compare retrieval"]}
        prefetched = [
            {"chunk_id": "c1", "paper_index": 1, "text": "method evidence"},
            {"chunk_id": "c2", "paper_index": 2, "text": "second evidence"},
        ]
        selected_papers, selected_evidence = _section_context(
            section, papers, [], settings, prefetched_evidence=prefetched
        )
        self.assertEqual([paper["index"] for paper in selected_papers], [1, 2])
        self.assertEqual([item["chunk_id"] for item in selected_evidence], ["c1", "c2"])

    def test_semantic_scholar_paper_normalization(self) -> None:
        service = SearchService.__new__(SearchService)
        paper = service._semantic_scholar_paper(
            {
                "paperId": "s2-1",
                "title": "A RAG Paper",
                "abstract": "abstract",
                "year": 2025,
                "venue": "ACL",
                "authors": [{"name": "Ada Lovelace"}],
                "externalIds": {"DOI": "10.1234/test", "ArXiv": "2501.00001"},
                "openAccessPdf": {"url": "https://example.org/paper.pdf"},
                "citationCount": 7,
            }
        )
        self.assertEqual(paper["paper_id"], "doi:10.1234/test")
        self.assertEqual(paper["arxiv_id"], "2501.00001")
        self.assertEqual(paper["source"], "semantic_scholar")
        self.assertEqual(paper["citation_count"], 7)
        self.assertEqual(paper["pdf_url"], "https://example.org/paper.pdf")

    def test_mmr_prefers_a_diverse_second_chunk(self) -> None:
        items = [
            {"chunk_id": "a", "score": 0.9},
            {"chunk_id": "b", "score": 0.8},
            {"chunk_id": "c", "score": 0.7},
        ]
        vectors = {
            "a": [1.0, 0.0],
            "b": [0.99, 0.01],
            "c": [0.0, 1.0],
        }
        selected = _mmr_select(items, vectors, 2, 0.5)
        self.assertEqual([item["chunk_id"] for item in selected], ["a", "c"])


if __name__ == "__main__":
    unittest.main()
