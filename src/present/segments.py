"""Pair slide images with outline speech text for narrated video export."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from src.core.export import (
    _slide_number_from_path,
    collect_slide_image_paths,
    slides_by_index_from_outline,
)
from src.core.parser import extract_speech_text, speech_for_tts


@dataclass(frozen=True)
class SlideSegment:
    """One slide image paired with optional speech and its audio path."""

    slide_number: int
    image_path: Path
    speech_text: str | None
    audio_path: Path

    @property
    def has_speech(self) -> bool:
        return bool(self.speech_text and self.speech_text.strip())


def audio_path_for_image(image_path: Path) -> Path:
    """Return the MP3 path that corresponds to a slide PNG."""
    return image_path.with_suffix(".mp3")


def speech_sidecar_path(image_path: Path) -> Path:
    """Return the sidecar path recording the exact speech text synthesized for *image_path*."""
    return image_path.with_suffix(".speech.txt")


def existing_slide_audio(image_path: Path) -> Path | None:
    """Return slide audio already on disk, preferring MP3 then WAV."""
    for suffix in (".mp3", ".wav"):
        candidate = image_path.with_suffix(suffix)
        if candidate.is_file():
            return candidate
    return None


def speech_audio_is_stale(image_path: Path, speech_text: str | None) -> bool:
    """True when slide audio is missing or its ``.speech.txt`` sidecar differs.

    Legacy audio files without a ``.speech.txt`` sidecar are treated as current
    unless ``--force-tts`` is passed.
    """
    if existing_slide_audio(image_path) is None:
        return True
    sidecar = speech_sidecar_path(image_path)
    if not sidecar.is_file():
        return False
    return sidecar.read_text(encoding="utf-8").strip() != (speech_text or "").strip()


def write_speech_sidecar(image_path: Path, speech_text: str | None) -> Path:
    """Persist the synthesized speech text next to the slide audio for staleness checks."""
    sidecar = speech_sidecar_path(image_path)
    sidecar.write_text((speech_text or "").strip(), encoding="utf-8")
    return sidecar


def collect_slide_segments(
    image_dir: Path,
    outline_text: str,
    *,
    page_filter: set[int] | None = None,
    variant_filter: set[int] | None = None,
) -> list[SlideSegment]:
    """Collect slide segments in deck order with speech from the outline."""
    image_paths = collect_slide_image_paths(
        image_dir,
        page_filter=page_filter,
        variant_filter=variant_filter,
    )
    slides_by_index = slides_by_index_from_outline(outline_text)
    segments: list[SlideSegment] = []

    for image_path in image_paths:
        slide_number = _slide_number_from_path(image_path)
        if slide_number is None:
            continue
        slide = slides_by_index.get(slide_number)
        raw_speech = extract_speech_text(slide.content) if slide is not None else None
        speech = speech_for_tts(raw_speech) if raw_speech else raw_speech
        segments.append(
            SlideSegment(
                slide_number=slide_number,
                image_path=image_path,
                speech_text=speech,
                audio_path=audio_path_for_image(image_path),
            )
        )

    if not segments:
        raise ValueError("No slide segments to narrate")

    return segments
