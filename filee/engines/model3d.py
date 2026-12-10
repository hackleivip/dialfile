"""3D 模型引擎：STL / OBJ / PLY / GLB / glTF / 3MF / OFF / SMD / FBX / 3DS。

核心思路：统一解析成 (顶点, 面) 的中间表示，再写成目标格式，
并用简单的正交投影渲染出 PNG 预览。
"""

from __future__ import annotations

import base64
import json
import struct
from pathlib import Path

from ..registry import Option, converter

MODEL3D_OPTIONS = (
    Option("preview_size", "预览图边长", "number", 800, min=100, max=4096, step=50),
    Option("color", "预览颜色", "text", "#6c5ce7"),
    Option("wireframe", "线框模式", "bool", False),
    Option("bg", "背景色", "text", "#ffffff"),
)

MODEL_SRC = ["glb", "gltf", "stl", "obj", "3mf", "ply", "off", "smd", "fbx",
             "3ds", "dae", "wrl", "x3d"]
MODEL_DST = ["glb", "gltf", "stl", "obj", "ply", "3mf", "off", "png", "jpg",
             "jpeg", "webp", "pdf", "svg"]


# --------------------------------------------------------------------------
# 中间表示
# --------------------------------------------------------------------------

class Mesh:
    def __init__(self) -> None:
        self.verts: list[tuple[float, float, float]] = []
        self.faces: list[tuple[int, ...]] = []

    def add(self, verts, faces) -> None:
        base = len(self.verts)
        self.verts.extend(verts)
        self.faces.extend(tuple(base + i for i in f) for f in faces)

    @property
    def empty(self) -> bool:
        return not self.verts


# --------------------------------------------------------------------------
# 读取
# --------------------------------------------------------------------------

def read_mesh(path: Path) -> Mesh:
    ext = path.suffix.lower().lstrip(".")
    fn = {
        "stl": _read_stl, "obj": _read_obj, "ply": _read_ply,
        "off": _read_off, "glb": _read_glb, "gltf": _read_gltf,
        "3mf": _read_3mf, "smd": _read_smd, "fbx": _read_fbx,
        "3ds": _read_3ds, "dae": _read_dae, "wrl": _read_wrl,
        "x3d": _read_wrl,
    }.get(ext)
    if fn is None:
        raise RuntimeError(f"不支持读取 {ext}")
    mesh = fn(path)
    if mesh.empty:
        raise RuntimeError("模型里没有几何数据")
    return mesh


def _read_stl(path: Path) -> Mesh:
    m = Mesh()
    data = path.read_bytes()
    # 二进制 STL：80 字节头 + uint32 面数 + 每面 50 字节
    if len(data) >= 84:
        n = struct.unpack("<I", data[80:84])[0]
        if 84 + n * 50 == len(data) and n > 0:
            off = 84
            for _ in range(n):
                vals = struct.unpack("<12fH", data[off:off + 50])
                base = len(m.verts)
                m.verts.extend([(vals[3], vals[4], vals[5]),
                                (vals[6], vals[7], vals[8]),
                                (vals[9], vals[10], vals[11])])
                m.faces.append((base, base + 1, base + 2))
                off += 50
            return m
    # ASCII STL
    text = data.decode("utf-8", "ignore")
    tri: list[tuple[float, float, float]] = []
    for line in text.splitlines():
        s = line.strip()
        if s.lower().startswith("vertex"):
            p = s.split()
            if len(p) >= 4:
                try:
                    tri.append((float(p[1]), float(p[2]), float(p[3])))
                except ValueError:
                    pass
                if len(tri) == 3:
                    base = len(m.verts)
                    m.verts.extend(tri)
                    m.faces.append((base, base + 1, base + 2))
                    tri = []
    return m


