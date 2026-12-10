"""生成官网用到的图片素材（OG 分享图、应用图标），并整理界面截图。

    python website/make_assets.py

- 从 tests/_desktop_shots/ 拷贝界面截图到 website/assets/img/
- 生成 website/assets/img/og.png（1200×630 社交分享图）
- 生成 website/assets/img/icon-192.png、icon-512.png 与 assets/favicon.svg
"""

from __future__ import annotations

import shutil
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
IMG = ROOT / "website" / "assets" / "img"
SHOTS = ROOT / "tests" / "_desktop_shots"

# 自检截图 → 官网文件名
SHOT_MAP = {
    "02_category.png": "dial.png",
    "03_done.png": "done.png",
    "04_settings.png": "settings.png",
    "05_theme.png": "theme-light.png",
    "10_about.png": "about.png",
    "12_sponsor.png": "sponsor.png",
}

FONT_CANDIDATES = [
    r"C:\Windows\Fonts\msyhbd.ttc",
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
    "/System/Library/Fonts/PingFang.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
]


def font(size: int) -> ImageFont.FreeTypeFont:
    for p in FONT_CANDIDATES:
        if Path(p).is_file():
            try:
                return ImageFont.truetype(p, size)
            except Exception:  # noqa: BLE001
                continue
    return ImageFont.load_default()


def copy_shots() -> None:
    IMG.mkdir(parents=True, exist_ok=True)
    for src, dst in SHOT_MAP.items():
        s = SHOTS / src
        if s.is_file():
            shutil.copyfile(s, IMG / dst)
            print("截图", dst)


def make_icon(size: int) -> Image.Image:
    """和程序图标同一套配色：紫色圆环 + 青色圆心。"""
    s = size * 4
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse((s * 0.06, s * 0.06, s * 0.94, s * 0.94), outline=(109, 94, 252, 255),
              width=int(s * 0.14))
    d.ellipse((s * 0.36, s * 0.36, s * 0.64, s * 0.64), fill=(34, 211, 238, 255))
    return im.resize((size, size), Image.LANCZOS)


def make_og() -> None:
    W, H = 1200, 630
    im = Image.new("RGB", (W, H), (11, 13, 31))
    d = ImageDraw.Draw(im)

    # 背景光晕
    glow = Image.new("RGB", (W, H), (11, 13, 31))
    gd = ImageDraw.Draw(glow)
    gd.ellipse((-260, -320, 760, 520), fill=(52, 44, 140))
    gd.ellipse((640, 180, 1500, 900), fill=(18, 74, 96))
    glow = glow.filter(__import__("PIL.ImageFilter", fromlist=["ImageFilter"]).GaussianBlur(140))
    im = Image.blend(im, glow, 0.55)
    d = ImageDraw.Draw(im)

    # 右侧转盘
    cx, cy, r = 930, 315, 190
    d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=(109, 94, 252), width=46)
    d.ellipse((cx - 74, cy - 74, cx + 74, cy + 74), fill=(34, 211, 238))
    d.polygon([(cx, cy - r - 34), (cx - 22, cy - r - 4), (cx + 22, cy - r - 4)], fill=(255, 255, 255))

    # 文案
    d.text((84, 150), "格式转盘", font=font(92), fill=(255, 255, 255))
    d.text((88, 262), "DialFile · 一个转盘，转出你要的格式", font=font(34), fill=(185, 191, 226))
    d.text((88, 340), "394 种格式 · 9639 条转换路线 · 18 个大类", font=font(30), fill=(34, 211, 238))
    d.text((88, 420), "Windows 桌面版 · 完全本机离线 · 免费开源 MIT", font=font(28), fill=(139, 146, 189))
    d.text((88, 520), "格式转盘 DialFile", font=font(24), fill=(109, 94, 252))

    im.save(IMG / "og.png", optimize=True)
    print("生成 og.png")


def main() -> int:
    IMG.mkdir(parents=True, exist_ok=True)
    copy_shots()
    make_og()
    make_icon(192).save(IMG / "icon-192.png")
    make_icon(512).save(IMG / "icon-512.png")
    print("生成 icon-192.png / icon-512.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
