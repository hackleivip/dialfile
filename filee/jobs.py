"""任务队列：并发执行转换链路，支持进度、取消、临时目录清理。

对应 Filee 架构里的 JobQueue + ConversionService。
"""

from __future__ import annotations

import os
import shutil
import threading
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from .registry import Edge, registry

# 各类引擎的并发上限（ffmpeg / LibreOffice 很吃 CPU，限制一下）
ENGINE_CONCURRENCY = {
    "ffmpeg": 2,
    "libreoffice": 1,
    "ghostscript": 2,
    "pandoc": 2,
}

WORK_ROOT = Path(os.environ.get("FILEE_WORK", "")) if os.environ.get("FILEE_WORK") \
    else Path(__import__("tempfile").gettempdir()) / "Filee"


class Cancelled(Exception):
    pass


@dataclass
class FileTask:
    id: str
    src: Path
    src_name: str
    src_format: str
    dst_format: str
    opts: dict = field(default_factory=dict)
    status: str = "pending"       # pending | running | done | error | cancelled
    progress: float = 0.0
    message: str = ""
    output: Optional[Path] = None
    output_name: str = ""
    size_in: int = 0
    size_out: int = 0
    route: list[str] = field(default_factory=list)
    started_at: float = 0.0
    finished_at: float = 0.0
    preview: str = ""             # 缩略图 data URL

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "src_name": self.src_name,
            "src_format": self.src_format,
            "dst_format": self.dst_format,
            "status": self.status,
            "progress": round(self.progress, 4),
            "message": self.message,
            "output_name": self.output_name,
            "size_in": self.size_in,
            "size_out": self.size_out,
            "route": self.route,
            "elapsed": round(self.finished_at - self.started_at, 2)
            if self.finished_at else 0.0,
            "preview": self.preview,
            "download": f"/api/download/{self.id}" if self.status == "done" else "",
            # 桌面版直接用本地路径打开结果，不走下载
            "path": str(self.output) if self.output else "",
        }


@dataclass
class Job:
    id: str
    files: list[FileTask] = field(default_factory=list)
    status: str = "pending"
    created_at: float = field(default_factory=time.time)
    out_dir: Optional[Path] = None
    cancel_requested: bool = False
    error: str = ""

    def to_dict(self) -> dict:
        done = sum(1 for f in self.files if f.status in ("done", "error", "cancelled"))
        total = len(self.files)
        prog = sum(f.progress for f in self.files) / total if total else 0.0
        return {
            "id": self.id,
            "status": self.status,
            "total": total,
            "finished": done,
            "progress": round(prog, 4),
            "files": [f.to_dict() for f in self.files],
            "error": self.error,
            "out_dir": str(self.out_dir) if self.out_dir else "",
            "zip": f"/api/download-zip/{self.id}" if self.status == "done" else "",
        }


class EngineGate:
    """按引擎限流。"""

    def __init__(self) -> None:
        self._locks: dict[str, threading.Semaphore] = {}
        self._guard = threading.Lock()

    def get(self, engine: str) -> threading.Semaphore:
        with self._guard:
            if engine not in self._locks:
                n = ENGINE_CONCURRENCY.get(engine, 4)
                self._locks[engine] = threading.Semaphore(n)
            return self._locks[engine]


_gate = EngineGate()