def _read_obj(path: Path) -> Mesh:
    m = Mesh()
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        s = line.strip()
        if s.startswith("v "):
            p = s.split()
            if len(p) >= 4:
                try:
                    m.verts.append((float(p[1]), float(p[2]), float(p[3])))
                except ValueError:
                    pass
        elif s.startswith("f "):
            idx = []
            for tok in s.split()[1:]:
                try:
                    i = int(tok.split("/")[0])
                except ValueError:
                    continue
                idx.append(i - 1 if i > 0 else len(m.verts) + i)
            if len(idx) >= 3:
                m.faces.append(tuple(idx))
    return m


def _read_ply(path: Path) -> Mesh:
    m = Mesh()
    data = path.read_bytes()
    header_end = data.find(b"end_header")
    if header_end < 0:
        raise RuntimeError("PLY 头部损坏")
    header = data[:header_end].decode("ascii", "ignore")
    body = data[header_end + len(b"end_header"):]
    if body.startswith(b"\r\n"):
        body = body[2:]
    elif body.startswith(b"\n"):
        body = body[1:]

    n_vert = n_face = 0
    fmt = "ascii"
    props: list[tuple[str, str]] = []
    in_vertex = False
    for line in header.splitlines():
        p = line.split()
        if not p:
            continue
        if p[0] == "format":
            fmt = p[1]
        elif p[0] == "element":
            in_vertex = p[1] == "vertex"
            if p[1] == "vertex":
                n_vert = int(p[2])
            elif p[1] == "face":
                n_face = int(p[2])
        elif p[0] == "property" and in_vertex and len(p) >= 3:
            props.append((p[1], p[2]))

    if fmt == "ascii":
        lines = body.decode("utf-8", "ignore").splitlines()
        for i in range(n_vert):
            if i >= len(lines):
                break
            p = lines[i].split()
            if len(p) >= 3:
                try:
                    m.verts.append((float(p[0]), float(p[1]), float(p[2])))
                except ValueError:
                    pass
        for i in range(n_vert, n_vert + n_face):
            if i >= len(lines):
                break
            p = lines[i].split()
            if not p:
                continue
            try:
                n = int(p[0])
                idx = [int(x) for x in p[1:1 + n]]
            except (ValueError, IndexError):
                continue
            if len(idx) >= 3:
                m.faces.append(tuple(idx))
        return m

    # 二进制
    little = "little" in fmt
    endian = "<" if little else ">"
    size_map = {"float": "f", "float32": "f", "double": "d", "float64": "d",
                "uchar": "B", "uint8": "B", "char": "b", "int8": "b",
                "ushort": "H", "uint16": "H", "short": "h", "int16": "h",
                "uint": "I", "uint32": "I", "int": "i", "int32": "i"}
    vfmt = endian + "".join(size_map.get(t, "f") for t, _ in props)
    vsize = struct.calcsize(vfmt)
    off = 0
    x_i = y_i = z_i = 0
    for i, (_, name) in enumerate(props):
        if name == "x":
            x_i = i
        elif name == "y":
            y_i = i
        elif name == "z":
            z_i = i
    for _ in range(n_vert):
        if off + vsize > len(body):
            break
        vals = struct.unpack_from(vfmt, body, off)
        off += vsize
        try:
            m.verts.append((float(vals[x_i]), float(vals[y_i]), float(vals[z_i])))
        except IndexError:
            break
    for _ in range(n_face):
        if off >= len(body):
            break
        n = body[off]
        off += 1
        ffmt = endian + "i" * n
        if off + struct.calcsize(ffmt) > len(body):
            break
        idx = struct.unpack_from(ffmt, body, off)
        off += struct.calcsize(ffmt)
        # PLY 面属性之后可能还有其它属性，这里保守跳过
        if len(idx) >= 3:
            m.faces.append(tuple(idx))
    return m


