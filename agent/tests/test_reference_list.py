from __future__ import annotations

import unittest

from app.nodes import _build_reference_list


class ReferenceListTest(unittest.TestCase):
    def test_reference_entries_are_separated_by_blank_lines(self) -> None:
        papers = [
            {
                "index": 1,
                "authors": ["First Author"],
                "title": "First paper",
                "venue": "Venue A",
                "year": 2024,
                "doi": "10.1/first",
                "url": None,
            },
            {
                "index": 2,
                "authors": ["Second Author"],
                "title": "Second paper",
                "venue": "Venue B",
                "year": 2025,
                "doi": "10.1/second",
                "url": None,
            },
        ]

        result = _build_reference_list(papers, chinese=False)

        self.assertTrue(result.startswith("## References\n\n[1] "))
        self.assertIn("\n\n[2] ", result)
        self.assertNotIn("https://doi.org/10.1/first [2]", result)

    def test_chinese_heading(self) -> None:
        papers = [
            {
                "index": 1,
                "authors": ["作者"],
                "title": "论文",
                "venue": "期刊",
                "year": 2024,
                "doi": "10.1/first",
                "url": None,
            }
        ]

        result = _build_reference_list(papers, chinese=True)

        self.assertTrue(result.startswith("## 参考文献\n\n[1] "))


if __name__ == "__main__":
    unittest.main()