class JobRunner:
    def __init__(self, max_workers: int = 4) -> None:
        self._jobs: dict[str, Job] = {}
        self._tasks: dict[str, FileTask] = {}
        self._lock = threading.RLock()
        self._pool = ThreadPoolExecutor(max_workers=max_workers,
                                        thread_name_prefix="filee")

    # ---------------- 提交 ----------------

    def submit(self, files: list[FileTask], out_dir: Optional[Path] = None) -> Job:
        job = Job(id=uuid.uuid4().hex[:12], files=files, out_dir=out_dir)
        with self._lock:
            self._jobs[job.id] = job
            for f in files:
                self._tasks[f.id] = f
        job.status = "running"
        for f in files:
            self._pool.submit(self._run_file, job, f)
        return job

    def get_job(self, job_id: str) -> Optional[Job]:
        with self._lock:
            return self._jobs.get(job_id)

    def get_task(self, task_id: str) -> Optional[FileTask]:
        with self._lock:
            return self._tasks.get(task_id)

    def recent(self, limit: int = 30) -> list[FileTask]:
        with self._lock:
            items = [t for t in self._tasks.values() if t.status == "done"]
        items.sort(key=lambda t: t.finished_at, reverse=True)
        return items[:limit]

    def cancel(self, job_id: str) -> bool:
        job = self.get_job(job_id)
        if not job:
            return False
        job.cancel_requested = True
        for f in job.files:
            if f.status in ("pending", "running"):
                f.status = "cancelled"
                f.message = "已取消"
        return True

    # ---------------- 执行 ----------------

    def _run_file(self, job: Job, task: FileTask) -> None:
        if job.cancel_requested or task.status == "cancelled":
            task.status = "cancelled"
            return
        task.status = "running"
        task.started_at = time.time()
        task.progress = 0.02
        work = WORK_ROOT / job.id / task.id
        try:
            work.mkdir(parents=True, exist_ok=True)
            task.size_in = task.src.stat().st_size

            edges = registry.plan(task.src_format, task.dst_format)
            if edges is None:
                raise RuntimeError(
                    f"没有找到 {task.src_format} → {task.dst_format} 的转换路线")
            task.route = [f"{e.src}→{e.dst}({e.engine})" for e in edges]

            out_dir = job.out_dir or task.src.parent
            out_dir.mkdir(parents=True, exist_ok=True)
            final = _unique_path(out_dir, task.src.stem, task.dst_format)
            task.output_name = final.name

            cur = task.src
            total = len(edges)
            for i, edge in enumerate(edges):
                if job.cancel_requested:
                    raise Cancelled()
                nxt = final if i == total - 1 else (work / f"step{i}.{edge.dst}")
                opts = dict(task.opts)
                gate = _gate.get(edge.engine)
                with gate:
                    edge.fn(cur, nxt, opts)
                if not nxt.exists():
                    raise RuntimeError(f"{edge.engine} 没有产出文件")
                cur = nxt
                task.progress = (i + 1) / total * 0.95

            task.output = final
            task.size_out = final.stat().st_size
            task.progress = 1.0
            task.status = "done"
            task.preview = _make_preview(final)
        except Cancelled:
            task.status = "cancelled"
            task.message = "已取消"
            _cleanup(final_of(task), work)
        except Exception as exc:  # noqa: BLE001
            task.status = "error"
            task.message = f"{type(exc).__name__}: {exc}"
            _cleanup(final_of(task), work)
        finally:
            task.finished_at = time.time()
            shutil.rmtree(work, ignore_errors=True)
            self._maybe_finish(job)

    def _maybe_finish(self, job: Job) -> None:
        if all(f.status in ("done", "error", "cancelled") for f in job.files):
            job.status = "done" if any(f.status == "done" for f in job.files) else "error"
            shutil.rmtree(WORK_ROOT / job.id, ignore_errors=True)


def final_of(task: FileTask) -> Optional[Path]:
    return task.output


def _cleanup(output: Optional[Path], work: Path) -> None:
    """失败或取消时删除自己写出的半成品（只删本任务独占的路径）。"""
    try:
        if output and output.exists():
            output.unlink()
    except OSError:
        pass
    shutil.rmtree(work, ignore_errors=True)


def _unique_path(folder: Path, stem: str, ext: str) -> Path:
    """不覆盖源文件：重名时加 (1)(2)…。"""
    ext = ext.lower().lstrip(".")
    cand = folder / f"{stem}.{ext}"
    if not cand.exists():
        return cand
    i = 1
    while True:
        cand = folder / f"{stem} ({i}).{ext}"
        if not cand.exists():
            return cand
        i += 1


def _make_preview(path: Path) -> str:
    """给结果生成一个小缩略图（data URL），仅用于前端列表。"""
    try:
        from PIL import Image
        if path.stat().st_size > 64 * 1024 * 1024:
            return ""
        with Image.open(path) as im:
            im.draft("RGB", (160, 160))
            im = im.convert("RGB")
            im.thumbnail((96, 96))
            import base64
            import io
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=70)
            return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
    except Exception:  # noqa: BLE001
        return ""


runner = JobRunner()
