"""把格式转盘打包成独立的桌面程序。

    python build_desktop.py

产物：dist/DialFile/DialFile.exe（绿色目录，双击即可运行）
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parent


def make_icon(path: Path) -> None:
    """画一个转盘图标（跟托盘图标同一套配色）。"""
    from PIL import Image, ImageDraw

    size = 256
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((20, 20, size - 20, size - 20), outline=(109, 94, 252, 255), width=30)
    d.ellipse((96, 96, 160, 160), fill=(34, 211, 238, 255))
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, format="ICO",
             sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])


def main() -> int:
    icon = ROOT / "assets" / "dialfile.ico"
    make_icon(icon)
    print(f"图标：{icon}")

    cmd = [sys.executable, "-m", "PyInstaller", str(ROOT / "dialfile.spec"),
           "--noconfirm", "--clean"]
    print("$ " + " ".join(cmd), flush=True)
    code = subprocess.call(cmd, cwd=str(ROOT))
    if code == 0:
        exe = ROOT / "dist" / "DialFile" / "DialFile.exe"
        print(f"\n完成：{exe}")
        if exe.exists():
            print(f"大小：{exe.stat().st_size / 1024 / 1024:.1f} MB（不含依赖目录）")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
