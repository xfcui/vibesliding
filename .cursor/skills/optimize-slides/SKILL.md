---
name: optimize-slides
description: Co-optimize a script and its rendered slides against outline standards and active style/language rules — General Topic: Specific Topic titles, story-chained Message lines, self-consistency across title, bullets, visual, speech, and PNG, density, timing, and source fidelity. Use when the user wants to optimize, polish, review, verify, or fix a rendered deck's script and slides together.
disable-model-invocation: true
---

# Optimize slides

Improve `script_N.md` and its rendered slides together. The script is the source of truth: fix problems in the script, mirror structural/claim changes into `plan_N.md`, then rerender only changed slides. Never edit PNGs by hand.

## Inputs

- A work directory (default `work/` inside the repo, expanded to an absolute path, or a folder the user names). Call it `WORK`.
- `WORK/script_N.md` — required.
- `WORK/image_TS/` — the rendered slides (`slide_p##_v##.png`). Use the directory the user names, otherwise the newest `WORK/image_*/`. If none exists, review the script only and hand off to `render-slides`.
- `WORK/facts.md`, `WORK/plan_N.md`, `WORK/idea.md`, `WORK/design_brief.md` — read when present, for grounding, timing, and style intent.
- Every `[Reference: ...]` image the script declares — the render stage sends these, so the slide should agree with them.
- Hand-finished slides — a PNG with a sibling such as `slide_p38_v01_noqr.png` was edited after rendering (e.g., a real QR code pasted in). Never rerender these; report issues instead.

## Workflow

Run every command from the repo root with absolute paths. Do not read `.env`. Stop on a failed check and report it.

The user may edit the script, plan, or facts while you work. Re-read a slide block right before editing it. If an edit reports "string not found", grep for both old and new text before retrying — the edit may have landed or the user may have changed the text.

### 1. Read standards, active style rule, script, PNGs, and references

Read `.cursor/rules/outline-standards.mdc`, plus `.cursor/rules/academic-style.mdc` (if `design_brief.md` `Mood` contains `academic`, `journal`, `学术`, `期刊`, or `答辩`) or `.cursor/rules/general-style.mdc`. Read `script_N.md` end to end, view every slide PNG (`v01` unless another variant is named) next to its script block, and view every `[Reference:]` image. Note the design brief's **Avoid** list.

### 2. Measure structure, balance, and calibrated timing

```bash
PYTHONIOENCODING=utf-8 python3 -c "
from pathlib import Path
from src.core.validate import CONTENT_SPEECH_SECONDS, NONCONTENT_SPEECH_SECONDS, balance_warnings, measure_slide_balance, speech_warnings, total_speech_seconds, validate_outline
from src.plan.parse import parse_plan
plan_path = Path('WORK/plan_N.md')
plan = parse_plan(plan_path.read_text(encoding='utf-8')) if plan_path.is_file() else None
text = Path('WORK/script_N.md').read_text(encoding='utf-8')
for row in measure_slide_balance(text):
    print(f'{row.ratio:.2f}\t{row.role}\tbullets={row.bullets}\ttext={row.text_words}\tvisual={row.visual_words}\tspeech={row.speech_seconds:.0f}s\t{row.title}')
total = total_speech_seconds(text)
print(f'TOTAL_SPEECH={total:.1f}s ({int(total//60)}:{total%60:04.1f})')
t = plan.timing if plan else None
per_slide = {s.index: s.speech_target for s in plan.slides if s.speech_target} if plan else None
warns = (
    validate_outline(text).warnings
    + balance_warnings(text)
    + speech_warnings(
        text,
        content_seconds=(t.content_range if t and t.content_range else CONTENT_SPEECH_SECONDS),
        noncontent_seconds=(t.noncontent_range if t and t.noncontent_range else NONCONTENT_SPEECH_SECONDS),
        max_total_seconds=(t.max_total_seconds if t else None),
        per_slide_targets=per_slide or None,
    )
)
for w in warns:
    print('WARN', w)
"
```

Keep Python inline with `-c`; a heredoc on stdin breaks on Chinese text. Also compare each row with the word ranges in the Targets table: a slide can sit inside the ratio band and still be crowded (both counts over the maximum) or sparse (both under the minimum).

### 3. Review: one issue list per slide

**Title, Message & Logical Flow (deck level)**

- Every content slide title follows `General Topic: Specific Topic` (`: ` or `：`), concise and scannable; Slide 1 keeps the official title unchanged.
- Every content slide starts with `- **Message:** [one plain claim]`, immediately clear without jargon, and reading all `Message` lines in order tells one complete, positive argument.
- Each section moves setup → mechanism → evidence → implication, and each content slide's `[Speech:]` bridge previews the next slide's actual message.
- Callbacks (including visual callbacks) point only to earlier slides and restate them accurately.
- Roadmap bullets, transition titles, and section contents share the same section names and order.

**Self-consistency & Bilingual Purity**

