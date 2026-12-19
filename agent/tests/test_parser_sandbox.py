from __future__ import annotations

import subprocess
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from app.services.pdf_text import PdfTextService


class ParserSandboxTest(unittest.TestCase):
    def service(self, ocr: bool = False) -> PdfTextService:
        settings = SimpleNamespace(
            agent_parser_sandbox_enabled=True,
            agent_parser_image="ai4research-pdf-parser:local",
            agent_parser_docker_path="docker",
            agent_parser_timeout_seconds=60,
            agent_parser_memory_mb=512,
            agent_parser_pids_limit=128,
            agent_fulltext_max_pages=30,
            agent_fulltext_max_chars=80000,
            agent_ocr_enabled=ocr,
            agent_ocr_languages="eng",
            agent_ocr_min_text_chars=800,
            agent_ocr_max_pages=10,
            agent_ocr_dpi=200,
            agent_ocr_timeout_seconds=120,
        )
        return PdfTextService(settings)

    def test_container_is_networkless_readonly_and_scoped(self) -> None:
        service = self.service()
        completed = subprocess.CompletedProcess(
            args=["docker"],
            returncode=0,
            stdout=b"Extracted text",
            stderr=b"",
        )
        with patch("app.services.pdf_text.subprocess.run", return_value=completed) as run:
            text = service._extract_text_sandboxed(b"%PDF-1.4 fake", 17, "task-1")

        self.assertEqual(text, "Extracted text")
        command = run.call_args.args[0]
        self.assertIn("--network", command)
        network_index = command.index("--network")
        self.assertEqual(command[network_index + 1], "none")
        self.assertIn("--read-only", command)
        self.assertIn("--cap-drop", command)
        self.assertIn("ai4r.user_id=17", command)
        self.assertIn("ai4r.task_id=task-1", command)
        self.assertIn("PARSER_MAX_PAGES=30", command)
        self.assertIn("PARSER_MAX_CHARS=80000", command)
        self.assertIn("PARSER_OCR_ENABLED=0", command)
        self.assertEqual(run.call_args.kwargs["input"], b"%PDF-1.4 fake")

    def test_ocr_flags_are_forwarded_into_the_container(self) -> None:
        service = self.service(ocr=True)
        completed = subprocess.CompletedProcess(
            args=["docker"],
            returncode=0,
            stdout=b"OCR text",
            stderr=b"",
        )
        with patch("app.services.pdf_text.subprocess.run", return_value=completed) as run:
            service._extract_text_sandboxed(b"%PDF-1.4 fake", 17, "task-1")

        command = run.call_args.args[0]
        self.assertIn("PARSER_OCR_ENABLED=1", command)
        self.assertIn("PARSER_OCR_LANGUAGES=eng", command)
        self.assertIn("PARSER_OCR_MAX_PAGES=10", command)
        self.assertIn("PARSER_OCR_DPI=200", command)

    def test_failed_container_raises_pdf_text_error(self) -> None:
        service = self.service()
        failed = subprocess.CompletedProcess(
            args=["docker"],
            returncode=1,
            stdout=b"",
            stderr=b"parser error",
        )
        with patch("app.services.pdf_text.subprocess.run", return_value=failed):
            with self.assertRaises(Exception):
                service._extract_text_sandboxed(b"%PDF-1.4 fake", 17, "task-1")


if __name__ == "__main__":
    unittest.main()
