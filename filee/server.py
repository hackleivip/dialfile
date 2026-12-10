"""FastAPI 服务：只监听本机回环地址，所有转换在本地完成。"""

from __future__ import annotations

import io
import json
import os
import re
import secrets
import shutil
import urllib.request
import uuid
import zipfile
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import env
from .jobs import WORK_ROOT, FileTask, runner
from .registry import (CATEGORY_LABELS, CATEGORY_ORDER, Edge, Option,
                       category_of, registry)

HERE = Path(__file__).parent
WEB = HERE / "web"
UPLOAD = WORK_ROOT / "uploads"

app = FastAPI(title="格式转盘", docs_url=None, redoc_url=None)

# 桌面模式令牌：只有本进程里的桌面外壳知道它，
# 用来保护"按本地路径直接转换"这类不需要上传的接口。
DESKTOP_TOKEN = os.environ.get("DIALFILE_TOKEN", "")


def enable_desktop(token: str) -> None:
    """由桌面外壳在启动时调用，打开按路径转换的接口。"""
    global DESKTOP_TOKEN
    DESKTOP_TOKEN = token


_HANDOFF = None


def set_handoff(fn) -> None:
    """注册"把文件交给已经打开的窗口"的回调（单实例接力用）。"""
    global _HANDOFF
    _HANDOFF = fn


def _require_desktop(request: Request) -> None:
    if not DESKTOP_TOKEN:
        raise HTTPException(403, "桌面模式未启用")
    got = request.headers.get("X-Dial-Token", "")
    if not secrets.compare_digest(got, DESKTOP_TOKEN):
        raise HTTPException(403, "令牌无效")


# --------------------------------------------------------------------------
# 引擎加载（放这里，保证注册表在首个请求前填满）
# --------------------------------------------------------------------------

_LOADED = False


def load_engines() -> None:
    global _LOADED
    if _LOADED:
        return
    from .engines import load_all
    load_all()
    _LOADED = True


@app.on_event("startup")
def _startup() -> None:
    load_engines()
    UPLOAD.mkdir(parents=True, exist_ok=True)


# --------------------------------------------------------------------------
# 元信息
# --------------------------------------------------------------------------

@app.get("/api/info")
def api_info() -> dict:
    load_engines()
    fmts = registry.formats()
    by_cat: dict[str, list[str]] = {}
    for f in sorted(fmts):
        by_cat.setdefault(category_of(f), []).append(f)
    return {
        "formats": len(fmts),
        "edges": registry.edge_count(),
        "engines": env.status(),
        "categories": [
            {"key": c, "label": CATEGORY_LABELS.get(c, c), "formats": by_cat.get(c, [])}
            for c in CATEGORY_ORDER if by_cat.get(c)
        ],
    }


@app.get("/api/targets")
def api_targets(fmt: str) -> dict:
    load_engines()
    fmt = fmt.lower().lstrip(".")
    targets = registry.targets_for(fmt)
    by_cat: dict[str, list[str]] = {}
    for t in sorted(targets):
        by_cat.setdefault(category_of(t), []).append(t)
    groups = [
        {"key": c, "label": CATEGORY_LABELS.get(c, c), "formats": by_cat[c]}
        for c in CATEGORY_ORDER if by_cat.get(c)
    ]
    return {"source": fmt, "category": category_of(fmt),
            "targets": sorted(targets), "groups": groups}


@app.get("/api/route")
def api_route(src: str, dst: str) -> dict:
    load_engines()
    edges = registry.plan(src.lower(), dst.lower())
    if edges is None:
        return {"ok": False, "route": []}
    return {"ok": True, "route": [
        {"src": e.src, "dst": e.dst, "engine": e.engine, "label": e.label}
        for e in edges
    ]}


@app.get("/api/options")
def api_options(src: str, dst: str) -> dict:
    """返回这条路线上所有边暴露的参数。"""
    load_engines()
    edges = registry.plan(src.lower(), dst.lower())
    if edges is None:
        return {"options": []}
    seen: dict[str, dict] = {}
    for e in edges:
        for o in e.options:
            seen.setdefault(o.key, o.to_dict())
    return {"options": list(seen.values()), "route": [
        {"src": e.src, "dst": e.dst, "engine": e.engine} for e in edges]}


