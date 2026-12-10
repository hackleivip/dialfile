"""端到端测试：生成样本 -> 跑转换 -> 报告结果。

    python tests/e2e.py
"""

from __future__ import annotations

import json
import shutil
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from filee.engines import load_all  # noqa: E402
from filee.registry import registry  # noqa: E402
SAMPLES = ROOT / "samples"
OUT = ROOT / "tests" / "out"


# --------------------------------------------------------------------------
# 样本生成
# --------------------------------------------------------------------------

def make_samples() -> dict[str, Path]:
    if SAMPLES.exists():
        shutil.rmtree(SAMPLES, ignore_errors=True)
    SAMPLES.mkdir(parents=True)
    s: dict[str, Path] = {}

    # --- 图片 ---
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (320, 200), "#6c5ce7")
    d = ImageDraw.Draw(im)
    d.rectangle([40, 40, 280, 160], fill="#ffffff")
    d.ellipse([90, 60, 230, 140], fill="#ff7a59")
    im.save(SAMPLES / "photo.png")
    s["png"] = SAMPLES / "photo.png"
    im.save(SAMPLES / "photo.jpg", quality=92)
    s["jpg"] = SAMPLES / "photo.jpg"
    rgba = Image.new("RGBA", (160, 160), (0, 0, 0, 0))
    ImageDraw.Draw(rgba).ellipse([20, 20, 140, 140], fill=(255, 0, 80, 255))
    rgba.save(SAMPLES / "logo.png")
    s["rgba_png"] = SAMPLES / "logo.png"
    # 动图
    frames = [Image.new("RGB", (80, 80), c) for c in
              ("#ff0000", "#00ff00", "#0000ff", "#ffff00")]
    frames[0].save(SAMPLES / "anim.gif", save_all=True, append_images=frames[1:],
                   duration=120, loop=0)
    s["gif"] = SAMPLES / "anim.gif"

    # --- SVG ---
    (SAMPLES / "shape.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200">'
        '<rect x="10" y="10" width="180" height="180" fill="#3498db"/>'
        '<circle cx="100" cy="100" r="60" fill="#fff"/>'
        '<line x1="10" y1="10" x2="190" y2="190" stroke="#e74c3c" '
        'stroke-width="6"/></svg>', encoding="utf-8")
    s["svg"] = SAMPLES / "shape.svg"

    # --- 文本 / Markdown ---
    (SAMPLES / "doc.md").write_text(
        "# 标题一\n\n这是一段中文正文，用于验证 CJK 渲染。\n\n"
        "## 标题二\n\n- 列表项 A\n- 列表项 B\n\n"
        "```python\nprint('hello')\n```\n\n> 引用文字\n", encoding="utf-8")
    s["md"] = SAMPLES / "doc.md"
    (SAMPLES / "note.txt").write_text(
        "纯文本测试\n第二行\n第三行 with English\n", encoding="utf-8")
    s["txt"] = SAMPLES / "note.txt"
    (SAMPLES / "page.html").write_text(
        "<!doctype html><meta charset='utf-8'><h1>HTML 标题</h1>"
        "<p>段落文字</p><table><tr><th>列A</th><th>列B</th></tr>"
        "<tr><td>1</td><td>2</td></tr><tr><td>3</td><td>4</td></tr></table>",
        encoding="utf-8")
    s["html"] = SAMPLES / "page.html"
    (SAMPLES / "paper.tex").write_text(
        r"""\documentclass{article}
\usepackage[utf8]{inputenc}
\title{LaTeX 测试}
\begin{document}
\maketitle
\section{第一节}
这是中文正文。
\subsection{小节}
\textbf{粗体} 与 \textit{斜体}。
\begin{itemize}
\item 项目一
\item 项目二
\end{itemize}
\end{document}
""", encoding="utf-8")
    s["tex"] = SAMPLES / "paper.tex"

    # --- 数据 ---
    (SAMPLES / "data.json").write_text(json.dumps([
        {"name": "张三", "age": 30, "city": "北京"},
        {"name": "李四", "age": 25, "city": "上海"},
    ], ensure_ascii=False, indent=2), encoding="utf-8")
    s["json"] = SAMPLES / "data.json"
    (SAMPLES / "data.yaml").write_text(
        "items:\n  - name: 王五\n    age: 41\n  - name: 赵六\n    age: 33\n",
        encoding="utf-8")
    s["yaml"] = SAMPLES / "data.yaml"
    (SAMPLES / "table.csv").write_text(
        "姓名,年龄,城市\n张三,30,北京\n李四,25,上海\n王五,41,广州\n",
        encoding="utf-8-sig")
    s["csv"] = SAMPLES / "table.csv"

    # --- 表格 ---
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.append(["姓名", "年龄", "城市"])
    ws.append(["张三", 30, "北京"])
    ws.append(["李四", 25, "上海"])
    ws.append(["王五", 41, "广州"])
    wb.save(SAMPLES / "book.xlsx")
    s["xlsx"] = SAMPLES / "book.xlsx"

    # --- Word ---
    from docx import Document
    doc = Document()
    doc.add_heading("Word 测试文档", level=1)
    doc.add_paragraph("这是第一段中文内容。")
    doc.add_paragraph("第二段 with English text.")
    t = doc.add_table(rows=3, cols=3)
    for i, row in enumerate([["列A", "列B", "列C"], ["1", "2", "3"], ["4", "5", "6"]]):
        for j, v in enumerate(row):
            t.cell(i, j).text = v
    doc.save(SAMPLES / "report.docx")
    s["docx"] = SAMPLES / "report.docx"

    # --- 幻灯片 ---
    from pptx import Presentation
    prs = Presentation()
    sl = prs.slides.add_slide(prs.slide_layouts[1])
    sl.shapes.title.text = "幻灯片标题"
    sl.placeholders[1].text_frame.text = "要点一"
    prs.save(SAMPLES / "deck.pptx")
    s["pptx"] = SAMPLES / "deck.pptx"

    # --- 字幕 ---
    (SAMPLES / "sub.srt").write_text(
        "1\n00:00:01,000 --> 00:00:03,500\n第一条字幕\n\n"
        "2\n00:00:04,000 --> 00:00:06,000\n第二条字幕\n\n", encoding="utf-8")
    s["srt"] = SAMPLES / "sub.srt"

    # --- PDF（用 reportlab）---
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.pdfgen import canvas as rlcanvas
    try:
        pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
        font = "STSong-Light"
    except Exception:  # noqa: BLE001
        font = "Helvetica"
    c = rlcanvas.Canvas(str(SAMPLES / "sample.pdf"))
    c.setFont(font, 22)
    c.drawString(72, 720, "PDF 测试文档")
    c.setFont(font, 13)
    c.drawString(72, 690, "第一行内容")
    c.drawString(72, 668, "第二行内容")
    c.showPage()
    c.setFont(font, 13)
    c.drawString(72, 720, "第二页内容")
    c.showPage()
    c.save()
    s["pdf"] = SAMPLES / "sample.pdf"

    # --- 3D 模型 ---
    (SAMPLES / "cube.obj").write_text(
        "# 立方体\n"
        "v 0 0 0\nv 1 0 0\nv 1 1 0\nv 0 1 0\n"
        "v 0 0 1\nv 1 0 1\nv 1 1 1\nv 0 1 1\n"
        "f 1 2 3 4\nf 5 8 7 6\nf 1 5 6 2\n"
        "f 2 6 7 3\nf 3 7 8 4\nf 4 8 5 1\n", encoding="utf-8")
    s["obj"] = SAMPLES / "cube.obj"

    # --- 地理 ---
    (SAMPLES / "places.geojson").write_text(json.dumps({
        "type": "FeatureCollection",
        "features": [
            {"type": "Feature", "properties": {"name": "北京"},
             "geometry": {"type": "Point", "coordinates": [116.4, 39.9]}},
            {"type": "Feature", "properties": {"name": "上海"},
             "geometry": {"type": "Point", "coordinates": [121.5, 31.2]}},
            {"type": "Feature", "properties": {"name": "路线"},
             "geometry": {"type": "LineString",
                          "coordinates": [[116.4, 39.9], [121.5, 31.2]]}},
        ]}, ensure_ascii=False), encoding="utf-8")
    s["geojson"] = SAMPLES / "places.geojson"

    # --- CAD ---
    (SAMPLES / "plan.dxf").write_text(
        "0\nSECTION\n2\nENTITIES\n"
        "0\nLINE\n8\n0\n10\n0.0\n20\n0.0\n11\n100.0\n21\n0.0\n"
        "0\nLINE\n8\n0\n10\n100.0\n20\n0.0\n11\n100.0\n21\n80.0\n"
        "0\nLINE\n8\n0\n10\n100.0\n20\n80.0\n11\n0.0\n21\n80.0\n"
        "0\nLINE\n8\n0\n10\n0.0\n20\n80.0\n11\n0.0\n21\n0.0\n"
        "0\nCIRCLE\n8\n0\n10\n50.0\n20\n40.0\n40\n20.0\n"
        "0\nTEXT\n8\n0\n10\n10.0\n20\n90.0\n40\n5.0\n1\nCAD TEST\n"
        "0\nENDSEC\n0\nEOF\n", encoding="utf-8")
    s["dxf"] = SAMPLES / "plan.dxf"

    (SAMPLES / "toolpath.gcode").write_text(
        "G21\nG90\nG0 X0 Y0\nG1 X50 Y0 F1000\nG1 X50 Y50\n"
        "G1 X0 Y50\nG1 X0 Y0\nG0 X25 Y25\nG1 X25 Y75\n", encoding="utf-8")
    s["gcode"] = SAMPLES / "toolpath.gcode"

    # --- 调色板 ---
    (SAMPLES / "colors.gpl").write_text(
        "GIMP Palette\nName: Test\nColumns: 16\n#\n"
        "255 0 0\t#FF0000\n0 255 0\t#00FF00\n0 0 255\t#0000FF\n"
        "255 255 0\t#FFFF00\n108 92 231\t#6C5CE7\n", encoding="utf-8")
    s["gpl"] = SAMPLES / "colors.gpl"

    # --- 压缩包 ---
    import zipfile
    with zipfile.ZipFile(SAMPLES / "bundle.zip", "w") as zf:
        zf.write(SAMPLES / "note.txt", "note.txt")
        zf.write(SAMPLES / "table.csv", "table.csv")
    s["zip"] = SAMPLES / "bundle.zip"

    # --- 字体 ---
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.ttGlyphPen import TTGlyphPen

    def glyph(pts):
        pen = TTGlyphPen(None)
        pen.moveTo(pts[0])
        for p in pts[1:]:
            pen.lineTo(p)
        pen.closePath()
        return pen.glyph()

    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder([".notdef", "A", "B"])
    fb.setupCharacterMap({65: "A", 66: "B"})
    fb.setupGlyf({
        ".notdef": glyph([(100, 0), (100, 700), (600, 700), (600, 0)]),
        "A": glyph([(100, 0), (500, 800), (900, 0)]),
        "B": glyph([(100, 0), (100, 800), (700, 800), (700, 0)]),
    })
    fb.setupHorizontalMetrics({"A": (900, 100), "B": (800, 100),
                               ".notdef": (500, 0)})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": "FileeTest", "styleName": "Regular"})
    fb.setupOS2(sTypoAscender=800, sTypoDescender=-200, usWinAscent=800,
                usWinDescent=200)
    fb.setupPost()
    fb.save(str(SAMPLES / "test.ttf"))
    s["ttf"] = SAMPLES / "test.ttf"

    # --- 音视频 ---
    import subprocess
    from filee import env
    ff = env.find_ffmpeg()
    if ff:
        subprocess.run([ff, "-y", "-f", "lavfi", "-i", "testsrc=d=2:s=320x240:r=15",
                        "-f", "lavfi", "-i", "sine=f=440:d=2",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                        "-shortest", str(SAMPLES / "clip.mp4")],
                       capture_output=True, timeout=180)
        if (SAMPLES / "clip.mp4").exists():
            s["mp4"] = SAMPLES / "clip.mp4"
        subprocess.run([ff, "-y", "-f", "lavfi", "-i", "sine=f=440:d=2",
                        str(SAMPLES / "tone.wav")], capture_output=True, timeout=120)
        if (SAMPLES / "tone.wav").exists():
            s["wav"] = SAMPLES / "tone.wav"

    return s


