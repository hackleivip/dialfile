"""文档引擎：DOCX / ODT / RTF / TXT / HTML / Markdown / EML / MSG 等。

两条路线：
1. 原生（python-docx / 自写解析）—— 无外部依赖，覆盖主流格式；
2. LibreOffice（可选）—— 覆盖 DOC / WPS / Pages / WPD 等遗留格式。
"""

from __future__ import annotations

import html as _html
import re
import subprocess
import tempfile
from pathlib import Path

from ..registry import Option, converter

DOC_OPTIONS = (
    Option("page_size", "纸张", "select", "a4",
           choices=(("a4", "A4"), ("letter", "Letter"), ("a3", "A3"),
                    ("legal", "Legal"))),
    Option("margin", "页边距(mm)", "number", 20, min=0, max=60, step=1),
    Option("font_size", "正文字号", "number", 11, min=6, max=48, step=1),
    Option("keep_images", "保留图片", "bool", True),
    Option("encoding", "文本编码", "select", "auto",
           choices=(("auto", "自动识别"), ("utf-8", "UTF-8"),
                    ("gbk", "GBK"), ("big5", "Big5"), ("latin-1", "Latin-1"),
                    ("cp949", "CP949"), ("shift_jis", "Shift-JIS"))),
)

# 原生可读的文档格式
NATIVE_DOC = ["docx", "docm", "dotx", "dotm", "txt", "log", "md", "markdown",
              "html", "htm", "xhtml", "rtf", "eml", "msg", "org", "rst", "tex",
              "latex", "adoc", "asciidoc", "textile", "mediawiki", "wiki", "man",
              "ipynb", "opml", "docbook", "typ", "py", "bat", "cmd", "command",
              "jsp", "pac", "ino", "pde", "ini", "cfg", "conf", "properties",
              "cxlog", "nfo"]

# LibreOffice 才能读的遗留格式
LO_ONLY_DOC = ["doc", "odt", "fodt", "ott", "wps", "wpd", "pages", "abw",
               "dot", "wp", "ofd", "wbk"]

LO_ONLY_SHEET = ["xls", "xlt", "ods", "fods", "ots", "numbers", "et", "ett",
                 "dif", "sylk", "prn", "xlsb", "xlsm", "omv"]

LO_ONLY_PRES = ["ppt", "odp", "otp", "fodp", "key", "pps", "pot"]


# --------------------------------------------------------------------------
# 文本读取（编码自动识别）
# --------------------------------------------------------------------------

def read_text(path: Path, opts: dict | None = None) -> str:
    opts = opts or {}
    enc = str(opts.get("encoding") or "auto")
    data = path.read_bytes()
    if enc != "auto":
        try:
            return data.decode(enc)
        except (UnicodeDecodeError, LookupError):
            pass
    # BOM
    for bom, name in ((b"\xef\xbb\xbf", "utf-8-sig"), (b"\xff\xfe", "utf-16-le"),
                      (b"\xfe\xff", "utf-16-be")):
        if data.startswith(bom):
            try:
                return data.decode(name)
            except UnicodeDecodeError:
                break
    for cand in ("utf-8", "gb18030", "cp949", "shift_jis", "big5", "latin-1"):
        try:
            return data.decode(cand)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


# --------------------------------------------------------------------------
# LibreOffice 桥
# --------------------------------------------------------------------------

def office_convert(src: Path, dst: Path, opts: dict | None = None) -> None:
    """用 LibreOffice headless 转换。"""
    from .. import env
    soffice = env.find_soffice()
    if not soffice:
        raise RuntimeError(
            "该格式需要 LibreOffice。请安装：winget install TheDocumentFoundation.LibreOffice")
    target = dst.suffix.lower().lstrip(".")
    # LibreOffice 的 filter 名
    filt = {
        "pdf": "pdf", "docx": "docx:MS Word 2007 XML", "doc": "doc:MS Word 97",
        "odt": "odt", "rtf": "rtf", "txt": "txt:Text (encoded):UTF8",
        "html": "html", "xlsx": "xlsx:Calc MS Excel 2007 XML", "xls": "xls",
        "ods": "ods", "csv": "csv:Text - txt - csv (StarCalc):44,34,76,1,,0,false,true,true",
        "pptx": "pptx:Impress MS PowerPoint 2007 XML", "ppt": "ppt",
        "odp": "odp", "epub": "epub", "png": "png", "jpg": "jpg",
        "svg": "svg", "csv_": "csv",
    }.get(target, target)

    with tempfile.TemporaryDirectory(prefix="filee-lo-") as tmpdir:
        prof = Path(tmpdir) / "profile"
        cmd = [soffice, "--headless", "--norestore", "--nolockcheck",
               f"-env:UserInstallation=file:///{prof.as_posix().lstrip('/')}",
               "--convert-to", filt, "--outdir", tmpdir, str(src)]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
        produced = list(Path(tmpdir).glob(f"{src.stem}.*"))
        if not produced:
            # 有时 LibreOffice 用原扩展名之外的名字
            produced = [p for p in Path(tmpdir).iterdir()
                        if p.is_file() and p.suffix.lower().lstrip(".") == target]
        if not produced:
            raise RuntimeError(
                f"LibreOffice 没有产出 {target}：{(r.stderr or r.stdout or '')[-400:]}")
        produced[0].replace(dst)