@app.get("/api/engines")
def api_engines(refresh: bool = False) -> dict:
    return {"engines": env.refresh() if refresh else env.status()}


# --------------------------------------------------------------------------
# 关于 / 检查更新
# --------------------------------------------------------------------------

def about_data() -> dict:
    """关于页的内容都放在 filee/about.json 里，改文案不用动代码。"""
    try:
        return json.loads((HERE / "about.json").read_text("utf-8"))
    except Exception:  # noqa: BLE001
        return {"name": "格式转盘", "version": "0", "intro": [], "disclaimer": []}


def _ver_tuple(v: str) -> tuple:
    nums = re.findall(r"\d+", str(v or ""))
    return tuple(int(x) for x in nums[:4]) or (0,)


@app.get("/api/about")
def api_about() -> dict:
    return about_data()


@app.get("/api/update-check")
def api_update_check() -> dict:
    """向 GitHub 询问最新版本号。整个应用只有这里会访问外网。"""
    cfg = about_data()
    cur = str(cfg.get("version") or "0")
    repo = str((cfg.get("update") or {}).get("repo") or "").strip().strip("/")
    if not repo:
        return {"configured": False, "current": cur,
                "message": "尚未配置更新源（在 filee/about.json 的 update.repo 填仓库名）"}
    url = f"https://api.github.com/repos/{repo}/releases/latest"
    try:
        req = urllib.request.Request(url, headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "DialFile-UpdateCheck",
        })
        with urllib.request.urlopen(req, timeout=8) as r:  # noqa: S310
            data = json.loads(r.read().decode("utf-8", "ignore"))
    except Exception as exc:  # noqa: BLE001
        return {"configured": True, "ok": False, "current": cur,
                "message": f"检查失败：{exc}"}
    latest = str(data.get("tag_name") or data.get("name") or "").strip()
    if not latest:
        return {"configured": True, "ok": False, "current": cur,
                "message": "没有找到已发布的版本"}
    return {
        "configured": True,
        "ok": True,
        "current": cur,
        "latest": latest,
        "has_update": _ver_tuple(latest) > _ver_tuple(cur),
        "url": data.get("html_url") or f"https://github.com/{repo}/releases",
        "notes": str(data.get("body") or "")[:800],
        "published_at": str(data.get("published_at") or "")[:10],
    }


# --------------------------------------------------------------------------
# 转换
# --------------------------------------------------------------------------

@app.post("/api/convert")
async def api_convert(
    files: list[UploadFile] = File(...),
    target: str = Form(...),
    options: str = Form("{}"),
    out_dir: str = Form(""),
) -> dict:
    load_engines()
    import json
    try:
        opts = json.loads(options or "{}")
    except json.JSONDecodeError:
        opts = {}

    target = target.lower().lstrip(".")
    UPLOAD.mkdir(parents=True, exist_ok=True)
    batch = UPLOAD / uuid.uuid4().hex[:12]
    batch.mkdir(parents=True, exist_ok=True)

    tasks: list[FileTask] = []
    for up in files:
        name = Path(up.filename or "file").name
        ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
        if not ext:
            raise HTTPException(400, f"无法识别扩展名：{name}")
        if registry.plan(ext, target) is None:
            raise HTTPException(400, f"不支持 {ext} → {target}")
        dest = batch / name
        with dest.open("wb") as fh:
            shutil.copyfileobj(up.file, fh)
        tasks.append(FileTask(
            id=uuid.uuid4().hex[:12], src=dest, src_name=name, src_format=ext,
            dst_format=target, opts=opts,
        ))

    out = Path(out_dir).expanduser() if out_dir.strip() else None
    job = runner.submit(tasks, out)
    return job.to_dict()


class DesktopConvert(BaseModel):
    paths: list[str]
    target: str
    options: dict = {}
    out_dir: str = ""


