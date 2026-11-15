"""Tests for narrate CLI."""

from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import patch

import pytest
from click.testing import CliRunner
from PIL import Image

from src.present.cli import main, narration_is_chinese

OUTLINE = """# Deck

---

## Slide 1: Cover
[Speech: Hello world.]
"""


@pytest.fixture
def image_dir(tmp_path: Path) -> Path:
    directory = tmp_path / "image_test"
    directory.mkdir()
    Image.new("RGB", (64, 36), color="red").save(directory / "slide_p01_v01.png")
    outline = directory / "outline_16.md"
    outline.write_text(OUTLINE, encoding="utf-8")
    return directory


def test_narrate_mux_only(image_dir: Path, tmp_path: Path) -> None:
    runner = CliRunner()
    with patch("src.present.cli.build_presentation_video", return_value=1) as mock_build:
        result = runner.invoke(
            main,
            [
                "--output",
                str(image_dir),
                "--work",
                str(tmp_path),
                "--mux-only",
            ],
        )

    assert result.exit_code == 0, result.output
    mock_build.assert_called_once()
    assert mock_build.call_args.kwargs["pause_seconds"] == 0.6


def test_narrate_pause_seconds_override(image_dir: Path, tmp_path: Path) -> None:
    runner = CliRunner()
    with patch("src.present.cli.build_presentation_video", return_value=1) as mock_build:
        result = runner.invoke(
            main,
            [
                "--output",
                str(image_dir),
                "--work",
                str(tmp_path),
                "--mux-only",
                "--pause-seconds",
                "0",
            ],
        )

    assert result.exit_code == 0, result.output
    assert mock_build.call_args.kwargs["pause_seconds"] == 0.0

    rejected = runner.invoke(
        main,
        [
            "--output",
            str(image_dir),
            "--work",
            str(tmp_path),
            "--mux-only",
            "--pause-seconds",
            "-1",
        ],
    )
    assert rejected.exit_code != 0
    assert "pause-seconds" in rejected.output


def test_narrate_success(image_dir: Path, tmp_path: Path) -> None:
    runner = CliRunner()
    with (
        patch("src.present.cli.build_presentation_video", return_value=1) as mock_build,
        patch("src.core.minimax_tts.synthesize_speech_parallel", return_value=[b"fake-mp3"]) as mock_synth,
    ):
        result = runner.invoke(
            main,
            [
                "--output",
                str(image_dir),
                "--work",
                str(tmp_path),
                "--api-key",
                "fake-minimax-key",
                "--tts-model",
                "speech-2.8-hd",
            ],
        )

    assert result.exit_code == 0, result.output
    mock_build.assert_called_once()
    mock_synth.assert_called_once()


def test_narrate_with_reference_audio(image_dir: Path, tmp_path: Path) -> None:
    ref = tmp_path / "voice.wav"
    ref.write_bytes(b"RIFFfake")
    runner = CliRunner()
    with (
        patch("src.present.cli.build_presentation_video", return_value=1) as mock_build,
        patch("src.core.minimax_tts.setup_cloned_voice", return_value="cloned-voice-id") as mock_clone,
        patch("src.core.minimax_tts.synthesize_speech_parallel", return_value=[b"fake-mp3"]) as mock_synth,
    ):
        result = runner.invoke(
            main,
            [
                "--output",
                str(image_dir),
                "--work",
                str(tmp_path),
                "--reference-audio",
                str(ref),
                "--api-key",
                "fake-minimax-key",
                "--tts-model",
                "speech-2.8-hd",
            ],
        )

    assert result.exit_code == 0, result.output
    mock_build.assert_called_once()
    mock_clone.assert_called_once()
    mock_synth.assert_called_once()


def test_narrate_requires_output() -> None:
    runner = CliRunner()
    result = runner.invoke(main, [])
    assert result.exit_code != 0
    assert "Missing option '--output'" in result.output


def test_narrate_missing_image_dir(tmp_path: Path) -> None:
    runner = CliRunner()
    result = runner.invoke(
        main,
        [
            "--output",
            str(tmp_path / "missing"),
            "--work",
            str(tmp_path),
            "--mux-only",
        ],
    )
    assert result.exit_code != 0
    assert "Image directory not found" in result.output


def test_narrate_explicit_missing_script_does_not_use_snapshot(
    image_dir: Path, tmp_path: Path
) -> None:
    runner = CliRunner()
    missing = tmp_path / "script_99.md"
    with patch("src.present.cli.build_presentation_video") as mock_build:
        result = runner.invoke(
            main,
            [
                "--output",
                str(image_dir),
                "--work",
                str(tmp_path),
                "--script",
                str(missing),
                "--mux-only",
            ],
        )

    assert result.exit_code != 0
    assert "Script not found" in result.output
    assert "Using " not in result.output
    mock_build.assert_not_called()


