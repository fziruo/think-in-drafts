"""Run in a checkout with python -m unittest discover -s tests -v."""

import importlib.util
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
import xml.etree.ElementTree as ET
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "think-in-drafts"


class PackageTests(unittest.TestCase):
    def test_local_links_and_reachable_references(self):
        reached = set()
        pending = [SKILL / "SKILL.md"]
        while pending:
            src = pending.pop()
            if src in reached:
                continue
            reached.add(src)
            for link in re.findall(r"\]\(([^)]+)\)", src.read_text("utf8")):
                dst = (src.parent / link).resolve()
                self.assertTrue(dst.is_relative_to(SKILL) and dst.is_file(), link)
                if dst.suffix == ".md":
                    pending.append(dst)
        self.assertEqual(reached, set(SKILL.rglob("*.md")))
        for link in re.findall(r"\]\(([^)]+)\)", (ROOT / "README.md").read_text("utf8")):
            self.assertTrue((ROOT / link).exists(), link)

    def test_portability(self):
        local = re.compile(
            r"(?i)(?:[a-z]:[\\/](?:users|documents)|/(?:users|home)/[^/\s]+/|"
            r"[\w.+-]+@[\w.-]+\.[a-z]{2,}|(?<!\d)1[3-9]\d{9}(?!\d))"
        )
        for file in [ROOT / "README.md", ROOT / "overview.svg", *SKILL.rglob("*")]:
            if file.is_file() and "__pycache__" not in file.parts:
                self.assertIn(file.suffix, {".py", ".drawio", ".svg", ".md", ".yaml"})
                self.assertNotRegex(file.read_text("utf8"), local, file.name)

    def test_table_columns(self):
        for path in [ROOT / "README.md", *SKILL.rglob("*.md")]:
            in_table = False
            for num, line in enumerate(path.read_text("utf8").splitlines(), 1):
                if line.startswith("|"):
                    if in_table:
                        self.assertEqual(line.count("|"), cols, (path.name, num))
                    cols = line.count("|")
                    in_table = True
                else:
                    in_table = False

    def test_diagrams_and_preview(self):
        pages = ET.parse(SKILL / "assets/diagrams.drawio").findall("diagram")
        self.assertEqual(len(pages), 3)
        for page in pages:
            label = page.get("name")
            doc = (SKILL / "references/figures.md").read_text("utf8")
            self.assertIn(label, doc)
            cells = list(page.iter("mxCell"))
            ids = {c.get("id") for c in cells}
            self.assertEqual(len(ids), len(cells))
            for cell in cells:
                for attr in ("parent", "source", "target"):
                    if attr in cell.attrib:
                        self.assertIn(cell.get(attr), ids)
                if cell.get("edge"):
                    self.assertTrue(cell.get("source") and cell.get("target"))
        labels = [c.get("value") for c in pages[0].iter("mxCell") if c.get("value")]
        texts = [t.text for t in ET.parse(ROOT / "overview.svg").findall(".//{*}text")]
        self.assertCountEqual(texts, labels)


class ToolTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.tmp = Path(directory.name)

    def cli(self, name, *args, status=0):
        result = subprocess.run(
            [sys.executable, str(SKILL / "scripts" / (name + ".py")), *args],
            cwd=self.tmp, capture_output=True, encoding="utf8", timeout=20,
            env=dict(os.environ, PYTHONUTF8="1"),
        )
        self.assertEqual(result.returncode, status, result.stderr + result.stdout)
        return result.stdout

    def test_docx_revision_merge_and_normalization(self):
        ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
        body = f'''<document xmlns="{ns}" xmlns:w="{ns}">
        <body><p><r><t>Ａ Ｂ</t></r><del><r><t>removed</t></r></del></p>
        <tbl><tr><tc><tcPr><vMerge w:val="restart"/></tcPr>
        <p><r><t>team</t></r></p></tc></tr>
        <tr><tc><tcPr><vMerge/></tcPr></tc><tc><p><r><t>score</t></r></p></tc></tr></tbl>
        </body></document>'''
        f = self.tmp / "稿件.docx"
        with ZipFile(f, "w") as z:
            z.writestr("word/document.xml", body)
        saved = f.read_bytes()
        out = self.cli("locate_claim", f, "-k", "ab", "-k", "score")
        self.assertIn("Ａ Ｂ", out)
        self.assertNotIn("removed", out)
        self.assertIn("承接行1格1 team", out)
        self.assertEqual(self.cli("locate_claim", f, "-k", "team").count("team"), 1)
        self.assertEqual(saved, f.read_bytes())

    def test_invalid_docx(self):
        self.cli("locate_claim", "absent.docx", "-k", "score", status=1)

    def make_pdf(self, path, text):
        from pypdf import PdfWriter
        from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
        w = PdfWriter()
        page = w.add_blank_page(400, 400)
        if text:
            font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                                     NameObject("/Subtype"): NameObject("/Type1"),
                                     NameObject("/BaseFont"): NameObject("/Helvetica")})
            page[NameObject("/Resources")] = DictionaryObject({
                NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})
            })
            stream = DecodedStreamObject()
            stream.set_data(f"BT /F1 12 Tf 20 200 Td ({text}) Tj ET".encode())
            page[NameObject("/Contents")] = stream
        w.write(str(path))

    @unittest.skipUnless(importlib.util.find_spec("pypdf"), "pypdf optional")
    def test_pdf_diff_and_zip(self):
        a, b, z = (self.tmp / n for n in ("a.pdf", "b.pdf", "b.zip"))
        self.make_pdf(a, "case-123")
        self.make_pdf(b, "case-124")
        with ZipFile(z, "w") as archive:
            archive.write(b, "folder/b.pdf")
        out = self.cli("compare_guides", a, z, "--member", "b.pdf")
        self.assertIn("1 处差异", out)
        self.assertNotIn("case-", out)
        self.assertIn("case-", self.cli("compare_guides", a, b, "--show-context"))
        self.assertIn("未见差异", self.cli("compare_guides", a, a))
        self.cli("compare_guides", a, b, "--pages", "2", status=2)
        with ZipFile(z, "a") as archive:
            archive.write(a, "other/b.pdf")
        self.cli("compare_guides", a, z, "--member", "b.pdf", status=2)

    @unittest.skipUnless(importlib.util.find_spec("pypdf"), "pypdf optional")
    def test_unreadable_page_is_incomplete(self):
        empty = self.tmp / "blank.pdf"
        self.make_pdf(empty, "")
        self.cli("compare_guides", empty, empty, status=2)


if __name__ == "__main__":
    unittest.main()
