"""数据引擎：JSON / YAML / TOML / XML / CSV / TSV / XLSX / vCard / iCalendar /
调色板 / 序列比对文件。"""

from __future__ import annotations

import json
from pathlib import Path

from ..registry import Option, converter

DATA_OPTIONS = (
    Option("indent", "缩进", "number", 2, min=0, max=8, step=1),
    Option("encoding", "文本编码", "select", "auto",
           choices=(("auto", "自动识别"), ("utf-8", "UTF-8"), ("gbk", "GBK"),
                    ("big5", "Big5"), ("cp949", "CP949"), ("latin-1", "Latin-1"))),
    Option("sort_keys", "键排序", "bool", False),
    Option("header", "首行是表头", "bool", True),
)

DATA_SRC = ["json", "jsonl", "ndjson", "yaml", "yml", "toml", "xml", "csv",
            "tsv", "xlsx", "xlsm", "vcf", "vcard", "ics", "ical", "icalendar",
            "nexus", "nex", "fasta", "fa", "phy", "phylip", "gpl", "act",
            "pal", "hex", "html", "htm"]
DATA_DST = ["json", "jsonl", "ndjson", "yaml", "yml", "toml", "xml", "csv",
            "tsv", "xlsx", "vcf", "vcard", "ics", "ical", "html", "htm",
            "nexus", "nex", "fasta", "fa", "phy", "gpl", "act", "txt"]


# --------------------------------------------------------------------------
# 读
# --------------------------------------------------------------------------

def read_data(path: Path, opts: dict | None = None):
    """返回 dict / list / list[list] 中的一种。"""
    opts = opts or {}
    ext = path.suffix.lower().lstrip(".")
    from .document import read_text

    if ext == "json":
        return json.loads(read_text(path, opts))
    if ext in ("jsonl", "ndjson"):
        return [json.loads(ln) for ln in read_text(path, opts).splitlines()
                if ln.strip()]
    if ext in ("yaml", "yml"):
        import yaml
        return yaml.safe_load(read_text(path, opts))
    if ext == "toml":
        import tomllib
        return tomllib.loads(read_text(path, opts))
    if ext == "xml":
        import xmltodict
        return xmltodict.parse(read_text(path, opts))
    if ext in ("csv", "tsv"):
        from .spreadsheet import read_rows
        return read_rows(path, opts)
    if ext in ("xlsx", "xlsm"):
        from .spreadsheet import read_rows
        return read_rows(path, opts)
    if ext in ("vcf", "vcard"):
        return _read_vcard(path, opts)
    if ext in ("ics", "ical", "icalendar"):
        return _read_ical(path, opts)
    if ext in ("nexus", "nex"):
        return _read_nexus(path, opts)
    if ext in ("fasta", "fa"):
        return _read_fasta(path, opts)
    if ext in ("phy", "phylip"):
        return _read_phylip(path, opts)
    if ext in ("gpl", "act", "pal", "hex"):
        from .palette import read_palette
        return read_palette(path, opts)
    if ext in ("html", "htm"):
        from .spreadsheet import read_rows
        return read_rows(path, opts)
    raise RuntimeError(f"不支持读取 {ext}")


def _read_vcard(path: Path, opts: dict):
    import vobject
    text = _read_text(path, opts)
    out = []
    for card in vobject.readComponents(text):
        rec = {}
        for key in ("fn", "n", "email", "tel", "org", "title", "adr", "note",
                    "bday", "url"):
            try:
                v = getattr(card, key)
                rec[key.upper()] = str(v.value)
            except AttributeError:
                pass
        if rec:
            out.append(rec)
    return out or [{}]


def _read_ical(path: Path, opts: dict):
    from icalendar import Calendar
    cal = Calendar.from_ical(_read_text(path, opts))
    out = []
    for comp in cal.walk():
        if comp.name != "VEVENT":
            continue
        rec = {}
        for key in ("SUMMARY", "DTSTART", "DTEND", "LOCATION", "DESCRIPTION",
                    "UID", "ORGANIZER", "ATTENDEE", "RRULE"):
            if key in comp:
                val = comp[key]
                rec[key] = str(getattr(val, "dt", val))
        out.append(rec)
    return out or [{}]


def _read_text(path: Path, opts: dict) -> str:
    from .document import read_text
    return read_text(path, opts)


