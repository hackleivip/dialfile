"""字幕引擎：SRT / ASS / SSA / WebVTT / SMI / LRC / TTML / MicroDVD / SCC。"""

from __future__ import annotations

import re
from pathlib import Path

from ..registry import Option, converter

SUB_OPTIONS = (
    Option("encoding", "文本编码", "select", "auto",
           choices=(("auto", "自动识别"), ("utf-8", "UTF-8"), ("gbk", "GBK"),
                    ("cp949", "CP949"), ("big5", "Big5"),
                    ("shift_jis", "Shift-JIS"))),
    Option("fps", "帧率", "number", 23.976, min=1, max=120, step=0.001,
           help="MicroDVD 等基于帧的格式需要"),
    Option("bom", "写 UTF-8 BOM", "bool", False),
)

SUB_SRC = ["srt", "ass", "ssa", "vtt", "webvtt", "smi", "sami", "lrc", "krc",
           "ttml", "dfxp", "sub", "microdvd", "scc", "sbv"]
SUB_DST = ["srt", "ass", "ssa", "vtt", "webvtt", "smi", "sami", "lrc", "ttml",
           "dfxp", "sub", "microdvd", "sbv", "txt"]

TIMECODE = re.compile(r"(\d+):(\d{2}):(\d{2})[.,](\d{1,3})")


# --------------------------------------------------------------------------
# 内部表示：(start_sec, end_sec, text)
# --------------------------------------------------------------------------

def parse_subtitle(path: Path, opts: dict | None = None) -> list[tuple[float, float, str]]:
    from .document import read_text
    text = read_text(path, opts or {})
    ext = path.suffix.lower().lstrip(".")
    if ext in ("ass", "ssa"):
        return _parse_ass(text)
    if ext in ("vtt", "webvtt"):
        return _parse_vtt(text)
    if ext in ("smi", "sami"):
        return _parse_smi(text)
    if ext in ("lrc", "krc"):
        return _parse_lrc(text)
    if ext in ("ttml", "dfxp"):
        return _parse_ttml(text)
    if ext == "sub":
        return _parse_microdvd(text, opts or {})
    if ext == "microdvd":
        return _parse_microdvd(text, opts or {})
    if ext == "scc":
        return _parse_scc(text)
    if ext == "sbv":
        return _parse_sbv(text)
    return _parse_srt(text)


def _parse_srt(text: str):
    cues = []
    blocks = re.split(r"\r?\n\r?\n+", text.strip())
    for b in blocks:
        lines = [ln for ln in b.split("\n") if ln.strip() != ""]
        if not lines:
            continue
        # 第一行可能是序号
        idx = 0
        if lines[0].strip().isdigit() and len(lines) > 1:
            idx = 1
        if idx >= len(lines):
            continue
        m = TIMECODE.search(lines[idx])
        if not m:
            continue
        times = TIMECODE.findall(lines[idx])
        if len(times) < 2:
            continue
        st = _tc(times[0])
        en = _tc(times[1])
        body = "\n".join(lines[idx + 1:]).strip()
        cues.append((st, en, body))
    return cues


def _tc(m) -> float:
    h, mi, s, ms = m
    return int(h) * 3600 + int(mi) * 60 + int(s) + int(ms.ljust(3, "0")) / 1000.0


def _parse_ass(text: str):
    cues = []
    for line in text.split("\n"):
        if not line.startswith("Dialogue:"):
            continue
        rest = line[len("Dialogue:"):].lstrip()
        parts = rest.split(",", 9)
        if len(parts) < 10:
            continue
        try:
            st = _ass_time(parts[1])
            en = _ass_time(parts[2])
        except (ValueError, IndexError):
            continue
        body = parts[9]
        body = re.sub(r"\{[^}]*\}", "", body)       # 去样式标签
        body = body.replace("\\N", "\n").replace("\\n", "\n")
        cues.append((st, en, body.strip()))
    cues.sort(key=lambda c: c[0])
    return cues