- Within a slide, `General Topic: Specific Topic`, `- **Message:**`, 5 proof bullets, `[Visual:]`, and `[Speech:]` carry one message and one metaphor.
- Across the deck, terms, numbers, units, and recurring motif colors match `facts.md` and each other. One concept, one word.
- **Chinese (`zh`):** Natural phrasing with zero translationese calques (`终点`, `走向`, `增量`, `芯片`, `图形摘要`, `出口`) and zero accidental English headings/legends on Chinese slides.
- **English (`en`):** Active verbs, concise labels, zero non-English sample words copied from plates.

**Style & Script against PNG**

- **Academic (`academic-style.mdc`):** Pure `#FFFFFF` content field (dark curtain on cover/transitions/ending), serif title hierarchy, flat 2D scientific schematics only. Flag and remove 3D protein ribbons, glows, drop shadows, trophy icons, unmeasured upward yield arrows, fake percentage ticks on schematic bars, and hallucinated skeletal chemical structures.
- **General (`general-style.mdc`):** Appendix light field on content slides, dark curtain on transitions/cover/ending, heavy tight-tracked sans titles, clean geometry, no noise/glow/3D.
- Rendered `General Topic`, `Specific Topic`, 1-line `Message` subtitle (no literal `Message:` prefix), labels, and numbers match the script; content slides show only `Slide number: N`; transition slides localize the eyebrow (`研究路线` / `ROADMAP`) and match progress bars (`1/2` = 50%, `2/2` = 100%).
- Speech directional/color cues match the rendered PNG (`青色` vs. `绿色`, left/right, direction of motion).
- When the PNG differs slightly from `[Visual:]` prose but is faithful to the bullets and style rules, sync `[Visual:]` to the PNG instead of rerendering.

**References & Density**

- Every `[Reference:]` path exists (`ls`), no path appears only inside `[Visual:]`, and multiple portraits share consistent framing. Deck structure wins over reference layout differences.
- **Crowded vs. Sparse:** Keep content slides at 6 bullets (`Message` + 5 proof bullets) inside the `0.85–1.35` ratio band and within word targets. Split/merge slides only after asking with `AskQuestion`.

### 4. Verify facts against their sources

**Spot-check what is already cited.** For high-risk figures (dates, counts, percentages, quotes), `WebFetch` the URL cited in `facts.md` and grep the saved file for the figure instead of reading whole pages. Try secondary cited sources or `WebSearch` if missing. Facts sourced to the presenter's own experience or local files are the user's call — do not "correct" them.

**Search for what is missing.** Use `WebSearch`, then `WebFetch` on the primary source when a claim lacks a fact in `facts.md`, numbers conflict, or a vague phrase needs verification. Add new facts to `facts.md` as `- **F## Short name.** The fact — [source](URL)` using the next unused ID and add the ID to `Evidence:` in `plan_N.md`. Never invent numbers.

### 5. Fix the script and mirror to `plan_N.md`

- Make surgical edits while keeping the deck's title, arc, voice, language, and timing budget intact.
- When one part of a slide changes, update title, `- **Message:**`, bullets, `[Visual:]`, and `[Speech:]` together, and mirror title, `Message`, flow, and visual hook edits back into `plan_N.md`.
- Do not change slide count, section order, or `[Style:]` tags without asking.
- State negative visual constraints concretely in `[Visual:]` (e.g., `flat 2D geometric node, strictly no 3D protein ribbon`, `no upward trend arrow`, `no trophy icon`, `all labels in Chinese`).
- Measure again (step 2) until clean, for at most two rounds.

### 6. Rerender only changed slides

List only slides whose PNG must change (exclude hand-finished slides and text/speech-only edits) and confirm with `AskQuestion` before spending image API calls.

Archive old PNGs first without overwriting prior archives: copy each to `WORK/image_TS_before/slide_p##_v01.png`, or `slide_p##_v01_roundK.png` with the next free `K` if that name exists. Then render and rebuild the full PPTX:

```bash
python3 -m src.render.cli --work WORK --script WORK/script_N.md --style WORK/style --page 4,8 --output WORK/image_TS --no-balance
python3 -m src.render.cli --work WORK --script WORK/script_N.md --pptx-only --output WORK/image_TS --variant 1
```

A `--page` render also writes a partial `WORK/slides_<run date>.pptx` holding only the rerendered pages; if its filename differs from the `--pptx-only` full deck named after `image_TS`'s date, delete the partial file before the rebuild.

Then check:

- View each new PNG and repeat step-3 checks (rerender at most twice more; report persistent issues).
- Verify the rebuild reports the deck's full slide count.
- `cmp WORK/script_N.md WORK/image_TS/script_N.md` — if they differ, diff them; ask before rerendering if on-image text changed, and rebuild PPTX once more if speaker notes changed.

### 7. Report

- Per changed slide: problem (`flow`, `consistency`, `style`, `language`, `reference`, `crowded`, `sparse`, or `timing`) and fix, in one line.
- Facts verified, added, or corrected, with source URLs — report verified facts even when nothing changed.
- Reference images checked, before/after images for top changes, remaining warnings, and the handoff command:

```bash
python3 -m src.present.cli --work WORK --script WORK/script_N.md --output WORK/image_TS
```
