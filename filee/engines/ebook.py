"""电子书引擎：EPUB / MOBI / AZW3 / FB2 / CBZ / CBR / TXTZ / HTMLZ。"""

from __future__ import annotations

import html as _html
import io
import re
import zipfile
from pathlib import Path

from ..registry import Option, converter

EBOOK_OPTIONS = (
    Option("title", "书名", "text", "", help="留空用文件名"),
    Option("author", "作者", "text", ""),
    Option("language", "语言", "text", "zh"),
    Option("cover", "封面图片", "bool", True, help="输出 EPUB 时保留封面"),
    Option("toc", "生成目录", "bool", True),
)

EBOOK_SRC = ["epub", "kepub", "mobi", "azw", "azw3", "azw4", "fb2", "fbz",
             "cbz", "cbr", "cb7", "cbt", "htmlz", "txtz", "lit", "lrf", "pdb",
             "prc", "chm"]
EBOOK_DST = ["epub", "txt", "html", "htm", "md", "markdown", "docx", "pdf",
             "kepub"]


# --------------------------------------------------------------------------
# 统一读取：把电子书变成 (metadata, [html 章节])
# --------------------------------------------------------------------------

def read_ebook(path: Path, opts: dict | None = None):
    ext = path.suffix.lower().lstrip(".")
    if ext in ("epub", "kepub"):
        return _read_epub(path)
    if ext in ("mobi", "azw", "azw3", "azw4", "prc"):
        return _read_mobi(path)
    if ext in ("fb2", "fbz"):
        return _read_fb2(path)
    if ext in ("cbz", "cbr", "cb7", "cbt"):
        return _read_comic(path)
    if ext == "htmlz":
        return _read_htmlz(path)
    if ext == "txtz":
        return _read_txtz(path)
    if ext in ("lit", "lrf", "pdb", "chm"):
        return _read_legacy(path)
    raise RuntimeError(f"不支持读取 {ext}")


def _read_epub(path: Path):
    from bs4 import BeautifulSoup
    meta = {"title": path.stem, "author": "", "language": "zh"}
    chapters: list[tuple[str, str]] = []
    with zipfile.ZipFile(path) as zf:
        # 元数据
        try:
            opf = next(n for n in zf.namelist() if n.lower().endswith(".opf"))
            soup = BeautifulSoup(zf.read(opf), "lxml-xml")
            t = soup.find("dc:title") or soup.find("title")
            if t and t.get_text(strip=True):
                meta["title"] = t.get_text(strip=True)
            a = soup.find("dc:creator") or soup.find("creator")
            if a and a.get_text(strip=True):
                meta["author"] = a.get_text(strip=True)
            lang = soup.find("dc:language")
            if lang and lang.get_text(strip=True):
                meta["language"] = lang.get_text(strip=True)
        except StopIteration:
            pass
        # 章节：按 OPF 的 spine 顺序
        order: list[str] = []
        try:
            opf = next(n for n in zf.namelist() if n.lower().endswith(".opf"))
            base = opf.rsplit("/", 1)[0] if "/" in opf else ""
            soup = BeautifulSoup(zf.read(opf), "lxml-xml")
            manifest = {}
            for item in soup.find_all("item"):
                manifest[item.get("id")] = item.get("href")
            for ref in soup.find_all("itemref"):
                href = manifest.get(ref.get("idref"))
                if not href:
                    continue
                full = f"{base}/{href}" if base else href
                # 规范化路径
                parts = []
                for seg in full.split("/"):
                    if seg == "..":
                        if parts:
                            parts.pop()
                    elif seg and seg != ".":
                        parts.append(seg)
                order.append("/".join(parts))
        except Exception:  # noqa: BLE001
            order = []

        names = zf.namelist()
        if not order:
            order = [n for n in names
                     if n.lower().endswith((".xhtml", ".html", ".htm"))]
        for n in order:
            try:
                raw = zf.read(n)
            except KeyError:
                continue
            soup = BeautifulSoup(raw, "lxml")
            title = ""
            h = soup.find(["h1", "h2", "title"])
            if h:
                title = h.get_text(strip=True)
            body = soup.body or soup
            chapters.append((title, str(body)))
    if not chapters:
        chapters = [("", "<p>（空电子书）</p>")]
    return meta, chapters