def test_narrate_omitted_script_uses_newest_snapshot(
    image_dir: Path, tmp_path: Path
) -> None:
    older = image_dir / "script_25.md"
    newer = image_dir / "script_16.md"
    older.write_text(OUTLINE, encoding="utf-8")
    newer.write_text(OUTLINE, encoding="utf-8")
    os.utime(older, (1_000, 1_000))
    os.utime(newer, (2_000, 2_000))

    runner = CliRunner()
    with patch("src.present.cli.build_presentation_video", return_value=1):
        result = runner.invoke(
            main,
            [
                "--output",
                str(image_dir),
                "--work",
                str(tmp_path),
                "--mux-only",
            ],
        )

    assert result.exit_code == 0, result.output
    assert f"Using {newer.resolve()}" in result.output
    assert str(older.resolve()) not in result.output.split("Using ", 1)[-1]


def test_narrate_rejects_both_reference_audio_and_voice_id(
    image_dir: Path, tmp_path: Path
) -> None:
    ref = tmp_path / "voice.wav"
    ref.write_bytes(b"RIFFfake")
    runner = CliRunner()
    result = runner.invoke(
        main,
        [
            "--output",
            str(image_dir),
            "--work",
            str(tmp_path),
            "--reference-audio",
            str(ref),
            "--voice-id",
            "saved-voice-123",
        ],
    )
    assert result.exit_code != 0
    assert "not both" in result.output


def test_narration_is_chinese() -> None:
    assert narration_is_chinese(["Hello everyone, this is the plan."]) is False
    assert narration_is_chinese(["Gene BRCA1 is one example."]) is False
    assert narration_is_chinese(["大家好，这项研究要解决深海同源酶在低温下失活的问题。"]) is True
    assert (
        narration_is_chinese(
            ["深海同源酶在低温高压下失活，CAZyme 家族的 GH16 给出了可执行的下一步。"]
        )
        is True
    )


def _both_providers_env(path: Path) -> None:
    path.write_text(
        "provider = openrouter\n"
        "max_concurrent = 2\n\n"
        "[openrouter]\n"
        "api_key = sk-or-test\n"
        "tts_model = google/gemini-3.8-flash-tts\n"
        "tts_voice = Charon\n"
        "use_proxy = false\n\n"
        "[minimax]\n"
        "api_key = mm-key\n"
        "tts_model = speech-2.8-hd\n"
        "tts_voice = Chinese (Mandarin)_Male_Announcer\n",
        encoding="utf-8",
    )


