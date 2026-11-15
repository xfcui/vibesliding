"""Assemble slide images and audio into a 1920x1080 narrated MP4 via ffmpeg."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Final

from src.present.segments import SlideSegment, existing_slide_audio

OUTPUT_VIDEO_FILTER: Final[str] = (
    "scale=1920:1080:force_original_aspect_ratio=decrease,"
    "pad=1920:1080:(ow-iw)/2:(oh-ih)/2,setsar=1"
)

# Hold the current still in silence after narration, before the next slide.
# The last slide gets no trailing pause.
DEFAULT_SLIDE_PAUSE_SECONDS: Final[float] = 0.6


class FfmpegNotFoundError(RuntimeError):
    """Raised when ffmpeg or ffprobe is not available on PATH."""


def audio_duration_seconds(path: Path) -> float:
    """Return the duration of an audio or video file in seconds.

    The looped still does not end on its own, so each slide is cut to this
    length. That keeps narration at 1× instead of letting the picture run long.
    """
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        raise FfmpegNotFoundError(
            "ffprobe is required to match each slide to its narration."
        )
    result = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=nw=1:nk=1",
            str(path),
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        detail = (result.stderr or "").strip()
        raise RuntimeError(
            f"ffprobe failed for {path.name}" + (f": {detail}" if detail else "")
        )
    try:
        duration = float((result.stdout or "").strip())
    except ValueError as exc:
        raise RuntimeError(f"ffprobe returned no duration for {path.name}") from exc
    if duration <= 0:
        raise RuntimeError(f"Audio duration must be positive for {path.name}")
    return duration


def probe_duration_seconds(path: Path) -> float | None:
    """Best-effort ffprobe duration for reporting; returns None if unavailable."""
    if not path.is_file() or not shutil.which("ffprobe"):
        return None
    try:
        return audio_duration_seconds(path)
    except Exception:
        return None


def resolve_ffmpeg() -> str:
    """Return an ``ffmpeg`` executable from PATH or imageio-ffmpeg."""
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        return ffmpeg
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        pass
    raise FfmpegNotFoundError(
        "ffmpeg is required for narrated video export. "
        "Install ffmpeg (https://ffmpeg.org/download.html) or "
        "pip install imageio-ffmpeg."
    )


def render_slide_segment(
    ffmpeg: str,
    *,
    image_path: Path,
    audio_path: Path | None,
    silent_seconds: float,
    output_path: Path,
    pause_seconds: float = 0.0,
) -> None:
    """Render one still-image 1920x1080 slide segment to MP4.

    ``pause_seconds`` holds the still in silence after the narration (or after
    a silent slide) so the next slide does not cut in on the last word.
    """
    if pause_seconds < 0:
        raise ValueError("pause_seconds must be 0 or greater")

    output_path.parent.mkdir(parents=True, exist_ok=True)

    # Uniform 1920x1080 video and stereo 44.1 kHz AAC audio across segments
    # prevent gaps, resolution mismatches, and desync when copy-concatenating.
    if audio_path is not None and audio_path.is_file():
        # -shortest leaves the looped still running past the audio, so the
        # container is longer than the narration. Cut to the audio duration
        # plus the between-slide hold, and do not time-stretch.
        duration = audio_duration_seconds(audio_path) + pause_seconds
        cmd: list[str] = [
            ffmpeg,
            "-y",
            "-loop",
            "1",
            "-r",
            "25",
            "-i",
            str(image_path),
            "-i",
            str(audio_path),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
        ]
        if pause_seconds > 0:
            cmd.extend(["-af", f"apad=whole_dur={duration:.3f}"])
        cmd.extend(
            [
                "-c:v",
                "libx264",
                "-tune",
                "stillimage",
                "-pix_fmt",
                "yuv420p",
                "-vf",
                OUTPUT_VIDEO_FILTER,
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-ac",
                "2",
                "-ar",
                "44100",
                "-t",
                f"{duration:.3f}",
                str(output_path),
            ]
        )
    else:
        # Silent slide: generate a silent audio track of identical format
        # to ensure perfect concatenation stream matching.
        duration = silent_seconds + pause_seconds
        cmd = [
            ffmpeg,
            "-y",
            "-loop",
            "1",
            "-r",
            "25",
            "-i",
            str(image_path),
            "-f",
            "lavfi",
            "-i",
            "anullsrc=channel_layout=stereo:sample_rate=44100",
            "-t",
            f"{duration:.3f}",
            "-c:v",
            "libx264",
            "-tune",
            "stillimage",
            "-pix_fmt",
            "yuv420p",
            "-vf",
            OUTPUT_VIDEO_FILTER,
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            str(output_path),
        ]

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        stderr = (result.stderr or "").strip()
        raise RuntimeError(
            f"ffmpeg failed for slide {image_path.name}"
            + (f": {stderr}" if stderr else "")
        )


def concat_video_segments(ffmpeg: str, segment_paths: list[Path], output_path: Path) -> None:
    """Concatenate rendered slide segments into one MP4."""
    if not segment_paths:
        raise ValueError("At least one video segment is required")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w",
        suffix=".txt",
        delete=False,
        encoding="utf-8",
    ) as list_file:
        for segment_path in segment_paths:
            escaped = str(segment_path.resolve()).replace("'", "'\\''")
            list_file.write(f"file '{escaped}'\n")
        list_path = Path(list_file.name)

    try:
        result = subprocess.run(
            [
                ffmpeg,
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(list_path),
                "-c",
                "copy",
                "-movflags",
                "+faststart",
                str(output_path),
            ],
            capture_output=True,
            text=True,
        )
    finally:
        list_path.unlink(missing_ok=True)

    if result.returncode != 0:
        stderr = (result.stderr or "").strip()
        raise RuntimeError(
            "ffmpeg concat failed"
            + (f": {stderr}" if stderr else "")
        )


def build_presentation_video(
    segments: list[SlideSegment],
    output_path: Path,
    *,
    silent_seconds: float = 3.0,
    pause_seconds: float = DEFAULT_SLIDE_PAUSE_SECONDS,
) -> int:
    """Mux slide segments into a single narrated MP4.

    Each segment uses a sibling ``.mp3`` or ``.wav`` when that file exists;
    otherwise the slide is shown for ``silent_seconds`` with a silent audio track.
    Every slide except the last holds for ``pause_seconds`` of silence after
    its narration so the cut to the next slide is not immediate.
    """
    if not segments:
        raise ValueError("At least one slide segment is required")
    if pause_seconds < 0:
        raise ValueError("pause_seconds must be 0 or greater")

    ffmpeg = resolve_ffmpeg()
    rendered: list[Path] = []
    last_index = len(segments) - 1

    with tempfile.TemporaryDirectory(prefix="vibesliding_present_") as tmp_dir:
        tmp = Path(tmp_dir)
        for index, segment in enumerate(segments):
            segment_path = tmp / f"segment_{index:04d}.mp4"
            audio_path = existing_slide_audio(segment.image_path)
            render_slide_segment(
                ffmpeg,
                image_path=segment.image_path,
                audio_path=audio_path,
                silent_seconds=silent_seconds,
                output_path=segment_path,
                pause_seconds=0.0 if index == last_index else pause_seconds,
            )
            rendered.append(segment_path)

        concat_video_segments(ffmpeg, rendered, output_path)

    return len(segments)
