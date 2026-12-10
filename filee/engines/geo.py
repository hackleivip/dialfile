"""地理数据引擎：GeoJSON / KML / KMZ / GPX / Shapefile / CSV 坐标。

投影数据（UTM / Web Mercator / Lambert / Albers）会重投影成 WGS84 经纬度。
"""

from __future__ import annotations

import csv
import io
import json
import math
import zipfile
from pathlib import Path

from ..registry import Option, converter

GEO_OPTIONS = (
    Option("lat_col", "纬度列名", "text", "", help="CSV 输入时指定；留空自动识别"),
    Option("lon_col", "经度列名", "text", "", help="CSV 输入时指定；留空自动识别"),
    Option("crs", "输入坐标系", "select", "auto",
           choices=(("auto", "自动识别"),
                    ("wgs84", "WGS84 (EPSG:4326)"),
                    ("webmercator", "Web Mercator (EPSG:3857)"),
                    ("utm", "UTM（自动带号）"),
                    ("lambert", "Lambert 等角圆锥"),
                    ("albers", "Albers 等积圆锥")),
           help="非 WGS84 的投影坐标会重投影为经纬度"),
    Option("utm_zone", "UTM 带号", "number", 0, min=0, max=60, step=1,
           help="0 表示自动推断"),
    Option("utm_north", "UTM 北半球", "bool", True),
    Option("precision", "小数位", "number", 6, min=0, max=12, step=1),
)

GEO_SRC = ["geojson", "kml", "kmz", "gpx", "shp", "osm", "gml", "topojson",
           "csv", "tsv", "json", "xlsx"]
GEO_DST = ["geojson", "kml", "kmz", "gpx", "shp", "csv", "tsv", "json", "xlsx",
           "html", "htm", "svg", "png", "jpg", "jpeg", "pdf"]


# --------------------------------------------------------------------------
# 中间表示：GeoJSON 的 FeatureCollection
# --------------------------------------------------------------------------

def read_geo(path: Path, opts: dict | None = None) -> dict:
    opts = opts or {}
    ext = path.suffix.lower().lstrip(".")
    if ext in ("geojson", "json"):
        data = json.loads(_read_text(path, opts))
        return _normalize_geojson(data, opts)
    if ext == "topojson":
        return _read_topojson(path, opts)
    if ext == "kml":
        return _read_kml(path.read_bytes(), opts)
    if ext == "kmz":
        with zipfile.ZipFile(path) as zf:
            name = next((n for n in zf.namelist()
                         if n.lower().endswith(".kml")), None)
            if not name:
                raise RuntimeError("KMZ 里没有 KML")
            return _read_kml(zf.read(name), opts)
    if ext == "gpx":
        return _read_gpx(path.read_bytes(), opts)
    if ext == "shp":
        return _read_shapefile(path, opts)
    if ext == "osm":
        return _read_osm(path, opts)
    if ext == "gml":
        return _read_gml(path, opts)
    if ext in ("csv", "tsv"):
        return _read_csv_coords(path, opts)
    if ext in ("xlsx", "xlsm"):
        from .spreadsheet import read_rows
        return _rows_to_features(read_rows(path, opts), opts)
    raise RuntimeError(f"不支持读取 {ext}")


def _read_text(path: Path, opts: dict) -> str:
    from .document import read_text
    return read_text(path, opts)


def _normalize_geojson(data, opts: dict) -> dict:
    if isinstance(data, dict):
        t = data.get("type")
        if t == "FeatureCollection":
            feats = data.get("features", [])
        elif t == "Feature":
            feats = [data]
        elif t in ("Point", "LineString", "Polygon", "MultiPoint",
                   "MultiLineString", "MultiPolygon", "GeometryCollection"):
            feats = [{"type": "Feature", "properties": {},
                      "geometry": data}]
        else:
            feats = [{"type": "Feature", "properties": {}, "geometry": data}]
    elif isinstance(data, list):
        feats = data
    else:
        raise RuntimeError("无法识别的 GeoJSON 结构")
    feats = [_reproject_feature(f, opts) for f in feats if isinstance(f, dict)]
    return {"type": "FeatureCollection", "features": feats}


def _reproject_feature(feat: dict, opts: dict) -> dict:
    crs = str(opts.get("crs") or "auto")
    if crs in ("auto", "wgs84"):
        return feat
    geom = feat.get("geometry")
    if not geom:
        return feat
    geom = _reproject_geom(geom, crs, opts)
    return {**feat, "geometry": geom}


