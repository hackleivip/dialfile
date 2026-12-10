"""CAD 引擎：DXF / DWG（部分）/ Gerber PCB / G-code。

DXF 用 ezdxf（可选）；没装时用自写的轻量解析器覆盖 LINE / LWPOLYLINE /
POLYLINE / CIRCLE / ARC / TEXT / INSERT。
Gerber 和 G-code 自写解析 + SVG 渲染。
"""

from __future__ import annotations

import math
import re
from pathlib import Path

from ..registry import Option, converter

CAD_OPTIONS = (
    Option("stroke", "线条颜色", "text", "#1a1a2e"),
    Option("line_width", "线宽", "number", 1.0, min=0.1, max=20, step=0.1),
    Option("bg", "背景色", "text", "#ffffff"),
    Option("view", "视角", "select", "top",
           choices=(("top", "俯视"), ("iso", "等轴测")),
           help="仅 G-code 有效"),
    Option("scale", "渲染倍率", "number", 1.0, min=0.1, max=16, step=0.1),
)

CAD_SRC = ["dxf", "dwg", "gbr", "gtl", "gbl", "gto", "gbo", "gts", "gbs",
           "gko", "gm1", "gcode", "gco", "ngc", "nc", "cnc", "tap", "plt",
           "hpgl"]
CAD_DST = ["svg", "png", "jpg", "jpeg", "webp", "pdf", "dxf", "dwg"]


# --------------------------------------------------------------------------
# 中间表示：一组图元
# --------------------------------------------------------------------------

class Drawing:
    def __init__(self) -> None:
        self.lines: list[tuple[float, float, float, float]] = []
        self.polylines: list[list[tuple[float, float]]] = []
        self.circles: list[tuple[float, float, float]] = []
        self.arcs: list[tuple[float, float, float, float, float]] = []
        self.texts: list[tuple[float, float, str, float]] = []
        self.points: list[tuple[float, float]] = []

    def bounds(self):
        xs: list[float] = []
        ys: list[float] = []
        for x1, y1, x2, y2 in self.lines:
            xs += [x1, x2]
            ys += [y1, y2]
        for pl in self.polylines:
            for x, y in pl:
                xs.append(x)
                ys.append(y)
        for x, y, r in self.circles:
            xs += [x - r, x + r]
            ys += [y - r, y + r]
        for x, y, r, a1, a2 in self.arcs:
            xs += [x - r, x + r]
            ys += [y - r, y + r]
        for x, y, _t, _h in self.texts:
            xs.append(x)
            ys.append(y)
        for x, y in self.points:
            xs.append(x)
            ys.append(y)
        if not xs:
            return (0.0, 0.0, 1.0, 1.0)
        return (min(xs), min(ys), max(xs), max(ys))

    @property
    def empty(self) -> bool:
        return not (self.lines or self.polylines or self.circles or self.arcs
                    or self.texts or self.points)


# --------------------------------------------------------------------------
# DXF 读取
# --------------------------------------------------------------------------

def read_dxf(path: Path) -> Drawing:
    try:
        return _read_dxf_ezdxf(path)
    except ImportError:
        return _read_dxf_raw(path)
    except Exception:  # noqa: BLE001
        return _read_dxf_raw(path)


def _read_dxf_ezdxf(path: Path) -> Drawing:
    import ezdxf
    from ezdxf import units  # noqa: F401
    doc = ezdxf.readfile(str(path))
    d = Drawing()
    msp = doc.modelspace()
    for e in msp:
        t = e.dxftype()
        try:
            if t == "LINE":
                s, en = e.dxf.start, e.dxf.end
                d.lines.append((s.x, s.y, en.x, en.y))
            elif t == "LWPOLYLINE":
                pts = [(p[0], p[1]) for p in e.get_points("xy")]
                if e.closed and pts:
                    pts.append(pts[0])
                d.polylines.append(pts)
            elif t == "POLYLINE":
                pts = [(v.dxf.location.x, v.dxf.location.y)
                       for v in e.vertices]
                if e.is_closed and pts:
                    pts.append(pts[0])
                d.polylines.append(pts)
            elif t == "CIRCLE":
                c = e.dxf.center
                d.circles.append((c.x, c.y, e.dxf.radius))
            elif t == "ARC":
                c = e.dxf.center
                d.arcs.append((c.x, c.y, e.dxf.radius, e.dxf.start_angle,
                               e.dxf.end_angle))
            elif t in ("TEXT", "MTEXT"):
                p = e.dxf.insert
                txt = e.dxf.text if t == "TEXT" else e.plain_text()
                h = getattr(e.dxf, "height", 2.5) or 2.5
                d.texts.append((p.x, p.y, txt, h))
            elif t == "POINT":
                p = e.dxf.location
                d.points.append((p.x, p.y))
            elif t == "INSERT":
                # 块引用：展开其中的图元
                for sub in e.virtual_entities():
                    try:
                        st = sub.dxftype()
                        if st == "LINE":
                            s, en = sub.dxf.start, sub.dxf.end
                            d.lines.append((s.x, s.y, en.x, en.y))
                        elif st == "LWPOLYLINE":
                            pts = [(p[0], p[1]) for p in sub.get_points("xy")]
                            if sub.closed and pts:
                                pts.append(pts[0])
                            d.polylines.append(pts)
                        elif st == "CIRCLE":
                            c = sub.dxf.center
                            d.circles.append((c.x, c.y, sub.dxf.radius))
                    except Exception:  # noqa: BLE001
                        continue
        except Exception:  # noqa: BLE001
            continue
    return d


