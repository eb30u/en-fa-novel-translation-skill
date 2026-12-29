#!/usr/bin/env python3
"""Mechanical QA scan for Persian novel translation output.

Checks, per file:
- line-initial paragraph markers [n]: sequence with no gaps or duplicates
- [IMAGE: ...] markers and preceding paragraph IDs (with --source)
- paragraph/block count compared with --source (also when the files
  have no [n] markers: blank-line-separated blocks are counted)
- leftover Latin words (names/terms that should have been transliterated)
- Arabic yeh/kaf (ي ك) instead of Persian ی ک
- straight quotes ", misnested «» / ‹›, unbalanced *italics* / () / []
- broken ZWNJ spacing: «می شود» / «کتاب ها» written with a full space,
  space before punctuation, double spaces
- mixed ellipsis styles («…» and «...» in one file, or «....»)
- leftover romaji honorifics (سان، کون، چان، سنپای، هیونگ، اوپا ...)
- placeholders (TODO, [ترجمه نشده], ...)
- common translationese phrases (see SKILL.md section 10)
- forbidden variants from a glossary list (--forbidden variants.txt,
  one variant per line, blank lines and # comments ignored)

Usage:
    python3 check_translation.py fa/ch01.md [fa/ch02.md ...]
    python3 check_translation.py --source src/ch01.md fa/ch01.md
    python3 check_translation.py --allow-latin "HP,MP" fa/ch01.md
    python3 check_translation.py --forbidden variants.txt fa/*.md
    python3 check_translation.py --json fa/ch01.md

UTF-8 input (optional BOM) and output. Exit 0 = clean, 1 = findings,
2 = usage/IO error.
Only the Python standard library is used.
"""

import argparse
import json
import re
import sys
from pathlib import Path

