"""格式转盘 · 桌面外壳。

用 pywebview + WebView2 把本机服务包成一个真正的桌面程序：
无边框窗口、自绘标题栏、托盘图标、全局热键、原生文件对话框、单实例接力。

    python dialfile.py                # 启动
    python dialfile.py a.png b.mp4    # 带着文件启动（"打开方式" / 拖到 exe 上）
"""

from __future__ import annotations

import ctypes
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser
import zipfile
from ctypes import wintypes
from pathlib import Path

APP_NAME = "格式转盘"
APP_ID = "DialFile"


def _version() -> str:
    """版本号写在 filee/about.json 里，界面和安装包都读这一份。"""
    try:
        data = json.loads((Path(__file__).resolve().parent.parent
                           / "about.json").read_text("utf-8"))
        return str(data.get("version") or "0")
    except Exception:  # noqa: BLE001
        return "0"


VERSION = _version()

# WebView2 的渲染进程沙箱在管理员会话下起不来（表现为窗口白屏），
# 所以默认关掉它。界面只加载本机回环地址，且 CSP 禁止外部资源。
os.environ.setdefault("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS", "--no-sandbox")

import webview  # noqa: E402

WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
WM_NCLBUTTONDOWN = 0x00A1
HTCAPTION = 2
MODS = {"ctrl": 0x0002, "alt": 0x0001, "shift": 0x0004, "win": 0x0008}
ERROR_ALREADY_EXISTS = 183

DEFAULTS = {
    "out_mode": "source",      # source | custom
    "out_dir": "",
    "theme": "dark",           # dark | light | auto
    "on_top": False,
    "close_to_tray": True,
    "hotkey": "Ctrl+Alt+D",
    "auto_update_check": True,  # 启动时自动看一眼有没有新版本
}


def log(msg: str) -> None:
    """打包成窗口程序后没有控制台，别让 print 抛异常。"""
    try:
        if sys.stdout:
            print(msg, flush=True)
    except Exception:  # noqa: BLE001
        pass


# --------------------------------------------------------------------------
# 设置
# --------------------------------------------------------------------------

def config_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home() / ".config")
    d = Path(base) / APP_ID
    d.mkdir(parents=True, exist_ok=True)
    return d


def load_settings() -> dict:
    s = dict(DEFAULTS)
    try:
        s.update(json.loads((config_dir() / "settings.json").read_text("utf-8")))
    except Exception:  # noqa: BLE001
        pass
    return s