def _read_dxf_raw(path: Path) -> Drawing:
    """不依赖 ezdxf 的轻量 DXF 解析（覆盖常见图元）。"""
    d = Drawing()
    raw = path.read_bytes()
    text = raw.decode("utf-8", "ignore")
    lines = text.split("\n")
    pairs: list[tuple[int, str]] = []
    i = 0
    while i + 1 < len(lines):
        code = lines[i].strip()
        val = lines[i + 1].strip()
        i += 2
        try:
            pairs.append((int(code), val))
        except ValueError:
            continue

    in_entities = False
    ent: dict | None = None
    cur_poly: list[tuple[float, float]] = []
    closed = False

    def flush():
        nonlocal ent, cur_poly, closed
        if not ent:
            return
        t = ent.get("type")
        try:
            if t == "LINE":
                d.lines.append((ent.get("10", 0.0), ent.get("20", 0.0),
                                ent.get("11", 0.0), ent.get("21", 0.0)))
            elif t == "LWPOLYLINE":
                pts = list(cur_poly)
                if ent.get("closed") and pts:
                    pts.append(pts[0])
                if len(pts) >= 2:
                    d.polylines.append(pts)
            elif t == "POLYLINE":
                if len(cur_poly) >= 2:
                    pts = list(cur_poly)
                    if closed:
                        pts.append(pts[0])
                    d.polylines.append(pts)
            elif t == "CIRCLE":
                d.circles.append((ent.get("10", 0.0), ent.get("20", 0.0),
                                  ent.get("40", 0.0)))
            elif t == "ARC":
                d.arcs.append((ent.get("10", 0.0), ent.get("20", 0.0),
                               ent.get("40", 0.0), ent.get("50", 0.0),
                               ent.get("51", 360.0)))
            elif t in ("TEXT", "MTEXT"):
                d.texts.append((ent.get("10", 0.0), ent.get("20", 0.0),
                                ent.get("text", ""), ent.get("40", 2.5)))
            elif t == "POINT":
                d.points.append((ent.get("10", 0.0), ent.get("20", 0.0)))
        except Exception:  # noqa: BLE001
            pass
        ent = None
        cur_poly = []
        closed = False

    for code, val in pairs:
        if code == 0:
            flush()
            if val == "SECTION":
                in_entities = False
            elif val == "ENDSEC":
                in_entities = False
            elif val in ("LINE", "LWPOLYLINE", "POLYLINE", "CIRCLE", "ARC",
                         "TEXT", "MTEXT", "POINT", "VERTEX", "SEQEND"):
                ent = {"type": val}
            continue
        if code == 2 and val == "ENTITIES":
            in_entities = True
            continue
        if not ent:
            continue
        if code == 8:
            ent["layer"] = val
            continue
        if ent["type"] == "LWPOLYLINE" and code == 70:
            ent["closed"] = bool(int(val or 0) & 1)
            continue
        if ent["type"] == "POLYLINE" and code == 70:
            closed = bool(int(val or 0) & 1)
            continue
        if ent["type"] == "VERTEX":
            if code == 10:
                ent["_x"] = float(val)
            elif code == 20:
                cur_poly.append((ent.get("_x", 0.0), float(val)))
            continue
        if ent["type"] == "LWPOLYLINE" and code == 10:
            ent["_x"] = float(val)
            continue
        if ent["type"] == "LWPOLYLINE" and code == 20:
            cur_poly.append((ent.get("_x", 0.0), float(val)))
            continue
        if ent["type"] in ("TEXT", "MTEXT") and code == 1:
            ent["text"] = val
            continue
        if code in (10, 11, 20, 21, 40, 41, 42, 50, 51):
            try:
                ent[code] = float(val)
            except ValueError:
                pass
    flush()
    return d