def _read_off(path: Path) -> Mesh:
    m = Mesh()
    lines = [ln.strip() for ln in
             path.read_text(encoding="utf-8", errors="ignore").splitlines()
             if ln.strip() and not ln.strip().startswith("#")]
    if not lines:
        return m
    i = 0
    if lines[0].upper().startswith("OFF"):
        i = 1
    if i >= len(lines):
        return m
    head = lines[i].split()
    i += 1
    try:
        nv, nf = int(head[0]), int(head[1])
    except (ValueError, IndexError):
        return m
    for _ in range(nv):
        if i >= len(lines):
            break
        p = lines[i].split()
        i += 1
        if len(p) >= 3:
            try:
                m.verts.append((float(p[0]), float(p[1]), float(p[2])))
            except ValueError:
                pass
    for _ in range(nf):
        if i >= len(lines):
            break
        p = lines[i].split()
        i += 1
        if not p:
            continue
        try:
            n = int(p[0])
            idx = [int(x) for x in p[1:1 + n]]
        except (ValueError, IndexError):
            continue
        if len(idx) >= 3:
            m.faces.append(tuple(idx))
    return m


def _read_glb(path: Path) -> Mesh:
    data = path.read_bytes()
    if data[:4] != b"glTF":
        raise RuntimeError("不是 GLB 文件")
    json_len = struct.unpack("<I", data[12:16])[0]
    j = json.loads(data[20:20 + json_len].decode("utf-8"))
    bin_start = 20 + json_len
    bin_len = struct.unpack("<I", data[bin_start:bin_start + 4])[0]
    blob = data[bin_start + 8:bin_start + 8 + bin_len]
    return _mesh_from_gltf_json(j, [blob])


def _read_gltf(path: Path) -> Mesh:
    j = json.loads(path.read_text(encoding="utf-8"))
    blobs = []
    for b in j.get("buffers", []):
        uri = b.get("uri")
        if uri and uri.startswith("data:"):
            blobs.append(base64.b64decode(uri.split(",", 1)[1]))
        elif uri:
            blobs.append((path.parent / uri).read_bytes())
        else:
            blobs.append(b"")
    return _mesh_from_gltf_json(j, blobs)


def _mesh_from_gltf_json(j: dict, blobs: list[bytes]) -> Mesh:
    m = Mesh()
    acc = j.get("accessors", [])
    views = j.get("bufferViews", [])
    comp = {5120: ("b", 1), 5121: ("B", 1), 5122: ("h", 2), 5123: ("H", 2),
            5125: ("I", 4), 5126: ("f", 4)}
    num = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}

    def read_accessor(idx):
        a = acc[idx]
        v = views[a["bufferView"]]
        blob = blobs[v.get("buffer", 0)]
        fmt, size = comp[a["componentType"]]
        n = num[a["type"]]
        off = v.get("byteOffset", 0) + a.get("byteOffset", 0)
        stride = v.get("byteStride") or (size * n)
        out = []
        for i in range(a["count"]):
            vals = struct.unpack_from("<" + fmt * n, blob, off + i * stride)
            out.append(vals)
        return out

    for mesh in j.get("meshes", []):
        for prim in mesh.get("primitives", []):
            attrs = prim.get("attributes", {})
            if "POSITION" not in attrs:
                continue
            pos = read_accessor(attrs["POSITION"])
            base = len(m.verts)
            m.verts.extend((p[0], p[1], p[2]) for p in pos)
            if "indices" in prim:
                idx = read_accessor(prim["indices"])
                flat = [i[0] for i in idx]
                for k in range(0, len(flat) - 2, 3):
                    m.faces.append((base + flat[k], base + flat[k + 1],
                                    base + flat[k + 2]))
            else:
                for k in range(0, len(pos) - 2, 3):
                    m.faces.append((base + k, base + k + 1, base + k + 2))
    return m