@app.post("/api/desktop/convert")
def api_desktop_convert(body: DesktopConvert, request: Request) -> dict:
    """桌面版：直接按本地路径转换，不经过上传。

    这样拖进来的大视频不用先复制一份，输出默认写在源文件旁边。
    """
    _require_desktop(request)
    load_engines()

    target = body.target.lower().lstrip(".")
    if not body.paths:
        raise HTTPException(400, "没有文件")

    tasks: list[FileTask] = []
    for raw in body.paths:
        src = Path(raw)
        if not src.is_file():
            raise HTTPException(400, f"文件不存在：{src.name}")
        ext = src.suffix.lower().lstrip(".")
        if not ext:
            raise HTTPException(400, f"无法识别扩展名：{src.name}")
        if registry.plan(ext, target) is None:
            raise HTTPException(400, f"不支持 {ext} → {target}")
        tasks.append(FileTask(
            id=uuid.uuid4().hex[:12], src=src, src_name=src.name,
            src_format=ext, dst_format=target, opts=dict(body.options),
        ))

    out = Path(body.out_dir).expanduser() if body.out_dir.strip() else None
    if out is not None:
        out.mkdir(parents=True, exist_ok=True)
    return runner.submit(tasks, out).to_dict()


class Handoff(BaseModel):
    paths: list[str]


@app.post("/api/desktop/handoff")
def api_desktop_handoff(body: Handoff, request: Request) -> dict:
    """单实例接力：把文件交给已经打开的窗口。"""
    _require_desktop(request)
    if _HANDOFF is None:
        raise HTTPException(403, "没有可接收的窗口")
    files = [p for p in body.paths if Path(p).is_file()]
    if not files:
        raise HTTPException(400, "没有可用文件")
    _HANDOFF(files)
    return {"ok": True, "count": len(files)}


@app.get("/api/job/{job_id}")
def api_job(job_id: str) -> dict:
    job = runner.get_job(job_id)
    if not job:
        raise HTTPException(404, "任务不存在")
    return job.to_dict()


@app.post("/api/job/{job_id}/cancel")
def api_cancel(job_id: str) -> dict:
    if not runner.cancel(job_id):
        raise HTTPException(404, "任务不存在")
    return {"ok": True}


@app.get("/api/recent")
def api_recent() -> dict:
    return {"files": [t.to_dict() for t in runner.recent()]}


@app.get("/api/download/{task_id}")
def api_download(task_id: str) -> FileResponse:
    task = runner.get_task(task_id)
    if not task or task.status != "done" or not task.output or not task.output.exists():
        raise HTTPException(404, "文件不存在")
    return FileResponse(task.output, filename=task.output_name,
                        media_type="application/octet-stream")


@app.get("/api/download-zip/{job_id}")
def api_download_zip(job_id: str) -> StreamingResponse:
    job = runner.get_job(job_id)
    if not job:
        raise HTTPException(404, "任务不存在")
    buf = io.BytesIO()
    used: set[str] = set()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in job.files:
            if f.status != "done" or not f.output or not f.output.exists():
                continue
            name = f.output_name
            i = 1
            while name in used:
                name = f"{Path(f.output_name).stem} ({i}){Path(f.output_name).suffix}"
                i += 1
            used.add(name)
            zf.write(f.output, name)
    buf.seek(0)
    return StreamingResponse(
        buf, media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="filee-{job_id}.zip"'})


# --------------------------------------------------------------------------
# 静态前端
# --------------------------------------------------------------------------

_STATIC = WEB / "static"
_DIAL = WEB / "dial"

_MEDIA = {
    ".js": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".woff2": "font/woff2",
}


def _serve(root: Path, path: str) -> FileResponse:
    target = (root / path).resolve()
    if not str(target).startswith(str(root.resolve())) or not target.is_file():
        raise HTTPException(404, "文件不存在")
    return FileResponse(target,
                        media_type=_MEDIA.get(target.suffix.lower(),
                                              "application/octet-stream"))


@app.get("/static/{path:path}")
def static_file(path: str) -> FileResponse:
    return _serve(_STATIC, path)


@app.get("/")
def index() -> FileResponse:
    return FileResponse(WEB / "index.html", media_type="text/html; charset=utf-8")


# --------------------------------------------------------------------------
# 桌面版界面（转盘）
# --------------------------------------------------------------------------

@app.get("/dial")
@app.get("/dial/")
def dial_index() -> FileResponse:
    return FileResponse(_DIAL / "index.html", media_type="text/html; charset=utf-8")


@app.get("/dial/static/{path:path}")
def dial_static(path: str) -> FileResponse:
    return _serve(_DIAL / "static", path)