# --------------------------------------------------------------------------
# Gerber 读取
# --------------------------------------------------------------------------

def read_gerber(path: Path) -> Drawing:
    d = Drawing()
    text = path.read_text(encoding="utf-8", errors="ignore")
    # 坐标格式：%FSLAX24Y24*%
    fmt = re.search(r"%FS[LT][AI]X(\d)(\d)Y(\d)(\d)\*%", text)
    xi, xd, yi, yd = (int(fmt.group(i)) for i in (1, 2, 3, 4)) if fmt else (2, 4, 2, 4)
    scale_x = 10 ** xd
    scale_y = 10 ** yd

    cur_x = cur_y = 0.0
    interp = "linear"
    region = False
    cur_poly: list[tuple[float, float]] = []

    def num(tok: str, sc: float) -> float:
        sign = -1 if tok.startswith("-") else 1
        t = tok.lstrip("+-")
        return sign * int(t or 0) / sc

    for raw in text.split("*"):
        line = raw.strip()
        if not line:
            continue
        if line.startswith("%") or line.startswith("G04"):
            continue
        m = re.match(r"^(?:G0*(\d+))?(?:X([+-]?\d+))?(?:Y([+-]?\d+))?"
                     r"(?:I([+-]?\d+))?(?:J([+-]?\d+))?(?:D0*(\d+))?$", line)
        if m:
            g, xs, ys, i_, j_, dcode = m.groups()
            if g == "1":
                interp = "linear"
            elif g == "2":
                interp = "cw"
            elif g == "3":
                interp = "ccw"
            elif g in ("36",):
                region = True
                cur_poly = []
            elif g in ("37",):
                if len(cur_poly) >= 3:
                    d.polylines.append(cur_poly + [cur_poly[0]])
                region = False
                cur_poly = []
            elif g == "74":
                interp = "single"
            elif g == "75":
                interp = "multi"
            nx = num(xs, scale_x) if xs else cur_x
            ny = num(ys, scale_y) if ys else cur_y
            if dcode:
                dc = int(dcode)
                if dc == 1:      # 画线
                    if interp == "linear":
                        if region:
                            cur_poly.append((nx, ny))
                        else:
                            d.lines.append((cur_x, cur_y, nx, ny))
                    else:
                        cx = cur_x + (num(i_, scale_x) if i_ else 0)
                        cy = cur_y + (num(j_, scale_y) if j_ else 0)
                        r = math.hypot(cur_x - cx, cur_y - cy)
                        a1 = math.degrees(math.atan2(cur_y - cy, cur_x - cx))
                        a2 = math.degrees(math.atan2(ny - cy, nx - cx))
                        if interp == "cw" and a2 > a1:
                            a2 -= 360
                        if interp == "ccw" and a2 < a1:
                            a2 += 360
                        d.arcs.append((cx, cy, r, a1, a2))
                elif dc == 2:    # 移动
                    if region:
                        if len(cur_poly) >= 3:
                            d.polylines.append(cur_poly + [cur_poly[0]])
                        cur_poly = [(nx, ny)]
                elif dc == 3:    # 曝光点
                    d.circles.append((nx, ny, 0.05))
            cur_x, cur_y = nx, ny
            continue
        if line.startswith("M02") or line.startswith("M00"):
            break
    if region and len(cur_poly) >= 3:
        d.polylines.append(cur_poly + [cur_poly[0]])
    return d


# --------------------------------------------------------------------------
# G-code 读取
# --------------------------------------------------------------------------

