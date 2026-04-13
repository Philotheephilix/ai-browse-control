"use client";

import { useState, useEffect, useRef } from "react";
import { useWebSocket, getClientId } from "@/lib/ws";
import {
  StepUpdateMessage,
  NeedInputMessage,
  IncomingMessage,
} from "@/lib/types";

const WS_BASE = process.env.NEXT_PUBLIC_WS_URL || "ws://localhost:8000/ws";

const MODELS = ["gpt-4.1", "gpt-4.1-mini", "gpt-4o", "gpt-4o-mini"];

type TaskStatus = "idle" | "running" | "completed" | "failed";
type SessionStatus = "closed" | "open";

interface SensitiveField {
  key: string;
  value: string;
}

export default function Home() {
  const [clientId] = useState(() => getClientId());
  const wsUrl = `${WS_BASE}?client_id=${clientId}`;
  const { sendMessage, lastMessage, isConnected } = useWebSocket(wsUrl);

  // Task form state
  const [taskDescription, setTaskDescription] = useState("");
  const [sensitiveFields, setSensitiveFields] = useState<SensitiveField[]>([]);
  const [model, setModel] = useState(MODELS[0]);
  const [maxSteps, setMaxSteps] = useState(50);

  // Task runtime state
  const [taskStatus, setTaskStatus] = useState<TaskStatus>("idle");
  const [taskId, setTaskId] = useState<string | null>(null);
  const [steps, setSteps] = useState<StepUpdateMessage[]>([]);
  const [screenshot, setScreenshot] = useState<string | null>(null);
  const [result, setResult] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [duration, setDuration] = useState<number | null>(null);
  const [sessionStatus, setSessionStatus] = useState<SessionStatus>("closed");

  // Input prompt state
  const [inputRequest, setInputRequest] = useState<NeedInputMessage | null>(
    null
  );
  const [inputValue, setInputValue] = useState("");

  const stepLogRef = useRef<HTMLDivElement>(null);

  // Handle incoming messages
  useEffect(() => {
    if (!lastMessage) return;
    const msg: IncomingMessage = lastMessage;

    switch (msg.type) {
      case "task_started":
        setTaskId(msg.task_id);
        setTaskStatus("running");
        setSteps([]);
        setScreenshot(null);
        setResult(null);
        setError(null);
        setDuration(null);
        break;

      case "step_update":
        setSteps((prev) => [...prev, msg]);
        break;

      case "screenshot":
        setScreenshot(msg.image);
        break;

      case "need_input":
        setInputRequest(msg);
        setInputValue("");
        break;

      case "task_completed":
        setTaskStatus("completed");
        setResult(msg.result);
        setDuration(msg.duration_seconds);
        break;

      case "task_failed":
        setTaskStatus("failed");
        setError(msg.error);
        break;

      case "session_created":
        setSessionStatus("open");
        setError(null);
        break;

      case "session_closed":
        setSessionStatus("closed");
        setTaskStatus("idle");
        setTaskId(null);
        setSteps([]);
        setScreenshot(null);
        setResult(null);
        setError(null);
        setDuration(null);
        setInputRequest(null);
        setInputValue("");
        break;
    }
  }, [lastMessage]);

  // Auto-scroll step log
  useEffect(() => {
    if (stepLogRef.current) {
      stepLogRef.current.scrollTop = stepLogRef.current.scrollHeight;
    }
  }, [steps]);

  function handleSubmitTask() {
    const sensitiveData: Record<string, string> = {};
    for (const field of sensitiveFields) {
      if (field.key.trim()) {
        sensitiveData[field.key.trim()] = field.value;
      }
    }

    sendMessage({
      type: "submit_task",
      client_id: clientId,
      task: taskDescription,
      sensitive_data: sensitiveData,
      model,
      max_steps: maxSteps,
    });

    setTaskStatus("running");
    setSteps([]);
    setResult(null);
    setError(null);
    setDuration(null);
  }

  function handleCreateSession() {
    sendMessage({ type: "create_session", client_id: clientId });
  }

  function handleCloseSession() {
    sendMessage({ type: "close_session", client_id: clientId });
  }

  function handleStopTask() {
    if (taskId) {
      sendMessage({ type: "stop_task", client_id: clientId, task_id: taskId });
    }
  }

  function handleSubmitInput() {
    if (inputRequest && inputValue.trim()) {
      sendMessage({
        type: "input_response",
        client_id: clientId,
        task_id: inputRequest.task_id,
        request_id: inputRequest.request_id,
        value: inputValue.trim(),
      });
      setInputRequest(null);
      setInputValue("");
    }
  }

  function addSensitiveField() {
    setSensitiveFields((prev) => [...prev, { key: "", value: "" }]);
  }

  function removeSensitiveField(index: number) {
    setSensitiveFields((prev) => prev.filter((_, i) => i !== index));
  }

  function updateSensitiveField(
    index: number,
    field: "key" | "value",
    val: string
  ) {
    setSensitiveFields((prev) =>
      prev.map((f, i) => (i === index ? { ...f, [field]: val } : f))
    );
  }

  const hasSession = sessionStatus === "open";
  const canSubmit =
    isConnected &&
    hasSession &&
    taskStatus !== "running" &&
    taskDescription.trim().length > 0;

  return (
    <div className="flex flex-col h-screen">
      {/* Header */}
      <header className="flex items-center justify-between px-6 py-3 border-b border-zinc-800">
        <h1 className="text-lg font-semibold tracking-tight">
          XStocks Browser Agent
        </h1>
        <div className="flex items-center gap-4 text-sm">
          <span className="text-zinc-500 font-mono text-xs" title="Client ID">
            {clientId.slice(0, 8)}
          </span>
          <div className="flex items-center gap-2">
            <span
              className={`inline-block w-2 h-2 rounded-full ${
                isConnected ? "bg-emerald-500" : "bg-red-500"
              }`}
            />
            <span className="text-zinc-400">
              {isConnected ? "Connected" : "Disconnected"}
            </span>
          </div>
        </div>
      </header>

      {/* Main content: two panels */}
      <div className="flex flex-1 overflow-hidden">
        {/* Left Panel -- Task Control */}
        <div className="w-[400px] min-w-[400px] border-r border-zinc-800 flex flex-col overflow-y-auto">
          <div className="p-4 flex flex-col gap-4">
            <h2 className="text-sm font-semibold text-zinc-400 uppercase tracking-wide">
              New Task
            </h2>

            {/* Task description */}
            <div>
              <label className="block text-sm text-zinc-400 mb-1">
                Task description
              </label>
              <textarea
                className="w-full h-28 bg-zinc-900 border border-zinc-700 rounded-md px-3 py-2 text-sm text-zinc-100 placeholder-zinc-600 resize-none focus:outline-none focus:border-blue-500"
                placeholder="Describe what the browser agent should do..."
                value={taskDescription}
                onChange={(e) => setTaskDescription(e.target.value)}
              />
            </div>

            {/* Sensitive data fields */}
            <div>
              <div className="flex items-center justify-between mb-1">
                <label className="text-sm text-zinc-400">Sensitive data</label>
                <button
                  type="button"
                  onClick={addSensitiveField}
                  className="text-xs text-blue-400 hover:text-blue-300"
                >
                  + Add field
                </button>
              </div>
              {sensitiveFields.length === 0 && (
                <p className="text-xs text-zinc-600">
                  No sensitive fields. Click &quot;+ Add field&quot; to add
                  credentials.
                </p>
              )}
              <div className="flex flex-col gap-2">
                {sensitiveFields.map((field, i) => (
                  <div key={i} className="flex gap-2 items-center">
                    <input
                      type="text"
                      placeholder="key (e.g. email)"
                      className="flex-1 bg-zinc-900 border border-zinc-700 rounded-md px-2 py-1.5 text-sm text-zinc-100 placeholder-zinc-600 focus:outline-none focus:border-blue-500"
                      value={field.key}
                      onChange={(e) =>
                        updateSensitiveField(i, "key", e.target.value)
                      }
                    />
                    <input
                      type="password"
                      placeholder="value"
                      className="flex-1 bg-zinc-900 border border-zinc-700 rounded-md px-2 py-1.5 text-sm text-zinc-100 placeholder-zinc-600 focus:outline-none focus:border-blue-500"
                      value={field.value}
                      onChange={(e) =>
                        updateSensitiveField(i, "value", e.target.value)
                      }
                    />
                    <button
                      type="button"
                      onClick={() => removeSensitiveField(i)}
                      className="text-zinc-500 hover:text-red-400 text-sm px-1"
                      title="Remove field"
                    >
                      x
                    </button>
                  </div>
                ))}
              </div>
            </div>

            {/* Model selector */}
            <div>
              <label className="block text-sm text-zinc-400 mb-1">Model</label>
              <select
                className="w-full bg-zinc-900 border border-zinc-700 rounded-md px-3 py-2 text-sm text-zinc-100 focus:outline-none focus:border-blue-500"
                value={model}
                onChange={(e) => setModel(e.target.value)}
              >
                {MODELS.map((m) => (
                  <option key={m} value={m}>
                    {m}
                  </option>
                ))}
              </select>
            </div>

            {/* Max steps */}
            <div>
              <label className="block text-sm text-zinc-400 mb-1">
                Max steps
              </label>
              <input
                type="number"
                min={1}
                max={200}
                className="w-full bg-zinc-900 border border-zinc-700 rounded-md px-3 py-2 text-sm text-zinc-100 focus:outline-none focus:border-blue-500"
                value={maxSteps}
                onChange={(e) => setMaxSteps(Number(e.target.value))}
              />
            </div>

            {/* Submit / Stop buttons */}
            <div className="flex gap-2">
              <button
                type="button"
                onClick={handleCreateSession}
                disabled={!isConnected || hasSession || taskStatus === "running"}
                className="flex-1 bg-emerald-600 hover:bg-emerald-500 disabled:bg-zinc-700 disabled:text-zinc-500 text-white text-sm font-medium rounded-md px-4 py-2 transition-colors"
              >
                Create Session
              </button>
              <button
                type="button"
                onClick={handleCloseSession}
                disabled={!isConnected || !hasSession}
                className="flex-1 bg-zinc-700 hover:bg-zinc-600 disabled:bg-zinc-800 disabled:text-zinc-500 text-white text-sm font-medium rounded-md px-4 py-2 transition-colors"
              >
                Close Session
              </button>
            </div>

            <div className="flex items-center gap-2">
              <span className="text-sm text-zinc-400">Session:</span>
              <span
                className={`text-sm font-medium ${
                  hasSession ? "text-emerald-400" : "text-zinc-500"
                }`}
              >
                {sessionStatus}
              </span>
            </div>

            <div className="flex gap-2">
              <button
                type="button"
                onClick={handleSubmitTask}
                disabled={!canSubmit}
                className="flex-1 bg-blue-600 hover:bg-blue-500 disabled:bg-zinc-700 disabled:text-zinc-500 text-white text-sm font-medium rounded-md px-4 py-2 transition-colors"
              >
                Submit Task
              </button>
              {taskStatus === "running" && (
                <button
                  type="button"
                  onClick={handleStopTask}
                  className="bg-red-600 hover:bg-red-500 text-white text-sm font-medium rounded-md px-4 py-2 transition-colors"
                >
                  Stop
                </button>
              )}
            </div>

            {/* Task status */}
            <div className="flex items-center gap-2">
              <span className="text-sm text-zinc-400">Status:</span>
              <span
                className={`text-sm font-medium ${
                  taskStatus === "idle"
                    ? "text-zinc-500"
                    : taskStatus === "running"
                    ? "text-yellow-400"
                    : taskStatus === "completed"
                    ? "text-emerald-400"
                    : "text-red-400"
                }`}
              >
                {taskStatus}
              </span>
              {duration !== null && (
                <span className="text-xs text-zinc-500">
                  ({duration.toFixed(1)}s)
                </span>
              )}
            </div>

            {/* Result / Error display */}
            {!hasSession && (
              <div className="bg-zinc-900 border border-zinc-700 rounded-md p-3">
                <p className="text-sm text-zinc-300">
                  Create a browser session first, then send incremental task
                  instructions into that live session.
                </p>
              </div>
            )}
            {result && (
              <div className="bg-zinc-900 border border-zinc-700 rounded-md p-3">
                <h3 className="text-sm font-semibold text-emerald-400 mb-1">
                  Result
                </h3>
                <p className="text-sm text-zinc-300 whitespace-pre-wrap">
                  {result}
                </p>
              </div>
            )}
            {error && (
              <div className="bg-zinc-900 border border-red-800 rounded-md p-3">
                <h3 className="text-sm font-semibold text-red-400 mb-1">
                  Error
                </h3>
                <p className="text-sm text-zinc-300 whitespace-pre-wrap">
                  {error}
                </p>
              </div>
            )}
          </div>
        </div>

        {/* Right Panel -- Live View */}
        <div className="flex-1 flex flex-col overflow-hidden">
          {/* Input prompt banner */}
          {inputRequest && (
            <div className="bg-amber-900/60 border-b border-amber-700 px-4 py-3 flex items-center gap-3">
              <div className="flex-1">
                <p className="text-sm font-semibold text-amber-200">
                  Input Required
                </p>
                <p className="text-sm text-amber-100">
                  {inputRequest.prompt}
                </p>
              </div>
              <input
                type="text"
                className="bg-zinc-900 border border-amber-600 rounded-md px-3 py-1.5 text-sm text-zinc-100 placeholder-zinc-500 focus:outline-none focus:border-amber-400 w-48"
                placeholder="Enter value..."
                value={inputValue}
                onChange={(e) => setInputValue(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") handleSubmitInput();
                }}
                autoFocus
              />
              <button
                type="button"
                onClick={handleSubmitInput}
                className="bg-amber-600 hover:bg-amber-500 text-white text-sm font-medium rounded-md px-4 py-1.5 transition-colors"
              >
                Send
              </button>
            </div>
          )}

          {/* Screenshot */}
          <div className="flex-1 bg-zinc-950 flex items-center justify-center overflow-hidden p-2">
            {screenshot ? (
              <img
                src={`data:image/png;base64,${screenshot}`}
                alt="Browser screenshot"
                className="max-w-full max-h-full object-contain rounded"
              />
            ) : (
              <div className="text-zinc-600 text-sm flex flex-col items-center gap-2">
                <svg
                  className="w-16 h-16 text-zinc-700"
                  fill="none"
                  viewBox="0 0 24 24"
                  stroke="currentColor"
                  strokeWidth={1}
                >
                  <rect x="2" y="3" width="20" height="14" rx="2" />
                  <line x1="8" y1="21" x2="16" y2="21" />
                  <line x1="12" y1="17" x2="12" y2="21" />
                </svg>
                <span>No screenshot yet</span>
                <span className="text-xs text-zinc-700">
                  Submit a task to begin
                </span>
              </div>
            )}
          </div>

          {/* Step log */}
          <div className="h-48 min-h-[12rem] border-t border-zinc-800 flex flex-col">
            <div className="px-4 py-2 border-b border-zinc-800 flex items-center justify-between">
              <h2 className="text-sm font-semibold text-zinc-400 uppercase tracking-wide">
                Step Log
              </h2>
              <span className="text-xs text-zinc-600">
                {steps.length} step{steps.length !== 1 ? "s" : ""}
              </span>
            </div>
            <div
              ref={stepLogRef}
              className="flex-1 overflow-y-auto px-4 py-2 font-mono text-xs"
            >
              {steps.length === 0 ? (
                <p className="text-zinc-600">No steps recorded yet.</p>
              ) : (
                steps.map((step, i) => (
                  <div
                    key={i}
                    className="flex gap-3 py-0.5 border-b border-zinc-900"
                  >
                    <span className="text-zinc-500 w-8 text-right shrink-0">
                      #{step.step}
                    </span>
                    <span className="text-blue-400 w-20 shrink-0 truncate">
                      {step.action}
                    </span>
                    <span className="text-zinc-300 truncate">
                      {step.description}
                    </span>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