# --------------------------------------------------------------------------
# 测试用例
# --------------------------------------------------------------------------

CASES = [
    # 图片
    ("png", "webp", {}), ("png", "jpg", {}), ("png", "avif", {}),
    ("png", "heic", {}), ("png", "ico", {}), ("png", "tiff", {}),
    ("png", "bmp", {}), ("png", "gif", {}), ("png", "pdf", {}),
    ("png", "png", {"resize": "width", "resize_value": 160}),
    ("jpg", "png", {}), ("jpg", "webp", {"quality": 60}),
    ("rgba_png", "jpg", {"background": "#ffffff"}),
    ("gif", "webp", {}), ("gif", "apng", {}),
    # 矢量
    ("svg", "png", {}), ("svg", "pdf", {}), ("svg", "svgz", {}),
    ("svg", "dxf", {}),
    # 文本
    ("md", "html", {}), ("md", "docx", {}), ("md", "pdf", {}),
    ("md", "txt", {}), ("md", "rst", {}), ("md", "tex", {}),
    ("md", "org", {}), ("md", "epub", {}),
    ("txt", "pdf", {}), ("txt", "docx", {}), ("txt", "html", {}),
    ("html", "md", {}), ("html", "docx", {}), ("html", "xlsx", {}),
    ("tex", "html", {}), ("tex", "md", {}),
    # 数据
    ("json", "csv", {}), ("json", "yaml", {}), ("json", "toml", {}),
    ("json", "xml", {}), ("json", "xlsx", {}), ("json", "jsonl", {}),
    ("yaml", "json", {}), ("csv", "json", {}), ("csv", "xlsx", {}),
    ("csv", "html", {}), ("csv", "md", {}),
    # 表格
    ("xlsx", "csv", {}), ("xlsx", "json", {}), ("xlsx", "html", {}),
    ("xlsx", "pdf", {}), ("xlsx", "ods", {}),
    # 文档
    ("docx", "pdf", {}), ("docx", "txt", {}), ("docx", "md", {}),
    ("docx", "html", {}), ("docx", "xlsx", {}),
    # 演示文稿
    ("pptx", "txt", {}), ("pptx", "md", {}), ("pptx", "docx", {}),
    # PDF
    ("pdf", "png", {}), ("pdf", "txt", {}), ("pdf", "md", {}),
    ("pdf", "html", {}), ("pdf", "docx", {}), ("pdf", "cbz", {}),
    ("pdf", "svg", {}), ("pdf", "xlsx", {}),
    ("pdf", "pdf", {"compress": "garbage"}),
    ("pdf", "pdf", {"pages": "1"}),
    ("pdf", "pdf", {"split_mode": "each"}),    # 字幕
    ("srt", "vtt", {}), ("srt", "ass", {}), ("srt", "lrc", {}),
    ("srt", "smi", {}), ("srt", "ttml", {}), ("srt", "txt", {}),
    # 3D
    ("obj", "stl", {}), ("obj", "glb", {}), ("obj", "ply", {}),
    ("obj", "3mf", {}), ("obj", "gltf", {}), ("obj", "off", {}),
    ("obj", "png", {}), ("obj", "svg", {}),
    # 地理
    ("geojson", "kml", {}), ("geojson", "gpx", {}), ("geojson", "csv", {}),
    ("geojson", "shp", {}), ("geojson", "svg", {}), ("geojson", "html", {}),
    # CAD
    ("dxf", "svg", {}), ("dxf", "png", {}), ("dxf", "pdf", {}),
    ("dxf", "dxf", {}), ("gcode", "svg", {}), ("gcode", "png", {}),
    # 调色板
    ("gpl", "act", {}), ("gpl", "hex", {}), ("gpl", "png", {}),
    ("gpl", "json", {}), ("gpl", "svg", {}),
    # 压缩包
    ("zip", "7z", {}), ("zip", "tar", {}), ("zip", "tar.gz", {}),
    ("zip", "iso", {}), ("zip", "dir", {}),
    # 字体
    ("ttf", "woff", {}), ("ttf", "woff2", {}), ("ttf", "otf", {}),
    ("ttf", "svg", {}), ("ttf", "png", {}),
    # 音视频
    ("mp4", "webm", {}), ("mp4", "gif", {}), ("mp4", "mp3", {}),
    ("mp4", "png", {}), ("mp4", "avi", {}),
    ("wav", "mp3", {}), ("wav", "flac", {}), ("wav", "ogg", {}),
    ("wav", "png", {}),
]


