---
name: render-slides
description: Render slide PNGs and a PPTX from a script and style plates. Verifies [Reference:] assets, renders slides with General Topic + Specific Topic + Message hierarchy and active style/language fidelity, and builds slides_YYYYMMDD.pptx. Use when the user wants to generate, rerender, or rebuild slides, slide images, or the deck file.
disable-model-invocation: true
---

# Render slides

Compose one PNG per slide from the script and the style plates, and write a PPTX with speaker notes.

## Inputs

- A work directory (default `work/` inside the repo, expanded to an absolute path, or a folder the user names). Call it `WORK`.
- `WORK/script_N.md` — required.
- `WORK/style/` — the five plates. Pass `--style` on normal runs; omit `--style` only when generating slide 1 with no plates.

## Workflow

Run every command from the repo root. Pass absolute paths. Do not read `.env`. Stop on a failed check and report it.

### 1. Pre-flight check on references and standards

- Verify every `[Reference: ...]` path in `WORK/script_N.md` exists on disk, and verify no asset path appears only inside `[Visual:]` (the render stage only loads `[Reference: ...]`). If multiple portraits/headshots are attached, confirm they share uniform framing and aspect ratio before rendering.
- Run a quick structural check if the script was hand-edited:

```bash
PYTHONIOENCODING=utf-8 python3 -c "
from pathlib import Path
from src.core.validate import validate_outline
for w in validate_outline(Path('WORK/script_N.md').read_text(encoding='utf-8')).warnings:
    print('WARN', w)
"
```

### 2. Generate

```bash
python3 -m src.render.cli --work WORK --script WORK/script_N.md --style WORK/style
```

Optional flags, only when the user asks:

- `--copy 2` — variants per slide (`slide_p##_v01.png`, `slide_p##_v02.png`).
- `--page 3,7-9` — only those slides.
- `--provider openrouter` or `--provider volcengine`.
- `--no-balance` — skip the OpenRouter credits line.
- `--output WORK/image_YYYYMMDD_HHMMSS` — write into a named directory.

### 3. Rerender or rebuild PPTX

Rerender specific slides into an existing image directory, then rebuild the full PPTX (`--page` writes a partial `WORK/slides_<run date>.pptx` containing only the rerendered pages; delete that partial file if the run date differs from `image_TS`'s date before running `--pptx-only`):

```bash
python3 -m src.render.cli --work WORK --script WORK/script_N.md --style WORK/style --page 4,8 --output WORK/image_TS
python3 -m src.render.cli --work WORK --script WORK/script_N.md --pptx-only --output WORK/image_TS --variant 1
```

`--output` is required with `--pptx-only`. `--variant` limits which `v##` files go into the deck. Speaker notes come from `[Speech:]` in `--script`.

### 4. Inspect and show the result

Read and embed representative PNGs (`slide_p01_v01.png`, one transition slide, and 1–2 content slides) and inspect for:

- `General Topic` + `Specific Topic` title and 1-line lead `Message` subtitle rendered cleanly without literal `Message:`/`**` prefixes.
- Academic (`#FFFFFF` white field, serif title, flat 2D schematics) vs. General style adherence, and no cross-language label leakage (`zh` vs. `en`).
- Correct `Slide number: N` on content slides only (never `N/total`), localized transition eyebrow (`研究路线` / `ROADMAP`), and consistent progress bars.

Output paths:

- `WORK/image_YYYYMMDD_HHMMSS/slide_p##_v##.png`
- `WORK/slides_YYYYMMDD.pptx`

### 5. Hand off

Print the record command, using the image directory this run wrote:

```bash
python3 -m src.present.cli --work WORK --script WORK/script_N.md --output WORK/image_TS
```