def _read_3mf(path: Path) -> Mesh:
    import zipfile
    from lxml import etree
    m = Mesh()
    with zipfile.ZipFile(path) as zf:
        name = next((n for n in zf.namelist()
                     if n.lower().endswith(".model")), None)
        if not name:
            raise RuntimeError("3MF 里没有 model 文件")
        root = etree.fromstring(zf.read(name))
        ns = {"m": "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"}
        for mesh in root.iter(f"{{{ns['m']}}}mesh"):
            verts = []
            for v in mesh.iter(f"{{{ns['m']}}}vertex"):
                verts.append((float(v.get("x", 0)), float(v.get("y", 0)),
                              float(v.get("z", 0))))
            base = len(m.verts)
            m.verts.extend(verts)
            for t in mesh.iter(f"{{{ns['m']}}}triangle"):
                try:
                    m.faces.append((base + int(t.get("v1")),
                                    base + int(t.get("v2")),
                                    base + int(t.get("v3"))))
                except (TypeError, ValueError):
                    continue
    return m


def _read_smd(path: Path) -> Mesh:
    m = Mesh()
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        s = line.strip()
        if not s or s.startswith("//") or s.startswith("version") or \
                s.startswith("nodes") or s.startswith("skeleton") or \
                s.startswith("triangles") or s.startswith("end"):
            continue
        p = s.split()
        if len(p) >= 9:
            try:
                base = len(m.verts)
                m.verts.extend([(float(p[1]), float(p[2]), float(p[3])),
                                (float(p[4]), float(p[5]), float(p[6])),
                                (float(p[7]), float(p[8]), float(p[9]))])
                m.faces.append((base, base + 1, base + 2))
            except ValueError:
                continue
    return m


def _read_fbx(path: Path) -> Mesh:
    """FBX：ASCII 版可直接解析几何；二进制版需要 FBX SDK，这里明确报错。"""
    data = path.read_bytes()
    if data[:18] == b"Kaydara FBX Binary":
        raise RuntimeError("二进制 FBX 需要 Autodesk FBX SDK；"
                           "请先导出为 ASCII FBX 或 OBJ/GLB")
    m = Mesh()
    text = data.decode("utf-8", "ignore")
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("Vertices:"):
            nums = s.split(":", 1)[1].replace("*", "").split(",")
            vals = []
            for n in nums:
                try:
                    vals.append(float(n))
                except ValueError:
                    pass
            m.verts.extend(tuple(vals[i:i + 3])
                           for i in range(0, len(vals) - 2, 3))
        elif s.startswith("PolygonVertexIndex:"):
            nums = s.split(":", 1)[1].replace("*", "").split(",")
            idx = []
            for n in nums:
                try:
                    v = int(n)
                except ValueError:
                    continue
                idx.append(~v if v < 0 else v)
            cur: list[int] = []
            for v in idx:
                cur.append(v)
                if v < 0:
                    if len(cur) >= 3:
                        m.faces.append(tuple(cur))
                    cur = []
    return m


def _read_3ds(path: Path) -> Mesh:
    m = Mesh()
    data = path.read_bytes()
    off = 0
    while off + 6 <= len(data):
        chunk_id, chunk_len = struct.unpack_from("<HH", data, off)
        if chunk_len < 6 or off + chunk_len > len(data):
            break
        if chunk_id == 0x4110:  # 顶点
            n = struct.unpack_from("<H", data, off + 6)[0]
            for i in range(n):
                p = off + 8 + i * 12
                if p + 12 > len(data):
                    break
                x, y, z = struct.unpack_from("<fff", data, p)
                m.verts.append((x, y, z))
        elif chunk_id == 0x4120:  # 面
            n = struct.unpack_from("<H", data, off + 6)[0]
            for i in range(n):
                p = off + 8 + i * 8
                if p + 8 > len(data):
                    break
                a, b, c, _ = struct.unpack_from("<HHHH", data, p)
                m.faces.append((a, b, c))
        # 递归进子块
        if chunk_id in (0x4D4D, 0x3D3D, 0x4000):
            off += 6
            continue
        off += chunk_len
    return m


