"""把 FastAPI(ASGI) 应用适配成 WSGI，用标准库 http.server 承载。

Windows 沙箱里 uvicorn 的 asyncio Proactor 事件循环 accept 会失败，
标准库的线程池服务器没有这个问题。
"""

from __future__ import annotations

import asyncio
import io
import threading
from typing import Callable, Iterable


class AsgiToWsgi:
    def __init__(self, app) -> None:
        self.app = app
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._loop.run_forever,
                                        daemon=True)
        self._thread.start()

    def __call__(self, environ, start_response) -> Iterable[bytes]:
        method = environ.get("REQUEST_METHOD", "GET")
        path = environ.get("PATH_INFO", "/")
        query = environ.get("QUERY_STRING", "")
        raw_path = path + (f"?{query}" if query else "")

        headers: list[tuple[str, str]] = []
        for k, v in environ.items():
            if k.startswith("HTTP_"):
                headers.append((k[5:].lower().replace("_", "-"), v))
        if environ.get("CONTENT_TYPE"):
            headers.append(("content-type", environ["CONTENT_TYPE"]))
        if environ.get("CONTENT_LENGTH"):
            headers.append(("content-length", environ["CONTENT_LENGTH"]))

        try:
            length = int(environ.get("CONTENT_LENGTH") or 0)
        except ValueError:
            length = 0
        body = environ["wsgi.input"].read(length) if length else b""

        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": method,
            "path": path,
            "raw_path": path.encode("utf-8"),
            "query_string": query.encode("utf-8"),
            "root_path": environ.get("SCRIPT_NAME", ""),
            "scheme": environ.get("wsgi.url_scheme", "http"),
            "server": (environ.get("SERVER_NAME", "127.0.0.1"),
                       int(environ.get("SERVER_PORT", "80"))),
            "client": (environ.get("REMOTE_ADDR", "127.0.0.1"),
                       int(environ.get("REMOTE_PORT", "0") or 0)),
            "headers": [(k.encode("latin-1"), v.encode("latin-1"))
                        for k, v in headers],
        }

        result: dict = {"status": None, "headers": [], "body": bytearray()}
        done = threading.Event()
        state = {"body_sent": False, "finished": False}

        async def receive():
            if not state["body_sent"]:
                state["body_sent"] = True
                return {"type": "http.request", "body": body, "more_body": False}
            # 之后只能等断开：ASGI 应用（FileResponse / StreamingResponse）
            # 会起一个后台任务监听 http.disconnect，这里不能立刻返回
            # http.request，否则会被当成"客户端还在传数据"而死循环。
            while not state["finished"]:
                await asyncio.sleep(0.05)
            return {"type": "http.disconnect"}

        async def send(message):
            if message["type"] == "http.response.start":
                result["status"] = message["status"]
                result["headers"] = message.get("headers", [])
            elif message["type"] == "http.response.body":
                result["body"].extend(message.get("body", b""))
                if not message.get("more_body"):
                    done.set()
            elif message["type"] == "http.response.debug":
                pass

        async def run():
            try:
                await self.app(scope, receive, send)
            except Exception as exc:  # noqa: BLE001
                result["error"] = exc
            finally:
                # 无论应用是否发完 body，都要放行等待线程
                done.set()

        asyncio.run_coroutine_threadsafe(run(), self._loop)
        done.wait(timeout=3600)
        state["finished"] = True

        if result["status"] is None:
            err = result.get("error")
            if err is not None:
                import traceback
                traceback.print_exception(type(err), err, err.__traceback__)
            start_response("500 Internal Server Error",
                           [("content-type", "text/plain")])
            return [b"internal error"]

        status = result["status"]
        reason = _REASONS.get(status, "OK")
        out_headers = [(k.decode("latin-1"), v.decode("latin-1"))
                       for k, v in result["headers"]]
        # WSGI 要求必须有 Content-Length
        if not any(h[0].lower() == "content-length" for h in out_headers):
            out_headers.append(("content-length", str(len(result["body"]))))
        start_response(f"{status} {reason}", out_headers)
        return [bytes(result["body"])]


_REASONS = {
    200: "OK", 201: "Created", 204: "No Content", 206: "Partial Content",
    301: "Moved Permanently", 302: "Found", 304: "Not Modified",
    400: "Bad Request", 401: "Unauthorized", 403: "Forbidden",
    404: "Not Found", 405: "Method Not Allowed", 413: "Payload Too Large",
    415: "Unsupported Media Type", 422: "Unprocessable Entity",
    500: "Internal Server Error", 501: "Not Implemented",
    503: "Service Unavailable",
}
