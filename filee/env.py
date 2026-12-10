"""可选外部引擎探测（ffmpeg / LibreOffice / Ghostscript / Pandoc）。"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path


@dataclass
class EngineInfo:
    key: str
    name: str
    path: str
    version: str
    available: bool

    def to_dict(self) -> dict:
        return {
            "key": self.key,
            "name": self.name,
            "path": self.path,
            "version": self.version,
            "available": self.available,
        }


# Windows 上常见的 LibreOffice 安装位置
_LO_PATHS = [
    r"C:\Program Files\LibreOffice\program\soffice.exe",
    r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
    "/usr/bin/soffice",
    "/usr/lib/libreoffice/program/soffice",
    "/Applications/LibreOffice.app/Contents/MacOS/soffice",
]


def _probe_version(path: str, args: list[str], pattern: str = "") -> str:
    try:
        out = subprocess.run([path, *args], capture_output=True, text=True,
                             timeout=15, errors="ignore")
        text = (out.stdout or "") + (out.stderr or "")
        first = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
        return first[:80]
    except Exception:  # noqa: BLE001
        return ""


# --------------------------------------------------------------------------
# 随程序一起打包的外部工具（filee/bin/）
# --------------------------------------------------------------------------

def bin_dir() -> Path:
    """外部工具目录：源码运行时是 filee/bin，打包后是 _internal/filee/bin。"""
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
        return base / "filee" / "bin"
    return Path(__file__).resolve().parent / "bin"


def bundled(*names: str) -> str:
    """在 bin 目录里找随程序打包的工具，找到返回完整路径。"""
    d = bin_dir()
    for n in names:
        for cand in (d / n, d / f"{n}.exe"):
            if cand.is_file():
                return str(cand)
    return ""


def find_soffice() -> str:
    p = shutil.which("soffice") or shutil.which("libreoffice")
    if p:
        return p
    for c in _LO_PATHS:
        if Path(c).exists():
            return c
    return ""


def find_ffmpeg() -> str:
    return bundled("ffmpeg") or shutil.which("ffmpeg") or ""


def find_ffprobe() -> str:
    return bundled("ffprobe") or shutil.which("ffprobe") or ""


def find_gs() -> str:
    b = bundled("gswin64c", "gswin32c", "gs")
    if b:
        return b
    for name in ("gswin64c", "gswin32c", "gs"):
        p = shutil.which(name)
        if p:
            return p
    return ""


def find_pandoc() -> str:
    return bundled("pandoc") or shutil.which("pandoc") or ""


def find_sevenzip() -> str:
    b = bundled("7z", "7za", "7zr")
    if b:
        return b
    for name in ("7z", "7za", "7zr"):
        p = shutil.which(name)
        if p:
            return p
    for c in (r"C:\Program Files\7-Zip\7z.exe",
              r"C:\Program Files (x86)\7-Zip\7z.exe"):
        if Path(c).exists():
            return c
    return ""


@lru_cache(maxsize=1)
def probe() -> dict[str, EngineInfo]:
    ff = find_ffmpeg()
    so = find_soffice()
    gs = find_gs()
    pd = find_pandoc()
    sz = find_sevenzip()
    bd = str(bin_dir()).lower()

    def tag(path: str, name: str) -> str:
        # 随程序打包的工具，在界面上标一下"内置"
        return f"{name}（内置）" if path and path.lower().startswith(bd) else name

    return {
        "ffmpeg": EngineInfo("ffmpeg", tag(ff, "FFmpeg"), ff,
                             _probe_version(ff, ["-version"]) if ff else "", bool(ff)),
        "libreoffice": EngineInfo("libreoffice", tag(so, "LibreOffice"), so,
                                  _probe_version(so, ["--version"]) if so else "", bool(so)),
        "ghostscript": EngineInfo("ghostscript", tag(gs, "Ghostscript"), gs,
                                  _probe_version(gs, ["--version"]) if gs else "", bool(gs)),
        "pandoc": EngineInfo("pandoc", tag(pd, "Pandoc"), pd,
                             _probe_version(pd, ["--version"]) if pd else "", bool(pd)),
        "7zip": EngineInfo("7zip", tag(sz, "7-Zip"), sz,
                           _probe_version(sz, ["i"]) if sz else "", bool(sz)),
    }


def has(key: str) -> bool:
    return probe().get(key, EngineInfo(key, key, "", "", False)).available


def status() -> list[dict]:
    return [e.to_dict() for e in probe().values()]


def refresh() -> list[dict]:
    probe.cache_clear()
    return status()
