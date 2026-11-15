---
name: write-script
description: Expand a deck plan and its facts into a full script with one text-model call per slide. Enforces lead Message + 5 bullets, style/language brief injection, and calibrated speech timing. Use when the user wants to write, rewrite, or regenerate script_N.md from plan_N.md and facts.md.
disable-model-invocation: true
---

# Write a script

Turn `plan_N.md`, `facts.md`, and `design_brief.md` into `script_N.md`. The CLI makes one text-model call per slide.

## Inputs

- A work directory (default `work/` inside the repo, expanded to an absolute path, or a folder the user names). Call it `WORK`.
- `WORK/plan_N.md` — required. `N` is the content-slide count. May define deck timing (`Target duration`, `Content speech`, `Non-content speech`) and per-slide `Speech target`, plus `General Topic: Specific Topic` titles and `- Message:` lines.
- `WORK/facts.md` — required. Before generating, run `python3 -m src.plan.cli --plan WORK/plan_N.md` and stop if it warns about facts or missing `- Message:` lines.
- `WORK/design_brief.md` — recommended. The CLI injects its style (`academic` vs. `general`), `Language` (`zh` or `en`), and `Avoid` constraints into every slide prompt.
- `WORK/idea.md` — optional. The CLI warns if missing or empty; tell the user before spending API calls.

## Workflow

Run every command from the repo root. Pass absolute paths. Do not read `.env`. Stop on a failed check and report it.

### 1. Pre-flight check & generate

```bash
python3 -m src.plan.cli --plan WORK/plan_N.md
python3 -m src.write.cli --work WORK --plan WORK/plan_N.md
```

Add `--txt-model` or `--proxy` only when the user asks.

### 2. Retry failed slides

If the CLI prints `Failed slides:`, rerun only those pages (for example missing `- **Message:**`, wrong bullet count, or bad `Slide number:`):

```bash
python3 -m src.write.cli --work WORK --plan WORK/plan_N.md --page 3,7-9
```

### 3. Check structure, balance, language, and calibrated speech timing

Measure every slide with UTF-8 encoding enabled (`PYTHONIOENCODING=utf-8`):

```bash
PYTHONIOENCODING=utf-8 python3 -c "
from pathlib import Path
from src.core.validate import CONTENT_SPEECH_SECONDS, NONCONTENT_SPEECH_SECONDS, balance_warnings, measure_slide_balance, speech_warnings, total_speech_seconds, validate_outline
from src.plan.parse import parse_plan
plan = parse_plan(Path('WORK/plan_N.md').read_text(encoding='utf-8'))
text = Path('WORK/script_N.md').read_text(encoding='utf-8')
for row in measure_slide_balance(text):
    print(f'{row.ratio:.2f}\t{row.role}\tbullets={row.bullets}\ttext={row.text_words}\tvisual={row.visual_words}\tspeech={row.speech_seconds:.0f}s\t{row.title}')
total = total_speech_seconds(text)
print(f'TOTAL_SPEECH={total:.1f}s ({int(total//60)}:{total%60:04.1f})')
t = plan.timing
per_slide = {s.index: s.speech_target for s in plan.slides if s.speech_target}
warns = (
    validate_outline(text).warnings
    + balance_warnings(text)
    + speech_warnings(
        text,
        content_seconds=t.content_range or CONTENT_SPEECH_SECONDS,
        noncontent_seconds=t.noncontent_range or NONCONTENT_SPEECH_SECONDS,
        max_total_seconds=t.max_total_seconds,
        per_slide_targets=per_slide or None,
    )
)
for w in warns:
    print('WARN', w)
"
```

| Role | Bullet lines | Bullet words | Visual words | Ratio | Default speech |
|---|---|---|---|---|---|
| Content (`hook`, `content`, `cta`) | 6 (`- **Message:**` + 5 bullets) | 115-195 | 100-170 | 0.85-1.35 | 60-120s (or `Content speech`) |
| Transition (`Roadmap:`) | 4 | 80-100 | 100-140 | under 1.0 | 20-40s (or `Non-content speech`) |
| Cover / Ending | 3-4 | 70-100 | 100-140 | under 1.0 | 20-40s (or `Non-content speech`) |

- **Titles & Messages:** Confirm every content slide keeps `General Topic: Specific Topic` and starts with `- **Message:**` telling one continuous story.
- **Style & Language:** Confirm `[Visual:]` honors `design_brief.md` (`#FFFFFF` and flat 2D schematics for academic; no `Avoid` items) and quotes all on-slide labels in the deck's target language (`zh` or `en`).
- **Timing:** `measure_slide_balance` uses `estimate_speech_seconds()`, which models CJK characters, English words, spelled-out IDs/acronyms (`CYP105D7`), digits, `%`, and punctuation pauses at `1.0x` normal speed. Compare `TOTAL_SPEECH` against `Target duration` / `max` in `plan_N.md`.

Report any slides outside ratio, missing `Message`, leaking foreign labels, or exceeding the timing budget. Offer a `--page` rewrite or targeted `[Speech:]` trim before moving to design; do not rewrite automatically unless asked.

### 4. Hand off

Print the design command:

```bash
python3 -m src.design.cli --work WORK --script WORK/script_N.md --brief WORK/design_brief.md
```
