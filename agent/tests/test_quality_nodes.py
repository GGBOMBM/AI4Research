from __future__ import annotations

import json
import unittest
from types import SimpleNamespace

from app.nodes import _parse_outline_sections, _review_outline, confirm_outline_node
from app.services.model_gateway import ChatResult


class FakeQualityModel:
    def __init__(self, review_content: str, chat_content: str = "# Revised Outline"):
        self.review_content = review_content
        self.chat_content = chat_content

    async def fast_review_chat(self, messages, **kwargs):
        return ChatResult(
            content=self.review_content,
            usage={"total_tokens": 5},
            finish_reason="stop",
            model="fake-fast-reviewer",
        )

    async def review_chat(self, messages, **kwargs):
        return ChatResult(
            content=self.review_content,
            usage={"total_tokens": 7},
            finish_reason="stop",
            model="fake-reviewer",
        )

    async def chat(self, messages, **kwargs):
        return ChatResult(
            content=self.chat_content,
            usage={"total_tokens": 11},
            finish_reason="stop",
            model="fake-writer",
        )


class QualityNodeTest(unittest.IsolatedAsyncioTestCase):
    def test_outline_sections_preserve_title_and_bullets(self):
        title, sections = _parse_outline_sections(
            "# Review\n\n## Background\n- First\n- Second\n\n## Methods\n- Compare"
        )
        self.assertEqual(title, "# Review")
        self.assertEqual([section["heading"] for section in sections], ["## Background", "## Methods"])
        self.assertEqual(sections[0]["bullets"], ["- First", "- Second"])

    async def test_review_outline_auto_accepts_without_revision(self):
        model = FakeQualityModel(
            json.dumps({"approved": True, "overall_score": 0.9, "issues": []})
        )
        ctx = SimpleNamespace(
            settings=SimpleNamespace(
                agent_token_budget=0,
                reviewer_llm_model="fake-reviewer",
                llm_chat_model="fake-writer",
            ),
            model=model,
        )
        outline, report, warnings = await _review_outline(
            "Question", ["keyword"], "# Original", ctx, {}
        )
        self.assertEqual(outline, "# Original")
        self.assertTrue(report["approved"])
        self.assertFalse(report["revised"])
        self.assertEqual(warnings, [])

    async def test_auto_confirm_skips_human_interrupt(self):
        class FakeRun:
            events = []

            def emit(self, **kwargs):
                self.events.append(kwargs)

        model = FakeQualityModel(
            json.dumps({"approved": True, "overall_score": 0.9, "issues": []})
        )
        ctx = SimpleNamespace(
            settings=SimpleNamespace(
                agent_auto_confirm_outline=True,
                agent_token_budget=0,
                reviewer_llm_model="fake-reviewer",
                llm_chat_model="fake-writer",
                agent_outline_max_chars=8000,
            ),
            model=model,
        )
        run = FakeRun()
        result = await confirm_outline_node(
            {"outline": "# Outline\n\n## Section\n- Point", "question": "Question", "keywords": []},
            run,
            ctx,
        )
        self.assertTrue(result["outline"].startswith("# Outline"))
        self.assertTrue(result["outline_review"]["approved"])
        self.assertTrue(any(event.get("data", {}).get("auto_confirmed") for event in run.events))

    async def test_review_outline_revises_when_reviewer_rejects(self):
        model = FakeQualityModel(
            json.dumps(
                {
                    "approved": False,
                    "overall_score": 0.4,
                    "issues": [{"severity": "high", "comment": "Missing limitations"}],
                }
            ),
            "# Revised\n\n## Limitations\n- Add evidence limits",
        )
        ctx = SimpleNamespace(
            settings=SimpleNamespace(
                agent_token_budget=0,
                reviewer_llm_model="fake-reviewer",
                llm_chat_model="fake-writer",
            ),
            model=model,
        )
        outline, report, warnings = await _review_outline(
            "Question", ["keyword"], "# Original", ctx, {}
        )
        self.assertTrue(outline.startswith("# Revised"))
        self.assertTrue(report["revised"])
        self.assertTrue(any("自动审稿未通过" in warning for warning in warnings))


if __name__ == "__main__":
    unittest.main()
