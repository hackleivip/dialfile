# -*- mode: python ; coding: utf-8 -*-
"""格式转盘 · PyInstaller 打包配置。

    python build_desktop.py        # 推荐：会先生成图标再打包
    python -m PyInstaller dialfile.spec --noconfirm

产物：dist/DialFile/DialFile.exe（onedir，绿色目录，直接双击运行）
"""

from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).resolve()

hiddenimports = []
hiddenimports += collect_submodules("filee")
hiddenimports += collect_submodules("webview")
hiddenimports += [
    "pystray", "clr", "pythonnet", "clr_loader",
    "python_multipart", "multipart", "fastapi", "starlette",
]

datas = [(str(ROOT / "filee" / "web"), "filee/web")]
datas += [(str(ROOT / "filee" / "about.json"), "filee")]  # 关于页文案与版本号
datas += collect_data_files("webview")
datas += collect_data_files("pythonnet")
datas += collect_data_files("clr_loader")

# 随程序打包的外部工具（FFmpeg / FFprobe 等），没有就跳过
_BIN = ROOT / "filee" / "bin"
if _BIN.is_dir():
    datas += [(str(_BIN), "filee/bin")]

a = Analysis(
    [str(ROOT / "dialfile.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "pytest", "IPython"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="DialFile",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon=str(ROOT / "assets" / "dialfile.ico"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="DialFile",
)
