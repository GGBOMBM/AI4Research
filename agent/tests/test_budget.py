from __future__ import annotations

import unittest
from types import SimpleNamespace

from app.errors import BudgetError
from app.nodes import _budget_summary, _enforce_token_budget


class BudgetTest(unittest.TestCase):
    def settings(self, limit: int) -> SimpleNamespace:
        return SimpleNamespace(agent_token_budget=limit)

    def state(self, tokens: int) -> dict:
        return {
            "model_usage": {
                "query_expand": {"usage": {"total_tokens": tokens // 2}},
                "outline": {"usage": {"total_tokens": tokens - tokens // 2}},
            }
        }

    def test_budget_summary_totals_chat_usage(self) -> None:
        summary = _budget_summary(self.state(900), self.settings(1000))

        self.assertEqual(summary["total_tokens"], 900)
        self.assertEqual(summary["token_limit"], 1000)
        self.assertFalse(summary["exceeded"])

    def test_budget_blocks_when_limit_reached(self) -> None:
        with self.assertRaises(BudgetError):
            _enforce_token_budget(self.state(1000), self.settings(1000))

    def test_zero_budget_disables_limit(self) -> None:
        _enforce_token_budget(self.state(10_000), self.settings(0))


if __name__ == "__main__":
    unittest.main()