def _ass_time(s: str) -> float:
    s = s.strip()
    m = re.match(r"(\d+):(\d{2}):(\d{2})[.,](\d{1,3})", s)
    if not m:
        raise ValueError(s)
    h, mi, sec, cs = m.groups()
    return int(h) * 3600 + int(mi) * 60 + int(sec) + int(cs.ljust(2, "0")) / 100.0


def _parse_vtt(text: str):
    text = re.sub(r"^WEBVTT[^\n]*\n?", "", text)
    text = re.sub(r"NOTE[^\n]*\n(?:[^\n]+\n)*\n", "", text)
    cues = []
    blocks = re.split(r"\r?\n\r?\n+", text.strip())
    for b in blocks:
        lines = [ln for ln in b.split("\n") if ln.strip()]
        if not lines:
            continue
        ti = 0
        if "-->" not in lines[0] and len(lines) > 1 and "-->" in lines[1]:
            ti = 1
        if ti >= len(lines) or "-->" not in lines[ti]:
            continue
        times = TIMECODE.findall(lines[ti])
        if len(times) < 2:
            # VTT 允许 mm:ss.mmm
            times = _vtt_short(lines[ti])
            if len(times) < 2:
                continue
        st, en = _tc(times[0]), _tc(times[1])
        body = "\n".join(lines[ti + 1:])
        body = re.sub(r"<[^>]+>", "", body)
        cues.append((st, en, body.strip()))
    return cues


def _vtt_short(line: str):
    out = []
    for m in re.finditer(r"(\d{1,2}):(\d{2})[.,](\d{1,3})", line):
        mi, s, ms = m.groups()
        out.append(("0", mi, s, ms))
    return out


def _parse_smi(text: str):
    cues = []
    # <SYNC Start=1234><P Class=..>text
    for m in re.finditer(r"<SYNC\s+Start=(\d+)>(.*?)(?=<SYNC|\Z)", text,
                         re.S | re.I):
        start = int(m.group(1)) / 1000.0
        body = re.sub(r"<[^>]+>", "", m.group(2))
        body = body.replace("&nbsp;", " ").replace("&amp;", "&").strip()
        cues.append([start, start + 3.0, body])
    for i in range(len(cues) - 1):
        cues[i][1] = cues[i + 1][0]
    if cues:
        cues[-1][1] = cues[-1][0] + 3.0
    return [(a, b, c) for a, b, c in cues if c]


def _parse_lrc(text: str):
    cues = []
    for line in text.split("\n"):
        times = re.findall(r"\[(\d+):(\d{2})(?:[.:](\d{1,3}))?\]", line)
        if not times:
            continue
        body = re.sub(r"\[.*?\]", "", line).strip()
        for m, s, ms in times:
            st = int(m) * 60 + int(s) + (int(ms.ljust(2, "0")) / 100.0 if ms else 0)
            cues.append([st, st + 4.0, body])
    cues.sort(key=lambda c: c[0])
    for i in range(len(cues) - 1):
        cues[i][1] = cues[i + 1][0]
    if cues:
        cues[-1][1] = cues[-1][0] + 4.0
    return [(a, b, c) for a, b, c in cues if c]


def _parse_ttml(text: str):
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(text, "lxml-xml")
    cues = []
    for p in soup.find_all("p"):
        st = _ttml_time(p.get("begin") or "")
        en = _ttml_time(p.get("end") or "")
        if en <= st:
            en = st + 3.0
        body = p.get_text(" ", strip=True)
        if body:
            cues.append((st, en, body))
    return cues


def _ttml_time(s: str) -> float:
    s = s.strip()
    if not s:
        return 0.0
    m = re.match(r"(\d+):(\d{2}):(\d{2})[.,](\d{1,3})", s)
    if m:
        return _tc(m.groups())
    m = re.match(r"(\d+)(?:\.(\d+))?s", s)
    if m:
        return float(m.group(1)) + float("0." + (m.group(2) or "0"))
    m = re.match(r"(\d+)ms", s)
    if m:
        return int(m.group(1)) / 1000.0
    return 0.0