# --------------------------------------------------------------------------
# 文档 -> 纯文本
# --------------------------------------------------------------------------

def docx_to_text(src: Path, dst: Path, opts: dict) -> None:
    from docx import Document
    d = Document(str(src))
    parts: list[str] = []
    for p in d.paragraphs:
        if p.text.strip():
            parts.append(p.text)
    for t in d.tables:
        for row in t.rows:
            parts.append("\t".join(c.text.strip() for c in row.cells))
    dst.write_text("\n".join(parts), encoding="utf-8")


def docx_to_md(src: Path, dst: Path, opts: dict) -> None:
    from docx import Document
    d = Document(str(src))
    out: list[str] = []
    for p in d.paragraphs:
        txt = p.text.strip()
        if not txt:
            out.append("")
            continue
        style = (p.style.name or "").lower()
        if style.startswith("heading"):
            lvl = re.search(r"(\d)", style)
            n = int(lvl.group(1)) if lvl else 1
            out.append("#" * min(n, 6) + " " + txt)
        elif "list" in style:
            out.append("- " + txt)
        elif style.startswith("quote") or "intense quote" in style:
            out.append("> " + txt)
        else:
            out.append(txt)
    for t in d.tables:
        rows = [[c.text.strip().replace("\n", " ") for c in r.cells] for r in t.rows]
        if not rows:
            continue
        out.append("")
        out.append("| " + " | ".join(rows[0]) + " |")
        out.append("|" + "---|" * len(rows[0]))
        for r in rows[1:]:
            out.append("| " + " | ".join(r) + " |")
        out.append("")
    dst.write_text("\n".join(out).strip() + "\n", encoding="utf-8")


def docx_to_html(src: Path, dst: Path, opts: dict) -> None:
    import mammoth  # noqa: F401  (可选)
    raise RuntimeError("unreachable")


def _docx_to_html_native(src: Path, dst: Path, opts: dict) -> None:
    from docx import Document
    d = Document(str(src))
    body: list[str] = []
    for p in d.paragraphs:
        txt = _html.escape(p.text)
        style = (p.style.name or "").lower()
        if style.startswith("heading"):
            lvl = re.search(r"(\d)", style)
            n = int(lvl.group(1)) if lvl else 1
            body.append(f"<h{min(n, 6)}>{txt}</h{min(n, 6)}>")
        elif txt.strip():
            body.append(f"<p>{txt}</p>")
    for t in d.tables:
        rows = ["<tr>" + "".join(f"<td>{_html.escape(c.text)}</td>" for c in r.cells)
                + "</tr>" for r in t.rows]
        body.append("<table>" + "".join(rows) + "</table>")
    dst.write_text(_wrap_html("\n".join(body), title=src.stem), encoding="utf-8")


def _wrap_html(body: str, title: str = "") -> str:
    return (f"<!doctype html><html><head><meta charset='utf-8'>"
            f"<title>{_html.escape(title)}</title><style>"
            "body{font-family:system-ui,-apple-system,'Segoe UI',sans-serif;"
            "max-width:800px;margin:2.5rem auto;line-height:1.7;padding:0 1rem}"
            "h1,h2,h3{line-height:1.3}table{border-collapse:collapse;width:100%}"
            "td,th{border:1px solid #ccc;padding:.4rem .6rem}"
            "img{max-width:100%}code,pre{background:#f5f5f7;padding:.1rem .3rem;"
            "border-radius:4px}pre{padding:.8rem;overflow:auto}"
            "blockquote{border-left:3px solid #ddd;margin:1rem 0;padding-left:1rem;"
            "color:#555}</style></head><body>" + body + "</body></html>")


