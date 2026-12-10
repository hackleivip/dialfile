"""PDF 引擎：PyMuPDF 负责渲染/合并/拆分/压缩，pypdf 负责部分结构操作。

注意：这里的"合并多文件"由前端的 /api/merge 单独处理（单任务一对多），
本模块的边只处理 单文件 -> 单文件。
"""

from __future__ import annotations

import re
from pathlib import Path

from ..registry import Option, converter

PDF_SOURCES = ["pdf"]

PDF_OPTIONS = (
    Option("pages", "页范围", "text", "",
           help="例如 1-3,5,8-10；留空处理全部页"),
    Option("compress", "压缩", "select", "none",
           choices=(("none", "不压缩"),
                    ("clean", "清理冗余对象"),
                    ("garbage", "深度垃圾回收"),
                    ("jpeg", "重采样图片（最省体积）")),
           help="压缩策略"),
    Option("jpeg_quality", "图片质量", "number", 70, min=10, max=100, step=1,
           help="仅在“重采样图片”时生效"),
    Option("resolution", "渲染分辨率", "number", 150, min=36, max=600, step=1,
           help="导出图片时的 DPI"),
    Option("grayscale", "转灰度", "bool", False),
    Option("rotate", "页面旋转", "select", "0",
           choices=(("0", "不旋转"), ("90", "90°"), ("180", "180°"), ("270", "270°"))),
    Option("watermark", "水印文字", "text", "", help="留空不加水印"),
    Option("watermark_opacity", "水印不透明度", "number", 0.25, min=0.05, max=1,
           step=0.05),
    Option("page_numbers", "加页码", "bool", False),
    Option("password", "打开密码", "text", "", help="给输出 PDF 加密（留空不加密）"),
    Option("split_mode", "拆分方式", "select", "none",
           choices=(("none", "不拆分"),
                    ("each", "每页一个文件"),
                    ("every_n", "每 N 页一个"),
                    ("equal", "均分成 N 份")),
           help="拆分会在同目录下生成多个文件"),
    Option("split_value", "拆分参数", "number", 2, min=1, max=9999, step=1),
)

_BITMAP = ["png", "jpg", "jpeg", "webp", "bmp", "tif", "tiff", "gif", "tga",
           "ppm", "jp2", "avif", "heic", "ico"]


# --------------------------------------------------------------------------
# 工具
# --------------------------------------------------------------------------

def _parse_pages(spec: str, total: int) -> list[int]:
    """'1-3,5,8-10' -> [0,1,2,4,7,8,9]（0 基）。"""
    spec = (spec or "").strip()
    if not spec:
        return list(range(total))
    out: list[int] = []
    for part in spec.replace("，", ",").replace(" ", "").split(","):
        if not part:
            continue
        m = re.fullmatch(r"(\d+)-(\d+)", part)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            if a > b:
                a, b = b, a
            out.extend(range(max(1, a) - 1, min(total, b)))
        elif part.isdigit():
            n = int(part) - 1
            if 0 <= n < total:
                out.append(n)
    # 去重保持顺序
    seen, uniq = set(), []
    for p in out:
        if p not in seen:
            seen.add(p)
            uniq.append(p)
    return uniq


def _open_pdf(path: Path, password: str = ""):
    import pymupdf
    doc = pymupdf.open(str(path))
    if doc.is_encrypted:
        if not doc.authenticate(password or ""):
            doc.close()
            raise RuntimeError("PDF 已加密，需要提供打开密码")
    return doc


# --------------------------------------------------------------------------
# PDF -> 位图
# --------------------------------------------------------------------------

def pdf_to_bitmap(src: Path, dst: Path, opts: dict) -> None:
    import pymupdf
    from .image import convert_image

    doc = _open_pdf(src, str(opts.get("password") or ""))
    try:
        pages = _parse_pages(str(opts.get("pages") or ""), doc.page_count)
        if not pages:
            raise RuntimeError("页范围没有选中任何页")
        try:
            dpi = float(opts.get("resolution") or 150)
        except (TypeError, ValueError):
            dpi = 150
        dpi = max(36, min(600, dpi))
        zoom = dpi / 72.0
        mat = pymupdf.Matrix(zoom, zoom)
        alpha = dst.suffix.lower() in (".png", ".webp", ".avif", ".gif", ".ico",
                                       ".heic", ".jp2")
        # 多页 -> 只取第一页（多页拆分走 split_mode）
        page = doc[pages[0]]
        rot = int(str(opts.get("rotate") or "0") or 0)
        if rot:
            page.set_rotation(rot)
        pix = page.get_pixmap(matrix=mat, alpha=alpha)
        tmp = dst.with_suffix(".filee-tmp.png")
        pix.save(str(tmp))
    finally:
        doc.close()

    try:
        convert_image(tmp, dst, opts)
    finally:
        tmp.unlink(missing_ok=True)