def _read_mobi(path: Path):
    """MOBI/AZW：用 mobi 库（可选），没有则用简易解析。"""
    try:
        import mobi  # type: ignore
        tmpdir, html_path = mobi.extract(str(path))
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(Path(html_path).read_bytes(), "lxml")
        title = ""
        h = soup.find(["h1", "title"])
        if h:
            title = h.get_text(strip=True)
        body = soup.body or soup
        return ({"title": title or path.stem, "author": "", "language": "zh"},
                [(title, str(body))])
    except ImportError:
        pass
    # 简易解析：MOBI 里的 HTML 通常是压缩或未压缩的文本块
    data = path.read_bytes()
    text = _extract_html_from_mobi(data)
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(text, "lxml")
    body = soup.body or soup
    return ({"title": path.stem, "author": "", "language": "zh"},
            [("", str(body))])


def _extract_html_from_mobi(data: bytes) -> str:
    # 找 <html 或 <body 起点
    for marker in (b"<html", b"<body", b"<!DOCTYPE"):
        i = data.find(marker)
        if i >= 0:
            chunk = data[i:i + 8_000_000]
            try:
                return chunk.decode("utf-8", "ignore")
            except Exception:  # noqa: BLE001
                continue
    return data.decode("utf-8", "ignore")


def _read_fb2(path: Path):
    from bs4 import BeautifulSoup
    if path.suffix.lower() == ".fbz":
        with zipfile.ZipFile(path) as zf:
            name = next((n for n in zf.namelist() if n.lower().endswith(".fb2")),
                        None)
            if not name:
                raise RuntimeError("FBZ 里没有找到 .fb2")
            raw = zf.read(name)
    else:
        raw = path.read_bytes()
    soup = BeautifulSoup(raw, "lxml-xml")
    meta = {"title": path.stem, "author": "", "language": "zh"}
    t = soup.find("book-title")
    if t and t.get_text(strip=True):
        meta["title"] = t.get_text(strip=True)
    a = soup.find("author")
    if a:
        first = a.find("first-name")
        last = a.find("last-name")
        meta["author"] = " ".join(x.get_text(strip=True)
                                  for x in (first, last) if x)
    chapters = []
    for sec in soup.find_all("section"):
        title_el = sec.find("title", recursive=False)
        title = title_el.get_text(" ", strip=True) if title_el else ""
        paras = [f"<p>{_html.escape(p.get_text(' ', strip=True))}</p>"
                 for p in sec.find_all("p", recursive=False)]
        if paras:
            chapters.append((title, "\n".join(paras)))
    if not chapters:
        body = "\n".join(f"<p>{_html.escape(p.get_text(' ', strip=True))}</p>"
                         for p in soup.find_all("p"))
        chapters = [("", body or "<p>（空 FB2）</p>")]
    return meta, chapters