def _read_dae(path: Path) -> Mesh:
    from lxml import etree
    m = Mesh()
    root = etree.parse(str(path)).getroot()
    ns = {"c": "http://www.collada.org/2005/11/COLLADASchema"}
    for geom in root.iter(f"{{{ns['c']}}}geometry"):
        for mesh in geom.iter(f"{{{ns['c']}}}mesh"):
            sources = {}
            for src in mesh.iter(f"{{{ns['c']}}}source"):
                sid = src.get("id")
                fa = src.find(f".//{{{ns['c']}}}float_array")
                if fa is not None and fa.text:
                    vals = []
                    for n in fa.text.split():
                        try:
                            vals.append(float(n))
                        except ValueError:
                            pass
                    sources[sid] = vals
            verts_el = mesh.find(f"{{{ns['c']}}}vertices")
            pos_id = None
            if verts_el is not None:
                inp = verts_el.find(f"{{{ns['c']}}}input")
                if inp is not None:
                    pos_id = inp.get("source", "").lstrip("#")
            if pos_id and pos_id in sources:
                vals = sources[pos_id]
                m.verts.extend(tuple(vals[i:i + 3])
                               for i in range(0, len(vals) - 2, 3))
            for tri in mesh.iter(f"{{{ns['c']}}}triangles"):
                p = tri.find(f"{{{ns['c']}}}p")
                if p is None or not p.text:
                    continue
                idx = []
                for n in p.text.split():
                    try:
                        idx.append(int(n))
                    except ValueError:
                        pass
                stride = 1
                inputs = tri.findall(f"{{{ns['c']}}}input")
                if inputs:
                    stride = max(int(i.get("offset", 0)) for i in inputs) + 1
                for k in range(0, len(idx) - stride * 2, stride * 3):
                    try:
                        m.faces.append((idx[k], idx[k + stride],
                                        idx[k + stride * 2]))
                    except IndexError:
                        break
    return m


def _read_wrl(path: Path) -> Mesh:
    """VRML / X3D：找 Coordinate 的 point 与 IndexedFaceSet 的 coordIndex。"""
    import re
    m = Mesh()
    text = path.read_text(encoding="utf-8", errors="ignore")
    pts = re.search(r"point\s*\[(.*?)\]", text, re.S)
    if pts:
        nums = re.findall(r"-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", pts.group(1))
        vals = [float(n) for n in nums]
        m.verts.extend(tuple(vals[i:i + 3]) for i in range(0, len(vals) - 2, 3))
    ci = re.search(r"coordIndex\s*\[(.*?)\]", text, re.S)
    if ci:
        nums = re.findall(r"-?\d+", ci.group(1))
        cur = []
        for n in nums:
            v = int(n)
            if v < 0:
                if len(cur) >= 3:
                    m.faces.append(tuple(cur))
                cur = []
            else:
                cur.append(v)
        if len(cur) >= 3:
            m.faces.append(tuple(cur))
    return m


# --------------------------------------------------------------------------
# 写入
# --------------------------------------------------------------------------

def write_mesh(mesh: Mesh, dst: Path) -> None:
    ext = dst.suffix.lower().lstrip(".")
    if ext == "stl":
        _write_stl(mesh, dst, binary=True)
    elif ext == "obj":
        _write_obj(mesh, dst)
    elif ext == "ply":
        _write_ply(mesh, dst, binary=False)
    elif ext == "off":
        _write_off(mesh, dst)
    elif ext == "glb":
        _write_glb(mesh, dst)
    elif ext == "gltf":
        _write_gltf(mesh, dst)
    elif ext == "3mf":
        _write_3mf(mesh, dst)
    else:
        raise RuntimeError(f"不支持输出为 {ext}")