def test_narrate_english_speech_uses_openrouter_when_both_configured(
    image_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = tmp_path / "present.env"
    _both_providers_env(env)
    monkeypatch.setattr("src.core.config.DEFAULT_CONFIG_PATH", env)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_TTS_MODEL", raising=False)
    monkeypatch.delenv("OPENROUTER_TTS_VOICE", raising=False)
    monkeypatch.delenv("MINIMAX_API_KEY", raising=False)
    monkeypatch.delenv("MINIMAX_TTS_MODEL", raising=False)
    monkeypatch.delenv("MINIMAX_TTS_VOICE", raising=False)
    wav = b"RIFF" + b"\x00" * 32
    runner = CliRunner()
    with (
        patch("src.present.cli.build_presentation_video", return_value=1),
        patch(
            "src.core.openrouter_tts.synthesize_speech_parallel",
            return_value=[wav],
        ) as mock_openrouter,
        patch("src.core.minimax_tts.synthesize_speech_parallel") as mock_minimax,
    ):
        result = runner.invoke(
            main,
            ["--output", str(image_dir), "--work", str(tmp_path)],
        )

    assert result.exit_code == 0, result.output
    assert "Using TTS model: google/gemini-3.8-flash-tts, voice: Charon" in result.output
    mock_openrouter.assert_called_once()
    mock_minimax.assert_not_called()


def test_narrate_chinese_speech_uses_minimax_when_both_configured(
    image_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    script = tmp_path / "script_zh.md"
    script.write_text(
        "# Deck\n\n---\n\n## Slide 1: 封面\n"
        "[Speech: 大家好，这项研究要解决深海同源酶在低温高压下失活的问题。]\n",
        encoding="utf-8",
    )
    env = tmp_path / "present.env"
    _both_providers_env(env)
    monkeypatch.setattr("src.core.config.DEFAULT_CONFIG_PATH", env)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_TTS_MODEL", raising=False)
    monkeypatch.delenv("OPENROUTER_TTS_VOICE", raising=False)
    monkeypatch.delenv("MINIMAX_API_KEY", raising=False)
    monkeypatch.delenv("MINIMAX_TTS_MODEL", raising=False)
    monkeypatch.delenv("MINIMAX_TTS_VOICE", raising=False)
    runner = CliRunner()
    with (
        patch("src.present.cli.build_presentation_video", return_value=1),
        patch("src.core.openrouter_tts.synthesize_speech_parallel") as mock_openrouter,
        patch(
            "src.core.minimax_tts.synthesize_speech_parallel",
            return_value=[b"fake-mp3"],
        ) as mock_minimax,
    ):
        result = runner.invoke(
            main,
            [
                "--output",
                str(image_dir),
                "--work",
                str(tmp_path),
                "--script",
                str(script),
            ],
        )

    assert result.exit_code == 0, result.output
    assert (
        "Using TTS model: speech-2.8-hd, voice: Chinese (Mandarin)_Male_Announcer"
        in result.output
    )
    mock_minimax.assert_called_once()
    mock_openrouter.assert_not_called()
    config = mock_minimax.call_args.args[0]
    assert config.api_key == "mm-key"
    assert (image_dir / "slide_p01_v01.mp3").read_bytes() == b"fake-mp3"


def test_narrate_chinese_deck_keeps_minimax_when_one_slide_is_edited(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    image_dir = tmp_path / "image_test"
    image_dir.mkdir()
    p1 = image_dir / "slide_p01_v01.png"
    p2 = image_dir / "slide_p02_v01.png"
    Image.new("RGB", (64, 36), color="red").save(p1)
    Image.new("RGB", (64, 36), color="blue").save(p2)
    chinese = "大家好，这项研究要解决深海同源酶在低温高压下失活的问题。"
    (image_dir / "slide_p01_v01.mp3").write_bytes(b"old-mp3")
    (image_dir / "slide_p01_v01.speech.txt").write_text(chinese, encoding="utf-8")
    (image_dir / "slide_p02_v01.mp3").write_bytes(b"old-mp3-2")
    (image_dir / "slide_p02_v01.speech.txt").write_text("Old line.", encoding="utf-8")

    script = tmp_path / "script.md"
    script.write_text(
        "# Deck\n\n---\n\n## Slide 1: 封面\n"
        f"[Speech: {chinese}]\n\n---\n\n"
        "## Slide 2: Next\n[Speech: Next.]\n",
        encoding="utf-8",
    )
    env = tmp_path / "present.env"
    _both_providers_env(env)
    monkeypatch.setattr("src.core.config.DEFAULT_CONFIG_PATH", env)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_TTS_MODEL", raising=False)
    monkeypatch.delenv("OPENROUTER_TTS_VOICE", raising=False)
    monkeypatch.delenv("MINIMAX_API_KEY", raising=False)
    monkeypatch.delenv("MINIMAX_TTS_MODEL", raising=False)
    monkeypatch.delenv("MINIMAX_TTS_VOICE", raising=False)
    runner = CliRunner()
    with (
        patch("src.present.cli.build_presentation_video", return_value=2),
        patch("src.core.openrouter_tts.synthesize_speech_parallel") as mock_openrouter,
        patch(
            "src.core.minimax_tts.synthesize_speech_parallel",
            return_value=[b"new-mp3"],
        ) as mock_minimax,
    ):
        result = runner.invoke(
            main,
            ["--output", str(image_dir), "--work", str(tmp_path), "--script", str(script)],
        )

    assert result.exit_code == 0, result.output
    assert "Using TTS model: speech-2.8-hd" in result.output
    mock_openrouter.assert_not_called()
    mock_minimax.assert_called_once()
    assert mock_minimax.call_args.args[1] == ["Next."]
    assert p1.with_suffix(".mp3").read_bytes() == b"old-mp3"
    assert p2.with_suffix(".mp3").read_bytes() == b"new-mp3"


def test_narrate_uses_openrouter_tts_model_from_config(
    image_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = tmp_path / "present.env"
    env.write_text(
        "provider = openrouter\n"
        "max_concurrent = 2\n\n"
        "[openrouter]\n"
        "api_key = sk-or-test\n"
        "tts_model = google/gemini-3.8-flash-tts\n"
        "use_proxy = false\n",
        encoding="utf-8",
    )
    monkeypatch.setattr("src.core.config.DEFAULT_CONFIG_PATH", env)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_TTS_MODEL", raising=False)
    monkeypatch.delenv("OPENROUTER_TTS_VOICE", raising=False)
    wav = b"RIFF" + b"\x00" * 32
    runner = CliRunner()
    with (
        patch("src.present.cli.build_presentation_video", return_value=1),
        patch(
            "src.core.openrouter_tts.synthesize_speech_parallel",
            return_value=[wav],
        ) as mock_synth,
    ):
        result = runner.invoke(
            main,
            ["--output", str(image_dir), "--work", str(tmp_path)],
        )

    assert result.exit_code == 0, result.output
    assert "Using TTS model: google/gemini-3.8-flash-tts, voice: Charon" in result.output
    mock_synth.assert_called_once()
    config = mock_synth.call_args.args[0]
    assert config.api_key == "sk-or-test"
    assert config.tts_model == "google/gemini-3.8-flash-tts"
    assert (image_dir / "slide_p01_v01.wav").read_bytes() == wav


def test_narrate_rejects_voice_clone_for_openrouter_model(
    image_dir: Path, tmp_path: Path
) -> None:
    ref = tmp_path / "voice.wav"
    ref.write_bytes(b"RIFFfake")
    runner = CliRunner()
    result = runner.invoke(
        main,
        [
            "--output",
            str(image_dir),
            "--work",
            str(tmp_path),
            "--tts-model",
            "google/gemini-3.8-flash-tts",
            "--api-key",
            "sk-or-test",
            "--reference-audio",
            str(ref),
        ],
    )
    assert result.exit_code != 0
    assert "Voice cloning" in result.output


def test_narrate_resynthesizes_only_edited_slide_and_supports_force_tts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    image_dir = tmp_path / "image_test"
    image_dir.mkdir()
    p1 = image_dir / "slide_p01_v01.png"
    p2 = image_dir / "slide_p02_v01.png"
    Image.new("RGB", (64, 36), color="red").save(p1)
    Image.new("RGB", (64, 36), color="blue").save(p2)
    (image_dir / "slide_p01_v01.wav").write_bytes(b"RIFFold1")
    (image_dir / "slide_p01_v01.speech.txt").write_text("First slide.", encoding="utf-8")
    (image_dir / "slide_p02_v01.wav").write_bytes(b"RIFFold2")
    (image_dir / "slide_p02_v01.speech.txt").write_text("Old second slide.", encoding="utf-8")

    script = tmp_path / "script.md"
    script.write_text(
        "# Deck\n\n---\n\n## Slide 1: Cover\n[Speech: First slide.]\n\n---\n\n"
        "## Slide 2: Body\n[Speech: Edited second slide.]\n",
        encoding="utf-8",
    )
    env = tmp_path / "present.env"
    _both_providers_env(env)
    monkeypatch.setattr("src.core.config.DEFAULT_CONFIG_PATH", env)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_TTS_MODEL", raising=False)
    monkeypatch.delenv("OPENROUTER_TTS_VOICE", raising=False)

    runner = CliRunner()
    with (
        patch("src.present.cli.build_presentation_video", return_value=2),
        patch(
            "src.core.openrouter_tts.synthesize_speech_parallel",
            return_value=[b"RIFFnew2"],
        ) as mock_openrouter,
    ):
        result = runner.invoke(
            main,
            ["--output", str(image_dir), "--work", str(tmp_path), "--script", str(script)],
        )

    assert result.exit_code == 0, result.output
    mock_openrouter.assert_called_once()
    assert mock_openrouter.call_args.args[1] == ["Edited second slide."]
    assert p1.with_suffix(".wav").read_bytes() == b"RIFFold1"
    assert p2.with_suffix(".wav").read_bytes() == b"RIFFnew2"
    assert p2.with_suffix(".speech.txt").read_text(encoding="utf-8") == "Edited second slide."

    with (
        patch("src.present.cli.build_presentation_video", return_value=2),
        patch(
            "src.core.openrouter_tts.synthesize_speech_parallel",
            return_value=[b"RIFFforce1", b"RIFFforce2"],
        ) as mock_force,
    ):
        forced = runner.invoke(
            main,
            [
                "--output",
                str(image_dir),
                "--work",
                str(tmp_path),
                "--script",
                str(script),
                "--force-tts",
            ],
        )

    assert forced.exit_code == 0, forced.output
    assert mock_force.call_args.args[1] == ["First slide.", "Edited second slide."]
