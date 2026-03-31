"""FastAPI application with WebSocket endpoint for the browser agent."""

from __future__ import annotations

import asyncio
import json
import logging
from uuid import uuid4

from dotenv import load_dotenv
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from pydantic import TypeAdapter, ValidationError

from src.agent import run_task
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

app = FastAPI(title="xstocks-agent-api")
ws_manager = WSManager()
session_manager = BrowserSessionManager()

# Running agent tasks keyed by task_id.
_running_tasks: dict[str, asyncio.Task] = {}
_inbound_adapter = TypeAdapter(InboundMessage)


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}


async def _execute_task(
    msg: SubmitTask,
    task_id: str,
) -> None:
    """Wrapper that runs the agent and sends completion/failure messages."""
    try:
        result = await run_task(
            task=msg.task,
            sensitive_data=msg.sensitive_data,
            model=msg.model,
            max_steps=msg.max_steps,
            ws_manager=ws_manager,
            task_id=task_id,
            browser_session=await session_manager.get_session(),
        )

        if "error" in result:
            # Agent runner already sent task_failed inside run_task.
            return

        done_msg = TaskCompleted(
            task_id=task_id,
            result=result["result"],
            extracted_content=result["extracted_content"],
            urls_visited=result["urls_visited"],
            duration_seconds=result["duration_seconds"],
        )
        await ws_manager.broadcast(done_msg.model_dump())

    except asyncio.CancelledError:
        logger.info("Task %s was cancelled", task_id)
        fail_msg = TaskFailed(task_id=task_id, error="Task was stopped by user.")
        await ws_manager.broadcast(fail_msg.model_dump())

    except Exception as exc:
        logger.exception("Unexpected error in task %s", task_id)
        fail_msg = TaskFailed(task_id=task_id, error=str(exc))
        await ws_manager.broadcast(fail_msg.model_dump())

    finally:
        _running_tasks.pop(task_id, None)


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket) -> None:
    await ws_manager.connect(ws)
    try:
        if await session_manager.has_session():
            await ws.send_json(SessionCreated().model_dump())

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
                if not await session_manager.has_session():
                    await ws.send_json(
                        {"error": "Create a browser session before submitting a task."}
                    )
                    continue
                task_id = uuid4().hex
                started = TaskStarted(task_id=task_id, task=msg.task)
                await ws_manager.broadcast(started.model_dump())
                bg_task = asyncio.create_task(_execute_task(msg, task_id))
                _running_tasks[task_id] = bg_task

            elif isinstance(msg, CreateSession):
                await session_manager.create_session()
                await ws_manager.broadcast(SessionCreated().model_dump())

            elif isinstance(msg, CloseSession):
                for task in list(_running_tasks.values()):
                    if not task.done():
                        task.cancel()
                await session_manager.close_session()
                await ws_manager.broadcast(SessionClosed().model_dump())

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
        ws_manager.disconnect(ws)