def _write_stl(mesh: Mesh, dst: Path, binary: bool = True) -> None:
    tris = _triangulate(mesh)
    if binary:
        out = bytearray(b"Filee Web binary STL".ljust(80, b"\0"))
        out += struct.pack("<I", len(tris))
        for a, b, c in tris:
            n = _normal(mesh.verts[a], mesh.verts[b], mesh.verts[c])
            out += struct.pack("<12fH", *n, *mesh.verts[a], *mesh.verts[b],
                               *mesh.verts[c], 0)
        dst.write_bytes(bytes(out))
        return
    lines = ["solid filee"]
    for a, b, c in tris:
        n = _normal(mesh.verts[a], mesh.verts[b], mesh.verts[c])
        lines.append("  facet normal %f %f %f" % n)
        lines.append("    outer loop")
        for i in (a, b, c):
            lines.append("      vertex %f %f %f" % mesh.verts[i])
        lines.append("    endloop")
        lines.append("  endfacet")
    lines.append("endsolid filee")
    dst.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _write_obj(mesh: Mesh, dst: Path) -> None:
    lines = ["# Filee Web", f"o {dst.stem}"]
    for v in mesh.verts:
        lines.append("v %.6f %.6f %.6f" % v)
    for f in mesh.faces:
        lines.append("f " + " ".join(str(i + 1) for i in f))
    dst.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _write_ply(mesh: Mesh, dst: Path, binary: bool = False) -> None:
    tris = _triangulate(mesh)
    header = ["ply"]
    header.append("format binary_little_endian 1.0" if binary else "format ascii 1.0")
    header.append(f"element vertex {len(mesh.verts)}")
    header += ["property float x", "property float y", "property float z"]
    header.append(f"element face {len(tris)}")
    header.append("property list uchar int vertex_indices")
    header.append("end_header")
    if binary:
        out = bytearray("\n".join(header).encode() + b"\n")
        for v in mesh.verts:
            out += struct.pack("<fff", *v)
        for a, b, c in tris:
            out += struct.pack("<Biii", 3, a, b, c)
        dst.write_bytes(bytes(out))
        return
    lines = header + ["%.6f %.6f %.6f" % v for v in mesh.verts]
    lines += [f"3 {a} {b} {c}" for a, b, c in tris]
    dst.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _write_off(mesh: Mesh, dst: Path) -> None:
    lines = ["OFF", f"{len(mesh.verts)} {len(mesh.faces)} 0"]
    lines += ["%.6f %.6f %.6f" % v for v in mesh.verts]
    lines += [f"{len(f)} " + " ".join(str(i) for i in f) for f in mesh.faces]
    dst.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _write_glb(mesh: Mesh, dst: Path) -> None:
    tris = _triangulate(mesh)
    import io
    vbuf = io.BytesIO()
    for v in mesh.verts:
        vbuf.write(struct.pack("<fff", *v))
    ibuf = io.BytesIO()
    for a, b, c in tris:
        ibuf.write(struct.pack("<III", a, b, c))
    vb, ib = vbuf.getvalue(), ibuf.getvalue()
    while len(vb) % 4:
        vb += b"\0"
    while len(ib) % 4:
        ib += b"\0"
    blob = vb + ib
    xs = [v[0] for v in mesh.verts]
    ys = [v[1] for v in mesh.verts]
    zs = [v[2] for v in mesh.verts]
    j = {
        "asset": {"version": "2.0", "generator": "Filee Web"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0, "name": dst.stem}],
        "meshes": [{"primitives": [{
            "attributes": {"POSITION": 0}, "indices": 1, "mode": 4}]}],
        "buffers": [{"byteLength": len(blob)}],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": len(vb),
             "target": 34962},
            {"buffer": 0, "byteOffset": len(vb), "byteLength": len(ib),
             "target": 34963},
        ],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": len(mesh.verts),
             "type": "VEC3", "min": [min(xs), min(ys), min(zs)],
             "max": [max(xs), max(ys), max(zs)]},
            {"bufferView": 1, "componentType": 5125, "count": len(tris) * 3,
             "type": "SCALAR"},
        ],
    }
    jb = json.dumps(j, separators=(",", ":")).encode("utf-8")
    while len(jb) % 4:
        jb += b" "
    total = 12 + 8 + len(jb) + 8 + len(blob)
    out = bytearray()
    out += struct.pack("<III", 0x46546C67, 2, total)
    out += struct.pack("<II", len(jb), 0x4E4F534A) + jb
    out += struct.pack("<II", len(blob), 0x004E4942) + blob
    dst.write_bytes(bytes(out))


