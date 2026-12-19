from __future__ import annotations

import asyncio
import ipaddress
import logging
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from io import BytesIO
from pathlib import Path
from urllib.parse import urlparse
from xml.etree import ElementTree as ET

import httpx
from pypdf import PdfReader

from ..config import Settings
from .parser_pool import ParserSandboxPool, parser_env

logger = logging.getLogger(__name__)

REFERENCE_HEADING_RE = re.compile(
    r"(?im)^\s{0,3}(?:references|bibliography|参考文献)\s*$"
)
GROBID_HEADING_PREFIX_RE = re.compile(r"^\s*(?:\d+(?:\.\d+)*\.?|[IVXLCDM]+\.)\s*", re.IGNORECASE)
GROBID_HEADING_ALIASES = {
    "abstract": "Abstract",
    "introduction": "Introduction",
    "background": "Background",
    "related work": "Related Work",
    "literature review": "Literature Review",
    "method": "Methods",
    "methods": "Methods",
    "methodology": "Methodology",
    "materials and methods": "Materials and Methods",
    "data and methods": "Data and Methods",
    "result": "Results",
    "results": "Results",
    "findings": "Findings",
    "discussion": "Discussion",
    "limitation": "Limitations",
    "limitations": "Limitations",
    "conclusion": "Conclusion",
    "conclusions": "Conclusion",
    "future work": "Future Work",
}


class PdfTextError(Exception):
    """A PDF could not be downloaded, parsed, or did not contain usable text."""


