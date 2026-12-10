"""格式转盘 · 桌面版（pywebview + WebView2）。

    python dialfile.py                # 启动
    python dialfile.py a.png b.mp4    # 带着文件启动
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))

from filee.desktop.app import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
