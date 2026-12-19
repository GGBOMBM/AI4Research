from __future__ import annotations

import atexit
import hashlib
import logging
import os
import queue
import re
import socket
import struct
import subprocess
import threading
import time
from dataclasses import dataclass

logger = logging.getLogger(__name__)


def parser_env(settings) -> list[str]:
    """Environment passed to both one-shot and persistent parser containers."""
    return [
        f"PARSER_MAX_PAGES={getattr(settings, 'agent_fulltext_max_pages', 30)}",
        f"PARSER_MAX_CHARS={getattr(settings, 'agent_fulltext_max_chars', 80000)}",
        (
            f"PARSER_OCR_ENABLED="
            f"{'1' if getattr(settings, 'agent_ocr_enabled', False) else '0'}"
        ),
        f"PARSER_OCR_LANGUAGES={getattr(settings, 'agent_ocr_languages', 'eng') or 'eng'}",
        f"PARSER_OCR_MIN_CHARS={getattr(settings, 'agent_ocr_min_text_chars', 800)}",
        f"PARSER_OCR_MAX_PAGES={getattr(settings, 'agent_ocr_max_pages', 10)}",
        f"PARSER_OCR_DPI={getattr(settings, 'agent_ocr_dpi', 200)}",
        (
            "PARSER_OCR_TIMEOUT_SECONDS="
            f"{getattr(settings, 'agent_ocr_timeout_seconds', 120)}"
        ),
    ]


def _sanitize(value: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_.-]", "-", value)


def _read_exact(stream, size: int) -> bytes:
    data = stream.read(size)
    if len(data) != size:
        raise EOFError
    return data


@dataclass
class _Worker:
    process: subprocess.Popen
    queue: queue.Queue
    reader: threading.Thread
    stderr: bytearray
    last_used: float
    name: str