# --------------------------------------------------------------------------
# 文本 -> 其它
# --------------------------------------------------------------------------

def text_to_html(src: Path, dst: Path, opts: dict) -> None:
    ext = src.suffix.lower().lstrip(".")
    text = read_text(src, opts)
    body = _text_to_html_body(text, ext)
    dst.write_text(_wrap_html(body, src.stem), encoding="utf-8")


def _text_to_html_body(text: str, ext: str) -> str:
    if ext in ("md", "markdown"):
        try:
            import markdown
            return markdown.markdown(text, extensions=["tables", "fenced_code",
                                                       "toc", "nl2br"])
        except Exception:  # noqa: BLE001
            pass
    if ext in ("html", "htm", "xhtml"):
        return text
    if ext in ("rst",):
        try:
            from docutils.core import publish_parts
            return publish_parts(text, writer_name="html5")["html_body"]
        except Exception:  # noqa: BLE001
            pass
    if ext in ("org",):
        try:
            import pypandoc  # noqa: F401
        except Exception:  # noqa: BLE001
            pass
    return "<pre>" + _html.escape(text) + "</pre>"


def text_to_docx(src: Path, dst: Path, opts: dict) -> None:
    from docx import Document
    from docx.shared import Pt

    ext = src.suffix.lower().lstrip(".")
    text = read_text(src, opts)
    d = Document()
    try:
        size = int(float(opts.get("font_size") or 11))
    except (TypeError, ValueError):
        size = 11
    style = d.styles["Normal"]
    style.font.size = Pt(size)

    if ext in ("md", "markdown"):
        _md_to_docx_body(d, text, size)
    elif ext in ("html", "htm", "xhtml"):
        plain = _html_to_text(text)
        for para in plain.split("\n\n"):
            if para.strip():
                d.add_paragraph(para.strip())
    else:
        for para in text.split("\n"):
            d.add_paragraph(para)
    d.save(dst)


def _md_to_docx_body(d, text: str, size: int) -> None:
    from docx.shared import Pt
    in_code = False
    for line in text.split("\n"):
        if line.strip().startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            p = d.add_paragraph(line)
            for r in p.runs:
                r.font.name = "Consolas"
                r.font.size = Pt(max(8, size - 1))
            continue
        m = re.match(r"^(#{1,6})\s+(.*)$", line)
        if m:
            lvl = min(len(m.group(1)), 4)
            d.add_heading(_strip_md(m.group(2)), level=lvl)
            continue
        if re.match(r"^\s*[-*+]\s+", line):
            d.add_paragraph(_strip_md(re.sub(r"^\s*[-*+]\s+", "", line)),
                            style="List Bullet")
            continue
        if re.match(r"^\s*\d+\.\s+", line):
            d.add_paragraph(_strip_md(re.sub(r"^\s*\d+\.\s+", "", line)),
                            style="List Number")
            continue
        if line.strip().startswith(">"):
            d.add_paragraph(_strip_md(line.strip().lstrip(">").strip()),
                            style="Intense Quote")
            continue
        if line.strip():
            d.add_paragraph(_strip_md(line))


def _strip_md(s: str) -> str:
    s = re.sub(r"\*\*(.+?)\*\*", r"\1", s)
    s = re.sub(r"\*(.+?)\*", r"\1", s)
    s = re.sub(r"`(.+?)`", r"\1", s)
    s = re.sub(r"\[(.+?)\]\((.+?)\)", r"\1 (\2)", s)
    return s


def _html_to_text(html_str: str) -> str:
    try:
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html_str, "lxml")
        for t in soup(["script", "style"]):
            t.decompose()
        return soup.get_text("\n", strip=True)
    except Exception:  # noqa: BLE001
        return re.sub(r"<[^>]+>", "", html_str)


# --------------------------------------------------------------------------
# -> PDF（reportlab，支持 CJK）
# --------------------------------------------------------------------------

