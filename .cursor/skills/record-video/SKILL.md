---
name: record-video
description: Record a narrated 1920x1080 MP4 from slide PNGs and [Speech:] tags with calibrated 1.0x timing and a 0.6s silent hold between slides. English uses [openrouter] tts_model (google/gemini-3.8-flash-tts, voice Charon); Chinese uses [minimax] tts_model (speech-2.8-hd, voice Chinese (Mandarin)_Male_Announcer). Per-slide audio is the duration probe. The English shipped narration is one OpenRouter synthesis of the full script, then aligned back onto each slide. Chinese ships the MiniMax clips. Use when the user wants to record a presentation video, narration, or remux existing slide audio.
disable-model-invocation: true
---

# Record a video

Turn slide PNGs and `[Speech:]` tags into `video_YYYYMMDD.mp4`. English uses `[openrouter] tts_model` (`.env.example`: `google/gemini-3.8-flash-tts`, voice `Charon`, audio saved as `.wav`). Chinese uses `[minimax] tts_model` (`speech-2.8-hd`, voice `Chinese (Mandarin)_Male_Announcer`, audio saved as `.mp3`). Pass `--tts-model` only when the user names a different model.

English uses two passes. Chinese ships the MiniMax clips from the probe.

1. **Duration probe.** Synthesize each slide on its own. Use those durations to edit `[Speech:]` length. English clips are not the shipped voice: each call is a fresh performance of the preset. Chinese clips are the shipped voice.
2. **English final take.** After the probe, synthesize the whole narration in one OpenRouter request (same voice, one string of the spoken texts in slide order — not a turn list). Cut that single file back onto each slide by aligning speech-recognition word times to the `[Speech:]` text. Mux those slices. If the user set no duration cap, do not edit `[Speech:]`; go straight from the probe to this take. Do not run this pass on a Chinese deck.

Segments are rendered natively at `1920×1080` H.264 and muxed with ffmpeg at exact `1.0x` audio duration.

**Between-slide pause:** Every slide except the last holds for `0.6s` of silence after its narration (the current still stays up; the next slide does not cut in on the last word). This is `--pause-seconds` (default `0.6`). Do not fake the pause by padding `[Speech:]` with filler, ellipses, or extra sentences. Pass `--pause-seconds 0` only when the user asks for hard cuts. A single-slide export has no pause.

**Strict 1.0x speed rule:** Narration always plays at `1.0x`. Never set a TTS speed other than `1.0`, and never use `atempo`, `setpts`, or any time-stretch filter on audio or video to hit a target duration. The pause is a silent hold, not a speed change. Duration is controlled by editing `[Speech:]` text length, plus the fixed holds between slides.

**One voice across English slides:** The English final take is one OpenRouter request. Do not put "keep the same voice", "换页", or any other stage direction in `[Speech:]` — Gemini 3.8 reads the transcript aloud, and extra instructions make the voice drift. Do not ship an English video whose slides were synthesized as separate requests. Chinese narration stays on MiniMax; those per-slide clips are the shipped voice.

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

`ESTIMATED_TOTAL` is narration only. The finished video is longer by the holds between slides:

```text
PAUSE_TOTAL = (slide_count - 1) × pause_seconds    # default pause_seconds = 0.6
VIDEO ≈ ESTIMATED_TOTAL + PAUSE_TOTAL
```

`slide_count` is every slide in the export, including cover, transitions, and the ending. The character estimate runs longer than the real reading, often by half a minute or more. On English decks the one-shot reading is also faster than the per-slide probe. Do not rewrite `[Speech:]` from the estimate alone. When the user caps the finished video (for example `< 5:00`, target `4:50`), compare the probe's `Expected video duration` to that cap in step 3. Leave the 0.6s holds in place.

### 2. Duration probe (one clip per slide)

```bash
python3 -m src.present.cli --work WORK --script WORK/script_N.md --output WORK/image_TS
```

The default `--pause-seconds 0.6` applies. Do not pass `--pause-seconds` unless the user names a different hold. This command also writes `WORK/video_YYYYMMDD.mp4`. For English, that file is the duration probe until the final remux replaces it. For Chinese, it is the shipped take once the duration is in band.

- When synthesis runs (`pending > 0`), English must log `Using TTS model: google/gemini-3.8-flash-tts, voice: Charon`. Chinese must log `Using TTS model: speech-2.8-hd, voice: Chinese (Mandarin)_Male_Announcer`, including when only one slide is re-synthesized. Stop if the language and model disagree. (If all slides already match their `.speech.txt` cache, no TTS call is printed or spent.)
- **Automatic incremental TTS:** `src.present.cli` saves `slide_p##_v##.speech.txt` beside each audio file. When you edit `[Speech:]` on specific slides and rerun, only the edited slides are re-synthesized; untouched slides keep their existing audio. The provider still follows the whole script, so a Chinese deck stays on MiniMax. Pass `--force-tts` only when intentionally regenerating unchanged text (for example after switching `--voice`).
- English probe clips may sound like different speakers. Use them only to measure duration. Chinese clips are the shipped voice. Optional flags (only when requested): `--variant 1`, `--page 1-5`, `--voice ...`, and for Chinese `--reference-audio` or `--voice-id`.

### 3. Probe calibration (when targeting a duration)

