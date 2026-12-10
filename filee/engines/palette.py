"""调色板引擎：GIMP GPL / Adobe ACT / JASC PAL / RIFF PAL / HEX 列表。"""

from __future__ import annotations

import struct
from pathlib import Path

from ..registry import Option, converter

PALETTE_OPTIONS = (
    Option("columns", "色板列数", "number", 16, min=1, max=64, step=1),
    Option("swatch", "色块边长", "number", 40, min=4, max=400, step=2),
    Option("show_hex", "显示色值", "bool", False),
)

PAL_SRC = ["gpl", "act", "pal", "hex", "css"]
PAL_DST = ["gpl", "act", "pal", "hex", "txt", "json", "png", "jpg", "jpeg",
           "svg", "pdf", "webp"]

# 常见颜色的 CSS 名字（简版，够用）
_CSS_NAMES = {
    "black": (0, 0, 0), "white": (255, 255, 255), "red": (255, 0, 0),
    "green": (0, 128, 0), "blue": (0, 0, 255), "yellow": (255, 255, 0),
    "cyan": (0, 255, 255), "magenta": (255, 0, 255), "gray": (128, 128, 128),
    "grey": (128, 128, 128), "orange": (255, 165, 0), "purple": (128, 0, 128),
    "pink": (255, 192, 203), "brown": (165, 42, 42), "lime": (0, 255, 0),
    "navy": (0, 0, 128), "teal": (0, 128, 128), "silver": (192, 192, 192),
    "gold": (255, 215, 0), "maroon": (128, 0, 0), "olive": (128, 128, 0),
}


def read_palette(path: Path, opts: dict | None = None) -> list[tuple[int, int, int]]:
    ext = path.suffix.lower().lstrip(".")
    data = path.read_bytes()

    if ext == "act":
        return _read_act(data)
    if ext == "pal":
        return _read_pal(data)
    if ext == "gpl":
        return _read_gpl(data)
    # hex / txt / css：每行一个 #RRGGBB 或 RRGGBB
    from .document import read_text
    text = read_text(path, opts or {})
    out = []
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith(("/*", "//", "*")):
            continue
        for tok in _extract_colors(s):
            out.append(tok)
    if not out:
        raise RuntimeError("没有解析到颜色")
    return out


def _extract_colors(line: str):
    import re
    out = []
    for m in re.finditer(r"#([0-9a-fA-F]{6})\b", line):
        h = m.group(1)
        out.append((int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)))
    if not out:
        for m in re.finditer(r"\b([0-9a-fA-F]{6})\b", line):
            h = m.group(1)
            out.append((int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)))
    if not out:
        for m in re.finditer(r"\b([0-9a-fA-F]{3})\b", line):
            h = m.group(1)
            out.append((int(h[0] * 2, 16), int(h[1] * 2, 16), int(h[2] * 2, 16)))
    if not out:
        low = line.lower().strip().rstrip(";")
        if low in _CSS_NAMES:
            out.append(_CSS_NAMES[low])
    return out


def _read_act(data: bytes) -> list[tuple[int, int, int]]:
    """Adobe Color Table：前 768 字节是 256 个 RGB。"""
    out = []
    n = len(data) // 3
    for i in range(min(n, 256)):
        r, g, b = data[i * 3], data[i * 3 + 1], data[i * 3 + 2]
        if (r, g, b) == (255, 255, 255) and i > 0:
            continue
        out.append((r, g, b))
    return out or [(0, 0, 0)]


