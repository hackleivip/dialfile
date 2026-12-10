"""转换引擎集合。import 本包会把所有转换器边注册进 registry。"""

from __future__ import annotations

import importlib

MODULES = [
    "image",
    "vector",
    "pdf",
    "document",
    "spreadsheet",
    "presentation",
    "text",
    "ebook",
    "media",
    "subtitle",
    "archive",
    "font",
    "data",
    "model3d",
    "geo",
    "cad",
    "palette",
]

_loaded = False


def load_all() -> None:
    global _loaded
    if _loaded:
        return
    for name in MODULES:
        try:
            importlib.import_module(f"{__name__}.{name}")
        except Exception as exc:  # noqa: BLE001
            # 单个引擎加载失败不影响其它引擎
            print(f"[filee] 引擎 {name} 加载失败: {type(exc).__name__}: {exc}")
    _loaded = True
