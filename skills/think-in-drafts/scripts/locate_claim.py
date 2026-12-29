"""只读检索 DOCX 正文和表格，按段落、表格行列出原文。"""

import argparse
import sys
import unicodedata
import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import BadZipFile, ZipFile


def normalize(text):
    return "".join(unicodedata.normalize("NFKC", text).casefold().split())


def locations(path):
    with ZipFile(path) as archive:
        root = ET.fromstring(archive.read("word/document.xml"))
    ns = root.tag.rpartition("}")[0] + "}"
    body = root.find(ns + "body")
    if body is None:
        raise ValueError("找不到 Word 正文")

    # 仅在正文的容器间向下查找，遇到下一层段落或表格时停止。
    block_tags = {ns + k for k in ("p", "tbl", "tr", "tc")}
    wrappers = {ns + k for k in ("sdt", "sdtContent", "customXml", "ins", "moveTo")}

    def blocks(parent):
        for node in parent:
            if node.tag in block_tags:
                yield node
            elif node.tag in wrappers:
                yield from blocks(node)

    skip = {ns + k for k in ("del", "moveFrom", "drawing", "pict", "object", "txbxContent")}

    def pieces(node):
        if node.tag in skip:
            return
        if node.tag == ns + "t":
            yield node.text or ""
        elif node.tag in (ns + "br", ns + "cr", ns + "tab"):
            yield " "
        else:
            for child in node:
                yield from pieces(child)

    def paragraph(node):
        return "".join(pieces(node)).strip()

    def grid_value(node, field, default):
        prop = node.find(f"{ns}{field[0]}/{ns}{field[1]}")
        return int(prop.get(ns + "val", default)) if prop is not None else default

    def table(node, label):
        previous = {}
        for row_no, row in enumerate(blocks(node), 1):
            if row.find(f"{ns}trPr/{ns}del") is not None:
                continue
            row_label = f"{label}行{row_no}"
            cells, nested, merged = [], [], {}
            col = grid_value(row, ("trPr", "gridBefore"), 0)
            for cell_no, cell in enumerate(blocks(row), 1):
                if cell.find(f"{ns}tcPr/{ns}cellDel") is not None:
                    continue
                start = col
                col += grid_value(cell, ("tcPr", "gridSpan"), 1)
                vert, horiz = [cell.find(f"{ns}tcPr/{ns}{m}") for m in ("vMerge", "hMerge")]
                # 责任方常在前几行的合并起始格。续格只显示来源，不重复计入命中。
                if vert is not None and vert.get(ns + "val") != "restart":
                    hint = previous.get(start, "〔上接合并格〕")
                    merged[start] = hint
                    cells.append(("", hint))
                    continue
                if horiz is not None and horiz.get(ns + "val") != "restart":
                    cells.append(("", ""))
                    continue
                lines = []
                inner_no = 0
                for block in blocks(cell):
                    if block.tag == ns + "p":
                        lines.append(paragraph(block))
                    elif block.tag == ns + "tbl":
                        inner_no += 1
                        nested.append((block, f"{row_label}格{cell_no}/表{inner_no}"))
                value = " ".join(filter(None, lines))
                cells.append((value, value))
                if vert is not None:
                    brief = value[:32] + ("…" if len(value) > 32 else "")
                    merged[start] = f"〔承接行{row_no}格{cell_no} {brief}〕"
            previous = merged
            yield row_label, cells
            for inner, inner_label in nested:
                yield from table(inner, inner_label)

    para_no = table_no = 0
    for block in blocks(body):
        if block.tag == ns + "p":
            para_no += 1
            value = paragraph(block)
            yield f"段{para_no}", [(value, value)]
        elif block.tag == ns + "tbl":
            table_no += 1
            yield from table(block, f"表{table_no}")


def main():
    parser = argparse.ArgumentParser(
        add_help=False, usage="%(prog)s 文件1.docx [文件2.docx ...] -k 关键词1 [-k 关键词2 ...]",
        description="在 DOCX 正文段落和表格行中查找关键词，逐文件列出命中原文。只读，不判断是否合规。",
        epilog="编号按正文结构计数，含空段，非页码或题注编号。跳过删除文字，纵向合并的续格仅提示来源，不重复匹配。"
               "不查页眉页脚、批注、文本框、图片或脚注，不解析旧版 .doc。")
    parser.add_argument("-h", "--help", action="help", help="显示帮助并退出")
    parser.add_argument("files", nargs="+", type=Path, metavar="文件.docx", help="一个或多个本地 Word 文件")
    parser.add_argument("-k", action="append", required=True, metavar="关键词",
                        help="可重复，任一命中即可。忽略空白、全半角和英文大小写，不跨单元格匹配")
    args = parser.parse_args()
    keys = set(map(normalize, args.k))
    if "" in keys:
        parser.error("关键词不能为空或仅含空白")
    failed = False
    for path in args.files:
        print(f"\n【{path}】")
        count = 0
        try:
            for label, cells in locations(path):
                if any(key in text for text in (normalize(raw) for raw, _ in cells) for key in keys):
                    count += 1
                    print(f"[{label}] " + " | ".join(display for _, display in cells))
            print(f"共命中 {count} 处（同一段或同一行只计一次）")
        except (BadZipFile, OSError, KeyError, ET.ParseError, ValueError, RuntimeError) as exc:
            failed = True
            print(f"无法读取 {path}，请检查是否为有效、未加密的 DOCX 文件。{exc}", file=sys.stderr)
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
