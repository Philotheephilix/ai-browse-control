"""Pydantic v2 models for all WebSocket message types."""

from __future__ import annotations

from typing import Annotated, Literal, Union

from pydantic import BaseModel, Field


# -- Frontend -> Backend messages --


class SubmitTask(BaseModel):
    type: Literal["submit_task"] = "submit_task"
    client_id: str
    task: str
    sensitive_data: dict[str, str] | None = None
    model: str = "gpt-4.1"
    max_steps: int = 50


class InputResponse(BaseModel):
    type: Literal["input_response"] = "input_response"
    client_id: str
    task_id: str
    request_id: str
    value: str


class StopTask(BaseModel):
    type: Literal["stop_task"] = "stop_task"
    client_id: str
    task_id: str


class CreateSession(BaseModel):
    type: Literal["create_session"] = "create_session"
    client_id: str


class CloseSession(BaseModel):
    type: Literal["close_session"] = "close_session"
    client_id: str


InboundMessage = Annotated[
    Union[SubmitTask, InputResponse, StopTask, CreateSession, CloseSession],
    Field(discriminator="type"),
]


# -- Backend -> Frontend messages --


class TaskStarted(BaseModel):
    type: Literal["task_started"] = "task_started"
    task_id: str
    task: str


class StepUpdate(BaseModel):
    type: Literal["step_update"] = "step_update"
    task_id: str
    step: int
    action: str
    description: str


class Screenshot(BaseModel):
    type: Literal["screenshot"] = "screenshot"
    task_id: str
    image: str


class NeedInput(BaseModel):
    type: Literal["need_input"] = "need_input"
    task_id: str
    request_id: str
    prompt: str


class TaskCompleted(BaseModel):
    type: Literal["task_completed"] = "task_completed"
    task_id: str
    result: str
    extracted_content: list[str]
    urls_visited: list[str]
    duration_seconds: float


class TaskFailed(BaseModel):
    type: Literal["task_failed"] = "task_failed"
    task_id: str
    error: str


class SessionCreated(BaseModel):
    type: Literal["session_created"] = "session_created"
    client_id: str


class SessionClosed(BaseModel):
    type: Literal["session_closed"] = "session_closed"
    client_id: str


OutboundMessage = Union[
    TaskStarted,
    StepUpdate,
    Screenshot,
    NeedInput,
    TaskCompleted,
    TaskFailed,
    SessionCreated,
    SessionClosed,
]