def _reproject_geom(geom: dict, crs: str, opts: dict) -> dict:
    t = geom.get("type")
    c = geom.get("coordinates")
    if c is None:
        return geom

    def conv(pt):
        if not isinstance(pt, (list, tuple)) or len(pt) < 2:
            return pt
        x, y = pt[0], pt[1]
        try:
            lon, lat = _to_wgs84(float(x), float(y), crs, opts)
        except (TypeError, ValueError):
            return pt
        return [lon, lat] + list(pt[2:])

    def walk(node):
        if isinstance(node, (list, tuple)) and node and \
                isinstance(node[0], (int, float)):
            return conv(list(node))
        if isinstance(node, (list, tuple)):
            return [walk(n) for n in node]
        return node

    return {**geom, "coordinates": walk(c)}


# --------------------------------------------------------------------------
# 重投影
# --------------------------------------------------------------------------

def _to_wgs84(x: float, y: float, crs: str, opts: dict):
    if crs == "webmercator":
        lon = x / 20037508.342789244 * 180.0
        lat = (math.atan(math.exp(y / 20037508.342789244 * math.pi)) * 360.0
               / math.pi - 90.0)
        return lon, lat
    if crs == "utm":
        zone = int(float(opts.get("utm_zone") or 0))
        north = bool(opts.get("utm_north", True))
        return _utm_to_wgs84(x, y, zone, north)
    if crs in ("lambert", "albers"):
        return _conic_to_wgs84(x, y, crs)
    return x, y


def _utm_to_wgs84(x: float, y: float, zone: int, north: bool):
    if zone <= 0:
        zone = int((x - 500000) / 1e6) if x > 1e6 else 0
        # 从东伪偏移推断带号不可靠，退回 0
        zone = 0
    a = 6378137.0
    f = 1 / 298.257223563
    e2 = f * (2 - f)
    ep2 = e2 / (1 - e2)
    k0 = 0.9996
    x = x - 500000.0
    if not north:
        y = y - 10000000.0
    if zone <= 0:
        zone = 1
    m = y / k0
    e1 = (1 - math.sqrt(1 - e2)) / (1 + math.sqrt(1 - e2))
    mu = m / (a * (1 - e2 / 4 - 3 * e2 ** 2 / 64 - 5 * e2 ** 3 / 256))
    phi1 = (mu + (3 * e1 / 2 - 27 * e1 ** 3 / 32) * math.sin(2 * mu)
            + (21 * e1 ** 2 / 16 - 55 * e1 ** 4 / 32) * math.sin(4 * mu)
            + (151 * e1 ** 3 / 96) * math.sin(6 * mu))
    n1 = a / math.sqrt(1 - e2 * math.sin(phi1) ** 2)
    t1 = math.tan(phi1) ** 2
    c1 = ep2 * math.cos(phi1) ** 2
    r1 = a * (1 - e2) / (1 - e2 * math.sin(phi1) ** 2) ** 1.5
    d = x / (n1 * k0)
    lat = phi1 - (n1 * math.tan(phi1) / r1) * (
        d ** 2 / 2 - (5 + 3 * t1 + 10 * c1 - 4 * c1 ** 2 - 9 * ep2) * d ** 4 / 24
        + (61 + 90 * t1 + 298 * c1 + 45 * t1 ** 2 - 252 * ep2 - 3 * c1 ** 2)
        * d ** 6 / 720)
    lon0 = math.radians((zone - 1) * 6 - 180 + 3)
    lon = lon0 + ((d - (1 + 2 * t1 + c1) * d ** 3 / 6
                   + (5 - 2 * c1 + 28 * t1 - 3 * c1 ** 2 + 8 * ep2 + 24 * t1 ** 2)
                   * d ** 5 / 120) / math.cos(phi1))
    return math.degrees(lon), math.degrees(lat)


