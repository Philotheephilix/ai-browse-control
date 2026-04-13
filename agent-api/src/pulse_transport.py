"""Custom Pipecat transport that reads/writes audio via PulseAudio CLI tools.

Uses parec/pacat subprocesses to connect to a remote PulseAudio server,
avoiding any pyaudio/portaudio dependency.

Echo prevention: The output transport only writes OutputAudioRawFrame
(TTS-generated audio), never InputAudioRawFrame. This matters because
pipecat's STT has audio_passthrough=True by default, which forwards the
raw input audio downstream through the entire pipeline. Without this
filter, the user's voice captured from meeting_output.monitor would leak
through to meeting_input_sink and echo back into the meeting.
"""

from __future__ import annotations

import asyncio
import logging
import os

from pipecat.frames.frames import (
    AudioRawFrame,
    CancelFrame,
    EndFrame,
    InputAudioRawFrame,
    OutputAudioRawFrame,
    StartFrame,
    StartInterruptionFrame,
)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

logger = logging.getLogger(__name__)

INPUT_SAMPLE_RATE = 16000   # STT expects 16kHz
OUTPUT_SAMPLE_RATE = 24000  # OpenAI TTS outputs 24kHz
CHANNELS = 1
SAMPLE_WIDTH = 2  # 16-bit = 2 bytes
CHUNK_DURATION_MS = 20
INPUT_CHUNK_SIZE = int(INPUT_SAMPLE_RATE * CHANNELS * SAMPLE_WIDTH * CHUNK_DURATION_MS / 1000)


def _make_env(pulse_server: str) -> dict[str, str]:
    """Build subprocess env: inherit current env + set PULSE_SERVER."""
    env = os.environ.copy()
    env["PULSE_SERVER"] = pulse_server
    return env


class PulseAudioInputTransport(FrameProcessor):
    """Reads audio from a PulseAudio source via parec and pushes InputAudioRawFrames."""

    def __init__(
        self,
        source: str = "meeting_output.monitor",
        pulse_server: str = "tcp:localhost:4713",
    ):
        super().__init__()
        self._source = source
        self._pulse_server = pulse_server
        self._proc: asyncio.subprocess.Process | None = None
        self._read_task: asyncio.Task | None = None

    async def process_frame(self, frame, direction):
        await super().process_frame(frame, direction)

        if isinstance(frame, StartFrame):
            await self._start()
            await self.push_frame(frame, direction)
        elif isinstance(frame, (EndFrame, CancelFrame)):
            await self._stop()
            await self.push_frame(frame, direction)
        else:
            await self.push_frame(frame, direction)

    async def _start(self):
        logger.info("Starting PulseAudio input from %s", self._source)
        self._proc = await asyncio.create_subprocess_exec(
            "parec",
            "-d", self._source,
            "--format=s16le",
            f"--channels={CHANNELS}",
            f"--rate={INPUT_SAMPLE_RATE}",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=_make_env(self._pulse_server),
        )
        stderr_snippet = b""
        try:
            stderr_snippet = await asyncio.wait_for(self._proc.stderr.read(512), timeout=1.0)
        except asyncio.TimeoutError:
            pass
        if stderr_snippet:
            logger.error("parec stderr: %s", stderr_snippet.decode(errors="replace"))
        self._read_task = asyncio.create_task(self._read_loop())

    async def _read_loop(self):
        try:
            while self._proc and self._proc.stdout:
                data = await self._proc.stdout.readexactly(INPUT_CHUNK_SIZE)
                frame = InputAudioRawFrame(
                    audio=data,
                    sample_rate=INPUT_SAMPLE_RATE,
                    num_channels=CHANNELS,
                )
                await self.push_frame(frame)
        except asyncio.IncompleteReadError:
            logger.info("PulseAudio input stream ended")
        except asyncio.CancelledError:
            pass
        except Exception:
            logger.exception("Error in PulseAudio input read loop")

    async def _stop(self):
        if self._read_task:
            self._read_task.cancel()
            self._read_task = None
        if self._proc:
            self._proc.terminate()
            await self._proc.wait()
            self._proc = None
        logger.info("PulseAudio input stopped")


class PulseAudioOutputTransport(FrameProcessor):
    """Writes TTS audio to a PulseAudio sink via pacat.

    Only writes OutputAudioRawFrame -- ignores InputAudioRawFrame that
    leaks through due to STT audio_passthrough.
    """

    def __init__(
        self,
        sink: str = "meeting_input_sink",
        pulse_server: str = "tcp:localhost:4713",
    ):
        super().__init__()
        self._sink = sink
        self._pulse_server = pulse_server
        self._proc: asyncio.subprocess.Process | None = None

    async def process_frame(self, frame, direction):
        await super().process_frame(frame, direction)

        if isinstance(frame, StartFrame):
            await self._start()
        elif isinstance(frame, (EndFrame, CancelFrame)):
            await self._stop()
        elif isinstance(frame, StartInterruptionFrame):
            await self._stop()
            await self._start()
        elif isinstance(frame, OutputAudioRawFrame):
            await self._write_audio(frame)
        # InputAudioRawFrame and other AudioRawFrame subtypes are
        # intentionally ignored to prevent echo.

    async def _start(self):
        logger.info("Starting PulseAudio output to %s", self._sink)
        self._proc = await asyncio.create_subprocess_exec(
            "pacat",
            "--playback",
            "-d", self._sink,
            "--format=s16le",
            f"--channels={CHANNELS}",
            f"--rate={OUTPUT_SAMPLE_RATE}",
            stdin=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=_make_env(self._pulse_server),
        )

    async def _write_audio(self, frame: OutputAudioRawFrame):
        if self._proc and self._proc.stdin:
            try:
                self._proc.stdin.write(frame.audio)
                await self._proc.stdin.drain()
            except (BrokenPipeError, ConnectionResetError):
                logger.warning("PulseAudio output pipe broken, restarting")
                await self._stop()
                await self._start()

    async def _stop(self):
        if self._proc:
            if self._proc.stdin:
                self._proc.stdin.close()
            self._proc.terminate()
            await self._proc.wait()
            self._proc = None
        logger.info("PulseAudio output stopped")