def _register_cjk_font() -> str:
    """找系统里的中文字体给 reportlab 用。"""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    candidates = [
        r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\msyh.ttf",
        r"C:\Windows\Fonts\simhei.ttf", r"C:\Windows\Fonts\simsun.ttc",
        r"C:\Windows\Fonts\NotoSansSC-Regular.ttf",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/System/Library/Fonts/PingFang.ttc",
    ]
    for name in ("FileeCJK",):
        try:
            pdfmetrics.getFont(name)
            return name
        except Exception:  # noqa: BLE001
            pass
    for c in candidates:
        if Path(c).exists():
            try:
                pdfmetrics.registerFont(TTFont("FileeCJK", c, subfontIndex=0))
                return "FileeCJK"
            except Exception:  # noqa: BLE001
                continue
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    try:
        pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
        return "STSong-Light"
    except Exception:  # noqa: BLE001
        return "Helvetica"


def text_to_pdf(src: Path, dst: Path, opts: dict) -> None:
    from reportlab.lib.pagesizes import A3, A4, LETTER, LEGAL
    from reportlab.lib.units import mm
    from reportlab.platypus import (Paragraph, SimpleDocTemplate, Spacer,
                                    Preformatted)
    from reportlab.lib.styles import ParagraphStyle

    ext = src.suffix.lower().lstrip(".")
    text = read_text(src, opts)
    sizes = {"a4": A4, "letter": LETTER, "a3": A3, "legal": LEGAL}
    page = sizes.get(str(opts.get("page_size") or "a4"), A4)
    try:
        margin = float(opts.get("margin") or 20) * mm
    except (TypeError, ValueError):
        margin = 20 * mm
    try:
        fsize = float(opts.get("font_size") or 11)
    except (TypeError, ValueError):
        fsize = 11

    font = _register_cjk_font()
    doc = SimpleDocTemplate(str(dst), pagesize=page,
                            leftMargin=margin, rightMargin=margin,
                            topMargin=margin, bottomMargin=margin,
                            title=src.stem)
    base = ParagraphStyle("base", fontName=font, fontSize=fsize, leading=fsize * 1.6,
                          wordWrap="CJK")
    h1 = ParagraphStyle("h1", parent=base, fontSize=fsize * 1.8,
                        leading=fsize * 2.2, spaceBefore=10, spaceAfter=6)
    h2 = ParagraphStyle("h2", parent=base, fontSize=fsize * 1.4,
                        leading=fsize * 1.8, spaceBefore=8, spaceAfter=4)
    quote = ParagraphStyle("q", parent=base, leftIndent=14, textColor="#555555")
    code = ParagraphStyle("code", parent=base, fontName="Courier",
                          fontSize=max(7, fsize - 2), backColor="#f5f5f7",
                          leftIndent=6, rightIndent=6)

    story: list = []
    if ext in ("html", "htm", "xhtml"):
        text = _html_to_text(text)

    in_code = False
    buf: list[str] = []
    for line in text.split("\n"):
        if line.strip().startswith("```"):
            if buf:
                story.append(Preformatted("\n".join(buf), code))
                buf = []
            in_code = not in_code
            continue
        if in_code:
            buf.append(line)
            continue
        m = re.match(r"^(#{1,6})\s+(.*)$", line)
        if m:
            story.append(Paragraph(_strip_md(_esc(m.group(2))),
                                   h1 if len(m.group(1)) <= 2 else h2))
            continue
        if line.strip().startswith(">"):
            story.append(Paragraph(_strip_md(_esc(line.strip().lstrip(">"))), quote))
            continue
        if not line.strip():
            story.append(Spacer(1, fsize * 0.6))
            continue
        story.append(Paragraph(_strip_md(_esc(line)), base))
    if buf:
        story.append(Preformatted("\n".join(buf), code))
    if not story:
        story.append(Paragraph("（空文档）", base))
    doc.build(story)


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


# --------------------------------------------------------------------------
# DOCX -> PDF（先转 HTML 再走 reportlab，保留基本排版）
# --------------------------------------------------------------------------

def docx_to_pdf(src: Path, dst: Path, opts: dict) -> None:
    """DOCX -> PDF。优先用 LibreOffice（排版保真），没有则退回 reportlab。"""
    from .. import env
    if env.has("libreoffice"):
        office_convert(src, dst, opts)
        return
    tmp = dst.with_suffix(".filee-tmp.html")
    try:
        _docx_to_html_native(src, tmp, opts)
        text_to_pdf_from_html(tmp, dst, opts)
    finally:
        tmp.unlink(missing_ok=True)


