"""矢量引擎：SVG / SVGZ / EPS / PS / AI 等。

渲染统一走 PyMuPDF（内置 MuPDF，能直接打开 SVG/EPS/PS 并栅格化或导出 PDF），
所以不需要额外装 cairosvg / Inkscape。
"""

from __future__ import annotations

from pathlib import Path

from ..registry import Option, converter

VECTOR_SOURCES = ["svg", "svgz", "eps", "ps", "ai", "ait", "odg", "fodg",
                  "cgm", "cdr", "vsd", "canvas"]

VECTOR_OPTIONS = (
    Option("scale", "渲染倍率", "number", 2.0, min=0.5, max=16, step=0.5,
           help="输出位图时的分辨率倍数"),
    Option("background", "透明底填充色", "text", "",
           help="留空则保留透明背景"),
)

# 目标 -> 我们怎么产出
_BITMAP_TARGETS = ["png", "jpg", "jpeg", "webp", "bmp", "tif", "tiff", "gif",
                   "tga", "ppm", "ico", "jp2", "avif", "heic"]


def _open_vector(path: Path):
    import pymupdf
    ext = path.suffix.lower().lstrip(".")
    if ext in ("svg", "svgz"):
        data = path.read_bytes()
        if ext == "svgz" or data[:2] == b"\x1f\x8b":
            import gzip
            data = gzip.decompress(data)
        # MuPDF 的 SVG 支持需要明确告诉它是 svg
        return pymupdf.open(stream=data, filetype="svg")
    if ext in ("eps", "ps", "ai", "ait"):
        return pymupdf.open(str(path), filetype="ps")
    # 其它矢量格式（odg/cdr/vsd/cgm）PyMuPDF 不认，尝试当 PDF/PS 打开
    try:
        return pymupdf.open(str(path))
    except Exception:  # noqa: BLE001
        return pymupdf.open(str(path), filetype="ps")


def _rasterize(src: Path, dst: Path, opts: dict) -> None:
    """矢量 -> 位图（先渲染成 PNG，再交给图片引擎转目标格式）。

    目标本身就是 SVG 时直接复制（避免绕进图片引擎）。
    """
    import pymupdf
    from .image import convert_image

    ext = dst.suffix.lower().lstrip(".")
    if ext == "svg":
        _to_pdf(src, dst, opts)
        return

    try:
        scale = float(opts.get("scale") or 2.0)
    except (TypeError, ValueError):
        scale = 2.0
    scale = max(0.25, min(16.0, scale))

    doc = _open_vector(src)
    try:
        page = doc[0]
        pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=True)
        tmp = dst.with_suffix(".filee-tmp.png")
        pix.save(str(tmp))
    finally:
        doc.close()

    try:
        o = dict(opts)
        if opts.get("background"):
            o["background"] = opts["background"]
        convert_image(tmp, dst, o)
    finally:
        tmp.unlink(missing_ok=True)


def _to_pdf(src: Path, dst: Path, opts: dict) -> None:
    """矢量 -> 矢量 PDF：先用 MuPDF 栅格化到 PDF 页（保留矢量特性由 MuPDF 决定）。"""
    import pymupdf
    doc = _open_vector(src)
    try:
        if doc.page_count == 0:
            raise RuntimeError("矢量文件里没有可渲染的页面")
        # MuPDF 能直接把 SVG/EPS 当文档打开，用 convert_to_pdf 得到 PDF
        pdf_bytes = doc.convert_to_pdf()
    finally:
        doc.close()
    out = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    try:
        out.save(str(dst))
    finally:
        out.close()


def _svgz_svg(src: Path, dst: Path, opts: dict) -> None:
    """SVG <-> SVGZ 互转（无损压缩/解压）。"""
    import gzip
    data = src.read_bytes()
    if dst.suffix.lower() == ".svgz":
        if data[:2] == b"\x1f\x8b":
            data = gzip.decompress(data)
        dst.write_bytes(gzip.compress(data, 9))
    else:
        if data[:2] == b"\x1f\x8b":
            data = gzip.decompress(data)
        dst.write_bytes(data)


# --------------------------------------------------------------------------
# 注册
# --------------------------------------------------------------------------

converter(VECTOR_SOURCES, ["pdf"], engine="mupdf", cost=1.0,
          label="矢量 → PDF", options=VECTOR_OPTIONS)(_to_pdf)

converter(VECTOR_SOURCES, _BITMAP_TARGETS, engine="mupdf", cost=1.5,
          label="矢量 → 位图", options=VECTOR_OPTIONS)(_rasterize)

converter(["svg", "svgz"], ["svg", "svgz"], engine="builtin", cost=0.5,
          label="SVG ↔ SVGZ")(_svgz_svg)

