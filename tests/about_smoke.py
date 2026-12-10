"""关于页自检：在真实窗口里检查 简介 / 主题 / 更新 / 声明 / 赞助 / GitHub。

    python tests/about_smoke.py
"""

from __future__ import annotations

import json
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


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    shell = Shell([])
    shell.settings["close_to_tray"] = False
    shell.settings["auto_update_check"] = False   # 自检里不主动联网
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
            print("\n== 关于页自检 ==", flush=True)
            # 页面要等外壳桥接就绪才会绑定事件，先等它
            end = time.time() + 30
            while time.time() < end:
                if js(win, "!!(window.dialDebug && window.dialDebug().desktop)"):
                    break
                time.sleep(0.3)
            time.sleep(0.8)
            js(win, "document.querySelector('.tab[data-view=\"about\"]').click()")
            time.sleep(1.0)
            shown = js(win, "(document.querySelector('.view.active') || {}).id")
            check("关于页已显示", shown == "view-about", str(shown))

            info = js(win, """JSON.stringify({
              cards: Array.from(document.querySelectorAll('#aboutBox .card h3')).map(h => h.textContent.trim()),
              intro: document.querySelectorAll('#aboutBox .card p').length,
              disclaimer: document.querySelectorAll('#aboutBox .card li').length,
              seg: Array.from(document.querySelectorAll('#themeSeg button')).map(b => b.textContent.trim()),
              sponsor: !!document.querySelector('#sponsorBtn'),
              github: !!document.querySelector('#githubBtn'),
              siteBtn: !!document.querySelector('#siteBtn'),
              siteUrl: (() => {
                const b = document.querySelector('#siteBtn');
                const row = b && b.closest('.about-row');
                const d = row && row.querySelector('.d');
                return d ? d.textContent.trim() : '';
              })(),
              foot: Array.from(document.querySelectorAll('#aboutBox .about-foot button')).map(b => b.id),
              updateLine: (document.querySelector('#updateLine') || {}).textContent || '',
              autoSwitch: !!document.querySelector('#setAutoUpdate'),
              openUrl: typeof (window.pywebview && window.pywebview.api && window.pywebview.api.open_url),
            })""")
            d = json.loads(info) if isinstance(info, str) else info
            check("关于页签可打开", bool(d.get("cards")), str(d.get("cards")))
            check("有简介", d.get("intro", 0) >= 1, f"{d.get('intro')} 段")
            check("有声明", d.get("disclaimer", 0) >= 1, f"{d.get('disclaimer')} 条")
            check("有主题切换", d.get("seg") == ["浅色", "深色", "跟随系统"], str(d.get("seg")))
            check("有赞助按钮", bool(d.get("sponsor")))
            check("有 GitHub 按钮", bool(d.get("github")))
            check("关于页有官网入口", bool(d.get("siteBtn")), str(d.get("siteUrl")))
            check("官网地址显示正确", str(d.get("siteUrl", "")).startswith("http"),
                  str(d.get("siteUrl")))
            check("按钮在页面最后", d.get("foot") == ["sponsorBtn", "githubBtn"], str(d.get("foot")))
            check("有自动检查更新开关", bool(d.get("autoSwitch")))
            check("外壳能打开外部链接", d.get("openUrl") == "function", str(d.get("openUrl")))
            shot(shell, "10_about.png")

            # 主题：点"浅色"应立刻变亮
            js(win, "document.querySelector('#themeSeg button[data-theme-mode=\"light\"]').click()")
            time.sleep(0.8)
            t1 = js(win, "document.documentElement.dataset.theme")
            check("点一下就换主题（浅色）", t1 == "light", str(t1))
            shot(shell, "11_about_light.png")

            js(win, "document.querySelector('#themeSeg button[data-theme-mode=\"dark\"]').click()")
            time.sleep(0.6)
            t2 = js(win, "document.documentElement.dataset.theme")
            check("点一下就换主题（深色）", t2 == "dark", str(t2))

            js(win, "document.querySelector('#themeSeg button[data-theme-mode=\"auto\"]').click()")
            time.sleep(0.6)
            t3 = js(win, "JSON.stringify({mode: localStorage.getItem('dialfile-theme'),"
                         " theme: document.documentElement.dataset.theme})")
            t3 = json.loads(t3) if isinstance(t3, str) else t3
            check("跟随系统", t3.get("mode") == "auto", str(t3))
            js(win, "document.querySelector('#themeSeg button[data-theme-mode=\"dark\"]').click()")
            time.sleep(0.5)

            # 手动检查更新（默认没配更新源，应该给出说明而不是报错崩溃）
            js(win, "document.querySelector('#checkUpdateBtn').click()")
            time.sleep(2.5)
            line = js(win, "(document.querySelector('#updateLine') || {}).textContent || ''")
            check("立即检查更新有反馈", bool(line) and line != "还没有检查过", str(line))

            # 滚到页面底部看按钮
            js(win, "document.querySelector('#view-about').scrollTop = 99999")
            time.sleep(0.6)
            shot(shell, "13_about_bottom.png")

            # 赞助弹窗
            js(win, "document.querySelector('#sponsorBtn').click()")
            time.sleep(1.5)
            m = js(win, """JSON.stringify({
              open: !document.querySelector('#sponsorModal').classList.contains('hidden'),
              title: (document.querySelector('#sponsorTitle')||{}).textContent || '',
              msg: (document.querySelector('#sponsorMsg')||{}).textContent || '',
              note: (document.querySelector('#sponsorNote')||{}).textContent || '',
              img: (() => { const i = document.querySelector('#sponsorImg');
                            return {src: i.getAttribute('src'), w: i.naturalWidth, h: i.naturalHeight}; })(),
            })""")
            m = json.loads(m) if isinstance(m, str) else m
            check("赞助弹窗打开", bool(m.get("open")))
            check("弹窗里有赞助的话", bool(m.get("msg")) and bool(m.get("title")),
                  f"{m.get('title')} / {str(m.get('msg'))[:24]}…")
            check("二维码图片加载成功", (m.get("img") or {}).get("w", 0) > 0, str(m.get("img")))
            shot(shell, "12_sponsor.png")

            # ESC 关闭
            js(win, "window.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape'}))")
            time.sleep(0.6)
            closed = js(win, "document.querySelector('#sponsorModal').classList.contains('hidden')")
            check("ESC 关闭弹窗", closed is True, str(closed))

            # GitHub 按钮：地址来自 about.json
            import urllib.request
            with urllib.request.urlopen(
                    f"http://127.0.0.1:{shell.port}/api/about", timeout=5) as r:
                about = json.loads(r.read().decode("utf-8"))
            url = str((about.get("github") or {}).get("url") or "")
            check("GitHub 地址已配置", url.startswith("http"), url)
            site = str((about.get("website") or {}).get("url") or "")
            check("官网地址已配置", site.startswith("http"), site)
        except Exception as exc:  # noqa: BLE001
            check("自检过程无异常", False, repr(exc))
        finally:
            time.sleep(0.4)
            shell._quitting = True
            try:
                win.destroy()
            except Exception:  # noqa: BLE001
                pass

    webview.start(scenario, debug=False)

    ok = sum(1 for _, o, _ in results if o)
    print(f"\n== 结果：{ok} / {len(results)} 通过 ==")
    for name, good, detail in results:
        if not good:
            print(f"  失败：{name} — {detail}")
    return 0 if ok == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