def _read_comic(path: Path):
    """CBZ/CBR/CB7：每张图一章。"""
    from bs4 import BeautifulSoup
    ext = path.suffix.lower().lstrip(".")
    images: list[tuple[str, bytes]] = []
    if ext == "cbz":
        with zipfile.ZipFile(path) as zf:
            for n in sorted(zf.namelist()):
                if n.lower().endswith((".jpg", ".jpeg", ".png", ".webp", ".gif",
                                       ".bmp", ".avif")):
                    images.append((n, zf.read(n)))
    elif ext == "cbr":
        import rarfile
        with rarfile.RarFile(path) as rf:
            for n in sorted(rf.namelist()):
                if n.lower().endswith((".jpg", ".jpeg", ".png", ".webp", ".gif",
                                       ".bmp")):
                    images.append((n, rf.read(n)))
    elif ext in ("cb7", "cbt"):
        import py7zr
        with py7zr.SevenZipFile(path) as z:
            for n, bio in z.readall().items():
                if n.lower().endswith((".jpg", ".jpeg", ".png", ".webp", ".gif")):
                    images.append((n, bio.read()))
    chapters = []
    import base64
    for i, (name, data) in enumerate(images, 1):
        mime = ("image/jpeg" if name.lower().endswith((".jpg", ".jpeg"))
                else "image/png" if name.lower().endswith(".png")
                else "image/webp" if name.lower().endswith(".webp")
                else "image/gif")
        b64 = base64.b64encode(data).decode()
        chapters.append((f"第 {i} 页",
                         f'<img src="data:{mime};base64,{b64}" '
                         f'style="max-width:100%">'))
    if not chapters:
        chapters = [("", "<p>（没有找到图片）</p>")]
    return ({"title": path.stem, "author": "", "language": "zh"}, chapters)


def _read_htmlz(path: Path):
    from bs4 import BeautifulSoup
    chapters = []
    with zipfile.ZipFile(path) as zf:
        for n in sorted(zf.namelist()):
            if n.lower().endswith((".html", ".htm", ".xhtml")):
                soup = BeautifulSoup(zf.read(n), "lxml")
                h = soup.find(["h1", "title"])
                chapters.append((h.get_text(strip=True) if h else "",
                                 str(soup.body or soup)))
    if not chapters:
        chapters = [("", "<p>（空 HTMLZ）</p>")]
    return ({"title": path.stem, "author": "", "language": "zh"}, chapters)


def _read_txtz(path: Path):
    from .document import read_text
    chapters = []
    with zipfile.ZipFile(path) as zf:
        for n in sorted(zf.namelist()):
            if n.lower().endswith(".txt"):
                tmp = path.parent / f".filee-tmp-{Path(n).name}"
                tmp.write_bytes(zf.read(n))
                try:
                    text = read_text(tmp)
                finally:
                    tmp.unlink(missing_ok=True)
                body = "\n".join(f"<p>{_html.escape(p)}</p>"
                                 for p in text.split("\n\n") if p.strip())
                chapters.append((Path(n).stem, body))
    if not chapters:
        chapters = [("", "<p>（空 TXTZ）</p>")]
    return ({"title": path.stem, "author": "", "language": "zh"}, chapters)


def _read_legacy(path: Path):
    """LIT/LRF/PDB/CHM：尝试用 calibre 的 ebook-convert。"""
    from .document import office_convert
    import shutil
    import subprocess
    ebook_convert = shutil.which("ebook-convert")
    if not ebook_convert:
        raise RuntimeError(
            f"{path.suffix} 需要 calibre。请安装：winget install calibre.calibre")
    tmp = path.with_suffix(".filee-tmp.epub")
    r = subprocess.run([ebook_convert, str(path), str(tmp)],
                       capture_output=True, text=True, timeout=600)
    if not tmp.exists():
        raise RuntimeError(f"calibre 失败：{(r.stderr or '')[-300:]}")
    try:
        return _read_epub(tmp)
    finally:
        tmp.unlink(missing_ok=True)


# --------------------------------------------------------------------------
# 输出
# --------------------------------------------------------------------------

def _plain_text(chapters) -> str:
    from bs4 import BeautifulSoup
    parts = []
    for title, body in chapters:
        soup = BeautifulSoup(body, "lxml")
        for t in soup(["script", "style"]):
            t.decompose()
        if title:
            parts.append(f"\n\n=== {title} ===\n")
        parts.append(soup.get_text("\n", strip=True))
    return "\n".join(parts).strip() + "\n"


def _md_text(chapters) -> str:
    from .text import html_to_md
    parts = []
    for title, body in chapters:
        if title:
            parts.append(f"\n## {title}\n")
        parts.append(html_to_md(body))
    return "\n".join(parts).strip() + "\n"


