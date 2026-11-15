"""Tests for OpenRouter speech synthesis through the shared retry and rate limit."""

from __future__ import annotations

import json
import wave
from io import BytesIO
from unittest.mock import AsyncMock

import httpx
import pytest

from src.core.config import OpenRouterTtsConfig
from src.core.openrouter_tts import pcm16le_to_wav, synthesize_speech_parallel

CONFIG = OpenRouterTtsConfig(
    api_key="sk-or-test",
    tts_model="google/gemini-3.8-flash-tts",
    tts_voice="Zephyr",
    proxy=None,
    max_concurrent=2,
)
SPEECH_URL = "https://openrouter.ai/api/v1/audio/speech"
PCM = b"\x01\x00" * 8


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("asyncio.sleep", AsyncMock())


def test_pcm16le_to_wav_is_24khz_mono() -> None:
    with wave.open(BytesIO(pcm16le_to_wav(PCM)), "rb") as wav_file:
        assert wav_file.getnchannels() == 1
        assert wav_file.getsampwidth() == 2
        assert wav_file.getframerate() == 24_000
        assert wav_file.readframes(wav_file.getnframes()) == PCM


@pytest.mark.asyncio
async def test_synthesize_wraps_pcm_and_sends_model(respx_mock) -> None:
    route = respx_mock.post(SPEECH_URL).mock(
        return_value=httpx.Response(
            200,
            content=PCM,
            headers={"content-type": "audio/pcm"},
        )
    )
    results = await synthesize_speech_parallel(CONFIG, ["hello"])
    assert route.call_count == 1
    audio = results[0]
    assert isinstance(audio, bytes)
    assert audio.startswith(b"RIFF")
    payload = json.loads(route.calls[0].request.content)
    assert payload == {
        "model": "google/gemini-3.8-flash-tts",
        "input": "hello",
        "voice": "Zephyr",
        "response_format": "pcm",
    }


@pytest.mark.asyncio
async def test_synthesize_retries_transient_errors(respx_mock) -> None:
    route = respx_mock.post(SPEECH_URL).mock(
        side_effect=[
            httpx.Response(500, json={"error": {"message": "upstream"}}),
            httpx.Response(200, content=PCM, headers={"content-type": "audio/pcm"}),
        ]
    )
    results = await synthesize_speech_parallel(CONFIG, ["hello"])
    assert isinstance(results[0], bytes) and results[0].startswith(b"RIFF")
    assert route.call_count == 2


@pytest.mark.asyncio
async def test_synthesize_fails_fast_on_permanent_errors(respx_mock) -> None:
    route = respx_mock.post(SPEECH_URL).mock(
        return_value=httpx.Response(400, json={"error": {"message": "bad voice"}})
    )
    results = await synthesize_speech_parallel(CONFIG, ["hello", "again"])
    assert all(isinstance(result, RuntimeError) for result in results)
    assert route.call_count == 2
