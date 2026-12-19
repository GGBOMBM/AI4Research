from __future__ import annotations

import asyncio
import json
import logging
import os
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any
from collections.abc import Callable
from zoneinfo import ZoneInfo

import psycopg
import redis
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.types import Command

from .config import Settings
from .errors import AgentError, BudgetError, RunConflictError, RunNotFoundError
from .graph import build_graph
from .models import SAFE_ID_RE, RunRequest
from .services.context import AgentContext

logger = logging.getLogger(__name__)

TERMINAL_STATUSES = {"COMPLETED", "FAILED", "CANCELLED"}
AWAITING_CONFIRM = "AWAITING_CONFIRM"
SHANGHAI = ZoneInfo("Asia/Shanghai")


def _now_iso() -> str:
    return datetime.now(SHANGHAI).isoformat(timespec="seconds")


class RunLease:
    """Postgres advisory lock held for the lifetime of one executing run."""

    def __init__(self, connection: Any | None, key: int | None) -> None:
        self._connection = connection
        self._key = key
        self._released = False

    def release(self) -> None:
        if self._released:
            return
        self._released = True
        connection = self._connection
        key = self._key
        self._connection = None
        if connection is None or key is None:
            return
        try:
            connection.execute("SELECT pg_advisory_unlock(%s)", (key,))
        except Exception:
            logger.warning("Failed to release run lease", exc_info=True)
        finally:
            try:
                connection.close()
            except Exception:
                pass


