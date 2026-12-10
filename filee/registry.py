"""格式注册表与转换器图。

设计思路照搬 Filee 的架构：每个转换器是图上的一条边 (src_format -> dst_format)，
RoutePlanner 在图上跑 Dijkstra 找最便宜的链路（最多 N 跳），
所以 HWP -> HWPX -> DOCX 这类多步转换不需要人工写组合。
"""

from __future__ import annotations

import heapq
import threading
from dataclasses import dataclass, field
from typing import Callable, Iterable, Optional

# --------------------------------------------------------------------------
# 格式分类
# --------------------------------------------------------------------------

CATEGORY_LABELS = {
    "image": "图片",
    "vector": "矢量",
    "pdf": "PDF",
    "document": "文档",
    "spreadsheet": "表格",
    "presentation": "演示文稿",
    "text": "文本",
    "ebook": "电子书",
    "video": "视频",
    "audio": "音频",
    "subtitle": "字幕",
    "archive": "压缩包",
    "font": "字体",
    "data": "数据",
    "model3d": "3D 模型",
    "geo": "地理数据",
    "cad": "CAD",
    "palette": "调色板",
    "hwp": "HWP",
}

CATEGORY_ORDER = [
    "image", "vector", "pdf", "document", "spreadsheet", "presentation",
    "hwp", "text", "ebook", "video", "audio", "subtitle", "archive",
    "font", "data", "model3d", "geo", "cad", "palette",
]

# 格式 -> 分类。键是小写、无点的扩展名。
FORMAT_CATEGORY: dict[str, str] = {}


def _reg(category: str, *formats: str) -> None:
    for f in formats:
        FORMAT_CATEGORY[f] = category


_reg("image",
     "jpg", "jpeg", "png", "webp", "avif", "tif", "tiff", "bmp", "gif",
     "apng", "ico", "icns", "jxl", "jp2", "j2k", "jpf", "psd", "psb", "tga",
     "ppm", "pgm", "pbm", "pnm", "heic", "heif", "hif", "qoi", "dds", "pcx",
     "mng", "cur", "exr", "hdr", "fits", "fit", "fts", "dcm", "dicom", "nii",
     "xcf", "pdn", "ras", "sgi", "rgb", "rgba", "bw", "im", "msp", "palm",
     "xbm", "xpm", "wbmp", "jfif", "jpe", "dib", "emf", "wmf",
     "cr2", "cr3", "nef", "arw", "dng", "orf", "rw2", "pef", "raf", "srw",
     "raw", "livp", "insp")

_reg("vector",
     "svg", "svgz", "eps", "ps", "ai", "ait", "cdr", "vsd", "cgm", "odg",
     "fodg", "canvas")

_reg("pdf", "pdf", "pdfa")

_reg("palette", "gpl", "act", "pal", "hex", "ase")

_reg("document",
     "docx", "docm", "dotx", "doc", "odt", "fodt", "ott", "rtf", "wps",
     "wpd", "pages", "eml", "msg", "ofd", "wbk", "dot", "dotm", "wp", "abw",
     "hwp", "hwpx")

_reg("spreadsheet",
     "xlsx", "xlsm", "xlsb", "xls", "xlt", "xltx", "ods", "fods", "ots",
     "csv", "tsv", "numbers", "et", "ett", "dif", "sylk", "prn", "omv")

_reg("presentation",
     "pptx", "pptm", "potx", "potm", "ppsx", "ppsm", "ppt", "odp", "otp",
     "fodp", "key", "pps", "pot")

_reg("text",
     "txt", "log", "md", "markdown", "html", "htm", "xhtml", "mhtml", "mht",
     "rst", "tex", "latex", "org", "adoc", "asciidoc", "typ", "mediawiki",
     "wiki", "docbook", "ipynb", "textile", "man", "opml", "json", "xml",
     "py", "pac", "bat", "cmd", "command", "jsp", "ino", "pde", "cxlog",
     "ini", "cfg", "conf", "properties", "srt_", "nfo")

