"""下载构建所需的第三方文件（这些文件不进仓库，体积大或不允许再分发）。

    python tools/fetch_deps.py            # 全部
    python tools/fetch_deps.py ffmpeg     # 只下 FFmpeg

下载内容：
    filee/bin/ffmpeg.exe, ffprobe.exe     音视频转换（GPL，附许可证）
    installer/vendor/*.exe                WebView2 / .NET 4.8 官方安装器
    installer/lang/ChineseSimplified.isl  Inno Setup 简体中文语言包
"""

from __future__ import annotations

import shutil
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

FFMPEG_URLS = [
    "https://www.gyan.dev/ffmpeg/builds/packages/ffmpeg-9.1-essentials_build.zip",
    "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip",
]
WEBVIEW2_URL = "https://go.microsoft.com/fwlink/p/?LinkId=2124703"
DOTNET_URL = "https://go.microsoft.com/fwlink/?LinkId=2085155"
ISL_URL = ("https://raw.githubusercontent.com/kira-96/"
           "Inno-Setup-Chinese-Simplified-Translation/main/ChineseSimplified.isl")


def download(url: str, dst: Path) -> Path:
    dst.parent.mkdir(parents=True, exist_ok=True)
    print(f"→ {url}\n  → {dst}", flush=True)
    req = urllib.request.Request(url, headers={"User-Agent": "DialFile-fetch"})
    tmp = dst.with_suffix(dst.suffix + ".part")
    with urllib.request.urlopen(req, timeout=120) as r, open(tmp, "wb") as f:  # noqa: S310
        shutil.copyfileobj(r, f, 1024 * 1024)
    tmp.replace(dst)
    print(f"  完成：{dst.stat().st_size / 1024 / 1024:.1f} MB", flush=True)
    return dst


def fetch_ffmpeg() -> None:
    out = ROOT / "filee" / "bin"
    if (out / "ffmpeg.exe").is_file() and (out / "ffprobe.exe").is_file():
        print("FFmpeg 已存在，跳过")
        return
    out.mkdir(parents=True, exist_ok=True)
    zip_path = ROOT / "_tools" / "ffmpeg.zip"
    last_err: Exception | None = None
    for url in FFMPEG_URLS:
        try:
            download(url, zip_path)
            with zipfile.ZipFile(zip_path) as z:
                names = z.namelist()
                for exe in ("ffmpeg.exe", "ffprobe.exe"):
                    hit = next(n for n in names if n.endswith(f"bin/{exe}"))
                    with z.open(hit) as src, open(out / exe, "wb") as dst:
                        shutil.copyfileobj(src, dst, 1024 * 1024)
                    print(f"  解出 {exe}")
                lic = next((n for n in names if n.endswith("LICENSE")), None)
                if lic:
                    (out / "LICENSE-FFmpeg.txt").write_bytes(z.read(lic))
            zip_path.unlink(missing_ok=True)
            return
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            print(f"  失败：{exc}", flush=True)
    raise SystemExit(f"FFmpeg 下载失败：{last_err}")


def fetch_installer_vendor() -> None:
    v = ROOT / "installer" / "vendor"
    if not (v / "MicrosoftEdgeWebView2Setup.exe").is_file():
        download(WEBVIEW2_URL, v / "MicrosoftEdgeWebView2Setup.exe")
    if not (v / "ndp48-web.exe").is_file():
        download(DOTNET_URL, v / "ndp48-web.exe")


def fetch_language() -> None:
    p = ROOT / "installer" / "lang" / "ChineseSimplified.isl"
    if not p.is_file():
        download(ISL_URL, p)


def main() -> int:
    what = sys.argv[1:] or ["ffmpeg", "vendor", "lang"]
    if "ffmpeg" in what:
        fetch_ffmpeg()
    if "vendor" in what:
        fetch_installer_vendor()
    if "lang" in what:
        fetch_language()
    print("\n全部就绪")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
