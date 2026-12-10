"""图片引擎：Pillow + pillow-heif + pillow-avif。

覆盖 40+ 栅格格式互转，以及缩放、压缩、裁剪、灰度等工具条参数。
"""

from __future__ import annotations

import io
import os
from pathlib import Path

from ..registry import Option, converter

# --------------------------------------------------------------------------
# 注册可选编解码器
# --------------------------------------------------------------------------

try:
    import pillow_heif
    pillow_heif.register_heif_opener()
    _HEIF = True
except Exception:  # noqa: BLE001
    _HEIF = False

try:
    pillow_heif.register_avif_opener()  # type: ignore[attr-defined]
except Exception:  # noqa: BLE001
    pass  # 新版本没有这个函数，AVIF 由 pillow-avif-plugin 提供

try:
    import pillow_avif  # noqa: F401
    _AVIF = True
except Exception:  # noqa: BLE001
    _AVIF = False

from PIL import Image, ImageOps  # noqa: E402

Image.MAX_IMAGE_PIXELS = 400_000_000  # 允许大图，但设个上限防爆内存

# --------------------------------------------------------------------------
# 读 / 写格式映射
# --------------------------------------------------------------------------

# Pillow 能直接读的格式（扩展名 -> Pillow format 名）
READABLE = {
    "jpg", "jpeg", "jfif", "jpe", "png", "apng", "webp", "avif", "tif", "tiff",
    "bmp", "dib", "gif", "ico", "icns", "jp2", "j2k", "jpf", "jpx", "psd", "psb",
    "tga", "ppm", "pgm", "pbm", "pnm", "pcx", "mng", "cur", "exr", "hdr", "fits",
    "fit", "fts", "dcm", "dicom", "xbm", "xpm", "wbmp", "ras", "sgi", "rgb",
    "rgba", "im", "msp", "palm", "bw", "qoi", "dds", "heic", "heif", "hif",
    "livp", "insp", "cr2", "cr3", "nef", "arw", "dng", "orf", "rw2", "pef",
    "raf", "srw", "raw",
}

# 目标格式 -> (Pillow format, 需要的 mode 集合, 额外 save 参数)
WRITABLE = {
    "jpg": ("JPEG", None, {"quality": 90, "optimize": True, "progressive": True}),
    "jpeg": ("JPEG", None, {"quality": 90, "optimize": True, "progressive": True}),
    "jfif": ("JPEG", None, {"quality": 90, "optimize": True}),
    "jpe": ("JPEG", None, {"quality": 90}),
    "png": ("PNG", None, {"optimize": True}),
    "apng": ("PNG", None, {"optimize": True}),
    "webp": ("WEBP", None, {"quality": 85, "method": 5}),
    "avif": ("AVIF", None, {"quality": 80}),
    "tif": ("TIFF", None, {"compression": "tiff_lzw"}),
    "tiff": ("TIFF", None, {"compression": "tiff_lzw"}),
    "bmp": ("BMP", None, {}),
    "dib": ("BMP", None, {}),
    "gif": ("GIF", None, {}),
    "ico": ("ICO", None, {}),
    "icns": ("ICNS", None, {}),
    "jp2": ("JPEG2000", None, {"quality_mode": "rates", "quality_layers": [20]}),
    "j2k": ("JPEG2000", None, {}),
    "jpf": ("JPEG2000", None, {}),
    "tga": ("TGA", None, {}),
    "ppm": ("PPM", None, {}),
    "pgm": ("PPM", None, {}),
    "pbm": ("PPM", None, {}),
    "pnm": ("PPM", None, {}),
    "pcx": ("PCX", None, {}),
    "xbm": ("XBM", None, {}),
    "xpm": ("XPM", None, {}),
    "wbmp": ("WBMP", None, {}),
    "ras": ("SUN", None, {}),
    "sgi": ("SGI", None, {}),
    "rgb": ("SGI", None, {}),
    "im": ("IM", None, {}),
    "msp": ("MSP", None, {}),
    "palm": ("Palm", None, {}),
    "fits": ("FITS", None, {}),
    "fit": ("FITS", None, {}),
    "fts": ("FITS", None, {}),
    "exr": ("EXR", None, {}),
    "hdr": ("HDR", None, {}),
    "heic": ("HEIF", None, {"quality": 85}),
    "heif": ("HEIF", None, {"quality": 85}),
    "hif": ("HEIF", None, {"quality": 85}),
    "qoi": ("QOI", None, {}),
    "dds": ("DDS", None, {}),
}