_reg("ebook",
     "epub", "kepub", "mobi", "azw", "azw3", "azw4", "fb2", "fbz", "cbz",
     "cbr", "cb7", "cbt", "htmlz", "txtz", "lit", "lrf", "chm", "pdb",
     "prc", "tpz", "zip_ebook")

_reg("video",
     "mp4", "m4v", "mov", "mkv", "webm", "avi", "wmv", "flv", "mpeg", "mpg",
     "dat", "ts", "m2ts", "mts", "3gp", "3g2", "ogv", "vob", "nov", "iso_v",
     "rm", "rmvb", "asf", "f4v", "divx", "mxf", "yuv", "h264", "hevc", "av1",
     "gif_v", "apng_v")

_reg("audio",
     "mp3", "m4a", "aac", "wav", "wave", "flac", "ogg", "oga", "opus", "wma",
     "aiff", "aif", "aifc", "amr", "ape", "wv", "tta", "dsf", "dff", "dts",
     "ac3", "eac3", "m4r", "m4b", "caf", "au", "snd", "mid", "midi", "xm",
     "it", "s3m", "mod", "spx", "w64", "voc", "gsm", "mp2", "mpc", "shn")

_reg("subtitle",
     "srt", "ass", "ssa", "vtt", "smi", "sami", "lrc", "krc", "ttml", "dfxp",
     "sub", "microdvd", "scc", "sup", "sbv", "txt_sub")

_reg("archive",
     "zip", "7z", "rar", "tar", "gz", "tgz", "bz2", "tbz", "tbz2", "xz",
     "txz", "zst", "lz4", "lzma", "iso", "cab", "dmg", "alz", "egg", "gma",
     "vpk", "bsp", "jar", "war", "nupkg", "apk", "apks", "xapk", "apkm",
     "aab", "zxp", "msix", "appx", "msi", "bin", "cue", "wbpz", "skill",
     "tar_gz", "tar_bz2", "tar_xz", "tar_zst")

_reg("font", "ttf", "otf", "woff", "woff2", "eot", "fon", "ttc", "pfb", "pfa",
     "bdf", "pcf", "ufo")

_reg("data",
     "json", "jsonl", "ndjson", "yaml", "yml", "toml", "xml", "csv", "tsv",
     "vcf", "vcard", "ics", "ical", "icalendar", "gpl", "act", "pal",
     "hex", "nexus", "nex", "fasta", "fa", "phy", "phylip", "parquet",
     "avro", "proto", "sqlite", "db", "h5", "hdf5", "npz", "pickle", "pkl")

_reg("model3d",
     "glb", "gltf", "stl", "obj", "mtl", "3mf", "ply", "smd", "fbx", "3ds",
     "mdl", "qc", "dae", "off", "x3d", "wrl", "usd", "usda", "usdc")

_reg("geo",
     "geojson", "kml", "kmz", "gpx", "shp", "shx", "dbf", "prj", "cpg",
     "osm", "fit", "gml", "gpx_", "topojson", "gdb", "geopackage", "gpkg")

_reg("cad", "dwg", "dxf", "gbr", "gtl", "gbl", "gto", "gbo", "gts", "gbs",
     "gko", "gm1", "gml_gerber", "gcode", "gco", "ngc", "nc", "cnc", "tap",
     "plt", "hpgl")

_reg("palette", "gpl", "act", "pal", "hex", "ase", "css_palette")

# 同一个扩展名可能落在多个分类（json 既是 text 也是 data）。
# 表格里以"主分类"为准，供 UI 分组；转换器图不关心分类。
PRIMARY_CATEGORY: dict[str, str] = {}
for _f, _c in FORMAT_CATEGORY.items():
    PRIMARY_CATEGORY.setdefault(_f, _c)