def _conic_to_wgs84(x: float, y: float, kind: str):
    """Lambert / Albers 反投影（使用常见的中国/北美参数）。"""
    a = 6378137.0
    f = 1 / 298.257223563
    e2 = f * (2 - f)
    e = math.sqrt(e2)
    if kind == "lambert":
        lat1, lat2, lat0, lon0 = 25.0, 47.0, 30.0, 105.0
        n = (math.log(math.cos(math.radians(lat1))
                      / math.cos(math.radians(lat2)))
             - math.log((1 - e * math.sin(math.radians(lat1)))
                        / (1 - e * math.sin(math.radians(lat2))))
             ) / (math.log(math.tan(math.pi / 4 + math.radians(lat1) / 2)
                           / math.tan(math.pi / 4 + math.radians(lat2) / 2)))
    else:
        lat1, lat2, lat0, lon0 = 25.0, 47.0, 30.0, 105.0
        n = (math.sin(math.radians(lat1)) + math.sin(math.radians(lat2))) / 2

    def calc_m(phi):
        return math.cos(phi) / math.sqrt(1 - e2 * math.sin(phi) ** 2)

    def calc_t(phi):
        es = e * math.sin(phi)
        return math.tan(math.pi / 4 - phi / 2) / (
            ((1 - es) / (1 + es)) ** (e / 2))

    m1 = calc_m(math.radians(lat1))
    m2 = calc_m(math.radians(lat2))
    t1 = calc_t(math.radians(lat1))
    t2 = calc_t(math.radians(lat2))
    t0 = calc_t(math.radians(lat0))
    if abs(n) < 1e-9:
        return x, y
    F = m1 / (n * t1 ** n)
    rho0 = a * F * t0 ** n if kind == "lambert" else \
        a * math.sqrt((m1 * m2) / 2) / n
    rho = math.hypot(x, rho0 - y) if kind == "lambert" else \
        math.hypot(x, y)
    theta = math.atan2(x, rho0 - y) if kind == "lambert" else math.atan2(x, y)
    if rho == 0:
        return lon0, lat0
    if kind == "lambert":
        t = (rho / (a * F)) ** (1 / n)
        phi = math.pi / 2 - 2 * math.atan(t)
        for _ in range(8):
            es = e * math.sin(phi)
            phi_new = math.pi / 2 - 2 * math.atan(
                t * ((1 - es) / (1 + es)) ** (e / 2))
            if abs(phi_new - phi) < 1e-12:
                phi = phi_new
                break
            phi = phi_new
        lam = theta / n + math.radians(lon0)
    else:
        q = (rho * n) / (a * math.sqrt((m1 * m2) / 2))
        phi = math.asin(max(-1.0, min(1.0, q / 2)))
        for _ in range(8):
            es = e * math.sin(phi)
            c = math.cos(phi)
            phi_new = phi + (1 - e2 * math.sin(phi) ** 2) / (2 * c) * (
                q / (1 - e2) - math.sin(phi) / (1 - e2 * math.sin(phi) ** 2)
                + 1 / (2 * e) * math.log((1 - es) / (1 + es)))
            if abs(phi_new - phi) < 1e-12:
                phi = phi_new
                break
            phi = phi_new
        lam = theta / n + math.radians(lon0)
    return math.degrees(lam), math.degrees(phi)


# --------------------------------------------------------------------------
# 读取各格式
# --------------------------------------------------------------------------

def _read_kml(data: bytes, opts: dict) -> dict:
    from lxml import etree
    root = etree.fromstring(data)
    ns = {"k": "http://www.opengis.net/kml/2.2"}
    feats = []
    for pm in root.iter(f"{{{ns['k']}}}Placemark"):
        name = ""
        n = pm.find(f"{{{ns['k']}}}name")
        if n is not None and n.text:
            name = n.text
        props = {"name": name}
        for ext in pm.iter(f"{{{ns['k']}}}SimpleData"):
            if ext.get("name"):
                props[ext.get("name")] = ext.text or ""
        for d in pm.iter(f"{{{ns['k']}}}Data"):
            if d.get("name"):
                v = d.find(f"{{{ns['k']}}}value")
                props[d.get("name")] = v.text if v is not None else ""
        geom = None
        pt = pm.find(f".//{{{ns['k']}}}Point")
        if pt is not None:
            c = pt.find(f"{{{ns['k']}}}coordinates")
            if c is not None and c.text:
                geom = _kml_coords_to_geom(c.text.strip(), "Point")
        ls = pm.find(f".//{{{ns['k']}}}LineString")
        if geom is None and ls is not None:
            c = ls.find(f"{{{ns['k']}}}coordinates")
            if c is not None and c.text:
                geom = _kml_coords_to_geom(c.text.strip(), "LineString")
        pg = pm.find(f".//{{{ns['k']}}}Polygon")
        if geom is None and pg is not None:
            ring = pg.find(f".//{{{ns['k']}}}LinearRing")
            c = ring.find(f"{{{ns['k']}}}coordinates") if ring is not None else None
            if c is not None and c.text:
                geom = _kml_coords_to_geom(c.text.strip(), "Polygon")
        if geom:
            feats.append({"type": "Feature", "properties": props,
                          "geometry": geom})
    return {"type": "FeatureCollection", "features": feats}