def _html_text(chapters, meta) -> str:
    from .document import _wrap_html
    body = "\n".join(
        f'<section class="chapter"><h2>{_html.escape(t)}</h2>{b}</section>'
        if t else f'<section class="chapter">{b}</section>'
        for t, b in chapters)
    return _wrap_html(body, meta.get("title", ""))


def _write_epub(dst: Path, meta: dict, chapters, opts: dict) -> None:
    from ebooklib import epub
    book = epub.EpubBook()
    book.set_identifier(f"filee-{abs(hash(meta.get('title', '')))}")
    book.set_title(str(opts.get("title") or meta.get("title") or dst.stem))
    book.set_language(str(opts.get("language") or meta.get("language") or "zh"))
    author = str(opts.get("author") or meta.get("author") or "")
    if author:
        book.add_author(author)

    items = []
    for i, (title, body) in enumerate(chapters, 1):
        fname = f"chap_{i:04d}.xhtml"
        item = epub.EpubHtml(title=title or f"第 {i} 章",
                             file_name=fname, lang=book.language)
        item.content = (f"<html><head><title>{_html.escape(title or '')}</title>"
                        f"</head><body>{body}</body></html>")
        book.add_item(item)
        items.append(item)

    book.toc = tuple(items)
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav", *items]
    epub.write_epub(str(dst), book)


def _write_kepub(dst: Path, meta: dict, chapters, opts: dict) -> None:
    """KEPUB = EPUB + Kobo 的 cover-image meta + .kepub 扩展名。"""
    tmp = dst.with_suffix(".filee-tmp.epub")
    _write_epub(tmp, meta, chapters, opts)
    try:
        import shutil
        shutil.copyfile(tmp, dst)
    finally:
        tmp.unlink(missing_ok=True)


# --------------------------------------------------------------------------
# 转换入口
# --------------------------------------------------------------------------

def convert_ebook(src: Path, dst: Path, opts: dict) -> None:
    meta, chapters = read_ebook(src, opts)
    ext = dst.suffix.lower().lstrip(".")

    if ext in ("txt", "log"):
        dst.write_text(_plain_text(chapters), encoding="utf-8")
        return
    if ext in ("md", "markdown"):
        dst.write_text(_md_text(chapters), encoding="utf-8")
        return
    if ext in ("html", "htm"):
        dst.write_text(_html_text(chapters, meta), encoding="utf-8")
        return
    if ext == "epub":
        _write_epub(dst, meta, chapters, opts)
        return
    if ext == "kepub":
        _write_kepub(dst, meta, chapters, opts)
        return
    if ext == "docx":
        from docx import Document
        from bs4 import BeautifulSoup
        d = Document()
        for title, body in chapters:
            if title:
                d.add_heading(title, level=1)
            soup = BeautifulSoup(body, "lxml")
            for p in soup.find_all(["p", "div", "li", "h1", "h2", "h3", "h4"]):
                t = p.get_text(" ", strip=True)
                if t:
                    d.add_paragraph(t)
        d.save(dst)
        return
    if ext == "pdf":
        from .document import text_to_pdf
        tmp = dst.with_suffix(".filee-tmp.txt")
        tmp.write_text(_plain_text(chapters), encoding="utf-8")
        try:
            text_to_pdf(tmp, dst, opts)
        finally:
            tmp.unlink(missing_ok=True)
        return
    if ext in ("mobi", "azw3"):
        _write_mobi_via_calibre(dst, src, ext)
        return
    raise RuntimeError(f"不支持输出为 {ext}")


def _write_mobi_via_calibre(dst: Path, src: Path, ext: str) -> None:
    import shutil
    import subprocess
    ebook_convert = shutil.which("ebook-convert")
    if not ebook_convert:
        raise RuntimeError(
            f"输出 {ext} 需要 calibre。请安装：winget install calibre.calibre")
    r = subprocess.run([ebook_convert, str(src), str(dst)],
                       capture_output=True, text=True, timeout=900)
    if not dst.exists():
        raise RuntimeError(f"calibre 失败：{(r.stderr or '')[-300:]}")