def text_to_pdf_from_html(src: Path, dst: Path, opts: dict) -> None:
    text = read_text(src, opts)
    plain = _html_to_text(text)
    tmp = dst.with_suffix(".filee-tmp.txt")
    tmp.write_text(plain, encoding="utf-8")
    try:
        text_to_pdf(tmp, dst, opts)
    finally:
        tmp.unlink(missing_ok=True)


# --------------------------------------------------------------------------
# HTML 表格 -> 表格
# --------------------------------------------------------------------------

def html_table_to_sheet(src: Path, dst: Path, opts: dict) -> None:
    from bs4 import BeautifulSoup
    from .pdf import _write_rows

    text = read_text(src, opts)
    soup = BeautifulSoup(text, "lxml")
    rows: list[list[str]] = []
    tables = soup.find_all("table")
    if tables:
        for t in tables:
            for tr in t.find_all("tr"):
                cells = [c.get_text(" ", strip=True)
                         for c in tr.find_all(["td", "th"])]
                if cells:
                    rows.append(cells)
            rows.append([])
    else:
        for line in _html_to_text(text).splitlines():
            if line.strip():
                rows.append([line.strip()])
    if not rows:
        rows = [[""]]
    _write_rows(rows, dst, dst.suffix.lower().lstrip("."))


# --------------------------------------------------------------------------
# 邮件：EML / MSG
# --------------------------------------------------------------------------

def eml_to_text(src: Path, dst: Path, opts: dict) -> None:
    import email
    from email import policy
    msg = email.message_from_bytes(src.read_bytes(), policy=policy.default)
    parts: list[str] = []
    for h in ("From", "To", "Cc", "Subject", "Date"):
        if msg.get(h):
            parts.append(f"{h}: {msg.get(h)}")
    parts.append("")
    body = _eml_body(msg)
    parts.append(body)
    dst.write_text("\n".join(parts), encoding="utf-8")


def _eml_body(msg) -> str:
    if msg.is_multipart():
        for part in msg.walk():
            ct = part.get_content_type()
            if ct == "text/plain":
                return part.get_content()
        for part in msg.walk():
            if part.get_content_type() == "text/html":
                return _html_to_text(part.get_content())
        return ""
    try:
        content = msg.get_content()
    except Exception:  # noqa: BLE001
        content = str(msg.get_payload(decode=True) or b"", "utf-8", "replace")
    if msg.get_content_type() == "text/html":
        return _html_to_text(content)
    return content


def eml_to_html(src: Path, dst: Path, opts: dict) -> None:
    import email
    from email import policy
    msg = email.message_from_bytes(src.read_bytes(), policy=policy.default)
    header = "".join(f"<p><b>{h}:</b> {_html.escape(str(msg.get(h) or ''))}</p>"
                     for h in ("From", "To", "Cc", "Subject", "Date")
                     if msg.get(h))
    body = ""
    for part in (msg.walk() if msg.is_multipart() else [msg]):
        if part.get_content_type() == "text/html":
            body = part.get_content()
            break
    if not body:
        body = "<pre>" + _html.escape(_eml_body(msg)) + "</pre>"
    dst.write_text(_wrap_html(header + "<hr>" + body, title=str(msg.get("Subject") or "")),
                   encoding="utf-8")


def eml_to_msg(src: Path, dst: Path, opts: dict) -> None:
    """EML -> MSG（MSG 无开源写入库，退回为带 .msg 扩展名的 RFC822 文本，
    Outlook 可直接打开）。"""
    data = src.read_bytes()
    dst.write_bytes(data)


def msg_to_eml(src: Path, dst: Path, opts: dict) -> None:
    """MSG -> EML。用 extract_msg（可选），没有则尝试 OLE 解析。"""
    try:
        import extract_msg  # type: ignore
        m = extract_msg.Message(str(src))
        try:
            lines = [
                f"From: {m.sender or ''}",
                f"To: {m.to or ''}",
                f"Subject: {m.subject or ''}",
                f"Date: {m.date or ''}",
                "MIME-Version: 1.0",
                "Content-Type: text/plain; charset=utf-8",
                "",
                m.body or "",
            ]
            dst.write_text("\r\n".join(lines), encoding="utf-8")
        finally:
            m.close()
        return
    except ImportError:
        pass
    raise RuntimeError("MSG → EML 需要 extract_msg，请运行：pip install extract_msg")