# 单帧目标（不支持动图的格式）
STATIC_ONLY = {
    "jpg", "jpeg", "jfif", "jpe", "bmp", "dib", "ico", "icns", "jp2", "j2k",
    "jpf", "tga", "ppm", "pgm", "pbm", "pnm", "pcx", "xbm", "xpm", "wbmp",
    "ras", "sgi", "rgb", "im", "msp", "palm", "fits", "fit", "fts", "exr",
    "hdr", "heic", "heif", "hif", "qoi", "dds", "tif", "tiff",
}

# 支持动图的目标
ANIMATED_OK = {"gif", "apng", "webp", "avif", "png"}

# --------------------------------------------------------------------------
# 工具条参数
# --------------------------------------------------------------------------

IMAGE_OPTIONS = (
    Option("quality", "质量", "number", 90, min=1, max=100, step=1,
           help="1-100，数值越低文件越小"),
    Option("resize", "缩放", "select", "none",
           choices=(("none", "原始尺寸"),
                    ("width", "指定宽度"),
                    ("height", "指定高度"),
                    ("scale", "按比例"),
                    ("fit", "适应边长"),
                    ("half", "缩小一半"),
                    ("double", "放大一倍")),
           help="输出尺寸策略"),
    Option("resize_value", "缩放数值", "number", 1280, min=1, max=20000, step=1,
           help="配合上面的策略使用（像素或百分比）"),
    Option("crop", "裁剪", "text", "",
           help="x,y,w,h 例如 10,10,800,600；留空不裁剪"),
    Option("grayscale", "转灰度", "bool", False),
    Option("rotate", "旋转", "select", "0",
           choices=(("0", "不旋转"), ("90", "90°"), ("180", "180°"), ("270", "270°"),
                    ("auto", "按 EXIF 自动纠正"))),
    Option("strip_metadata", "去除元数据", "bool", False,
           help="去掉 EXIF 等信息以减小体积"),
    Option("background", "透明底填充色", "text", "",
           help="转 JPG/BMP 等不支持透明的格式时的底色，如 #ffffff"),
    Option("dpi", "DPI", "number", 0, min=0, max=1200, step=1,
           help="0 表示不指定"),
    Option("interlace", "渐进式/隔行", "bool", False),
)

# --------------------------------------------------------------------------
# 读取
# --------------------------------------------------------------------------

def _open(path: Path) -> Image.Image:
    """打开图片，必要时把 RAW/多帧/特殊格式规范化。"""
    try:
        im = Image.open(path)
        im.load()
        return im
    except Exception:
        pass
    # 兜底：某些 RAW / DICOM / EXR 需要显式指定格式
    ext = path.suffix.lower().lstrip(".")
    fmt_map = {"cr2": "TIFF", "nef": "TIFF", "arw": "TIFF", "dng": "TIFF",
               "orf": "TIFF", "rw2": "TIFF", "pef": "TIFF", "srw": "TIFF",
               "dcm": "DICOM", "dicom": "DICOM", "exr": "EXR", "hdr": "HDR",
               "fits": "FITS", "fit": "FITS", "fts": "FITS"}
    if ext in fmt_map:
        try:
            im = Image.open(path, formats=[fmt_map[ext]])
            im.load()
            return im
        except Exception:  # noqa: BLE001
            pass
    # LIVP / INSP 是 zip 包里装着 heic + mov
    if ext in ("livp", "insp"):
        return _open_zip_image(path)
    raise RuntimeError(f"无法解码该图片（{ext}）")


def _open_zip_image(path: Path) -> Image.Image:
    import zipfile
    with zipfile.ZipFile(path) as zf:
        for n in zf.namelist():
            low = n.lower()
            if low.endswith((".heic", ".heif", ".jpg", ".jpeg", ".png")):
                data = zf.read(n)
                im = Image.open(io.BytesIO(data))
                im.load()
                return im
    raise RuntimeError("压缩包内没有找到图片")


def _frames(im: Image.Image) -> list[Image.Image]:
    """取所有帧（动图）或单帧。"""
    if getattr(im, "is_animated", False):
        out = []
        try:
            for i in range(getattr(im, "n_frames", 1)):
                im.seek(i)
                out.append(im.copy())
        except Exception:  # noqa: BLE001
            return [im.copy()]
        return out
    return [im.copy()]


def _durations(im: Image.Image) -> list[int]:
    if not getattr(im, "is_animated", False):
        return []
    out = []
    n = getattr(im, "n_frames", 1)
    for i in range(n):
        try:
            im.seek(i)
            out.append(int(im.info.get("duration", 100)) or 100)
        except Exception:  # noqa: BLE001
            out.append(100)
    try:
        im.seek(0)
    except Exception:  # noqa: BLE001
        pass
    return out


# --------------------------------------------------------------------------
# 处理
# --------------------------------------------------------------------------