def _write_gltf(mesh: Mesh, dst: Path) -> None:
    tris = _triangulate(mesh)
    vbuf = b"".join(struct.pack("<fff", *v) for v in mesh.verts)
    ibuf = b"".join(struct.pack("<III", *t) for t in tris)
    blob = vbuf + ibuf
    while len(blob) % 4:
        blob += b"\0"
    xs = [v[0] for v in mesh.verts]
    ys = [v[1] for v in mesh.verts]
    zs = [v[2] for v in mesh.verts]
    j = {
        "asset": {"version": "2.0", "generator": "Filee Web"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0, "name": dst.stem}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0},
                                    "indices": 1, "mode": 4}]}],
        "buffers": [{"byteLength": len(blob),
                     "uri": "data:application/octet-stream;base64," +
                            base64.b64encode(blob).decode()}],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": len(vbuf),
             "target": 34962},
            {"buffer": 0, "byteOffset": len(vbuf), "byteLength": len(ibuf),
             "target": 34963},
        ],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": len(mesh.verts),
             "type": "VEC3", "min": [min(xs), min(ys), min(zs)],
             "max": [max(xs), max(ys), max(zs)]},
            {"bufferView": 1, "componentType": 5125, "count": len(tris) * 3,
             "type": "SCALAR"},
        ],
    }
    dst.write_text(json.dumps(j, indent=2), encoding="utf-8")


def _write_3mf(mesh: Mesh, dst: Path) -> None:
    import zipfile
    tris = _triangulate(mesh)
    vx = "".join(
        f'<vertex x="{v[0]:.6f}" y="{v[1]:.6f}" z="{v[2]:.6f}"/>'
        for v in mesh.verts)
    tx = "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in tris)
    model = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<model unit="millimeter" xml:lang="en-US" '
        'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">'
        f'<resources><object id="1" type="model"><mesh>'
        f'<vertices>{vx}</vertices><triangles>{tx}</triangles>'
        '</mesh></object></resources>'
        '<build><item objectid="1"/></build></model>')
    rels = ('<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/'
            'relationships"><Relationship Target="/3D/3dmodel.model" Id="rel0" '
            'Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>'
            '</Relationships>')
    ctypes = ('<?xml version="1.0" encoding="UTF-8"?>'
              '<Types xmlns="http://schemas.openxmlformats.org/package/2006/'
              'content-types">'
              '<Default Extension="rels" ContentType="application/vnd.openxmlformats'
              '-package.relationships+xml"/>'
              '<Default Extension="model" ContentType="application/vnd.ms-package'
              '.3dmanufacturing-3dmodel+xml"/></Types>')
    with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", ctypes)
        zf.writestr("_rels/.rels", rels)
        zf.writestr("3D/3dmodel.model", model)


def _triangulate(mesh: Mesh) -> list[tuple[int, int, int]]:
    tris = []
    for f in mesh.faces:
        for i in range(1, len(f) - 1):
            tris.append((f[0], f[i], f[i + 1]))
    return tris


def _normal(a, b, c):
    ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
    vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
    nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
    ln = (nx * nx + ny * ny + nz * nz) ** 0.5 or 1.0
    return (nx / ln, ny / ln, nz / ln)


# --------------------------------------------------------------------------
# 渲染预览
# --------------------------------------------------------------------------

