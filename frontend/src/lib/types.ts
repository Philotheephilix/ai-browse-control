// --- Frontend -> Backend messages ---

export interface SubmitTaskMessage {
  type: "submit_task";
  client_id: string;
  task: string;
  sensitive_data?: Record<string, string> | null;
  model: string;
  max_steps: number;
}

export interface InputResponseMessage {
  type: "input_response";
  client_id: string;
  task_id: string;
  request_id: string;
  value: string;
}

export interface StopTaskMessage {
  type: "stop_task";
  client_id: string;
  task_id: string;
}

export interface CreateSessionMessage {
  type: "create_session";
  client_id: string;
}

export interface CloseSessionMessage {
  type: "close_session";
  client_id: string;
}

export type OutgoingMessage =
  | SubmitTaskMessage
  | InputResponseMessage
  | StopTaskMessage
  | CreateSessionMessage
  | CloseSessionMessage;

// --- Backend -> Frontend messages ---

export interface TaskStartedMessage {
  type: "task_started";
  task_id: string;
  task: string;
}

export interface StepUpdateMessage {
  type: "step_update";
  task_id: string;
  step: number;
  action: string;
  description: string;
}

export interface ScreenshotMessage {
  type: "screenshot";
  task_id: string;
  image: string;
}

export interface NeedInputMessage {
  type: "need_input";
  task_id: string;
  request_id: string;
  prompt: string;
}

export interface TaskCompletedMessage {
  type: "task_completed";
  task_id: string;
  result: string;
  extracted_content: string[];
  urls_visited: string[];
  duration_seconds: number;
}

export interface TaskFailedMessage {
  type: "task_failed";
  task_id: string;
  error: string;
}

export interface SessionCreatedMessage {
  type: "session_created";
  client_id: string;
}

export interface SessionClosedMessage {
  type: "session_closed";
  client_id: string;
}

export type IncomingMessage =
  | TaskStartedMessage
  | StepUpdateMessage
  | ScreenshotMessage
  | NeedInputMessage
  | TaskCompletedMessage
  | TaskFailedMessage
  | SessionCreatedMessage
  | SessionClosedMessage;
