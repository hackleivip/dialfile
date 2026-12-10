"""表格引擎：XLSX / XLS / ODS / CSV / TSV / JSON / HTML / Markdown。"""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

from ..registry import Option, converter

SHEET_OPTIONS = (
    Option("sheet", "工作表", "text", "", help="名称或序号；留空取第一个"),
    Option("delimiter", "CSV 分隔符", "text", ",",
           help="输出 CSV/TSV 时的分隔符"),
    Option("encoding", "文本编码", "select", "auto",
           choices=(("auto", "自动识别"), ("utf-8", "UTF-8"), ("gbk", "GBK"),
                    ("big5", "Big5"), ("cp949", "CP949"), ("latin-1", "Latin-1"))),
    Option("header", "首行是表头", "bool", True),
    Option("all_sheets", "导出全部工作表", "bool", False,
           help="导出为 JSON/XLSX 时合并所有表"),
)

NATIVE_SHEET = ["xlsx", "xlsm", "xltx", "xltm", "csv", "tsv", "json", "jsonl",
                "ndjson", "yaml", "yml", "toml", "xml"]

# 这些格式本身更像文本/标记语言，只是"也可能含表格"。
# 代价调高，让文本引擎在有对应路线时优先；只有在表格引擎是唯一通路时才用。
AMBIGUOUS_SHEET = ["html", "htm", "md", "markdown", "txt"]


# --------------------------------------------------------------------------
# 读取为行
# --------------------------------------------------------------------------

def read_rows(path: Path, opts: dict | None = None) -> list[list]:
    opts = opts or {}
    ext = path.suffix.lower().lstrip(".")
    if ext in ("xlsx", "xlsm", "xltx", "xltm"):
        return _read_xlsx(path, opts)
    if ext in ("csv", "tsv", "txt", "prn"):
        return _read_delimited(path, opts, "\t" if ext == "tsv" else None)
    if ext in ("json",):
        return _read_json(path)
    if ext in ("jsonl", "ndjson"):
        return _read_jsonl(path)
    if ext in ("yaml", "yml"):
        import yaml
        data = yaml.safe_load(_read_text(path, opts))
        return _normalize(data)
    if ext == "toml":
        import tomllib
        data = tomllib.loads(_read_text(path, opts))
        return _normalize(data)
    if ext == "xml":
        import xmltodict
        data = xmltodict.parse(_read_text(path, opts))
        return _normalize(data)
    if ext in ("html", "htm"):
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(_read_text(path, opts), "lxml")
        rows = []
        for t in soup.find_all("table"):
            for tr in t.find_all("tr"):
                cells = [c.get_text(" ", strip=True)
                         for c in tr.find_all(["td", "th"])]
                if cells:
                    rows.append(cells)
            rows.append([])
        return rows or [[""]]
    if ext in ("md", "markdown"):
        return _read_md_table(_read_text(path, opts))
    if ext == "ods":
        return _read_ods(path, opts)
    # 兜底当 CSV
    return _read_delimited(path, opts, None)


def _read_text(path: Path, opts: dict) -> str:
    from .document import read_text
    return read_text(path, opts)


def _read_xlsx(path: Path, opts: dict) -> list[list]:
    from openpyxl import load_workbook
    wb = load_workbook(str(path), data_only=True, read_only=True)
    try:
        sel = str(opts.get("sheet") or "").strip()
        if opts.get("all_sheets"):
            out = []
            for ws in wb.worksheets:
                out.append([f"# {ws.title}"])
                for r in ws.iter_rows(values_only=True):
                    out.append(list(r))
                out.append([])
            return out
        ws = None
        if sel:
            if sel in wb.sheetnames:
                ws = wb[sel]
            elif sel.isdigit() and 1 <= int(sel) <= len(wb.sheetnames):
                ws = wb[wb.sheetnames[int(sel) - 1]]
        if ws is None:
            ws = wb.worksheets[0]
        return [list(r) for r in ws.iter_rows(values_only=True)]
    finally:
        wb.close()


