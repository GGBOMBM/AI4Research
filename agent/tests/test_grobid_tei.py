from __future__ import annotations

import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

from app.services.pdf_text import PdfTextService


TEI = """<?xml version="1.0" encoding="UTF-8"?>
<TEI xmlns="http://www.tei-c.org/ns/1.0">
  <teiHeader><fileDesc><titleStmt><title>Test paper</title></titleStmt></fileDesc></teiHeader>
  <text>
    <front>
      <div type="abstract"><head>Abstract</head><p>This is the abstract.</p></div>
    </front>
    <body>
      <div><head>1 Introduction</head><p>Introduction paragraph.</p>
        <div><head>1.1 Background</head><p>Background paragraph.</p></div>
      </div>
      <div><head>II. Methods</head><p>Method paragraph.</p>
        <figure><head>Figure 1</head><figDesc>Figure caption.</figDesc></figure>
      </div>
      <div><head>3. Results</head><p>Result paragraph.</p></div>
      <div><head>4 Discussion</head><p>Discussion paragraph.</p></div>
    </body>
  </text>
</TEI>"""


class GrobidTeiTest(unittest.TestCase):
    def test_tei_sections_are_rendered_with_parseable_headings(self) -> None:
        service = PdfTextService(SimpleNamespace())
        text = service._parse_grobid_tei(TEI)

        self.assertIn("Abstract\n\nThis is the abstract.", text)
        self.assertIn("Introduction\n\nIntroduction paragraph.", text)
        self.assertIn("Background\n\nBackground paragraph.", text)
        self.assertIn("Methods\n\nMethod paragraph.", text)
        self.assertIn("Results\n\nResult paragraph.", text)
        self.assertIn("Discussion\n\nDiscussion paragraph.", text)
        self.assertIn("Figure 1", text)
        self.assertIn("Figure caption.", text)

    def test_parse_failure_is_not_silently_treated_as_text(self) -> None:
        service = PdfTextService(SimpleNamespace())
        with self.assertRaises(Exception):
            service._parse_grobid_tei("not xml")


class GrobidClientTest(unittest.IsolatedAsyncioTestCase):
    async def test_http_client_sends_pdf_and_parses_tei_sections(self) -> None:
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                self.rfile.read(length)
                payload = TEI.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/xml; charset=utf-8")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *args: object) -> None:
                return

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            service = PdfTextService(
                SimpleNamespace(
                    agent_grobid_url=f"http://127.0.0.1:{server.server_port}",
                    agent_grobid_timeout_seconds=10,
                )
            )
            text = await service._extract_grobid_text(b"%PDF-1.4 fake")
            self.assertIn("Methods", text)
            self.assertIn("This is the abstract.", text)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
