"""逐物理页比较两份本地 PDF 的可提取文字。只读，不解压到磁盘。"""

import argparse
import difflib
import io
import logging
import re
import sys
import zipfile
from pathlib import Path


def page_numbers(spec, last):
    if spec is None:
        return range(1, last + 1)
    result = set()
    for item in spec.split(","):
        m = re.fullmatch(r"([1-9][0-9]*)(?:-([1-9][0-9]*))?", item.strip())
        if not m:
            raise ValueError("页码格式应为 1,23-25")
        start, stop = int(m[1]), int(m[2] or m[1])
        if not start <= stop <= last:
            raise ValueError(f"页码倒序或超出范围 1–{last}")
        result.update(range(start, stop + 1))
    return sorted(result)


def member_names(entry):
    yield entry.filename
    if not entry.flag_bits & 0x800:
        try:
            yield entry.filename.encode("cp437").decode("gb18030")
        except UnicodeError:
            pass


def second_reader(path, member, reader):
    if path.suffix.lower() == ".pdf" and member is None:
        return reader(path)
    if path.suffix.lower() != ".zip" or not member or not member.strip():
        raise ValueError("第二项限 PDF 或 ZIP，且仅 ZIP 必须指定 --member")
    with zipfile.ZipFile(path) as archive:
        matches = [entry for entry in archive.infolist()
                   if entry.filename.lower().endswith(".pdf")
                   and any(member in name.rsplit("/", 1)[-1] for name in member_names(entry))]
        if len(matches) != 1:
            raise ValueError(f"ZIP 中匹配到 {len(matches)} 个 PDF，需要唯一匹配")
        return reader(io.BytesIO(archive.read(matches[0])))


def extract(page, ignore, patterns):
    lines = (page.extract_text() or "").splitlines()
    keep = [line for line in lines if line not in ignore
            and not any(pattern.fullmatch(line) for pattern in patterns)]
    return "".join("".join(line.split()) for line in keep), len(lines) - len(keep)


def reflow_hint(pages_a, pages_b):
    # 只为连续、完整且可读的区间提示重排。保留上面的原始页定位。
    if "".join(pages_a) == "".join(pages_b):
        print("所选连续页拼接后提取文字相同。若逐页有差异，可能是重新分页。")
        return
    print("所选连续页拼接后提取文字仍有差异。")
    for i, a in enumerate(pages_a):
        for j in (i - 1, i + 1):
            if 0 <= j < len(pages_b) and len(a) >= 40 and a == pages_b[j] and a != pages_b[i]:
                print("相邻页出现相同整页文字，可能有顺延或重复，请回到物理页核对。")
                return


def snippet(s, left, right):
    change = s[left:right]
    if len(change) > 40:
        change = change[:20] + "…" + change[-20:]
    return s[max(0, left - 12):left] + "【" + change + "】" + s[right:right + 12]


def compare(args):
    if args.first.suffix.lower() != ".pdf":
        raise ValueError("第一项必须为独立 PDF")
    try:
        from pypdf import PdfReader
    except ImportError:
        print('PDF 比对需要 pypdf，请运行 python -m pip install "pypdf>=6,<7"', file=sys.stderr)
        return 2
    try:
        patterns = [re.compile(p) for p in args.ignore_regex]
    except re.error as exc:
        raise ValueError(f"无效的整行正则表达式 {exc}") from exc
    a, b = PdfReader(args.first), second_reader(args.second, args.member, PdfReader)
    na, nb = len(a.pages), len(b.pages)
    if not na or not nb:
        raise ValueError("存在空文档")
    pages = page_numbers(args.pages, max(na, nb))
    print(f"物理页数 A={na}，B={nb}。仅比较去空白后的提取文字。")
    print("水印、页脚和排版差异仅作线索。请核对页序、原图、版本来源及效力。")
    incomplete = na != nb
    if incomplete:
        print("页数不同，可能错位。")
    selected_a, selected_b = [], []
    readable = True
    for n in pages:
        if n > min(na, nb):
            readable = False
            print(f"第 {n} 页 缺页，无法比较")
            continue
        pair = (a.pages[n - 1], b.pages[n - 1])
        (x, nx), (y, ny) = (extract(page, args.ignore_line, patterns) for page in pair)
        if args.ignore_line or patterns:
            print(f"第 {n} 页 过滤整行 A={nx}，B={ny}")
        if args.reflow:
            selected_a.append(x)
            selected_b.append(y)
        if not x or not y:
            print(f"第 {n} 页 无可比较文本，请检查扫描件或 OCR")
            readable = False
            incomplete = True
            continue
        if any(len(s) < 80 and len(page.images) for page, s in zip(pair, (x, y))):
            print(f"第 {n} 页 有图像且文字稀少，可能仅提取到水印或页码，须人工核验")
            readable = False
            incomplete = True
            if x == y:
                continue
        if x == y:
            print(f"第 {n} 页 提取文字未见差异，图像和扫描内容仍需核验")
            continue
        ops = [op for op in difflib.SequenceMatcher(None, x, y, autojunk=False).get_opcodes()
               if op[0] != "equal"]
        print(f"第 {n} 页 {len(ops)} 处差异线索")
        if args.show_context:
            for _, i, j, k, l in ops[:20]:
                print(f"  A {snippet(x, i, j)}\n  B {snippet(y, k, l)}")
            if len(ops) > 20:
                print("  仅显示前 20 处，请核对原页")
    if args.reflow:
        if readable and len(pages) > 1 and pages[-1] - pages[0] + 1 == len(pages):
            reflow_hint(selected_a, selected_b)
        else:
            print("缺少连续且可读的多页区间，不推断重排。")
    return 2 if incomplete else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__, add_help=False,
                                     epilog="完成比较返回 0（含发现差异），缺页、无文本或出错返回 2。")
    parser.add_argument("-h", "--help", action="help", help="显示帮助")
    parser.add_argument("first", type=Path, metavar="A", help="独立 PDF")
    parser.add_argument("second", type=Path, metavar="B", help="另一个 PDF 或 ZIP")
    parser.add_argument("--member", metavar="子串", help="ZIP 内 PDF 文件名子串，须唯一匹配")
    parser.add_argument("--pages", metavar="页码", help="从 1 起的物理页码，例如 1,23-25，默认全部")
    parser.add_argument("--ignore-line", action="append", default=[], metavar="全文",
                        help="两边均忽略完全匹配的整行，含首尾空白。可重复，默认不过滤")
    parser.add_argument("--show-context", action="store_true",
                        help="输出差异前后各至多 12 字，可能含敏感信息，默认只报数量")
    parser.add_argument("--ignore-regex", action="append", default=[], metavar="模式",
                        help="按正则表达式匹配整行后忽略，可重复。只用已核实的页眉页脚模式")
    parser.add_argument("--reflow", action="store_true", help="对连续多页追加拼接文字比较和相邻页错位提示")
    args = parser.parse_args()
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    try:
        return compare(args)
    except ValueError as exc:
        print(f"参数或数据错误 {exc}", file=sys.stderr)
    except Exception as exc:
        print(f"读取或提取失败（{type(exc).__name__}），请核对路径、格式与加密状态", file=sys.stderr)
    return 2


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
