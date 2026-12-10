"""文本引擎：Markdown / HTML / RST / LaTeX / Org / AsciiDoc / Typst 等互转。"""

from __future__ import annotations

import re
from pathlib import Path

from ..registry import Option, converter

TEXT_OPTIONS = (
    Option("encoding", "文本编码", "select", "auto",
           choices=(("auto", "自动识别"), ("utf-8", "UTF-8"), ("gbk", "GBK"),
                    ("big5", "Big5"), ("cp949", "CP949"), ("shift_jis", "Shift-JIS"),
                    ("latin-1", "Latin-1"))),
    Option("wrap", "行宽", "number", 0, min=0, max=200, step=1,
           help="0 表示不自动换行"),
    Option("toc", "生成目录", "bool", False),
    Option("keep_html", "保留 HTML 标签", "bool", False,
           help="转纯文本时是否保留原始 HTML 标签"),
)

MARKUP = ["md", "markdown", "rst", "org", "tex", "latex", "adoc", "asciidoc",
          "textile", "mediawiki", "wiki", "docbook", "typ", "man", "opml",
          "ipynb", "html", "htm", "xhtml", "mhtml", "mht"]

PLAIN = ["txt", "log", "py", "pac", "bat", "cmd", "command", "jsp", "ino",
         "pde", "ini", "cfg", "conf", "properties", "cxlog", "nfo"]

ALL_TEXT = MARKUP + PLAIN


# --------------------------------------------------------------------------
# 统一中间表示：先转 HTML，再转目标
# --------------------------------------------------------------------------

def to_html(text: str, ext: str, opts: dict | None = None) -> str:
    opts = opts or {}
    ext = ext.lower()
    if ext in ("html", "htm", "xhtml"):
        return text
    if ext in ("mhtml", "mht"):
        return _mhtml_body(text)
    if ext in ("md", "markdown"):
        import markdown
        exts = ["tables", "fenced_code", "toc", "nl2br", "sane_lists",
                "codehilite"]
        try:
            return markdown.markdown(text, extensions=exts)
        except Exception:  # noqa: BLE001
            return markdown.markdown(text)
    if ext == "rst":
        try:
            from docutils.core import publish_parts
            return publish_parts(text, writer_name="html5",
                                 settings_overrides={"report_level": 5}
                                 )["html_body"]
        except Exception:  # noqa: BLE001
            return "<pre>" + _esc(text) + "</pre>"
    if ext in ("tex", "latex"):
        return _latex_to_html(text)
    if ext == "org":
        return _org_to_html(text)
    if ext in ("adoc", "asciidoc"):
        return _asciidoc_to_html(text)
    if ext == "textile":
        try:
            import textile
            return textile.textile(text)
        except Exception:  # noqa: BLE001
            return "<pre>" + _esc(text) + "</pre>"
    if ext in ("mediawiki", "wiki"):
        return _mediawiki_to_html(text)
    if ext == "docbook":
        try:
            from lxml import etree
            xslt = _docbook_xslt()
            if xslt is not None:
                doc = etree.fromstring(text.encode("utf-8"))
                return str(xslt(doc))
        except Exception:  # noqa: BLE001
            pass
        return "<pre>" + _esc(text) + "</pre>"
    if ext == "ipynb":
        return _ipynb_to_html(text)
    if ext == "typ":
        return _typ_to_html(text)
    if ext == "man":
        return "<pre>" + _esc(text) + "</pre>"
    if ext == "opml":
        return _opml_to_html(text)
    return "<pre>" + _esc(text) + "</pre>"


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _mhtml_body(text: str) -> str:
    """从保存的网页 (MHTML) 里抽出 HTML 正文。"""
    # MHTML 是 MIME：找到第一个 text/html 段
    parts = re.split(r"\r?\n\r?\n", text, maxsplit=1)
    if len(parts) < 2:
        return text
    m = re.search(r"boundary=\"?([^\"\r\n;]+)", text)
    if not m:
        return text
    boundary = "--" + m.group(1)
    for chunk in text.split(boundary):
        if re.search(r"Content-Type:\s*text/html", chunk, re.I):
            # 去掉 MIME 头
            body = re.split(r"\r?\n\r?\n", chunk, maxsplit=1)
            raw = body[1] if len(body) > 1 else chunk
            return _decode_quoted_printable(raw)
    return text


