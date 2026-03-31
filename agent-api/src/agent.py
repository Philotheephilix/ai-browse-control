"""Agent runner -- creates and executes a Browser Use agent for a given task."""

from __future__ import annotations

import logging
import time

from browser_use import Agent, BrowserSession, ChatOpenAI

from src.models import Screenshot, StepUpdate, TaskFailed
from src.tools import create_tools
from src.ws_manager import WSManager

logger = logging.getLogger(__name__)


async def run_task(
    task: str,
    sensitive_data: dict[str, str] | None,
    model: str,
    max_steps: int,
    ws_manager: WSManager,
    task_id: str,
    browser_session: BrowserSession,
) -> dict:
    """Run a browser agent task and return the result summary.

    Returns a dict with keys: result, extracted_content, urls_visited,
    duration_seconds.
    """
    start = time.monotonic()
    tools = create_tools(ws_manager, task_id)
    llm = ChatOpenAI(model=model)

    step_counter = 0

    async def _on_step_done(
        browser_state,  # BrowserStateSummary
        agent_output,   # AgentOutput
        step_index: int,
    ) -> None:
        nonlocal step_counter
        step_counter += 1

        # Extract action name and description from the agent output.
        action_name = ""
        description = ""
        if agent_output and agent_output.action:
            first = agent_output.action[0]
            dumped = first.model_dump(exclude_none=True, mode="json")
            # The dumped dict has a single key which is the action name.
            for key, val in dumped.items():
                action_name = key
                if isinstance(val, dict):
                    description = str(val)
                else:
                    description = str(val)
                break

        if agent_output and agent_output.next_goal:
            description = agent_output.next_goal

        step_msg = StepUpdate(
            task_id=task_id,
            step=step_counter,
            action=action_name,
            description=description,
        )
        await ws_manager.broadcast(step_msg.model_dump())

        # Forward screenshot if available.
        if browser_state and browser_state.screenshot:
            shot_msg = Screenshot(
                task_id=task_id,
                image=browser_state.screenshot,
            )
            await ws_manager.broadcast(shot_msg.model_dump())

    try:
        agent = Agent(
            task=task,
            llm=llm,
            browser_session=browser_session,
            tools=tools,
            sensitive_data=sensitive_data,
            use_vision=True,
            register_new_step_callback=_on_step_done,
        )

        history = await agent.run(max_steps=max_steps)

        duration = time.monotonic() - start
        final = history.final_result() or ""
        extracted = [
            r.extracted_content
            for step in history.history
            for r in step.result
            if r.extracted_content
        ]
        urls = [u for u in history.urls() if u is not None]

        return {
            "result": final,
            "extracted_content": extracted,
            "urls_visited": urls,
            "duration_seconds": round(duration, 1),
        }

    except Exception as exc:
        duration = time.monotonic() - start
        logger.exception("Agent task %s failed", task_id)
        fail_msg = TaskFailed(task_id=task_id, error=str(exc))
        await ws_manager.broadcast(fail_msg.model_dump())
        return {
            "result": "",
            "extracted_content": [],
            "urls_visited": [],
            "duration_seconds": round(duration, 1),
            "error": str(exc),
        }