def _read_ods(path: Path, opts: dict) -> list[list]:
    """ODS 读取：直接解析 content.xml（不依赖 LibreOffice）。"""
    import zipfile
    from lxml import etree
    ns = {
        "table": "urn:oasis:names:tc:opendocument:xmlns:table:1.0",
        "text": "urn:oasis:names:tc:opendocument:xmlns:text:1.0",
        "office": "urn:oasis:names:tc:opendocument:xmlns:office:1.0",
    }
    with zipfile.ZipFile(path) as zf:
        try:
            raw = zf.read("content.xml")
        except KeyError:
            raise RuntimeError("不是有效的 ODS 文件（缺少 content.xml）")
    root = etree.fromstring(raw)
    out: list[list] = []
    tables = root.iter(f"{{{ns['table']}}}table")
    sel = str(opts.get("sheet") or "").strip()
    for t in tables:
        name = t.get(f"{{{ns['table']}}}name") or ""
        if sel and sel not in (name,):
            continue
        for row in t.iter(f"{{{ns['table']}}}table-row"):
            cells: list = []
            for c in row.iter(f"{{{ns['table']}}}table-cell"):
                rep = int(c.get(f"{{{ns['table']}}}number-columns-repeated") or 1)
                vtype = c.get(f"{{{ns['office']}}}value-type")
                if vtype == "float":
                    val = c.get(f"{{{ns['office']}}}value")
                    try:
                        f = float(val)
                        val = int(f) if f == int(f) else f
                    except (TypeError, ValueError):
                        pass
                else:
                    ps = c.findall(f"{{{ns['text']}}}p")
                    val = "\n".join("".join(p.itertext()) for p in ps)
                # 末尾的重复空单元格要裁掉
                cells.extend([val] * min(rep, 1024))
            while cells and (cells[-1] is None or cells[-1] == ""):
                cells.pop()
            if cells:
                out.append(cells)
        if sel:
            break
    return out or [[""]]


def _read_delimited(path: Path, opts: dict, delim: str | None) -> list[list]:
    text = _read_text(path, opts)
    if delim is None:
        delim = str(opts.get("delimiter") or ",")
    if not delim:
        delim = ","
    reader = csv.reader(io.StringIO(text), delimiter=delim)
    return [list(r) for r in reader]


def _read_json(path: Path) -> list[list]:
    data = json.loads(_read_text(path, {}))
    return _normalize(data)


def _read_jsonl(path: Path) -> list[list]:
    rows = []
    for line in _read_text(path, {}).splitlines():
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    return _normalize(rows)


def _read_md_table(text: str) -> list[list]:
    rows = []
    for line in text.splitlines():
        s = line.strip()
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if all(set(c) <= set("-: ") and c for c in cells):
            continue  # 分隔行
        rows.append(cells)
    return rows or [[""]]


def _normalize(data) -> list[list]:
    """把任意 JSON/YAML 结构摊平成表格。"""
    if data is None:
        return [[""]]
    if isinstance(data, dict):
        # 优先找里面的数组
        for v in data.values():
            if isinstance(v, list) and v and isinstance(v[0], (dict, list)):
                return _normalize(v)
        return [[k, _cell(v)] for k, v in data.items()]
    if isinstance(data, list):
        if not data:
            return [[""]]
        if all(isinstance(x, dict) for x in data):
            cols: list[str] = []
            for x in data:
                for k in x:
                    if k not in cols:
                        cols.append(k)
            out = [cols]
            for x in data:
                out.append([_cell(x.get(c)) for c in cols])
            return out
        if all(isinstance(x, (list, tuple)) for x in data):
            return [list(x) for x in data]
        return [[_cell(x)] for x in data]
    return [[_cell(data)]]


