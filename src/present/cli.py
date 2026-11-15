"""CLI entry point for narrated video export (`python -m src.present.cli`)."""

from __future__ import annotations

import asyncio
import re
from pathlib import Path

import click
from click.core import ParameterSource
from dotenv import load_dotenv

from src.render.cli import parse_page_spec
from src.core.config import (
    OpenRouterTtsConfig,
    load_minimax_tts_config,
    load_openrouter_tts_config,
    load_present_tts_config,
)
from src.core.validate import CJK_CHAR_PATTERN
from src.core.paths import (
    DEFAULT_SCRIPT_PATH,
    DEFAULT_WORK_DIR,
    presentation_video_path,
    read_nonempty_text,
    timestamp_from_image_dir,
    timestamp_slug,
)
from src.present.mux import (
    DEFAULT_SLIDE_PAUSE_SECONDS,
    build_presentation_video,
    probe_duration_seconds,
)
from src.present.segments import (
    collect_slide_segments,
    existing_slide_audio,
    speech_audio_is_stale,
    write_speech_sidecar,
)

load_dotenv()


def _parse_page_spec_or_usage(page: str | None) -> set[int] | None:
    try:
        return parse_page_spec(page)
    except ValueError as exc:
        raise click.UsageError(str(exc)) from exc


def _snapshot_scripts(image_dir: Path) -> list[Path]:
    """Prefer ``script_*.md`` snapshots, else ``outline_*.md``, oldest first."""
    scripts = list(image_dir.glob("script_*.md"))
    pool = scripts or list(image_dir.glob("outline_*.md"))
    return sorted(pool, key=lambda path: (path.stat().st_mtime, path.name))


def _resolve_script_path(
    image_dir: Path,
    script_path: Path,
    *,
    explicit: bool,
) -> Path:
    if script_path.is_file():
        return script_path
    if explicit:
        raise click.UsageError(f"Script not found: {script_path.resolve()}")

    snapshots = _snapshot_scripts(image_dir)
    if not snapshots:
        raise click.UsageError(
            f"Script not found: {script_path.resolve()}. "
            "Pass --script or ensure the render output directory contains a script snapshot."
        )
    chosen = snapshots[-1]
    click.echo(
        f"Script not found: {script_path.resolve()}. Using {chosen.resolve()}",
        err=True,
    )
    return chosen


_LATIN_LETTER = re.compile(r"[A-Za-z]")


def narration_is_chinese(texts: list[str]) -> bool:
    """True when the speech to synthesize is mainly Chinese.

    A handful of CJK characters in an English script stays on OpenRouter.
    Chinese narration with Latin names still counts as Chinese.
    """
    sample = "\n".join(text for text in texts if text.strip())
    cjk = len(CJK_CHAR_PATTERN.findall(sample))
    if cjk < 8:
        return False
    return cjk >= len(_LATIN_LETTER.findall(sample))


def _store_speech_audio(segment, audio: bytes) -> None:
    """Write WAV/MP3 bytes beside the PNG, removing any other-format sibling."""
    suffix = ".wav" if audio.startswith(b"RIFF") else segment.audio_path.suffix
    other_suffix = ".mp3" if suffix == ".wav" else ".wav"
    segment.image_path.with_suffix(other_suffix).unlink(missing_ok=True)
    segment.image_path.with_suffix(suffix).write_bytes(audio)
    write_speech_sidecar(segment.image_path, segment.speech_text)