def read_gcode(path: Path) -> Drawing:
    d = Drawing()
    text = path.read_text(encoding="utf-8", errors="ignore")
    x = y = z = 0.0
    absolute = True
    for raw in text.splitlines():
        line = raw.split(";")[0].strip()
        if not line:
            continue
        if line.startswith("%"):
            continue
        if re.search(r"\bG90\b", line):
            absolute = True
        if re.search(r"\bG91\b", line):
            absolute = False
        if re.search(r"\bG28\b", line):
            x = y = z = 0.0
        nx, ny, nz = x, y, z
        for m in re.finditer(r"([XYZ])([-+]?\d*\.?\d+)", line, re.I):
            ax, val = m.group(1).upper(), float(m.group(2))
            if ax == "X":
                nx = val if absolute else x + val
            elif ax == "Y":
                ny = val if absolute else y + val
            else:
                nz = val if absolute else z + val
        if re.search(r"\bG0?[01]\b", line):
            d.lines.append((x, y, nx, ny))
        x, y, z = nx, ny, nz
    return d


def read_hpgl(path: Path) -> Drawing:
    """HPGL/PLT 绘图仪格式。"""
    d = Drawing()
    text = path.read_text(encoding="utf-8", errors="ignore")
    x = y = 0.0
    pen_down = False
    for cmd in re.findall(r"[A-Z]{2}[^;]*;?", text):
        op = cmd[:2]
        args = [float(v) for v in re.findall(r"[-+]?\d*\.?\d+", cmd[2:])]
        if op in ("PU", "PD"):
            pen_down = op == "PD"
            if len(args) >= 2:
                nx, ny = args[0], args[1]
                if pen_down:
                    d.lines.append((x, y, nx, ny))
                x, y = nx, ny
        elif op in ("PA", "PR"):
            pts = [(args[i], args[i + 1]) for i in range(0, len(args) - 1, 2)]
            for nx, ny in pts:
                if pen_down:
                    d.lines.append((x, y, nx, ny))
                x, y = nx, ny
        elif op in ("CI",):
            if args:
                d.circles.append((x, y, args[0]))
    return d


# --------------------------------------------------------------------------
# 渲染
# --------------------------------------------------------------------------

def to_svg(d: Drawing, opts: dict | None = None, view: str = "top") -> str:
    opts = opts or {}
    stroke = str(opts.get("stroke") or "#1a1a2e")
    lw = float(opts.get("line_width") or 1.0)
    bg = str(opts.get("bg") or "#ffffff")
    minx, miny, maxx, maxy = d.bounds()
    w = (maxx - minx) or 1.0
    h = (maxy - miny) or 1.0
    W, H, pad = 1000, 800, 40
    s = min((W - pad * 2) / w, (H - pad * 2) / h)

    def X(v):
        return pad + (v - minx) * s

    def Y(v):
        return H - pad - (v - miny) * s

    parts: list[str] = []
    for x1, y1, x2, y2 in d.lines:
        parts.append(f'<line x1="{X(x1):.2f}" y1="{Y(y1):.2f}" '
                     f'x2="{X(x2):.2f}" y2="{Y(y2):.2f}"/>')
    for pl in d.polylines:
        if len(pl) < 2:
            continue
        pts = " ".join(f"{X(p[0]):.2f},{Y(p[1]):.2f}" for p in pl)
        parts.append(f'<polyline points="{pts}"/>')
    for cx, cy, r in d.circles:
        parts.append(f'<circle cx="{X(cx):.2f}" cy="{Y(cy):.2f}" '
                     f'r="{max(0.5, r * s):.2f}"/>')
    for cx, cy, r, a1, a2 in d.arcs:
        if r <= 0:
            continue
        steps = max(8, int(abs(a2 - a1) / 5))
        pts = []
        for i in range(steps + 1):
            a = math.radians(a1 + (a2 - a1) * i / steps)
            pts.append(f"{X(cx + r * math.cos(a)):.2f},"
                       f"{Y(cy + r * math.sin(a)):.2f}")
        parts.append(f'<polyline points="{" ".join(pts)}"/>')
    for x, y in d.points:
        parts.append(f'<circle cx="{X(x):.2f}" cy="{Y(y):.2f}" r="1.5"/>')
    for x, y, txt, hgt in d.texts:
        fs = max(6.0, hgt * s)
        parts.append(f'<text x="{X(x):.2f}" y="{Y(y):.2f}" font-size="{fs:.1f}" '
                     f'fill="{stroke}" stroke="none">{_esc(txt)}</text>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" '
            f'width="{W}" height="{H}">'
            f'<rect width="100%" height="100%" fill="{bg}"/>'
            f'<g fill="none" stroke="{stroke}" stroke-width="{lw}" '
            f'stroke-linecap="round" stroke-linejoin="round">'
            + "".join(parts) + "</g></svg>")