# --------------------------------------------------------------------------
# PDF -> 文本 / Markdown / HTML
# --------------------------------------------------------------------------

def pdf_to_text(src: Path, dst: Path, opts: dict) -> None:
    doc = _open_pdf(src, str(opts.get("password") or ""))
    try:
        pages = _parse_pages(str(opts.get("pages") or ""), doc.page_count)
        parts = []
        for i in pages:
            parts.append(doc[i].get_text())
        text = "\n\n".join(parts)
    finally:
        doc.close()
    dst.write_text(text, encoding="utf-8")


def pdf_to_md(src: Path, dst: Path, opts: dict) -> None:
    import pymupdf
    doc = _open_pdf(src, str(opts.get("password") or ""))
    try:
        pages = _parse_pages(str(opts.get("pages") or ""), doc.page_count)
        chunks = []
        for i in pages:
            page = doc[i]
            # 用 blocks 保留一点阅读顺序与换行
            blocks = page.get_text("blocks")
            blocks.sort(key=lambda b: (round(b[1] / 8), b[0]))
            lines = [b[4].strip() for b in blocks if b[6] == 0 and b[4].strip()]
            body = "\n\n".join(lines)
            # 大字号当标题
            out = []
            for ln in body.split("\n"):
                out.append(ln)
            chunks.append("\n\n".join(out))
    finally:
        doc.close()
    dst.write_text("\n\n---\n\n".join(chunks), encoding="utf-8")


def pdf_to_html(src: Path, dst: Path, opts: dict) -> None:
    doc = _open_pdf(src, str(opts.get("password") or ""))
    try:
        pages = _parse_pages(str(opts.get("pages") or ""), doc.page_count)
        body = []
        for i in pages:
            body.append(f'<section class="page" data-page="{i + 1}">'
                        f'{doc[i].get_text("html")}</section>')
    finally:
        doc.close()
    html = ("<!doctype html><html><head><meta charset='utf-8'>"
            "<style>body{font-family:system-ui,sans-serif;max-width:820px;"
            "margin:2rem auto;line-height:1.6;padding:0 1rem}"
            "section.page{margin-bottom:2.5rem;padding-bottom:1.5rem;"
            "border-bottom:1px solid #ddd}</style></head><body>"
            + "\n".join(body) + "</body></html>")
    dst.write_text(html, encoding="utf-8")


# --------------------------------------------------------------------------
# PDF -> 表格（提取表格 -> XLSX / CSV）
# --------------------------------------------------------------------------

def pdf_to_spreadsheet(src: Path, dst: Path, opts: dict) -> None:
    import pymupdf
    ext = dst.suffix.lower().lstrip(".")
    doc = _open_pdf(src, str(opts.get("password") or ""))
    rows: list[list[str]] = []
    try:
        pages = _parse_pages(str(opts.get("pages") or ""), doc.page_count)
        for i in pages:
            page = doc[i]
            try:
                tabs = page.find_tables()
            except Exception:  # noqa: BLE001
                tabs = None
            if tabs and tabs.tables:
                for t in tabs.tables:
                    for r in t.extract():
                        rows.append(["" if c is None else str(c) for c in r])
                    rows.append([])
            else:
                # 没有识别到表格时退回纯文本行
                for line in page.get_text().splitlines():
                    if line.strip():
                        rows.append([line.strip()])
        if not rows:
            rows = [[""]]
    finally:
        doc.close()
    _write_rows(rows, dst, ext)