async def _synthesize_speech(
    segments: list,
    *,
    reference_audio: Path | None,
    voice_id: str | None,
    api_key_override: str | None,
    tts_model_override: str | None,
    tts_voice_override: str | None,
    force_tts: bool = False,
) -> None:
    """Synthesize slide speech: OpenRouter for English, MiniMax for Chinese.

    Only slides missing audio, with stale ``.speech.txt`` sidecars, or all
    slides under ``--force-tts`` are synthesized. ``--tts-model`` pins one
    provider for the whole run; otherwise the speech of the whole script
    chooses, including when only some slides are re-synthesized.
    """
    pending = [
        (index, segment)
        for index, segment in enumerate(segments)
        if segment.has_speech
        and (
            force_tts
            or speech_audio_is_stale(segment.image_path, segment.speech_text)
        )
    ]
    if not pending:
        return

    texts = [segment.speech_text or "" for _, segment in pending]
    deck_speech = [
        segment.speech_text or "" for segment in segments if segment.has_speech
    ]
    if tts_model_override:
        config = load_present_tts_config(
            api_key_override=api_key_override,
            tts_model_override=tts_model_override,
            tts_voice_override=tts_voice_override,
        )
    elif narration_is_chinese(deck_speech or texts):
        config = load_minimax_tts_config(
            api_key_override=api_key_override,
            tts_voice_override=tts_voice_override,
        )
    else:
        config = load_openrouter_tts_config(
            api_key_override=api_key_override,
            tts_voice_override=tts_voice_override,
        )
    if isinstance(config, OpenRouterTtsConfig):
        if reference_audio is not None or voice_id:
            raise click.UsageError(
                "Voice cloning flags are for MiniMax TTS models. "
                "This model uses a studio voice via --voice."
            )
        if not config.api_key:
            raise RuntimeError(
                "OpenRouter API key is required. Set OPENROUTER_API_KEY, "
                "[openrouter] api_key in .env, or pass --api-key."
            )
        from src.core.openrouter_tts import synthesize_speech_parallel

        selected_voice = config.tts_voice
        synthesize = synthesize_speech_parallel
        synth_kwargs: dict = {}
    else:
        from src.core.minimax_tts import (
            setup_cloned_voice,
            synthesize_speech_parallel,
        )

        if not config.api_key:
            raise RuntimeError(
                "MiniMax API key is required. Set MINIMAX_API_KEY, "
                "[minimax] api_key in .env, or pass --api-key."
            )
        voice_id_to_use: str | None = voice_id
        if reference_audio is not None:
            click.echo("Cloning voice via MiniMax...")
            voice_id_to_use = await setup_cloned_voice(config, reference_audio)
            click.echo(f"Voice cloned: {voice_id_to_use}")
        selected_voice = voice_id_to_use or config.tts_voice
        synthesize = synthesize_speech_parallel
        synth_kwargs = {"voice_id": voice_id_to_use}

    click.echo(
        f"Synthesizing {len(pending)}/{len(segments)} slide(s) — "
        f"Using TTS model: {config.tts_model}, voice: {selected_voice}"
    )

    results = await synthesize(
        config,
        texts,
        desc="Speech synthesis",
        **synth_kwargs,
    )
    if len(pending) != len(results):
        raise RuntimeError(
            f"TTS result count mismatch: {len(results)} results for {len(pending)} slides"
        )
    for (_index, segment), result in zip(pending, results):
        if isinstance(result, Exception):
            raise RuntimeError(
                f"TTS failed for slide {segment.slide_number}: {result}"
            ) from result
        _store_speech_audio(segment, result)


