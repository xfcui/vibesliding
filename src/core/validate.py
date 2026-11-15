"""Structural checks, visual/text balance, and calibrated speech length for script markdown."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from src.core.parser import SLIDE_PREFIX_PATTERN, Slide
from src.core.roles import SlideRole, classify_slide_role, is_transition_slide

OUTLINE_STANDARDS_PATH = Path(".cursor/rules/outline-standards.mdc")
SLIDE_HEADER_PATTERN = re.compile(r"^## Slide \d+:", re.MULTILINE)
SLIDE_NUMBER_HEADER_PATTERN = re.compile(r"^## Slide (\d+):", re.MULTILINE)
H2_LINE_PATTERN = re.compile(r"^## ", re.MULTILINE)
BULLET_LINE_PATTERN = re.compile(r"^[-*]\s+(.+)$")
MESSAGE_BULLET_PATTERN = re.compile(r"^\*\*Message\s*[:：]\*\*\s*\S", re.IGNORECASE)
CJK_CHAR_PATTERN = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]")
PAGE_NUMBER_PATTERN = re.compile(r"slide number\s*:\s*(\d+)(\s*(?:/|of\b))?", re.IGNORECASE)
_CLAUSE_PAUSE_PATTERN = re.compile(r"[，、；：,:;—–]")
_SENTENCE_PAUSE_PATTERN = re.compile(r"(?<!\d)[.!?](?!\d)|[。！？]")
_DECIMAL_DOT_PATTERN = re.compile(r"(?<=\d)\.(?=\d)")
_PERCENT_PATTERN = re.compile(r"%")
_NON_CJK_TOKEN_PATTERN = re.compile(r"[A-Za-z0-9]+(?:[-_/][A-Za-z0-9]+)*")

MIN_TRANSITION_SLIDES = 2
MAX_TRANSITION_SLIDES = 6
CONTENT_BALANCE_BAND: Final[tuple[float, float]] = (0.85, 1.35)
NONCONTENT_MAX_RATIO: Final[float] = 1.0
SPEECH_WORDS_PER_SECOND: Final[float] = 2.5
CONTENT_SPEECH_SECONDS: Final[tuple[float, float]] = (60.0, 120.0)
NONCONTENT_SPEECH_SECONDS: Final[tuple[float, float]] = (20.0, 40.0)

_CJK_SECONDS_PER_CHAR: Final[float] = 0.215
_EN_SECONDS_PER_WORD: Final[float] = 0.40
_ACRONYM_SECONDS_PER_CHAR: Final[float] = 0.22
_DIGIT_SECONDS: Final[float] = 0.21
_PERCENT_SECONDS: Final[float] = 0.45
_DECIMAL_SECONDS: Final[float] = 0.20
_CLAUSE_PAUSE_SECONDS: Final[float] = 0.22
_SENTENCE_PAUSE_SECONDS: Final[float] = 0.38
_SLIDE_AUDIO_BUFFER_SECONDS: Final[float] = 0.40


def count_words(text: str) -> int:
    """Count Latin words, treating each CJK character as about half a word."""
    cjk = len(CJK_CHAR_PATTERN.findall(text))
    latin = CJK_CHAR_PATTERN.sub(" ", text)
    return len(latin.split()) + round(cjk * 0.5)


def _subtoken_speech_seconds(part: str) -> float:
    """Estimate spoken seconds for one alphanumeric sub-token (word, acronym, or number)."""
    if not part:
        return 0.0
    if part.isdigit():
        return len(part) * _DIGIT_SECONDS
    has_digit = any(ch.isdigit() for ch in part)
    upper_count = sum(1 for ch in part if ch.isupper())
    # Spelled-out IDs/acronyms such as CYP105D7, HPLC, SCOP40, AI, PDB40.
    if has_digit or (len(part) >= 2 and upper_count == len(part)):
        return max(_EN_SECONDS_PER_WORD, len(part) * _ACRONYM_SECONDS_PER_CHAR)
    # Mixed CamelCase / compound technical names take slightly longer than simple words.
    if upper_count >= 2 and len(part) > 6:
        return max(_EN_SECONDS_PER_WORD, len(part) * 0.07)
    if len(part) > 10:
        return _EN_SECONDS_PER_WORD + (len(part) - 10) * 0.03
    return _EN_SECONDS_PER_WORD


def estimate_speech_seconds(text: str) -> float:
    """Estimate 1.0x spoken duration for English or Chinese narration.

    Models CJK characters, English words, spelled-out acronyms/IDs, digits,
    percentages, decimal points, and clause/sentence pauses.
    """
    cleaned = text.strip()
    if not cleaned:
        return 0.0

    cjk_count = len(CJK_CHAR_PATTERN.findall(cleaned))
    seconds = cjk_count * _CJK_SECONDS_PER_CHAR

    without_cjk = CJK_CHAR_PATTERN.sub(" ", cleaned)
    for token in _NON_CJK_TOKEN_PATTERN.findall(without_cjk):
        parts = [p for p in re.split(r"[-_/]+", token) if p]
        for part in parts:
            seconds += _subtoken_speech_seconds(part)

    seconds += len(_PERCENT_PATTERN.findall(cleaned)) * _PERCENT_SECONDS
    seconds += len(_DECIMAL_DOT_PATTERN.findall(cleaned)) * _DECIMAL_SECONDS
    seconds += len(_CLAUSE_PAUSE_PATTERN.findall(cleaned)) * _CLAUSE_PAUSE_SECONDS
    seconds += len(_SENTENCE_PAUSE_PATTERN.findall(cleaned)) * _SENTENCE_PAUSE_SECONDS
    seconds += _SLIDE_AUDIO_BUFFER_SECONDS
    return seconds


def is_topic_colon_title(title: str) -> bool:
    """True when *title* follows ``General Topic: Specific Topic`` (``:`` or ``：``)."""
    stripped = title.strip()
    if not stripped:
        return False
    for sep in ("：", ":"):
        if sep in stripped:
            left, right = stripped.split(sep, 1)
            return bool(left.strip()) and bool(right.strip())
    return False


def has_message_bullet(body: str) -> bool:
    """True when the slide body's first bullet is ``- **Message:** ...``."""
    head = body.partition("[Visual:")[0]
    for line in head.splitlines():
        matched = BULLET_LINE_PATTERN.match(line.strip())
        if matched:
            return bool(MESSAGE_BULLET_PATTERN.match(matched.group(1).strip()))
    return False