def _decode_quoted_printable(s: str) -> str:
    import quopri
    try:
        return quopri.decodestring(s.encode("utf-8", "ignore")).decode(
            "utf-8", "replace")
    except Exception:  # noqa: BLE001
        return s


def _latex_to_html(text: str) -> str:
    """LaTeX -> HTML（结构级转换，公式按原样保留）。"""
    out = text
    out = re.sub(r"\\documentclass.*?\n", "", out)
    out = re.sub(r"\\usepackage.*?\n", "", out)
    m = re.search(r"\\title\{(.+?)\}", out, re.S)
    title = m.group(1) if m else ""
    out = re.sub(r"\\title\{.+?\}", "", out, flags=re.S)
    out = re.sub(r"\\maketitle", "", out)
    out = re.sub(r"\\author\{.+?\}", "", out, flags=re.S)
    out = re.sub(r"\\date\{.+?\}", "", out, flags=re.S)
    out = re.sub(r"\\begin\{document\}", "", out)
    out = re.sub(r"\\end\{document\}", "", out)
    out = re.sub(r"\\section\*?\{(.+?)\}", r"<h2>\1</h2>", out)
    out = re.sub(r"\\subsection\*?\{(.+?)\}", r"<h3>\1</h3>", out)
    out = re.sub(r"\\subsubsection\*?\{(.+?)\}", r"<h4>\1</h4>", out)
    out = re.sub(r"\\textbf\{(.+?)\}", r"<strong>\1</strong>", out)
    out = re.sub(r"\\textit\{(.+?)\}", r"<em>\1</em>", out)
    out = re.sub(r"\\emph\{(.+?)\}", r"<em>\1</em>", out)
    out = re.sub(r"\\texttt\{(.+?)\}", r"<code>\1</code>", out)
    out = re.sub(r"\\href\{(.+?)\}\{(.+?)\}", r'<a href="\1">\2</a>', out)
    out = re.sub(r"\\begin\{itemize\}", "<ul>", out)
    out = re.sub(r"\\end\{itemize\}", "</ul>", out)
    out = re.sub(r"\\begin\{enumerate\}", "<ol>", out)
    out = re.sub(r"\\end\{enumerate\}", "</ol>", out)
    out = re.sub(r"\\item\s*", "<li>", out)
    out = re.sub(r"\\begin\{verbatim\}(.+?)\\end\{verbatim\}",
                 lambda m: "<pre>" + _esc(m.group(1)) + "</pre>", out, flags=re.S)
    out = re.sub(r"\\begin\{equation\*?\}(.+?)\\end\{equation\*?\}",
                 lambda m: '<div class="math">\\[' + m.group(1) + "\\]</div>",
                 out, flags=re.S)
    out = re.sub(r"\$\$(.+?)\$\$", r'<div class="math">\\[\1\\]</div>', out, flags=re.S)
    out = re.sub(r"(?<!\\)\$(.+?)(?<!\\)\$", r'<span class="math">\\(\1\\)</span>', out)
    # 剩下的段落
    paras = [p.strip() for p in re.split(r"\n\s*\n", out) if p.strip()]
    body = "\n".join(p if p.startswith("<") else f"<p>{p}</p>" for p in paras)
    if title:
        body = f"<h1>{_esc(title)}</h1>\n" + body
    return body


