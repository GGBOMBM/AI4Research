from __future__ import annotations

import unittest
from types import SimpleNamespace

from app.nodes import _reference_limit
from app.services.search import search_result_counts


class ReferenceLimitTest(unittest.TestCase):
    def limit(self, options=None, default: int = 6) -> int:
        run = SimpleNamespace(options=options or {})
        settings = SimpleNamespace(agent_max_papers=default)
        return _reference_limit(run, settings)

    def test_uses_global_default_when_task_does_not_override(self) -> None:
        self.assertEqual(self.limit(), 6)
        self.assertEqual(self.limit(default=9), 9)

    def test_task_override_accepts_int_and_string(self) -> None:
        self.assertEqual(self.limit({"reference_count": 10}), 10)
        self.assertEqual(self.limit({"reference_count": "4"}), 4)
        self.assertEqual(self.limit({"max_references": 8}), 8)

    def test_task_override_clamps_to_safe_range(self) -> None:
        self.assertEqual(self.limit({"reference_count": 1}), 2)
        self.assertEqual(self.limit({"reference_count": 99}), 99)
        self.assertEqual(self.limit({"reference_count": 200}), 200)
        self.assertEqual(self.limit({"reference_count": 201}), 200)

    def test_invalid_task_override_falls_back_to_default(self) -> None:
        self.assertEqual(self.limit({"reference_count": "abc"}), 6)
        self.assertEqual(self.limit({"reference_count": None}), 6)

    def test_search_budget_scales_for_large_reference_targets(self) -> None:
        self.assertEqual(search_result_counts(None), (4, 3, 3))
        self.assertEqual(search_result_counts(16), (4, 3, 3))
        self.assertEqual(search_result_counts(17), (9, 5, 5))
        self.assertEqual(search_result_counts(200), (100, 50, 50))


if __name__ == "__main__":
    unittest.main()