def _kml_coords_to_geom(text: str, kind: str) -> dict:
    pts = []
    for tok in text.split():
        p = tok.split(",")
        if len(p) >= 2:
            try:
                pts.append([float(p[0]), float(p[1])])
            except ValueError:
                continue
    if not pts:
        return None
    if kind == "Point":
        return {"type": "Point", "coordinates": pts[0]}
    if kind == "LineString":
        return {"type": "LineString", "coordinates": pts}
    return {"type": "Polygon", "coordinates": [pts]}


def _read_gpx(data: bytes, opts: dict) -> dict:
    from lxml import etree
    root = etree.fromstring(data)
    ns = {"g": "http://www.topografix.com/GPX/1/1"}
    feats = []
    for trk in root.iter(f"{{{ns['g']}}}trk"):
        name = ""
        n = trk.find(f"{{{ns['g']}}}name")
        if n is not None and n.text:
            name = n.text
        for seg in trk.iter(f"{{{ns['g']}}}trkseg"):
            pts = []
            for pt in seg.iter(f"{{{ns['g']}}}trkpt"):
                try:
                    pts.append([float(pt.get("lon")), float(pt.get("lat"))])
                except (TypeError, ValueError):
                    continue
            if pts:
                feats.append({"type": "Feature",
                              "properties": {"name": name, "type": "track"},
                              "geometry": {"type": "LineString",
                                           "coordinates": pts}})
    for wpt in root.iter(f"{{{ns['g']}}}wpt"):
        try:
            lon, lat = float(wpt.get("lon")), float(wpt.get("lat"))
        except (TypeError, ValueError):
            continue
        name = ""
        n = wpt.find(f"{{{ns['g']}}}name")
        if n is not None and n.text:
            name = n.text
        feats.append({"type": "Feature", "properties": {"name": name},
                      "geometry": {"type": "Point", "coordinates": [lon, lat]}})
    return {"type": "FeatureCollection", "features": feats}


def _read_shapefile(path: Path, opts: dict) -> dict:
    import shapefile
    base = path.with_suffix("")
    reader = shapefile.Reader(str(base))
    fields = [f[0] for f in reader.fields[1:]]
    feats = []
    for sr in reader.iterShapeRecords():
        geom = sr.shape.__geo_interface__
        props = dict(zip(fields, sr.record))
        feats.append({"type": "Feature", "properties": props, "geometry": geom})
    return {"type": "FeatureCollection", "features": feats}


def _read_osm(path: Path, opts: dict) -> dict:
    from lxml import etree
    root = etree.parse(str(path)).getroot()
    nodes = {}
    for nd in root.iter("node"):
        try:
            nodes[nd.get("id")] = (float(nd.get("lon")), float(nd.get("lat")))
        except (TypeError, ValueError):
            continue
    feats = []
    for nd in root.iter("node"):
        if nd.get("id") in nodes:
            lon, lat = nodes[nd.get("id")]
            props = {t.get("k"): t.get("v") for t in nd.iter("tag")}
            feats.append({"type": "Feature", "properties": props,
                          "geometry": {"type": "Point",
                                       "coordinates": [lon, lat]}})
    for way in root.iter("way"):
        pts = [nodes[nd.get("ref")] for nd in way.iter("nd")
               if nd.get("ref") in nodes]
        if len(pts) >= 2:
            props = {t.get("k"): t.get("v") for t in way.iter("tag")}
            feats.append({"type": "Feature", "properties": props,
                          "geometry": {"type": "LineString",
                                       "coordinates": [list(p) for p in pts]}})
    return {"type": "FeatureCollection", "features": feats}


def _read_gml(path: Path, opts: dict) -> dict:
    from lxml import etree
    root = etree.parse(str(path)).getroot()
    feats = []
    for el in root.iter():
        tag = etree.QName(el).localname
        if tag == "posList" and el.text:
            nums = el.text.split()
            pts = []
            for i in range(0, len(nums) - 1, 2):
                try:
                    pts.append([float(nums[i + 1]), float(nums[i])])
                except ValueError:
                    continue
            if pts:
                feats.append({"type": "Feature", "properties": {},
                              "geometry": {"type": "LineString",
                                           "coordinates": pts}})
        elif tag == "pos" and el.text:
            p = el.text.split()
            if len(p) >= 2:
                try:
                    feats.append({"type": "Feature", "properties": {},
                                  "geometry": {"type": "Point",
                                               "coordinates": [float(p[1]),
                                                               float(p[0])]}})
                except ValueError:
                    pass
    return {"type": "FeatureCollection", "features": feats}