def _org_to_html(text: str) -> str:
    out = []
    in_src = False
    src_buf: list[str] = []
    for line in text.split("\n"):
        if line.strip().lower().startswith("#+begin_src"):
            in_src = True
            src_buf = []
            continue
        if line.strip().lower().startswith("#+end_src"):
            in_src = False
            out.append("<pre><code>" + _esc("\n".join(src_buf)) + "</code></pre>")
            continue
        if in_src:
            src_buf.append(line)
            continue
        m = re.match(r"^(\*+)\s+(.*)$", line)
        if m:
            lvl = min(len(m.group(1)), 6)
            out.append(f"<h{lvl}>{_inline_org(m.group(2))}</h{lvl}>")
            continue
        if line.strip().startswith("#+TITLE:"):
            out.append("<h1>" + _esc(line.split(":", 1)[1].strip()) + "</h1>")
            continue
        if line.strip().startswith("#+"):
            continue
        if line.strip():
            out.append(f"<p>{_inline_org(line)}</p>")
    return "\n".join(out)


def _inline_org(s: str) -> str:
    s = _esc(s)
    s = re.sub(r"\*(.+?)\*", r"<strong>\1</strong>", s)
    s = re.sub(r"/(.+?)/", r"<em>\1</em>", s)
    s = re.sub(r"~(.+?)~", r"<code>\1</code>", s)
    s = re.sub(r"=(.+?)=", r"<code>\1</code>", s)
    s = re.sub(r"\[\[(.+?)\]\[(.+?)\]\]", r'<a href="\1">\2</a>', s)
    return s


def _asciidoc_to_html(text: str) -> str:
    out = []
    in_listing = False
    buf: list[str] = []
    for line in text.split("\n"):
        if line.strip() == "----":
            if in_listing:
                out.append("<pre>" + _esc("\n".join(buf)) + "</pre>")
                buf = []
            in_listing = not in_listing
            continue
        if in_listing:
            buf.append(line)
            continue
        if line.startswith("= "):
            out.append(f"<h1>{_esc(line[2:].strip())}</h1>")
        elif line.startswith("== "):
            out.append(f"<h2>{_esc(line[3:].strip())}</h2>")
        elif line.startswith("=== "):
            out.append(f"<h3>{_esc(line[4:].strip())}</h3>")
        elif line.startswith("* ") or line.startswith(". "):
            out.append(f"<li>{_esc(line[2:].strip())}</li>")
        elif line.strip():
            out.append(f"<p>{_esc(line)}</p>")
    if buf:
        out.append("<pre>" + _esc("\n".join(buf)) + "</pre>")
    return "\n".join(out)


def _mediawiki_to_html(text: str) -> str:
    out = []
    for line in text.split("\n"):
        m = re.match(r"^(={1,6})\s*(.+?)\s*\1\s*$", line)
        if m:
            lvl = len(m.group(1))
            out.append(f"<h{lvl}>{_esc(m.group(2))}</h{lvl}>")
            continue
        if line.strip().startswith("*"):
            out.append(f"<li>{_esc(line.lstrip('*').strip())}</li>")
            continue
        if line.strip():
            s = _esc(line)
            s = re.sub(r"'''(.+?)'''", r"<strong>\1</strong>", s)
            s = re.sub(r"''(.+?)''", r"<em>\1</em>", s)
            s = re.sub(r"\[\[(.+?)\|(.+?)\]\]", r'<a href="\1">\2</a>', s)
            s = re.sub(r"\[\[(.+?)\]\]", r'<a href="\1">\1</a>', s)
            out.append(f"<p>{s}</p>")
    return "\n".join(out)


def _docbook_xslt():
    """用 lxml 内置的 docbook XSL（如果系统有）。"""
    try:
        from lxml import etree
        for p in ("/usr/share/xml/docbook/stylesheet/docbook-xsl/html/docbook.xsl",
                  "/usr/share/docbook-xsl/html/docbook.xsl"):
            if Path(p).exists():
                return etree.XSLT(etree.parse(p))
    except Exception:  # noqa: BLE001
        pass
    return None