@dataclass(frozen=True)
class SlideBlock:
    """One ``## Slide N:`` block, up to the next H2 heading."""

    number: int
    header: str
    title: str
    body: str
    role: SlideRole

    @property
    def visual(self) -> str:
        _head, has_visual, rest = self.body.partition("[Visual:")
        return rest.split("[Speech:")[0] if has_visual else ""

    @property
    def speech(self) -> str:
        _head, has_speech, rest = self.body.partition("[Speech:")
        if not has_speech:
            return ""
        spoken, closed, _tail = rest.rpartition("]")
        return spoken if closed else rest


def slide_blocks(outline: str) -> list[SlideBlock]:
    """Every ``## Slide N:`` block in order, with its two-tone role."""
    text = outline.strip()
    headers = list(SLIDE_NUMBER_HEADER_PATTERN.finditer(text))
    raw: list[tuple[int, str, str, str]] = []
    for match in headers:
        next_h2 = H2_LINE_PATTERN.search(text, match.end())
        end = next_h2.start() if next_h2 else len(text)
        lines = text[match.start() : end].splitlines()
        header = lines[0].lstrip("#").strip()
        title = SLIDE_PREFIX_PATTERN.sub("", header).strip()
        raw.append((int(match.group(1)), header, title, "\n".join(lines[1:])))
    total = len(raw)
    return [
        SlideBlock(
            number=number,
            header=header,
            title=title,
            body=body,
            role=classify_slide_role(
                Slide(index=number, title=title, content=body),
                position=position,
                total=total,
            ),
        )
        for position, (number, header, title, body) in enumerate(raw)
    ]


