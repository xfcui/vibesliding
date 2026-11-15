"""OpenRouter TTS client — POST /api/v1/audio/speech, raw audio bytes back."""

from __future__ import annotations

import asyncio
import io
import wave
from typing import Final

import httpx

from src.core.api_client import (
    DEFAULT_MIN_REQUEST_INTERVAL,
    DEFAULT_OPENROUTER_BASE,
    RETRYABLE_HTTP_STATUS_CODES,
    AsyncRateLimiter,
    _image_api_retry,
    _run_parallel_api_calls,
)
from src.core.config import OpenRouterTtsConfig

# Gemini TTS returns 16-bit little-endian PCM at 24 kHz mono.
PCM_SAMPLE_RATE: Final[int] = 24_000
PCM_SAMPLE_WIDTH: Final[int] = 2
_TTS_TIMEOUT: Final[httpx.Timeout] = httpx.Timeout(30.0, read=180.0)


def _pcm_sample_rate(content_type: str | None) -> int:
    if not content_type:
        return PCM_SAMPLE_RATE
    for part in content_type.split(";")[1:]:
        key, _, value = part.strip().partition("=")
        if key.lower() in {"rate", "samplerate", "sample_rate"} and value.strip().isdigit():
            return int(value.strip())
    return PCM_SAMPLE_RATE


def _media_type(content_type: str | None) -> str:
    if not content_type:
        return ""
    return content_type.split(";", 1)[0].strip().lower()


def _looks_like_mp3(body: bytes) -> bool:
    return body.startswith(b"ID3") or (
        len(body) > 2 and body[0] == 0xFF and (body[1] & 0xE0) == 0xE0
    )


def pcm16le_to_wav(pcm: bytes, *, sample_rate: int = PCM_SAMPLE_RATE) -> bytes:
    """Wrap raw 16-bit mono PCM in a WAV container ffmpeg can read."""
    if not pcm:
        raise RuntimeError("OpenRouter TTS returned no audio data")
    if len(pcm) % PCM_SAMPLE_WIDTH != 0:
        raise RuntimeError("OpenRouter TTS returned truncated PCM audio")
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(PCM_SAMPLE_WIDTH)
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(pcm)
    return buffer.getvalue()


def speech_audio_bytes(body: bytes, content_type: str | None) -> bytes:
    """Return WAV or MP3 bytes, wrapping raw PCM so the mux step can open the file."""
    if not body:
        raise RuntimeError("OpenRouter TTS returned no audio data")
    media = _media_type(content_type)
    if media in {"audio/wav", "audio/x-wav", "audio/wave"} or body.startswith(b"RIFF"):
        return body
    if media in {"audio/mpeg", "audio/mp3"} or _looks_like_mp3(body):
        return body
    return pcm16le_to_wav(body, sample_rate=_pcm_sample_rate(content_type))


async def synthesize_speech_parallel(
    config: OpenRouterTtsConfig,
    texts: list[str],
    *,
    desc: str = "Speech synthesis",
) -> list[bytes | Exception]:
    """Synthesize multiple texts in parallel with shared retries, rate limit, and tqdm."""
    semaphore = asyncio.Semaphore(config.max_concurrent)
    rate_limiter = AsyncRateLimiter(DEFAULT_MIN_REQUEST_INTERVAL)
    url = f"{DEFAULT_OPENROUTER_BASE}/audio/speech"

    @_image_api_retry()
    async def _synthesize(client: httpx.AsyncClient, text: str) -> bytes:
        await rate_limiter.acquire()
        async with semaphore:
            response = await client.post(
                url,
                headers={
                    "Authorization": f"Bearer {config.api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": config.tts_model,
                    "input": text,
                    "voice": config.tts_voice,
                    "response_format": "pcm",
                },
                timeout=_TTS_TIMEOUT,
            )
            if response.status_code >= 400:
                if (
                    response.status_code >= 500
                    or response.status_code in RETRYABLE_HTTP_STATUS_CODES
                ):
                    response.raise_for_status()
                detail = response.text.strip()[:500]
                raise RuntimeError(
                    f"OpenRouter TTS failed ({response.status_code})"
                    + (f": {detail}" if detail else "")
                )
            return speech_audio_bytes(response.content, response.headers.get("content-type"))

    async def _run_one(client: httpx.AsyncClient, index: int) -> tuple[int, bytes | Exception]:
        try:
            return index, await _synthesize(client, texts[index])
        except Exception as exc:
            return index, exc

    return await _run_parallel_api_calls(
        total=len(texts),
        max_concurrent=config.max_concurrent,
        proxy=config.proxy,
        desc=desc,
        unit="call",
        run_one=_run_one,
        missing_error="Missing speech result",
    )