def _ipynb_to_html(text: str) -> str:
    import json
    try:
        nb = json.loads(text)
    except json.JSONDecodeError:
        return "<pre>" + _esc(text) + "</pre>"
    out = []
    for cell in nb.get("cells", []):
        ctype = cell.get("cell_type", "")
        src = "".join(cell.get("source", []))
        if ctype == "markdown":
            import markdown
            out.append(markdown.markdown(src, extensions=["tables", "fenced_code"]))
        elif ctype == "code":
            out.append("<pre><code>" + _esc(src) + "</code></pre>")
            for o in cell.get("outputs", []):
                data = o.get("data", {})
                if "text/plain" in data:
                    out.append("<pre>" + _esc("".join(data["text/plain"])) + "</pre>")
                if "image/png" in data:
                    import base64
                    b64 = "".join(data["image/png"])
                    out.append(f'<img src="data:image/png;base64,{b64}">')
        else:
            out.append("<pre>" + _esc(src) + "</pre>")
    return "\n".join(out)


def _typ_to_html(text: str) -> str:
    """Typst -> HTML（结构级）。"""
    out = []
    for line in text.split("\n"):
        m = re.match(r"^(=+)\s+(.*)$", line)
        if m:
            lvl = min(len(m.group(1)), 6)
            out.append(f"<h{lvl}>{_esc(m.group(2))}</h{lvl}>")
            continue
        if line.strip().startswith("- "):
            out.append(f"<li>{_esc(line.strip()[2:])}</li>")
            continue
        if line.strip().startswith("#"):
            continue
        if line.strip():
            out.append(f"<p>{_esc(line)}</p>")
    return "\n".join(out)


def _opml_to_html(text: str) -> str:
    try:
        from lxml import etree
        root = etree.fromstring(text.encode("utf-8"))
        out = []

        def walk(node, depth):
            for o in node.findall("outline"):
                t = o.get("text") or o.get("title") or ""
                out.append(f"<h{min(depth + 1, 6)}>{_esc(t)}</h{min(depth + 1, 6)}>")
                walk(o, depth + 1)
        walk(root, 0)
        return "\n".join(out) or "<p>（空 OPML）</p>"
    except Exception:  # noqa: BLE001
        return "<pre>" + _esc(text) + "</pre>"


# --------------------------------------------------------------------------
# HTML -> 目标标记语言
# --------------------------------------------------------------------------

def html_to_text(html_str: str, keep_html: bool = False) -> str:
    if keep_html:
        return html_str
    try:
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html_str, "lxml")
        for t in soup(["script", "style", "noscript"]):
            t.decompose()
        # 保留列表/标题的结构
        out: list[str] = []
        for el in soup.body.descendants if soup.body else soup.descendants:
            pass
        text = soup.get_text("\n", strip=True)
        text = re.sub(r"\n{3,}", "\n\n", text)
        return text
    except Exception:  # noqa: BLE001
        return re.sub(r"<[^>]+>", "", html_str)