def _apply_ops(im: Image.Image, opts: dict) -> Image.Image:
    # 裁剪
    crop = str(opts.get("crop") or "").strip()
    if crop:
        try:
            x, y, w, h = [int(float(v)) for v in crop.replace(" ", "").split(",")]
            im = im.crop((x, y, x + w, y + h))
        except Exception:  # noqa: BLE001
            pass

    # 旋转
    rotate = str(opts.get("rotate") or "0")
    if rotate == "auto":
        im = ImageOps.exif_transpose(im)
    elif rotate in ("90", "180", "270"):
        im = im.rotate(-int(rotate), expand=True)

    # 缩放
    mode = str(opts.get("resize") or "none")
    try:
        val = float(opts.get("resize_value") or 0)
    except (TypeError, ValueError):
        val = 0
    if mode == "width" and val > 0:
        h = max(1, round(im.height * val / im.width))
        im = im.resize((int(val), h), Image.LANCZOS)
    elif mode == "height" and val > 0:
        w = max(1, round(im.width * val / im.height))
        im = im.resize((w, int(val)), Image.LANCZOS)
    elif mode == "scale" and val > 0:
        w = max(1, round(im.width * val / 100))
        h = max(1, round(im.height * val / 100))
        im = im.resize((w, h), Image.LANCZOS)
    elif mode == "fit" and val > 0:
        im.thumbnail((int(val), int(val)), Image.LANCZOS)
    elif mode == "half":
        im = im.resize((max(1, im.width // 2), max(1, im.height // 2)), Image.LANCZOS)
    elif mode == "double":
        im = im.resize((im.width * 2, im.height * 2), Image.LANCZOS)

    # 灰度
    if opts.get("grayscale"):
        im = ImageOps.grayscale(im).convert("RGB")
    return im


def _prepare_mode(im: Image.Image, dst: str, opts: dict) -> Image.Image:
    """按目标格式要求调整色彩模式。"""
    fmt = WRITABLE.get(dst, ("PNG", None, {}))[0]
    needs_opaque = fmt in ("JPEG", "JPEG2000", "BMP", "PCX", "TGA", "SUN", "SGI",
                           "PPM", "IM", "MSP", "Palm", "WBMP", "XBM")
    if needs_opaque and im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        bg = str(opts.get("background") or "#ffffff").strip() or "#ffffff"
        try:
            color = _parse_color(bg)
        except Exception:  # noqa: BLE001
            color = (255, 255, 255)
        canvas = Image.new("RGB", im.size, color)
        canvas.paste(im, mask=im.split()[-1] if im.mode == "RGBA" else None)
        return canvas
    if fmt in ("JPEG", "JPEG2000", "BMP", "PCX") and im.mode not in ("RGB", "L", "CMYK"):
        return im.convert("RGB")
    if fmt == "GIF" and im.mode not in ("P", "L", "RGB", "RGBA"):
        return im.convert("RGB")
    return im


def _parse_color(s: str):
    s = s.strip().lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    if len(s) == 6:
        return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))
    if len(s) == 8:
        return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))
    raise ValueError(s)


def _save_kwargs(dst: str, opts: dict) -> dict:
    fmt, _, base = WRITABLE.get(dst, ("PNG", None, {}))
    kw = dict(base)
    try:
        q = int(float(opts.get("quality", 90)))
    except (TypeError, ValueError):
        q = 90
    q = max(1, min(100, q))
    if fmt in ("JPEG", "WEBP", "AVIF", "HEIF"):
        kw["quality"] = q
    if fmt == "JPEG2000" and "quality_layers" in kw:
        # quality 1-100 映射到压缩率
        kw["quality_layers"] = [max(1, round(100 - q * 0.8))]
    if fmt == "PNG":
        try:
            kw["compress_level"] = max(0, min(9, round((100 - q) / 11)))
        except Exception:  # noqa: BLE001
            pass
    if opts.get("interlace"):
        if fmt == "JPEG":
            kw["progressive"] = True
        elif fmt == "PNG":
            kw["interlace"] = True
        elif fmt == "GIF":
            kw["interlace"] = True
    try:
        dpi = int(float(opts.get("dpi") or 0))
    except (TypeError, ValueError):
        dpi = 0
    if dpi > 0 and fmt in ("JPEG", "PNG", "TIFF", "WEBP"):
        kw["dpi"] = (dpi, dpi)
    if opts.get("strip_metadata"):
        kw.pop("exif", None)
    return kw


# --------------------------------------------------------------------------
# 主转换函数
# --------------------------------------------------------------------------