def run() -> int:
    load_all()
    print(f"注册表：{len(registry.formats())} 种格式，"
          f"{registry.edge_count():,} 条边\n")

    samples = make_samples()
    print(f"生成样本 {len(samples)} 个\n")

    if OUT.exists():
        shutil.rmtree(OUT, ignore_errors=True)
    OUT.mkdir(parents=True)

    passed = failed = skipped = 0
    failures: list[tuple[str, str, str]] = []

    for src_ext, dst_ext, opts in CASES:
        src = samples.get(src_ext)
        label = f"{src_ext} → {dst_ext}"
        if src is None:
            print(f"  SKIP  {label}  (无样本)")
            skipped += 1
            continue
        if registry.plan(src_ext, dst_ext) is None:
            print(f"  SKIP  {label}  (无路线)")
            skipped += 1
            continue
        stem = f"{src_ext}_to_{dst_ext}" + (
            "_" + "_".join(f"{k}{v}" for k, v in opts.items()) if opts else "")
        dst = OUT / f"{stem}.{dst_ext}"
        # 这些目标产出的是多个文件或目录，成功条件是"产物存在"而非单一文件
        multi = (opts.get("split_mode") not in (None, "none")
                 or dst_ext in ("dir", "folder"))
        try:
            edges = registry.plan(src_ext, dst_ext)
            cur = src
            for i, e in enumerate(edges):
                nxt = dst if i == len(edges) - 1 else OUT / f".tmp{i}.{e.dst}"
                e.fn(cur, nxt, opts)
                cur = nxt
            if multi:
                produced = (list(OUT.glob(f"{stem}*"))
                            + list(OUT.glob(f"{dst.stem}-*"))
                            + list(OUT.glob(f"{dst.stem}/**/*")))
                if not produced:
                    raise RuntimeError("没有产出任何文件")
                total = sum(p.stat().st_size for p in produced if p.is_file())
                print(f"  OK    {label:24s} {fmt_size(total):>10s}  "
                      f"[{edges[0].engine}] {len(produced)} 个产物")
                passed += 1
                continue
            if not dst.exists() or dst.stat().st_size == 0:
                raise RuntimeError("没有产出文件")
            size = dst.stat().st_size
            print(f"  OK    {label:24s} {fmt_size(size):>10s}  "
                  f"[{edges[0].engine}]")
            passed += 1
        except Exception as exc:  # noqa: BLE001
            msg = f"{type(exc).__name__}: {exc}"
            print(f"  FAIL  {label:24s} {msg[:90]}")
            failures.append((label, msg, traceback.format_exc()))
            failed += 1

    print(f"\n{'=' * 62}")
    print(f"  通过 {passed} · 失败 {failed} · 跳过 {skipped} "
          f"· 共 {len(CASES)}")
    print(f"{'=' * 62}")

    if failures:
        print("\n失败详情：")
        for label, msg, tb in failures:
            print(f"\n--- {label} ---\n{msg}")
            if "--verbose" in sys.argv:
                print(tb)

    return 1 if failed else 0


def fmt_size(n: int) -> str:
    for u in ("B", "KB", "MB"):
        if n < 1024:
            return f"{n:.0f} {u}" if u == "B" else f"{n:.1f} {u}"
        n /= 1024
    return f"{n:.1f} GB"


if __name__ == "__main__":
    sys.exit(run())