def html_to_md(html_str: str) -> str:
    """HTML -> Markdown（用 html2text，可选；没有则自己写一个基础版）。"""
    try:
        import html2text
        h = html2text.HTML2Text()
        h.body_width = 0
        h.ignore_images = False
        return h.handle(html_str)
    except ImportError:
        pass
    # 基础实现
    try:
        from bs4 import BeautifulSoup
    except Exception:  # noqa: BLE001
        return html_to_text(html_str)
    soup = BeautifulSoup(html_str, "lxml")
    for t in soup(["script", "style", "noscript"]):
        t.decompose()
    out: list[str] = []

    def walk(node):
        for child in node.children:
            if getattr(child, "name", None) is None:
                txt = str(child).strip()
                if txt:
                    out.append(txt)
                continue
            name = child.name.lower()
            if name in ("h1", "h2", "h3", "h4", "h5", "h6"):
                out.append("\n" + "#" * int(name[1]) + " " + child.get_text(strip=True) + "\n")
            elif name == "p":
                out.append("\n" + child.get_text(" ", strip=True) + "\n")
            elif name in ("ul", "ol"):
                out.append("")
                for li in child.find_all("li", recursive=False):
                    mark = "1. " if name == "ol" else "- "
                    out.append(mark + li.get_text(" ", strip=True))
                out.append("")
            elif name == "blockquote":
                for ln in child.get_text("\n", strip=True).split("\n"):
                    out.append("> " + ln)
                out.append("")
            elif name == "pre":
                out.append("\n```\n" + child.get_text() + "\n```\n")
            elif name == "code":
                out.append("`" + child.get_text() + "`")
            elif name == "a":
                href = child.get("href", "")
                out.append(f"[{child.get_text(strip=True)}]({href})")
            elif name == "img":
                out.append(f"![{child.get('alt', '')}]({child.get('src', '')})")
            elif name == "table":
                rows = []
                for tr in child.find_all("tr"):
                    rows.append([c.get_text(" ", strip=True)
                                 for c in tr.find_all(["td", "th"])])
                if rows:
                    out.append("")
                    out.append("| " + " | ".join(rows[0]) + " |")
                    out.append("|" + "---|" * len(rows[0]))
                    for r in rows[1:]:
                        out.append("| " + " | ".join(r) + " |")
                    out.append("")
            elif name == "br":
                out.append("\n")
            elif name in ("strong", "b"):
                out.append("**" + child.get_text(strip=True) + "**")
            elif name in ("em", "i"):
                out.append("*" + child.get_text(strip=True) + "*")
            elif name in ("div", "section", "article", "body", "html", "span"):
                walk(child)
            else:
                walk(child)

    walk(soup)
    text = " ".join(out)
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip() + "\n"


def html_to_rst(html_str: str) -> str:
    """HTML -> reStructuredText（结构级）。"""
    try:
        from bs4 import BeautifulSoup
    except Exception:  # noqa: BLE001
        return html_to_text(html_str)
    soup = BeautifulSoup(html_str, "lxml")
    for t in soup(["script", "style"]):
        t.decompose()
    out: list[str] = []
    for el in soup.find_all(["h1", "h2", "h3", "h4", "h5", "h6", "p", "pre",
                             "ul", "ol", "blockquote", "table"]):
        name = el.name
        if name.startswith("h"):
            n = int(name[1])
            title = el.get_text(strip=True)
            marks = "=-~^\"'`"
            ch = marks[min(n - 1, len(marks) - 1)]
            out.append(title)
            out.append(ch * max(3, len(title)))
            out.append("")
        elif name == "p":
            out.append(el.get_text(" ", strip=True))
            out.append("")
        elif name == "pre":
            out.append("::")
            out.append("")
            for ln in el.get_text().split("\n"):
                out.append("    " + ln)
            out.append("")
        elif name in ("ul", "ol"):
            for i, li in enumerate(el.find_all("li", recursive=False), 1):
                mark = f"{i}. " if name == "ol" else "* "
                out.append(mark + li.get_text(" ", strip=True))
            out.append("")
        elif name == "blockquote":
            for ln in el.get_text("\n", strip=True).split("\n"):
                out.append("    " + ln)
            out.append("")
        elif name == "table":
            rows = [[c.get_text(" ", strip=True)
                     for c in tr.find_all(["td", "th"])]
                    for tr in el.find_all("tr")]
            if rows:
                ncols = max(len(r) for r in rows)
                rows = [r + [""] * (ncols - len(r)) for r in rows]
                widths = [max(len(r[i]) for r in rows) for i in range(ncols)]
                for ri, r in enumerate(rows):
                    out.append(" ".join(c.ljust(w) for c, w in zip(r, widths)).rstrip())
                    if ri == 0:
                        out.append(" ".join("=" * w for w in widths))
                out.append(" ".join("=" * w for w in widths))
                out.append("")
    return "\n".join(out).strip() + "\n"


