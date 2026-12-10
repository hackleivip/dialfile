"""压缩包引擎：解压与打包。"""

from __future__ import annotations

import os
import shutil
import tarfile
import zipfile
from pathlib import Path

from ..registry import Option, converter

ARCHIVE_OPTIONS = (
    Option("password", "解压密码", "text", "", help="加密压缩包需要"),
    Option("level", "压缩级别", "number", 6, min=0, max=9, step=1),
    Option("keep_structure", "保留目录结构", "bool", True),
)

ARCHIVE_SRC = ["zip", "7z", "rar", "tar", "gz", "tgz", "bz2", "tbz", "tbz2",
               "xz", "txz", "zst", "lz4", "lzma", "iso", "cab", "dmg", "alz",
               "egg", "gma", "vpk", "bsp", "jar", "war", "nupkg", "apk",
               "apks", "xapk", "apkm", "aab", "zxp", "msix", "appx", "msi",
               "bin", "cue", "wbpz", "skill", "tar.gz", "tar.bz2", "tar.xz",
               "tar.zst"]

ARCHIVE_DST = ["zip", "7z", "tar", "tar.gz", "tar.bz2", "tar.xz", "tar.zst",
               "gz", "zst", "iso", "gma"]

# 这些"压缩包"其实只是换了扩展名的 ZIP
_ZIP_ALIASES = {"jar", "war", "nupkg", "apk", "apks", "xapk", "apkm", "aab",
                "zxp", "msix", "appx", "gma", "egg", "skill", "cbz", "wbpz",
                "kepub", "epub", "fbz", "htmlz", "txtz", "txz_", "xpi", "vsix"}


def _is_zip(path: Path) -> bool:
    try:
        with path.open("rb") as fh:
            return fh.read(4) == b"PK\x03\x04" or fh.read(2) == b"PK"
    except OSError:
        return False


def _real_ext(path: Path) -> str:
    """识别复合扩展名（tar.gz / tar.bz2 / tar.xz / tar.zst）。"""
    name = path.name.lower()
    for compound in ("tar.gz", "tar.bz2", "tar.xz", "tar.zst"):
        if name.endswith("." + compound):
            return compound
    return path.suffix.lower().lstrip(".")


def extract(src: Path, dst_dir: Path, opts: dict | None = None) -> list[Path]:
    """把压缩包解到 dst_dir，返回解出的文件列表。"""
    opts = opts or {}
    ext = _real_ext(src)
    pwd = str(opts.get("password") or "") or None
    out: list[Path] = []
    dst_dir.mkdir(parents=True, exist_ok=True)

    if _is_zip(src) or ext in _ZIP_ALIASES:
        with zipfile.ZipFile(src) as zf:
            if pwd:
                zf.setpassword(pwd.encode())
            for info in zf.infolist():
                if info.is_dir():
                    continue
                target = _safe_join(dst_dir, info.filename)
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info) as fh, target.open("wb") as fo:
                    shutil.copyfileobj(fh, fo)
                out.append(target)
        return out

    if ext == "7z":
        import py7zr
        with py7zr.SevenZipFile(src, mode="r", password=pwd) as z:
            z.extractall(path=dst_dir)
        return [p for p in dst_dir.rglob("*") if p.is_file()]

    if ext == "rar":
        import rarfile
        with rarfile.RarFile(src) as rf:
            if pwd:
                rf.setpassword(pwd)
            for info in rf.infolist():
                if info.is_dir():
                    continue
                target = _safe_join(dst_dir, info.filename)
                target.parent.mkdir(parents=True, exist_ok=True)
                with rf.open(info) as fh, target.open("wb") as fo:
                    shutil.copyfileobj(fh, fo)
                out.append(target)
        return out

    if ext in ("tar", "tar.gz", "tgz", "tar.bz2", "tbz", "tbz2", "tar.xz",
               "txz", "tar.zst"):
        mode = {"tar": "r:", "tar.gz": "r:gz", "tgz": "r:gz",
                "tar.bz2": "r:bz2", "tbz": "r:bz2", "tbz2": "r:bz2",
                "tar.xz": "r:xz", "txz": "r:xz"}.get(ext, "r:*")
        if ext == "tar.zst":
            return _extract_tar_zst(src, dst_dir)
        with tarfile.open(src, mode) as tf:
            tf.extractall(dst_dir, filter="data")
        return [p for p in dst_dir.rglob("*") if p.is_file()]

    if ext in ("gz", "bz2", "xz", "zst", "lz4", "lzma"):
        return [_extract_single(src, dst_dir, ext)]

    if ext == "iso":
        return _extract_iso(src, dst_dir)

    if ext in ("cab", "msi", "dmg", "alz", "bin"):
        return _extract_with_7zip(src, dst_dir, pwd)

    # 兜底：尝试 tarfile / zipfile
    try:
        with tarfile.open(src) as tf:
            tf.extractall(dst_dir, filter="data")
        return [p for p in dst_dir.rglob("*") if p.is_file()]
    except Exception:  # noqa: BLE001
        pass
    raise RuntimeError(f"无法解压 {ext}（可能需要安装 7-Zip）")