# SVG -> DXF（简单几何：路径、矩形、圆、线）
def _svg_to_dxf(src: Path, dst: Path, opts: dict) -> None:
    from .cad import write_dxf_from_svg
    write_dxf_from_svg(src, dst, opts)


converter(["svg"], ["dxf"], engine="builtin", cost=3.0,
          label="SVG → DXF")(_svg_to_dxf)


def _canvas_to_md(src: Path, dst: Path, opts: dict) -> None:
    import json
    try:
        data = json.loads(src.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        data = json.loads(src.read_text(encoding="utf-8", errors="ignore"))
    lines: list[str] = []
    nodes = data.get("nodes", [])
    # 按 y 再按 x 排序，尽量还原阅读顺序
    for n in sorted(nodes, key=lambda x: (x.get("y", 0), x.get("x", 0))):
        text = n.get("text") or ""
        if text:
            lines.append(text.strip())
            lines.append("")
        elif n.get("file"):
            lines.append(f"- `{n['file']}`")
            lines.append("")
        elif n.get("url"):
            lines.append(f"- {n['url']}")
            lines.append("")
    dst.write_text("\n".join(lines).strip() + "\n", encoding="utf-8")


# Obsidian Canvas -> Markdown
converter(["canvas"], ["md", "txt"], engine="builtin", cost=1.0,
          label="Canvas → Markdown")(_canvas_to_md)

def _embroidery(src: Path, dst: Path, opts: dict) -> None:
    """把 Tajima DST / Janome JEF 的针迹渲染成图片。"""
    stitches = _read_dst(src) if src.suffix.lower() == ".dst" else _read_jef(src)
    if not stitches:
        raise RuntimeError("没有解析到针迹数据")
    svg = _stitches_to_svg(stitches)
    tmp = dst.with_suffix(".filee-tmp.svg")
    tmp.write_text(svg, encoding="utf-8")
    try:
        _rasterize(tmp, dst, opts)
    finally:
        tmp.unlink(missing_ok=True)


def _read_dst(path: Path):
    data = path.read_bytes()
    if len(data) < 512:
        return []
    pts = []
    x = y = 0
    i = 512
    while i + 2 < len(data):
        b0, b1 = data[i], data[i + 1]
        dx = 0
        dy = 0
        if b0 & 0x01:
            dx += 1
        if b0 & 0x02:
            dx -= 1
        if b0 & 0x04:
            dx += 9
        if b0 & 0x08:
            dx -= 9
        if b1 & 0x01:
            dy += 1
        if b1 & 0x02:
            dy -= 1
        if b1 & 0x04:
            dy += 9
        if b1 & 0x08:
            dy -= 9
        x += dx
        y += dy
        pts.append((x, y))
        i += 3
        if b2 := (data[i - 1] if i - 1 < len(data) else 0):
            if b2 & 0xF3 == 0xF3:
                break
    return pts


def _read_jef(path: Path):
    data = path.read_bytes()
    if len(data) < 116:
        return []
    n = int.from_bytes(data[0:4], "little")
    start = 116
    pts = []
    x = y = 0
    i = start
    while i + 1 < len(data) and len(pts) < n:
        b0, b1 = data[i], data[i + 1]
        dx = (b0 & 0x0F) - 8 if (b0 & 0x0F) < 9 else (b0 & 0x0F) - 8
        dy = (b1 & 0x0F) - 8 if (b1 & 0x0F) < 9 else (b1 & 0x0F) - 8
        if b0 & 0x80:
            dx += 81 if b0 & 0x40 else -81
        if b1 & 0x80:
            dy += 81 if b1 & 0x40 else -81
        x += dx
        y += dy
        pts.append((x, y))
        i += 2
        if b0 & 0x40 and b1 & 0x40:
            break
    return pts


def _stitches_to_svg(pts) -> str:
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    minx, maxx = min(xs), max(xs)
    miny, maxy = min(ys), max(ys)
    w = max(maxx - minx, 1)
    h = max(maxy - miny, 1)
    pad = max(w, h) * 0.05 + 10
    d = " ".join(f"{'M' if i == 0 else 'L'}{x - minx},{y - miny}"
                 for i, (x, y) in enumerate(pts))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" '
            f'viewBox="{-pad} {-pad} {w + pad * 2} {h + pad * 2}" '
            f'width="{w + pad * 2}" height="{h + pad * 2}">'
            f'<rect x="{-pad}" y="{-pad}" width="{w + pad * 2}" height="{h + pad * 2}" '
            f'fill="white"/>'
            f'<path d="{d}" fill="none" stroke="#3b3b8f" stroke-width="1.2" '
            f'stroke-linejoin="round" stroke-linecap="round"/></svg>')


# 刺绣格式 DST/JEF -> PNG 预览
converter(["dst", "jef", "exp", "pes"], ["png", "jpg", "pdf", "svg"],
          engine="builtin", cost=2.0, label="刺绣图案 → 图像")(_embroidery)