def _cell(v):
    if v is None:
        return ""
    if isinstance(v, (dict, list)):
        return json.dumps(v, ensure_ascii=False)
    return v


# --------------------------------------------------------------------------
# 写入
# --------------------------------------------------------------------------

def write_rows(rows: list[list], dst: Path, opts: dict | None = None) -> None:
    opts = opts or {}
    ext = dst.suffix.lower().lstrip(".")
    if ext in ("xlsx", "xlsm"):
        from openpyxl import Workbook
        wb = Workbook()
        ws = wb.active
        for r in rows:
            ws.append([_xlsx_cell(c) for c in r])
        # 简单列宽自适应
        for col in ws.columns:
            width = max((len(str(c.value or "")) for c in col[:200]), default=8)
            ws.column_dimensions[col[0].column_letter].width = min(60, max(8, width + 2))
        wb.save(dst)
        return
    if ext in ("csv", "tsv", "txt", "prn"):
        delim = "\t" if ext == "tsv" else str(opts.get("delimiter") or ",")
        if ext in ("txt", "prn"):
            delim = "\t"
        with dst.open("w", newline="", encoding="utf-8-sig") as fh:
            csv.writer(fh, delimiter=delim or ",").writerows(
                [[_cell(c) for c in r] for r in rows])
        return
    if ext == "json":
        header = rows[0] if rows else []
        body = rows[1:] if len(rows) > 1 else []
        if opts.get("header", True) and header and all(isinstance(h, str) for h in header):
            data = [dict(zip(header, [_cell(c) for c in r])) for r in body]
        else:
            data = [[_cell(c) for c in r] for r in rows]
        dst.write_text(json.dumps(data, ensure_ascii=False, indent=2,
                                  default=str), encoding="utf-8")
        return
    if ext in ("jsonl", "ndjson"):
        header = rows[0] if rows else []
        body = rows[1:] if len(rows) > 1 else []
        lines = []
        for r in body:
            if opts.get("header", True) and header:
                lines.append(json.dumps(dict(zip(header, [_cell(c) for c in r])),
                                        ensure_ascii=False, default=str))
            else:
                lines.append(json.dumps([_cell(c) for c in r], ensure_ascii=False,
                                        default=str))
        dst.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return
    if ext in ("yaml", "yml"):
        import yaml
        header = rows[0] if rows else []
        body = rows[1:] if len(rows) > 1 else []
        if opts.get("header", True) and header:
            data = [dict(zip(header, [_cell(c) for c in r])) for r in body]
        else:
            data = [[_cell(c) for c in r] for r in rows]
        dst.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False),
                       encoding="utf-8")
        return
    if ext == "toml":
        import tomli_w
        header = rows[0] if rows else []
        body = rows[1:] if len(rows) > 1 else []
        if opts.get("header", True) and header:
            data = {"rows": [dict(zip(header, [_cell(c) for c in r])) for r in body]}
        else:
            data = {"rows": [[_cell(c) for c in r] for r in rows]}
        dst.write_bytes(tomli_w.dumps(data).encode("utf-8"))
        return
    if ext == "xml":
        import xmltodict
        header = rows[0] if rows else []
        body = rows[1:] if len(rows) > 1 else []
        recs = []
        for r in body:
            if header and all(isinstance(h, str) for h in header):
                recs.append({str(h): _cell(c) for h, c in zip(header, r)})
            else:
                recs.append({"col": [_cell(c) for c in r]})
        dst.write_text(xmltodict.unparse({"rows": {"row": recs}}, pretty=True),
                       encoding="utf-8")
        return
    if ext in ("html", "htm"):
        out = ["<table>"]
        for i, r in enumerate(rows):
            tag = "th" if i == 0 and opts.get("header", True) else "td"
            out.append("<tr>" + "".join(
                f"<{tag}>{_esc(_cell(c))}</{tag}>" for c in r) + "</tr>")
        out.append("</table>")
        from .document import _wrap_html
        dst.write_text(_wrap_html("".join(out), dst.stem), encoding="utf-8")
        return
    if ext in ("md", "markdown"):
        if not rows:
            dst.write_text("", encoding="utf-8")
            return
        out = ["| " + " | ".join(_cell(c) for c in rows[0]) + " |",
               "|" + "---|" * len(rows[0])]
        for r in rows[1:]:
            out.append("| " + " | ".join(_cell(c).replace("|", "\\|")
                                         for c in r) + " |")
        dst.write_text("\n".join(out) + "\n", encoding="utf-8")
        return
    if ext == "ods":
        from .ods import write_ods
        write_ods(rows, dst, str(opts.get("sheet") or "Sheet1"))
        return
    if ext == "pdf":
        _rows_to_pdf(rows, dst, opts)
        return
    raise RuntimeError(f"不支持输出为 {ext}")


