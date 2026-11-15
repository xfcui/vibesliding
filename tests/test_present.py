"""Tests for narrated video segment collection and ffmpeg muxing."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from PIL import Image

from src.core.minimax_tts import language_boost_for
from src.core.parser import speech_for_tts
from src.present.mux import (
    build_presentation_video,
    concat_video_segments,
    render_slide_segment,
)
from src.present.segments import (
    audio_path_for_image,
    collect_slide_segments,
)


OUTLINE = """# Deck

---

## Slide 1: Cover
[Speech: Welcome everyone.]

---

## Slide 2: Body
[Speech: Here is the main point.]
"""


def test_speech_for_tts_strips_markdown() -> None:
    text = "Run **`pytest`** first — see [the docs](https://x.y).\n- Then *ship* it [pause]"
    assert speech_for_tts(text) == "Run pytest first — see the docs. Then ship it pause"


def test_speech_for_tts_keeps_plain_and_cjk_text() -> None:
    assert speech_for_tts("大家好，今天讲 **验证**。") == "大家好，今天讲 验证。"
    assert speech_for_tts("snake_case stays") == "snake_case stays"


def test_language_boost_for() -> None:
    assert language_boost_for("大家好") == "Chinese"
    assert language_boost_for("Hello everyone") == "auto"


def test_collect_slide_segments_cleans_speech(tmp_path: Path) -> None:
    Image.new("RGB", (64, 36), color="red").save(tmp_path / "slide_p01_v01.png")
    outline = "# Deck\n\n---\n\n## Slide 1: Cover\n[Speech: Welcome to **the** talk.]\n"
    segments = collect_slide_segments(tmp_path, outline)
    assert segments[0].speech_text == "Welcome to the talk."


def test_audio_path_for_image() -> None:
    assert audio_path_for_image(Path("slide_p01_v01.png")) == Path("slide_p01_v01.mp3")


def test_existing_slide_audio_prefers_mp3_then_wav(tmp_path: Path) -> None:
    from src.present.segments import existing_slide_audio

    image = tmp_path / "slide_p01_v01.png"
    image.write_bytes(b"png")
    assert existing_slide_audio(image) is None
    wav = image.with_suffix(".wav")
    wav.write_bytes(b"RIFF")
    assert existing_slide_audio(image) == wav
    mp3 = image.with_suffix(".mp3")
    mp3.write_bytes(b"ID3")
    assert existing_slide_audio(image) == mp3


def test_collect_slide_segments(tmp_path: Path) -> None:
    Image.new("RGB", (64, 36), color="red").save(tmp_path / "slide_p01_v01.png")
    Image.new("RGB", (64, 36), color="blue").save(tmp_path / "slide_p02_v01.png")

    segments = collect_slide_segments(tmp_path, OUTLINE)
    assert len(segments) == 2
    assert segments[0].slide_number == 1
    assert segments[0].speech_text == "Welcome everyone."
    assert segments[1].speech_text == "Here is the main point."


def test_collect_slide_segments_page_filter(tmp_path: Path) -> None:
    Image.new("RGB", (64, 36), color="red").save(tmp_path / "slide_p01_v01.png")
    Image.new("RGB", (64, 36), color="blue").save(tmp_path / "slide_p02_v01.png")

    segments = collect_slide_segments(tmp_path, OUTLINE, page_filter={2})
    assert len(segments) == 1
    assert segments[0].slide_number == 2


def test_render_slide_segment_invokes_ffmpeg(tmp_path: Path) -> None:
    image_path = tmp_path / "slide.png"
    Image.new("RGB", (64, 36), color="green").save(image_path)
    output_path = tmp_path / "segment.mp4"

    with patch("src.present.mux.subprocess.run") as mock_run:
        mock_run.return_value.returncode = 0
        render_slide_segment(
            "ffmpeg",
            image_path=image_path,
            audio_path=None,
            silent_seconds=2.5,
            output_path=output_path,
        )

    cmd = mock_run.call_args.args[0]
    assert cmd[0] == "ffmpeg"
    assert "-t" in cmd
    assert "2.500" in cmd
    assert "anullsrc" in "".join(cmd)
    assert "scale=1920:1080" in "".join(cmd)


def test_render_slide_segment_matches_audio_duration(tmp_path: Path) -> None:
    image_path = tmp_path / "slide.png"
    audio_path = tmp_path / "slide.mp3"
    Image.new("RGB", (64, 36), color="green").save(image_path)
    audio_path.write_bytes(b"fake")
    output_path = tmp_path / "segment.mp4"

    with (
        patch("src.present.mux.audio_duration_seconds", return_value=23.58),
        patch("src.present.mux.subprocess.run") as mock_run,
    ):
        mock_run.return_value.returncode = 0
        render_slide_segment(
            "ffmpeg",
            image_path=image_path,
            audio_path=audio_path,
            silent_seconds=2.5,
            output_path=output_path,
        )

    cmd = mock_run.call_args.args[0]
    assert "-t" in cmd
    assert "23.580" in cmd
    assert "apad" not in cmd
    assert "-shortest" not in cmd
    assert "atempo" not in cmd
    assert "setpts" not in "".join(cmd)


def test_render_slide_segment_holds_pause_after_audio(tmp_path: Path) -> None:
    image_path = tmp_path / "slide.png"
    audio_path = tmp_path / "slide.mp3"
    Image.new("RGB", (64, 36), color="green").save(image_path)
    audio_path.write_bytes(b"fake")
    output_path = tmp_path / "segment.mp4"

    with (
        patch("src.present.mux.audio_duration_seconds", return_value=23.58),
        patch("src.present.mux.subprocess.run") as mock_run,
    ):
        mock_run.return_value.returncode = 0
        render_slide_segment(
            "ffmpeg",
            image_path=image_path,
            audio_path=audio_path,
            silent_seconds=2.5,
            output_path=output_path,
            pause_seconds=0.5,
        )

    cmd = mock_run.call_args.args[0]
    assert "24.080" in cmd
    assert "apad=whole_dur=24.080" in cmd
    assert "atempo" not in cmd
    assert "setpts" not in "".join(cmd)


def test_render_slide_segment_extends_silent_hold(tmp_path: Path) -> None:
    image_path = tmp_path / "slide.png"
    Image.new("RGB", (64, 36), color="green").save(image_path)
    output_path = tmp_path / "segment.mp4"

    with patch("src.present.mux.subprocess.run") as mock_run:
        mock_run.return_value.returncode = 0
        render_slide_segment(
            "ffmpeg",
            image_path=image_path,
            audio_path=None,
            silent_seconds=2.5,
            output_path=output_path,
            pause_seconds=0.5,
        )

    cmd = mock_run.call_args.args[0]
    assert "3.000" in cmd
    assert "apad" not in cmd


def test_concat_video_segments_invokes_ffmpeg(tmp_path: Path) -> None:
    seg1 = tmp_path / "seg1.mp4"
    seg2 = tmp_path / "seg2.mp4"
    seg1.write_bytes(b"fake")
    seg2.write_bytes(b"fake")
    output_path = tmp_path / "out.mp4"

    with patch("src.present.mux.subprocess.run") as mock_run:
        mock_run.return_value.returncode = 0
        concat_video_segments("ffmpeg", [seg1, seg2], output_path)

    cmd = mock_run.call_args.args[0]
    assert cmd[0] == "ffmpeg"
    assert "-f" in cmd
    assert "concat" in cmd
    assert "+faststart" in cmd


def test_speech_audio_is_stale_tracks_sidecar(tmp_path: Path) -> None:
    from src.present.segments import speech_audio_is_stale, write_speech_sidecar

    image = tmp_path / "slide_p01_v01.png"
    image.write_bytes(b"png")
    assert speech_audio_is_stale(image, "Hello") is True

    audio = image.with_suffix(".mp3")
    audio.write_bytes(b"ID3")
    # Legacy audio without sidecar stays fresh unless --force-tts is passed
    assert speech_audio_is_stale(image, "Hello") is False

    write_speech_sidecar(image, "Hello")
    assert speech_audio_is_stale(image, "Hello") is False
    assert speech_audio_is_stale(image, "Updated speech") is True


def test_build_presentation_video(tmp_path: Path) -> None:
    image_path = tmp_path / "slide_p01_v01.png"
    Image.new("RGB", (64, 36), color="red").save(image_path)
    segments = collect_slide_segments(tmp_path, OUTLINE, page_filter={1})
    output_path = tmp_path / "deck.mp4"

    with (
        patch("src.present.mux.resolve_ffmpeg", return_value="ffmpeg"),
        patch("src.present.mux.render_slide_segment") as mock_render,
        patch("src.present.mux.concat_video_segments") as mock_concat,
    ):
        count = build_presentation_video(segments, output_path, silent_seconds=3.0)

    assert count == 1
    assert mock_render.call_count == 1
    assert mock_render.call_args.kwargs["pause_seconds"] == 0.0
    mock_concat.assert_called_once()


def test_build_presentation_video_pauses_between_slides(tmp_path: Path) -> None:
    Image.new("RGB", (64, 36), color="red").save(tmp_path / "slide_p01_v01.png")
    Image.new("RGB", (64, 36), color="blue").save(tmp_path / "slide_p02_v01.png")
    segments = collect_slide_segments(tmp_path, OUTLINE)
    output_path = tmp_path / "deck.mp4"

    with (
        patch("src.present.mux.resolve_ffmpeg", return_value="ffmpeg"),
        patch("src.present.mux.render_slide_segment") as mock_render,
        patch("src.present.mux.concat_video_segments"),
    ):
        build_presentation_video(segments, output_path, silent_seconds=3.0, pause_seconds=0.5)

    pauses = [call.kwargs["pause_seconds"] for call in mock_render.call_args_list]
    assert pauses == [0.5, 0.0]
