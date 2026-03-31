# Browser Automation Sandbox -- Design Spec

## Overview

A Dockerized browser automation sandbox where an AI agent (OpenAI GPT-4o/4.1 via Browser Use) drives a local Chromium instance to complete web tasks. A Next.js frontend provides real-time visibility and human-in-the-loop interaction over WebSockets.

## Architecture

```
+-------------------+         +------------------------+        +----------------+
|   Next.js App     |   WS    |   agent-api (FastAPI)  |  CDP   |   Chromium     |
|   (host machine)  | <-----> |   + Browser Use        | <----> |   (Docker)     |
|                   |         |   (Docker)             |        |                |
|  - Dashboard      |         |  - Task queue          |        |  - Headless    |
|  - Live view      |         |  - WS server           |        |  - Port 9222   |
|  - Input prompts  |         |  - Custom tools        |        |                |
|  - Step log       |         |  - OpenAI integration  |        |                |
+-------------------+         +------------------------+        +----------------+
```

### Components

**Container 1 -- `browser` (Docker)**
- Base image: `mcr.microsoft.com/playwright:v1.52.0-noble`
- Runs headless Chromium with remote debugging on port 9222
- Flags: `--no-sandbox`, `--disable-dev-shm-usage`, `--remote-debugging-port=9222`
- No application logic -- just the browser process

**Container 2 -- `agent-api` (Docker)**
- Python 3.12 slim base
- FastAPI application with WebSocket server on port 8000
- Browser Use library connects to Container 1 via `cdp_url="http://browser:9222"`
- OpenAI GPT-4o/4.1 as the LLM
- Custom Browser Use tools for human-in-the-loop interactions
- In-memory task storage (no database)

**Next.js App (host machine, not containerized)**
- Next.js App Router with Tailwind CSS
- Connects to agent-api via `ws://localhost:8000/ws`
- Provides dashboard, live task view, and input prompt UI

### Docker Compose

```yaml
services:
  browser:
    image: mcr.microsoft.com/playwright:v1.52.0-noble
    command: >
      npx playwright launch-server --browser chromium
      --host 0.0.0.0 --port 9222
    ports:
      - "9222:9222"
    networks:
      - sandbox

  agent-api:
    build: ./agent-api
    ports:
      - "8000:8000"
    environment:
      - OPENAI_API_KEY=${OPENAI_API_KEY}
      - BROWSER_CDP_URL=http://browser:9222
      - ANONYMIZED_TELEMETRY=false
    depends_on:
      - browser
    networks:
      - sandbox

networks:
  sandbox:
    driver: bridge
```

## WebSocket Protocol

All communication between the frontend and backend happens over a single WebSocket connection at `ws://localhost:8000/ws`.

### Backend -> Frontend Messages

```json
{"type": "task_started", "task_id": "abc-123", "task": "Fill signup form..."}
```

```json
{"type": "step_update", "task_id": "abc-123", "step": 3, "action": "click", "description": "Clicked Sign Up button"}
```

```json
{"type": "screenshot", "task_id": "abc-123", "image": "base64..."}
```

```json
{"type": "need_input", "task_id": "abc-123", "request_id": "req-456", "prompt": "Enter the 6-digit OTP sent to user@example.com"}
```

```json
{"type": "task_completed", "task_id": "abc-123", "result": "Form submitted successfully", "extracted_content": [], "urls_visited": [], "duration_seconds": 12.3}
```

```json
{"type": "task_failed", "task_id": "abc-123", "error": "Element not found after 3 retries"}
```

### Frontend -> Backend Messages

```json
{"type": "submit_task", "task": "Go to example.com and sign up", "sensitive_data": {"email": "test@example.com", "password": "secret123"}, "model": "gpt-4.1", "max_steps": 50}
```

```json
{"type": "input_response", "task_id": "abc-123", "request_id": "req-456", "value": "482917"}
```

```json
{"type": "stop_task", "task_id": "abc-123"}
```

## Custom Browser Use Tools

