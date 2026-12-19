from __future__ import annotations

import unittest

from app.nodes import _select_fulltext_chunks, _split_fulltext_sections


class FulltextSectionTest(unittest.TestCase):
    def test_sections_are_split_by_scientific_headings(self) -> None:
        text = """Title page text
Abstract
This is the abstract.
1. Introduction
This is the introduction.
2.1 Methods
We used retrieval augmented generation.
Results
Accuracy improved.
Discussion
There are limitations.
"""
        sections = _split_fulltext_sections(text)
        names = [name for name, _ in sections]

        self.assertIn("fulltext:abstract", names)
        self.assertIn("fulltext:introduction", names)
        self.assertIn("fulltext:methods", names)
        self.assertIn("fulltext:results", names)
        self.assertIn("fulltext:discussion", names)

    def test_chunk_selection_keeps_section_labels(self) -> None:
        text = """Abstract
Retrieval augmented generation for literature review.
Methods
We search scientific corpora and synthesize evidence.
Results
Retrieval improved citation grounding.
"""
        chunks = _select_fulltext_chunks(
            text,
            "retrieval augmented generation literature review",
            ["retrieval", "evidence"],
            limit=3,
        )

        self.assertEqual(len(chunks), 3)
        self.assertTrue(all(len(item) == 3 for item in chunks))
        self.assertTrue(all(item[1].startswith("fulltext:") for item in chunks))


if __name__ == "__main__":
    unittest.main()