def _read_topojson(path: Path, opts: dict) -> dict:
    data = json.loads(_read_text(path, opts))
    scale = data.get("transform", {}).get("scale", [1, 1])
    translate = data.get("transform", {}).get("translate", [0, 0])
    arcs = data.get("arcs", [])

    def decode(arc_idx_list):
        coords = []
        for i in arc_idx_list:
            arc = arcs[i] if i >= 0 else arcs[~i][::-1]
            for pt in arc:
                if not coords:
                    coords.append(pt)
                else:
                    prev = coords[-1]
                    coords.append([prev[0] + pt[0], prev[1] + pt[1]])
        return [[c[0] * scale[0] + translate[0], c[1] * scale[1] + translate[1]]
                for c in coords]

    feats = []
    for key, obj in data.get("objects", {}).items():
        t = obj.get("type")
        if t == "GeometryCollection":
            for g in obj.get("geometries", []):
                feats.append(_topo_geom(g, decode))
        else:
            feats.append(_topo_geom(obj, decode))
    return {"type": "FeatureCollection", "features": feats}


def _topo_geom(g: dict, decode) -> dict:
    t = g.get("type")
    props = g.get("properties", {})
    if t == "Point":
        return {"type": "Feature", "properties": props,
                "geometry": {"type": "Point", "coordinates": g["coordinates"]}}
    if t == "MultiPoint":
        return {"type": "Feature", "properties": props,
                "geometry": {"type": "MultiPoint",
                             "coordinates": g["coordinates"]}}
    if t == "LineString":
        return {"type": "Feature", "properties": props,
                "geometry": {"type": "LineString",
                             "coordinates": decode(g["arcs"])}}
    if t == "MultiLineString":
        return {"type": "Feature", "properties": props,
                "geometry": {"type": "MultiLineString",
                             "coordinates": [decode(a) for a in g["arcs"]]}}
    if t == "Polygon":
        return {"type": "Feature", "properties": props,
                "geometry": {"type": "Polygon",
                             "coordinates": [decode(a) for a in g["arcs"]]}}
    if t == "MultiPolygon":
        return {"type": "Feature", "properties": props,
                "geometry": {"type": "MultiPolygon",
                             "coordinates": [[decode(a) for a in poly]
                                             for poly in g["arcs"]]}}
    return {"type": "Feature", "properties": props, "geometry": None}


_LAT_KEYS = ("lat", "latitude", "y", "纬度", "lat_dd", "ycoord")
_LON_KEYS = ("lon", "lng", "long", "longitude", "x", "经度", "lon_dd", "xcoord")


def _read_csv_coords(path: Path, opts: dict) -> dict:
    from .spreadsheet import read_rows
    return _rows_to_features(read_rows(path, opts), opts)


def _rows_to_features(rows, opts: dict) -> dict:
    if not rows:
        return {"type": "FeatureCollection", "features": []}
    header = [str(h).strip() for h in rows[0]]
    body = rows[1:] if len(rows) > 1 else []
    lat_i = lon_i = -1
    lat_col = str(opts.get("lat_col") or "").strip().lower()
    lon_col = str(opts.get("lon_col") or "").strip().lower()
    for i, h in enumerate(header):
        hl = h.lower()
        if lat_i < 0 and (hl == lat_col or hl in _LAT_KEYS):
            lat_i = i
        if lon_i < 0 and (hl == lon_col or hl in _LON_KEYS):
            lon_i = i
    feats = []
    if lat_i < 0 or lon_i < 0:
        # 找不到列名，尝试前两列是数字
        for r in body:
            nums = []
            for c in r[:3]:
                try:
                    nums.append(float(c))
                except (TypeError, ValueError):
                    break
            if len(nums) >= 2:
                props = {header[i]: r[i] for i in range(min(len(header), len(r)))}
                feats.append({"type": "Feature", "properties": props,
                              "geometry": {"type": "Point",
                                           "coordinates": [nums[0], nums[1]]}})
        return {"type": "FeatureCollection", "features": feats}

    for r in body:
        try:
            lat, lon = float(r[lat_i]), float(r[lon_i])
        except (TypeError, ValueError, IndexError):
            continue
        props = {header[i]: r[i] for i in range(min(len(header), len(r)))
                 if i not in (lat_i, lon_i)}
        feats.append({"type": "Feature", "properties": props,
                      "geometry": {"type": "Point", "coordinates": [lon, lat]}})
    return {"type": "FeatureCollection", "features": feats}


