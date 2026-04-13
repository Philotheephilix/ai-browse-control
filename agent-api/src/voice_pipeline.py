"""Pipecat voice pipeline: meeting audio -> STT -> LLM -> TTS -> meeting mic.

Started as a background task alongside the FastAPI server.
"""

from __future__ import annotations

import asyncio
import logging
import os

from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.runner import PipelineRunner
from pipecat.pipeline.task import PipelineParams, PipelineTask
from pipecat.processors.aggregators.openai_llm_context import OpenAILLMContext
from pipecat.services.openai.llm import OpenAILLMService
from pipecat.services.openai.stt import OpenAISTTService
from pipecat.services.openai.tts import OpenAITTSService

from src.energy_vad import EnergyVAD
from src.pulse_transport import (
    INPUT_SAMPLE_RATE,
    OUTPUT_SAMPLE_RATE,
    PulseAudioInputTransport,
    PulseAudioOutputTransport,
)

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """\
You are a helpful AI assistant participating in a meeting. Listen to what \
people say and respond naturally and concisely. Keep responses short -- \
one to three sentences unless more detail is needed.\
"""


async def run_voice_pipeline() -> None:
    """Run the pipecat voice pipeline. Blocks until the pipeline ends."""
    pulse_server = os.getenv("PULSE_SERVER", "tcp:localhost:4713")
    api_key = os.getenv("OPENAI_API_KEY", "")

    if not api_key:
        logger.warning("OPENAI_API_KEY not set -- voice pipeline disabled")
        return

    audio_input = PulseAudioInputTransport(
        source="meeting_output.monitor",
        pulse_server=pulse_server,
    )
    audio_output = PulseAudioOutputTransport(
        sink="meeting_input_sink",
        pulse_server=pulse_server,
    )

    stt = OpenAISTTService(
        api_key=api_key,
        model="gpt-4o-transcribe",
    )

    llm = OpenAILLMService(
        api_key=api_key,
        model="gpt-4o-mini",
    )

    tts = OpenAITTSService(
        api_key=api_key,
        voice="alloy",
        model="gpt-4o-mini-tts",
        sample_rate=OUTPUT_SAMPLE_RATE,
    )

    vad = EnergyVAD(
        energy_threshold=200.0,
        silence_duration_secs=1.0,
    )

    context = OpenAILLMContext(
        messages=[{"role": "system", "content": SYSTEM_PROMPT}],
    )
    context_aggregator = llm.create_context_aggregator(context)

    pipeline = Pipeline([
        audio_input,
        vad,
        stt,
        context_aggregator.user(),
        llm,
        tts,
        audio_output,
        context_aggregator.assistant(),
    ])

    task = PipelineTask(
        pipeline,
        params=PipelineParams(
            audio_in_sample_rate=INPUT_SAMPLE_RATE,
            audio_out_sample_rate=OUTPUT_SAMPLE_RATE,
            allow_interruptions=True,
        ),
        cancel_on_idle_timeout=False,
        idle_timeout_secs=None,
    )

    runner = PipelineRunner()
    logger.info("Voice pipeline started -- listening to meeting audio")
    await runner.run(task)
    logger.info("Voice pipeline stopped")