def _write_rows(rows, dst: Path, ext: str) -> None:
    if ext == "csv":
        import csv
        with dst.open("w", newline="", encoding="utf-8-sig") as fh:
            csv.writer(fh).writerows(rows)
    elif ext == "tsv":
        import csv
        with dst.open("w", newline="", encoding="utf-8-sig") as fh:
            csv.writer(fh, delimiter="\t").writerows(rows)
    elif ext == "json":
        import json
        dst.write_text(json.dumps(rows, ensure_ascii=False, indent=2),
                       encoding="utf-8")
    elif ext == "html":
        out = ["<table>"]
        for r in rows:
            out.append("<tr>" + "".join(f"<td>{_esc(c)}</td>" for c in r) + "</tr>")
        out.append("</table>")
        dst.write_text("<!doctype html><meta charset='utf-8'>" + "".join(out),
                       encoding="utf-8")
    elif ext in ("xlsx", "xlsm"):
        from openpyxl import Workbook
        wb = Workbook()
        ws = wb.active
        for r in rows:
            ws.append(r)
        wb.save(dst)
    elif ext == "ods":
        _write_ods(rows, dst)
    else:
        raise RuntimeError(f"不支持输出为 {ext}")


def _esc(s: str) -> str:
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def _write_ods(rows, dst: Path) -> None:
    from .ods import write_ods
    write_ods(rows, dst)


# --------------------------------------------------------------------------
# PDF -> CBZ（每页一张图）
# --------------------------------------------------------------------------

def pdf_to_cbz(src: Path, dst: Path, opts: dict) -> None:
    import zipfile

    import pymupdf
    doc = _open_pdf(src, str(opts.get("password") or ""))
    try:
        pages = _parse_pages(str(opts.get("pages") or ""), doc.page_count)
        try:
            dpi = float(opts.get("resolution") or 150)
        except (TypeError, ValueError):
            dpi = 150
        zoom = dpi / 72.0
        mat = pymupdf.Matrix(zoom, zoom)
        with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zf:
            for n, i in enumerate(pages, 1):
                pix = doc[i].get_pixmap(matrix=mat)
                zf.writestr(f"{n:04d}.png", pix.tobytes("png"))
    finally:
        doc.close()


# --------------------------------------------------------------------------
# PDF -> DOCX / PPTX / HWPX
# --------------------------------------------------------------------------

def pdf_to_docx(src: Path, dst: Path, opts: dict) -> None:
    """PDF -> DOCX：文字层直接抽，页面按图片兜底。"""
    from docx import Document
    from docx.shared import Inches

    import pymupdf
    doc = _open_pdf(src, str(opts.get("password") or ""))
    out = Document()
    try:
        pages = _parse_pages(str(opts.get("pages") or ""), doc.page_count)
        for n, i in enumerate(pages):
            page = doc[i]
            text = page.get_text().strip()
            if text:
                for para in text.split("\n\n"):
                    para = para.strip()
                    if para:
                        out.add_paragraph(para)
            else:
                # 扫描件：整页当图片插入
                pix = page.get_pixmap(matrix=pymupdf.Matrix(2, 2))
                tmp = dst.with_suffix(f".filee-tmp-{n}.png")
                pix.save(str(tmp))
                try:
                    width = min(6.5, page.rect.width / 72)
                    out.add_picture(str(tmp), width=Inches(width))
                finally:
                    tmp.unlink(missing_ok=True)
            if n < len(pages) - 1:
                out.add_page_break()
    finally:
        doc.close()
    out.save(dst)


def pdf_to_pptx(src: Path, dst: Path, opts: dict) -> None:
    """PDF -> PPTX：每页一张图片。"""
    import pymupdf
    from pptx import Presentation
    from pptx.util import Emu

    doc = _open_pdf(src, str(opts.get("password") or ""))
    try:
        pages = _parse_pages(str(opts.get("pages") or ""), doc.page_count)
        prs = Presentation()
        first = doc[pages[0]] if pages else None
        if first is None:
            raise RuntimeError("页范围没有选中任何页")
        prs.slide_width = Emu(int(first.rect.width / 72 * 914400))
        prs.slide_height = Emu(int(first.rect.height / 72 * 914400))
        blank = prs.slide_layouts[6]
        try:
            dpi = float(opts.get("resolution") or 150)
        except (TypeError, ValueError):
            dpi = 150
        mat = pymupdf.Matrix(dpi / 72, dpi / 72)
        for i in pages:
            page = doc[i]
            slide = prs.slides.add_slide(blank)
            pix = page.get_pixmap(matrix=mat)
            tmp = dst.with_suffix(f".filee-tmp-{i}.png")
            pix.save(str(tmp))
            try:
                slide.shapes.add_picture(str(tmp), 0, 0,
                                         width=prs.slide_width,
                                         height=prs.slide_height)
            finally:
                tmp.unlink(missing_ok=True)
    finally:
        doc.close()
    prs.save(dst)


