"""字体引擎：TTF / OTF / WOFF / WOFF2 / EOT / TTC / FON。"""

from __future__ import annotations

import struct
from pathlib import Path

from ..registry import Option, converter

FONT_OPTIONS = (
    Option("subset", "子集化字符", "text", "",
           help="只保留这些字符，例如 'abc你好'；留空不裁剪"),
    Option("flavor", "输出封装", "select", "auto",
           choices=(("auto", "按扩展名"), ("woff", "WOFF"), ("woff2", "WOFF2"),
                    ("sfnt", "裸 SFNT"))),
    Option("desubroutinize", "去除子例程", "bool", False),
)

FONT_SRC = ["ttf", "otf", "woff", "woff2", "eot", "ttc", "otc", "pfb", "pfa",
            "bdf", "pcf", "ufo", "fon"]
FONT_DST = ["ttf", "otf", "woff", "woff2", "eot", "ttc", "svg", "png", "pdf"]


def _load(path: Path, opts: dict | None = None):
    from fontTools.ttLib import TTFont
    ext = path.suffix.lower().lstrip(".")
    # 字体集合（TTC/OTC）
    if ext in ("ttc", "otc"):
        from fontTools.ttLib import TTCollection
        coll = TTCollection(str(path))
        return coll.fonts[0]
    try:
        return TTFont(str(path))
    except Exception:  # noqa: BLE001
        # 有些字体带 .fon 包装或 EOT 头，尝试跳过
        data = path.read_bytes()
        if ext == "eot":
            data = _strip_eot(data)
        return TTFont(__import__("io").BytesIO(data))


def _strip_eot(data: bytes) -> bytes:
    """去掉 EOT 头，返回内嵌的 SFNT。"""
    if len(data) < 82:
        return data
    try:
        eot_size = struct.unpack("<I", data[0:4])[0]
        font_size = struct.unpack("<I", data[4:8])[0]
        if 0 < font_size <= len(data):
            # EOT 头长度 = EOTSize - FontSize
            hdr = eot_size - font_size
            if 0 < hdr < len(data):
                return data[hdr:hdr + font_size]
    except struct.error:
        pass
    # 兜底：找 SFNT 魔数
    for magic in (b"\x00\x01\x00\x00", b"OTTO", b"true", b"ttcf"):
        i = data.find(magic)
        if i > 0:
            return data[i:]
    return data


def _subset(font, opts: dict) -> None:
    subset_text = str(opts.get("subset") or "").strip()
    if not subset_text:
        return
    from fontTools import subset
    options = subset.Options()
    options.layout_features = ["*"]
    options.name_IDs = ["*"]
    options.notdef_outline = True
    subsetter = subset.Subsetter(options=options)
    subsetter.populate(text=subset_text)
    subsetter.subset(font)


def _save(font, dst: Path, opts: dict) -> None:
    ext = dst.suffix.lower().lstrip(".")
    flavor = str(opts.get("flavor") or "auto")
    if flavor == "auto":
        flavor = ext if ext in ("woff", "woff2") else ""
    if flavor in ("woff", "woff2"):
        font.flavor = flavor
    else:
        font.flavor = None

    if ext in ("ttc", "otc"):
        from fontTools.ttLib import TTCollection
        coll = TTCollection()
        coll.fonts = [font]
        coll.save(str(dst))
        return
    font.save(str(dst))


def convert_font(src: Path, dst: Path, opts: dict) -> None:
    ext = dst.suffix.lower().lstrip(".")
    font = _load(src, opts)
    _subset(font, opts)

    if ext in ("png", "jpg", "jpeg", "webp", "pdf", "svg"):
        _render_font(font, dst, opts)
        return
    if ext == "eot":
        _write_eot(font, dst)
        return
    _save(font, dst, opts)


def _write_eot(font, dst: Path) -> None:
    """把 SFNT 包成 EOT（IE 用的格式）。"""
    import io
    buf = io.BytesIO()
    font.flavor = None
    font.save(buf)
    sfnt = buf.getvalue()
    # 最小 EOT 头
    name = b"Filee"
    header = struct.pack("<I", 0)          # EOTSize（稍后回填）
    header += struct.pack("<I", len(sfnt))
    header += struct.pack("<I", 0x00020001)  # Version
    header += struct.pack("<I", 0)          # Flags
    header += b"\x00" * 10                  # FontPANOSE
    header += struct.pack("<B", 1)          # Charset
    header += struct.pack("<B", 0)          # Italic
    header += struct.pack("<I", 400)        # Weight
    header += struct.pack("<H", 0)          # fsType
    header += struct.pack("<H", 0)          # MagicNumber
    header += struct.pack("<I", 0) * 4      # UnicodeRange 1-4
    header += struct.pack("<I", 0) * 2      # CodePageRange 1-2
    header += struct.pack("<I", 0)          # CheckSumAdjustment
    header += struct.pack("<I", 0) * 4      # Reserved
    header += struct.pack("<H", 0)          # Padding1
    # FamilyName
    header += struct.pack("<H", len(name)) + name
    header += struct.pack("<H", 0)          # Padding2
    header += struct.pack("<H", 0)          # StyleName
    header += struct.pack("<H", 0)          # Padding3
    header += struct.pack("<H", 0)          # VersionName
    header += struct.pack("<H", 0)          # Padding4
    header += struct.pack("<H", 0)          # FullName
    header += struct.pack("<H", 0)          # Padding5
    header += struct.pack("<H", 0)          # RootString
    total = len(header) + 4 + len(sfnt)
    data = struct.pack("<I", total) + header[4:] + sfnt
    dst.write_bytes(data)


