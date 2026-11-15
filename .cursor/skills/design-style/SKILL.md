---
name: design-style
description: Generate the deck style plates in WORK/style/ from a script and a design brief, following the active style (academic vs. general) and language (en vs. zh). Use when the user wants a visual style, style plates, or design_brief.md turned into images.
disable-model-invocation: true
---

# Design a style

Generate five style images from a script and a design brief: `style_base_noncontent.png`, `style_base_content.png`, `style_cover.png`, `style_transition.png`, `style_content.png`. Each image gets a `<name>_prompt.txt` sidecar.

## Inputs

- A work directory (default `work/` inside the repo, expanded to an absolute path, or a folder the user names). Call it `WORK`.
- `WORK/script_N.md` — required.
- `WORK/design_brief.md` — required, unless the user names another brief.

## Workflow

Run every command from the repo root. Pass absolute paths. Do not read `.env`. Keys come from config. Stop on a failed check and report it.

### 1. Verify Style × Language alignment before spending API calls

Read `WORK/design_brief.md`, the `## Appendix: Global Visual Requirements` block in `WORK/script_N.md`, and the matching style rule:

- If `Mood` contains `academic`, `journal`, `学术`, `期刊`, or `答辩`: read `.cursor/rules/academic-style.mdc`. Verify content background is `#FFFFFF`, title font is serif (`思源宋体` / `Source Han Serif SC` for `zh`; `Source Serif 4` / `Georgia` for `en`), and `Avoid` blocks 3D/glow/shadows/trophies.
- Otherwise: read `.cursor/rules/general-style.mdc`. Verify heavy sans title fonts and light/dark hexes match `Language` (`en` or `zh`).
- Confirm every brief label (`Footer`, `Cover eyebrow`, `Cover support`, `Content eyebrow`, `Content title`, `Content message`, `Content stages`) and the `script_N.md` `Roadmap:` section titles are in the deck's target `Language`.

### 2. Generate

Default to one candidate per image, which skips picking:

```bash
python3 -m src.design.cli --work WORK --script WORK/script_N.md --brief WORK/design_brief.md
```

Pass `--style DIR` when the images should go somewhere other than `WORK/style/`. Add `--provider` or `--proxy` only when the user asks.

### 3. Pick among candidates (optional)

There is no TTY, so a run with `--candidates` greater than 1 and no `--pick` keeps candidate 1 for every stage. It still writes every candidate and a contact sheet under `WORK/style/style_candidates/`:

```bash
python3 -m src.design.cli --work WORK --script WORK/script_N.md --brief WORK/design_brief.md --candidates 4
```

Show the contact sheets in this order:

- `style_base_noncontent_choices.png`
- `style_base_content_choices.png`
- `style_cover_choices.png`
- `style_transition_choices.png`
- `style_content_choices.png`

Ask for one index per stage with `AskQuestion`. Then rerun with `--pick` in that same order (`base_noncontent,base_content,cover,transition,content`):

```bash
python3 -m src.design.cli --work WORK --script WORK/script_N.md --brief WORK/design_brief.md --candidates 4 --pick 1,1,2,1,3
```

`--pick` generates a new batch and selects within that batch; indices from contact sheets already shown do not refer to that new batch. To keep a cover, transition, or content candidate the user already saw, install it with `install_style_candidate` (a raw file copy skips the 1280×720 downscale):

```bash
python3 -c "
from pathlib import Path
from src.design.plates import install_style_candidate
install_style_candidate(
    Path('WORK/style/style_candidates/style_cover_v02.png'),
    Path('WORK/style/style_cover.png'),
)
"
```

Leave the two base images as candidate 1 unless rerunning: cover, transition, and content plates are generated from the chosen bases.

### 4. Inspect and show the style

Read and embed all five images from `WORK/style/`. Verify visually before handing off:

- Two-tone separation holds (`base_noncontent`, `cover`, `transition` are dark curtain; `base_content` and `content` are `#FFFFFF` for academic or the appendix light field for general).
- `style_content.png` establishes the header grammar: short eyebrow, title, accent rule, and 1-line lead message subtitle slot above the main content grid.
- All on-plate text is spelled cleanly in `Language` (`zh` or `en`), with no forbidden 3D, glows, logos, or watermarks. Mention the `<plate>_prompt.txt` sidecars.

### 5. Hand off

Print the render command:

```bash
python3 -m src.render.cli --work WORK --script WORK/script_N.md --style WORK/style
```