class PdfTextService:
    """Best-effort open-access PDF download and text extraction."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.user_agent = "AI4Research/0.1 (academic literature research agent)"
        self._parser_pool: ParserSandboxPool | None = None
        self._parser_pool_lock = threading.Lock()
        if getattr(settings, "agent_parser_sandbox_enabled", False) and getattr(
            settings, "agent_ocr_enabled", False
        ):
            logger.info(
                "Parser sandbox enabled: OCR fallback runs inside the isolated parser container"
            )

    def _get_parser_pool(self) -> ParserSandboxPool:
        if self._parser_pool is None:
            with self._parser_pool_lock:
                if self._parser_pool is None:
                    self._parser_pool = ParserSandboxPool(self.settings)
        return self._parser_pool

    async def fetch_text(
        self,
        url: str,
        *,
        user_id: int | None = None,
        task_id: str | None = None,
    ) -> str:
        url = str(url or "").strip()
        await self._validate_public_url(url)
        headers = {
            "User-Agent": self.user_agent,
            "Accept": "application/pdf,application/octet-stream;q=0.8,*/*;q=0.1",
        }
        timeout = httpx.Timeout(float(self.settings.agent_fulltext_timeout_seconds), connect=10.0)
        max_bytes = self.settings.agent_fulltext_max_bytes
        try:
            async with httpx.AsyncClient(
                timeout=timeout,
                follow_redirects=True,
                headers=headers,
            ) as client:
                async with client.stream("GET", url) as response:
                    if response.status_code != 200:
                        raise PdfTextError(f"PDF HTTP {response.status_code}")
                    await self._validate_public_url(str(response.url))
                    data = bytearray()
                    async for chunk in response.aiter_bytes():
                        data.extend(chunk)
                        if len(data) > max_bytes:
                            raise PdfTextError("PDF 超过大小限制")
        except PdfTextError:
            raise
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise PdfTextError(f"PDF download failed: {exc.__class__.__name__}") from exc

        if not bytes(data[:5]).startswith(b"%PDF-"):
            raise PdfTextError("response is not a PDF")
        if self.settings.agent_grobid_url:
            grobid_text = await self._extract_grobid_text(bytes(data))
            if len(grobid_text) >= 300:
                logger.info(
                    "GROBID extracted %s characters from PDF %s",
                    len(grobid_text),
                    url[:160],
                )
                return self._clean_text(grobid_text)[: self.settings.agent_fulltext_max_chars]
        if self.settings.agent_parser_sandbox_enabled:
            text = await asyncio.to_thread(
                self._extract_text_sandboxed,
                bytes(data),
                user_id,
                task_id,
            )
        else:
            try:
                text = await asyncio.to_thread(self._extract_text, bytes(data))
            except PdfTextError:
                if not self.settings.agent_ocr_enabled:
                    raise
                text = ""
            if (
                self.settings.agent_ocr_enabled
                and len(text) < self.settings.agent_ocr_min_text_chars
            ):
                ocr_text = await asyncio.to_thread(self._ocr_pdf, bytes(data))
                if len(ocr_text) > len(text):
                    logger.info(
                        "OCR replaced sparse PDF text with %s characters from %s",
                        len(ocr_text),
                        url[:160],
                    )
                    text = ocr_text
        if len(text) < 300:
            raise PdfTextError("PDF text is too short")
        logger.info("Extracted %s characters from PDF %s", len(text), url[:160])
        return text

    async def _validate_public_url(self, url: str) -> None:
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise PdfTextError("invalid PDF URL")
        host = parsed.hostname.lower()
        if host == "localhost" or host.endswith(".local") or host.endswith(".internal"):
            raise PdfTextError("PDF URL targets a local host")
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            # Hostnames are accepted; the environment may use a transparent proxy
            # whose DNS answers are not public IPs. URLs come from curated academic
            # metadata APIs, not directly from the browser.
            return
        if not address.is_global:
            raise PdfTextError("PDF URL targets a non-public address")

    async def _extract_grobid_text(self, data: bytes) -> str:
        base_url = self.settings.agent_grobid_url
        if not base_url:
            return ""
        url = base_url + "/api/processFulltextDocument"
        timeout = httpx.Timeout(float(self.settings.agent_grobid_timeout_seconds), connect=10.0)
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                response = await client.post(
                    url,
                    params={
                        "consolidateHeader": "0",
                        "consolidateCitations": "0",
                        "includeRawCitations": "0",
                    },
                    files={"input": ("paper.pdf", data, "application/pdf")},
                    headers={"Accept": "application/xml"},
                )
                response.raise_for_status()
            return await asyncio.to_thread(self._parse_grobid_tei, response.text)
        except httpx.HTTPError as exc:
            logger.warning("GROBID request failed for PDF: %s", exc.__class__.__name__)
        except (ET.ParseError, ValueError) as exc:
            logger.warning("GROBID returned invalid TEI XML: %s", exc.__class__.__name__)
        except Exception as exc:
            logger.warning("GROBID parsing failed: %s", exc.__class__.__name__)
        return ""

    def _parse_grobid_tei(self, xml_text: str) -> str:
        root = ET.fromstring(xml_text.encode("utf-8"))

        def local_name(tag: str) -> str:
            return tag.rsplit("}", 1)[-1]

        def clean(value: str) -> str:
            return re.sub(r"\s+", " ", value or "").strip()

        def element_text(element: ET.Element) -> str:
            return clean(" ".join(element.itertext()))

        def normalize_heading(value: str) -> str:
            stripped = GROBID_HEADING_PREFIX_RE.sub("", clean(value)).strip().rstrip(":")
            key = re.sub(r"\s+", " ", stripped.lower())
            return GROBID_HEADING_ALIASES.get(key, stripped)

        lines: list[str] = []
        abstract = next((element for element in root.iter() if local_name(element.tag) == "abstract"), None)
        if abstract is None:
            abstract = next(
                (
                    element
                    for element in root.iter()
                    if local_name(element.tag) == "div"
                    and str(element.attrib.get("type") or "").lower() == "abstract"
                ),
                None,
            )
        if abstract is not None:
            abstract_paragraphs = [
                element_text(element)
                for element in abstract.iter()
                if local_name(element.tag) == "p" and element_text(element)
            ]
            if abstract_paragraphs:
                lines.append("Abstract")
                lines.extend(abstract_paragraphs)

        body = next((element for element in root.iter() if local_name(element.tag) == "body"), None)
        if body is not None:
            def render_div(div: ET.Element) -> list[str]:
                rendered: list[str] = []
                head = next((child for child in div if local_name(child.tag) == "head"), None)
                if head is not None:
                    heading = normalize_heading(element_text(head))
                    if heading:
                        rendered.append(heading)
                for child in div:
                    tag = local_name(child.tag)
                    if tag == "p":
                        paragraph = element_text(child)
                        if paragraph:
                            rendered.append(paragraph)
                    elif tag == "div":
                        rendered.extend(render_div(child))
                    elif tag in {"figure", "table"}:
                        for caption in child.iter():
                            if local_name(caption.tag) not in {"figDesc", "head"}:
                                continue
                            text = element_text(caption)
                            if text:
                                rendered.append(text)
                return rendered

            body_sections = [child for child in body if local_name(child.tag) == "div"]
            if body_sections:
                for section in body_sections:
                    lines.extend(render_div(section))
            else:
                lines.extend(
                    element_text(element)
                    for element in body.iter()
                    if local_name(element.tag) == "p" and element_text(element)
                )
        # Drop consecutive duplicate lines (e.g. repeated abstract headings) without
        # discarding repeated short paragraphs elsewhere.
        deduped: list[str] = []
        for line in lines:
            if deduped and deduped[-1] == line:
                continue
            deduped.append(line)
        return "\n\n".join(deduped).strip()

    def _extract_text_sandboxed(
        self,
        data: bytes,
        user_id: int | None,
        task_id: str | None,
    ) -> str:
        if (
            getattr(self.settings, "agent_parser_pool_enabled", False)
            and user_id is not None
        ):
            try:
                return self._get_parser_pool().extract(data, int(user_id))
            except Exception as exc:
                logger.warning(
                    "Per-user parser pool failed for user %s, falling back to one-shot container: %s: %s",
                    user_id,
                    exc.__class__.__name__,
                    exc,
                )
        docker = self.settings.agent_parser_docker_path
        label_task = str(task_id or "unknown").replace("\n", " ")[:64]
        command = [
            docker,
            "run",
            "--rm",
            "-i",
            "--network",
            "none",
            "--read-only",
            "--tmpfs",
            "/tmp:rw,noexec,nosuid,size=64m",
            "--memory",
            f"{self.settings.agent_parser_memory_mb}m",
            "--pids-limit",
            str(self.settings.agent_parser_pids_limit),
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "--user",
            "65534:65534",
            "--label",
            f"ai4r.user_id={int(user_id or 0)}",
            "--label",
            f"ai4r.task_id={label_task}",
        ]
        for item in parser_env(self.settings):
            command.extend(["-e", item])
        command.append(self.settings.agent_parser_image)
        try:
            result = subprocess.run(
                command,
                input=data,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=float(self.settings.agent_parser_timeout_seconds),
                check=False,
            )
        except FileNotFoundError as exc:
            raise PdfTextError("PDF parser sandbox is unavailable") from exc
        except subprocess.TimeoutExpired as exc:
            raise PdfTextError("PDF parser sandbox timed out") from exc
        if result.returncode != 0:
            stderr = (result.stderr or b"").decode("utf-8", errors="replace").strip()
            logger.warning(
                "Parser sandbox failed with code %s: %s",
                result.returncode,
                stderr[-300:],
            )
            raise PdfTextError("PDF parser sandbox failed")
        return self._clean_text((result.stdout or b"").decode("utf-8", errors="ignore"))

    def _extract_text(self, data: bytes) -> str:
        try:
            reader = PdfReader(BytesIO(data), strict=False)
            if reader.is_encrypted:
                raise PdfTextError("PDF is encrypted")
            parts: list[str] = []
            total = 0
            for index, page in enumerate(reader.pages):
                if index >= self.settings.agent_fulltext_max_pages:
                    break
                try:
                    text = page.extract_text() or ""
                except Exception:
                    text = ""
                if text:
                    parts.append(text)
                    total += len(text)
                    if total >= self.settings.agent_fulltext_max_chars:
                        break
        except PdfTextError:
            raise
        except Exception as exc:
            raise PdfTextError(f"PDF parse failed: {exc.__class__.__name__}") from exc

        return self._clean_text("\n".join(parts))

    def _ocr_pdf(self, data: bytes) -> str:
        tesseract = self._find_tool(self.settings.agent_ocr_tesseract_path, "tesseract", True)
        pdftoppm = self._find_tool(self.settings.agent_ocr_pdftoppm_path, "pdftoppm", False)
        if not tesseract or not pdftoppm:
            logger.warning("OCR enabled but tesseract/pdftoppm is unavailable")
            return ""
        timeout = float(self.settings.agent_ocr_timeout_seconds)
        deadline = time.monotonic() + timeout
        try:
            with tempfile.TemporaryDirectory(prefix="ai4research-ocr-") as directory:
                work = Path(directory)
                pdf_path = work / "input.pdf"
                pdf_path.write_bytes(data)
                prefix = work / "page"
                render = [
                    pdftoppm,
                    "-r",
                    str(self.settings.agent_ocr_dpi),
                    "-png",
                    "-f",
                    "1",
                    "-l",
                    str(self.settings.agent_ocr_max_pages),
                    str(pdf_path),
                    str(prefix),
                ]
                subprocess.run(
                    render,
                    check=True,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.PIPE,
                    timeout=max(1.0, deadline - time.monotonic()),
                )
                parts: list[str] = []
                tessdata = self._find_tessdata()
                for image in sorted(work.glob("page-*.png")):
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        break
                    command = [
                        tesseract,
                        str(image),
                        "stdout",
                        "-l",
                        self.settings.agent_ocr_languages,
                    ]
                    if tessdata:
                        command.extend(["--tessdata-dir", tessdata])
                    result = subprocess.run(
                        command,
                        check=True,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                        timeout=max(1.0, remaining),
                    )
                    text = result.stdout.decode("utf-8", errors="replace")
                    if text.strip():
                        parts.append(text)
                    if sum(len(item) for item in parts) >= self.settings.agent_fulltext_max_chars:
                        break
                return self._clean_text("\n".join(parts))
        except (subprocess.SubprocessError, OSError) as exc:
            logger.warning("PDF OCR failed: %s", exc.__class__.__name__)
            return ""

    def _find_tool(self, configured: str, name: str, prefer_env_bin: bool) -> str | None:
        if configured:
            path = Path(configured).expanduser()
            if path.is_file():
                return str(path)
        found = shutil.which(name)
        if found:
            return found
        if prefer_env_bin:
            # The project uses a conda environment whose Scripts directory is
            # often not on PATH when the service is launched by a daemon.
            candidates = [
                Path(sys.executable).parent / "Scripts" / "tesseract.exe",
                Path(sys.prefix) / "Scripts" / "tesseract.exe",
                Path(sys.prefix) / "Library" / "bin" / "tesseract.exe",
            ]
            for candidate in candidates:
                if candidate.is_file():
                    return str(candidate)
        return None

    def _find_tessdata(self) -> str | None:
        configured = self.settings.agent_ocr_tessdata_dir
        candidates = [
            Path(configured).expanduser() if configured else None,
            Path(sys.prefix) / "share" / "tessdata",
            Path(sys.prefix) / "Library" / "share" / "tessdata",
        ]
        for candidate in candidates:
            if candidate is not None and candidate.is_dir():
                return str(candidate)
        return None

    def _clean_text(self, text: str) -> str:
        text = text.replace("\x00", " ")
        text = text.replace("\f", "\n")
        text = re.sub(r"[ \t]+", " ", text)
        text = re.sub(r"(?<=[A-Za-z])-\s*\n\s*(?=[a-z])", "", text)
        text = re.sub(r"\n{3,}", "\n\n", text).strip()
        match = REFERENCE_HEADING_RE.search(text)
        if match and match.start() > 2000:
            text = text[:match.start()].rstrip()
        return text[: self.settings.agent_fulltext_max_chars]
