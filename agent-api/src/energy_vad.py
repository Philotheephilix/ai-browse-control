"""Simple energy-based VAD for pipecat.

Detects speech by comparing RMS energy against a threshold.
No external dependencies (no onnxruntime/silero needed).
"""

from __future__ import annotations

import struct
import time

from pipecat.frames.frames import (
    AudioRawFrame,
    Frame,
    InputAudioRawFrame,
    UserStartedSpeakingFrame,
    UserStoppedSpeakingFrame,
    VADUserStartedSpeakingFrame,
    VADUserStoppedSpeakingFrame,
)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor


class EnergyVAD(FrameProcessor):
    """Detect voice activity using audio energy (RMS).

    Emits VADUserStartedSpeakingFrame when speech starts and
    VADUserStoppedSpeakingFrame after silence_duration_secs of quiet.
    Passes all audio frames through unchanged.
    """

    def __init__(
        self,
        energy_threshold: float = 200.0,
        silence_duration_secs: float = 1.0,
        min_speech_duration_secs: float = 0.3,
    ):
        super().__init__()
        self._threshold = energy_threshold
        self._silence_duration = silence_duration_secs
        self._min_speech_duration = min_speech_duration_secs
        self._is_speaking = False
        self._speech_start_time = 0.0
        self._last_speech_time = 0.0

    def _rms(self, audio: bytes) -> float:
        """Calculate RMS energy of 16-bit PCM audio."""
        if len(audio) < 2:
            return 0.0
        n_samples = len(audio) // 2
        samples = struct.unpack(f"<{n_samples}h", audio[:n_samples * 2])
        sum_sq = sum(s * s for s in samples)
        return (sum_sq / n_samples) ** 0.5

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)

        if isinstance(frame, (AudioRawFrame, InputAudioRawFrame)):
            rms = self._rms(frame.audio)
            now = time.monotonic()

            if rms >= self._threshold:
                self._last_speech_time = now
                if not self._is_speaking:
                    self._is_speaking = True
                    self._speech_start_time = now
                    await self.push_frame(
                        VADUserStartedSpeakingFrame(timestamp=now)
                    )

            elif self._is_speaking:
                speech_dur = now - self._speech_start_time
                silence_dur = now - self._last_speech_time
                if silence_dur >= self._silence_duration and speech_dur >= self._min_speech_duration:
                    self._is_speaking = False
                    await self.push_frame(
                        VADUserStoppedSpeakingFrame(
                            timestamp=now,
                            stop_secs=self._silence_duration,
                        )
                    )

            # Always pass audio through
            await self.push_frame(frame, direction)
        else:
            await self.push_frame(frame, direction)
