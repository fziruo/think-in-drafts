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
                if link.startswith("https://") and "cases" in src.parts:
                    continue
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
        for bar in ["activity3", "activity4"]:
            self.assertIn("dashed=1", pages[2].find(f".//mxCell[@id='{bar}']").get("style"))
        self.assertIsNotNone(pages[2].find(".//mxCell[@source='activity2'][@target='activity3']"))
        for page in pages:
            for vertex in page.findall(".//mxCell[@vertex='1']"):
                if vertex.get("value"):
                    self.assertIn("fontFamily=", vertex.get("style"))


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

    def test_all_keys_across_cells_and_vertical_inheritance(self):
        f = self.tmp / "多条件.docx"
        rows = "".join(f"""
            <tr><tc><tcPr><vMerge w:val="restart"/></tcPr>
            <p><t>{'甲' * 32}{name}</t></p></tc><tc><p><t>规模</t></p></tc></tr>
            <tr><tc><tcPr><vMerge/></tcPr></tc><tc><p><t>时延</t></p></tc></tr>"""
                       for name in ("东区", "西区"))
        with ZipFile(f, "w") as z:
            z.writestr("word/document.xml",
                       f'<document xmlns="urn:w" xmlns:w="urn:w"><body><tbl>{rows}</tbl></body></document>')
        result = self.cli("locate_claim", f, "-k", "东区", "-k", "时延", "--all")
        self.assertIn("[表1行2]", result)
        self.assertEqual(result.count("[表"), 1)
        for key in ("承接行", "东区时延", "东区规模"):
            self.assertIn("命中 0", self.cli("locate_claim", f, "-k", key, "--all"))
        self.assertIn("命中 1", self.cli("locate_claim", f, "-k", "东区"))

    def test_optional_comments(self):
        f = self.tmp / "意见.docx"
        with ZipFile(f, "w") as z:
            z.writestr("word/document.xml", """<document xmlns="urn:w" xmlns:w="urn:w"><body>
                <p><commentRangeStart w:id="4"/><t>正文</t></p>
                <p><commentRangeEnd w:id="4"/><commentReference w:id="4"/></p></body></document>""")
            z.writestr("word/comments.xml", """<comments xmlns="urn:w" xmlns:w="urn:w">
                <comment w:id="4"><p><t>核对成本</t></p></comment>
                <comment w:id="9"><p><t>核对责任</t></p></comment></comments>""")
        before = f.read_bytes()
        self.assertIn("命中 0", self.cli("locate_claim", f, "-k", "核对"))
        out = self.cli("locate_claim", f, "-k", "核对", "--include-comments")
        self.assertIn("批注4 · 段1、段2", out)
        self.assertIn("批注9 · 未定位", out)
        self.assertIn("命中 0", self.cli("locate_claim", f, "-k", "核对", "-k", "正文",
                                        "--all", "--include-comments"))
        self.assertEqual(before, f.read_bytes())

    def test_no_optional_dependency_and_utf8(self):
        for name, args, code, term in [
            ("compare_guides", ["--help"], 0, "物理页"),
            ("compare_guides", ["a.pdf", "b.pdf"], 2, "pip install"),
            ("locate_claim", ["𠀀.docx", "-k", "核"], 1, "𠀀.docx"),
        ]:
            r = subprocess.run([sys.executable, "-S", str(SKILL / "scripts" / (name + ".py")), *args],
                               capture_output=True, encoding="utf8", timeout=20, cwd=self.tmp,
                               env=dict(os.environ, PYTHONIOENCODING="gbk"))
            self.assertEqual(r.returncode, code)
            self.assertIn(term, r.stdout + r.stderr)
            self.assertNotIn("Traceback", r.stderr)

    def make_pdf(self, path, text):
        from pypdf import PdfWriter
        w = PdfWriter()
        for value in text if isinstance(text, list) else [text]:
            page = w.add_blank_page(400, 400)
            self.add_text(page, value)
        w.write(str(path))

    @staticmethod
    def add_text(page, text):
        from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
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

    @unittest.skipUnless(importlib.util.find_spec("pypdf"), "pypdf optional")
    def test_zip_encodings(self):
        pdf, z = self.tmp / "a.pdf", self.tmp / "a.zip"
        self.make_pdf(pdf, "same")
        name = "申报指南.pdf"
        raw = name.encode("gb18030")
        placeholder = "a" * (len(raw) - 4) + ".pdf"
        for file, legacy in [(name, False), (placeholder, True)]:
            with ZipFile(z, "w") as archive:
                archive.write(pdf, "dir/" + file)
            if legacy:
                z.write_bytes(z.read_bytes().replace(placeholder.encode(), raw))
            before = z.read_bytes()
            for key in (name, ".pdf"):
                self.assertIn("未见差异", self.cli("compare_guides", pdf, z, "--member", key))
            self.cli("compare_guides", pdf, z, "--member", "缺失", status=2)
            self.assertEqual(before, z.read_bytes())

    @unittest.skipUnless(importlib.util.find_spec("pypdf"), "pypdf optional")
    def test_header_filter_and_reflow(self):
        a, b = self.tmp / "a.pdf", self.tmp / "b.pdf"
        self.make_pdf(a, ["page1", "page1 limit90"])
        self.make_pdf(b, ["page2", "page2 limit91"])
        out = self.cli("compare_guides", a, b, "--ignore-regex", "page[0-9]", "--reflow", status=2)
        self.assertIn("A=1，B=1", out)
        self.assertIn("A=0，B=0", out)
        self.assertIn("差异线索", out)
        self.assertIn("不推断重排", out)
        self.cli("compare_guides", a, b, "--ignore-regex", "(", status=2)
        self.make_pdf(a, ["abc", "def"])
        self.make_pdf(b, ["abcd", "ef"])
        out = self.cli("compare_guides", a, b, "--reflow")
        self.assertIn("拼接后提取文字相同", out)
        self.assertIn("差异线索", out)
        self.make_pdf(b, ["abcd", "eg"])
        self.assertIn("仍有差异", self.cli("compare_guides", a, b, "--reflow"))

    @unittest.skipUnless(importlib.util.find_spec("pypdf"), "pypdf optional")
    def test_shift_and_missing_page(self):
        a, b = self.tmp / "a.pdf", self.tmp / "b.pdf"
        self.make_pdf(a, ["a" * 50, "b" * 50, "c" * 50])
        self.make_pdf(b, ["x" * 50, "a" * 50, "b" * 50])
        self.assertIn("可能有顺延", self.cli("compare_guides", a, b, "--reflow"))
        self.assertIn("不推断重排", self.cli("compare_guides", a, b, "--reflow", "--pages", "1,3"))
        self.make_pdf(b, ["a" * 50, "b" * 50])
        self.assertIn("缺页", self.cli("compare_guides", a, b, "--reflow", status=2))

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
