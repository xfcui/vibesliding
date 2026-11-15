"""Parse a deck plan into structured slides and optional timing budget."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from src.core.parser import SLIDE_PREFIX_PATTERN
from src.core.validate import SLIDE_HEADER_PATTERN

PLAN_ROLES = ("cover", "hook", "content", "transition", "cta", "ending")
ROLE_PATTERN = re.compile(
    r"^[-*]\s+Role:\s*(cover|hook|content|transition|cta|ending)\b",
    re.IGNORECASE,
)
SECTION_PATTERN = re.compile(
    r"^[-*]\s+Section:\s*(\d+)\s*/\s*(\d+)\s*$",
    re.IGNORECASE,
)
MESSAGE_PATTERN = re.compile(r"^[-*]\s+Message\s*:\s*(.+)$", re.IGNORECASE)
POINT_PATTERN = re.compile(r"^[-*]\s+Point:\s*(.+)$", re.IGNORECASE)
EVIDENCE_PATTERN = re.compile(r"^[-*]\s+Evidence:\s*(.+)$", re.IGNORECASE)
SPEECH_TARGET_PATTERN = re.compile(r"^[-*]\s+Speech target\s*:\s*(.+)$", re.IGNORECASE)
VISUAL_HOOK_PATTERN = re.compile(r"^[-*]\s+Visual hook:\s*(.+)$", re.IGNORECASE)
TARGET_DURATION_PATTERN = re.compile(r"^[-*]\s+Target duration\s*:\s*(.+)$", re.IGNORECASE)
CONTENT_SPEECH_PATTERN = re.compile(r"^[-*]\s+Content speech\s*:\s*(.+)$", re.IGNORECASE)
NONCONTENT_SPEECH_PATTERN = re.compile(r"^[-*]\s+Non-content speech\s*:\s*(.+)$", re.IGNORECASE)
STYLE_TAG_PATTERN = re.compile(r"\[Styles?\s*:\s*(.*?)\]", re.IGNORECASE | re.DOTALL)
REFERENCE_TAG_PATTERN = re.compile(
    r"\[(?:Reference(?:\s+(?:Images?|Photos?))?|Refs?)\s*:\s*(.*?)\]",
    re.IGNORECASE | re.DOTALL,
)
TITLE_PATTERN = re.compile(r"^#\s*PPT Outline:\s*(.+)$", re.MULTILINE)
APPENDIX_PATTERN = re.compile(
    r"^##\s+Appendix:.*$",
    re.MULTILINE,
)


def parse_duration_seconds(raw: str) -> float | None:
    """Parse ``290s``, ``4:50``, or ``4m50s`` into seconds."""
    text = raw.strip().lower()
    mm_ss = re.search(r"(\d+)\s*:\s*(\d{1,2})", text)
    if mm_ss:
        return float(int(mm_ss.group(1)) * 60 + int(mm_ss.group(2)))
    m_s = re.search(r"(\d+(?:\.\d+)?)\s*m(?:in)?(?:\s*(\d+(?:\.\d+)?)\s*s)?", text)
    if m_s:
        minutes = float(m_s.group(1))
        secs = float(m_s.group(2) or 0.0)
        return minutes * 60.0 + secs
    sec = re.search(r"(\d+(?:\.\d+)?)\s*s?\b", text)
    if sec:
        return float(sec.group(1))
    return None


def parse_duration_range(raw: str) -> tuple[float, float] | None:
    """Parse ``20-30s`` or ``25s`` into ``(low_sec, high_sec)``."""
    text = raw.strip()
    range_match = re.search(
        r"(\d+(?:\.\d+)?(?::\d{1,2})?)\s*[-–—~]\s*(\d+(?:\.\d+)?(?::\d{1,2})?)\s*s?",
        text,
        re.IGNORECASE,
    )
    if range_match:
        low = parse_duration_seconds(range_match.group(1))
        high = parse_duration_seconds(range_match.group(2))
        if low is not None and high is not None:
            return (low, high) if low <= high else (high, low)
    single = parse_duration_seconds(text)
    if single is not None:
        return (max(1.0, single - 5.0), single + 5.0)
    return None


@dataclass(frozen=True)
class PlanTiming:
    """Deck-level timing budget parsed from plan header lines."""

    target_seconds: float | None = None
    max_total_seconds: float | None = None
    content_range: tuple[float, float] | None = None
    noncontent_range: tuple[float, float] | None = None


@dataclass
class PlanSlide:
    """One slide in a deck plan."""

    index: int
    title: str
    role: str | None
    section: str | None
    message: str = ""
    message_count: int = 0
    points: list[str] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)
    speech_target: tuple[float, float] | None = None
    visual_hook: str = ""
    visual_hook_count: int = 0
    style_tag: str | None = None
    reference_tag: str | None = None
    body: str = ""


@dataclass
class PlanDocument:
    """A parsed deck plan."""

    title: str
    slides: list[PlanSlide]
    appendix: str
    timing: PlanTiming = field(default_factory=PlanTiming)


def _tag(pattern: re.Pattern[str], body: str, label: str) -> str | None:
    match = pattern.search(body)
    if not match:
        return None
    value = " ".join(match.group(1).split())
    return f"[{label}: {value}]" if value else None


def _parse_plan_timing(header_text: str) -> PlanTiming:
    target_seconds: float | None = None
    max_total_seconds: float | None = None
    content_range: tuple[float, float] | None = None
    noncontent_range: tuple[float, float] | None = None

    for line in header_text.splitlines():
        stripped = line.strip()
        target_match = TARGET_DURATION_PATTERN.match(stripped)
        if target_match:
            val = target_match.group(1).strip()
            max_part = re.search(r"max\s*[:=]?\s*([0-9:ms.]+)", val, re.IGNORECASE)
            if max_part:
                max_total_seconds = parse_duration_seconds(max_part.group(1))
                lead = val[: max_part.start()].strip(" ()[]")
                target_seconds = parse_duration_seconds(lead) if lead else max_total_seconds
            else:
                target_seconds = parse_duration_seconds(val)
            continue
        content_match = CONTENT_SPEECH_PATTERN.match(stripped)
        if content_match:
            content_range = parse_duration_range(content_match.group(1))
            continue
        noncontent_match = NONCONTENT_SPEECH_PATTERN.match(stripped)
        if noncontent_match:
            noncontent_range = parse_duration_range(noncontent_match.group(1))
            continue

    return PlanTiming(
        target_seconds=target_seconds,
        max_total_seconds=max_total_seconds,
        content_range=content_range,
        noncontent_range=noncontent_range,
    )


def parse_plan(text: str) -> PlanDocument:
    """Split a plan into title, optional timing, slides, and appendix."""
    title_match = TITLE_PATTERN.search(text)
    title = title_match.group(1).strip() if title_match else ""
    appendix_match = APPENDIX_PATTERN.search(text)
    appendix = text[appendix_match.start() :].strip() if appendix_match else ""
    body = text[: appendix_match.start()] if appendix_match else text

    headers = list(SLIDE_HEADER_PATTERN.finditer(body))
    preamble = body[: headers[0].start()] if headers else body
    timing = _parse_plan_timing(preamble)

    slides: list[PlanSlide] = []
    for index, match in enumerate(headers):
        line_end = body.find("\n", match.start())
        if line_end == -1:
            line_end = len(body)
        header_line = body[match.start() : line_end]
        start = line_end + 1
        end = headers[index + 1].start() if index + 1 < len(headers) else len(body)
        block = body[start:end].strip()
        slide_title = SLIDE_PREFIX_PATTERN.sub("", header_line.lstrip("#").strip()).strip()
        role = None
        section = None
        message = ""
        message_count = 0
        points: list[str] = []
        evidence: list[str] = []
        speech_target: tuple[float, float] | None = None
        visual_hook = ""
        visual_hook_count = 0
        for line in block.splitlines():
            stripped = line.strip()
            role_match = ROLE_PATTERN.match(stripped)
            if role_match:
                role = role_match.group(1).lower()
                continue
            section_match = SECTION_PATTERN.match(stripped)
            if section_match:
                section = f"{section_match.group(1)}/{section_match.group(2)}"
                continue
            msg_match = MESSAGE_PATTERN.match(stripped)
            if msg_match:
                message = msg_match.group(1).strip()
                message_count += 1
                continue
            point_match = POINT_PATTERN.match(stripped)
            if point_match:
                points.append(point_match.group(1).strip())
                continue
            evidence_match = EVIDENCE_PATTERN.match(stripped)
            if evidence_match:
                evidence.append(evidence_match.group(1).strip())
                continue
            speech_match = SPEECH_TARGET_PATTERN.match(stripped)
            if speech_match:
                speech_target = parse_duration_range(speech_match.group(1))
                continue
            hook_match = VISUAL_HOOK_PATTERN.match(stripped)
            if hook_match:
                visual_hook = hook_match.group(1).strip()
                visual_hook_count += 1
        slides.append(
            PlanSlide(
                index=index + 1,
                title=slide_title,
                role=role,
                section=section,
                message=message,
                message_count=message_count,
                points=points,
                evidence=evidence,
                speech_target=speech_target,
                visual_hook=visual_hook,
                visual_hook_count=visual_hook_count,
                style_tag=_tag(STYLE_TAG_PATTERN, block, "Style"),
                reference_tag=_tag(REFERENCE_TAG_PATTERN, block, "Reference"),
                body=block,
            )
        )
    return PlanDocument(title=title, slides=slides, appendix=appendix, timing=timing)