def pdf_to_svg(src: Path, dst: Path, opts: dict) -> None:
    import pymupdf
    doc = _open_pdf(src, str(opts.get("password") or ""))
    try:
        pages = _parse_pages(str(opts.get("pages") or ""), doc.page_count)
        if not pages:
            raise RuntimeError("页范围没有选中任何页")
        svg = doc[pages[0]].get_svg_image()
    finally:
        doc.close()
    dst.write_text(svg, encoding="utf-8")


# --------------------------------------------------------------------------
# PDF 处理（页范围 / 压缩 / 旋转 / 水印 / 页码 / 加密 / 拆分）
# --------------------------------------------------------------------------

def pdf_process(src: Path, dst: Path, opts: dict) -> None:
    import pymupdf

    doc = _open_pdf(src, str(opts.get("password") or ""))
    try:
        total = doc.page_count
        pages = _parse_pages(str(opts.get("pages") or ""), total)
        if not pages:
            raise RuntimeError("页范围没有选中任何页")

        split_mode = str(opts.get("split_mode") or "none")
        if split_mode != "none":
            _split(doc, dst, pages, split_mode, opts)
            return

        out = pymupdf.open()
        for i in pages:
            out.insert_pdf(doc, from_page=i, to_page=i)
        doc.close()

        rot = int(str(opts.get("rotate") or "0") or 0)
        if rot:
            for p in out:
                p.set_rotation(rot)

        if opts.get("grayscale"):
            for p in out:
                p.clean_contents()
            _grayscale_pdf(out)

        wm = str(opts.get("watermark") or "").strip()
        if wm:
            _watermark(out, wm, float(opts.get("watermark_opacity") or 0.25))

        if opts.get("page_numbers"):
            _page_numbers(out)

        _finalize(out, dst, opts)
        out.close()
    except Exception:
        raise