def _parse_microdvd(text: str, opts: dict):
    try:
        fps = float(opts.get("fps") or 23.976)
    except (TypeError, ValueError):
        fps = 23.976
    fps = fps or 23.976
    cues = []
    for line in text.split("\n"):
        m = re.match(r"\{(\d+)\}\{(\d+)\}(.*)", line.strip())
        if not m:
            continue
        st = int(m.group(1)) / fps
        en = int(m.group(2)) / fps
        body = m.group(3).replace("|", "\n")
        cues.append((st, en, body))
    return cues


def _parse_sbv(text: str):
    cues = []
    blocks = re.split(r"\r?\n\r?\n+", text.strip())
    for b in blocks:
        lines = b.split("\n")
        if len(lines) < 2:
            continue
        m = re.findall(r"(\d+):(\d{2}):(\d{2})[.,](\d{1,3})", lines[0])
        if len(m) < 2:
            continue
        cues.append((_tc(m[0]), _tc(m[1]), "\n".join(lines[1:]).strip()))
    return cues


def _parse_scc(text: str):
    """Scenarist Closed Caption：简化处理，只保留时间与文本。"""
    cues = []
    cur_start = 0.0
    buf: list[str] = []
    for line in text.split("\n"):
        s = line.strip()
        if not s or s.startswith("Scenarist_SCC"):
            continue
        m = re.match(r"(\d+):(\d{2}):(\d{2})[;:](\d{2})", s)
        if m:
            if buf:
                cues.append((cur_start, cur_start + 2.0, " ".join(buf)))
                buf = []
            cur_start = (int(m.group(1)) * 3600 + int(m.group(2)) * 60
                         + int(m.group(3)) + int(m.group(4)) / 30.0)
            continue
        # 十六进制字码对
        words = s.split()
        chars = []
        for w in words:
            try:
                v = int(w, 16)
            except ValueError:
                continue
            if 0x20 <= v <= 0x7E:
                chars.append(chr(v))
        if chars:
            buf.append("".join(chars))
    if buf:
        cues.append((cur_start, cur_start + 2.0, " ".join(buf)))
    return cues


# --------------------------------------------------------------------------
# 输出
# --------------------------------------------------------------------------