def html_to_latex(html_str: str) -> str:
    try:
        from bs4 import BeautifulSoup
    except Exception:  # noqa: BLE001
        return html_to_text(html_str)
    soup = BeautifulSoup(html_str, "lxml")
    for t in soup(["script", "style"]):
        t.decompose()
    out = [r"\documentclass[11pt]{article}",
           r"\usepackage[utf8]{inputenc}",
           r"\usepackage{hyperref}",
           r"\begin{document}", ""]
    for el in soup.find_all(["h1", "h2", "h3", "h4", "p", "pre", "ul", "ol",
                             "blockquote"]):
        name = el.name
        if name.startswith("h"):
            n = int(name[1])
            cmd = {1: "section", 2: "subsection", 3: "subsubsection"}.get(
                n, "paragraph")
            out.append(f"\\{cmd}{{{_tex_esc(el.get_text(strip=True))}}}")
            out.append("")
        elif name == "p":
            out.append(_tex_esc(el.get_text(" ", strip=True)))
            out.append("")
        elif name == "pre":
            out.append(r"\begin{verbatim}")
            out.append(el.get_text())
            out.append(r"\end{verbatim}")
            out.append("")
        elif name == "ul":
            out.append(r"\begin{itemize}")
            for li in el.find_all("li", recursive=False):
                out.append(r"  \item " + _tex_esc(li.get_text(" ", strip=True)))
            out.append(r"\end{itemize}")
            out.append("")
        elif name == "ol":
            out.append(r"\begin{enumerate}")
            for li in el.find_all("li", recursive=False):
                out.append(r"  \item " + _tex_esc(li.get_text(" ", strip=True)))
            out.append(r"\end{enumerate}")
            out.append("")
        elif name == "blockquote":
            out.append(r"\begin{quote}")
            out.append(_tex_esc(el.get_text(" ", strip=True)))
            out.append(r"\end{quote}")
            out.append("")
    out.append(r"\end{document}")
    return "\n".join(out)


def _tex_esc(s: str) -> str:
    for a, b in (("\\", r"\textbackslash{}"), ("&", r"\&"), ("%", r"\%"),
                 ("$", r"\$"), ("#", r"\#"), ("_", r"\_"), ("{", r"\{"),
                 ("}", r"\}"), ("~", r"\textasciitilde{}"), ("^", r"\textasciicircum{}")):
        s = s.replace(a, b)
    return s


def html_to_org(html_str: str) -> str:
    try:
        from bs4 import BeautifulSoup
    except Exception:  # noqa: BLE001
        return html_to_text(html_str)
    soup = BeautifulSoup(html_str, "lxml")
    out = []
    for el in soup.find_all(["h1", "h2", "h3", "h4", "p", "pre", "ul", "ol"]):
        name = el.name
        if name.startswith("h"):
            n = int(name[1])
            out.append("*" * n + " " + el.get_text(strip=True))
            out.append("")
        elif name == "p":
            out.append(el.get_text(" ", strip=True))
            out.append("")
        elif name == "pre":
            out.append("#+BEGIN_SRC text")
            out.append(el.get_text())
            out.append("#+END_SRC")
            out.append("")
        elif name in ("ul", "ol"):
            for i, li in enumerate(el.find_all("li", recursive=False), 1):
                mark = f"{i}. " if name == "ol" else "- "
                out.append(mark + li.get_text(" ", strip=True))
            out.append("")
    return "\n".join(out).strip() + "\n"


def html_to_asciidoc(html_str: str) -> str:
    try:
        from bs4 import BeautifulSoup
    except Exception:  # noqa: BLE001
        return html_to_text(html_str)
    soup = BeautifulSoup(html_str, "lxml")
    out = []
    for el in soup.find_all(["h1", "h2", "h3", "h4", "p", "pre", "ul", "ol"]):
        name = el.name
        if name.startswith("h"):
            n = int(name[1])
            out.append("=" * n + " " + el.get_text(strip=True))
            out.append("")
        elif name == "p":
            out.append(el.get_text(" ", strip=True))
            out.append("")
        elif name == "pre":
            out.append("----")
            out.append(el.get_text())
            out.append("----")
            out.append("")
        elif name in ("ul", "ol"):
            for i, li in enumerate(el.find_all("li", recursive=False), 1):
                mark = f"{i}. " if name == "ol" else "* "
                out.append(mark + li.get_text(" ", strip=True))
            out.append("")
    return "\n".join(out).strip() + "\n"


