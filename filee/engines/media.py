"""音视频引擎：全部通过 FFmpeg 调用。

覆盖视频互转、动图（GIF/APNG/WebP）、抽音轨、缩放、分段、音频格式互转、
图片序列合成视频、保留字幕轨。
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

from ..registry import Option, converter

VIDEO_SRC = ["mp4", "m4v", "mov", "mkv", "webm", "avi", "wmv", "flv", "mpeg",
             "mpg", "dat", "ts", "m2ts", "mts", "3gp", "3g2", "ogv", "vob",
             "rm", "rmvb", "asf", "f4v", "divx", "mxf", "yuv", "h264", "hevc",
             "av1", "nov"]

# 动图：能当视频解码，但不该被当成"视频"去抽字幕轨。
ANIM_SRC = ["gif", "apng", "webp"]

AUDIO_SRC = ["mp3", "m4a", "aac", "wav", "wave", "flac", "ogg", "oga", "opus",
             "wma", "aiff", "aif", "aifc", "amr", "ape", "wv", "tta", "dsf",
             "dff", "dts", "ac3", "eac3", "m4r", "m4b", "caf", "au", "snd",
             "mid", "midi", "xm", "it", "s3m", "mod", "spx", "w64", "voc",
             "gsm", "mp2", "mpc", "shn"]

VIDEO_DST = ["mp4", "m4v", "mov", "mkv", "webm", "avi", "wmv", "flv", "mpeg",
             "mpg", "3gp", "ogv", "ts", "gif", "apng", "webp", "mp3", "m4a",
             "aac", "wav", "flac", "ogg", "opus"]

AUDIO_DST = ["mp3", "m4a", "aac", "wav", "flac", "ogg", "opus", "wma", "aiff",
             "m4r", "wv", "tta", "w64", "ac3", "eac3", "amr", "caf", "au",
             "mp2", "spx"]

MEDIA_OPTIONS = (
    Option("video_codec", "视频编码", "select", "auto",
           choices=(("auto", "自动"), ("libx264", "H.264"), ("libx265", "HEVC"),
                    ("libsvtav1", "AV1"), ("libvpx-vp9", "VP9"),
                    ("copy", "不重编码（直接复制流）"))),
    Option("crf", "画质(CRF)", "number", 23, min=0, max=51, step=1,
           help="越小越清晰，18-28 是常用区间"),
    Option("preset", "编码速度", "select", "medium",
           choices=(("ultrafast", "最快"), ("superfast", "很快"),
                    ("veryfast", "快"), ("faster", "较快"), ("fast", "偏快"),
                    ("medium", "均衡"), ("slow", "慢"), ("slower", "很慢"),
                    ("veryslow", "最慢/最小"))),
    Option("resolution", "分辨率", "select", "keep",
           choices=(("keep", "保持原分辨率"), ("2160", "2160p 4K"),
                    ("1440", "1440p"), ("1080", "1080p"), ("720", "720p"),
                    ("480", "480p"), ("360", "360p"))),
    Option("fps", "帧率", "number", 0, min=0, max=240, step=1,
           help="0 表示保持原帧率"),
    Option("audio_codec", "音频编码", "select", "auto",
           choices=(("auto", "自动"), ("aac", "AAC"), ("libmp3lame", "MP3"),
                    ("libopus", "Opus"), ("libvorbis", "Vorbis"),
                    ("pcm_s16le", "PCM 无损"), ("copy", "不重编码"),
                    ("none", "去掉音轨"))),
    Option("audio_bitrate", "音频码率", "select", "auto",
           choices=(("auto", "自动"), ("96k", "96 kbps"), ("128k", "128 kbps"),
                    ("192k", "192 kbps"), ("256k", "256 kbps"),
                    ("320k", "320 kbps"))),
    Option("keep_subtitles", "保留字幕轨", "bool", True),
    Option("start", "起始时间", "text", "", help="例如 00:01:30 或 90"),
    Option("duration", "时长", "text", "", help="例如 00:00:20 或 20"),
    Option("split_parts", "均分段落数", "number", 0, min=0, max=50, step=1,
           help="0 表示不拆分；大于 1 时把视频均分成 N 段"),
    Option("gif_fps", "GIF 帧率", "number", 12, min=1, max=50, step=1),
    Option("gif_width", "GIF 最大宽度", "number", 480, min=0, max=3840, step=1,
           help="0 表示保持原宽"),
    Option("gif_speed", "GIF 播放速度", "number", 1.0, min=0.1, max=8, step=0.1,
           help="大于 1 加速，小于 1 减速"),
    Option("normalize_audio", "音量归一化", "bool", False),
    Option("still_seconds", "静帧时长(秒)", "number", 5, min=0.5, max=600,
           step=0.5, help="图片转视频时这张图持续多久"),
)


# --------------------------------------------------------------------------
# FFmpeg 封装
# --------------------------------------------------------------------------

def _ffmpeg() -> str:
    from .. import env
    ff = env.find_ffmpeg()
    if not ff:
        raise RuntimeError("需要 FFmpeg。请安装：winget install Gyan.FFmpeg")
    return ff


def _ffprobe() -> str:
    from .. import env
    return env.find_ffprobe() or ""


def probe(path: Path) -> dict:
    fp = _ffprobe()
    if not fp:
        return {}
    cmd = [fp, "-v", "quiet", "-print_format", "json", "-show_format",
           "-show_streams", str(path)]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        return json.loads(r.stdout or "{}")
    except Exception:  # noqa: BLE001
        return {}


def duration_of(path: Path) -> float:
    info = probe(path)
    try:
        return float(info.get("format", {}).get("duration") or 0)
    except (TypeError, ValueError):
        return 0.0


def _run(cmd: list[str], out: Path) -> None:
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=3600,
                       errors="ignore")
    if not out.exists() or out.stat().st_size == 0:
        raise RuntimeError(f"FFmpeg 失败：{(r.stderr or '')[-600:]}")


def _time_args(opts: dict) -> list[str]:
    args: list[str] = []
    start = str(opts.get("start") or "").strip()
    dur = str(opts.get("duration") or "").strip()
    if start:
        args += ["-ss", start]
    if dur:
        args += ["-t", dur]
    return args


def _scale_filter(opts: dict) -> str:
    res = str(opts.get("resolution") or "keep")
    if res in ("", "keep"):
        return ""
    try:
        h = int(res)
    except ValueError:
        return ""
    # 保持宽高比，宽度取偶数
    return f"scale=-2:{h}"


def _fps_filter(opts: dict) -> str:
    try:
        fps = float(opts.get("fps") or 0)
    except (TypeError, ValueError):
        fps = 0
    if fps <= 0:
        return ""
    return f"fps={fps:g}"


def _vf_chain(opts: dict, extra: list[str] | None = None) -> list[str]:
    parts = [p for p in (_scale_filter(opts), _fps_filter(opts)) if p]
    if extra:
        parts += extra
    return ["-vf", ",".join(parts)] if parts else []


def _video_codec_args(dst_ext: str, opts: dict) -> list[str]:
    vc = str(opts.get("video_codec") or "auto")
    if vc == "copy":
        return ["-c:v", "copy"]
    try:
        crf = int(float(opts.get("crf", 23)))
    except (TypeError, ValueError):
        crf = 23
    preset = str(opts.get("preset") or "medium")

    if vc == "auto":
        vc = {
            "mp4": "libx264", "m4v": "libx264", "mov": "libx264",
            "mkv": "libx264", "avi": "libx264", "ts": "libx264",
            "webm": "libvpx-vp9", "ogv": "libtheora", "3gp": "libx264",
            "flv": "libx264", "wmv": "wmv2", "mpeg": "mpeg2video",
            "mpg": "mpeg2video",
        }.get(dst_ext, "libx264")

    if vc in ("libx264", "libx265"):
        args = ["-c:v", vc, "-crf", str(crf), "-preset", preset,
                "-pix_fmt", "yuv420p"]
        if dst_ext in ("mp4", "m4v", "mov"):
            args += ["-movflags", "+faststart"]
        return args
    if vc == "libsvtav1":
        return ["-c:v", "libsvtav1", "-crf", str(crf), "-preset", preset,
                "-pix_fmt", "yuv420p10le"]
    if vc == "libvpx-vp9":
        return ["-c:v", "libvpx-vp9", "-crf", str(crf), "-b:v", "0",
                "-pix_fmt", "yuv420p", "-row-mt", "1"]
    if vc == "libtheora":
        return ["-c:v", "libtheora", "-q:v", str(max(1, min(10, 10 - crf // 6)))]
    return ["-c:v", vc]


def _audio_codec_args(opts: dict) -> list[str]:
    ac = str(opts.get("audio_codec") or "auto")
    if ac == "none":
        return ["-an"]
    if ac == "copy":
        return ["-c:a", "copy"]
    br = str(opts.get("audio_bitrate") or "auto")
    args: list[str] = []
    if ac != "auto":
        args += ["-c:a", ac]
        if br != "auto":
            args += ["-b:a", br]
    elif br != "auto":
        args += ["-b:a", br]
    if opts.get("normalize_audio"):
        args += ["-af", "loudnorm=I=-16:TP=-1.5:LRA=11"]
    return args


def _subtitle_args(opts: dict, dst_ext: str) -> list[str]:
    if not opts.get("keep_subtitles", True):
        return ["-sn"]
    if dst_ext in ("mkv", "mp4", "mov", "webm"):
        return ["-c:s", "mov_text" if dst_ext in ("mp4", "mov") else "srt"]
    return []


# --------------------------------------------------------------------------
# 视频 -> 视频
# --------------------------------------------------------------------------

def convert_video(src: Path, dst: Path, opts: dict) -> None:
    dst_ext = dst.suffix.lower().lstrip(".")
    # 拆分
    try:
        parts = int(float(opts.get("split_parts") or 0))
    except (TypeError, ValueError):
        parts = 0
    if parts > 1:
        _split_video(src, dst, opts, parts)
        return

    cmd = [_ffmpeg(), "-y", "-hide_banner", "-loglevel", "error",
           *_time_args(opts), "-i", str(src)]
    cmd += _vf_chain(opts)
    cmd += _video_codec_args(dst_ext, opts)
    cmd += _audio_codec_args(opts)
    cmd += _subtitle_args(opts, dst_ext)
    cmd += [str(dst)]
    _run(cmd, dst)


def image_to_video(src: Path, dst: Path, opts: dict) -> None:
    """单张图片 -> 视频（把静帧循环成一段视频）。"""
    dst_ext = dst.suffix.lower().lstrip(".")
    try:
        secs = float(opts.get("still_seconds") or 5)
    except (TypeError, ValueError):
        secs = 5.0
    secs = max(0.5, min(600.0, secs))
    try:
        fps = float(opts.get("fps") or 0) or 25
    except (TypeError, ValueError):
        fps = 25

    cmd = [_ffmpeg(), "-y", "-hide_banner", "-loglevel", "error",
           "-loop", "1", "-framerate", f"{fps:g}", "-t", f"{secs:g}",
           "-i", str(src)]
    cmd += _vf_chain(opts)
    cmd += _video_codec_args(dst_ext, opts)
    cmd += ["-an", str(dst)]
    _run(cmd, dst)


def _split_video(src: Path, dst: Path, opts: dict, parts: int) -> None:
    total = duration_of(src)
    if total <= 0:
        raise RuntimeError("无法读取视频时长")
    seg = total / parts
    for i in range(parts):
        out = dst.with_name(f"{dst.stem}-{i + 1:02d}{dst.suffix}")
        cmd = [_ffmpeg(), "-y", "-hide_banner", "-loglevel", "error",
               "-ss", f"{i * seg:.3f}", "-t", f"{seg:.3f}", "-i", str(src)]
        cmd += _video_codec_args(dst.suffix.lower().lstrip("."), opts)
        cmd += _audio_codec_args(opts)
        cmd += [str(out)]
        _run(cmd, out)


# --------------------------------------------------------------------------
# 视频 -> 动图
# --------------------------------------------------------------------------

def video_to_gif(src: Path, dst: Path, opts: dict) -> None:
    dst_ext = dst.suffix.lower().lstrip(".")
    try:
        fps = float(opts.get("gif_fps") or 12)
    except (TypeError, ValueError):
        fps = 12
    fps = max(1, min(50, fps))
    try:
        width = int(float(opts.get("gif_width") or 480))
    except (TypeError, ValueError):
        width = 480
    try:
        speed = float(opts.get("gif_speed") or 1.0)
    except (TypeError, ValueError):
        speed = 1.0
    speed = max(0.1, min(8, speed))

    scale = f"scale={width}:-1:flags=lanczos" if width > 0 else "scale=iw:-1:flags=lanczos"
    base = f"fps={fps * speed:g}"
    if dst_ext == "gif":
        # 两遍法：先生成调色板，再量化，画质明显更好
        filters = (f"{base},{scale},split[a][b];"
                   f"[a]palettegen=max_colors=256:stats_mode=diff[p];"
                   f"[b][p]paletteuse=dither=bayer:bayer_scale=5")
        cmd = [_ffmpeg(), "-y", "-hide_banner", "-loglevel", "error",
               *_time_args(opts), "-i", str(src),
               "-filter_complex", filters, "-loop", "0", str(dst)]
        _run(cmd, dst)
        return
    if dst_ext == "apng":
        cmd = [_ffmpeg(), "-y", "-hide_banner", "-loglevel", "error",
               *_time_args(opts), "-i", str(src),
               "-vf", f"{base},{scale}", "-f", "apng", "-plays", "0", str(dst)]
        _run(cmd, dst)
        return
    if dst_ext == "webp":
        cmd = [_ffmpeg(), "-y", "-hide_banner", "-loglevel", "error",
               *_time_args(opts), "-i", str(src),
               "-vf", f"{base},{scale}", "-c:v", "libwebp", "-lossless", "0",
               "-q:v", "75", "-loop", "0", "-an", str(dst)]
        _run(cmd, dst)
        return
    raise RuntimeError(f"不支持输出为 {dst_ext}")


# --------------------------------------------------------------------------
# 视频 -> 音频
# --------------------------------------------------------------------------

def video_to_audio(src: Path, dst: Path, opts: dict) -> None:
    dst_ext = dst.suffix.lower().lstrip(".")
    cmd = [_ffmpeg(), "-y", "-hide_banner", "-loglevel", "error",
           *_time_args(opts), "-i", str(src), "-vn"]
    ac = str(opts.get("audio_codec") or "auto")
    codec = _audio_codec_for(dst_ext, ac)
    cmd += ["-c:a", codec]
    br = str(opts.get("audio_bitrate") or "auto")
    if br != "auto" and codec not in ("pcm_s16le", "flac", "alac"):
        cmd += ["-b:a", br]
    if opts.get("normalize_audio"):
        cmd += ["-af", "loudnorm=I=-16:TP=-1.5:LRA=11"]
    cmd += [str(dst)]
    _run(cmd, dst)


def _audio_codec_for(ext: str, requested: str = "auto") -> str:
    if requested not in ("auto", "copy", "none"):
        return requested
    return {
        "mp3": "libmp3lame", "m4a": "aac", "m4r": "aac", "m4b": "aac",
        "aac": "aac", "wav": "pcm_s16le", "wave": "pcm_s16le",
        "flac": "flac", "ogg": "libvorbis", "oga": "libvorbis",
        "opus": "libopus", "wma": "wmav2", "aiff": "pcm_s16be",
        "aif": "pcm_s16be", "aifc": "pcm_s16be", "wv": "wavpack",
        "tta": "tta", "w64": "pcm_s16le", "ac3": "ac3", "eac3": "eac3",
        "amr": "libopencore_amrnb", "caf": "pcm_s16le", "au": "pcm_s16be",
        "mp2": "mp2", "spx": "libspeex",
    }.get(ext, "aac")


# --------------------------------------------------------------------------
# 音频 -> 音频
# --------------------------------------------------------------------------

def convert_audio(src: Path, dst: Path, opts: dict) -> None:
    dst_ext = dst.suffix.lower().lstrip(".")
    cmd = [_ffmpeg(), "-y", "-hide_banner", "-loglevel", "error",
           *_time_args(opts), "-i", str(src), "-vn"]
    codec = _audio_codec_for(dst_ext, str(opts.get("audio_codec") or "auto"))
    cmd += ["-c:a", codec]
    br = str(opts.get("audio_bitrate") or "auto")
    if br != "auto" and codec not in ("pcm_s16le", "pcm_s16be", "flac", "alac",
                                      "tta", "wavpack"):
        cmd += ["-b:a", br]
    if opts.get("normalize_audio"):
        cmd += ["-af", "loudnorm=I=-16:TP=-1.5:LRA=11"]
    cmd += [str(dst)]
    _run(cmd, dst)


# --------------------------------------------------------------------------
# 图片序列 -> 视频
# --------------------------------------------------------------------------

def images_to_video(src: Path, dst: Path, opts: dict) -> None:
    """把图片当序列帧合成视频。src 是一张图时按单帧处理。"""
    try:
        fps = float(opts.get("fps") or 24)
    except (TypeError, ValueError):
        fps = 24
    fps = fps or 24
    cmd = [_ffmpeg(), "-y", "-hide_banner", "-loglevel", "error",
           "-loop", "1", "-framerate", str(fps), "-i", str(src),
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-t", "3",
           "-movflags", "+faststart", str(dst)]
    _run(cmd, dst)


# --------------------------------------------------------------------------
# 视频 -> 图片（取一帧 / 抽帧序列）
# --------------------------------------------------------------------------

def video_to_image(src: Path, dst: Path, opts: dict) -> None:
    from .image import convert_image
    dst_ext = dst.suffix.lower().lstrip(".")
    start = str(opts.get("start") or "").strip() or "00:00:01"
    tmp = dst.with_suffix(".filee-tmp.png")
    cmd = [_ffmpeg(), "-y", "-hide_banner", "-loglevel", "error",
           "-ss", start, "-i", str(src), "-frames:v", "1", str(tmp)]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if not tmp.exists():
        # 视频太短，退回第一帧
        cmd = [_ffmpeg(), "-y", "-hide_banner", "-loglevel", "error",
               "-i", str(src), "-frames:v", "1", str(tmp)]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if not tmp.exists():
        raise RuntimeError(f"抽帧失败：{(r.stderr or '')[-300:]}")
    try:
        convert_image(tmp, dst, opts)
    finally:
        tmp.unlink(missing_ok=True)


# --------------------------------------------------------------------------
# 视频 -> 字幕文件
# --------------------------------------------------------------------------

def video_to_subtitle(src: Path, dst: Path, opts: dict) -> None:
    cmd = [_ffmpeg(), "-y", "-hide_banner", "-loglevel", "error",
           "-i", str(src), "-map", "0:s:0", str(dst)]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
    if not dst.exists() or dst.stat().st_size == 0:
        raise RuntimeError(f"视频里没有字幕轨：{(r.stderr or '')[-300:]}")


# --------------------------------------------------------------------------
# 视频 -> PDF（每页一帧，做成联系表）
# --------------------------------------------------------------------------

def video_to_pdf(src: Path, dst: Path, opts: dict) -> None:
    import pymupdf
    total = duration_of(src)
    n = 12 if total <= 0 else max(1, min(24, int(total // 5) or 1))
    tmpdir = dst.parent / f".filee-vid-{dst.stem}"
    tmpdir.mkdir(parents=True, exist_ok=True)
    try:
        frames = []
        for i in range(n):
            t = (total * (i + 0.5) / n) if total > 0 else 0
            out = tmpdir / f"f{i:03d}.png"
            cmd = [_ffmpeg(), "-y", "-hide_banner", "-loglevel", "error",
                   "-ss", f"{t:.3f}", "-i", str(src), "-frames:v", "1",
                   "-vf", "scale=-2:360", str(out)]
            subprocess.run(cmd, capture_output=True, timeout=300)
            if out.exists():
                frames.append(out)
        if not frames:
            raise RuntimeError("没有抽出任何帧")
        from .image import image_to_pdf_bytes
        image_to_pdf_bytes(frames, dst, opts)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


# --------------------------------------------------------------------------
# 音频 -> 图片（波形图）
# --------------------------------------------------------------------------

def audio_to_image(src: Path, dst: Path, opts: dict) -> None:
    from .image import convert_image
    tmp = dst.with_suffix(".filee-tmp.png")
    cmd = [_ffmpeg(), "-y", "-hide_banner", "-loglevel", "error",
           "-i", str(src), "-filter_complex",
           "showwavespic=s=1600x400:colors=0x6c5ce7", "-frames:v", "1", str(tmp)]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if not tmp.exists():
        raise RuntimeError(f"生成波形失败：{(r.stderr or '')[-300:]}")
    try:
        convert_image(tmp, dst, opts)
    finally:
        tmp.unlink(missing_ok=True)


# --------------------------------------------------------------------------
# 注册
# --------------------------------------------------------------------------

_ANIM = ["gif", "apng", "webp"]
_BITMAP = ["png", "jpg", "jpeg", "bmp", "tif", "tiff", "webp", "avif", "heic"]
_AUDIO_OUT = ["mp3", "m4a", "aac", "wav", "flac", "ogg", "opus", "wma", "aiff",
              "m4r", "wv", "tta", "w64", "ac3", "eac3", "amr", "caf", "au",
              "mp2", "spx"]

# 视频 -> 视频（排除动图和音频目标）
_VIDEO_OUT = [f for f in VIDEO_DST if f not in _ANIM and f not in _AUDIO_OUT]

converter(VIDEO_SRC, _VIDEO_OUT, engine="ffmpeg", cost=2.0,
          label="视频转码", options=MEDIA_OPTIONS)(convert_video)

converter(VIDEO_SRC, _ANIM, engine="ffmpeg", cost=2.0,
          label="视频 → 动图", options=MEDIA_OPTIONS)(video_to_gif)

converter(VIDEO_SRC, _AUDIO_OUT, engine="ffmpeg", cost=2.0,
          label="视频 → 音频（抽音轨）", options=MEDIA_OPTIONS)(video_to_audio)

converter(VIDEO_SRC, _BITMAP, engine="ffmpeg", cost=2.0,
          label="视频 → 图片（抽帧）", options=MEDIA_OPTIONS)(video_to_image)

converter(ANIM_SRC, _VIDEO_OUT + _ANIM, engine="ffmpeg", cost=2.5,
          label="动图 → 视频/动图", options=MEDIA_OPTIONS)(convert_video)

# 图片 -> 视频（静帧循环）
_STILL_SRC = ["png", "jpg", "jpeg", "bmp", "tif", "tiff", "webp", "avif",
              "heic", "heif", "gif"]
converter(_STILL_SRC, _VIDEO_OUT, engine="ffmpeg", cost=2.5,
          label="图片 → 视频（静帧）", options=MEDIA_OPTIONS)(image_to_video)

converter(VIDEO_SRC, ["srt", "ass", "vtt"], engine="ffmpeg", cost=2.0,
          label="视频 → 字幕", options=MEDIA_OPTIONS)(video_to_subtitle)

converter(VIDEO_SRC, ["pdf"], engine="ffmpeg", cost=3.0,
          label="视频 → PDF 联系表", options=MEDIA_OPTIONS)(video_to_pdf)

converter(AUDIO_SRC, _AUDIO_OUT, engine="ffmpeg", cost=1.5,
          label="音频转码", options=MEDIA_OPTIONS)(convert_audio)

converter(AUDIO_SRC, _BITMAP, engine="ffmpeg", cost=2.0,
          label="音频 → 波形图", options=MEDIA_OPTIONS)(audio_to_image)

converter(AUDIO_SRC, ["pdf"], engine="ffmpeg", cost=2.5,
          label="音频 → PDF 波形", options=MEDIA_OPTIONS)(
    lambda src, dst, opts: _audio_to_pdf(src, dst, opts))


def _audio_to_pdf(src: Path, dst: Path, opts: dict) -> None:
    tmp = dst.with_suffix(".filee-tmp.png")
    audio_to_image(src, tmp, opts)
    try:
        from .image import image_to_pdf_bytes
        image_to_pdf_bytes([tmp], dst, opts)
    finally:
        tmp.unlink(missing_ok=True)


def audio_to_video(src: Path, dst: Path, opts: dict) -> None:
    cmd = [_ffmpeg(), "-y", "-hide_banner", "-loglevel", "error",
           "-f", "lavfi", "-i", "color=c=black:s=1280x720:r=10",
           "-i", str(src), "-shortest",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
           "-movflags", "+faststart", str(dst)]
    _run(cmd, dst)


# 音频 -> 视频（加一张静态封面）
converter(AUDIO_SRC, ["mp4", "mkv", "webm"], engine="ffmpeg", cost=3.0,
          label="音频 → 视频", options=MEDIA_OPTIONS)(audio_to_video)