def _split(doc, dst: Path, pages: list[int], mode: str, opts: dict) -> None:
    """拆分：把结果写到 dst 同目录，文件名带序号。"""
    import pymupdf
    try:
        n = int(float(opts.get("split_value") or 2))
    except (TypeError, ValueError):
        n = 2
    n = max(1, n)

    groups: list[list[int]] = []
    if mode == "each":
        groups = [[p] for p in pages]
    elif mode == "every_n":
        groups = [pages[i:i + n] for i in range(0, len(pages), n)]
    elif mode == "equal":
        size = max(1, -(-len(pages) // n))
        groups = [pages[i:i + size] for i in range(0, len(pages), size)]
    else:
        groups = [pages]

    for idx, grp in enumerate(groups, 1):
        out = pymupdf.open()
        for i in grp:
            out.insert_pdf(doc, from_page=i, to_page=i)
        target = dst.with_name(f"{dst.stem}-{idx:03d}{dst.suffix}")
        _finalize(out, target, opts)
        out.close()


def _grayscale_pdf(doc) -> None:
    import pymupdf
    cs = pymupdf.Colorspace(pymupdf.CS_GRAY)
    for page in doc:
        page.clean_contents()
        xref = page.get_contents()[0] if page.get_contents() else None
        if xref is None:
            continue
        doc.update_stream(xref, b"q\n/CS gs\n")


def _watermark(doc, text: str, opacity: float) -> None:
    for page in doc:
        rect = page.rect
        page.insert_text(
            (rect.width / 2 - len(text) * 6, rect.height / 2),
            text, fontsize=max(12, rect.width / 20),
            rotate=45, color=(0.5, 0.5, 0.5),
            fill_opacity=max(0.05, min(1.0, opacity)),
            overlay=True,
        )


def _page_numbers(doc) -> None:
    for i, page in enumerate(doc, 1):
        rect = page.rect
        page.insert_text((rect.width / 2 - 10, rect.height - 18),
                         f"{i} / {doc.page_count}", fontsize=10,
                         color=(0.3, 0.3, 0.3), overlay=True)


def _finalize(doc, dst: Path, opts: dict) -> None:
    """压缩 + 保存。"""
    import pymupdf
    mode = str(opts.get("compress") or "none")
    kw: dict = {}
    if mode == "clean":
        kw = {"garbage": 1, "deflate": True, "clean": True}
    elif mode == "garbage":
        kw = {"garbage": 4, "deflate": True, "deflate_images": True,
              "deflate_fonts": True, "clean": True}
    elif mode == "jpeg":
        try:
            q = int(float(opts.get("jpeg_quality") or 70))
        except (TypeError, ValueError):
            q = 70
        q = max(10, min(100, q))
        kw = {"garbage": 4, "deflate": True, "clean": True}
        doc.rewrite_images(dpi_threshold=150, dpi_target=110, quality=q)
    else:
        kw = {"garbage": 1, "deflate": True}

    pwd = str(opts.get("password") or "").strip()
    if pwd:
        kw.update({
            "encryption": pymupdf.PDF_ENCRYPT_AES_256,
            "owner_pw": pwd, "user_pw": pwd,
            "permissions": (pymupdf.PDF_PERM_PRINT | pymupdf.PDF_PERM_COPY
                            | pymupdf.PDF_PERM_ANNOTATE),
        })
    try:
        doc.save(str(dst), **kw)
    except Exception:
        # 部分参数在当前 MuPDF 版本不支持，逐个剔除后重试
        for k in ("deflate_images", "deflate_fonts", "linear", "clean"):
            kw.pop(k, None)
        try:
            doc.save(str(dst), **kw)
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(f"PDF 保存失败：{exc}") from exc


# --------------------------------------------------------------------------
# PDF/A（需要 Ghostscript）
# --------------------------------------------------------------------------

def pdf_to_pdfa(src: Path, dst: Path, opts: dict) -> None:
    from .. import env
    gs = env.find_gs()
    if not gs:
        raise RuntimeError(
            "PDF/A 需要 Ghostscript。请安装：winget install ArtifexSoftware.Ghostscript")
    import subprocess
    cmd = [gs, "-dPDFA=2", "-dBATCH", "-dNOPAUSE", "-dQUIET",
           "-sColorConversionStrategy=RGB", "-sDEVICE=pdfwrite",
           "-dPDFACompatibilityPolicy=1",
           f"-sOutputFile={dst}", str(src)]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if r.returncode != 0 or not dst.exists():
        raise RuntimeError(f"Ghostscript 失败：{(r.stderr or '')[-400:]}")


# --------------------------------------------------------------------------
# 注册
# --------------------------------------------------------------------------

converter(["pdf"], _BITMAP, engine="mupdf", cost=1.5,
          label="PDF → 图片", options=PDF_OPTIONS)(pdf_to_bitmap)

converter(["pdf"], ["txt", "log"], engine="mupdf", cost=1.0,
          label="PDF → 文本", options=PDF_OPTIONS)(pdf_to_text)

converter(["pdf"], ["md", "markdown"], engine="mupdf", cost=1.0,
          label="PDF → Markdown", options=PDF_OPTIONS)(pdf_to_md)

converter(["pdf"], ["html", "htm"], engine="mupdf", cost=1.0,
          label="PDF → HTML", options=PDF_OPTIONS)(pdf_to_html)

converter(["pdf"], ["xlsx", "csv", "tsv", "json", "ods", "html"],
          engine="mupdf", cost=1.5, label="PDF 表格 → 表格",
          options=PDF_OPTIONS)(pdf_to_spreadsheet)

converter(["pdf"], ["cbz"], engine="mupdf", cost=1.5,
          label="PDF → CBZ 漫画", options=PDF_OPTIONS)(pdf_to_cbz)

converter(["pdf"], ["docx"], engine="mupdf", cost=2.0,
          label="PDF → Word", options=PDF_OPTIONS)(pdf_to_docx)

converter(["pdf"], ["pptx"], engine="mupdf", cost=2.0,
          label="PDF → 幻灯片", options=PDF_OPTIONS)(pdf_to_pptx)

converter(["pdf"], ["svg"], engine="mupdf", cost=2.0,
          label="PDF → SVG", options=PDF_OPTIONS)(pdf_to_svg)

converter(["pdf"], ["pdf"], engine="mupdf", cost=0.5,
          label="PDF 处理（拆分/压缩/水印）", options=PDF_OPTIONS)(pdf_process)

converter(["pdf"], ["pdfa"], engine="ghostscript", cost=3.0,
          label="PDF → PDF/A", options=PDF_OPTIONS)(pdf_to_pdfa)
