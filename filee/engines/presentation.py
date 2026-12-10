"""演示文稿引擎：PPTX / PPT / ODP / Keynote。"""

from __future__ import annotations

from pathlib import Path

from ..registry import Option, converter

PRES_OPTIONS = (
    Option("resolution", "渲染分辨率", "number", 120, min=36, max=600, step=1,
           help="导出图片时的 DPI"),
    Option("notes", "包含备注", "bool", True,
           help="导出 Markdown 时是否带上演讲者备注"),
    Option("one_file", "合并为单文件", "bool", True,
           help="多页导出图片时合并成一个 PDF"),
)

NATIVE_PRES = ["pptx", "pptm", "potx", "potm", "ppsx", "ppsm"]
LO_PRES = ["ppt", "odp", "otp", "fodp", "key", "pps", "pot"]

_BITMAP = ["png", "jpg", "jpeg", "webp", "bmp", "tif", "tiff", "gif"]


# --------------------------------------------------------------------------
# PPTX -> 文本 / Markdown
# --------------------------------------------------------------------------

def pptx_to_text(src: Path, dst: Path, opts: dict) -> None:
    from pptx import Presentation
    prs = Presentation(str(src))
    out: list[str] = []
    for i, slide in enumerate(prs.slides, 1):
        out.append(f"--- 幻灯片 {i} ---")
        for shape in slide.shapes:
            if shape.has_text_frame:
                t = shape.text_frame.text.strip()
                if t:
                    out.append(t)
            if shape.has_table:
                for row in shape.table.rows:
                    out.append("\t".join(c.text.strip() for c in row.cells))
        if opts.get("notes") and slide.has_notes_slide:
            n = slide.notes_slide.notes_text_frame.text.strip()
            if n:
                out.append(f"[备注] {n}")
        out.append("")
    dst.write_text("\n".join(out), encoding="utf-8")


def pptx_to_md(src: Path, dst: Path, opts: dict) -> None:
    from pptx import Presentation
    prs = Presentation(str(src))
    out: list[str] = []
    for i, slide in enumerate(prs.slides, 1):
        title = ""
        try:
            if slide.shapes.title and slide.shapes.title.text.strip():
                title = slide.shapes.title.text.strip()
        except Exception:  # noqa: BLE001
            pass
        out.append(f"## {title or f'幻灯片 {i}'}")
        out.append("")
        for shape in slide.shapes:
            if shape.has_text_frame:
                t = shape.text_frame.text.strip()
                if t and t != title:
                    for line in t.split("\n"):
                        if line.strip():
                            out.append("- " + line.strip())
            if shape.has_table:
                rows = [[c.text.strip().replace("\n", " ")
                         for c in r.cells] for r in shape.table.rows]
                if rows:
                    out.append("")
                    out.append("| " + " | ".join(rows[0]) + " |")
                    out.append("|" + "---|" * len(rows[0]))
                    for r in rows[1:]:
                        out.append("| " + " | ".join(r) + " |")
        if opts.get("notes") and slide.has_notes_slide:
            n = slide.notes_slide.notes_text_frame.text.strip()
            if n:
                out.append("")
                out.append("> 备注：" + n.replace("\n", " "))
        out.append("")
    dst.write_text("\n".join(out).strip() + "\n", encoding="utf-8")


# --------------------------------------------------------------------------
# PPTX -> 图片 / PDF
# --------------------------------------------------------------------------

def pptx_to_pdf(src: Path, dst: Path, opts: dict) -> None:
    from .. import env
    from .document import office_convert
    if env.has("libreoffice"):
        office_convert(src, dst, opts)
        return
    # 没有 LibreOffice：用文字层重建一个简单 PDF
    from .document import text_to_pdf
    tmp = dst.with_suffix(".filee-tmp.txt")
    pptx_to_text(src, tmp, opts)
    try:
        text_to_pdf(tmp, dst, opts)
    finally:
        tmp.unlink(missing_ok=True)


def pptx_to_bitmap(src: Path, dst: Path, opts: dict) -> None:
    """PPTX -> 图片。走 LibreOffice（保真），没有则渲染文字版。"""
    from .. import env
    if env.has("libreoffice"):
        from .document import office_convert
        from .image import convert_image
        tmp = dst.with_suffix(".filee-tmp.png")
        try:
            office_convert(src, tmp, opts)
            convert_image(tmp, dst, opts)
        finally:
            tmp.unlink(missing_ok=True)
        return
    # 兜底：先用文字版 PDF，再取第一页
    from .pdf import pdf_to_bitmap
    tmp_pdf = dst.with_suffix(".filee-tmp.pdf")
    pptx_to_pdf(src, tmp_pdf, opts)
    try:
        pdf_to_bitmap(tmp_pdf, dst, opts)
    finally:
        tmp_pdf.unlink(missing_ok=True)


