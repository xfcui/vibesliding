#!/usr/bin/env python3
"""Convert Markdown to a versioned PDF: main_v0.pdf, main_v1.pdf, ...

The version is the smallest missing non-negative integer, so the first run
writes main_v0.pdf and later runs fill gaps before going past the highest
existing number. The PDF is written next to the source file.

Requires pandoc and xelatex on PATH, plus a Chinese font XeLaTeX can load
(Songti SC on macOS).
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE = ROOT / "work" / "main.md"
VERSION_RE = re.compile(r"_v(\d+)$")
CJK_FONT = "Songti SC"

HEADER = r"""
\usepackage{etoolbox}
\usepackage{newunicodechar}
\newunicodechar{⁻}{\textsuperscript{-}}
\AtBeginEnvironment{longtable}{\footnotesize}
\setlength{\tabcolsep}{3pt}
\renewcommand{\arraystretch}{1.15}
"""


def next_version(directory: Path, stem: str) -> int:
    used: set[int] = set()
    for path in directory.glob(f"{stem}_v*.pdf"):
        match = VERSION_RE.search(path.stem)
        if match and path.stem == f"{stem}_v{match.group(1)}":
            used.add(int(match.group(1)))
    n = 0
    while n in used:
        n += 1
    return n


def convert(source: Path, destination: Path) -> None:
    pandoc = shutil.which("pandoc")
    xelatex = shutil.which("xelatex")
    if pandoc is None or xelatex is None:
        missing = [name for name, path in (("pandoc", pandoc), ("xelatex", xelatex)) if path is None]
        raise SystemExit(f"Missing {' and '.join(missing)} on PATH.")

    with tempfile.TemporaryDirectory() as tmp:
        header = Path(tmp) / "header.tex"
        header.write_text(HEADER, encoding="utf-8")
        command = [
            pandoc,
            str(source),
            "--from=markdown",
            "--pdf-engine=xelatex",
            f"--include-in-header={header}",
            "-V",
            "lang=zh-CN",
            "-V",
            f"mainfont={CJK_FONT}",
            "-V",
            f"CJKmainfont={CJK_FONT}",
            "-V",
            "geometry:a4paper",
            "-V",
            "geometry:margin=2.2cm",
            "-V",
            "fontsize=11pt",
            "-o",
            str(destination),
        ]
        subprocess.run(command, check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "source",
        nargs="?",
        type=Path,
        default=DEFAULT_SOURCE,
        help=f"Markdown file (default: {DEFAULT_SOURCE})",
    )
    args = parser.parse_args()
    source = args.source.expanduser().resolve()
    if not source.is_file():
        raise SystemExit(f"Source not found: {source}")

    version = next_version(source.parent, source.stem)
    destination = source.parent / f"{source.stem}_v{version}.pdf"
    convert(source, destination)
    print(destination)


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        sys.exit(exc.returncode)