def _read_pal(data: bytes) -> list[tuple[int, int, int]]:
    """PAL 有两种：JASC-PAL 文本 和 RIFF PAL 二进制。"""
    if data.startswith(b"JASC-PAL"):
        lines = data.decode("ascii", "ignore").splitlines()
        out = []
        for ln in lines[3:]:
            p = ln.split()
            if len(p) >= 3:
                try:
                    out.append((int(p[0]), int(p[1]), int(p[2])))
                except ValueError:
                    continue
        return out
    if data[:4] == b"RIFF" and data[8:12] == b"PAL ":
        out = []
        # 找 data 块
        i = 12
        while i + 8 <= len(data):
            cid = data[i:i + 4]
            size = struct.unpack("<I", data[i + 4:i + 8])[0]
            if cid == b"data":
                body = data[i + 8:i + 8 + size]
                if len(body) >= 4:
                    n = struct.unpack("<H", body[2:4])[0]
                    for k in range(min(n, (len(body) - 4) // 4)):
                        r, g, b, _a = body[4 + k * 4:8 + k * 4]
                        out.append((r, g, b))
                break
            i += 8 + size + (size & 1)
        return out
    # 裸 RGB
    out = []
    for i in range(0, len(data) - 2, 3):
        out.append((data[i], data[i + 1], data[i + 2]))
    return out


def _read_gpl(data: bytes) -> list[tuple[int, int, int]]:
    text = data.decode("utf-8", "ignore")
    out = []
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("#") or s.upper().startswith("GIMP"):
            continue
        p = s.split()
        if len(p) >= 3:
            try:
                out.append((int(p[0]), int(p[1]), int(p[2])))
            except ValueError:
                continue
    return out


# --------------------------------------------------------------------------
# 写出
# --------------------------------------------------------------------------

def write_palette(colors, dst: Path, opts: dict | None = None) -> None:
    opts = opts or {}
    ext = dst.suffix.lower().lstrip(".")
    colors = _coerce(colors)

    if ext == "gpl":
        lines = ["GIMP Palette", f"Name: {dst.stem}", "Columns: 16", "#"]
        for i, (r, g, b) in enumerate(colors):
            lines.append(f"{r:3d} {g:3d} {b:3d}\t#{r:02X}{g:02X}{b:02X}")
        dst.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return
    if ext == "act":
        buf = bytearray()
        for i in range(256):
            if i < len(colors):
                buf += bytes(colors[i])
            else:
                buf += b"\xff\xff\xff"
        dst.write_bytes(bytes(buf[:768]))
        return
    if ext == "pal":
        lines = ["JASC-PAL", "0100", str(len(colors))]
        for r, g, b in colors:
            lines.append(f"{r} {g} {b}")
        dst.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return
    if ext == "hex":
        dst.write_text("\n".join(f"#{r:02X}{g:02X}{b:02X}" for r, g, b in colors)
                       + "\n", encoding="utf-8")
        return
    if ext in ("txt", "log"):
        dst.write_text("\n".join(
            f"#{r:02X}{g:02X}{b:02X}\t{r}\t{g}\t{b}" for r, g, b in colors)
            + "\n", encoding="utf-8")
        return
    if ext == "json":
        import json
        dst.write_text(json.dumps(
            [{"hex": f"#{r:02X}{g:02X}{b:02X}", "r": r, "g": g, "b": b}
             for r, g, b in colors], indent=2), encoding="utf-8")
        return
    if ext == "css":
        dst.write_text("\n".join(
            f"--color-{i + 1}: #{r:02X}{g:02X}{b:02X};" for i, (r, g, b)
            in enumerate(colors)) + "\n", encoding="utf-8")
        return
    if ext in ("png", "jpg", "jpeg", "webp", "svg", "pdf"):
        _swatch(colors, dst, opts)
        return
    raise RuntimeError(f"不支持输出为 {ext}")


def _coerce(colors) -> list[tuple[int, int, int]]:
    out = []
    for c in colors:
        if isinstance(c, (list, tuple)) and len(c) >= 3:
            try:
                out.append((int(c[0]), int(c[1]), int(c[2])))
            except (TypeError, ValueError):
                continue
        elif isinstance(c, str):
            for tok in _extract_colors(c):
                out.append(tok)
    return out or [(0, 0, 0)]


def _swatch(colors, dst: Path, opts: dict) -> None:
    try:
        cols = int(float(opts.get("columns") or 16))
    except (TypeError, ValueError):
        cols = 16
    cols = max(1, min(64, cols))
    try:
        cell = int(float(opts.get("swatch") or 40))
    except (TypeError, ValueError):
        cell = 40
    cell = max(4, min(400, cell))
    show = bool(opts.get("show_hex"))
    pad = 2
    rows = -(-len(colors) // cols)
    h = cell + (14 if show else 0)
    W = cols * (cell + pad) + pad
    H = rows * (h + pad) + pad
    parts = [f'<rect width="{W}" height="{H}" fill="#ffffff"/>']
    for i, (r, g, b) in enumerate(colors):
        rr, cc = divmod(i, cols)
        x = pad + cc * (cell + pad)
        y = pad + rr * (h + pad)
        parts.append(f'<rect x="{x}" y="{y}" width="{cell}" height="{cell}" '
                     f'fill="#{r:02X}{g:02X}{b:02X}" stroke="#e0e0e0" '
                     f'stroke-width="0.5"/>')
        if show:
            parts.append(f'<text x="{x + cell / 2}" y="{y + cell + 11}" '
                         f'font-size="9" font-family="monospace" '
                         f'text-anchor="middle" fill="#333">'
                         f'#{r:02X}{g:02X}{b:02X}</text>')
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" '
           f'width="{W}" height="{H}">' + "".join(parts) + "</svg>")
    ext = dst.suffix.lower().lstrip(".")
    if ext == "svg":
        dst.write_text(svg, encoding="utf-8")
        return
    tmp = dst.with_suffix(".filee-tmp.svg")
    tmp.write_text(svg, encoding="utf-8")
    try:
        from .vector import _rasterize, _to_pdf
        if ext == "pdf":
            _to_pdf(tmp, dst, opts)
        else:
            _rasterize(tmp, dst, opts)
    finally:
        tmp.unlink(missing_ok=True)


# --------------------------------------------------------------------------
# 注册
# --------------------------------------------------------------------------

def convert_palette(src: Path, dst: Path, opts: dict) -> None:
    colors = read_palette(src, opts)
    write_palette(colors, dst, opts)


converter(PAL_SRC, PAL_DST, engine="builtin", cost=1.0, label="调色板互转",
          options=PALETTE_OPTIONS)(convert_palette)