def html_to_typ(html_str: str) -> str:
    try:
        from bs4 import BeautifulSoup
    except Exception:  # noqa: BLE001
        return html_to_text(html_str)
    soup = BeautifulSoup(html_str, "lxml")
    out = []
    for el in soup.find_all(["h1", "h2", "h3", "h4", "p", "pre", "ul", "ol"]):
        name = el.name
        if name.startswith("h"):
            n = int(name[1])
            out.append("=" * n + " " + el.get_text(strip=True))
            out.append("")
        elif name == "p":
            out.append(el.get_text(" ", strip=True))
            out.append("")
        elif name == "pre":
            out.append("```")
            out.append(el.get_text())
            out.append("```")
            out.append("")
        elif name in ("ul", "ol"):
            for i, li in enumerate(el.find_all("li", recursive=False), 1):
                mark = f"{i}. " if name == "ol" else "- "
                out.append(mark + li.get_text(" ", strip=True))
            out.append("")
    return "\n".join(out).strip() + "\n"


# --------------------------------------------------------------------------
# 转换入口
# --------------------------------------------------------------------------

_HTML_TO = {
    "md": html_to_md, "markdown": html_to_md,
    "rst": html_to_rst,
    "tex": html_to_latex, "latex": html_to_latex,
    "org": html_to_org,
    "adoc": html_to_asciidoc, "asciidoc": html_to_asciidoc,
    "typ": html_to_typ,
    "mediawiki": None, "wiki": None, "textile": None, "docbook": None,
    "man": None, "opml": None,
}


def convert_text(src: Path, dst: Path, opts: dict) -> None:
    from .document import read_text
    src_ext = src.suffix.lower().lstrip(".")
    dst_ext = dst.suffix.lower().lstrip(".")
    text = read_text(src, opts)

    if dst_ext in ("html", "htm", "xhtml"):
        from .document import _wrap_html
        body = to_html(text, src_ext, opts)
        dst.write_text(_wrap_html(body, src.stem), encoding="utf-8")
        return

    if dst_ext in ("txt", "log"):
        if src_ext in ("html", "htm", "xhtml", "mhtml", "mht"):
            plain = html_to_text(text, bool(opts.get("keep_html")))
        elif src_ext in ("md", "markdown", "rst", "org", "tex", "latex",
                         "adoc", "asciidoc", "textile", "mediawiki", "wiki",
                         "docbook", "typ", "ipynb", "opml", "man"):
            plain = html_to_text(to_html(text, src_ext, opts))
        else:
            plain = text
        try:
            wrap = int(float(opts.get("wrap") or 0))
        except (TypeError, ValueError):
            wrap = 0
        if wrap > 0:
            import textwrap
            plain = "\n".join(textwrap.fill(ln, wrap) if ln.strip() else ln
                              for ln in plain.split("\n"))
        dst.write_text(plain, encoding="utf-8")
        return

    # 目标是一个标记语言：先到 HTML，再从 HTML 出发
    html_body = to_html(text, src_ext, opts)
    fn = _HTML_TO.get(dst_ext)
    if fn is None:
        # 没有专用转换器的标记语言，退回为 Markdown 风格近似
        out = html_to_md(html_body)
    else:
        out = fn(html_body)
    dst.write_text(out, encoding="utf-8")


converter(ALL_TEXT, ["md", "markdown", "rst", "tex", "latex", "org", "adoc",
                     "asciidoc", "typ", "txt", "log", "html", "htm"],
          engine="builtin", cost=1.0, label="文本互转", options=TEXT_OPTIONS)(
    convert_text)
