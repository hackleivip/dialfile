"""桌面版自检：在真实的 WebView2 窗口里跑一遍"加文件 → 转盘选格式 → 转换 → 落盘"。

    python tests/desktop_smoke.py

会启动一个真的窗口（需要桌面会话），跑完自动退出，并打印每一步的结果。
"""

from __future__ import annotations

import json
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from filee.desktop.app import Shell, Bridge  # noqa: E402

# 自检不要动用户真实的设置：把配置目录指到测试目录里
import filee.desktop.app as _app  # noqa: E402

_CFG = ROOT / "tests" / "_desktop_cfg"
_app.config_dir = lambda: (_CFG.mkdir(parents=True, exist_ok=True) or _CFG)


import ctypes  # noqa: E402
from ctypes import wintypes  # noqa: E402

import webview  # noqa: E402
from PIL import ImageGrab  # noqa: E402

OUT = ROOT / "tests" / "_desktop_shots"
SAMPLES = ROOT / "samples"

results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, bool(ok), detail))
    print(f"  {'✔' if ok else '✘'} {name}{(' — ' + detail) if detail else ''}", flush=True)


def js(win, code: str):
    try:
        raw = win.evaluate_js(code)
    except Exception as exc:  # noqa: BLE001
        return {"__error__": str(exc)}
    if isinstance(raw, str):
        try:
            return json.loads(raw)
        except Exception:  # noqa: BLE001
            return raw
    return raw


def shot(shell, name: str) -> None:
    """把窗口提到最前，只截它自己的区域（否则会被别的窗口挡住）。"""
    hwnd = shell.hwnd()
    if not hwnd:
        return
    user32 = ctypes.windll.user32
    user32.SetForegroundWindow(hwnd)
    user32.BringWindowToTop(hwnd)
    time.sleep(0.45)
    rect = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    box = (max(0, rect.left), max(0, rect.top), rect.right, rect.bottom)
    if box[2] - box[0] < 10 or box[3] - box[1] < 10:
        return
    ImageGrab.grab(bbox=box).save(OUT / name)