def count_transition_slides(outline: str) -> int:
    """Count transition/roadmap slides via title prefix or progress marker."""
    return sum(1 for block in slide_blocks(outline) if is_transition_slide(block.title, block.body))


@dataclass(frozen=True)
class OutlineValidation:
    """Light structural checks on generated outline markdown."""

    warnings: list[str]

    @property
    def ok(self) -> bool:
        return not self.warnings


def load_outline_standards(path: Path | None = None) -> str:
    """Load outline-standards rule file used as the generation spec."""
    spec_path = path or OUTLINE_STANDARDS_PATH
    if not spec_path.is_file():
        raise FileNotFoundError(
            f"Outline standards not found at {spec_path}. "
            "Ensure .cursor/rules/outline-standards.mdc exists."
        )
    return spec_path.read_text(encoding="utf-8")


def _page_number_warning(block: SlideBlock) -> str | None:
    """Content slides show only their own page number; other roles show none."""
    label = f"## Slide {block.number}:"
    marks = list(PAGE_NUMBER_PATTERN.finditer(block.visual))
    if block.role != "content":
        if marks:
            return f"{label} {block.role} slide should not show a slide number."
        return None
    if not marks:
        return f"{label} missing 'Slide number: {block.number}' in [Visual:]."
    if any(mark.group(1) != str(block.number) or mark.group(2) for mark in marks):
        return (
            f"{label} should show 'Slide number: {block.number}' only — "
            "its own page, never the total."
        )
    return None


def validate_outline(outline: str) -> OutlineValidation:
    """Warn on missing structural elements; do not hard-fail."""
    warnings: list[str] = []
    text = outline.strip()

    if not text.startswith("# PPT Outline:"):
        warnings.append("Outline should start with '# PPT Outline: [Title]'.")

    if "## Appendix" not in text and "Appendix: Global Visual Requirements" not in text:
        warnings.append("Outline is missing '## Appendix: Global Visual Requirements'.")

    blocks = slide_blocks(text)
    if not blocks:
        warnings.append("No '## Slide N:' headers found.")
        return OutlineValidation(warnings=warnings)

    for block in blocks:
        label = f"## Slide {block.number}:"
        if block.role == "content":
            if not is_topic_colon_title(block.title):
                warnings.append(
                    f"{label} content title should follow 'General Topic: Specific Topic' format."
                )
            if not has_message_bullet(block.body):
                warnings.append(
                    f"{label} content slide should start with '- **Message:** ...' bullet."
                )
        if "[Visual:" not in block.body:
            warnings.append(f"{label} missing [Visual:] tag.")
        elif page_warning := _page_number_warning(block):
            warnings.append(page_warning)
        if "[Speech:" not in block.body:
            warnings.append(f"{label} missing [Speech:] tag.")

    transition_count = sum(1 for block in blocks if block.role == "transition")
    if transition_count < MIN_TRANSITION_SLIDES or transition_count > MAX_TRANSITION_SLIDES:
        warnings.append(
            f"Outline has {transition_count} transition slide(s); expected "
            f"{MIN_TRANSITION_SLIDES}-{MAX_TRANSITION_SLIDES} "
            "(titles prefixed 'Roadmap:' with a 'progress bar k/total' marker)."
        )

    return OutlineValidation(warnings=warnings)


@dataclass(frozen=True)
class SlideBalance:
    """Visual/text weight and speech length of one slide (see the standards)."""

    title: str
    bullets: int
    text_words: int
    visual_words: int
    role: SlideRole = "content"
    speech_words: int = 0
    speech_seconds: float = 0.0

    @property
    def ratio(self) -> float:
        """Bullet words per visual word; 0.0 when the slide has no [Visual:] tag."""
        if not self.visual_words:
            return 0.0
        return self.text_words / self.visual_words


