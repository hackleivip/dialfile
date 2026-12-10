"""官网 SEO 自检：逐页检查标题、描述、canonical、Open Graph、标题层级、图片替代文本、
结构化数据、内链有效性与 sitemap 覆盖。

    python website/check_seo.py            # 检查 website/dist
"""

from __future__ import annotations

import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse


class Page(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.lang = ""
        self.title = ""
        self._in_title = False
        self.metas: dict[str, str] = {}
        self.links: list[dict] = []
        self.imgs: list[dict] = []
        self.headings: list[tuple[str, str]] = []
        self._heading: str | None = None
        self._buf: list[str] = []
        self.jsonld: list[str] = []
        self._in_ld = False
        self._ld_buf: list[str] = []
        self.scripts_src: list[str] = []
        self.has_main = False
        self.has_skip = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "html":
            self.lang = a.get("lang", "")
        elif tag == "title":
            self._in_title = True
        elif tag == "meta":
            key = a.get("name") or a.get("property") or a.get("http-equiv") or ""
            self.metas[key.lower()] = a.get("content", "")
        elif tag == "link":
            self.links.append(a)
        elif tag == "img":
            self.imgs.append(a)
        elif tag in ("h1", "h2", "h3", "h4"):
            self._heading = tag
            self._buf = []
        elif tag == "script":
            if a.get("type") == "application/ld+json":
                self._in_ld = True
                self._ld_buf = []
            elif a.get("src"):
                self.scripts_src.append(a["src"])
        elif tag == "main":
            self.has_main = True
        elif tag == "a" and a.get("class") and "skip" in a["class"]:
            self.has_skip = True

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        elif tag in ("h1", "h2", "h3", "h4") and self._heading:
            self.headings.append((self._heading, "".join(self._buf).strip()))
            self._heading = None
        elif tag == "script" and self._in_ld:
            self._in_ld = False
            self.jsonld.append("".join(self._ld_buf))

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        if self._heading:
            self._buf.append(data)
        if self._in_ld:
            self._ld_buf.append(data)


def check_page(path: Path, dist: Path, problems: list[str]) -> dict:
    raw = path.read_text("utf-8")
    p = Page()
    p.feed(raw)
    rel = path.relative_to(dist).as_posix()
    bad = lambda msg: problems.append(f"{rel}: {msg}")  # noqa: E731

    if p.lang != "zh-CN":
        bad(f"html lang 应为 zh-CN，实际 {p.lang!r}")
    if not p.title or len(p.title) < 8:
        bad(f"title 缺失或过短：{p.title!r}")
    if len(p.title) > 75:
        bad(f"title 过长（{len(p.title)} 字）：{p.title}")

    desc = p.metas.get("description", "")
    if not desc:
        bad("缺少 meta description")
    elif len(desc) < 40:
        bad(f"description 过短（{len(desc)} 字）")
    elif len(desc) > 200:
        bad(f"description 过长（{len(desc)} 字）")

    canon = next((l.get("href", "") for l in p.links if l.get("rel") == "canonical"), "")
    if not canon.startswith("http"):
        bad(f"canonical 缺失或不是绝对地址：{canon!r}")

    for key in ("og:title", "og:description", "og:url", "og:image", "og:type"):
        if not p.metas.get(key):
            bad(f"缺少 {key}")
    if p.metas.get("twitter:card") != "summary_large_image":
        bad("twitter:card 不是 summary_large_image")
    if not p.metas.get("robots"):
        bad("缺少 meta robots")

    h1 = [h for h in p.headings if h[0] == "h1"]
    if len(h1) != 1:
        bad(f"h1 数量应为 1，实际 {len(h1)}")
    if not p.has_main:
        bad("缺少 <main> 语义标签")
    if not p.has_skip:
        bad("缺少跳到正文的无障碍链接")

    for img in p.imgs:
        if not img.get("alt"):
            bad(f"图片缺少 alt：{img.get('src')}")
        if not img.get("width") or not img.get("height"):
            bad(f"图片缺少 width/height（会导致布局抖动）：{img.get('src')}")
        if img.get("loading") != "lazy" and "hero" not in (img.get("class") or ""):
            pass  # 首屏图允许不延迟加载

    for src in p.scripts_src:
        if src.startswith("http"):
            bad(f"引用了外部脚本：{src}")

    for ld in p.jsonld:
        try:
            data = json.loads(ld)
        except Exception as exc:  # noqa: BLE001
            bad(f"JSON-LD 解析失败：{exc}")
            continue
        if "@context" not in data or "@type" not in data:
            bad("JSON-LD 缺少 @context 或 @type")

    # 内链有效性
    for m in re.finditer(r'href="([^"#]+)(?:#[^"]*)?"', raw):
        href = m.group(1)
        if href.startswith(("http://", "https://", "mailto:", "tel:")):
            continue
        target = (path.parent / href).resolve()
        if not target.exists():
            bad(f"内链指向不存在的文件：{href}")

    return {"rel": rel, "title": p.title, "desc": desc, "canonical": canon,
            "index": not p.metas.get("robots", "").startswith("noindex"),
            "h1": h1[0][1] if h1 else ""}


def main(dist: Path | None = None) -> int:
    dist = dist or Path(__file__).resolve().parent / "dist"
    problems: list[str] = []
    pages = sorted(dist.rglob("*.html"))
    if not pages:
        print("没有找到任何 HTML 页面")
        return 1

    infos = [check_page(p, dist, problems) for p in pages]

    # 标题与描述唯一性
    seen_t: dict[str, str] = {}
    seen_d: dict[str, str] = {}
    for i in infos:
        if i["title"] in seen_t:
            problems.append(f"{i['rel']}: title 与 {seen_t[i['title']]} 重复")
        seen_t[i["title"]] = i["rel"]
        if i["desc"] in seen_d:
            problems.append(f"{i['rel']}: description 与 {seen_d[i['desc']]} 重复")
        seen_d[i["desc"]] = i["rel"]

    # sitemap 覆盖
    smap = dist / "sitemap.xml"
    if not smap.is_file():
        problems.append("缺少 sitemap.xml")
    else:
        xml = smap.read_text("utf-8")
        locs = set(re.findall(r"<loc>([^<]+)</loc>", xml))
        for i in infos:
            if not i["index"]:
                continue
            if i["canonical"] not in locs:
                problems.append(f"{i['rel']}: sitemap 里没有 {i['canonical']}")
        for loc in locs:
            u = urlparse(loc)
            if not u.scheme or not u.netloc:
                problems.append(f"sitemap 里有非绝对地址：{loc}")

    robots = dist / "robots.txt"
    if not robots.is_file() or "Sitemap:" not in robots.read_text("utf-8"):
        problems.append("robots.txt 缺失或没有声明 Sitemap")

    for extra in ("manifest.webmanifest", "assets/favicon.svg", "assets/img/og.png"):
        if not (dist / extra).is_file():
            problems.append(f"缺少 {extra}")

    print(f"检查页面 {len(infos)} 个")
    if problems:
        print(f"\n发现 {len(problems)} 个问题：")
        for x in problems[:60]:
            print("  ✗", x)
        if len(problems) > 60:
            print(f"  …… 还有 {len(problems) - 60} 个")
        return 1
    print("SEO 自检全部通过 ✔")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(Path(sys.argv[1]) if len(sys.argv) > 1 else None))