PARA_RE = re.compile(r"^[ \t]*\[(\d+)\]", re.MULTILINE)
IMAGE_RE = re.compile(r"\[IMAGE:[^\[\]\r\n]*\]")
LATIN_RE = re.compile(r"[A-Za-z][A-Za-z'\-]*")
BANNED = [
    "در این راستا",
    "از این رو",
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
PLACEHOLDERS = ["TODO", "FIXME", "XXX", "[ترجمه نشده]", "Lorem"]
# Romaji honorifics left standing alone in Persian text. A hit is a
# finding to judge, not proof of error: a name can contain these sounds.
HONORIFICS = ["سان", "کون", "چان", "سنپای", "ساما", "هیونگ", "اوپا", "نونا"]
ZWNJ = "\u200c"


def _blocks(text: str) -> list:
    return [b for b in re.split(r"\n\s*\n", text.strip()) if b.strip()]


def _image_anchors(text: str) -> list:
    """Record the most recent line-initial ID, including on continuation lines."""
    anchors = []
    current = None
    for line in text.splitlines():
        marker = PARA_RE.match(line)
        if marker:
            current = marker.group(1)
        anchors.extend(current for _ in IMAGE_RE.finditer(line))
    return anchors


def scan_text(text: str, allow_latin=frozenset(), forbidden=()) -> list:
    """Return a list of finding strings for one translation text."""
    findings = []

    # Preserve a boundary without joining words or inventing adjacent spaces.
    text = IMAGE_RE.sub("\ufffc", text.lstrip("\ufeff"))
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

    # Bracket balance; [n] and [IMAGE: ...] markers are not brackets.
    bare = PARA_RE.sub("", text)
    for open_ch, close_ch in [("«", "»"), ("‹", "›"), ("(", ")"), ("[", "]")]:
        if bare.count(open_ch) != bare.count(close_ch):
            findings.append(
                f"unbalanced {open_ch}{close_ch}: "
                f"{bare.count(open_ch)} open vs {bare.count(close_ch)} close"
            )

    # Counts alone miss reversed and crossed quotes. Check the whole file
    # so a quotation spanning paragraphs is not flagged merely for wrapping.
    if bare.count("«") == bare.count("»") and bare.count("‹") == bare.count("›"):
        stack = []
        for match in re.finditer("[«»‹›]", bare):
            ch = match.group()
            if ch in "«‹":
                stack.append("»" if ch == "«" else "›")
            elif not stack or stack.pop() != ch:
                line = bare.count("\n", 0, match.start()) + 1
                findings.append(f"misordered guillemet {ch} on line {line}")
                break

    # Ignore scene separators, including numbered ones, but retain block IDs.
    for i, block in enumerate(_blocks(text), 1):
        block = re.sub(
            r"^[ \t]*\*{3}[ \t\r]*$", "", PARA_RE.sub("", block), flags=re.MULTILINE
        )
        if block.count("*") % 2 == 1:
            findings.append(f"unbalanced *italics* in block {i}")

    # ZWNJ spacing: verb prefix and plural suffix written with a space.
    for pattern, label in [
        (r"(?<![\w\u200c])(?:می|نمی) (?=\S)", "«می/نمی» separated by space (use ZWNJ)"),
        (r" ها(?=[\s،.؟!؛:»›)\]]|$)", "«ها» separated by space (use ZWNJ)"),
        (r" های(?=[\s،.؟!؛:»›)\]]|$)", "«های» separated by space (use ZWNJ)"),
        (r" [،.؟!؛:]", "space before punctuation"),
        (r"  +", "double space"),
    ]:
        count = len(re.findall(pattern, text, flags=re.MULTILINE))
        if count:
            findings.append(f"{label}: {count} occurrence(s)")

    # Ellipsis style must be one per book.
    if "…" in text and "..." in text:
        findings.append("mixed ellipsis styles: both «…» and «...» present")
    if "...." in text.replace(".....", ""):
        findings.append("four-dot ellipsis «....» present")

    for word in HONORIFICS:
        count = len(re.findall(rf"(?<![\w{ZWNJ}]){word}(?![\w{ZWNJ}])", text))
        if count:
            findings.append(f"romaji honorific «{word}» left in text: {count} occurrence(s)")

    for marker in PLACEHOLDERS:
        if marker in text:
            findings.append(f"placeholder «{marker}» left in text")

    latin = sorted(set(LATIN_RE.findall(text)) - set(allow_latin))
    if latin:
        findings.append("leftover Latin words: " + ", ".join(latin[:30]))

    for phrase in BANNED:
        count = text.count(phrase)
        if count:
            findings.append(f"translationese phrase «{phrase}»: {count}")

    for variant in forbidden:
        count = text.count(variant)
        if count:
            findings.append(f"forbidden variant «{variant}»: {count} occurrence(s)")

    return findings


def scan(path: Path, allow_latin=frozenset(), forbidden=()) -> list:
    return scan_text(path.read_text(encoding="utf-8-sig"), allow_latin, forbidden)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("files", nargs="+", help="Persian translation file(s) to scan")
    parser.add_argument("--source", help="source file to compare [n], [IMAGE] and block counts against")
    parser.add_argument("--allow-latin", default="", help="comma-separated Latin words allowed to remain")
    parser.add_argument("--forbidden", help="file with forbidden glossary variants, one per line")
    parser.add_argument("--json", action="store_true", help="print findings as JSON")
    args = parser.parse_args()

    allow = {w.strip() for w in args.allow_latin.split(",") if w.strip()}

    forbidden = []
    if args.forbidden:
        try:
            lines = Path(args.forbidden).read_text(encoding="utf-8-sig").splitlines()
        except (OSError, UnicodeDecodeError) as exc:
            print(f"error: cannot read forbidden list: {exc}", file=sys.stderr)
            return 2
        forbidden = [ln.strip() for ln in lines if ln.strip() and not ln.strip().startswith("#")]

    source_numbers = source_images = source_blocks = None
    if args.source:
        try:
            src = Path(args.source).read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError) as exc:
            print(f"error: cannot read source: {exc}", file=sys.stderr)
            return 2
        source_numbers = PARA_RE.findall(src)
        source_images = IMAGE_RE.findall(src)
        source_anchors = _image_anchors(src) if source_numbers and source_images else []
        source_blocks = len(_blocks(src))

    results = {}
    exit_code = 0
    for name in args.files:
        path = Path(name)
        try:
            text = path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError) as exc:
            print(f"error: cannot read {name}: {exc}", file=sys.stderr)
            return 2
        findings = scan_text(text, allow, forbidden)
        if source_numbers is not None:
            numbers = PARA_RE.findall(text)
            if numbers != source_numbers:
                findings.append("paragraph markers differ from source")
            elif not source_numbers and len(_blocks(text)) != source_blocks:
                findings.append(
                    f"paragraph block count differs from source: "
                    f"{len(_blocks(text))} vs {source_blocks}"
                )
            if IMAGE_RE.findall(text) != source_images:
                findings.append("[IMAGE] markers differ from source")
            elif (source_anchors and numbers == source_numbers
                  and _image_anchors(text) != source_anchors):
                findings.append("[IMAGE] paragraph anchors differ from source")
        results[name] = findings
        if findings:
            exit_code = 1

    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
    else:
        for name, findings in results.items():
            if findings:
                print(f"{name}: {len(findings)} finding(s)")
                for finding in findings:
                    print(f"  - {finding}")
            else:
                print(f"{name}: clean")
    return exit_code


if __name__ == "__main__":
    # Windows pipes otherwise use the locale's code page, which can lose Persian.
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(main())