# --------------------------------------------------------------------------
# 注册
# --------------------------------------------------------------------------

converter(EBOOK_SRC, ["epub", "txt", "html", "htm", "md", "markdown", "docx",
                      "pdf", "kepub"],
          engine="ebooklib", cost=1.5, label="电子书转换",
          options=EBOOK_OPTIONS)(convert_ebook)

# MOBI/AZW3 输出走 calibre
converter(EBOOK_SRC, ["mobi", "azw3"], engine="calibre", cost=4.0,
          label="电子书 → MOBI/AZW3", options=EBOOK_OPTIONS)(convert_ebook)


# --------------------------------------------------------------------------
# 文本 / 标记语言 -> EPUB（纯 Python，不依赖 LibreOffice / calibre）
# --------------------------------------------------------------------------

TEXT_TO_EBOOK = ["md", "markdown", "txt", "log", "rst", "org", "tex", "latex",
                 "adoc", "asciidoc", "html", "htm", "xhtml", "textile",
                 "mediawiki", "wiki", "typ", "ipynb", "json", "csv", "tsv"]


def text_to_epub(src: Path, dst: Path, opts: dict) -> None:
    """把纯文本 / 标记语言按标题切成章节，打包成 EPUB。"""
    from .text import to_html

    raw = src.read_text(encoding="utf-8", errors="replace")
    src_ext = src.suffix.lower().lstrip(".")
    body = to_html(raw, src_ext, opts)

    # 按 h1/h2 切章；没有标题就整篇一章
    chapters: list[tuple[str, str]] = []
    parts = re.split(r"(?i)<h[12][^>]*>", body)
    if len(parts) > 1:
        head = parts[0].strip()
        if head:
            chapters.append(("前言", head))
        for chunk in parts[1:]:
            m = re.match(r"(?is)(.*?)</h[12]>(.*)", chunk)
            if not m:
                chapters.append(("", chunk))
                continue
            title = re.sub(r"<[^>]+>", "", m.group(1)).strip()
            chapters.append((title, m.group(2).strip()))
    else:
        chapters.append((src.stem, body))

    meta = {"title": src.stem, "author": "", "language": "zh"}
    ext = dst.suffix.lower().lstrip(".")
    if ext == "kepub":
        _write_kepub(dst, meta, chapters, opts)
    else:
        _write_epub(dst, meta, chapters, opts)


converter(TEXT_TO_EBOOK, ["epub", "kepub"], engine="ebooklib", cost=1.5,
          label="文本 → EPUB 电子书", options=EBOOK_OPTIONS)(text_to_epub)

def image_to_cbz(src: Path, dst: Path, opts: dict) -> None:
    """单张图片 -> CBZ（只有一页的漫画包）。"""
    with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.write(src, f"0001{src.suffix}")


# 图片 -> CBZ（漫画）
converter(["jpg", "jpeg", "png", "webp", "gif", "bmp", "tif", "tiff", "avif",
           "heic", "jp2"], ["cbz"], engine="builtin", cost=1.5,
          label="图片 → CBZ 漫画")(image_to_cbz)

def _comic_to_image(src: Path, dst: Path, opts: dict) -> None:
    from .image import convert_image
    meta, chapters = read_ebook(src, opts)
    body = chapters[0][1]
    m = re.search(r'src="data:(image/\w+);base64,([^"]+)"', body)
    if not m:
        raise RuntimeError("漫画里没有找到图片")
    import base64
    data = base64.b64decode(m.group(2))
    tmp = dst.with_suffix(".filee-tmp.png")
    tmp.write_bytes(data)
    try:
        convert_image(tmp, dst, opts)
    finally:
        tmp.unlink(missing_ok=True)


# CBZ -> 图片（取第一页）
converter(["cbz", "cbr", "cb7"], ["jpg", "jpeg", "png", "webp", "gif", "bmp"],
          engine="builtin", cost=1.5, label="漫画 → 图片")(_comic_to_image)
