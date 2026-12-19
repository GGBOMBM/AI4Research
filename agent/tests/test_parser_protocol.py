from __future__ import annotations

import io
import os
import struct
import subprocess
import sys
import unittest
from pathlib import Path

from pypdf import PdfWriter


def _read_exact(stream, size: int) -> bytes:
    data = stream.read(size)
    if len(data) != size:
        raise AssertionError("stream closed early")
    return data


def _read_response(process: subprocess.Popen) -> tuple[int, bytes]:
    header = _read_exact(process.stdout, 5)
    status, length = struct.unpack("!BI", header)
    return status, _read_exact(process.stdout, length)


def _send(process: subprocess.Popen, payload: bytes) -> None:
    process.stdin.write(struct.pack("!I", len(payload)))
    process.stdin.write(payload)
    process.stdin.flush()


class ParserProtocolTest(unittest.TestCase):
    def test_frame_protocol_survives_parse_errors_and_reuses_process(self) -> None:
        parser = Path(__file__).resolve().parents[1] / "parser" / "parser.py"
        env = dict(os.environ)
        env["PARSER_PROTOCOL"] = "frames"
        env["PARSER_OCR_ENABLED"] = "0"
        process = subprocess.Popen(
            [sys.executable, str(parser)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
        )
        try:
            blank = PdfWriter()
            blank.add_blank_page(width=72, height=72)
            buffer = io.BytesIO()
            blank.write(buffer)
            _send(process, buffer.getvalue())
            status, payload = _read_response(process)
            self.assertEqual(status, 0)
            self.assertEqual(payload, b"")

            _send(process, b"not a pdf")
            status, payload = _read_response(process)
            self.assertEqual(status, 1)
            self.assertIn(b"Pdf", payload)

            _send(process, buffer.getvalue())
            status, payload = _read_response(process)
            self.assertEqual(status, 0)
            process.stdin.close()
            self.assertEqual(process.wait(timeout=10), 0)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=5)


if __name__ == "__main__":
    unittest.main()