def _format_mm_ss(seconds: float) -> str:
    mins = int(seconds // 60)
    secs = seconds - mins * 60
    return f"{mins}:{secs:04.1f}"


def _echo_duration_summary(
    segments: list,
    video_path: Path,
    *,
    silent_seconds: float,
    pause_seconds: float,
) -> None:
    audio_total = 0.0
    measured = 0
    per_slide: list[str] = []
    for segment in segments:
        audio = existing_slide_audio(segment.image_path)
        if audio is None:
            dur = silent_seconds
            audio_total += dur
            per_slide.append(f"p{segment.slide_number:02d}={dur:.1f}s(silent)")
        else:
            dur = probe_duration_seconds(audio)
            if dur is not None:
                measured += 1
                audio_total += dur
                per_slide.append(f"p{segment.slide_number:02d}={dur:.2f}s")

    gaps = max(len(segments) - 1, 0)
    pause_total = gaps * pause_seconds
    if measured > 0:
        click.echo("Slide audio durations: " + ", ".join(per_slide))
        click.echo(
            f"Total audio duration: {_format_mm_ss(audio_total)} ({audio_total:.2f}s)"
        )
        if pause_total > 0:
            click.echo(
                f"Pauses between slides: {gaps} × {pause_seconds:.2f}s "
                f"= {pause_total:.2f}s (none after the last slide)"
            )
            expected = audio_total + pause_total
            click.echo(
                f"Expected video duration: {_format_mm_ss(expected)} ({expected:.2f}s)"
            )
    video_dur = probe_duration_seconds(video_path)
    if video_dur is not None:
        click.echo(
            f"Video duration: {_format_mm_ss(video_dur)} ({video_dur:.2f}s)"
        )


def _run_narrate(
    *,
    image_dir: Path,
    work_dir: Path,
    script_path: Path,
    script_explicit: bool,
    page: str | None,
    variant: str | None,
    api_key: str | None,
    tts_model: str | None,
    voice: str | None,
    reference_audio: Path | None,
    voice_id: str | None,
    mux_only: bool,
    force_tts: bool,
    silent_seconds: float,
    pause_seconds: float,
) -> None:
    if silent_seconds <= 0:
        raise click.UsageError("--silent-seconds must be greater than 0.")
    if pause_seconds < 0:
        raise click.UsageError("--pause-seconds must be 0 or greater.")

    if not image_dir.is_dir():
        raise click.UsageError(f"Image directory not found: {image_dir.resolve()}")

    resolved_script = _resolve_script_path(
        image_dir, script_path, explicit=script_explicit
    )
    script_text = read_nonempty_text(resolved_script, label="Script file")
    page_numbers = _parse_page_spec_or_usage(page)
    variant_numbers = _parse_page_spec_or_usage(variant)

    try:
        segments = collect_slide_segments(
            image_dir,
            script_text,
            page_filter=page_numbers,
            variant_filter=variant_numbers,
        )
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc

    if not mux_only:
        try:
            asyncio.run(
                _synthesize_speech(
                    segments,
                    reference_audio=reference_audio,
                    voice_id=voice_id,
                    api_key_override=api_key,
                    tts_model_override=tts_model,
                    tts_voice_override=voice,
                    force_tts=force_tts,
                )
            )
        except RuntimeError as exc:
            raise click.ClickException(str(exc)) from exc

    ts = timestamp_from_image_dir(image_dir) or timestamp_slug()
    video_path = presentation_video_path(work_dir, ts)
    try:
        segment_count = build_presentation_video(
            segments,
            video_path,
            silent_seconds=silent_seconds,
            pause_seconds=pause_seconds,
        )
    except Exception as exc:
        raise click.ClickException(f"Failed to build narrated video: {exc}") from exc

    click.echo(
        f"Created {video_path.name} ({segment_count} slide(s)) in {work_dir.resolve()}"
    )
    click.echo(f"Video: {video_path.resolve()}")
    _echo_duration_summary(
        segments,
        video_path,
        silent_seconds=silent_seconds,
        pause_seconds=pause_seconds,
    )
    if reference_audio is not None and not mux_only:
        click.echo(
            f"Voice clone reference: {reference_audio.resolve()} (provider: MiniMax)"
        )


@click.command()
@click.option(
    "--work",
    "work_dir",
    type=click.Path(path_type=Path),
    default=DEFAULT_WORK_DIR,
    show_default=True,
    help="Work directory for video_YYYYMMDD.mp4 output.",
)
@click.option(
    "--script",
    "script_path",
    type=click.Path(path_type=Path),
    default=DEFAULT_SCRIPT_PATH,
    show_default=True,
    help=(
        "Script with [Speech:] tags. When this option is omitted and the default "
        "file is missing, uses the newest script_*.md snapshot in --output."
    ),
)
@click.option(
    "--output",
    "image_dir",
    type=click.Path(path_type=Path),
    required=True,
    help="Compose image directory containing slide_p##_v##.png files.",
)
@click.option(
    "--page",
    type=str,
    default=None,
    help="Slides to include (e.g. '1', '1,3,5', '1-5'). Default: all slides.",
)
@click.option(
    "--variant",
    type=str,
    default=None,
    help="Variant numbers to include (e.g. '1' or '1,2'). Default: all variants.",
)
@click.option(
    "--api-key",
    default=None,
    help=(
        "API key for the provider chosen for this script. English speech uses "
        "OPENROUTER_API_KEY or [openrouter] api_key; Chinese speech uses "
        "MINIMAX_API_KEY or [minimax] api_key."
    ),
)
@click.option(
    "--tts-model",
    default=None,
    help=(
        "Force one TTS model for the whole run. Omit to use OpenRouter for English "
        "speech and MiniMax for Chinese speech. A provider/model slug uses OpenRouter."
    ),
)
@click.option(
    "--voice",
    default=None,
    help=(
        "Voice for the provider chosen for this script. "
        "OpenRouter defaults to Charon; MiniMax defaults to "
        "Chinese (Mandarin)_Male_Announcer. "
        "Ignored when --voice-id is set; preset fallback when using --reference-audio."
    ),
)
@click.option(
    "--reference-audio",
    type=click.Path(path_type=Path, exists=False),
    default=None,
    help=(
        "Path to a clean recording of your voice (WAV/MP3/FLAC). "
        "Uses MiniMax voice cloning."
    ),
)
@click.option(
    "--voice-id",
    default=None,
    help=(
        "Saved / standard MiniMax voice ID (alternative to --reference-audio)."
    ),
)
@click.option(
    "--mux-only",
    is_flag=True,
    default=False,
    help=(
        "Skip TTS and mux existing slide_p##_v##.mp3/.wav files next to PNGs "
        "(no API calls)."
    ),
)
@click.option(
    "--force-tts",
    is_flag=True,
    default=False,
    help=(
        "Re-synthesize TTS for all slides even when matching audio already exists."
    ),
)
@click.option(
    "--silent-seconds",
    type=float,
    default=3.0,
    show_default=True,
    help="Duration for slides without speech or missing audio.",
)
@click.option(
    "--pause-seconds",
    type=float,
    default=DEFAULT_SLIDE_PAUSE_SECONDS,
    show_default=True,
    help=(
        "Silence between slides, holding the current still before the cut. "
        "The last slide has no trailing pause. Use 0 for hard cuts."
    ),
)
def main(
    work_dir: Path,
    script_path: Path,
    image_dir: Path,
    page: str | None,
    variant: str | None,
    api_key: str | None,
    tts_model: str | None,
    voice: str | None,
    reference_audio: Path | None,
    voice_id: str | None,
    mux_only: bool,
    force_tts: bool,
    silent_seconds: float,
    pause_seconds: float,
) -> None:
    """Record slide images and script speech tags into a narrated MP4 video."""
    if reference_audio is not None and voice_id:
        raise click.UsageError("Use either --reference-audio or --voice-id, not both.")
    if reference_audio is not None and not reference_audio.is_file():
        raise click.UsageError(
            f"Reference audio not found: {reference_audio.resolve()}"
        )

    script_explicit = (
        click.get_current_context().get_parameter_source("script_path")
        is not ParameterSource.DEFAULT
    )
    _run_narrate(
        image_dir=image_dir,
        work_dir=work_dir,
        script_path=script_path,
        script_explicit=script_explicit,
        page=page,
        variant=variant,
        api_key=api_key,
        tts_model=tts_model,
        voice=voice,
        reference_audio=reference_audio,
        voice_id=voice_id,
        mux_only=mux_only,
        force_tts=force_tts,
        silent_seconds=silent_seconds,
        pause_seconds=pause_seconds,
    )


if __name__ == "__main__":
    main()