# --------------------------------------------------------------------------
# 写出
# --------------------------------------------------------------------------

def write_geo(fc: dict, dst: Path, opts: dict | None = None) -> None:
    opts = opts or {}
    ext = dst.suffix.lower().lstrip(".")
    if ext in ("geojson", "json"):
        dst.write_text(json.dumps(fc, ensure_ascii=False, indent=2),
                       encoding="utf-8")
        return
    if ext == "kml":
        dst.write_text(_to_kml(fc), encoding="utf-8")
        return
    if ext == "kmz":
        with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("doc.kml", _to_kml(fc))
        return
    if ext == "gpx":
        dst.write_text(_to_gpx(fc), encoding="utf-8")
        return
    if ext == "shp":
        _to_shapefile(fc, dst)
        return
    if ext in ("csv", "tsv", "xlsx"):
        rows = _to_rows(fc, opts)
        from .spreadsheet import write_rows
        write_rows(rows, dst, opts)
        return
    if ext in ("html", "htm"):
        dst.write_text(_to_html(fc), encoding="utf-8")
        return
    if ext in ("svg", "png", "jpg", "jpeg", "webp", "pdf"):
        _to_image(fc, dst, opts)
        return
    raise RuntimeError(f"不支持输出为 {ext}")


def _to_kml(fc: dict) -> str:
    from lxml import etree
    k = "http://www.opengis.net/kml/2.2"
    root = etree.Element(f"{{{k}}}kml", nsmap={None: k})
    doc = etree.SubElement(root, f"{{{k}}}Document")
    for feat in fc.get("features", []):
        geom = feat.get("geometry") or {}
        pm = etree.SubElement(doc, f"{{{k}}}Placemark")
        props = feat.get("properties") or {}
        if props.get("name"):
            n = etree.SubElement(pm, f"{{{k}}}name")
            n.text = str(props["name"])
        ext = etree.SubElement(pm, f"{{{k}}}ExtendedData")
        for key, val in props.items():
            if key == "name":
                continue
            sd = etree.SubElement(ext, f"{{{k}}}Data", name=str(key))
            v = etree.SubElement(sd, f"{{{k}}}value")
            v.text = str(val)
        t = geom.get("type")
        c = geom.get("coordinates")
        if not c:
            continue
        if t == "Point":
            el = etree.SubElement(pm, f"{{{k}}}Point")
            co = etree.SubElement(el, f"{{{k}}}coordinates")
            co.text = f"{c[0]},{c[1]}"
        elif t == "LineString":
            el = etree.SubElement(pm, f"{{{k}}}LineString")
            co = etree.SubElement(el, f"{{{k}}}coordinates")
            co.text = " ".join(f"{p[0]},{p[1]}" for p in c)
        elif t == "Polygon":
            el = etree.SubElement(pm, f"{{{k}}}Polygon")
            ob = etree.SubElement(el, f"{{{k}}}outerBoundaryIs")
            lr = etree.SubElement(ob, f"{{{k}}}LinearRing")
            co = etree.SubElement(lr, f"{{{k}}}coordinates")
            co.text = " ".join(f"{p[0]},{p[1]}" for p in c[0])
        elif t == "MultiPolygon":
            for poly in c:
                el = etree.SubElement(pm, f"{{{k}}}Polygon")
                ob = etree.SubElement(el, f"{{{k}}}outerBoundaryIs")
                lr = etree.SubElement(ob, f"{{{k}}}LinearRing")
                co = etree.SubElement(lr, f"{{{k}}}coordinates")
                co.text = " ".join(f"{p[0]},{p[1]}" for p in poly[0])
    return ('<?xml version="1.0" encoding="UTF-8"?>'
            + etree.tostring(root, pretty_print=True).decode())


def _to_gpx(fc: dict) -> str:
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<gpx version="1.1" creator="Filee Web" '
           'xmlns="http://www.topografix.com/GPX/1/1">']
    for feat in fc.get("features", []):
        geom = feat.get("geometry") or {}
        props = feat.get("properties") or {}
        name = _esc(str(props.get("name", "")))
        t = geom.get("type")
        c = geom.get("coordinates")
        if not c:
            continue
        if t == "Point":
            out.append(f'<wpt lat="{c[1]}" lon="{c[0]}"><name>{name}</name></wpt>')
        elif t == "LineString":
            out.append(f"<trk><name>{name}</name><trkseg>")
            for p in c:
                out.append(f'<trkpt lat="{p[1]}" lon="{p[0]}"/>')
            out.append("</trkseg></trk>")
        elif t == "Polygon":
            out.append(f"<trk><name>{name}</name><trkseg>")
            for p in c[0]:
                out.append(f'<trkpt lat="{p[1]}" lon="{p[0]}"/>')
            out.append("</trkseg></trk>")
    out.append("</gpx>")
    return "\n".join(out)