def render_svg(mesh: Mesh, size: int = 800, color: str = "#6c5ce7",
               wireframe: bool = False, bg: str = "#ffffff") -> str:
    """正交投影 + 画家算法的简单渲染。"""
    tris = _triangulate(mesh)
    if not tris:
        raise RuntimeError("模型没有三角面")
    # 归一化到 [-1,1]
    xs = [v[0] for v in mesh.verts]
    ys = [v[1] for v in mesh.verts]
    zs = [v[2] for v in mesh.verts]
    cx, cy, cz = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2, \
        (max(zs) + min(zs)) / 2
    scale = max(max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs)) or 1.0
    # 等轴测旋转
    import math
    ay, ax = math.radians(35), math.radians(30)

    def proj(v):
        x, y, z = (v[0] - cx) / scale, (v[1] - cy) / scale, (v[2] - cz) / scale
        # 绕 Y 轴
        x1 = x * math.cos(ay) + z * math.sin(ay)
        z1 = -x * math.sin(ay) + z * math.cos(ay)
        # 绕 X 轴
        y1 = y * math.cos(ax) - z1 * math.sin(ax)
        z2 = y * math.sin(ax) + z1 * math.cos(ax)
        return x1, y1, z2

    P = [proj(v) for v in mesh.verts]
    items = []
    light = (0.4, 0.6, 0.7)
    for a, b, c in tris:
        pa, pb, pc = P[a], P[b], P[c]
        depth = (pa[2] + pb[2] + pc[2]) / 3
        n = _normal(mesh.verts[a], mesh.verts[b], mesh.verts[c])
        # 简化的光照（用原始法线）
        inten = abs(n[0] * light[0] + n[1] * light[1] + n[2] * light[2])
        inten = 0.35 + 0.65 * min(1.0, inten)
        items.append((depth, pa, pb, pc, inten))
    items.sort(key=lambda t: t[0])

    half = size / 2
    pad = size * 0.42
    base_rgb = _hex_to_rgb(color)
    parts = []
    for depth, pa, pb, pc, inten in items:
        r = int(base_rgb[0] * inten)
        g = int(base_rgb[1] * inten)
        bl = int(base_rgb[2] * inten)
        pts = " ".join(f"{half + p[0] * pad:.2f},{half - p[1] * pad:.2f}"
                       for p in (pa, pb, pc))
        if wireframe:
            parts.append(f'<polygon points="{pts}" fill="none" '
                         f'stroke="rgb({r},{g},{bl})" stroke-width="0.6"/>')
        else:
            parts.append(f'<polygon points="{pts}" fill="rgb({r},{g},{bl})" '
                         f'stroke="rgb({r},{g},{bl})" stroke-width="0.4"/>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {size}" '
            f'width="{size}" height="{size}">'
            f'<rect width="100%" height="100%" fill="{bg}"/>'
            + "".join(parts) + "</svg>")


def _hex_to_rgb(h: str):
    h = h.strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    try:
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    except (ValueError, IndexError):
        return (108, 92, 231)


# --------------------------------------------------------------------------
# 主转换
# --------------------------------------------------------------------------

def convert_model(src: Path, dst: Path, opts: dict) -> None:
    mesh = read_mesh(src)
    ext = dst.suffix.lower().lstrip(".")
    if ext == "svg":
        dst.write_text(render_svg(
            mesh,
            int(float(opts.get("preview_size") or 800)),
            str(opts.get("color") or "#6c5ce7"),
            bool(opts.get("wireframe")),
            str(opts.get("bg") or "#ffffff")), encoding="utf-8")
        return
    if ext in ("png", "jpg", "jpeg", "webp", "pdf"):
        tmp = dst.with_suffix(".filee-tmp.svg")
        tmp.write_text(render_svg(
            mesh,
            int(float(opts.get("preview_size") or 800)),
            str(opts.get("color") or "#6c5ce7"),
            bool(opts.get("wireframe")),
            str(opts.get("bg") or "#ffffff")), encoding="utf-8")
        try:
            from .vector import _rasterize, _to_pdf
            if ext == "pdf":
                _to_pdf(tmp, dst, opts)
            else:
                _rasterize(tmp, dst, opts)
        finally:
            tmp.unlink(missing_ok=True)
        return
    write_mesh(mesh, dst)


converter(MODEL_SRC, MODEL_DST, engine="builtin", cost=1.5,
          label="3D 模型转换", options=MODEL3D_OPTIONS)(convert_model)
