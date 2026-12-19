from __future__ import annotations

import asyncio
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from app.errors import AgentError, BudgetError, RunConflictError
from app.run_manager import RunManager, RunState


class RunRecoveryTest(unittest.IsolatedAsyncioTestCase):
    async def test_recovers_running_run_with_checkpoint_and_skips_paused_terminal(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            runs = root / "runs"
            checkpoints = root / "checkpoints"
            settings = SimpleNamespace(
                agent_max_concurrent_runs=1,
                agent_run_store_dir=str(runs),
                agent_checkpoint_dir=str(checkpoints),
            )
            manager = RunManager(settings, context=None)

            def make_run(run_id: str, status: str) -> RunState:
                run = RunState(
                    run_id=run_id,
                    task_id="task-" + run_id,
                    user_id=1,
                    question="Recovery test",
                    keywords=[],
                    options={},
                    status=status,
                )
                manager._save_run(run)
                return run

            running = make_run("run-running", "RUNNING")
            paused = make_run("run-paused", "AWAITING_CONFIRM")
            completed = make_run("run-completed", "COMPLETED")
            (checkpoints / "run-running.sqlite3").write_bytes(b"checkpoint")
            (checkpoints / "run-paused.sqlite3").write_bytes(b"checkpoint")
            (checkpoints / "run-completed.sqlite3").write_bytes(b"checkpoint")

            called: list[tuple[str, bool]] = []

            async def fake_recovery(run: RunState, *, has_checkpoint: bool) -> None:
                called.append((run.run_id, has_checkpoint))

            manager._execute_recovery = fake_recovery
            await manager.recover_interrupted_runs()
            pending_tasks = []
            for run_id in ("run-running", "run-paused", "run-completed"):
                run = manager._runs_by_id.get(run_id)
                if run is not None and run.asyncio_task is not None:
                    pending_tasks.append(run.asyncio_task)
            await asyncio.gather(*pending_tasks)

            self.assertEqual(called, [("run-running", True)])
            recovered_running = manager._runs_by_id["run-running"]
            recovered_paused = manager._runs_by_id["run-paused"]
            recovered_completed = manager._runs_by_id["run-completed"]
            self.assertIsNotNone(recovered_running.asyncio_task)
            self.assertIsNone(recovered_paused.asyncio_task)
            self.assertIsNone(recovered_completed.asyncio_task)

    async def test_retries_failed_node_once(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            settings = SimpleNamespace(
                agent_max_concurrent_runs=1,
                agent_run_store_dir=str(root / "runs"),
                agent_checkpoint_dir=str(root / "checkpoints"),
                agent_auto_retries=1,
            )
            manager = RunManager(settings, context=None)
            run = RunState(
                run_id="run-retry",
                task_id="task-retry",
                user_id=1,
                question="Retry test",
                keywords=[],
                options={},
            )
            calls: list[bool] = []

            async def fake_graph(run_arg, *, starting, initial_state=None, resume_outline=None):
                calls.append(starting)
                if len(calls) == 1:
                    raise AgentError("transient failure")

            manager._run_graph = fake_graph
            await manager._run_graph_with_retry(run, starting=True, initial_state={})

            self.assertEqual(calls, [True, False])
            self.assertEqual(run.status, "RUNNING")

    async def test_budget_error_is_not_retried(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            settings = SimpleNamespace(
                agent_max_concurrent_runs=1,
                agent_run_store_dir=str(root / "runs"),
                agent_checkpoint_dir=str(root / "checkpoints"),
                agent_auto_retries=1,
            )
            manager = RunManager(settings, context=None)
            run = RunState(
                run_id="run-budget",
                task_id="task-budget",
                user_id=1,
                question="Budget test",
                keywords=[],
                options={},
            )
            calls = 0

            async def fake_graph(run_arg, *, starting, initial_state=None, resume_outline=None):
                nonlocal calls
                calls += 1
                raise BudgetError()

            manager._run_graph = fake_graph
            with self.assertRaises(BudgetError):
                await manager._run_graph_with_retry(run, starting=True, initial_state={})
            self.assertEqual(calls, 1)

    async def test_retry_failed_run_resumes_from_checkpoint(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            settings = SimpleNamespace(
                agent_max_concurrent_runs=1,
                agent_run_store_dir=str(root / "runs"),
                agent_checkpoint_dir=str(root / "checkpoints"),
            )
            manager = RunManager(settings, context=None)
            run = RunState(
                run_id="run-retry-failed",
                task_id="task-retry-failed",
                user_id=1,
                question="Retry failed run",
                keywords=[],
                options={},
                status="FAILED",
                progress=70,
            )
            manager._runs_by_id[run.run_id] = run
            manager._runs_by_task[run.task_id] = run.run_id
            (root / "checkpoints" / f"{run.run_id}.sqlite3").write_bytes(b"checkpoint")
            called: list[tuple[str, bool]] = []

            async def fake_recovery(run_arg: RunState, *, has_checkpoint: bool) -> None:
                called.append((run_arg.run_id, has_checkpoint))

            manager._execute_recovery = fake_recovery
            returned = await manager.retry(run.run_id)
            await asyncio.gather(*(task for task in [returned.asyncio_task] if task is not None))

            self.assertEqual(returned.status, "RUNNING")
            self.assertEqual(called, [(run.run_id, True)])
            self.assertEqual(returned.events[-1]["type"], "run.retried")
            self.assertEqual(returned.events[-1]["data"]["task_status"], "RETRYING")
            self.assertEqual(returned.progress, 70)

    async def test_retry_failed_run_requires_checkpoint(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            settings = SimpleNamespace(
                agent_max_concurrent_runs=1,
                agent_run_store_dir=str(root / "runs"),
                agent_checkpoint_dir=str(root / "checkpoints"),
            )
            manager = RunManager(settings, context=None)
            run = RunState(
                run_id="run-retry-no-checkpoint",
                task_id="task-retry-no-checkpoint",
                user_id=1,
                question="Retry without checkpoint",
                keywords=[],
                options={},
                status="FAILED",
            )
            manager._runs_by_id[run.run_id] = run
            manager._runs_by_task[run.task_id] = run.run_id
            with self.assertRaises(RunConflictError):
                await manager.retry(run.run_id)
            self.assertEqual(run.status, "FAILED")
            self.assertIsNone(run.asyncio_task)

    async def test_cluster_cancel_requires_the_execution_lease(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            settings = SimpleNamespace(
                agent_max_concurrent_runs=1,
                agent_run_store_dir=str(root / "runs"),
                agent_checkpoint_dir=str(root / "checkpoints"),
                agent_checkpoint_backend="postgres",
                agent_postgres_url="postgresql://unused",
                agent_run_store_backend="file",
            )
            manager = RunManager(settings, context=None)
            run = RunState(
                run_id="run-cancel-cluster",
                task_id="task-cancel-cluster",
                user_id=1,
                question="Cluster cancel test",
                keywords=[],
                options={},
                status="RUNNING",
            )
            manager._runs_by_id[run.run_id] = run
            manager._runs_by_task[run.task_id] = run.run_id
            manager._acquire_lease = lambda run_id: None

            with self.assertRaises(RunConflictError):
                await manager.cancel(run.run_id)
            self.assertEqual(run.status, "RUNNING")
            self.assertFalse(any(event["type"] == "run.cancelled" for event in run.events))

    def test_emit_callback_persists_seq_changes(self) -> None:
        run = RunState(
            run_id="run-emit",
            task_id="task-emit",
            user_id=1,
            question="Emit test",
            keywords=[],
            options={},
        )
        callbacks: list[int] = []
        run.on_emit = lambda state: callbacks.append(state.seq)
        run.emit(event_type="node.started", node="search", agent="Searcher", status="searching", data={})
        run.emit(event_type="node.completed", node="search", agent="Searcher", status="completed", data={})

        self.assertEqual(callbacks, [1, 2])


if __name__ == "__main__":
    unittest.main()