def _esc(s: str) -> str:
    return (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def to_dxf(d: Drawing, dst: Path) -> None:
    """把 Drawing 写成 DXF（R12，最通用的版本）。"""
    lines = ["0", "SECTION", "2", "ENTITIES"]

    def add(code, val):
        lines.append(str(code))
        lines.append(str(val))

    for x1, y1, x2, y2 in d.lines:
        add(0, "LINE")
        add(8, "0")
        add(10, round(x1, 6))
        add(20, round(y1, 6))
        add(11, round(x2, 6))
        add(21, round(y2, 6))
    for pl in d.polylines:
        if len(pl) < 2:
            continue
        add(0, "POLYLINE")
        add(8, "0")
        add(66, 1)
        add(70, 0)
        for x, y in pl:
            add(0, "VERTEX")
            add(8, "0")
            add(10, round(x, 6))
            add(20, round(y, 6))
        add(0, "SEQEND")
    for cx, cy, r in d.circles:
        add(0, "CIRCLE")
        add(8, "0")
        add(10, round(cx, 6))
        add(20, round(cy, 6))
        add(40, round(r, 6))
    for cx, cy, r, a1, a2 in d.arcs:
        add(0, "ARC")
        add(8, "0")
        add(10, round(cx, 6))
        add(20, round(cy, 6))
        add(40, round(r, 6))
        add(50, round(a1, 6))
        add(51, round(a2, 6))
    for x, y, txt, hgt in d.texts:
        add(0, "TEXT")
        add(8, "0")
        add(10, round(x, 6))
        add(20, round(y, 6))
        add(40, round(hgt, 6))
        add(1, txt)
    for x, y in d.points:
        add(0, "POINT")
        add(8, "0")
        add(10, round(x, 6))
        add(20, round(y, 6))
    lines += ["0", "ENDSEC", "0", "EOF"]
    dst.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_dxf_from_svg(src: Path, dst: Path, opts: dict | None = None) -> None:
    """SVG -> DXF：解析 <line>/<polyline>/<path>/<circle>/<rect>。"""
    from lxml import etree
    d = Drawing()
    root = etree.parse(str(src)).getroot()
    ns = "{http://www.w3.org/2000/svg}"

    def walk(el):
        tag = etree.QName(el).localname
        if tag == "line":
            d.lines.append((float(el.get("x1", 0)), float(el.get("y1", 0)),
                            float(el.get("x2", 0)), float(el.get("y2", 0))))
        elif tag in ("polyline", "polygon"):
            nums = [float(v) for v in
                    re.findall(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?",
                               el.get("points", ""))]
            pts = [(nums[i], nums[i + 1]) for i in range(0, len(nums) - 1, 2)]
            if tag == "polygon" and pts:
                pts.append(pts[0])
            if len(pts) >= 2:
                d.polylines.append(pts)
        elif tag == "circle":
            d.circles.append((float(el.get("cx", 0)), float(el.get("cy", 0)),
                              float(el.get("r", 0))))
        elif tag == "rect":
            x, y = float(el.get("x", 0)), float(el.get("y", 0))
            w, h = float(el.get("width", 0)), float(el.get("height", 0))
            d.polylines.append([(x, y), (x + w, y), (x + w, y + h),
                                (x, y + h), (x, y)])
        elif tag == "path":
            _svg_path_to_polylines(el.get("d", ""), d)
        for child in el:
            walk(child)

    walk(root)
    if d.empty:
        raise RuntimeError("SVG 里没有可转换的图形")
    to_dxf(d, dst)


def _svg_path_to_polylines(d_attr: str, d: Drawing) -> None:
    """解析 SVG path 的 M/L/H/V/C/Z（贝塞尔按折线近似）。"""
    tokens = re.findall(r"[MmLlHhVvCcSsZz]|[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?",
                        d_attr)
    i = 0
    cx = cy = 0.0
    sx = sy = 0.0
    cmd = ""
    cur: list[tuple[float, float]] = []

    def num():
        nonlocal i
        v = float(tokens[i])
        i += 1
        return v

    def flush():
        nonlocal cur
        if len(cur) >= 2:
            d.polylines.append(cur)
        cur = []

    while i < len(tokens):
        tk = tokens[i]
        if re.match(r"[MmLlHhVvCcSsZz]", tk):
            cmd = tk
            i += 1
            if cmd in ("Z", "z"):
                if cur:
                    cur.append((sx, sy))
                flush()
                cx, cy = sx, sy
            continue
        try:
            if cmd == "M":
                flush()
                cx, cy = num(), num()
                sx, sy = cx, cy
                cur = [(cx, cy)]
                cmd = "L"
            elif cmd == "m":
                flush()
                cx += num()
                cy += num()
                sx, sy = cx, cy
                cur = [(cx, cy)]
                cmd = "l"
            elif cmd == "L":
                cx, cy = num(), num()
                cur.append((cx, cy))
            elif cmd == "l":
                cx += num()
                cy += num()
                cur.append((cx, cy))
            elif cmd == "H":
                cx = num()
                cur.append((cx, cy))
            elif cmd == "h":
                cx += num()
                cur.append((cx, cy))
            elif cmd == "V":
                cy = num()
                cur.append((cx, cy))
            elif cmd == "v":
                cy += num()
                cur.append((cx, cy))
            elif cmd in ("C", "c"):
                x1, y1, x2, y2, x3, y3 = (num() for _ in range(6))
                if cmd == "c":
                    x1, y1 = cx + x1, cy + y1
                    x2, y2 = cx + x2, cy + y2
                    x3, y3 = cx + x3, cy + y3
                for t in (0.25, 0.5, 0.75, 1.0):
                    bx = ((1 - t) ** 3 * cx + 3 * (1 - t) ** 2 * t * x1
                          + 3 * (1 - t) * t ** 2 * x2 + t ** 3 * x3)
                    by = ((1 - t) ** 3 * cy + 3 * (1 - t) ** 2 * t * y1
                          + 3 * (1 - t) * t ** 2 * y2 + t ** 3 * y3)
                    cur.append((bx, by))
                cx, cy = x3, y3
            else:
                i += 1
        except (IndexError, ValueError):
            break
    flush()


# --------------------------------------------------------------------------
# 主转换
# --------------------------------------------------------------------------

def _load(path: Path) -> Drawing:
    ext = path.suffix.lower().lstrip(".")
    if ext == "dxf":
        return read_dxf(path)
    if ext == "dwg":
        return _read_dwg(path)
    if ext in ("gbr", "gtl", "gbl", "gto", "gbo", "gts", "gbs", "gko", "gm1"):
        return read_gerber(path)
    if ext in ("gcode", "gco", "ngc", "nc", "cnc", "tap"):
        return read_gcode(path)
    if ext in ("plt", "hpgl"):
        return read_hpgl(path)
    raise RuntimeError(f"不支持读取 {ext}")


def _read_dwg(path: Path) -> Drawing:
    """DWG：优先用 LibreOffice Draw（能读 DWG），否则用 ODA 转换器。"""
    import shutil
    import subprocess
    from .. import env
    from .document import office_convert
    if env.has("libreoffice"):
        tmp = path.with_suffix(".filee-tmp.dxf")
        try:
            office_convert(path, tmp, {})
            return read_dxf(tmp)
        except Exception:  # noqa: BLE001
            pass
        finally:
            tmp.unlink(missing_ok=True)
    for tool in ("dwg2dxf", "ODAFileConverter"):
        p = shutil.which(tool)
        if p:
            tmp = path.with_suffix(".filee-tmp.dxf")
            r = subprocess.run([p, str(path), str(tmp)], capture_output=True,
                               text=True, timeout=900)
            if tmp.exists():
                try:
                    return read_dxf(tmp)
                finally:
                    tmp.unlink(missing_ok=True)
    raise RuntimeError(
        "DWG 是 AutoCAD 私有格式，需要 LibreOffice Draw 或 ODA File Converter。"
        "建议先在 AutoCAD 里另存为 DXF。")


def convert_cad(src: Path, dst: Path, opts: dict) -> None:
    d = _load(src)
    if d.empty:
        raise RuntimeError("文件里没有可解析的图形")
    ext = dst.suffix.lower().lstrip(".")
    if ext == "dxf":
        to_dxf(d, dst)
        return
    if ext == "dwg":
        raise RuntimeError("DWG 是私有格式，无法直接写出；请输出为 DXF")
    svg = to_svg(d, opts, str(opts.get("view") or "top"))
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


converter(CAD_SRC, CAD_DST, engine="builtin", cost=1.5, label="CAD 图纸转换",
          options=CAD_OPTIONS)(convert_cad)