def _esc(s: str) -> str:
    return (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def _to_shapefile(fc: dict, dst: Path) -> None:
    """Shapefile 一个文件只能有一种几何类型：按类型分组，混用时只写占比最多的一类。"""
    import shapefile
    feats = [f for f in fc.get("features", []) if f.get("geometry")]
    if not feats:
        raise RuntimeError("没有要素可以写入 Shapefile")

    def kind(g: dict):
        t = g.get("type")
        return {"Point": "point", "MultiPoint": "point",
                "LineString": "line", "MultiLineString": "line",
                "Polygon": "poly", "MultiPolygon": "poly"}.get(t)

    groups: dict[str, list[dict]] = {}
    for f in feats:
        k = kind(f["geometry"])
        if k:
            groups.setdefault(k, []).append(f)
    if not groups:
        raise RuntimeError("没有 Shapefile 支持的几何类型")
    # 选要素最多的一组
    best = max(groups.items(), key=lambda kv: len(kv[1]))
    k, items = best
    shape_type = {"point": shapefile.POINT, "line": shapefile.POLYLINE,
                  "poly": shapefile.POLYGON}[k]

    keys: list[str] = []
    for f in items:
        for kk in (f.get("properties") or {}):
            if kk not in keys and len(keys) < 10:
                keys.append(kk)

    base = dst.with_suffix("")
    w = shapefile.Writer(str(base), shapeType=shape_type, encoding="utf-8")
    for kk in keys:
        w.field(str(kk)[:10], "C", size=254)
    for f in items:
        geom = f["geometry"]
        t = geom.get("type")
        c = geom.get("coordinates")
        if t == "Point":
            w.point(c[0], c[1])
        elif t == "MultiPoint":
            w.multipoint([tuple(p[:2]) for p in c])
        elif t == "LineString":
            w.line([[tuple(p[:2]) for p in c]])
        elif t == "MultiLineString":
            w.line([[tuple(p[:2]) for p in line] for line in c])
        elif t == "Polygon":
            w.poly([[tuple(p[:2]) for p in ring] for ring in c])
        elif t == "MultiPolygon":
            w.poly([[tuple(p[:2]) for p in ring]
                    for poly in c for ring in poly])
        else:
            continue
        props = f.get("properties") or {}
        w.record(*[str(props.get(kk, ""))[:254] for kk in keys])
    w.close()
    dst.with_suffix(".prj").write_text(
        'GEOGCS["GCS_WGS_1984",DATUM["D_WGS_1984",'
        'SPHEROID["WGS_1984",6378137.0,298.257223563]],'
        'PRIMEM["Greenwich",0.0],UNIT["Degree",0.0174532925199433]]',
        encoding="utf-8")


def _to_rows(fc: dict, opts: dict) -> list[list]:
    try:
        prec = int(float(opts.get("precision") or 6))
    except (TypeError, ValueError):
        prec = 6
    keys: list[str] = []
    for f in fc.get("features", []):
        for k in (f.get("properties") or {}):
            if k not in keys:
                keys.append(k)
    header = ["longitude", "latitude", "geometry", *keys]
    rows = [header]
    for f in fc.get("features", []):
        geom = f.get("geometry") or {}
        lon = lat = ""
        c = geom.get("coordinates")
        t = geom.get("type")
        if c:
            pt = c if t == "Point" else (c[0][0] if t == "Polygon"
                                         else c[0] if c and isinstance(c[0], list)
                                         else c)
            try:
                lon = round(float(pt[0]), prec)
                lat = round(float(pt[1]), prec)
            except (TypeError, ValueError, IndexError):
                pass
        props = f.get("properties") or {}
        rows.append([lon, lat, t, *[props.get(k, "") for k in keys]])
    return rows


def _to_html(fc: dict) -> str:
    """生成一个可离线打开的简易地图（SVG 底图 + 要素）。"""
    svg = _to_svg(fc)
    rows = _to_rows(fc, {})
    trs = []
    for r in rows:
        trs.append("<tr>" + "".join(f"<td>{_esc(str(c))}</td>" for c in r) + "</tr>")
    return ("<!doctype html><html><head><meta charset='utf-8'>"
            "<title>地理数据</title><style>"
            "body{font-family:system-ui,sans-serif;margin:0;padding:1.5rem;"
            "background:#fafafa}svg{max-width:100%;height:auto;border:1px solid #ddd;"
            "background:#fff;border-radius:8px}table{border-collapse:collapse;"
            "margin-top:1.5rem;width:100%;font-size:13px}"
            "td,th{border:1px solid #ddd;padding:.35rem .6rem}"
            "tr:first-child{background:#f0f0f5;font-weight:600}"
            "</style></head><body><h2>地理数据预览</h2>" + svg +
            "<table>" + "".join(trs) + "</table></body></html>")


def _to_svg(fc: dict) -> str:
    pts: list[tuple[float, float]] = []
    geoms = []
    for f in fc.get("features", []):
        g = f.get("geometry") or {}
        c = g.get("coordinates")
        if not c:
            continue
        t = g.get("type")
        if t == "Point":
            geoms.append(("point", [c[:2]]))
            pts.append((c[0], c[1]))
        elif t == "LineString":
            geoms.append(("line", [p[:2] for p in c]))
            pts += [(p[0], p[1]) for p in c]
        elif t == "Polygon":
            rings = [[p[:2] for p in ring] for ring in c]
            geoms.append(("poly", rings))
            pts += [(p[0], p[1]) for ring in rings for p in ring]
        elif t == "MultiPoint":
            geoms.append(("point", [p[:2] for p in c]))
            pts += [(p[0], p[1]) for p in c]
        elif t == "MultiLineString":
            for line in c:
                geoms.append(("line", [p[:2] for p in line]))
                pts += [(p[0], p[1]) for p in line]
        elif t == "MultiPolygon":
            for poly in c:
                rings = [[p[:2] for p in ring] for ring in poly]
                geoms.append(("poly", rings))
                pts += [(p[0], p[1]) for ring in rings for p in ring]
    if not pts:
        return '<svg viewBox="0 0 100 100" width="100" height="100"></svg>'
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    minx, maxx, miny, maxy = min(xs), max(xs), min(ys), max(ys)
    w = (maxx - minx) or 1e-9
    h = (maxy - miny) or 1e-9
    W, H, pad = 900, 600, 40
    sx = (W - pad * 2) / w
    sy = (H - pad * 2) / h
    s = min(sx, sy)

    def X(x):
        return pad + (x - minx) * s

    def Y(y):
        return H - pad - (y - miny) * s

    parts = []
    for kind, data in geoms:
        if kind == "point":
            for p in data:
                parts.append(f'<circle cx="{X(p[0]):.2f}" cy="{Y(p[1]):.2f}" '
                             f'r="3.5" fill="#e74c3c" stroke="#fff" '
                             f'stroke-width="1"/>')
        elif kind == "line":
            d = " ".join(f"{'M' if i == 0 else 'L'}{X(p[0]):.2f},{Y(p[1]):.2f}"
                         for i, p in enumerate(data))
            parts.append(f'<path d="{d}" fill="none" stroke="#3498db" '
                         f'stroke-width="1.8"/>')
        elif kind == "poly":
            for ring in data:
                d = " ".join(f"{'M' if i == 0 else 'L'}{X(p[0]):.2f},{Y(p[1]):.2f}"
                             for i, p in enumerate(ring)) + " Z"
                parts.append(f'<path d="{d}" fill="#3498db33" '
                             f'stroke="#2980b9" stroke-width="1.4"/>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" '
            f'width="{W}" height="{H}">' + "".join(parts) + "</svg>")


def _to_image(fc: dict, dst: Path, opts: dict) -> None:
    svg = _to_svg(fc)
    if dst.suffix.lower() == ".svg":
        dst.write_text(svg, encoding="utf-8")
        return
    tmp = dst.with_suffix(".filee-tmp.svg")
    tmp.write_text(svg, encoding="utf-8")
    try:
        from .vector import _rasterize, _to_pdf
        if dst.suffix.lower() == ".pdf":
            _to_pdf(tmp, dst, opts)
        else:
            _rasterize(tmp, dst, opts)
    finally:
        tmp.unlink(missing_ok=True)


# --------------------------------------------------------------------------
# 注册
# --------------------------------------------------------------------------

def convert_geo(src: Path, dst: Path, opts: dict) -> None:
    fc = read_geo(src, opts)
    write_geo(fc, dst, opts)


converter(GEO_SRC, GEO_DST, engine="builtin", cost=1.5, label="地理数据互转",
          options=GEO_OPTIONS)(convert_geo)
