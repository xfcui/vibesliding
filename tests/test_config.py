"""Tests for .env parsing and provider-specific config loading."""

from pathlib import Path

import pytest

from src.core.config import _normalize_ini_for_configparser, load_config, load_write_config


def test_normalize_prepends_default_section() -> None:
    raw = "max_concurrent = 10\n\n[openrouter]\napi_key = k\n"
    norm = _normalize_ini_for_configparser(raw)
    assert norm.startswith("[DEFAULT]")
    assert "max_concurrent = 10" in norm
    assert "[openrouter]" in norm


def test_normalize_noop_when_first_line_is_section() -> None:
    raw = "[openrouter]\nmax_concurrent = 10\n"
    assert _normalize_ini_for_configparser(raw) == raw


def test_provider_required_when_unspecified(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text(
        "max_concurrent = 1\n\n"
        "[openrouter]\napi_key = sk-test\nimg_model = google/test-model\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Provider is required"):
        load_config(config_path=env, output_dir=tmp_path / "o")


def test_openrouter_loads_when_provider_in_preamble(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text(
        "provider = openrouter\n"
        "max_concurrent = 1\n\n"
        "[openrouter]\napi_key = sk-test\nimg_model = google/test-model\n",
        encoding="utf-8",
    )
    c = load_config(config_path=env, output_dir=tmp_path / "o")
    assert c.provider == "openrouter"
    assert c.api_key == "sk-test"
    assert c.model == "google/test-model"


def test_load_volcengine_from_tmp(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text(
        "max_concurrent = 4\n"
        "provider = volcengine\n\n"
        "[volcengine]\n"
        "api_key = ark-test\n"
        "img_model = doubao-seedream-5-0-260128\n"
        "txt_model = doubao-1-5-pro-32k-250115\n",
        encoding="utf-8",
    )
    c = load_config(config_path=env, output_dir=tmp_path / "out")
    assert c.provider == "volcengine"
    assert c.api_key == "ark-test"
    assert c.model == "doubao-seedream-5-0-260128"
    assert c.max_concurrent == 4
    assert c.proxy is None
    assert c.volcengine_image_size == "2K"
    assert c.volcengine_response_format == "url"
    assert c.volcengine_watermark is True
    assert c.volcengine_proxy is None


def test_openrouter_proxy_from_preamble(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text(
        "proxy = socks5://127.0.0.1:1080\n"
        "max_concurrent = 36\n"
        "provider = openrouter\n\n"
        "[openrouter]\n"
        "api_key = sk-test\n"
        "img_model = google/test\n"
        "use_proxy = true\n",
        encoding="utf-8",
    )
    c = load_config(config_path=env, output_dir=tmp_path / "o")
    assert c.provider == "openrouter"
    assert c.proxy == "socks5://127.0.0.1:1080"


def test_openrouter_use_proxy_false_ignores_preamble(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text(
        "proxy = socks5://127.0.0.1:1080\n"
        "max_concurrent = 2\n"
        "provider = openrouter\n\n"
        "[openrouter]\n"
        "api_key = sk-test\n"
        "img_model = m\n"
        "use_proxy = false\n",
        encoding="utf-8",
    )
    c = load_config(config_path=env, output_dir=tmp_path / "o")
    assert c.proxy is None


def test_volcengine_use_proxy_false_ignores_preamble_proxy(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text(
        "max_concurrent = 1\nprovider = volcengine\n"
        "proxy = socks5://bad.example:1080\n\n"
        "[volcengine]\napi_key = k\nimg_model = m\nuse_proxy = false\n",
        encoding="utf-8",
    )
    c = load_config(config_path=env, output_dir=tmp_path / "o")
    assert c.volcengine_proxy is None


def test_volcengine_ark_api_key_in_preamble(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text(
        "max_concurrent = 1\nprovider = volcengine\n"
        "ARK_API_KEY = ark-from-default\n\n"
        "[volcengine]\nimg_model = m\n",
        encoding="utf-8",
    )
    c = load_config(config_path=env, output_dir=tmp_path / "o")
    assert c.api_key == "ark-from-default"


def test_load_volcengine_watermark_false(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text(
        "max_concurrent = 1\nprovider = volcengine\n\n"
        "[volcengine]\napi_key = k\nimg_model = m\nwatermark = false\n",
        encoding="utf-8",
    )
    c = load_config(config_path=env, output_dir=tmp_path / "o")
    assert c.volcengine_watermark is False


def test_load_volcengine_invalid_response_format(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text(
        "max_concurrent = 1\nprovider = volcengine\n\n"
        "[volcengine]\napi_key = k\nimg_model = m\nresponse_format = raw\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="response_format"):
        load_config(config_path=env, output_dir=tmp_path / "o")


def test_ark_api_key_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("VOLCENGINE_API_KEY", raising=False)
    monkeypatch.setenv("ARK_API_KEY", "from-ark-env")
    env = tmp_path / ".env"
    env.write_text(
        "max_concurrent = 1\nprovider = volcengine\n\n[volcengine]\nimg_model = m\n",
        encoding="utf-8",
    )
    c = load_config(config_path=env, output_dir=tmp_path / "o")
    assert c.api_key == "from-ark-env"


def test_load_openrouter_proxy_from_section(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text(
        "max_concurrent = 2\n"
        "provider = openrouter\n\n"
        "[openrouter]\n"
        "api_key = sk-test\n"
        "img_model = google/gemini-test\n"
        "proxy = http://127.0.0.1:9\n"
    )
    c = load_config(config_path=env, output_dir=tmp_path / "o")
    assert c.provider == "openrouter"
    assert c.proxy == "http://127.0.0.1:9"


def test_load_write_config(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_TXT_MODEL", raising=False)
    env = tmp_path / ".env"
    env.write_text(
        "max_concurrent = 3\n\n"
        "[openrouter]\n"
        "api_key = or-key\n"
        "txt_model = anthropic/claude-sonnet-4\n"
        "img_model = google/image-model\n"
        "use_proxy = false\n",
        encoding="utf-8",
    )
    c = load_write_config(config_path=env)
    assert c.openrouter_api_key == "or-key"
    assert c.txt_model == "anthropic/claude-sonnet-4"
    assert c.max_concurrent == 3
    assert c.proxy is None


def test_load_write_config_cli_overrides(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    env = tmp_path / ".env"
    env.write_text(
        "max_concurrent = 1\n\n"
        "[openrouter]\napi_key = or\nimg_model = m\n",
        encoding="utf-8",
    )
    c = load_write_config(
        config_path=env,
        openrouter_api_key_override="cli-or",
        txt_model_override="openai/gpt-4",
    )
    assert c.openrouter_api_key == "cli-or"
    assert c.txt_model == "openai/gpt-4"


def test_load_write_config_volcengine_txt_model_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("OPENROUTER_TXT_MODEL", raising=False)
    monkeypatch.delenv("VOLCENGINE_TXT_MODEL", raising=False)
    env = tmp_path / ".env"
    env.write_text(
        "max_concurrent = 1\n\n"
        "[openrouter]\napi_key = or\n"
        "[volcengine]\napi_key = ve\n"
        "txt_model = doubao-1-5-pro-32k-250115\n",
        encoding="utf-8",
    )
    c = load_write_config(config_path=env)
    assert c.txt_model == "doubao-1-5-pro-32k-250115"


def test_load_write_config_minimax_txt_model_from_active_provider(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("OPENROUTER_TXT_MODEL", raising=False)
    monkeypatch.delenv("VOLCENGINE_TXT_MODEL", raising=False)
    monkeypatch.delenv("MINIMAX_TXT_MODEL", raising=False)
    env = tmp_path / ".env"
    env.write_text(
        "provider = volcengine\n"
        "max_concurrent = 1\n\n"
        "[openrouter]\napi_key = or\n"
        "txt_model = openrouter-model\n"
        "[volcengine]\napi_key = ve\n"
        "txt_model = volcengine-model\n"
        "[minimax]\napi_key = mm\n"
        "txt_model = minimax-model\n",
        encoding="utf-8",
    )
    c = load_write_config(config_path=env)
    assert c.txt_model == "volcengine-model"


def test_load_write_config_uses_openrouter_proxy(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text(
        "proxy = socks5://127.0.0.1:1080\n"
        "provider = openrouter\n\n"
        "[openrouter]\n"
        "api_key = sk-or\n"
        "txt_model = claude\n"
        "use_proxy = true\n",
        encoding="utf-8",
    )
    c = load_write_config(config_path=env)
    assert c.proxy == "socks5://127.0.0.1:1080"


def test_load_present_tts_config_prefers_openrouter_section(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from src.core.config import OpenRouterTtsConfig, load_present_tts_config

    monkeypatch.delenv("OPENROUTER_TTS_MODEL", raising=False)
    monkeypatch.delenv("MINIMAX_TTS_MODEL", raising=False)
    monkeypatch.delenv("OPENROUTER_TTS_VOICE", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_PROXY", raising=False)
    monkeypatch.delenv("OPENROUTER_USE_PROXY", raising=False)
    monkeypatch.delenv("OPENROUTER_MAX_CONCURRENT", raising=False)
    env = tmp_path / ".env"
    env.write_text(
        "provider = openrouter\n"
        "max_concurrent = 8\n"
        "proxy = http://127.0.0.1:8080\n\n"
        "[openrouter]\n"
        "api_key = sk-or-test\n"
        "tts_model = google/gemini-3.8-flash-tts\n"
        "use_proxy = true\n\n"
        "[minimax]\n"
        "api_key = mm-key\n"
        "tts_model = speech-2.8-turbo\n"
        "tts_voice = test-voice\n",
        encoding="utf-8",
    )
    config = load_present_tts_config(config_path=env)
    assert isinstance(config, OpenRouterTtsConfig)
    assert config.tts_model == "google/gemini-3.8-flash-tts"
    assert config.tts_voice == "Charon"
    assert config.api_key == "sk-or-test"
    assert config.proxy == "http://127.0.0.1:8080"
    assert config.max_concurrent == 8

    pinned = load_present_tts_config(
        config_path=env,
        tts_model_override="speech-2.8-hd",
        tts_voice_override="named-voice",
    )
    assert pinned.tts_model == "speech-2.8-hd"
    assert pinned.tts_voice == "named-voice"


def test_load_minimax_tts_config_reads_unified_section(tmp_path: Path) -> None:
    from src.core.config import load_minimax_tts_config

    env = tmp_path / ".env"
    env.write_text(
        "provider = openrouter\n"
        "max_concurrent = 1\n\n"
        "[minimax]\n"
        "api_key = mm-key\n"
        "img_model = image-01\n"
        "txt_model = MiniMax-M3\n"
        "use_proxy = false\n"
        "tts_model = speech-2.8-turbo\n"
        "tts_voice = test-voice\n",
        encoding="utf-8",
    )
    c = load_minimax_tts_config(config_path=env)
    assert c.api_key == "mm-key"
    assert c.tts_model == "speech-2.8-turbo"
    assert c.tts_voice == "test-voice"


def test_volcengine_missing_max_raises(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text(
        "[volcengine]\napi_key = x\nimg_model = m\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="max_concurrent"):
        load_config(
            config_path=env,
            output_dir=tmp_path / "o",
            provider_override="volcengine",
        )