def _xlsx_cell(v):
    if v is None:
        return None
    if isinstance(v, (str, int, float, bool)):
        return v
    return _cell(v)


def _esc(s) -> str:
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _rows_to_pdf(rows, dst: Path, opts: dict) -> None:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A3, A4, LETTER, LEGAL, landscape
    from reportlab.lib.units import mm
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle

    from .document import _register_cjk_font
    sizes = {"a4": A4, "letter": LETTER, "a3": A3, "legal": LEGAL}
    page = sizes.get(str(opts.get("page_size") or "a4"), A4)
    try:
        margin = float(opts.get("margin") or 12) * mm
    except (TypeError, ValueError):
        margin = 12 * mm
    doc = SimpleDocTemplate(str(dst), pagesize=landscape(page),
                            leftMargin=margin, rightMargin=margin,
                            topMargin=margin, bottomMargin=margin)
    font = _register_cjk_font()
    data = [[str(_cell(c)) for c in r] for r in rows] or [[""]]
    ncols = max(len(r) for r in data)
    data = [r + [""] * (ncols - len(r)) for r in data]
    t = Table(data, repeatRows=1)
    t.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), font),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cccccc")),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f0f0f5")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 3),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3),
    ]))
    doc.build([t])


# --------------------------------------------------------------------------
# 主转换
# --------------------------------------------------------------------------

SHEET_TARGETS = ["xlsx", "xlsm", "csv", "tsv", "json", "jsonl", "ndjson",
                 "yaml", "yml", "toml", "xml", "html", "htm", "md", "markdown",
                 "txt", "ods", "pdf"]


def convert_sheet(src: Path, dst: Path, opts: dict) -> None:
    rows = read_rows(src, opts)
    write_rows(rows, dst, opts)


converter(NATIVE_SHEET, SHEET_TARGETS, engine="openpyxl", cost=1.0,
          label="表格转换", options=SHEET_OPTIONS)(convert_sheet)

converter(AMBIGUOUS_SHEET, SHEET_TARGETS, engine="openpyxl", cost=3.0,
          label="文本中的表格 → 表格", options=SHEET_OPTIONS)(convert_sheet)

# ODS 读取
converter(["ods"], SHEET_TARGETS, engine="openpyxl", cost=1.5,
          label="ODS 表格转换", options=SHEET_OPTIONS)(convert_sheet)

# LibreOffice 兜底（XLS/XLSB/Numbers/ET 等）
_LO_SHEET = ["xls", "xlsb", "xlt", "fods", "ots", "numbers", "et", "ett",
             "dif", "sylk", "omv", "prn"]
converter(_LO_SHEET, ["xlsx", "ods", "csv", "tsv", "pdf", "html", "xls"],
          engine="libreoffice", cost=4.0,
          label="LibreOffice 表格转换", options=SHEET_OPTIONS)(
    lambda src, dst, opts: __import__(
        "filee.engines.document", fromlist=["office_convert"]
    ).office_convert(src, dst, opts))