If the user requested a specific target/ceiling (e.g., `< 5:00`, target `4:50`) and the probe's `Expected video duration` (audio plus pauses) misses the target:

1. Use the per-slide `ffprobe` durations printed by `src.present.cli` to compute the empirical speaking rate (`actual_seconds / char_or_word_count`) on the slides you plan to adjust.
2. Calculate the exact character (`zh`) or word (`en`) delta needed (`delta_seconds / empirical_sec_per_unit`).
3. Edit only `[Speech:]` on the 1–3 slides best suited to absorb the delta (without dropping essential claims), then re-run the probe **without deleting other slides' audio** — `.speech.txt` staleness re-synthesizes only the edited slide(s).
4. Repeat at most twice until the probe lands inside the target band at `1.0x`. For English this is a gate for the final take, and the one-shot reading rate will still differ a little. For Chinese the probe rate is the shipped rate. If `script_N.md` changed, rebuild `WORK/slides_YYYYMMDD.pptx` with `--pptx-only --script WORK/script_N.md` so PPTX speaker notes stay in sync.

### 4. Final take (one audio, then align)

Chinese decks stop here. The video written by the probe is the shipped take. Do not replace MiniMax clips with an OpenRouter one-shot. The steps below are for English decks.

When the user set a duration cap, do this only after the probe is inside that band. Otherwise do it as soon as the probe durations are printed. Replace the per-slide clips with slices of a single synthesis. Do not resynthesize one edited slide on its own after this take: that call is a new performance. A later text edit means a new full take.

1. Call `[openrouter] tts_model` **once**, with the same voice (`Charon` unless the user named another). This is not `src.present.cli` and not `synthesize_speech_parallel` — those send one request per slide. Load the key through `load_openrouter_tts_config()`. Post `POST /api/v1/audio/speech` with `input` as **one string**: each slide's `speech_for_tts` text, in order, joined by a single `\n`. Set `voice` to that voice and `response_format` to `pcm`. Omit `speed` (the default is `1.0`). Do not send `input` as a list of turns. Gemini's multi-speaker turn list requires two different voices and returns `Provider returned 400` when every turn is Charon. The transcript is only the spoken words. Save the returned audio as `WORK/image_TS/narration.wav`. Wrap raw PCM with `speech_audio_bytes` so the file has a WAV header.
2. Transcribe `narration.wav` with word-level timestamps (Whisper or an equivalent local model, language set to the deck language) **before** replacing any slide wav. A long one-shot can drop a slide: the text was in the request, but the audio skipped from that slide's opening into the next slide. Check that each slide's spoken text appears, in order, in the transcript. Whisper may rewrite an ID or name; judge by the surrounding words, not by a Latin token the audio skipped. If any slide is missing, delete `narration.wav` and request once more. Do not slice a partial take over the probe clips. If the second take still drops a slide, stop and report it.
3. Align the recognized words to those spoken texts in order. Normalize by stripping punctuation and case, then match characters monotonically (equal blocks of a sequence match). Slide N starts at or after slide N−1 ends. Each slide's cut is the end time of its last matched word. Do not slice when a slide's match ratio is poor or its last match sits well before the end of that slide's text — that cut steals the next slide. The last slice runs through the end of `narration.wav` so the final syllable is not clipped.
4. If a silence starts within 200 ms after that cut, snap the cut forward onto the silence, and not past the next slide's first matched word. Do not move a cut earlier than the last matched word. Do not hunt for page breaks by silence alone; pauses inside a slide are not boundaries.
5. Only after the alignment passes, write each slice to `slide_p##_v##.wav`, delete any sibling `.mp3` (mux prefers `.mp3` when both exist), and refresh `.speech.txt` so the sidecar equals that slide's spoken text.
6. Remux. The 0.6s hold is added here; it is not part of `narration.wav`. This replaces the probe file at `WORK/video_YYYYMMDD.mp4`.

```bash
python3 -m src.present.cli --work WORK --script WORK/script_N.md --output WORK/image_TS --mux-only
```

### 5. Remux without TTS

When the slide audio files already match the script, remux applies the same `0.6s` hold between slides and does not call TTS:

```bash
python3 -m src.present.cli --work WORK --script WORK/script_N.md --output WORK/image_TS --mux-only
```

### 6. Verify & Report

The output video is `WORK/video_YYYYMMDD.mp4` (the path the final remux prints). Verify format, `1920×1080` resolution, and that playback stayed at `1.0x`:

```bash
ffprobe -v error -select_streams v:0 -show_entries stream=codec_name,width,height -show_entries format=format_name,duration -of default=nw=1 VIDEO
```

- `format_name` must include `mp4`, codec must be `h264`, width/height must be `1920`×`1080` (`src.present.mux` scales and pads directly to `1920×1080`).
- Video duration must stay within ~1 second of the aligned narration plus `(slide_count - 1) × pause_seconds` (default `0.6`; `0` when `--pause-seconds 0`). Narration is never speed-adjusted. The extra time is the silent hold on each slide except the last.
- Print the absolute path of the verified `.mp4`, the exact duration (`MM:SS`), the pause used, the provider/model/voice used, and any `[Speech:]` edits made to hit the timing target. Say whether the file is the duration probe or the aligned final take.
