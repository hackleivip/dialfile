"""标准库线程池 HTTP 服务。

Windows 沙箱 / 管理员会话下 uvicorn 的 asyncio Proactor 事件循环不可用，
所以统一用 wsgiref 的线程池服务器，并把 ASGI 应用适配成 WSGI。
Web 版（run.py）和桌面版（filee.desktop.app）共用这一份。
"""

from __future__ import annotations

import socket
import threading
from socketserver import ThreadingMixIn
from typing import Any
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server


def free_port(start: int = 8765, host: str = "127.0.0.1") -> int:
    """从 start 起找一个没被占用的端口。"""
    for p in range(start, start + 80):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex((host, p)) != 0:
                return p
    return start


class QuietHandler(WSGIRequestHandler):
    def log_message(self, fmt: str, *a: Any) -> None:  # noqa: A002
        pass

    # 转换产物可能很大，不要用反向 DNS 去查主机名
    def address_string(self) -> str:
        return self.client_address[0]


class ThreadingWSGIServer(ThreadingMixIn, WSGIServer):
    daemon_threads = True
    allow_reuse_address = True


def build_server(app: Any, host: str = "127.0.0.1", port: int = 8765):
    from .wsgi import AsgiToWsgi
    return make_server(host, port, AsgiToWsgi(app),
                       server_class=ThreadingWSGIServer,
                       handler_class=QuietHandler)


def serve_background(app: Any, host: str = "127.0.0.1",
                     port: int = 8765) -> tuple[Any, threading.Thread]:
    """在守护线程里跑服务，返回 (httpd, thread)。"""
    httpd = build_server(app, host, port)
    thread = threading.Thread(target=httpd.serve_forever,
                              name="dialfile-http", daemon=True)
    thread.start()
    return httpd, thread