def _safe_join(base: Path, name: str) -> Path:
    """防止 zip slip 路径穿越。"""
    target = (base / name).resolve()
    if not str(target).startswith(str(base.resolve())):
        raise RuntimeError(f"压缩包含有非法路径：{name}")
    return target


def _extract_tar_zst(src: Path, dst_dir: Path) -> list[Path]:
    import subprocess
    import tempfile
    from .. import env
    ff = env.find_ffmpeg()
    if ff:
        # ffmpeg 能解 zstd
        tmp_tar = dst_dir / ".filee-tmp.tar"
        r = subprocess.run([ff, "-y", "-i", str(src), "-c", "copy", str(tmp_tar)],
                           capture_output=True, text=True, timeout=600)
        if tmp_tar.exists():
            with tarfile.open(tmp_tar) as tf:
                tf.extractall(dst_dir, filter="data")
            tmp_tar.unlink(missing_ok=True)
            return [p for p in dst_dir.rglob("*") if p.is_file()]
    try:
        import zstandard  # type: ignore
        dctx = zstandard.ZstdDecompressor()
        tmp_tar = dst_dir / ".filee-tmp.tar"
        with src.open("rb") as fh, tmp_tar.open("wb") as fo:
            dctx.copy_stream(fh, fo)
        with tarfile.open(tmp_tar) as tf:
            tf.extractall(dst_dir, filter="data")
        tmp_tar.unlink(missing_ok=True)
        return [p for p in dst_dir.rglob("*") if p.is_file()]
    except ImportError:
        pass
    raise RuntimeError("解压 tar.zst 需要 zstandard：pip install zstandard")


def _extract_single(src: Path, dst_dir: Path, ext: str) -> Path:
    name = src.name
    for suf in (".gz", ".bz2", ".xz", ".zst", ".lz4", ".lzma"):
        if name.lower().endswith(suf):
            name = name[: -len(suf)]
            break
    target = dst_dir / name
    if ext == "gz":
        import gzip
        with gzip.open(src, "rb") as fi, target.open("wb") as fo:
            shutil.copyfileobj(fi, fo)
    elif ext == "bz2":
        import bz2
        with bz2.open(src, "rb") as fi, target.open("wb") as fo:
            shutil.copyfileobj(fi, fo)
    elif ext == "xz" or ext == "lzma":
        import lzma
        with lzma.open(src, "rb") as fi, target.open("wb") as fo:
            shutil.copyfileobj(fi, fo)
    elif ext == "zst":
        import subprocess
        from .. import env
        ff = env.find_ffmpeg()
        if not ff:
            try:
                import zstandard  # type: ignore
            except ImportError:
                raise RuntimeError("解压 zst 需要 zstandard：pip install zstandard")
            dctx = zstandard.ZstdDecompressor()
            with src.open("rb") as fi, target.open("wb") as fo:
                dctx.copy_stream(fi, fo)
            return target
        subprocess.run([ff, "-y", "-i", str(src), "-c", "copy", str(target)],
                       capture_output=True, timeout=600)
        if not target.exists():
            raise RuntimeError("zstd 解压失败")
    elif ext == "lz4":
        import lz4.frame  # type: ignore
        with lz4.frame.open(src, "rb") as fi, target.open("wb") as fo:
            shutil.copyfileobj(fi, fo)
    return target


def _extract_iso(src: Path, dst_dir: Path) -> list[Path]:
    """用 pycdlib 解 ISO（同时支持 Joliet 和 Rock Ridge 名字）。"""
    import pycdlib
    iso = pycdlib.PyCdlib()
    iso.open(str(src))
    out: list[Path] = []
    try:
        for path, dirs, files in iso.walk(iso_path="/"):
            for d in dirs:
                target = _safe_join(dst_dir, f"{path}{d}".lstrip("/"))
                target.mkdir(parents=True, exist_ok=True)
            for name in files:
                full = f"{path}{name}".lstrip("/")
                target = _safe_join(dst_dir, full)
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open("wb") as fh:
                    iso.get_file_from_iso_fp(fh, iso_path=f"/{full}")
                out.append(target)
    finally:
        iso.close()
    if not out:
        raise RuntimeError("ISO 里没有找到文件")
    return out