# 修正几个歧义项的主分类
for _f in ("json", "xml", "csv", "tsv", "vcf", "ics"):
    PRIMARY_CATEGORY[_f] = "data"
for _f in ("gpl", "act", "pal", "hex", "ase"):
    PRIMARY_CATEGORY[_f] = "palette"
for _f in ("md", "markdown", "html", "htm", "txt", "log"):
    PRIMARY_CATEGORY[_f] = "text"


def category_of(fmt: str) -> str:
    return PRIMARY_CATEGORY.get(fmt.lower().lstrip("."), "data")


# 可以充当"中继跳"的枢纽格式。
# 只有这些格式允许出现在多跳链的中间，否则会出现 txt→pdf→webp→mp4→srt
# 这类技术上能跑、语义上毫无意义的路线。
HUB_FORMATS = {
    # 文档/版面
    "pdf", "docx", "doc", "odt", "rtf", "html", "htm", "md", "markdown",
    "txt", "epub",
    # 表格/数据
    "xlsx", "xls", "ods", "csv", "tsv", "json", "yaml", "yml", "xml", "toml",
    # 图片（作为中间态时信息损失可接受）
    "png", "jpg", "jpeg", "webp", "bmp", "tif", "tiff", "gif", "svg",
    # 压缩容器
    "zip",
}


def _is_hub(fmt: str) -> bool:
    return fmt.lower().lstrip(".") in HUB_FORMATS


# --------------------------------------------------------------------------
# 转换器边
# --------------------------------------------------------------------------

# 转换函数签名: fn(src: Path, dst: Path, opts: dict) -> None
ConverterFn = Callable[..., None]


@dataclass(frozen=True)
class Edge:
    src: str
    dst: str
    fn: ConverterFn
    engine: str
    cost: float = 1.0
    label: str = ""
    # 该边接受的参数（前端据此渲染工具条）
    options: tuple = ()

    @property
    def key(self) -> tuple[str, str, str]:
        return (self.src, self.dst, self.engine)


@dataclass
class Option:
    """工具条上的一个可调参数。"""

    key: str
    label: str
    kind: str = "number"          # number | select | bool | text
    default: object = None
    choices: tuple = ()
    min: float | None = None
    max: float | None = None
    step: float | None = None
    help: str = ""

    def to_dict(self) -> dict:
        d = {
            "key": self.key,
            "label": self.label,
            "kind": self.kind,
            "default": self.default,
            "help": self.help,
        }
        if self.choices:
            d["choices"] = [{"value": c[0], "label": c[1]} for c in self.choices]
        for k in ("min", "max", "step"):
            v = getattr(self, k)
            if v is not None:
                d[k] = v
        return d


# --------------------------------------------------------------------------
# 注册中心
# --------------------------------------------------------------------------

