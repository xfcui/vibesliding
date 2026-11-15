---
name: plan-deck
description: Plan a presentation from an idea and references, with no model API calls. Writes facts.md (fact IDs the plan cites), locks style/language and timing budget, asks the user to pick a content-slide count when open, then writes plan_N.md and design_brief.md. Use when the user wants a deck plan, talk plan, or outline skeleton from notes and references.
disable-model-invocation: true
---

# Plan a deck

Turn an idea and references into a deck plan. Do not call a text or image model. You write the files.

## Inputs

- A work directory (default `work/` inside the repo, expanded to an absolute path, or a folder the user names). Call it `WORK`.
- `WORK/idea.md` — audience, language (`zh` or `en`), style intent (academic vs. general), thesis, timing, and what to leave out
- Optional `WORK/source.md`, plus any references the user lists (markdown or PDF)

## Workflow

### 1. Read the idea, references, and active style rule

Read `idea.md`, every reference, and `.cursor/rules/outline-standards.mdc`. Identify the deck's **Style** (`academic` vs. `general`) and **Language** (`zh` or `en`), then immediately read the matching style rule:

- **Academic (`academic`, `journal`, `学术`, `期刊`, or `答辩`):** read `.cursor/rules/academic-style.mdc`.
- **General keynote (all other talks):** read `.cursor/rules/general-style.mdc`.

Pull only facts you can point at. Note the narrative stance: for grant proposals or defenses, argue positively for what the work establishes and delivers rather than pairing every claim with fallback caveats.

### 2. Write `facts.md`

`WORK/facts.md` is a required output: the write stage refuses to run without it and sends each slide the facts its plan cites.

- Write in the deck's target language (`zh` or `en`), keeping scientific names, gene IDs, and numbers exact. For Chinese, use idiomatic prose — never calque English terms (`终点`, `走向`, `增量`, `芯片`, `图形摘要`, `出口`).
- One bullet per fact, in the form `- **F3 Short name.** The fact — citation or URL`. Number IDs `F1`, `F2`, … once each and never reuse an ID; group bullets under `##` headings by topic.
- Do not invent numbers. Write each figure once, with its unit, so every slide that cites it uses the same wording. Facts from the user rather than a source are cited as such (for example `— presenter's experience`).

### 3. Lock the content-slide count and timing budget

- If the user already specified an exact content-slide count or section breakdown, honor it without asking again.
- Otherwise, propose 2–3 counts with a one-line reason for each (when a total duration target is given, compute counts that fit at `1.0x` normal speaking speed: ~`260–280 chars/min` in Chinese, ~`150 words/min` in English) and ask the user to pick one with `AskQuestion`.
- The count is **content slides only**: `hook`, `content`, and optional `cta`. Cover, `Roadmap:` transitions, and ending slides are extra.

Record any timing constraints explicitly at the top of `plan_N.md` (before the first `---`) using the plan header lines:

```markdown
- Target duration: 290s (max 300s)
- Content speech: 20-30s
- Non-content speech: 15-20s
```

### 4. Write `plan_N.md` and `design_brief.md`

Follow the **Plan format** in `.cursor/rules/outline-standards.mdc`:

- **Titles:**
  - **Slide 1 (`cover`):** Keep the official presentation, project, or thesis title verbatim. Highlight the presenter/applicant, affiliation, and collaborators when appropriate.
  - **Content slides (`hook`, `content`, `cta`):** Every title MUST follow `General Topic: Specific Topic` (`: ` in English, `：` in Chinese). `General Topic` is a short category/section label (2–4 English words or 2–6 Chinese characters); `Specific Topic` is the scannable slide subject. Never stuff a multi-clause sentence into the heading.
  - **Transitions (`2–6` sections):** Prefix `Roadmap:` followed by the section's concise message, and include `- Section: k/total` counting `1` to `total` in order. Content slides inside a section carry the same `Section: k/total`.
  - **Ending:** Use `Closing: [Final Takeaway]` (`en`) or `收束：[总结主旨]` (`zh`).
- **On-slide `- Message:` (required on every `hook`, `content`, `cta` slide):** Write one plain, jargon-free sentence stating the exact message to be delivered on that slide. Reading all `- Message:` lines in order must read as one clear, logical story.
- **Points, Evidence, Timing, Visual hook:** Give every slide `Role:`, 2–4 `Point:` lines, an `Evidence:` line (`hook`/`content`/`cta` cite at least one fact ID from `facts.md`), optional `- Speech target: 25s` (or `20-30s`) when overriding per-slide timing, and one `- Visual hook:` matching the active style rule and language (every on-slide label quoted in the deck's language; explicit exclusions for forbidden elements).
- **`design_brief.md` and `Appendix`:** Match `(academic|general) x (en|zh)`. Include `topic family`, `mood`, `signature motif`, `avoid`, `language` (`zh` or `en`), `footer`, `cover eyebrow`, `cover title`, `cover support`, `content eyebrow`, `content title`, `content message`, and `content stages`. In `Appendix`, set `#FFFFFF` for academic content slides (or the light field for general style) and dark curtain hex for cover/transitions/ending, with language-matched serif (academic) or heavy sans (general) fonts.

### 5. Keep the plan balanced and story-consistent

Read the plan end to end before validating:

- **Title + Message story chain:** Read only the `## Slide` titles and `- Message:` lines in order. Every title must fit `General Topic: Specific Topic`, every `Message` must be immediately clear without jargon, and the sequence must tell one coherent argument.
- **Visual/text balance:** On content slides, `Point:` lines and `Visual hook:` carry comparable weight. On cover, transition, and ending slides, keep points compact and put the richer weight in `Visual hook:`.
- **Same facts and sections everywhere:** Terms, numbers, units, section names, and `Section: k/total` indices match `facts.md` and each other. Real callbacks only point to earlier slides.

### 6. Validate

Run from the repo root with absolute paths:

```bash
python3 -m src.plan.cli --plan WORK/plan_N.md
```

Fix every warning (`facts.md`, `Evidence:`, `Section:`, `General Topic: Specific Topic` titles, missing `- Message:`, transition count `2–6`) and run again until clean.

### 7. Hand off

Print the write command:

```bash
python3 -m src.write.cli --work WORK --plan WORK/plan_N.md
```
