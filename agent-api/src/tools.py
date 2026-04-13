"""Custom Browser Use tools, including the ask_human tool for human-in-the-loop."""

from __future__ import annotations

import asyncio
import logging
from uuid import uuid4

from browser_use import ActionResult, Tools
from pydantic import BaseModel

from src.models import NeedInput
from src.ws_manager import WSManager

logger = logging.getLogger(__name__)

# Pending human-input requests: request_id -> (event, response value)
_pending: dict[str, tuple[asyncio.Event, list[str]]] = {}

HUMAN_INPUT_TIMEOUT = 300  # seconds


def resolve_input(request_id: str, value: str) -> None:
    """Called by the WS handler when the frontend sends an input_response."""
    entry = _pending.get(request_id)
    if entry is None:
        logger.warning("No pending request for request_id=%s", request_id)
        return
    event, container = entry
    container.append(value)
    event.set()


class AskHumanParams(BaseModel):
    question: str


def create_tools(ws_manager: WSManager, task_id: str, client_id: str) -> Tools:
    """Build a Tools instance with the ask_human action registered."""
    tools = Tools()

    @tools.action(
        "Ask the human user for input when you need information you cannot "
        "obtain from the browser (e.g. OTP codes, captcha answers, "
        "confirmations). Pass a clear question describing what you need.",
        param_model=AskHumanParams,
    )
    async def ask_human(params: AskHumanParams) -> ActionResult:
        request_id = uuid4().hex
        event = asyncio.Event()
        container: list[str] = []
        _pending[request_id] = (event, container)

        msg = NeedInput(
            task_id=task_id,
            request_id=request_id,
            prompt=params.question,
        )
        await ws_manager.send(client_id, msg.model_dump())

        try:
            await asyncio.wait_for(event.wait(), timeout=HUMAN_INPUT_TIMEOUT)
        except asyncio.TimeoutError:
            _pending.pop(request_id, None)
            return ActionResult(
                error="Timed out waiting for human input.",
            )

        value = container[0]
        _pending.pop(request_id, None)
        logger.info("Human responded to request_id=%s", request_id)
        return ActionResult(
            extracted_content=value,
        )

    return tools
