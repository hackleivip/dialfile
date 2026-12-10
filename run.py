"""启动本地 Web 服务（浏览器版）。

    python run.py            # 监听 127.0.0.1:8765
    python run.py --port 9000
    python run.py --no-browser

桌面版（带窗口、托盘、转盘界面）见 dialfile.py。
"""

from __future__ import annotations

import argparse
import sys
import threading
import webbrowser
from pathlib import Path

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))


def main() -> None:
    ap = argparse.ArgumentParser(description="格式转盘 Web —— 本地离线文件转换")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()

    from filee.httpd import build_server, free_port
    from filee.registry import registry
    from filee.server import app, load_engines

    load_engines()
    port = free_port(args.port, args.host)
    url = f"http://{args.host}:{port}"

    print("\n  格式转盘 Web 已启动")
    print(f"  地址：{url}")
    print(f"  格式：{len(registry.formats())} 种 · "
          f"转换路线：{registry.edge_count():,} 条")
    print("  按 Ctrl+C 停止\n", flush=True)

    if not args.no_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()

    # Windows 沙箱下 asyncio Proactor 的 accept 有兼容问题，
    # 所以用标准库的线程池 HTTP 服务器（同时把 ASGI 适配成 WSGI）。
    httpd = build_server(app, args.host, port)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n  已停止")
        httpd.server_close()


if __name__ == "__main__":
    main()
