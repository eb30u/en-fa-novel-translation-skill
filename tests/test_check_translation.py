#!/usr/bin/env python3
"""Tests for scripts/check_translation.py. Run: python3 -m unittest discover tests"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from check_translation import scan, scan_text  # noqa: E402

SCRIPT = ROOT / "scripts" / "check_translation.py"
CLEAN = "[1] باران از صبح بند نیامده بود.\n\n[2] «ببخشین، نمی‌دونین گیلد کجاست؟»\n\n[3] ‹اگه اینو بلند بگم، می‌فهمه من کی‌ام.›\n"


class ScanTextTests(unittest.TestCase):
    def test_clean_text_has_no_findings(self):
        self.assertEqual(scan_text(CLEAN), [])

    def test_paragraph_gap(self):
        findings = scan_text("[1] یک.\n\n[3] سه.\n")
        self.assertTrue(any("not a clean sequence" in f for f in findings))

    def test_inline_numbers_and_bom(self):
        self.assertEqual(scan_text("\ufeff[7] امتیاز [99]\n[8] پایان."), [])
        for n in (7, 9):
            with self.subTest(n=n):
                result = scan_text(f"\ufeff[7] امتیاز [8]\n[{n}] پایان.")
                self.assertTrue(any("not a clean sequence" in f for f in result))

    def test_image_metadata_excluded_from_prose(self):
        marker = "[IMAGE: TODO-آدمکش-ي...png]"
        self.assertEqual(scan_text(f"شروع… {marker} پایان.", forbidden=["آدمکش"]), [])
        self.assertTrue(any("placeholder" in f for f in scan_text(f"{marker} TODO")))
        self.assertTrue(any("unbalanced []" in f for f in scan_text("[IMAGE: عکس\n[1] متن")))

    def test_scene_breaks_do_not_hide_unpaired_italics(self):
        self.assertEqual(scan_text("[3] ***\n\n***\n*صبر کن.*"), [])
        result = scan_text("***\n\n[2] ***\n*صبر کن.")
        self.assertEqual(result, ["unbalanced *italics* in block 2"])

    def test_reversed_and_crossed_quotes(self):
        for text in ("»سلام«", "›سلام‹", "«او گفت ‹سلام»›", "«الف»»ب«"):
            with self.subTest(text=text):
                self.assertIn("misordered guillemet", scan_text(text)[0])

    def test_multiblock_nested_quotes(self):
        self.assertEqual(scan_text("«گفتم ‹آره›.\n\nمگه نشنیدی؟»"), [])

    def test_arabic_yeh_kaf_and_straight_quote(self):
        findings = scan_text('يك "سلام" گفت.\n')
        self.assertTrue(any("Arabic yeh" in f for f in findings))
        self.assertTrue(any("Arabic kaf" in f for f in findings))
        self.assertTrue(any("straight quote" in f for f in findings))

    def test_unbalanced_brackets_ignore_markers(self):
        findings = scan_text("[1] [IMAGE: cover] او گفت «سلام.\n")
        self.assertTrue(any("unbalanced «»" in f for f in findings))
        self.assertFalse(any("unbalanced []" in f for f in findings))

    def test_zwnj_spacing(self):
        findings = scan_text("او می شود و کتاب ها را خواند .\n")
        self.assertTrue(any("می/نمی" in f for f in findings))
        self.assertTrue(any("«ها» separated" in f for f in findings))
        self.assertTrue(any("space before punctuation" in f for f in findings))

    def test_mixed_ellipsis(self):
        findings = scan_text("صبر کن… نه، صبر کن...\n")
        self.assertTrue(any("mixed ellipsis" in f for f in findings))

    def test_honorific_and_placeholder(self):
        findings = scan_text("تاناکا سان آمد. TODO\n")
        self.assertTrue(any("romaji honorific" in f for f in findings))
        self.assertTrue(any("placeholder" in f for f in findings))

    def test_latin_allowlist(self):
        self.assertTrue(any("leftover Latin" in f for f in scan_text("HP او کم شد.\n")))
        self.assertEqual(scan_text("HP او کم شد.\n", allow_latin={"HP"}), [])

    def test_forbidden_variant(self):
        findings = scan_text("او آدمکش بود.\n", forbidden=["آدمکش"])
        self.assertTrue(any("forbidden variant" in f for f in findings))


class CliTests(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            capture_output=True, encoding="utf-8",
            env={**os.environ, "PYTHONIOENCODING": "ascii"},
        )

    def test_bom_and_piped_utf8_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            fa = Path(tmp) / "فصل.md"
            src = Path(tmp) / "src.md"
            variants = Path(tmp) / "variants.txt"
            fa.write_text("[5] باد.", encoding="utf-8-sig")
            src.write_text("[5] Wind.", encoding="utf-8")
            variants.write_text("باد\n", encoding="utf-8-sig")
            self.assertEqual(scan(fa), [])
            result = self.run_cli("--json", "--source", str(src), "--forbidden", str(variants), str(fa))
            self.assertEqual(result.returncode, 1)
            self.assertEqual(json.loads(result.stdout)[str(fa)], ["forbidden variant «باد»: 1 occurrence(s)"])

    def test_invalid_utf8_is_io_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "نامعتبر.md"
            bad.write_bytes(b"\xff")
            for args in ([str(bad)], ["--source", str(bad), "fa"], ["--forbidden", str(bad), "fa"]):
                with self.subTest(args=args):
                    result = self.run_cli(*args)
                    self.assertEqual(result.returncode, 2)
                    self.assertIn("error: cannot read", result.stderr)
                    self.assertNotIn("Traceback", result.stderr)

    def test_image_anchors_with_inline_numbers_and_continuations(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "src.md"
            fa = Path(tmp) / "fa.md"
            src.write_text("[3] Points [99]\n[IMAGE: a]\n[4] End.", encoding="utf-8-sig")
            for target, message in [
                ("[3] امتیاز [۹۹] [IMAGE: a]\n[4] پایان.", ""),
                ("[3] امتیاز [۹۹]\n[4] [IMAGE: a] پایان.", "paragraph anchors differ"),
                ("[IMAGE: a]\n[3] امتیاز\n[4] پایان.", "paragraph anchors differ"),
                ("[3] امتیاز [IMAGE: b]\n[4] پایان.", "markers differ"),
                ("[3] امتیاز [IMAGE: a]", "paragraph markers differ"),
            ]:
                with self.subTest(target=target):
                    fa.write_text(target, encoding="utf-8")
                    result = self.run_cli("--source", str(src), str(fa))
                    self.assertEqual(result.returncode, int(bool(message)), result.stdout)
                    self.assertIn(message or "clean", result.stdout)

    def test_source_block_count_without_markers(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "src.md"
            fa = Path(tmp) / "fa.md"
            src.write_text("One.\n\nTwo.\n\nThree.\n", encoding="utf-8")
            fa.write_text("یک.\n\nدو.\n", encoding="utf-8")
            result = self.run_cli("--source", str(src), str(fa))
            self.assertEqual(result.returncode, 1)
            self.assertIn("block count differs", result.stdout)

    def test_json_output_and_clean_exit(self):
        with tempfile.TemporaryDirectory() as tmp:
            fa = Path(tmp) / "fa.md"
            fa.write_text(CLEAN, encoding="utf-8")
            result = self.run_cli("--json", str(fa))
            self.assertEqual(result.returncode, 0)
            self.assertEqual(json.loads(result.stdout), {str(fa): []})

    def test_forbidden_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            fa = Path(tmp) / "fa.md"
            variants = Path(tmp) / "variants.txt"
            fa.write_text("او آدمکش بود و از خاندان سلطنتی آمد.\n", encoding="utf-8")
            variants.write_text("# واریانت‌های ممنوع\nآدمکش\n\nخاندان سلطنتی\n", encoding="utf-8")
            result = self.run_cli("--forbidden", str(variants), str(fa))
            self.assertEqual(result.returncode, 1)
            self.assertIn("آدمکش", result.stdout)
            self.assertIn("خاندان سلطنتی", result.stdout)


if __name__ == "__main__":
    unittest.main()