### ask_human

Generic human-in-the-loop tool. When the agent needs input it cannot determine on its own (OTP, captcha solution, confirmation, ambiguous choice), it calls this tool.

```python
@tools.action("Ask the human user for input when you need an OTP code, verification code, captcha solution, or any information you cannot determine from the page")
async def ask_human(question: str) -> ActionResult:
    request_id = str(uuid.uuid4())
    event = asyncio.Event()
    pending_requests[request_id] = {"event": event, "response": None}

    # Send need_input message to frontend via WS
    await ws_manager.broadcast({
        "type": "need_input",
        "task_id": current_task_id,
        "request_id": request_id,
        "prompt": question,
    })

    # Block until frontend responds
    await asyncio.wait_for(event.wait(), timeout=300)  # 5 min timeout

    value = pending_requests.pop(request_id)["response"]
    return ActionResult(extracted_content=f"The human responded with: {value}")
```

The tool blocks (via `asyncio.Event`) until the frontend sends an `input_response` message with the matching `request_id`.

## Agent Configuration

```python
from browser_use import Agent, Browser, Tools, ChatOpenAI

browser = Browser(cdp_url="http://browser:9222")

tools = Tools()
# register ask_human tool on tools

agent = Agent(
    task=task_description,
    llm=ChatOpenAI(model=model_name),
    browser=browser,
    tools=tools,
    sensitive_data=sensitive_data,  # {email}, {password} placeholders
    max_actions_per_step=3,
    max_failures=3,
    use_vision="auto",
)

history = await agent.run(max_steps=max_steps)
```

## Next.js Frontend

### Pages

- `/` -- Dashboard
  - List of tasks with status badges (running, completed, failed)
  - "New Task" form: task description, sensitive data fields, model selector
  - Auto-connects WebSocket on mount

- `/tasks/[id]` -- Live Task View
  - Live browser screenshot (updated on each step)
  - Step log: scrolling list of agent actions
  - Input prompt modal: appears when `need_input` received, text input + submit
  - Task result display on completion

### Tech

- Next.js App Router
- Tailwind CSS for styling
- Native WebSocket client (no socket.io needed)
- No external state management -- React state + context

## Environment Variables

### agent-api

```
OPENAI_API_KEY=sk-...          # Required
BROWSER_CDP_URL=http://browser:9222  # Set in docker-compose
WS_PORT=8000                   # WebSocket/API port
ANONYMIZED_TELEMETRY=false     # Disable Browser Use telemetry
```

### Next.js

```
NEXT_PUBLIC_WS_URL=ws://localhost:8000/ws
```

## Security Considerations

- Sensitive data (credentials) passed via Browser Use `sensitive_data` param -- LLM sees placeholders, not real values
- No credentials stored on disk or in logs
- Docker network isolates browser container -- CDP port only exposed for debugging (can be removed in production)
- No authentication on the API/WS -- this is a local development tool

## Constraints

- One task at a time (single browser instance)
- No persistence -- tasks live in memory, lost on restart
- No proxy support or anti-bot measures
- No CAPTCHA solving (relies on human via ask_human tool)
- Chromium only (no Firefox/WebKit)

## File Structure

```
xstocks/
  docker-compose.yml
  agent-api/
    Dockerfile
    pyproject.toml
    src/
      main.py          -- FastAPI app, WS server, task management
      agent.py         -- Browser Use agent setup and execution
      tools.py         -- Custom tools (ask_human)
      ws_manager.py    -- WebSocket connection manager
      models.py        -- Pydantic models for messages
  frontend/
    package.json
    next.config.js
    tailwind.config.js
    src/
      app/
        layout.tsx
        page.tsx             -- Dashboard
        tasks/
          [id]/
            page.tsx         -- Live task view
      lib/
        ws.ts                -- WebSocket client hook
      components/
        TaskForm.tsx
        TaskList.tsx
        StepLog.tsx
        ScreenshotView.tsx
        InputPrompt.tsx
```