class Registry:
    def __init__(self) -> None:
        self._edges: dict[str, list[Edge]] = {}
        self._lock = threading.RLock()
        self._by_engine: dict[str, list[Edge]] = {}

    def add(self, edge: Edge) -> None:
        with self._lock:
            # 同 (src,dst,engine) 只保留一个
            bucket = self._edges.setdefault(edge.src, [])
            for i, e in enumerate(bucket):
                if e.key == edge.key:
                    bucket[i] = edge
                    return
            bucket.append(edge)
            self._by_engine.setdefault(edge.engine, []).append(edge)

    def edges_from(self, fmt: str) -> list[Edge]:
        out = list(self._edges.get(fmt, ()))
        # 通配符边（任意格式 -> 某格式），例如「任意文件打包成 ZIP」
        out += [e for e in self._edges.get("*", ()) if e.src == "*"]
        return out

    def all_edges(self) -> Iterable[Edge]:
        for bucket in self._edges.values():
            yield from bucket

    def engines(self) -> list[str]:
        return sorted(self._by_engine)

    def edge_count(self) -> int:
        return sum(len(v) for v in self._edges.values())

    def formats(self) -> set[str]:
        out: set[str] = set()
        for bucket in self._edges.values():
            for e in bucket:
                if e.src != "*":
                    out.add(e.src)
                out.add(e.dst)
        return out

    # ---------------- 路由规划 ----------------

    def _reachable(self, fmt: str, max_hops: int) -> set[str]:
        """从 fmt 出发、在跳数与中继约束下能到达的格式集合。"""
        fmt = fmt.lower()
        seen = {fmt}
        # (格式, 已走跳数)
        stack = [(fmt, 0)]
        while stack:
            cur, hops = stack.pop()
            if hops >= max_hops:
                continue
            for e in self.edges_from(cur):
                if e.dst in seen:
                    continue
                seen.add(e.dst)
                # 只有"枢纽"格式才能继续当中继
                if _is_hub(e.dst):
                    stack.append((e.dst, hops + 1))
        # 自环边（PDF→PDF 处理）也算一个可选目标
        if any(e.dst == fmt for e in self._edges.get(fmt, ())):
            seen.add(fmt)
        return seen

    def targets_for(self, fmt: str, max_hops: int = 3) -> set[str]:
        """从 fmt 出发（含多跳）能到达的所有格式。"""
        return self._reachable(fmt, max_hops) - {fmt.lower()}

    def plan(self, src: str, dst: str, max_hops: int = 3,
             engine_priority: dict[str, int] | None = None) -> list[Edge] | None:
        """Dijkstra 找 src -> dst 的最便宜链路。"""
        src, dst = src.lower(), dst.lower()
        # 同格式转换（PDF 压缩/拆分、图片压缩等）走自环边
        if src == dst:
            self_edges = [e for e in self._edges.get(src, ()) if e.dst == src]
            if not self_edges:
                return None
            return [min(self_edges, key=lambda e: e.cost)]
        prio = engine_priority or {}
        # (cost, hops, counter, fmt, path)
        counter = 0
        heap: list[tuple] = [(0.0, 0, 0, src, [])]
        best: dict[str, float] = {src: 0.0}
        while heap:
            cost, hops, _, cur, path = heapq.heappop(heap)
            if cur == dst:
                return path
            if hops >= max_hops:
                continue
            if cost > best.get(cur, float("inf")):
                continue
            # 通配符边只在起点生效，不能当中继跳（否则图会变成全连通）
            edges = (self._edges.get(cur, ()) if cur != src
                     else self.edges_from(cur))
            for e in edges:
                # 中继跳只允许落在枢纽格式上，避免出现
                # txt→pdf→webp→mp4→srt 这类语义上无意义的链路
                if e.dst != dst and not _is_hub(e.dst):
                    continue
                step = e.cost + prio.get(e.engine, 0) * 0.01
                ncost = cost + step
                if ncost < best.get(e.dst, float("inf")):
                    best[e.dst] = ncost
                    counter += 1
                    heapq.heappush(heap, (ncost, hops + 1, counter, e.dst, path + [e]))
        return None


registry = Registry()


# --------------------------------------------------------------------------
# 装饰器
# --------------------------------------------------------------------------

def converter(srcs, dsts, engine: str, cost: float = 1.0, label: str = "",
              options: tuple = (), name: str = ""):
    """把一个函数注册为若干条边。

        @converter(["png","jpg"], ["webp"], engine="pillow")
        def png_to_webp(src, dst, opts): ...
    """

    def deco(fn: ConverterFn) -> ConverterFn:
        _srcs = [s.lower() for s in srcs]
        _dsts = [d.lower() for d in dsts]
        for s in _srcs:
            for d in _dsts:
                # 允许自环边（PDF→PDF 压缩/拆分、图片→图片压缩等）
                registry.add(Edge(
                    src=s, dst=d, fn=fn, engine=engine, cost=cost,
                    label=label or (name or fn.__name__), options=options,
                ))
        return fn

    return deco