def wait_for(win, expr: str, timeout: float = 25.0):
    """轮询页面里的表达式，直到它返回真值。"""
    end = time.time() + timeout
    last = None
    while time.time() < end:
        last = js(win, expr)
        if last:
            return last
        time.sleep(0.25)
    return last


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    work = ROOT / "tests" / "_desktop_work"
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)

    # 准备两个样本：一张图、一份表格
    srcs = []
    for name in ("sample.png", "sample.xlsx"):
        cand = SAMPLES / name
        if cand.exists():
            dst = work / name
            shutil.copy2(cand, dst)
            srcs.append(str(dst))
    if not srcs:
        from PIL import Image
        p = work / "gen.png"
        Image.new("RGB", (64, 64), (90, 120, 255)).save(p)
        srcs.append(str(p))

    shell = Shell(srcs)
    shell.settings["close_to_tray"] = False
    shell.start_backend()
    bridge = Bridge(shell)
    win = webview.create_window(
        title="格式转盘", url=f"http://127.0.0.1:{shell.port}/dial/?desktop=1",
        js_api=bridge, width=1180, height=760, min_size=(940, 620),
        frameless=True, easy_drag=False, on_top=True, background_color="#0e1020",
    )
    shell.window = win

    def scenario() -> None:
        try:
            print("\n== 桌面外壳自检 ==", flush=True)
            time.sleep(2.0)

            probe = js(win, "JSON.stringify({pw: typeof window.pywebview,"
                            " api: window.pywebview ? Object.keys(window.pywebview.api||{}) : [],"
                            " dbg: window.dialDebug ? window.dialDebug() : null})")
            check("页面加载", isinstance(probe, dict) and "pw" in probe, str(probe)[:180])
            check("桥接对象注入", isinstance(probe, dict) and probe.get("pw") == "object",
                  f"api={probe.get('api') if isinstance(probe, dict) else probe}")
            check("识别为桌面模式",
                  isinstance(probe, dict) and isinstance(probe.get("dbg"), dict)
                  and probe["dbg"].get("desktop") is True,
                  str(probe.get("dbg"))[:160])

            # 命令行带进来的文件应该已经在列表里
            dbg = wait_for(win, "window.dialDebug && window.dialDebug().items > 0 ?"
                                " JSON.stringify(window.dialDebug()) : ''", 20)
            check("命令行文件已入列", bool(dbg), str(dbg)[:160])
            time.sleep(1.2)
            shot(shell, "01_staged.png")

            # 转盘内容
            dbg = js(win, "JSON.stringify(window.dialDebug())")
            d = json.loads(dbg) if isinstance(dbg, str) else dbg
            check("外圈分类已渲染", bool(d.get("cats")), f"cats={d.get('cats')}")
            check("内圈格式已渲染", (d.get("inner") or 0) > 0, f"inner={d.get('inner')}")
            check("默认聚焦到常用格式", d.get("focused") in (d.get("target"), None) or bool(d.get("target")),
                  f"target={d.get('target')} focused={d.get('focused')}")

            # 旋转：滚轮等价操作（直接调 dial 的公开方法不行，模拟键盘）
            before = js(win, "JSON.stringify(window.dialDebug())")
            js(win, "window.dispatchEvent(new KeyboardEvent('keydown', {key: 'ArrowRight'}));")
            time.sleep(0.9)
            after = js(win, "JSON.stringify(window.dialDebug())")
            b = json.loads(before) if isinstance(before, str) else before
            a = json.loads(after) if isinstance(after, str) else after
            check("方向键旋转转盘", b.get("focused") != a.get("focused"),
                  f"{b.get('focused')} → {a.get('focused')}")

            # 切分类
            js(win, "window.dispatchEvent(new KeyboardEvent('keydown', {key: 'ArrowDown'}));")
            time.sleep(0.9)
            cat = js(win, "JSON.stringify(window.dialDebug())")
            c = json.loads(cat) if isinstance(cat, str) else cat
            check("切换外圈分类", c.get("cats") and c.get("inner", 0) > 0,
                  f"inner={c.get('inner')} target={c.get('target')}")
            shot(shell, "02_category.png")

            # 切回推荐并开始转换
            js(win, "window.dispatchEvent(new KeyboardEvent('keydown', {key: 'ArrowUp'}));")
            time.sleep(0.8)
            js(win, "document.querySelector('#hubGo').click()")
            done = wait_for(win, "window.dialDebug().job && window.dialDebug().job.status === 'done'"
                                 " ? JSON.stringify(window.dialDebug().job) : ''", 90)
            check("转换任务完成", bool(done), str(done)[:120])
            time.sleep(1.0)
            shot(shell, "03_done.png")

            # 结果文件
            outs = sorted(p for p in work.iterdir() if p not in [Path(s) for s in srcs])
            check("结果落在源文件旁边", bool(outs),
                  ", ".join(p.name for p in outs)[:160])

            # 队列 / 格式 / 引擎页签
            for view, sel in (("queue", "#queueBox"), ("formats", "#formatMatrix"),
                              ("engines", "#engineList"), ("settings", "#settingsBox")):
                js(win, f"document.querySelector('.tab[data-view=\"{view}\"]').click()")
                time.sleep(0.6)
                html = js(win, f"document.querySelector('{sel}').innerHTML.length")
                check(f"页签 {view} 有内容", isinstance(html, (int, float)) and html > 20, f"{html}")
            shot(shell, "04_settings.png")

            # 主题切换
            js(win, "document.querySelector('.tab[data-view=\"dial\"]').click();"
                    "document.querySelector('#themeBtn').click()")
            time.sleep(0.8)
            theme = js(win, "document.documentElement.dataset.theme")
            check("主题可切换", theme in ("light", "dark"), str(theme))
            shot(shell, "05_theme.png")

            # 窗口接口
            hwnd = shell.hwnd()
            check("拿到窗口句柄", hwnd > 0, str(hwnd))
        except Exception as exc:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            check("自检脚本未抛异常", False, str(exc))
        finally:
            time.sleep(0.4)
            shell._quitting = True
            try:
                win.destroy()
            except Exception:  # noqa: BLE001
                pass

    webview.start(scenario, debug=False)

    ok = sum(1 for _, good, _ in results if good)
    print(f"\n== 结果：{ok} / {len(results)} 通过 ==")
    for name, good, detail in results:
        if not good:
            print(f"  失败：{name} — {detail}")
    return 0 if ok == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