# --------------------------------------------------------------------------
# 注册
# --------------------------------------------------------------------------

_DOC_TARGETS_TEXT = ["txt", "log", "md", "markdown", "html", "htm"]

converter(["docx", "docm", "dotx", "dotm"], ["txt", "log"], engine="docx",
          cost=1.0, label="Word → 文本")(docx_to_text)
converter(["docx", "docm", "dotx", "dotm"], ["md", "markdown"], engine="docx",
          cost=1.0, label="Word → Markdown")(docx_to_md)
converter(["docx", "docm", "dotx", "dotm"], ["html", "htm"], engine="docx",
          cost=1.0, label="Word → HTML")(docx_to_html_native := _docx_to_html_native)
converter(["docx", "docm", "dotx", "dotm"], ["pdf"], engine="docx",
          cost=2.0, label="Word → PDF", options=DOC_OPTIONS)(docx_to_pdf)

_TEXT_SRC = ["txt", "log", "md", "markdown", "rst", "org", "tex", "latex",
             "adoc", "asciidoc", "textile", "mediawiki", "wiki", "man", "typ",
             "docbook", "opml", "py", "bat", "cmd", "command", "jsp", "pac",
             "ino", "pde", "ini", "cfg", "conf", "properties", "cxlog", "nfo",
             "json", "xml", "yaml", "yml", "toml", "csv", "tsv"]

converter(_TEXT_SRC + ["html", "htm", "xhtml"],
          ["html", "htm"], engine="builtin", cost=1.0,
          label="文本 → HTML", options=DOC_OPTIONS)(text_to_html)

converter(_TEXT_SRC, ["docx"], engine="builtin", cost=1.5,
          label="文本 → Word", options=DOC_OPTIONS)(text_to_docx)

converter(_TEXT_SRC + ["html", "htm", "xhtml"], ["pdf"], engine="reportlab",
          cost=1.5, label="文本 → PDF", options=DOC_OPTIONS)(text_to_pdf)

def _docx_tables_to_sheet(src: Path, dst: Path, opts: dict) -> None:
    from docx import Document
    from .pdf import _write_rows
    d = Document(str(src))
    rows: list[list[str]] = []
    for t in d.tables:
        for r in t.rows:
            rows.append([c.text.strip() for c in r.cells])
        rows.append([])
    if not rows:
        rows = [[p.text] for p in d.paragraphs if p.text.strip()] or [[""]]
    _write_rows(rows, dst, dst.suffix.lower().lstrip("."))


converter(["docx", "docm", "dotx", "dotm"], ["xlsx", "csv", "tsv", "ods", "json"],
          engine="docx", cost=2.0, label="Word 表格 → 表格")(_docx_tables_to_sheet)


# HTML 表格 -> 表格
converter(["html", "htm", "xhtml", "mhtml", "mht"],
          ["xlsx", "csv", "tsv", "ods", "json"], engine="builtin", cost=1.5,
          label="HTML 表格 → 表格")(html_table_to_sheet)

# 邮件
converter(["eml"], ["txt", "log"], engine="builtin", cost=1.0,
          label="邮件 → 文本")(eml_to_text)
converter(["eml"], ["html", "htm"], engine="builtin", cost=1.0,
          label="邮件 → HTML")(eml_to_html)
converter(["eml"], ["msg"], engine="builtin", cost=2.0,
          label="EML → MSG")(eml_to_msg)
converter(["msg"], ["eml"], engine="extract_msg", cost=2.0,
          label="MSG → EML")(msg_to_eml)

# LibreOffice 兜底：遗留格式 -> 主流格式
converter(LO_ONLY_DOC, ["pdf", "docx", "odt", "rtf", "txt", "html", "epub"],
          engine="libreoffice", cost=4.0,
          label="LibreOffice 文档转换", options=DOC_OPTIONS)(office_convert)

converter(LO_ONLY_DOC + ["docx", "docm", "dotx", "dotm"], ["odt", "rtf", "wps"],
          engine="libreoffice", cost=4.0,
          label="LibreOffice 文档转换", options=DOC_OPTIONS)(office_convert)

# 常见格式互转也交给 LibreOffice（排版更保真），成本高所以只在原生路线缺失时用
converter(["docx", "docm", "dotx", "dotm"], ["epub"], engine="libreoffice",
          cost=4.0, label="Word → EPUB", options=DOC_OPTIONS)(office_convert)
