#!/usr/bin/env python3
"""Mechanical QA scan for Persian novel translation output.

Checks, per file:
- numbered paragraph markers [n]: sequence with no gaps or duplicates
- [IMAGE: ...] markers (compared with --source when given)
- leftover Latin words (names/terms that should have been transliterated)
- Arabic yeh/kaf (ي ك) instead of Persian ی ک
- straight quotes " and unbalanced «» / ‹› / *italics*
- common translationese phrases (see SKILL.md section 10)

Usage:
    python3 check_translation.py fa/ch01.md [fa/ch02.md ...]
    python3 check_translation.py --source src/ch01.md fa/ch01.md
    python3 check_translation.py --allow-latin "HP,MP" fa/ch01.md

Exit code 0 = clean, 1 = findings, 2 = usage/IO error.
Only the Python standard library is used.
"""

import argparse
import re
import sys
from pathlib import Path

PARA_RE = re.compile(r"\[(\d+)\]")
IMAGE_RE = re.compile(r"\[IMAGE:[^\]]*\]")
LATIN_RE = re.compile(r"[A-Za-z][A-Za-z'\-]*")
BANNED = [
    "در این راستا",
    "لازم به ذکر است",
    "شایان ذکر است",
    "نقش بسزایی",
    "مورد بررسی قرار گرفت",
    "مورد توجه قرار گرفت",
    "صورت گرفت",
    "به انجام رسید",
    "ایجاد نمود",
    "و همچنین",
    "فلذا",
]


def scan(path: Path, allow_latin: set) -> list:
    text = path.read_text(encoding="utf-8")
    findings = []

    numbers = [int(n) for n in PARA_RE.findall(text)]
    if numbers:
        expected = list(range(numbers[0], numbers[0] + len(numbers)))
        if numbers != expected:
            findings.append(
                f"paragraph markers not a clean sequence: starts {numbers[0]}, "
                f"count {len(numbers)}, first mismatch at position "
                f"{next(i for i, (a, b) in enumerate(zip(numbers, expected)) if a != b)}"
            )

    for ch, name in [("ي", "Arabic yeh ي"), ("ك", "Arabic kaf ك")]:
        count = text.count(ch)
        if count:
            findings.append(f"{name}: {count} occurrence(s)")

    if '"' in text:
        findings.append(f'straight quote ": {text.count(chr(34))} occurrence(s)')

    for open_ch, close_ch in [("«", "»"), ("‹", "›")]:
        if text.count(open_ch) != text.count(close_ch):
            findings.append(
                f"unbalanced {open_ch}{close_ch}: "
                f"{text.count(open_ch)} open vs {text.count(close_ch)} close"
            )

    # Italic markers per paragraph (blank-line separated blocks).
    for i, block in enumerate(re.split(r"\n\s*\n", text), 1):
        if block.count("*") % 2 == 1:
            findings.append(f"unbalanced *italics* in block {i}")

    latin = sorted({w for w in LATIN_RE.findall(IMAGE_RE.sub("", text))} - allow_latin)
    if latin:
        findings.append("leftover Latin words: " + ", ".join(latin[:30]))

    for phrase in BANNED:
        count = text.count(phrase)
        if count:
            findings.append(f"translationese phrase «{phrase}»: {count}")

    return findings


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("files", nargs="+", help="Persian translation file(s) to scan")
    parser.add_argument("--source", help="source file to compare [n] and [IMAGE] markers against")
    parser.add_argument("--allow-latin", default="", help="comma-separated Latin words allowed to remain")
    args = parser.parse_args()

    allow = {w.strip() for w in args.allow_latin.split(",") if w.strip()}
    exit_code = 0

    source_numbers = source_images = None
    if args.source:
        try:
            src = Path(args.source).read_text(encoding="utf-8")
        except OSError as exc:
            print(f"error: cannot read source: {exc}", file=sys.stderr)
            return 2
        source_numbers = PARA_RE.findall(src)
        source_images = IMAGE_RE.findall(src)

    for name in args.files:
        path = Path(name)
        try:
            findings = scan(path, allow)
            text = path.read_text(encoding="utf-8")
        except OSError as exc:
            print(f"error: cannot read {name}: {exc}", file=sys.stderr)
            return 2

        if source_numbers is not None and PARA_RE.findall(text) != source_numbers:
            findings.append("paragraph markers differ from source")
        if source_images is not None and IMAGE_RE.findall(text) != source_images:
            findings.append("[IMAGE] markers differ from source")

        if findings:
            exit_code = 1
            print(f"{name}: {len(findings)} finding(s)")
            for finding in findings:
                print(f"  - {finding}")
        else:
            print(f"{name}: clean")

    return exit_code


if __name__ == "__main__":
    sys.exit(main())