def _extract_with_7zip(src: Path, dst_dir: Path, pwd: str | None) -> list[Path]:
    import subprocess
    from .. import env
    sz = env.find_sevenzip()
    if not sz:
        raise RuntimeError(
            f"解压 {src.suffix} 需要 7-Zip。请安装：winget install 7zip.7zip")
    cmd = [sz, "x", str(src), f"-o{dst_dir}", "-y"]
    if pwd:
        cmd.append(f"-p{pwd}")
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
    files = [p for p in dst_dir.rglob("*") if p.is_file()]
    if not files:
        raise RuntimeError(f"7-Zip 解压失败：{(r.stdout or r.stderr or '')[-300:]}")
    return files


# --------------------------------------------------------------------------
# 打包
# --------------------------------------------------------------------------

def pack(files: list[Path], dst: Path, opts: dict | None = None) -> None:
    opts = opts or {}
    ext = _real_ext(dst)
    try:
        level = int(float(opts.get("level") or 6))
    except (TypeError, ValueError):
        level = 6
    level = max(0, min(9, level))

    if ext == "zip":
        with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED,
                             compresslevel=level) as zf:
            for f in files:
                zf.write(f, _arcname(f, files))
        return
    if ext == "7z":
        import py7zr
        with py7zr.SevenZipFile(dst, "w") as z:
            for f in files:
                z.write(f, _arcname(f, files))
        return
    if ext in ("tar", "tar.gz", "tar.bz2", "tar.xz", "tar.zst", "tgz"):
        mode = {"tar": "w", "tar.gz": "w:gz", "tgz": "w:gz",
                "tar.bz2": "w:bz2", "tar.xz": "w:xz"}.get(ext)
        if ext == "tar.zst":
            _pack_tar_zst(files, dst, _arcname)
            return
        with tarfile.open(dst, mode or "w") as tf:
            for f in files:
                tf.add(f, arcname=_arcname(f, files))
        return
    if ext == "gz":
        import gzip
        if len(files) != 1:
            raise RuntimeError("gz 只能压缩单个文件，多文件请用 tar.gz")
        with gzip.open(dst, "wb", compresslevel=level) as fo, \
                files[0].open("rb") as fi:
            shutil.copyfileobj(fi, fo)
        return
    if ext == "zst":
        try:
            import zstandard  # type: ignore
        except ImportError:
            raise RuntimeError("打包 zst 需要 zstandard：pip install zstandard")
        if len(files) != 1:
            raise RuntimeError("zst 只能压缩单个文件，多文件请用 tar.zst")
        cctx = zstandard.ZstdCompressor(level=level)
        with files[0].open("rb") as fi, dst.open("wb") as fo:
            cctx.copy_stream(fi, fo)
        return
    if ext == "iso":
        _pack_iso(files, dst)
        return
    if ext == "gma":
        _pack_gma(files, dst)
        return
    raise RuntimeError(f"不支持打包为 {ext}")


def _arcname(f: Path, files: list[Path]) -> str:
    """多文件时保留父目录名，单文件时只保留文件名。"""
    if len(files) == 1:
        return f.name
    try:
        common = Path(os.path.commonpath([str(x.parent) for x in files]))
        return str(f.relative_to(common)).replace("\\", "/")
    except ValueError:
        return f.name


def _pack_tar_zst(files, dst: Path, arcname) -> None:
    import subprocess
    from .. import env
    tmp_tar = dst.with_suffix(".filee-tmp.tar")
    with tarfile.open(tmp_tar, "w") as tf:
        for f in files:
            tf.add(f, arcname=arcname(f, files))
    try:
        try:
            import zstandard  # type: ignore
            cctx = zstandard.ZstdCompressor(level=6)
            with tmp_tar.open("rb") as fi, dst.open("wb") as fo:
                cctx.copy_stream(fi, fo)
            return
        except ImportError:
            pass
        ff = env.find_ffmpeg()
        if not ff:
            raise RuntimeError("打包 tar.zst 需要 zstandard 或 FFmpeg")
        subprocess.run([ff, "-y", "-i", str(tmp_tar), "-c", "copy", str(dst)],
                       capture_output=True, timeout=900)
        if not dst.exists():
            raise RuntimeError("tar.zst 打包失败")
    finally:
        tmp_tar.unlink(missing_ok=True)


