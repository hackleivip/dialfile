"""把打包好的 dist/DialFile 打成"双击安装"的安装包（Inno Setup）。

    python build_installer.py            # 用现有的 dist/DialFile
    python build_installer.py --rebuild  # 先重新打包 exe，再打安装包

产物：dist/installer/格式转盘-1.0.1-安装包.exe
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parent
ISS = ROOT / "installer" / "dialfile.iss"
PAYLOAD = ROOT / "dist" / "DialFile"


def find_iscc() -> str | None:
    """找 Inno Setup 的命令行编译器。"""
    candidates = [
        r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
        r"C:\Program Files\Inno Setup 6\ISCC.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"),
        os.path.expandvars(r"%LOCALAPPDATA%\Programs\Inno Setup 7\ISCC.exe"),
    ]
    for c in candidates:
        if Path(c).is_file():
            return c
    found = shutil.which("ISCC")
    if found:
        return found
    # 兜底：在常见安装根目录里扫一遍
    for base in (r"C:\Program Files (x86)", r"C:\Program Files",
                 os.path.expandvars(r"%LOCALAPPDATA%\Programs")):
        p = Path(base)
        if not p.is_dir():
            continue
        for hit in p.glob("Inno Setup*/ISCC.exe"):
            return str(hit)
    return None


def main() -> int:
    if "--rebuild" in sys.argv or not (PAYLOAD / "DialFile.exe").is_file():
        print("→ 先打包桌面程序 …", flush=True)
        # 在当前进程里直接调用（不要再多套一层子进程：
        # PyInstaller 的隔离子进程靠管道传数据，层级多了会报 Errno 22）
        sys.path.insert(0, str(ROOT))
        import build_desktop
        code = build_desktop.main()
        if code != 0:
            print("打包 exe 失败，安装包未生成")
            return code

    iscc = find_iscc()
    if not iscc:
        print("没找到 Inno Setup（ISCC.exe）。")
        print("安装方法：winget install --id JRSoftware.InnoSetup -e")
        return 2

    print(f"编译器：{iscc}")
    out_dir = ROOT / "dist" / "installer"
    out_dir.mkdir(parents=True, exist_ok=True)
    cmd = [iscc, str(ISS)]
    print("$ " + " ".join(cmd), flush=True)
    code = subprocess.call(cmd, cwd=str(ROOT))
    if code == 0:
        for f in sorted(out_dir.glob("*.exe")):
            print(f"\n完成：{f}\n大小：{f.stat().st_size / 1024 / 1024:.1f} MB")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