@dataclass
class RunState:
    run_id: str
    task_id: str
    user_id: int
    question: str
    keywords: list[str]
    options: dict[str, Any]
    status: str = "PENDING"
    events: list[dict[str, Any]] = field(default_factory=list)
    seq: int = 0
    progress: int = 0
    artifacts: list[dict[str, Any]] = field(default_factory=list)
    error: str | None = None
    created_at: str = field(default_factory=_now_iso)
    updated_at: str = field(default_factory=_now_iso)
    asyncio_task: asyncio.Task[Any] | None = field(default=None, repr=False)
    on_emit: Callable[["RunState"], None] | None = field(default=None, repr=False)
    run_lease: RunLease | None = field(default=None, repr=False, compare=False)

    def emit(
        self,
        *,
        event_type: str,
        node: str | None,
        agent: str | None,
        status: str,
        data: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        self.seq += 1
        payload = dict(data or {})
        if isinstance(payload.get("progress"), int):
            self.progress = max(0, min(100, payload["progress"]))
        self.updated_at = _now_iso()
        event = {
            "schema_version": 1,
            "run_id": self.run_id,
            "task_id": self.task_id,
            "seq": self.seq,
            "node": node,
            "agent": agent,
            "type": event_type,
            "status": status,
            "data": payload,
            "ts": self.updated_at,
        }
        self.events.append(event)
        if self.on_emit is not None:
            self.on_emit(self)
        return event

    def is_terminal(self) -> bool:
        return self.status in TERMINAL_STATUSES


class RunManager:
    """Owns runs, persists pause checkpoints, and fans out SSE events to Spring Boot."""

    def __init__(self, settings: Settings, context: AgentContext) -> None:
        self.settings = settings
        self.context = context
        self._runs_by_id: dict[str, RunState] = {}
        self._runs_by_task: dict[str, str] = {}
        self._semaphore = asyncio.Semaphore(settings.agent_max_concurrent_runs)
        self._run_store_dir = Path(settings.agent_run_store_dir)
        self._checkpoint_dir = Path(settings.agent_checkpoint_dir)
        self._run_store_dir.mkdir(parents=True, exist_ok=True)
        self._checkpoint_dir.mkdir(parents=True, exist_ok=True)
        self._checkpoint_backend = str(
            getattr(settings, "agent_checkpoint_backend", "sqlite") or "sqlite"
        ).lower()
        self._postgres_url = str(getattr(settings, "agent_postgres_url", "") or "")
        self._run_store_backend = str(
            getattr(settings, "agent_run_store_backend", "file") or "file"
        ).lower()
        self._cluster_enabled = self._checkpoint_backend == "postgres"
        self._recovery_interval = max(
            0, int(getattr(settings, "agent_recovery_scan_seconds", 0) or 0)
        )
        self._recovery_task: asyncio.Task[Any] | None = None
        self._instance_id = uuid.uuid4().hex
        self._redis_client = None
        if self._run_store_backend == "redis":
            self._redis_client = redis.Redis(
                host=str(getattr(settings, "redis_host", "localhost") or "localhost"),
                port=int(getattr(settings, "redis_port", 6379) or 6379),
                password=str(getattr(settings, "redis_password", "") or "") or None,
                db=int(getattr(settings, "redis_db", 0) or 0),
                decode_responses=True,
                socket_timeout=5,
            )
        if self._checkpoint_backend not in {"sqlite", "postgres"}:
            raise ValueError("AGENT_CHECKPOINT_BACKEND must be sqlite or postgres")
        if self._run_store_backend not in {"file", "redis"}:
            raise ValueError("AGENT_RUN_STORE_BACKEND must be file or redis")
        if self._checkpoint_backend == "postgres" and not self._postgres_url:
            raise ValueError("AGENT_POSTGRES_URL is required for the postgres Checkpointer")

    def _run_key(self, run_id: str) -> str:
        return f"ai4r:agent:run:{run_id}"

    def _run_set_key(self) -> str:
        return "ai4r:agent:runs"

    def _acquire_lease(self, run_id: str) -> RunLease | None:
        if not self._cluster_enabled:
            return RunLease(None, None)
        try:
            connection = psycopg.connect(
                self._postgres_url,
                autocommit=True,
                connect_timeout=10,
            )
            key = int(
                connection.execute(
                    "SELECT hashtextextended(%s, 0)",
                    (f"ai4r:agent:run:{run_id}",),
                ).fetchone()[0]
            )
            acquired = bool(
                connection.execute(
                    "SELECT pg_try_advisory_lock(%s)",
                    (key,),
                ).fetchone()[0]
            )
            if not acquired:
                connection.close()
                return None
            return RunLease(connection, key)
        except Exception:
            logger.exception("Failed to acquire execution lease for run %s", run_id)
            return None

    def _release_lease(self, run: RunState) -> None:
        lease = run.run_lease
        run.run_lease = None
        if lease is not None:
            lease.release()

    def _run_ids(self) -> list[str]:
        ids: set[str] = set()
        if self._redis_client is not None:
            try:
                ids.update(self._redis_client.smembers(self._run_set_key()))
            except Exception:
                logger.warning("Failed to list runs from Redis", exc_info=True)
        if self._run_store_dir.exists():
            ids.update(path.stem for path in self._run_store_dir.glob("*.json"))
        return sorted(ids)

    def _read_run_record(self, run_id: str) -> dict[str, Any] | None:
        if self._redis_client is not None:
            try:
                raw = self._redis_client.get(self._run_key(run_id))
                if raw:
                    return json.loads(raw)
            except Exception:
                logger.warning("Failed to read run %s from Redis", run_id, exc_info=True)
        path = self._run_file(run_id)
        if path.exists():
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                logger.warning("Failed to read local run file %s", run_id)
        return None

    def _refresh_run(self, run: RunState) -> None:
        if self._redis_client is None:
            return
        record = self._read_run_record(run.run_id)
        if record is None:
            return
        try:
            sequence = int(record.get("seq") or 0)
            if sequence < run.seq:
                return
            run.status = str(record.get("status") or run.status)
            run.events = list(record.get("events") or [])
            run.seq = sequence
            run.progress = int(record.get("progress") or run.progress)
            run.artifacts = list(record.get("artifacts") or [])
            run.error = record.get("error")
            run.updated_at = str(record.get("updated_at") or run.updated_at)
        except (TypeError, ValueError):
            logger.warning("Failed to refresh run %s from Redis", run.run_id)

    async def _has_checkpoint(self, run_id: str) -> bool:
        if self._checkpoint_backend == "postgres":
            if not self._postgres_url:
                return False
            return await asyncio.to_thread(self._postgres_has_checkpoint, run_id)
        checkpoint = self._checkpoint_dir / f"{run_id}.sqlite3"
        return checkpoint.exists() and checkpoint.stat().st_size > 0

    def _postgres_has_checkpoint(self, run_id: str) -> bool:
        try:
            with psycopg.connect(self._postgres_url, connect_timeout=10) as connection:
                if connection.execute("SELECT to_regclass('public.checkpoints')").fetchone()[0] is None:
                    return False
                return (
                    connection.execute(
                        "SELECT 1 FROM checkpoints WHERE thread_id = %s LIMIT 1",
                        (run_id,),
                    ).fetchone()
                    is not None
                )
        except Exception:
            logger.warning("Failed to query Postgres Checkpoint for run %s", run_id, exc_info=True)
            return False

    async def create_run(self, request: RunRequest) -> RunState:
        existing_id = self._runs_by_task.get(request.task_id)
        if existing_id:
            existing = self._runs_by_id[existing_id]
            if request.run_id and request.run_id != existing.run_id:
                logger.warning(
                    "Idempotent run lookup for task %s returned run %s (requested %s)",
                    request.task_id,
                    existing.run_id,
                    request.run_id,
                )
            return existing

        if request.run_id:
            existing = self._runs_by_id.get(request.run_id) or self._load_run(request.run_id)
            if existing is not None:
                if existing.task_id != request.task_id:
                    raise RunConflictError("run_id 已被其他任务使用")
                return existing

        run_id = request.run_id or str(uuid.uuid4())
        if run_id in self._runs_by_id:
            raise RunConflictError("run_id 已被其他任务使用")
        lease = self._acquire_lease(run_id)
        if lease is None:
            raise RunConflictError("任务运行锁获取失败，请稍后重试")

        run = RunState(
            run_id=run_id,
            task_id=request.task_id,
            user_id=request.user_id,
            question=request.question.strip(),
            keywords=request.keywords,
            options=request.options,
            run_lease=lease,
        )
        run.on_emit = self._save_run
        self._runs_by_id[run_id] = run
        self._runs_by_task[request.task_id] = run_id
        try:
            self._save_run(run)
            run.asyncio_task = asyncio.create_task(self._execute_initial(run))
        except Exception:
            self._release_lease(run)
            raise
        return run

    async def recover_interrupted_runs(self) -> None:
        """Resume runs that were mid-flight when the previous Agent process stopped.

        A run is only auto-resumed for PENDING/RUNNING states. Awaiting-confirmation
        runs remain paused for the user, and terminal runs are untouched.
        """
        for run_id in self._run_ids():
            run = self._runs_by_id.get(run_id) or self._load_run(run_id)
            if run is None:
                continue
            self._refresh_run(run)
            if run.is_terminal() or run.status == AWAITING_CONFIRM:
                continue
            if run.asyncio_task is not None and not run.asyncio_task.done():
                continue
            if run.status not in {"RUNNING", "PENDING"}:
                continue
            lease = self._acquire_lease(run.run_id)
            if lease is None:
                logger.debug("Run %s is owned by another Agent instance", run.run_id)
                continue
            has_checkpoint = await self._has_checkpoint(run.run_id)
            logger.info(
                "Recovering interrupted run %s (status=%s, checkpoint=%s)",
                run.run_id,
                run.status,
                has_checkpoint,
            )
            run.run_lease = lease
            try:
                run.asyncio_task = asyncio.create_task(
                    self._execute_recovery(run, has_checkpoint=has_checkpoint)
                )
            except Exception:
                self._release_lease(run)
                raise

    async def start_recovery_loop(self) -> None:
        if (
            self._recovery_interval <= 0
            or not self._cluster_enabled
            or self._recovery_task is not None
        ):
            return
        self._recovery_task = asyncio.create_task(self._recovery_loop())

    async def _recovery_loop(self) -> None:
        try:
            while True:
                await asyncio.sleep(self._recovery_interval)
                try:
                    await self.recover_interrupted_runs()
                except asyncio.CancelledError:
                    raise
                except Exception:
                    logger.exception("Periodic run recovery scan failed")
        finally:
            self._recovery_task = None

    async def stop_recovery_loop(self) -> None:
        task = self._recovery_task
        self._recovery_task = None
        if task is not None and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    def get_run(self, run_id: str) -> RunState:
        if not SAFE_ID_RE.match(run_id or ""):
            raise RunNotFoundError()
        run = self._runs_by_id.get(run_id)
        if run is None:
            run = self._load_run(run_id)
        if run is None:
            raise RunNotFoundError()
        self._refresh_run(run)
        return run

    async def resume(self, run_id: str, outline: str | None) -> RunState:
        run = self.get_run(run_id)
        if run.status == "RUNNING":
            if run.asyncio_task is not None and not run.asyncio_task.done():
                return run
            raise RunConflictError("任务当前正在执行，无法恢复")
        if run.status != AWAITING_CONFIRM:
            raise RunConflictError("任务当前不在等待确认状态")
        lease = self._acquire_lease(run.run_id)
        if lease is None:
            raise RunConflictError("任务正在其他智能体实例中处理，无法恢复")
        run.status = "RUNNING"
        run.error = None
        run.updated_at = _now_iso()
        run.run_lease = lease
        try:
            self._save_run(run)
            run.asyncio_task = asyncio.create_task(self._execute_resume(run, outline or ""))
        except Exception:
            self._release_lease(run)
            raise
        return run

    async def cancel(self, run_id: str) -> RunState:
        run = self.get_run(run_id)
        if run.is_terminal():
            return run
        running_task = run.asyncio_task
        if run.status == AWAITING_CONFIRM:
            if running_task is not None and not running_task.done():
                running_task.cancel()
            self._mark_cancelled(run)
            return run
        if running_task is not None and not running_task.done():
            running_task.cancel()
            return run
        lease = self._acquire_lease(run.run_id)
        if lease is None:
            raise RunConflictError("任务正在其他智能体实例中执行，无法取消")
        run.run_lease = lease
        try:
            self._mark_cancelled(run)
        finally:
            self._release_lease(run)
        return run

    async def retry(self, run_id: str) -> RunState:
        """Re-open a failed run (or an orphaned running run) for event reattachment.

        A failed run resumes from the latest LangGraph Checkpoint. A running run
        that still has its asyncio task is only marked for reattachment; this is
        the case after Spring Boot gave up on an event stream while the Agent
        continued executing.
        """
        run = self.get_run(run_id)
        if run.status in {"COMPLETED", "CANCELLED", "AWAITING_CONFIRM"}:
            raise RunConflictError("当前任务状态不支持从失败处重试")
        if run.status not in {"FAILED", "RUNNING"}:
            raise RunConflictError("只有失败或仍在运行的运行可以重新挂接")

        has_checkpoint = await self._has_checkpoint(run.run_id)
        if run.status == "FAILED" and not has_checkpoint:
            raise RunConflictError("失败运行没有可用的 Checkpoint，无法从失败处重试")

        active = run.asyncio_task is not None and not run.asyncio_task.done()
        if run.status == "FAILED":
            run.status = "RUNNING"
            run.error = None
        elif not active and not has_checkpoint:
            raise RunConflictError("运行中没有可用的 Checkpoint，无法重新挂接")
        if not active:
            lease = self._acquire_lease(run.run_id)
            if lease is None:
                raise RunConflictError("任务正在其他智能体实例中执行，无法重新挂接")
            run.run_lease = lease

        try:
            run.emit(
                event_type="run.retried",
                node="run",
                agent="Orchestrator",
                status="running",
                data={
                    "task_status": "RETRYING",
                    "progress": run.progress,
                    "message": "已从失败处恢复执行",
                },
            )
            self._save_run(run)
            if not active:
                run.asyncio_task = asyncio.create_task(
                    self._execute_recovery(run, has_checkpoint=has_checkpoint)
                )
        except Exception:
            if not active:
                self._release_lease(run)
            raise
        return run

    async def _run_graph_with_retry(
        self,
        run: RunState,
        *,
        starting: bool,
        initial_state: dict[str, Any] | None = None,
        resume_outline: str | None = None,
    ) -> None:
        retries = max(0, int(getattr(self.settings, "agent_auto_retries", 0) or 0))
        for attempt in range(retries + 1):
            try:
                await self._run_graph(
                    run,
                    starting=starting,
                    initial_state=initial_state,
                    resume_outline=resume_outline,
                )
                return
            except asyncio.CancelledError:
                raise
            except BudgetError:
                raise
            except AgentError as exc:
                if attempt >= retries:
                    raise
                logger.warning(
                    "Retrying run %s after %s (attempt %s/%s)",
                    run.run_id,
                    exc.__class__.__name__,
                    attempt + 1,
                    retries,
                )
                run.status = "RUNNING"
                run.error = None
                self._save_run(run)
                await asyncio.sleep(min(5.0, 1.5 * (attempt + 1)))
                starting = False
                initial_state = None
                resume_outline = None

    async def _execute_initial(self, run: RunState) -> None:
        try:
            await self._run_graph_with_retry(
                run,
                starting=True,
                initial_state=self._initial_state(run),
            )
        except asyncio.CancelledError:
            self._mark_cancelled(run)
        except AgentError as exc:
            logger.warning("Run %s failed: %s", run.run_id, exc.__class__.__name__)
            self._fail(run, exc.public_message)
        except Exception:
            logger.exception("Run %s failed unexpectedly", run.run_id)
            self._fail(run, "任务执行异常，请稍后重试")
        finally:
            self._clear_task_reference(run)
            self._release_lease(run)

    async def _execute_recovery(self, run: RunState, *, has_checkpoint: bool) -> None:
        try:
            if has_checkpoint:
                await self._run_graph_with_retry(run, starting=False, initial_state=None)
            else:
                await self._run_graph_with_retry(
                    run,
                    starting=True,
                    initial_state=self._initial_state(run),
                )
        except asyncio.CancelledError:
            self._mark_cancelled(run)
        except AgentError as exc:
            logger.warning("Recovered run %s failed: %s", run.run_id, exc.__class__.__name__)
            self._fail(run, exc.public_message)
        except Exception:
            logger.exception("Recovered run %s failed unexpectedly", run.run_id)
            self._fail(run, "任务执行异常，请稍后重试")
        finally:
            self._clear_task_reference(run)
            self._release_lease(run)

    def _initial_state(self, run: RunState) -> dict[str, Any]:
        return {
            "task_id": run.task_id,
            "question": run.question,
            "keywords": run.keywords,
            "queries": [],
            "papers": [],
            "ranked_papers": [],
            "notes": [],
            "fulltexts": {},
            "evidence": [],
            "outline": "",
            "warnings": [],
            "report_body": "",
            "report_markdown": "",
            "citation_report": [],
            "artifacts": [],
            "model_usage": {},
        }

    async def _execute_resume(self, run: RunState, outline: str) -> None:
        try:
            await self._run_graph_with_retry(run, starting=False, resume_outline=outline)
        except asyncio.CancelledError:
            self._mark_cancelled(run)
        except AgentError as exc:
            logger.warning("Resumed run %s failed: %s", run.run_id, exc.__class__.__name__)
            self._fail(run, exc.public_message)
        except Exception:
            logger.exception("Resumed run %s failed unexpectedly", run.run_id)
            self._fail(run, "任务执行异常，请稍后重试")
        finally:
            self._clear_task_reference(run)
            self._release_lease(run)

    async def _run_graph(
        self,
        run: RunState,
        *,
        starting: bool,
        initial_state: dict[str, Any] | None = None,
        resume_outline: str | None = None,
    ) -> None:
        async with self._semaphore:
            if starting:
                run.status = "RUNNING"
                run.error = None
                run.emit(
                    event_type="run.started",
                    node="run",
                    agent="Orchestrator",
                    status="running",
                    data={
                        "task_status": "PLANNING",
                        "progress": 2,
                        "message": "开始规划检索",
                    },
                )
                self._save_run(run)
            elif run.status != "RUNNING":
                run.status = "RUNNING"
                run.error = None
                self._save_run(run)

            if self._checkpoint_backend == "postgres":
                async with AsyncPostgresSaver.from_conn_string(self._postgres_url) as saver:
                    await saver.setup()
                    result = await self._invoke_graph(
                        saver,
                        run,
                        initial_state=initial_state,
                        resume_outline=resume_outline,
                    )
            else:
                checkpoint_path = self._checkpoint_dir / f"{run.run_id}.sqlite3"
                async with AsyncSqliteSaver.from_conn_string(str(checkpoint_path)) as saver:
                    result = await self._invoke_graph(
                        saver,
                        run,
                        initial_state=initial_state,
                        resume_outline=resume_outline,
                    )

            if isinstance(result, dict) and result.get("__interrupt__"):
                outline = str(result.get("outline") or "")
                run.status = AWAITING_CONFIRM
                run.emit(
                    event_type="run.awaiting_confirmation",
                    node="outline",
                    agent="Planner",
                    status="awaiting_confirmation",
                    data={
                        "task_status": AWAITING_CONFIRM,
                        "progress": run.progress,
                        "message": "大纲已生成，等待确认",
                        "outline": outline,
                    },
                )
                self._save_run(run)
                return

            artifacts = list((result or {}).get("artifacts") or []) if isinstance(result, dict) else []
            run.artifacts = artifacts
            run.emit(
                event_type="run.completed",
                node="finalize",
                agent="Finalizer",
                status="completed",
                data={
                    "task_status": "COMPLETED",
                    "progress": 100,
                    "message": "综述已生成",
                    "artifacts": run.artifacts,
                },
            )
            run.status = "COMPLETED"
            self._save_run(run)

    async def _invoke_graph(
        self,
        saver: Any,
        run: RunState,
        *,
        initial_state: dict[str, Any] | None,
        resume_outline: str | None,
    ) -> Any:
        graph = build_graph(run, self.context, saver)
        config = {
            "configurable": {"thread_id": run.run_id},
            "recursion_limit": 20,
        }
        if resume_outline is not None:
            return await graph.ainvoke(
                Command(resume=resume_outline),
                config=config,
            )
        if initial_state is not None:
            return await graph.ainvoke(initial_state, config=config)
        # Continue from the latest LangGraph checkpoint after an interrupted
        # node/run. Passing None resumes the graph from its persisted state.
        return await graph.ainvoke(None, config=config)

    def _fail(self, run: RunState, message: str) -> None:
        run.error = message
        run.status = "FAILED"
        run.emit(
            event_type="run.failed",
            node="run",
            agent="Orchestrator",
            status="failed",
            data={
                "task_status": "FAILED",
                "progress": run.progress,
                "message": message,
                "error": message,
            },
        )
        self._save_run(run)

    def _mark_cancelled(self, run: RunState, message: str = "任务已取消") -> None:
        if run.is_terminal():
            return
        run.status = "CANCELLED"
        run.error = message
        run.emit(
            event_type="run.cancelled",
            node="run",
            agent="Orchestrator",
            status="cancelled",
            data={
                "task_status": "CANCELLED",
                "progress": run.progress,
                "message": message,
                "error": message,
            },
        )
        self._save_run(run)

    def _clear_task_reference(self, run: RunState) -> None:
        current = asyncio.current_task()
        if run.asyncio_task is current:
            run.asyncio_task = None

    def _run_file(self, run_id: str) -> Path:
        return self._run_store_dir / f"{run_id}.json"

    def _save_run(self, run: RunState) -> None:
        record = {
            "run_id": run.run_id,
            "task_id": run.task_id,
            "user_id": run.user_id,
            "question": run.question,
            "keywords": run.keywords,
            "options": run.options,
            "status": run.status,
            "events": run.events,
            "seq": run.seq,
            "progress": run.progress,
            "artifacts": run.artifacts,
            "error": run.error,
            "created_at": run.created_at,
            "updated_at": run.updated_at,
        }
        raw = json.dumps(record, ensure_ascii=False)
        target = self._run_file(run.run_id)
        temp = target.with_name(f"{target.name}.{uuid.uuid4().hex}.tmp")
        try:
            temp.write_text(raw, encoding="utf-8")
            os.replace(temp, target)
        finally:
            try:
                if temp.exists():
                    temp.unlink()
            except OSError:
                pass
        if self._redis_client is not None:
            try:
                pipeline = self._redis_client.pipeline()
                pipeline.set(self._run_key(run.run_id), raw)
                pipeline.sadd(self._run_set_key(), run.run_id)
                pipeline.execute()
            except Exception:
                logger.warning("Failed to persist run %s to Redis", run.run_id, exc_info=True)

    def _load_run(self, run_id: str) -> RunState | None:
        if not SAFE_ID_RE.match(run_id or ""):
            return None
        data = self._read_run_record(run_id)
        if data is None:
            return None
        try:
            run = RunState(
                run_id=str(data["run_id"]),
                task_id=str(data["task_id"]),
                user_id=int(data["user_id"]),
                question=str(data["question"]),
                keywords=list(data.get("keywords") or []),
                options=dict(data.get("options") or {}),
                status=str(data.get("status") or "PENDING"),
                events=list(data.get("events") or []),
                seq=int(data.get("seq") or 0),
                progress=int(data.get("progress") or 0),
                artifacts=list(data.get("artifacts") or []),
                error=data.get("error"),
                created_at=str(data.get("created_at") or _now_iso()),
                updated_at=str(data.get("updated_at") or _now_iso()),
            )
        except (OSError, ValueError, TypeError, KeyError):
            logger.warning("Failed to load persisted run %s", run_id)
            return None
        run.on_emit = self._save_run
        self._runs_by_id[run.run_id] = run
        self._runs_by_task[run.task_id] = run.run_id
        return run

    async def event_stream(self, run_id: str, last_event_id: int | None = None):
        run = self.get_run(run_id)
        last = max(0, int(last_event_id or 0))
        last_heartbeat = time.monotonic()
        while True:
            self._refresh_run(run)
            pending = [event for event in run.events if int(event["seq"]) > last]
            for event in pending:
                last = int(event["seq"])
                yield self._format_sse(event)
                last_heartbeat = time.monotonic()
            if run.status in TERMINAL_STATUSES and not any(
                int(event["seq"]) > last for event in run.events
            ):
                break
            if run.status == AWAITING_CONFIRM and not any(
                int(event["seq"]) > last for event in run.events
            ):
                break
            if time.monotonic() - last_heartbeat >= 15:
                yield ": keep-alive\n\n"
                last_heartbeat = time.monotonic()
            await asyncio.sleep(0.25)

    @staticmethod
    def _format_sse(event: dict[str, Any]) -> str:
        payload = json.dumps(event, ensure_ascii=False)
        return f"id: {event['seq']}\nevent: task\ndata: {payload}\n\n"