class ParserSandboxPool:
    """One long-lived stdin/stdout parser container per user.

    The container runs ``parser.py`` in frame mode. Requests are serialized
    per user; the container is reused until idle for the configured TTL or the
    Agent shuts down. ``docker run --rm`` plus EOF on the pipe ensures the
    container is removed when the parent process exits.
    """

    def __init__(self, settings) -> None:
        self.settings = settings
        self._lock = threading.RLock()
        self._workers: dict[int, _Worker] = {}
        self._user_locks: dict[int, threading.Lock] = {}
        self._stop = threading.Event()
        self._timeout = float(getattr(settings, "agent_parser_timeout_seconds", 120))
        self._idle_seconds = float(
            getattr(settings, "agent_parser_pool_idle_seconds", 1800)
        )
        self._instance_id = _sanitize(
            getattr(settings, "agent_instance_id", "")
            or f"{socket.gethostname()}-{os.getpid()}"
        )[:48]
        interval = max(15.0, min(60.0, self._idle_seconds / 4))
        self._cleanup_thread = threading.Thread(
            target=self._cleanup_loop,
            args=(interval,),
            name="parser-pool-cleanup",
            daemon=True,
        )
        self._cleanup_thread.start()
        atexit.register(self.close)

    def extract(self, data: bytes, user_id: int) -> str:
        user_key = int(user_id)
        with self._lock:
            user_lock = self._user_locks.setdefault(user_key, threading.Lock())
        with user_lock:
            worker = self._worker_for(user_key)
            worker.last_used = time.monotonic()
            try:
                worker.process.stdin.write(struct.pack("!I", len(data)))
                worker.process.stdin.write(data)
                worker.process.stdin.flush()
            except (BrokenPipeError, OSError) as exc:
                self._discard(user_key, worker)
                raise RuntimeError("parser container is not writable") from exc
            try:
                response = worker.queue.get(timeout=self._timeout)
            except queue.Empty as exc:
                self._discard(user_key, worker)
                raise RuntimeError("PDF parser sandbox timed out") from exc
            if response is None:
                stderr = bytes(worker.stderr)[-300:].decode("utf-8", errors="replace")
                self._discard(user_key, worker)
                raise RuntimeError("PDF parser container exited" + (f": {stderr}" if stderr else ""))
            status, payload = response
            worker.last_used = time.monotonic()
            if status != 0:
                raise RuntimeError(
                    "PDF parser failed: " + payload.decode("utf-8", errors="replace")
                )
            return payload.decode("utf-8", errors="ignore")

    def close(self) -> None:
        self._stop.set()
        with self._lock:
            workers = list(self._workers.values())
            self._workers.clear()
        for worker in workers:
            self._terminate(worker)

    def _worker_for(self, user_id: int) -> _Worker:
        with self._lock:
            worker = self._workers.get(user_id)
        if worker is not None and worker.process.poll() is None:
            return worker
        if worker is not None:
            self._discard(user_id, worker)
        worker = self._start_worker(user_id)
        with self._lock:
            self._workers[user_id] = worker
        return worker

    def _start_worker(self, user_id: int) -> _Worker:
        name = f"ai4r-parser-u{user_id}-{self._instance_id}-{os.getpid()}"
        name = _sanitize(name)
        if len(name) > 63:
            digest = hashlib.sha1(name.encode("utf-8")).hexdigest()[:12]
            name = name[:50] + "-" + digest
        command = [
            getattr(self.settings, "agent_parser_docker_path", "docker"),
            "run",
            "--rm",
            "-i",
            "--name",
            name,
            "--network",
            "none",
            "--read-only",
            "--tmpfs",
            "/tmp:rw,noexec,nosuid,size=64m",
            "--memory",
            f"{getattr(self.settings, 'agent_parser_memory_mb', 512)}m",
            "--pids-limit",
            str(getattr(self.settings, "agent_parser_pids_limit", 128)),
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "--user",
            "65534:65534",
            "--label",
            f"ai4r.user_id={user_id}",
            "--label",
            "ai4r.task_id=per-user-pool",
            "--label",
            "ai4r.parser_pool=per_user",
            "--label",
            f"ai4r.instance_id={self._instance_id}",
            "-e",
            "PARSER_PROTOCOL=frames",
        ]
        for item in parser_env(self.settings):
            command.extend(["-e", item])
        command.append(getattr(self.settings, "agent_parser_image", "ai4research-pdf-parser:local"))
        logger.info("Starting per-user parser container for user %s", user_id)
        process = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        responses: queue.Queue = queue.Queue()
        stderr = bytearray()
        reader = threading.Thread(
            target=self._read_responses,
            args=(process, responses),
            name=f"parser-reader-u{user_id}",
            daemon=True,
        )
        drain = threading.Thread(
            target=self._drain_stderr,
            args=(process, stderr),
            name=f"parser-stderr-u{user_id}",
            daemon=True,
        )
        reader.start()
        drain.start()
        return _Worker(
            process=process,
            queue=responses,
            reader=reader,
            stderr=stderr,
            last_used=time.monotonic(),
            name=name,
        )

    @staticmethod
    def _read_responses(process: subprocess.Popen, responses: queue.Queue) -> None:
        try:
            while True:
                header = process.stdout.read(5)
                if len(header) < 5:
                    break
                status, length = struct.unpack("!BI", header)
                payload = _read_exact(process.stdout, length)
                responses.put((status, payload))
        except Exception:
            logger.exception("Parser pool response reader failed")
        finally:
            responses.put(None)

    @staticmethod
    def _drain_stderr(process: subprocess.Popen, target: bytearray) -> None:
        try:
            for chunk in iter(lambda: process.stderr.read(4096), b""):
                target.extend(chunk)
                if len(target) > 4096:
                    del target[:-4096]
        except Exception:
            return

    def _discard(self, user_id: int, worker: _Worker) -> None:
        with self._lock:
            if self._workers.get(user_id) is worker:
                self._workers.pop(user_id, None)
        self._terminate(worker)

    @staticmethod
    def _terminate(worker: _Worker) -> None:
        process = worker.process
        try:
            if process.stdin:
                process.stdin.close()
        except OSError:
            pass
        try:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            try:
                process.kill()
            except OSError:
                pass
        for stream in (process.stdout, process.stderr):
            try:
                if stream:
                    stream.close()
            except OSError:
                pass

    def _cleanup_loop(self, interval: float) -> None:
        while not self._stop.wait(interval):
            self._cleanup_idle()

    def _cleanup_idle(self) -> None:
        now = time.monotonic()
        with self._lock:
            candidates = list(self._workers.items())
        for user_id, worker in candidates:
            if now - worker.last_used < self._idle_seconds:
                continue
            with self._lock:
                user_lock = self._user_locks.get(user_id)
            if user_lock is None or not user_lock.acquire(blocking=False):
                continue
            try:
                with self._lock:
                    current = self._workers.get(user_id)
                if current is worker and time.monotonic() - worker.last_used >= self._idle_seconds:
                    logger.info("Stopping idle per-user parser container for user %s", user_id)
                    self._discard(user_id, worker)
            finally:
                user_lock.release()