def _read_nexus(path: Path, opts: dict):
    text = _read_text(path, opts)
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines or not lines[0].upper().startswith("#NEXUS"):
        raise RuntimeError("不是 NEXUS 文件")
    taxa: list[str] = []
    matrix: list[list[str]] = []
    in_matrix = False
    for ln in lines[1:]:
        s = ln.strip()
        if not s or s.startswith("["):
            continue
        low = s.lower()
        if low.startswith("begin data"):
            in_matrix = True
            continue
        if low.startswith("end"):
            in_matrix = False
            continue
        if low.startswith("dimensions") or low.startswith("format") or \
                low.startswith("matrix") or low.startswith("endblock"):
            continue
        if in_matrix or low.startswith("matrix"):
            parts = s.split()
            if len(parts) >= 2:
                taxa.append(parts[0])
                matrix.append(parts[1:])
    rows = [["taxon", *[f"site{i + 1}" for i in
                        range(max((len(r) for r in matrix), default=0))]]]
    for t, m in zip(taxa, matrix):
        rows.append([t, *m])
    return rows


def _read_fasta(path: Path, opts: dict):
    text = _read_text(path, opts)
    rows = [["name", "sequence"]]
    name = ""
    buf: list[str] = []
    for line in text.splitlines():
        s = line.strip()
        if s.startswith(">"):
            if name:
                rows.append([name, "".join(buf)])
            name = s[1:].split()[0] if s[1:].strip() else ""
            buf = []
        elif s:
            buf.append(s)
    if name:
        rows.append([name, "".join(buf)])
    return rows


def _read_phylip(path: Path, opts: dict):
    text = _read_text(path, opts)
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        return [["name", "sequence"]]
    first = lines[0].split()
    if len(first) >= 2 and all(p.isdigit() for p in first[:2]):
        lines = lines[1:]
    rows = [["name", "sequence"]]
    for ln in lines:
        parts = ln.split(None, 1)
        if len(parts) == 2:
            rows.append([parts[0], parts[1].replace(" ", "")])
        elif parts:
            rows.append([parts[0], ""])
    return rows


# --------------------------------------------------------------------------
# 写
# --------------------------------------------------------------------------

def write_data(data, dst: Path, opts: dict | None = None) -> None:
    opts = opts or {}
    ext = dst.suffix.lower().lstrip(".")
    try:
        indent = int(float(opts.get("indent") or 2))
    except (TypeError, ValueError):
        indent = 2
    sort = bool(opts.get("sort_keys"))

    if ext == "json":
        dst.write_text(json.dumps(data, ensure_ascii=False, indent=indent or None,
                                  sort_keys=sort, default=str), encoding="utf-8")
        return
    if ext in ("jsonl", "ndjson"):
        items = data if isinstance(data, list) else [data]
        lines = [json.dumps(x, ensure_ascii=False, sort_keys=sort, default=str)
                 for x in items]
        dst.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return
    if ext in ("yaml", "yml"):
        import yaml
        dst.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=sort,
                                      default_flow_style=False), encoding="utf-8")
        return
    if ext == "toml":
        import tomli_w
        if not isinstance(data, dict):
            data = {"data": data}
        dst.write_bytes(tomli_w.dumps(data).encode("utf-8"))
        return
    if ext == "xml":
        import xmltodict
        if not isinstance(data, dict):
            data = {"root": data}
        dst.write_text(xmltodict.unparse(data, pretty=True), encoding="utf-8")
        return
    if ext in ("csv", "tsv", "xlsx", "html", "htm", "txt", "md", "markdown"):
        from .spreadsheet import write_rows
        rows = _to_rows(data, opts)
        write_rows(rows, dst, opts)
        return
    if ext in ("vcf", "vcard"):
        _write_vcard(data, dst)
        return
    if ext in ("ics", "ical"):
        _write_ical(data, dst)
        return
    if ext in ("nexus", "nex"):
        _write_nexus(data, dst)
        return
    if ext in ("fasta", "fa"):
        _write_fasta(data, dst)
        return
    if ext in ("phy", "phylip"):
        _write_phylip(data, dst)
        return
    if ext in ("gpl", "act", "hex"):
        from .palette import write_palette
        write_palette(data, dst, opts)
        return
    raise RuntimeError(f"不支持输出为 {ext}")


def _to_rows(data, opts: dict) -> list[list]:
    from .spreadsheet import _normalize
    return _normalize(data)


