# Browser Automation Sandbox -- Design Spec

## Overview

A browser automation sandbox where an AI agent (OpenAI GPT-4o/4.1 via Browser Use) drives a Dockerized Chromium instance to complete web tasks. A Pipecat voice pipeline enables AI participation in meetings via virtual audio devices. A Next.js frontend provides real-time visibility and human-in-the-loop interaction over WebSockets.

## Architecture

```
+-------------------+         +------------------------+        +----------------+
|   Next.js App     |   WS    |   agent-api (local)    |  CDP   |   Chromium     |
|   (host machine)  | <-----> |   + Browser Use        | <----> |   (Docker)     |
|                   |         |   + Voice Pipeline     |        |                |
|  - Dashboard      |         |  - Task queue          |        |  - Headless    |
|  - Live view      |         |  - WS server           |        |  - Port 9222   |
|  - Input prompts  |         |  - Custom tools        |        |  - PulseAudio  |
|  - Step log       |         |  - OpenAI integration  |        |  - Port 4713   |
+-------------------+         +------|------------------+        +----------------+
                                     | PulseAudio TCP
                                     v
                              +------------------------+
                              |  Voice Pipeline        |
                              |  (Pipecat, in-process) |
                              |                        |
                              |  meeting_output.monitor|
                              |    -> EnergyVAD        |
                              |    -> OpenAI STT       |
                              |    -> OpenAI LLM       |
                              |    -> OpenAI TTS       |
                              |    -> meeting_input_sink|
                              +------------------------+
```

### Components

**Browser container (Docker)**
- Base image: `mcr.microsoft.com/playwright:v1.52.0-noble`
- Runs headless Chromium with remote debugging on port 9223 (internal)
- CDP proxy exposes port 9222 externally
- PulseAudio with virtual audio devices exposed on TCP port 4713
- Audio devices: `meeting_output` (sink), `meeting_input` (source)
- Flags: `--no-sandbox`, `--disable-dev-shm-usage`, `--headless=new`, `--use-fake-ui-for-media-stream`

**agent-api (local, not Docker)**
- Python 3.13 with uv
- FastAPI application with WebSocket server on port 8000
- Browser Use library connects to browser container via `cdp_url="http://localhost:9222"`
- Per-client browser sessions (client_id -> BrowserSession)
- Pipecat voice pipeline runs as a background task in the same process
- OpenAI GPT-4o/4.1 as the LLM
- Custom Browser Use tools for human-in-the-loop interactions

**Voice Pipeline (in-process with agent-api)**
- Pipecat 0.0.108 pipeline: PulseAudio Input -> EnergyVAD -> OpenAI STT -> LLM -> TTS -> PulseAudio Output
- Connects to browser container's PulseAudio via TCP (port 4713)
- Captures meeting audio from `meeting_output.monitor`
- Sends AI responses to `meeting_input_sink` (Chrome's virtual mic)
- Echo prevention: output transport only writes OutputAudioRawFrame, ignoring passthrough InputAudioRawFrame

**Next.js App (host machine)**
- Next.js App Router with Tailwind CSS
- Connects to agent-api via `ws://localhost:8000/ws?client_id=<uuid>`
- Persistent client_id stored in localStorage
- Provides dashboard, live task view, and input prompt UI

### Docker Compose

```yaml
services:
  browser:
    build: ./browser
    ports:
      - "9222:9222"
      - "4713:4713"
    shm_size: 2gb
    environment:
      - PULSE_SERVER=unix:/run/pulse/native
    healthcheck:
      test: ["CMD", "curl", "-f", "http://localhost:9222/json/version"]
      interval: 5s
      timeout: 5s
      retries: 5
```

## WebSocket Protocol

All communication between the frontend and backend happens over a single WebSocket connection at `ws://localhost:8000/ws?client_id=<uuid>`. The `client_id` query param is required -- connections without it are rejected (403).

### Backend -> Frontend Messages

```json
{"type": "session_created", "client_id": "311d4ba9-..."}
```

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

All frontend messages include `client_id`.

```json
{"type": "create_session", "client_id": "311d4ba9-..."}
```

```json
{"type": "submit_task", "client_id": "311d4ba9-...", "task": "Go to example.com and sign up", "sensitive_data": {"email": "test@example.com", "password": "secret123"}, "model": "gpt-4.1", "max_steps": 50}
```

```json
{"type": "input_response", "client_id": "311d4ba9-...", "task_id": "abc-123", "request_id": "req-456", "value": "482917"}
```

```json
{"type": "stop_task", "client_id": "311d4ba9-...", "task_id": "abc-123"}
```

```json
{"type": "close_session", "client_id": "311d4ba9-..."}
```

## Custom Browser Use Tools

### ask_human

Generic human-in-the-loop tool. When the agent needs input it cannot determine on its own (OTP, captcha solution, confirmation, ambiguous choice), it calls this tool. The tool blocks (via `asyncio.Event`) until the frontend sends an `input_response` message with the matching `request_id`.

## Environment Variables

### agent-api (run locally)

```
OPENAI_API_KEY=sk-...                        # Required
BROWSER_CDP_URL=http://localhost:9222         # Browser container CDP
PULSE_SERVER=tcp:localhost:4713              # Browser container PulseAudio
ANONYMIZED_TELEMETRY=false                   # Disable Browser Use telemetry
```

### Next.js

```
NEXT_PUBLIC_WS_URL=ws://localhost:8000/ws
```

## Running

```bash
# 1. Start browser container
docker compose up -d

# 2. Start agent-api + voice pipeline (local)
cd agent-api
BROWSER_CDP_URL=http://localhost:9222 PULSE_SERVER=tcp:localhost:4713 uv run uvicorn src.main:app --host 0.0.0.0 --port 8000

# 3. Start frontend
cd frontend
npm run dev
```

## Security Considerations

- Sensitive data (credentials) passed via Browser Use `sensitive_data` param -- LLM sees placeholders, not real values
- No credentials stored on disk or in logs
- Docker network isolates browser container
- PulseAudio TCP exposed with anonymous auth (local use only)
- No authentication on the API/WS -- this is a local development tool

## Constraints

- Per-client browser sessions (one session per client_id)
- No persistence -- tasks and sessions live in memory, lost on restart
- No proxy support or anti-bot measures
- No CAPTCHA solving (relies on human via ask_human tool)
- Chromium only (no Firefox/WebKit)
- Voice pipeline requires Python <3.14 (onnxruntime/pipecat compat)

## File Structure

```
xstocks/
  docker-compose.yml
  browser/
    Dockerfile
    entrypoint.sh
    cdp_proxy.py
    pulse/
      default.pa          -- PulseAudio config (virtual sinks/sources)
      client.conf
      daemon.conf
  agent-api/
    pyproject.toml
    src/
      main.py              -- FastAPI app, WS server, voice pipeline lifespan
      agent.py             -- Browser Use agent setup and execution
      tools.py             -- Custom tools (ask_human)
      ws_manager.py        -- Per-client WebSocket connection manager
      session_manager.py   -- Per-client browser session manager
      models.py            -- Pydantic models for messages
      voice_pipeline.py    -- Pipecat STT -> LLM -> TTS pipeline
      pulse_transport.py   -- PulseAudio parec/pacat transport for Pipecat
      energy_vad.py        -- Energy-based voice activity detection
  frontend/
    package.json
    src/
      app/
        layout.tsx
        page.tsx             -- Dashboard + live task view
      lib/
        ws.ts                -- WebSocket client hook + client ID
        types.ts             -- Message type definitions
```
