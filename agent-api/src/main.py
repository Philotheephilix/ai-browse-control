"""FastAPI application with WebSocket endpoint for the browser agent."""

from __future__ import annotations

import asyncio
import json
import logging
from uuid import uuid4

from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from pydantic import TypeAdapter, ValidationError

from src.agent import run_task
from src.voice_pipeline import run_voice_pipeline
from src.models import (
    CloseSession,
    CreateSession,
    InboundMessage,
    InputResponse,
    SessionClosed,
    SessionCreated,
    StopTask,
    SubmitTask,
    TaskCompleted,
    TaskFailed,
    TaskStarted,
)
from src.session_manager import BrowserSessionManager
from src.tools import resolve_input
from src.ws_manager import WSManager

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

_voice_task: asyncio.Task | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _voice_task
    _voice_task = asyncio.create_task(run_voice_pipeline())
    logger.info("Voice pipeline background task started")
    yield
    if _voice_task and not _voice_task.done():
        _voice_task.cancel()
        try:
            await _voice_task
        except asyncio.CancelledError:
            pass
    logger.info("Voice pipeline stopped")


app = FastAPI(title="xstocks-agent-api", lifespan=lifespan)
ws_manager = WSManager()
session_manager = BrowserSessionManager()

# Running agent tasks keyed by task_id.
_running_tasks: dict[str, asyncio.Task] = {}
# Map task_id -> client_id so callbacks can route to the right client.
_task_client: dict[str, str] = {}
_inbound_adapter = TypeAdapter(InboundMessage)


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}


async def _execute_task(
    msg: SubmitTask,
    task_id: str,
) -> None:
    """Wrapper that runs the agent and sends completion/failure messages."""
    client_id = msg.client_id
    try:
        result = await run_task(
            task=msg.task,
            sensitive_data=msg.sensitive_data,
            model=msg.model,
            max_steps=msg.max_steps,
            ws_manager=ws_manager,
            task_id=task_id,
            client_id=client_id,
            browser_session=await session_manager.get_session(client_id),
        )

        if "error" in result:
            return

        done_msg = TaskCompleted(
            task_id=task_id,
            result=result["result"],
            extracted_content=result["extracted_content"],
            urls_visited=result["urls_visited"],
            duration_seconds=result["duration_seconds"],
        )
        await ws_manager.send(client_id, done_msg.model_dump())

    except asyncio.CancelledError:
        logger.info("Task %s was cancelled", task_id)
        fail_msg = TaskFailed(task_id=task_id, error="Task was stopped by user.")
        await ws_manager.send(client_id, fail_msg.model_dump())

    except Exception as exc:
        logger.exception("Unexpected error in task %s", task_id)
        fail_msg = TaskFailed(task_id=task_id, error=str(exc))
        await ws_manager.send(client_id, fail_msg.model_dump())

    finally:
        _running_tasks.pop(task_id, None)
        _task_client.pop(task_id, None)


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket) -> None:
    # Client identifies itself via query param: /ws?client_id=xxx
    client_id = ws.query_params.get("client_id")
    if not client_id:
        await ws.close(code=4000, reason="client_id query param required")
        return

    await ws_manager.connect(client_id, ws)
    try:
        # If this client already has a session, tell them
        if await session_manager.has_session(client_id):
            await ws.send_json(SessionCreated(client_id=client_id).model_dump())

        while True:
            raw = await ws.receive_text()
            try:
                data = json.loads(raw)
            except json.JSONDecodeError:
                await ws.send_json({"error": "Invalid JSON"})
                continue

            try:
                msg = _inbound_adapter.validate_python(data)
            except ValidationError as exc:
                await ws.send_json({"error": exc.errors()})
                continue

            if isinstance(msg, SubmitTask):
                if not await session_manager.has_session(msg.client_id):
                    await ws.send_json(
                        {"error": "Create a browser session before submitting a task."}
                    )
                    continue
                task_id = uuid4().hex
                _task_client[task_id] = msg.client_id
                started = TaskStarted(task_id=task_id, task=msg.task)
                await ws_manager.send(msg.client_id, started.model_dump())
                bg_task = asyncio.create_task(_execute_task(msg, task_id))
                _running_tasks[task_id] = bg_task

            elif isinstance(msg, CreateSession):
                await session_manager.create_session(msg.client_id)
                await ws_manager.send(
                    msg.client_id,
                    SessionCreated(client_id=msg.client_id).model_dump(),
                )

            elif isinstance(msg, CloseSession):
                # Cancel tasks belonging to this client
                for tid, cid in list(_task_client.items()):
                    if cid == msg.client_id:
                        bg_task = _running_tasks.get(tid)
                        if bg_task and not bg_task.done():
                            bg_task.cancel()
                await session_manager.close_session(msg.client_id)
                await ws_manager.send(
                    msg.client_id,
                    SessionClosed(client_id=msg.client_id).model_dump(),
                )

            elif isinstance(msg, InputResponse):
                resolve_input(msg.request_id, msg.value)

            elif isinstance(msg, StopTask):
                bg_task = _running_tasks.get(msg.task_id)
                if bg_task and not bg_task.done():
                    bg_task.cancel()
                    logger.info("Cancellation requested for task %s", msg.task_id)

    except WebSocketDisconnect:
        pass
    finally:
        ws_manager.disconnect(client_id)