def _write_vcard(data, dst: Path) -> None:
    records = data if isinstance(data, list) else [data]
    lines = []
    for rec in records:
        if not isinstance(rec, dict):
            rec = {"FN": str(rec)}
        lines.append("BEGIN:VCARD")
        lines.append("VERSION:3.0")
        fn = rec.get("FN") or rec.get("fn") or ""
        lines.append(f"FN:{fn}")
        for k, v in rec.items():
            key = str(k).upper()
            if key in ("FN", "VERSION") or v in (None, ""):
                continue
            if key in ("N", "EMAIL", "TEL", "ORG", "TITLE", "ADR", "NOTE",
                       "BDAY", "URL"):
                lines.append(f"{key}:{v}")
        lines.append("END:VCARD")
    dst.write_text("\r\n".join(lines) + "\r\n", encoding="utf-8")


def _write_ical(data, dst: Path) -> None:
    from icalendar import Calendar, Event
    from datetime import datetime, timedelta
    cal = Calendar()
    cal.add("prodid", "-//Filee//Filee Web//CN")
    cal.add("version", "2.0")
    records = data if isinstance(data, list) else [data]
    for i, rec in enumerate(records):
        if not isinstance(rec, dict):
            rec = {"SUMMARY": str(rec)}
        ev = Event()
        ev.add("summary", rec.get("SUMMARY") or rec.get("summary") or "事件")
        ev.add("uid", rec.get("UID") or f"filee-{i}@local")
        start = _parse_dt(rec.get("DTSTART") or rec.get("start"))
        end = _parse_dt(rec.get("DTEND") or rec.get("end"))
        ev.add("dtstart", start or datetime.now())
        ev.add("dtend", end or (start or datetime.now()) + timedelta(hours=1))
        for key in ("LOCATION", "DESCRIPTION"):
            if rec.get(key):
                ev.add(key.lower(), rec[key])
        cal.add_component(ev)
    dst.write_bytes(cal.to_ical())


def _parse_dt(v):
    if not v:
        return None
    from datetime import datetime
    if isinstance(v, datetime):
        return v
    s = str(v).strip()
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d",
                "%Y%m%dT%H%M%S", "%Y%m%d"):
        try:
            return datetime.strptime(s.replace("Z", ""), fmt)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).replace(tzinfo=None)
    except Exception:  # noqa: BLE001
        return None


def _write_nexus(data, dst: Path) -> None:
    rows = _to_rows(data, {})
    if len(rows) < 2:
        raise RuntimeError("没有序列数据")
    header, body = rows[0], rows[1:]
    ntaxa = len(body)
    nchar = max((len(r) - 1 for r in body), default=0)
    out = ["#NEXUS", "BEGIN DATA;",
           f"  DIMENSIONS NTAX={ntaxa} NCHAR={nchar};",
           "  FORMAT DATATYPE=DNA MISSING=? GAP=-;",
           "  MATRIX"]
    for r in body:
        out.append("    " + " ".join(str(c) for c in r))
    out += ["  ;", "END;", ""]
    dst.write_text("\n".join(out), encoding="utf-8")


def _write_fasta(data, dst: Path) -> None:
    rows = _to_rows(data, {})
    body = rows[1:] if len(rows) > 1 else rows
    out = []
    for r in body:
        if len(r) < 2:
            continue
        out.append(f">{r[0]}")
        out.append(str(r[1]))
    dst.write_text("\n".join(out) + "\n", encoding="utf-8")


def _write_phylip(data, dst: Path) -> None:
    rows = _to_rows(data, {})
    body = rows[1:] if len(rows) > 1 else rows
    body = [r for r in body if len(r) >= 2]
    if not body:
        raise RuntimeError("没有序列数据")
    nchar = max(len(str(r[1])) for r in body)
    out = [f" {len(body)} {nchar}"]
    for r in body:
        out.append(f"{str(r[0])[:10]:<10}  {r[1]}")
    dst.write_text("\n".join(out) + "\n", encoding="utf-8")


# --------------------------------------------------------------------------
# 主转换
# --------------------------------------------------------------------------

def convert_data(src: Path, dst: Path, opts: dict) -> None:
    data = read_data(src, opts)
    write_data(data, dst, opts)


converter(DATA_SRC, DATA_DST, engine="builtin", cost=1.0, label="数据格式互转",
          options=DATA_OPTIONS)(convert_data)