def measure_slide_balance(outline: str) -> list[SlideBalance]:
    """Measure bullet vs [Visual:] word weight and calibrated speech duration per slide."""
    rows: list[SlideBalance] = []
    for block in slide_blocks(outline):
        head = block.body.partition("[Visual:")[0]
        bullets = [
            matched.group(1)
            for matched in (BULLET_LINE_PATTERN.match(line.strip()) for line in head.splitlines())
            if matched
        ]
        speech = block.speech
        rows.append(
            SlideBalance(
                title=block.header,
                bullets=len(bullets),
                text_words=count_words("\n".join(bullets)),
                visual_words=count_words(block.visual),
                role=block.role,
                speech_words=count_words(speech),
                speech_seconds=estimate_speech_seconds(speech),
            )
        )
    return rows


def total_speech_seconds(outline: str) -> float:
    """Sum estimated 1.0x narration duration across every slide in *outline*."""
    return sum(row.speech_seconds for row in measure_slide_balance(outline))


def _role_phrase(role: SlideRole) -> str:
    article = "an" if role[0] in "aeiou" else "a"
    return f"{article} {role} slide"


def balance_warnings(outline: str) -> list[str]:
    """Flag content slides outside the ratio band and non-content slides that are not visual-led."""
    warnings: list[str] = []
    for row in measure_slide_balance(outline):
        if not row.visual_words:
            continue
        if row.role != "content":
            if row.ratio >= NONCONTENT_MAX_RATIO:
                warnings.append(
                    f"{row.title}: text outweighs visual on {_role_phrase(row.role)} "
                    f"(ratio {row.ratio:.2f} >= {NONCONTENT_MAX_RATIO}); "
                    "trim the bullets or move weight into the composition."
                )
            continue
        low, high = CONTENT_BALANCE_BAND
        if row.ratio > high:
            warnings.append(
                f"{row.title}: mainly text (ratio {row.ratio:.2f} > {high}); "
                "fold bullets into the takeaway or add visual structure."
            )
        elif row.ratio < low:
            warnings.append(
                f"{row.title}: mainly visual (ratio {row.ratio:.2f} < {low}); "
                "add the reasoning the image cannot show."
            )
    return warnings


def speech_warnings(
    outline: str,
    *,
    content_seconds: tuple[float, float] = CONTENT_SPEECH_SECONDS,
    noncontent_seconds: tuple[float, float] = NONCONTENT_SPEECH_SECONDS,
    max_total_seconds: float | None = None,
    per_slide_targets: dict[int, tuple[float, float]] | None = None,
) -> list[str]:
    """Flag [Speech:] tags whose estimated speaking time is outside their target range."""
    warnings: list[str] = []
    rows = measure_slide_balance(outline)
    total = 0.0
    for idx, row in enumerate(rows, start=1):
        if not row.speech_words:
            continue
        total += row.speech_seconds
        if per_slide_targets and idx in per_slide_targets:
            low, high = per_slide_targets[idx]
        else:
            low, high = content_seconds if row.role == "content" else noncontent_seconds
        seconds = row.speech_seconds
        if seconds > high:
            warnings.append(
                f"{row.title}: speech runs long (about {seconds:.0f}s > {high:.0f}s for "
                f"{_role_phrase(row.role)}); move detail out or tighten the narration."
            )
        elif seconds < low:
            warnings.append(
                f"{row.title}: speech runs short (about {seconds:.0f}s < {low:.0f}s for "
                f"{_role_phrase(row.role)}); add context, a callback, or an example."
            )
    if max_total_seconds is not None and total > max_total_seconds:
        warnings.append(
            f"Total deck speech runs long (about {total:.0f}s > {max_total_seconds:.0f}s cap); "
            "tighten narration across slides."
        )
    return warnings


def strip_code_fences(text: str) -> str:
    """Remove accidental markdown code fences from model output."""
    if not text.strip().startswith("```"):
        return text
    stripped = text.strip()
    lines = stripped.splitlines()
    if lines and lines[0].startswith("```"):
        lines = lines[1:]
    if lines and lines[-1].strip() == "```":
        lines = lines[:-1]
    return "\n".join(lines).strip()
