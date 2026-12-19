"""Read PDFs from stdin and write text to stdout.

This process runs inside a throwaway, network-disabled container. The default
"single" protocol reads one PDF until EOF and writes plain text (used by the
per-task sandbox). The "frames" protocol keeps the container alive for a
long-lived per-user parser pool: each request is a 4-byte big-endian PDF
length followed by PDF bytes, and each response is a 1-byte status, a 4-byte
big-endian payload length, and a UTF-8 payload.
"""

from __future__ import annotations

import os
import struct
import subprocess
import sys
import tempfile
import time
from io import BytesIO
from pathlib import Path

from pypdf import PdfReader

MAX_FRAME_BYTES = 64 * 1024 * 1024


def _int_env(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default


def _bool_env(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _clean_text(text: str) -> str:
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


def _ocr_pdf(data: bytes, max_chars: int) -> str:
    languages = os.getenv("PARSER_OCR_LANGUAGES", "eng") or "eng"
    max_pages = max(1, _int_env("PARSER_OCR_MAX_PAGES", 10))
    dpi = max(100, min(400, _int_env("PARSER_OCR_DPI", 200)))
    timeout = max(10, _int_env("PARSER_OCR_TIMEOUT_SECONDS", 120))
    deadline = time.monotonic() + timeout
    parts: list[str] = []
    try:
        with tempfile.TemporaryDirectory(prefix="parser-ocr-") as directory:
            work = Path(directory)
            pdf_path = work / "input.pdf"
            pdf_path.write_bytes(data)
            prefix = work / "page"
            subprocess.run(
                [
                    "pdftoppm",
                    "-r",
                    str(dpi),
                    "-png",
                    "-f",
                    "1",
                    "-l",
                    str(max_pages),
                    str(pdf_path),
                    str(prefix),
                ],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                timeout=max(1.0, deadline - time.monotonic()),
            )
            for image in sorted(work.glob("page-*.png")):
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                result = subprocess.run(
                    ["tesseract", str(image), "stdout", "-l", languages],
                    check=True,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    timeout=max(1.0, remaining),
                )
                text = result.stdout.decode("utf-8", errors="replace")
                if text.strip():
                    parts.append(text)
                if sum(len(item) for item in parts) >= max_chars:
                    break
    except (subprocess.SubprocessError, OSError) as exc:
        sys.stderr.write(f"parser ocr skipped: {exc.__class__.__name__}\n")
    return _clean_text("\n".join(parts))


def _extract_pdf(data: bytes) -> str:
    if not data:
        raise ValueError("empty PDF input")
    max_pages = max(1, _int_env("PARSER_MAX_PAGES", 30))
    max_chars = max(1000, _int_env("PARSER_MAX_CHARS", 80000))
    reader = PdfReader(BytesIO(data), strict=False)
    if reader.is_encrypted:
        raise ValueError("encrypted PDF")
    parts: list[str] = []
    total = 0
    for index, page in enumerate(reader.pages):
        if index >= max_pages:
            break
        try:
            text = page.extract_text() or ""
        except Exception:
            text = ""
        if text:
            parts.append(text)
            total += len(text)
            if total >= max_chars:
                break
    text = "\n".join(parts)
    if _bool_env("PARSER_OCR_ENABLED", False) and len(text) < _int_env(
        "PARSER_OCR_MIN_CHARS", 800
    ):
        ocr_text = _ocr_pdf(data, max_chars)
        if len(ocr_text) > len(text):
            text = ocr_text
    return text


def _read_exact(stream, size: int) -> bytes:
    data = stream.read(size)
    if len(data) != size:
        raise EOFError
    return data


def _write_frame(stream, status: int, payload: bytes) -> None:
    stream.write(struct.pack("!BI", status, len(payload)))
    stream.write(payload)
    stream.flush()


def serve_frames() -> None:
    source = sys.stdin.buffer
    target = sys.stdout.buffer
    while True:
        header = source.read(4)
        if not header:
            return
        if len(header) != 4:
            raise EOFError
        length = int.from_bytes(header, "big")
        if length <= 0 or length > MAX_FRAME_BYTES:
            _write_frame(target, 1, b"invalid frame length")
            return
        try:
            data = _read_exact(source, length)
        except EOFError:
            return
        try:
            text = _extract_pdf(data)
            _write_frame(target, 0, text.encode("utf-8", errors="ignore"))
        except Exception as exc:
            _write_frame(target, 1, f"{type(exc).__name__}".encode("ascii", errors="ignore"))


def main() -> None:
    if os.getenv("PARSER_PROTOCOL", "single").strip().lower() == "frames":
        serve_frames()
        return
    data = sys.stdin.buffer.read()
    sys.stdout.buffer.write(_extract_pdf(data).encode("utf-8", errors="ignore"))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sys.stderr.write(f"parser error: {type(exc).__name__}\n")
        sys.exit(1)
