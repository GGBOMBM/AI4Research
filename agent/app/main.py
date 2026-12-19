from __future__ import annotations

import hmac
import logging

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import StreamingResponse

from .config import settings
from .errors import RunConflictError, RunNotFoundError
from .models import RunRequest, RunResponse, RunResumeRequest, RunStatusResponse
from .run_manager import RunManager, RunState
from .services.context import AgentContext

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger(__name__)

context = AgentContext.create(settings)
manager = RunManager(settings, context)

app = FastAPI(
    title="AI4Research Agent",
    version="0.1.0",
    description="Internal LangGraph research agent service for AI4Research",
)


@app.on_event("startup")
async def recover_interrupted_runs() -> None:
    await manager.recover_interrupted_runs()
    await manager.start_recovery_loop()


@app.on_event("shutdown")
async def stop_recovery_loop() -> None:
    await manager.stop_recovery_loop()


def require_internal_token(
    x_internal_token: str | None = Header(default=None, alias="X-Internal-Token"),
) -> None:
    if not x_internal_token or not hmac.compare_digest(x_internal_token, settings.agent_internal_token):
        raise HTTPException(status_code=401, detail="invalid internal token")


def _run_not_found() -> HTTPException:
    return HTTPException(status_code=404, detail="run not found")


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "service": "ai4research-agent"}


@app.post("/internal/runs", response_model=RunResponse)
async def create_run(
    request: RunRequest,
    _: None = Depends(require_internal_token),
) -> RunResponse:
    try:
        run: RunState = await manager.create_run(request)
    except RunConflictError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.public_message) from exc
    return RunResponse(run_id=run.run_id, task_id=run.task_id, status=run.status)


@app.get("/internal/runs/{run_id}", response_model=RunStatusResponse)
async def get_run(
    run_id: str,
    _: None = Depends(require_internal_token),
) -> RunStatusResponse:
    try:
        run = manager.get_run(run_id)
    except RunNotFoundError as exc:
        raise _run_not_found() from exc
    return RunStatusResponse(
        schema_version=settings.agent_schema_version,
        run_id=run.run_id,
        task_id=run.task_id,
        status=run.status,
        error=run.error,
        progress=run.progress,
        artifacts=run.artifacts,
        created_at=run.created_at,
        updated_at=run.updated_at,
    )


@app.get("/internal/runs/{run_id}/events")
async def run_events(
    run_id: str,
    last_event_id: int | None = Header(default=None, alias="Last-Event-ID"),
    _: None = Depends(require_internal_token),
) -> StreamingResponse:
    try:
        manager.get_run(run_id)
    except RunNotFoundError as exc:
        raise _run_not_found() from exc
    headers = {
        "Cache-Control": "no-cache, no-transform",
        "X-Accel-Buffering": "no",
        "Connection": "keep-alive",
    }
    return StreamingResponse(
        manager.event_stream(run_id, last_event_id),
        media_type="text/event-stream",
        headers=headers,
    )


@app.post("/internal/runs/{run_id}/resume", response_model=RunResponse)
async def resume_run(
    run_id: str,
    request: RunResumeRequest,
    _: None = Depends(require_internal_token),
) -> RunResponse:
    try:
        run = await manager.resume(run_id, request.outline)
    except RunNotFoundError as exc:
        raise _run_not_found() from exc
    except RunConflictError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.public_message) from exc
    return RunResponse(run_id=run.run_id, task_id=run.task_id, status=run.status)


@app.post("/internal/runs/{run_id}/retry", response_model=RunResponse)
async def retry_run(
    run_id: str,
    _: None = Depends(require_internal_token),
) -> RunResponse:
    try:
        run = await manager.retry(run_id)
    except RunNotFoundError as exc:
        raise _run_not_found() from exc
    except RunConflictError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.public_message) from exc
    return RunResponse(run_id=run.run_id, task_id=run.task_id, status=run.status)


@app.post("/internal/runs/{run_id}/cancel", response_model=RunResponse)
async def cancel_run(
    run_id: str,
    _: None = Depends(require_internal_token),
) -> RunResponse:
    try:
        run = await manager.cancel(run_id)
    except RunNotFoundError as exc:
        raise _run_not_found() from exc
    return RunResponse(run_id=run.run_id, task_id=run.task_id, status=run.status)