def convert_image(src: Path, dst: Path, opts: dict) -> None:
    ext = dst.suffix.lower().lstrip(".")
    if ext not in WRITABLE:
        raise RuntimeError(f"不支持输出为 {ext}")
    if ext in ("heic", "heif", "hif") and not _HEIF:
        raise RuntimeError("需要 pillow-heif 才能输出 HEIC/HEIF")
    if ext == "avif" and not (_AVIF or _HEIF):
        raise RuntimeError("需要 pillow-avif 才能输出 AVIF")

    im = _open(src)
    dst_fmt = WRITABLE[ext][0]
    frames = _frames(im)
    durations = _durations(im)
    animated = len(frames) > 1 and ext in ANIMATED_OK

    if animated:
        out_frames = [_prepare_mode(_apply_ops(f, opts), ext, opts) for f in frames]
        kw = _save_kwargs(ext, opts)
        if ext == "gif":
            out_frames = [f.convert("P", palette=Image.ADAPTIVE, colors=256)
                          for f in out_frames]
            kw.setdefault("loop", 0)
        first, rest = out_frames[0], out_frames[1:]
        if ext == "apng":
            first.save(dst, format="PNG", save_all=True, append_images=rest,
                       duration=durations, loop=0, **kw)
        else:
            first.save(dst, format=dst_fmt, save_all=True, append_images=rest,
                       duration=durations, **kw)
        return

    frame = _apply_ops(frames[0], opts)
    frame = _prepare_mode(frame, ext, opts)

    kw = _save_kwargs(ext, opts)
    if ext == "ico":
        frame = _prep_ico(frame)
        kw.setdefault("sizes", [(16, 16), (32, 32), (48, 48), (64, 64), (128, 128),
                                (256, 256)])
    elif ext == "icns":
        frame = frame.convert("RGBA")
        kw.setdefault("sizes", [(16, 16), (32, 32), (64, 64), (128, 128),
                                (256, 256), (512, 512)])
    elif ext == "gif":
        frame = frame.convert("P", palette=Image.ADAPTIVE, colors=256)
    elif ext in ("heic", "heif", "hif"):
        _save_heif(frame, dst, opts)
        return

    # 保留 EXIF（除非要求去除）
    if not opts.get("strip_metadata"):
        exif = frames[0].info.get("exif")
        if exif and dst_fmt in ("JPEG", "TIFF", "WEBP", "PNG"):
            try:
                kw["exif"] = exif
            except Exception:  # noqa: BLE001
                pass

    frame.save(dst, format=dst_fmt, **kw)


def _save_heif(frame: Image.Image, dst: Path, opts: dict) -> None:
    """HEIC/HEIF 写出：pillow-heif 1.9 只注册了读取器，写出走 HeifFile.save。"""
    import pillow_heif
    try:
        q = int(float(opts.get("quality", 90)))
    except (TypeError, ValueError):
        q = 90
    q = max(1, min(100, q))
    heif = pillow_heif.from_pillow(frame)
    with dst.open("wb") as fh:
        heif.save(fh, quality=q)


def _prep_ico(im: Image.Image) -> Image.Image:
    im = im.convert("RGBA")
    if im.width > 256 or im.height > 256:
        im.thumbnail((256, 256), Image.LANCZOS)
    return im


def image_to_pdf_bytes(paths: list[Path], out: Path, opts: dict | None = None) -> None:
    """把多张图合成一个 PDF。"""
    opts = opts or {}
    imgs = []
    for p in paths:
        im = _open(p)
        im = _prepare_mode(_apply_ops(_frames(im)[0], opts), "jpg", opts)
        imgs.append(im.convert("RGB"))
    if not imgs:
        raise RuntimeError("没有可用的图片")
    imgs[0].save(out, "PDF", save_all=True, append_images=imgs[1:], resolution=150)


def rasterize_to(path: Path, size: tuple[int, int] | None = None) -> Image.Image:
    im = _open(path)
    frame = _frames(im)[0]
    if size:
        frame.thumbnail(size, Image.LANCZOS)
    return frame


# --------------------------------------------------------------------------
# 注册
# --------------------------------------------------------------------------

_READ = sorted(READABLE)
_WRITE = sorted(WRITABLE)

def image_to_pdf(src: Path, dst: Path, opts: dict) -> None:
    image_to_pdf_bytes([src], dst, opts)

converter(_READ, _WRITE, engine="pillow", cost=1.0, label="Pillow 图片转换",
          options=IMAGE_OPTIONS)(convert_image)


# 图片 -> PDF（单张或多张合成一个 PDF）
converter(_READ, ["pdf"], engine="pillow", cost=1.2,
          label="图片 → PDF", options=IMAGE_OPTIONS)(image_to_pdf)




# --------------------------------------------------------------------------
# 附加能力：图片序列 -> 视频（由 media 引擎消费）、PDF <- 图片（pdf 引擎消费）
# --------------------------------------------------------------------------
