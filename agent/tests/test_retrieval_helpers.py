from __future__ import annotations

import unittest

from app.nodes import _bm25_order, _mmr_select


class RetrievalHelperTest(unittest.TestCase):
    def test_bm25_prefers_lexically_relevant_chunk(self) -> None:
        notes = [
            {"chunk_id": "a", "text": "Retrieval augmented generation improves evidence grounding."},
            {"chunk_id": "b", "text": "Cooking recipes and travel notes."},
        ]
        ranked = _bm25_order(notes, ["retrieval", "generation", "evidence"], 2)
        self.assertTrue(ranked)
        self.assertEqual(ranked[0][2]["chunk_id"], "a")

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