def _pack_iso(files, dst: Path) -> None:
    """用 pycdlib 写 ISO9660 + Joliet + Rock Ridge（Windows / Linux / macOS 都能读）。"""
    import pycdlib
    iso = pycdlib.PyCdlib()
    iso.new(interchange_level=3, joliet=3, rock_ridge="1.09",
            vol_ident=(dst.stem.upper()[:32] or "FILEE"))
    try:
        # 建立中间目录
        made: set[str] = set()
        for f in files:
            rel = _arcname(f, files).replace("\\", "/").strip("/")
            parts = rel.split("/")
            acc = ""
            for p in parts[:-1]:
                acc = f"{acc}/{p}" if acc else f"/{p}"
                if acc in made:
                    continue
                made.add(acc)
                iso.add_directory(iso_path=acc.upper(),
                                  joliet_path=acc,
                                  rr_name=p)
        for f in files:
            rel = _arcname(f, files).replace("\\", "/").strip("/")
            base = rel.split("/")[-1]
            iso.add_file(str(f), iso_path="/" + rel.upper(),
                         joliet_path="/" + rel, rr_name=base)
        iso.write(str(dst))
    finally:
        iso.close()




def _pack_gma(files, dst: Path) -> None:
    """Garry's Mod addon (GMA)：简单的自定义二进制格式。"""
    import struct
    import zlib
    entries = []
    for f in files:
        data = f.read_bytes()
        entries.append((f.name.replace("\\", "/"), data))
    out = byte64 = bytearray()
    out += b"GMAD"
    out += struct.pack("<I", 3)          # 版本
    out += struct.pack("<Q", 0)          # steamid
    out += struct.pack("<Q", 0)          # 时间戳
    out += b"\x00" * (4 + 16 + 16 + 16 + 16)  # 名称/描述/作者等（空）
    out += struct.pack("<I", 1)          # addon 版本
    for name, data in entries:
        out += struct.pack("<I", len(name))
        out += name.encode("utf-8")
        out += struct.pack("<Q", len(data))
        out += struct.pack("<I", 0)      # crc（0 表示不校验）
        out += data
    out += struct.pack("<I", 0)          # 结束标记
    out += struct.pack("<I", 0)
    dst.write_bytes(bytes(out))


# --------------------------------------------------------------------------
# 注册：压缩包 -> 压缩包（先解压再按目标格式重打包）
# --------------------------------------------------------------------------

def repack(src: Path, dst: Path, opts: dict) -> None:
    tmp = dst.parent / f".filee-extract-{dst.stem}"
    if tmp.exists():
        shutil.rmtree(tmp, ignore_errors=True)
    try:
        files = extract(src, tmp, opts)
        if not files:
            raise RuntimeError("压缩包是空的")
        pack(files, dst, opts)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


converter(ARCHIVE_SRC, ARCHIVE_DST, engine="archive", cost=2.0,
          label="压缩包互转（解压后重打包）", options=ARCHIVE_OPTIONS)(repack)

# 压缩包 -> 目录（解压）：用特殊目标 "dir"
def unpack_to_dir(src: Path, dst: Path, opts: dict) -> None:
    """解压到 dst 同名的文件夹里（dst 是任务层分配的占位路径）。"""
    target = dst.parent / dst.stem
    if target.exists():
        import shutil as _sh
        _sh.rmtree(target, ignore_errors=True)
    target.mkdir(parents=True, exist_ok=True)
    extract(src, target, opts)
    # 任务层会检查 dst 是否存在；这里写一个标记文件表示完成
    dst.write_text(f"已解压到 {target.name}/\n", encoding="utf-8")


converter(ARCHIVE_SRC, ["dir", "folder"], engine="archive", cost=1.0,
          label="解压到文件夹", options=ARCHIVE_OPTIONS)(unpack_to_dir)

def single_to_zip(src: Path, dst: Path, opts: dict) -> None:
    pack([src], dst, opts)


# 任意文件 -> ZIP（打包成单文件 ZIP）
converter(["*"], ["zip"], engine="archive", cost=3.0,
          label="打包为 ZIP", options=ARCHIVE_OPTIONS)(single_to_zip)