def _render_font(font, dst: Path, opts: dict) -> None:
    """渲染字形预览：把字体里的字形轮廓画出来。"""
    from fontTools.pens.svgPathPen import SVGPathPen

    glyph_set = font.getGlyphSet()
    cmap = font.getBestCmap()
    # 取前 60 个有轮廓的字符
    chars = []
    for code in sorted(cmap):
        name = cmap[code]
        if name in glyph_set:
            try:
                glyph = glyph_set[name]
                if glyph.numberOfContours != 0:
                    chars.append((code, name))
            except Exception:  # noqa: BLE001
                pass
        if len(chars) >= 60:
            break
    if not chars:
        chars = [(code, cmap[code]) for code in sorted(cmap)[:60]]

    units = font["head"].unitsPerEm or 1000
    cols = 10
    cell = units * 1.25
    rows = -(-len(chars) // cols)
    w = cols * cell
    h = rows * cell
    paths = []
    for i, (code, name) in enumerate(chars):
        r, c = divmod(i, cols)
        ox = c * cell + units * 0.12
        oy = r * cell + units * 1.05
        pen = SVGPathPen(glyph_set)
        try:
            glyph_set[name].draw(pen)
        except Exception:  # noqa: BLE001
            continue
        d = pen.getCommands()
        if d:
            paths.append(f'<path transform="translate({ox:.1f},{oy:.1f}) '
                         f'scale(1,-1)" d="{d}"/>')
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:.0f} '
           f'{h:.0f}" width="{w:.0f}" height="{h:.0f}">'
           f'<rect width="100%" height="100%" fill="white"/>'
           f'<g fill="#222">{chr(10).join(paths)}</g></svg>')
    tmp = dst.with_suffix(".filee-tmp.svg")
    tmp.write_text(svg, encoding="utf-8")
    try:
        from .vector import _rasterize, _to_pdf
        if dst.suffix.lower() == ".pdf":
            _to_pdf(tmp, dst, opts)
        elif dst.suffix.lower() == ".svg":
            dst.write_text(svg, encoding="utf-8")
        else:
            _rasterize(tmp, dst, opts)
    finally:
        tmp.unlink(missing_ok=True)


# --------------------------------------------------------------------------
# FON（Windows 位图字体）-> 每个尺寸一个 TTF
# --------------------------------------------------------------------------

def fon_to_fonts(src: Path, dst: Path, opts: dict) -> None:
    """FON -> TTF（取第一个字体）。"""
    from fontTools.ttLib import TTFont
    data = src.read_bytes()
    ext = dst.suffix.lower().lstrip(".")
    # FON 通常是 NE/PE 可执行包装，内含 TTF 资源
    for magic in (b"\x00\x01\x00\x00", b"OTTO", b"true", b"ttcf"):
        i = data.find(magic)
        if i >= 0:
            import io
            try:
                font = TTFont(io.BytesIO(data[i:]))
                if ext in ("png", "jpg", "jpeg", "webp", "pdf", "svg"):
                    _render_font(font, dst, opts)
                else:
                    _save(font, dst, opts)
                return
            except Exception:  # noqa: BLE001
                continue
    raise RuntimeError("这个 FON 是纯位图字体，没有内嵌 TTF；"
                       "需要 fontforge 才能转换")


# --------------------------------------------------------------------------
# 注册
# --------------------------------------------------------------------------

converter(["ttf", "otf", "woff", "woff2", "eot", "ttc", "otc", "pfb", "pfa"],
          ["ttf", "otf", "woff", "woff2", "eot", "ttc", "svg", "png", "pdf",
           "jpg", "jpeg", "webp"],
          engine="fonttools", cost=1.0, label="字体转换",
          options=FONT_OPTIONS)(convert_font)

converter(["fon"], ["ttf", "otf", "woff", "woff2", "png", "pdf", "svg"],
          engine="fonttools", cost=2.0, label="FON 位图字体",
          options=FONT_OPTIONS)(fon_to_fonts)

def _bdf_to_ttf(src: Path, dst: Path, opts: dict) -> None:
    import shutil
    import subprocess
    ff = shutil.which("fontforge")
    if not ff:
        raise RuntimeError("BDF/PCF → TTF 需要 FontForge：winget install FontForge.FontForge")
    r = subprocess.run([ff, "-lang=ff", "-c",
                        f"Open($1); Generate($2); Close(); Quit()",
                        str(src), str(dst)],
                       capture_output=True, text=True, timeout=900)
    if not dst.exists():
        raise RuntimeError(f"FontForge 失败：{(r.stderr or '')[-300:]}")


# BDF / PCF（位图字体）-> TTF 需要 fontforge
converter(["bdf", "pcf", "ufo"], ["ttf", "otf", "woff", "woff2"],
          engine="fontforge", cost=4.0, label="位图字体 → 矢量字体",
          options=FONT_OPTIONS)(_bdf_to_ttf)