# --------------------------------------------------------------------------
# -> PPTX（从 Markdown / 文本生成幻灯片）
# --------------------------------------------------------------------------

def md_to_pptx(src: Path, dst: Path, opts: dict) -> None:
    from pptx import Presentation
    from pptx.util import Pt

    from .document import read_text
    text = read_text(src, opts)
    prs = Presentation()
    title_layout = prs.slide_layouts[0]
    body_layout = prs.slide_layouts[1]

    blocks: list[tuple[str, list[str]]] = []
    cur_title = ""
    cur_body: list[str] = []
    for line in text.split("\n"):
        m = line.startswith("#")
        if m and line.lstrip("#").strip():
            if cur_title or cur_body:
                blocks.append((cur_title, cur_body))
            cur_title = line.lstrip("#").strip()
            cur_body = []
        elif line.strip():
            cur_body.append(line.strip().lstrip("-*+ ").strip())
    if cur_title or cur_body:
        blocks.append((cur_title, cur_body))

    if not blocks:
        blocks = [("（空文档）", [])]

    for i, (title, body) in enumerate(blocks):
        layout = title_layout if i == 0 else body_layout
        slide = prs.slides.add_slide(layout)
        if title:
            slide.shapes.title.text = title
        if body and len(slide.placeholders) > 1:
            tf = slide.placeholders[1].text_frame
            tf.text = body[0]
            for b in body[1:]:
                p = tf.add_paragraph()
                p.text = b
                p.level = 0
    prs.save(dst)


def docx_to_pptx(src: Path, dst: Path, opts: dict) -> None:
    from .document import docx_to_md
    tmp = dst.with_suffix(".filee-tmp.md")
    docx_to_md(src, tmp, opts)
    try:
        md_to_pptx(tmp, dst, opts)
    finally:
        tmp.unlink(missing_ok=True)


# --------------------------------------------------------------------------
# 注册
# --------------------------------------------------------------------------

converter(NATIVE_PRES, ["txt", "log"], engine="pptx", cost=1.0,
          label="幻灯片 → 文本", options=PRES_OPTIONS)(pptx_to_text)
converter(NATIVE_PRES, ["md", "markdown"], engine="pptx", cost=1.0,
          label="幻灯片 → Markdown", options=PRES_OPTIONS)(pptx_to_md)
converter(NATIVE_PRES, ["pdf"], engine="pptx", cost=2.5,
          label="幻灯片 → PDF", options=PRES_OPTIONS)(pptx_to_pdf)
converter(NATIVE_PRES, _BITMAP, engine="pptx", cost=3.0,
          label="幻灯片 → 图片", options=PRES_OPTIONS)(pptx_to_bitmap)
def _pptx_to_docx(src: Path, dst: Path, opts: dict) -> None:
    from docx import Document
    from pptx import Presentation
    prs = Presentation(str(src))
    d = Document()
    for i, slide in enumerate(prs.slides, 1):
        try:
            if slide.shapes.title and slide.shapes.title.text.strip():
                d.add_heading(slide.shapes.title.text.strip(), level=1)
        except Exception:  # noqa: BLE001
            pass
        for shape in slide.shapes:
            if shape.has_text_frame and shape.text_frame.text.strip():
                d.add_paragraph(shape.text_frame.text.strip())
            if shape.has_table:
                rows = [[c.text.strip() for c in r.cells] for r in shape.table.rows]
                if rows:
                    t = d.add_table(rows=len(rows), cols=len(rows[0]))
                    for ri, r in enumerate(rows):
                        for ci, c in enumerate(r):
                            t.cell(ri, ci).text = c
        if i < len(prs.slides):
            d.add_page_break()
    d.save(dst)


converter(NATIVE_PRES, ["docx"], engine="pptx", cost=2.0,
          label="幻灯片 → Word", options=PRES_OPTIONS)(_pptx_to_docx)

converter(["md", "markdown", "txt", "log"], ["pptx"], engine="pptx", cost=2.0,
          label="文本 → 幻灯片", options=PRES_OPTIONS)(md_to_pptx)
converter(["docx"], ["pptx"], engine="pptx", cost=2.0,
          label="Word → 幻灯片")(docx_to_pptx)

# LibreOffice 兜底
converter(LO_PRES, ["pdf", "pptx", "odp", "png", "jpg"], engine="libreoffice",
          cost=4.0, label="LibreOffice 演示文稿转换", options=PRES_OPTIONS)(
    lambda src, dst, opts: __import__(
        "filee.engines.document", fromlist=["office_convert"]
    ).office_convert(src, dst, opts))

converter(NATIVE_PRES, ["odp", "ppt"], engine="libreoffice", cost=4.0,
          label="LibreOffice 演示文稿转换", options=PRES_OPTIONS)(
    lambda src, dst, opts: __import__(
        "filee.engines.document", fromlist=["office_convert"]
    ).office_convert(src, dst, opts))
