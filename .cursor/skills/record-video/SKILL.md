---
name: record-video
description: Record a narrated 1920x1080 MP4 from slide PNGs and [Speech:] tags with calibrated 1.0x timing. English speech uses OpenRouter ([openrouter] tts_model); Chinese speech uses MiniMax ([minimax] tts_model). Supports pre-TTS duration gate, incremental .speech.txt caching, and post-TTS surgical calibration. Use when the user wants to record a presentation video, narration, or remux existing slide audio.
disable-model-invocation: true
---

# Record a video

Turn slide PNGs and `[Speech:]` tags into `presentation_video_YYYYMMDD_HHMMSS.mp4`. The CLI selects TTS by script language: English uses OpenRouter (`[openrouter] tts_model`, default `google/gemini-3.8-flash-tts`, voice `Charon`, `.wav`); Chinese uses MiniMax (`[minimax] tts_model`, default `speech-2.8-hd`, voice `Chinese (Mandarin)_Male_Announcer`, `.mp3`). Segments are rendered natively at `1920×1080` H.264 and muxed with ffmpeg at exact `1.0x` audio duration.

**Strict 1.0x speed rule:** Narration always plays at `1.0x` normal speed (`speed = 1.0` on MiniMax, default on OpenRouter). Never set a TTS speed other than `1.0`, and never use `atempo`, `setpts`, or any time-stretch filter on audio or video to hit a target duration. Duration is controlled strictly by editing `[Speech:]` text length and re-synthesizing only changed slides.

## Inputs

- A work directory (default `work/` inside the repo, expanded to an absolute path, or a folder the user names). Call it `WORK`.
- An image directory from render holding `slide_p##_v##.png` (newest `WORK/image_*` if omitted).
- `WORK/script_N.md` — the script with `[Speech:]` tags (pass as `--script`). Omit `--script` only to use the newest `script_*.md` snapshot inside `--output`.

Verify both `ffmpeg` and `ffprobe` are on `PATH` before spending TTS calls (`ffprobe` is required to measure per-slide audio duration):

```bash
command -v ffmpeg && command -v ffprobe
```

## Workflow

Run every command from the repo root with absolute paths. Do not read `.env`. Do not pass `--tts-model`, `--voice`, or `--api-key` unless the user names an override. Stop on a failed check and report it.

### 1. Pre-TTS Duration Gate

Before calling TTS, measure estimated `1.0x` duration with `estimate_speech_seconds()` (which accounts for CJK characters, English words, spelled-out acronyms/IDs like `CYP105D7`, digits, `%`, and punctuation pauses):

```bash
PYTHONIOENCODING=utf-8 python3 -c "
from pathlib import Path
from src.core.validate import measure_slide_balance, total_speech_seconds
text = Path('WORK/script_N.md').read_text(encoding='utf-8')
for row in measure_slide_balance(text):
    print(f'{row.role:10s}\t{row.speech_seconds:5.1f}s\t{row.title}')
total = total_speech_seconds(text)
print(f'ESTIMATED_TOTAL={total:.1f}s ({int(total//60)}:{total%60:04.1f})')
"
```

If the user gave a target or cap (for example `< 5:00`, target `4:50`) and `ESTIMATED_TOTAL` misses it by more than ~10 seconds, tighten or expand `[Speech:]` tags in `WORK/script_N.md` (and mirror to `WORK/image_TS/script_N.md` / PPTX speaker notes) **before** spending the first TTS batch.

### 2. Record (incremental caching via `.speech.txt`)

```bash
python3 -m src.present.cli --work WORK --script WORK/script_N.md --output WORK/image_TS
```

- When synthesis runs (`pending > 0`), confirm the provider log line matches the script language:
  - English: `Using TTS model: google/gemini-3.8-flash-tts, voice: Charon` (or user voice)
  - Chinese: `Using TTS model: speech-2.8-hd, voice: Chinese (Mandarin)_Male_Announcer` (or config voice)
  - Stop immediately if the provider does not match the language. (If all slides already match their `.speech.txt` cache, no TTS call is printed or spent.)
- **Automatic incremental TTS:** `src.present.cli` saves `slide_p##_v##.speech.txt` beside each `.mp3`/`.wav`. When you edit `[Speech:]` on specific slides and rerun, only the edited slides are re-synthesized; untouched slides keep their existing audio. Pass `--force-tts` only when intentionally regenerating unchanged text (e.g., after switching `--voice`).
- Optional flags (only when requested): `--variant 1`, `--page 1-5`, `--voice ...`, `--reference-audio` / `--voice-id` (MiniMax Chinese cloning only).

### 3. Post-TTS Surgical Calibration Loop (when targeting a duration)

If the user requested a specific target/ceiling (e.g., `< 5:00`, target `4:50`) and the reported `Total audio duration` misses the target:

1. Use the per-slide `ffprobe` durations printed by `src.present.cli` to compute the empirical speaking rate (`actual_seconds / char_or_word_count`) on the slides you plan to adjust.
2. Calculate the exact character (`zh`) or word (`en`) delta needed (`delta_seconds / empirical_sec_per_unit`).
3. Edit only `[Speech:]` on the 1–3 slides best suited to absorb the delta (without dropping essential claims), then re-run `src.present.cli` **without deleting other slides' audio** — `.speech.txt` staleness automatically re-synthesizes only the edited slide(s) and remuxes the MP4.
4. Repeat at most twice until total duration lands cleanly inside the target band at `1.0x`. If `script_N.md` changed, rebuild `WORK/slides_YYYYMMDD.pptx` with `--pptx-only --script WORK/script_N.md` so PPTX speaker notes stay in sync.

### 4. Remux without TTS

When `slide_p##_v##.wav` or `slide_p##_v##.mp3` files already match the script:

```bash
python3 -m src.present.cli --work WORK --script WORK/script_N.md --output WORK/image_TS --mux-only
```

### 5. Verify & Report

The output video is `WORK/presentation_video_YYYYMMDD_HHMMSS.mp4`. Verify format, `1920×1080` resolution, and exact `1.0x` duration match:

```bash
ffprobe -v error -select_streams v:0 -show_entries stream=codec_name,width,height -show_entries format=format_name,duration -of default=nw=1 VIDEO
```

- `format_name` must include `mp4`, codec must be `h264`, width/height must be `1920`×`1080` (`src.present.mux` scales and pads directly to `1920×1080`).
- Video duration must stay within ~1 second of the summed slide audio durations (never speed-adjusted).
- Print the absolute path of the verified `.mp4`, the exact duration (`MM:SS`), the provider/model/voice used, and any `[Speech:]` edits made to hit the timing target.