def _fmt_srt(t: float) -> str:
    t = max(0.0, t)
    h = int(t // 3600)
    m = int(t % 3600 // 60)
    s = int(t % 60)
    ms = int(round((t - int(t)) * 1000))
    if ms == 1000:
        ms = 999
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _fmt_vtt(t: float) -> str:
    return _fmt_srt(t).replace(",", ".")


def _fmt_ass(t: float) -> str:
    h = int(t // 3600)
    m = int(t % 3600 // 60)
    s = t % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def _fmt_ttml(t: float) -> str:
    return _fmt_vtt(t)


def write_subtitle(cues, dst: Path, opts: dict | None = None) -> None:
    opts = opts or {}
    ext = dst.suffix.lower().lstrip(".")
    lines: list[str] = []

    if ext == "srt":
        for i, (st, en, body) in enumerate(cues, 1):
            lines.append(str(i))
            lines.append(f"{_fmt_srt(st)} --> {_fmt_srt(en)}")
            lines.append(body)
            lines.append("")
    elif ext in ("vtt", "webvtt"):
        lines.append("WEBVTT")
        lines.append("")
        for st, en, body in cues:
            lines.append(f"{_fmt_vtt(st)} --> {_fmt_vtt(en)}")
            lines.append(body)
            lines.append("")
    elif ext in ("ass", "ssa"):
        lines += ["[Script Info]",
                  "ScriptType: v4.00+",
                  "PlayResX: 1920", "PlayResY: 1080",
                  "", "[V4+ Styles]",
                  "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
                  "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
                  "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
                  "Alignment, MarginL, MarginR, MarginV, Encoding",
                  "Style: Default,Arial,48,&H00FFFFFF,&H000000FF,&H00000000,"
                  "&H80000000,0,0,0,0,100,100,0,0,1,2,1,2,20,20,40,1",
                  "", "[Events]",
                  "Format: Layer, Start, End, Style, Name, MarginL, MarginR, "
                  "MarginV, Effect, Text"]
        for st, en, body in cues:
            txt = body.replace("\n", "\\N")
            lines.append(f"Dialogue: 0,{_fmt_ass(st)},{_fmt_ass(en)},Default,,"
                         f"0,0,0,,{txt}")
    elif ext in ("smi", "sami"):
        lines += ["<SAMI>", "<HEAD>", "<STYLE TYPE=\"text/css\">",
                  "<!--", "P { font-family: Arial; font-size: 18pt; "
                  "text-align: center; color: #ffffff; }", "-->",
                  "</STYLE>", "</HEAD>", "<BODY>"]
        for st, en, body in cues:
            ms = int(st * 1000)
            esc = (body.replace("&", "&amp;").replace("<", "&lt;")
                   .replace(">", "&gt;").replace("\n", "<br>"))
            lines.append(f"<SYNC Start={ms}><P Class=ENUSCC>{esc}</P>")
        lines.append("</BODY></SAMI>")
    elif ext == "lrc":
        lines.append("[ti:]")
        for st, en, body in cues:
            m = int(st // 60)
            s = st % 60
            lines.append(f"[{m:02d}:{s:05.2f}]{body.replace(chr(10), ' ')}")
    elif ext in ("ttml", "dfxp"):
        lines += ["<?xml version=\"1.0\" encoding=\"utf-8\"?>",
                  "<tt xmlns=\"http://www.w3.org/ns/ttml\">", "<body>", "<div>"]
        for st, en, body in cues:
            esc = (body.replace("&", "&amp;").replace("<", "&lt;")
                   .replace(">", "&gt;"))
            lines.append(f'<p begin="{_fmt_ttml(st)}" end="{_fmt_ttml(en)}">'
                         f'{esc}</p>')
        lines += ["</div>", "</body>", "</tt>"]
    elif ext in ("sub", "microdvd"):
        try:
            fps = float(opts.get("fps") or 23.976)
        except (TypeError, ValueError):
            fps = 23.976
        fps = fps or 23.976
        for st, en, body in cues:
            lines.append("{%d}{%d}%s" % (int(st * fps), int(en * fps),
                                         body.replace("\n", "|")))
    elif ext == "sbv":
        for st, en, body in cues:
            lines.append(f"{_fmt_vtt(st)},{_fmt_vtt(en)}")
            lines.append(body)
            lines.append("")
    elif ext in ("txt", "log"):
        for st, en, body in cues:
            lines.append(f"[{_fmt_vtt(st)} - {_fmt_vtt(en)}] {body}")
    else:
        raise RuntimeError(f"不支持输出为 {ext}")

    text = "\n".join(lines)
    enc = "utf-8-sig" if opts.get("bom") else "utf-8"
    dst.write_text(text, encoding=enc)


# --------------------------------------------------------------------------
# 注册
# --------------------------------------------------------------------------

def convert_subtitle(src: Path, dst: Path, opts: dict) -> None:
    cues = parse_subtitle(src, opts)
    if not cues:
        raise RuntimeError("没有解析到字幕条目")
    write_subtitle(cues, dst, opts)


converter(SUB_SRC, SUB_DST, engine="builtin", cost=1.0, label="字幕互转",
          options=SUB_OPTIONS)(convert_subtitle)


# --------------------------------------------------------------------------
# 视频内嵌字幕轨 <-> 字幕文件（由 media 引擎调用）
# --------------------------------------------------------------------------

def extract_subtitle_track(src: Path, dst: Path, opts: dict) -> None:
    """用 ffmpeg 把视频里的字幕轨导出成 SRT。"""
    import subprocess
    from .. import env
    ff = env.find_ffmpeg()
    if not ff:
        raise RuntimeError("需要 FFmpeg")
    stream = str(opts.get("subtitle_track") or "0:s:0")
    cmd = [ff, "-y", "-i", str(src), "-map", f"0:{stream}" if stream.startswith("0:")
           else stream, "-f", "srt", str(dst)]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
    if not dst.exists():
        raise RuntimeError(f"没有找到字幕轨：{(r.stderr or '')[-300:]}")