def save_settings(s: dict) -> dict:
    data = {k: s.get(k, v) for k, v in DEFAULTS.items()}
    try:
        (config_dir() / "settings.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=2), "utf-8")
    except Exception as exc:  # noqa: BLE001
        log(f"写设置失败：{exc}")
    return data


def default_out_dir() -> Path:
    """上传模式（拖放进来拿不到路径）时的落盘目录。"""
    d = Path.home() / "Desktop" / "格式转盘输出"
    try:
        d.mkdir(parents=True, exist_ok=True)
    except Exception:  # noqa: BLE001
        d = Path.home() / "Downloads"
        d.mkdir(parents=True, exist_ok=True)
    return d


# --------------------------------------------------------------------------
# 全局热键
# --------------------------------------------------------------------------

def _vk(name: str) -> int | None:
    if len(name) == 1 and name.isalnum():
        return ord(name.upper())
    table = {"space": 0x20, "tab": 0x09, "esc": 0x1B, "enter": 0x0D,
             "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28}
    if name in table:
        return table[name]
    if name.startswith("f") and name[1:].isdigit():
        n = int(name[1:])
        if 1 <= n <= 12:
            return 0x6F + n
    return None


def parse_hotkey(combo: str) -> tuple[int, int] | None:
    mods, vk = 0, None
    for part in (p.strip().lower() for p in combo.split("+")):
        if not part:
            continue
        if part in MODS:
            mods |= MODS[part]
        else:
            vk = _vk(part)
    if not mods or vk is None:
        return None
    return mods, vk


class HotkeyThread(threading.Thread):
    """在自己线程的消息循环里注册全局热键。"""

    def __init__(self, mods: int, vk: int, callback) -> None:
        super().__init__(name="dialfile-hotkey", daemon=True)
        self.mods, self.vk, self.callback = mods, vk, callback
        self.ready = threading.Event()
        self.ok = False
        self.tid = 0

    def run(self) -> None:
        user32 = ctypes.windll.user32
        msg = wintypes.MSG()
        user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)  # 建消息队列
        self.tid = threading.get_native_id()
        self.ok = bool(user32.RegisterHotKey(None, 1, self.mods, self.vk))
        self.ready.set()
        if not self.ok:
            return
        while True:
            if user32.GetMessageW(ctypes.byref(msg), None, 0, 0) <= 0:
                break
            if msg.message == WM_HOTKEY:
                try:
                    self.callback()
                except Exception as exc:  # noqa: BLE001
                    log(f"热键回调出错：{exc}")
        user32.UnregisterHotKey(None, 1)

    def stop(self) -> None:
        if self.tid:
            ctypes.windll.user32.PostThreadMessageW(self.tid, WM_QUIT, 0, 0)


# --------------------------------------------------------------------------
# 外壳
# --------------------------------------------------------------------------

class Shell:
    def __init__(self, files: list[str]) -> None:
        self.settings = load_settings()
        self.token = secrets.token_urlsafe(24)
        self.initial_files = [str(Path(p).resolve()) for p in files
                              if Path(p).is_file()]
        self.window = None
        self.httpd = None
        self.port = 0
        self.hotkey: HotkeyThread | None = None
        self.tray = None
        self._quitting = False
        self._lock = threading.RLock()

    # ---------------- 后端 ----------------

    def start_backend(self) -> None:
        from ..httpd import free_port, serve_background
        from ..server import app, enable_desktop, load_engines, set_handoff

        load_engines()
        enable_desktop(self.token)
        set_handoff(self._handoff)
        self.port = free_port(8765)
        self.httpd, _ = serve_background(app, "127.0.0.1", self.port)

        # 等端口真的能连上，再去建窗口
        for _ in range(100):
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                if s.connect_ex(("127.0.0.1", self.port)) == 0:
                    break
            time.sleep(0.05)

        (config_dir() / "instance.json").write_text(json.dumps({
            "port": self.port, "token": self.token, "pid": os.getpid(),
        }), "utf-8")

    # ---------------- 窗口 ----------------

    def hwnd(self) -> int:
        try:
            from webview.platforms import winforms
            inst = winforms.BrowserView.instances.get(self.window.uid)
            if inst is not None:
                return int(inst.Handle.ToInt64())
        except Exception:  # noqa: BLE001
            pass
        try:
            return int(ctypes.windll.user32.FindWindowW(None, APP_NAME) or 0)
        except Exception:  # noqa: BLE001
            return 0

    def is_maximized(self) -> bool:
        try:
            from webview.platforms import winforms
            inst = winforms.BrowserView.instances.get(self.window.uid)
            if inst is not None:
                return "maximized" in str(inst.WindowState).lower()
        except Exception:  # noqa: BLE001
            pass
        return False

    def show(self) -> None:
        if not self.window:
            return
        try:
            self.window.show()
            self.window.restore()
            h = self.hwnd()
            if h:
                ctypes.windll.user32.SetForegroundWindow(h)
        except Exception as exc:  # noqa: BLE001
            log(f"显示窗口失败：{exc}")

    def hide(self) -> None:
        try:
            self.window.hide()
        except Exception as exc:  # noqa: BLE001
            log(f"隐藏窗口失败：{exc}")

    def toggle(self) -> None:
        try:
            visible = bool(self.window.width and self.window.height)
        except Exception:  # noqa: BLE001
            visible = True
        if visible:
            self.hide()
        else:
            self.show()

    def _on_closing(self) -> bool:
        """返回 False 表示取消关闭（改成缩到托盘）。"""
        if self._quitting:
            return True
        if self.settings.get("close_to_tray", True):
            threading.Timer(0.05, self.hide).start()
            return False
        return True

    def quit(self) -> None:
        if self._quitting:
            return
        self._quitting = True
        if self.hotkey:
            self.hotkey.stop()
        if self.tray:
            try:
                self.tray.stop()
            except Exception:  # noqa: BLE001
                pass
        try:
            (config_dir() / "instance.json").unlink()
        except Exception:  # noqa: BLE001
            pass
        try:
            if self.window:
                self.window.destroy()
        except Exception:  # noqa: BLE001
            pass
        threading.Timer(0.8, lambda: os._exit(0)).start()

    # ---------------- 托盘 / 热键 ----------------

    def start_tray(self) -> None:
        try:
            import pystray
            from PIL import Image, ImageDraw

            img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
            d = ImageDraw.Draw(img)
            d.ellipse((5, 5, 59, 59), outline=(109, 94, 252, 255), width=9)
            d.ellipse((23, 23, 41, 41), fill=(34, 211, 238, 255))
            menu = pystray.Menu(
                pystray.MenuItem("显示窗口", lambda *_: self.show(), default=True),
                pystray.MenuItem("退出", lambda *_: self.quit()),
            )
            self.tray = pystray.Icon(APP_ID, img, APP_NAME, menu)
            threading.Thread(target=self.tray.run, daemon=True).start()
        except Exception as exc:  # noqa: BLE001
            log(f"托盘不可用：{exc}")

    def set_hotkey(self, combo: str) -> bool:
        parsed = parse_hotkey(combo or "")
        if self.hotkey:
            self.hotkey.stop()
            self.hotkey = None
        if not parsed:
            return False
        hk = HotkeyThread(parsed[0], parsed[1], self.toggle)
        hk.start()
        hk.ready.wait(3)
        self.hotkey = hk if hk.ok else None
        if not hk.ok:
            hk.stop()
        return hk.ok

    # ---------------- 单实例接力 ----------------

    def _handoff(self, paths: list[str]) -> None:
        """另一个实例把文件交过来：唤出窗口并塞进列表。"""
        self.show()
        if not self.window:
            return
        js = "window.dialOpenFiles && window.dialOpenFiles(%s);" % json.dumps(paths)
        for _ in range(20):
            try:
                self.window.evaluate_js(js)
                return
            except Exception:  # noqa: BLE001
                time.sleep(0.25)

    # ---------------- 启动 ----------------

    def run(self) -> None:
        self.start_backend()
        bridge = Bridge(self)
        self.window = webview.create_window(
            title=APP_NAME,
            url=f"http://127.0.0.1:{self.port}/dial/?desktop=1",
            js_api=bridge,
            width=1180, height=760,
            min_size=(940, 620),
            frameless=True,
            easy_drag=False,
            on_top=bool(self.settings.get("on_top")),
            background_color="#0e1020",
        )
        self.window.events.closing += self._on_closing
        log(f"{APP_NAME} 已启动 · http://127.0.0.1:{self.port}/dial/")
        webview.start(self._on_started,
                      debug=os.environ.get("DIALFILE_DEBUG") == "1")

    def _on_started(self) -> None:
        self.start_tray()
        if self.settings.get("hotkey"):
            self.set_hotkey(self.settings["hotkey"])


# --------------------------------------------------------------------------
# 给网页界面调用的桥接对象
# --------------------------------------------------------------------------

class Bridge:
    def __init__(self, shell: Shell) -> None:
        # 下划线开头：pywebview 只会暴露公开成员，
        # 否则它会递归遍历整个外壳对象去生成 JS 桥（会刷一堆报错）。
        self._shell = shell
        self._drag_origin: tuple[int, int] | None = None

    # ---- 配置 ----

    def get_config(self) -> dict:
        return {
            "token": self._shell.token,
            "version": VERSION,
            "settings": self._shell.settings,
            "default_out_dir": str(default_out_dir()),
            "initial_files": self._shell.initial_files,
            "hotkey": self._shell.settings.get("hotkey", ""),
        }

    def save_settings(self, settings: dict) -> dict:
        with self._shell._lock:
            merged = dict(self._shell.settings)
            merged.update(settings or {})
            self._shell.settings = save_settings(merged)
        return self._shell.settings

    # ---- 文件对话框 ----

    def pick_files(self) -> list:
        try:
            res = self._shell.window.create_file_dialog(
                webview.OPEN_DIALOG, allow_multiple=True)
        except Exception as exc:  # noqa: BLE001
            log(f"打开文件对话框失败：{exc}")
            return []
        out = []
        for p in (res or []):
            path = Path(p)
            if path.is_file():
                out.append({"path": str(path), "name": path.name,
                            "size": path.stat().st_size})
        return out

    def pick_folder(self) -> str:
        try:
            res = self._shell.window.create_file_dialog(webview.FOLDER_DIALOG)
        except Exception as exc:  # noqa: BLE001
            log(f"打开目录对话框失败：{exc}")
            return ""
        if not res:
            return ""
        return str(res[0] if isinstance(res, (list, tuple)) else res)

    # ---- 结果操作 ----

    def open_path(self, path: str) -> bool:
        try:
            os.startfile(path)  # noqa: S606  Windows 专用
            return True
        except Exception as exc:  # noqa: BLE001
            log(f"打开失败：{exc}")
            return False

    def open_url(self, url: str) -> bool:
        """用系统默认浏览器打开外部链接（GitHub、下载地址等）。"""
        u = str(url or "").strip()
        if not u.lower().startswith(("http://", "https://")):
            return False
        try:
            os.startfile(u)  # noqa: S606  Windows 专用
            return True
        except Exception as exc:  # noqa: BLE001
            log(f"打开链接失败：{exc}")
            try:
                webbrowser.open(u)
                return True
            except Exception:  # noqa: BLE001
                return False

    def reveal(self, path: str) -> bool:
        try:
            subprocess.Popen(["explorer", f"/select,{os.path.normpath(path)}"])
            return True
        except Exception as exc:  # noqa: BLE001
            log(f"定位失败：{exc}")
            return False

    def save_copy(self, task_id: str) -> str:
        from ..jobs import runner
        task = runner.get_task(task_id)
        if not task or not task.output or not task.output.exists():
            return ""
        try:
            res = self._shell.window.create_file_dialog(
                webview.SAVE_DIALOG, directory=str(task.output.parent),
                save_filename=task.output.name)
        except Exception as exc:  # noqa: BLE001
            log(f"保存对话框失败：{exc}")
            return ""
        if not res:
            return ""
        dest = Path(res[0] if isinstance(res, (list, tuple)) else res)
        shutil.copy2(task.output, dest)
        return str(dest)

    def save_zip(self, job_id: str) -> str:
        from ..jobs import runner
        job = runner.get_job(job_id)
        if not job:
            return ""
        done = [f for f in job.files
                if f.status == "done" and f.output and f.output.exists()]
        if not done:
            return ""
        try:
            res = self._shell.window.create_file_dialog(
                webview.SAVE_DIALOG, save_filename=f"{APP_ID}-{job_id}.zip")
        except Exception as exc:  # noqa: BLE001
            log(f"保存对话框失败：{exc}")
            return ""
        if not res:
            return ""
        dest = Path(res[0] if isinstance(res, (list, tuple)) else res)
        used: set[str] = set()
        with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as zf:
            for f in done:
                name = f.output_name
                i = 1
                while name in used:
                    name = f"{Path(f.output_name).stem} ({i}){Path(f.output_name).suffix}"
                    i += 1
                used.add(name)
                zf.write(f.output, name)
        return str(dest)

    # ---- 窗口 ----

    def win_minimize(self) -> bool:
        try:
            self._shell.window.minimize()
            return True
        except Exception:  # noqa: BLE001
            return False

    def win_toggle_max(self) -> bool:
        try:
            if self._shell.is_maximized():
                self._shell.window.restore()
            else:
                self._shell.window.maximize()
            return True
        except Exception:  # noqa: BLE001
            return False

    def win_close(self) -> bool:
        if self._shell.settings.get("close_to_tray", True):
            self._shell.hide()
        else:
            self._shell.quit()
        return True

    def win_drag_start(self) -> list | None:
        """开始拖动窗口：记下当前窗口位置，返回 [x, y]。

        无边框窗口没有系统标题栏可用（实测给窗口发 WM_NCLBUTTONDOWN
        在 WebView2 里不会进入系统的拖动循环），所以改成前端跟着鼠标走、
        后端直接改窗口位置。
        """
        h = self._shell.hwnd()
        if not h or self._shell.is_maximized():
            self._drag_origin = None
            return None
        r = wintypes.RECT()
        ctypes.windll.user32.GetWindowRect(h, ctypes.byref(r))
        self._drag_origin = (r.left, r.top)
        return [r.left, r.top]

    def win_drag_move(self, dx: float, dy: float, scale: float = 1.0) -> bool:
        """拖动中：按鼠标位移（CSS 像素）移动窗口。"""
        o = self._drag_origin
        if not o:
            return False
        h = self._shell.hwnd()
        if not h:
            return False
        try:
            k = float(scale) or 1.0
        except Exception:  # noqa: BLE001
            k = 1.0
        x = int(round(o[0] + float(dx) * k))
        y = int(round(o[1] + float(dy) * k))
        # SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE
        ctypes.windll.user32.SetWindowPos(h, 0, x, y, 0, 0, 0x0001 | 0x0004 | 0x0010)
        return True

    def win_drag_end(self) -> bool:
        self._drag_origin = None
        return True

    def set_on_top(self, on: bool) -> bool:
        try:
            self._shell.window.on_top = bool(on)
            return True
        except Exception:  # noqa: BLE001
            return False

    def set_hotkey(self, combo: str) -> bool:
        return self._shell.set_hotkey(combo)

    def quit(self) -> bool:
        self._shell.quit()
        return True


# --------------------------------------------------------------------------
# 入口
# --------------------------------------------------------------------------

def _already_running() -> bool:
    """单实例：第二个实例不建窗口，直接把文件交给第一个。"""
    try:
        kernel32 = ctypes.windll.kernel32
        kernel32.CreateMutexW(None, False, f"Local\\{APP_ID}SingleInstance")
        return kernel32.GetLastError() == ERROR_ALREADY_EXISTS
    except Exception:  # noqa: BLE001
        return False


def _handoff_to_running(files: list[str]) -> bool:
    try:
        info = json.loads((config_dir() / "instance.json").read_text("utf-8"))
    except Exception:  # noqa: BLE001
        return False
    if not files:
        return True
    try:
        import urllib.request
        req = urllib.request.Request(
            f"http://127.0.0.1:{info['port']}/api/desktop/handoff",
            data=json.dumps({"paths": files}).encode("utf-8"),
            headers={"Content-Type": "application/json",
                     "X-Dial-Token": info.get("token", "")},
            method="POST")
        with urllib.request.urlopen(req, timeout=5) as r:  # noqa: S310
            return r.status == 200
    except Exception as exc:  # noqa: BLE001
        log(f"接力失败：{exc}")
        return False


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    files = [a for a in args if not a.startswith("-")]

    if _already_running():
        ok = _handoff_to_running([str(Path(f).resolve()) for f in files
                                  if Path(f).is_file()])
        if ok:
            return 0
        log("已经有一个实例在运行了")
        return 1

    Shell(files).run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
