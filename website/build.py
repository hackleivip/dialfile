"""官网生成器：把 templates/ + content.py + 程序注册表 渲染成静态站点。

    python website/build.py            # 输出到 website/dist
    python website/build.py --check    # 构建后跑 SEO 自检

站点是纯静态 HTML，没有构建期依赖（除 Pillow 外不需要任何第三方包），
可以直接丢到任何静态托管上。格式数据来自 filee/registry.py，
所以官网上的格式清单、转换路线和程序里永远一致。
"""

from __future__ import annotations

import json
import shutil
import sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

import content as C  # noqa: E402
import pages as P  # noqa: E402

DIST = HERE / "dist"
TPL = (HERE / "templates" / "base.html").read_text("utf-8")
BUILD_DATE = date.today().isoformat()

BASE = C.SITE["base_url"].rstrip("/")


# --------------------------------------------------------------------------
# 注册表数据
# --------------------------------------------------------------------------

def load_registry() -> dict:
    """从程序里读出分类、格式、可达目标数与热门转换路线。"""
    from filee import registry as R
    from filee.engines import load_all

    load_all()
    reg = R.registry

    cat_formats: dict[str, set[str]] = {}
    cat_engines: dict[str, set[str]] = {}
    for e in reg.all_edges():
        for f in (e.src, e.dst):
            if f == "*":
                continue
            c = R.category_of(f)
            if c:
                cat_formats.setdefault(c, set()).add(f)
                cat_engines.setdefault(c, set()).add(e.engine)

    cats = []
    for key in R.CATEGORY_ORDER:
        fs = sorted(cat_formats.get(key, ()))
        if not fs:
            continue
        cats.append({
            "key": key,
            "label": R.CATEGORY_LABELS.get(key, key),
            "count": len(fs),
            "formats": fs,
            "engines": sorted(cat_engines.get(key, ())),
        })

    targets = {f: len(reg.targets_for(f, 3)) for f in reg.formats()}

    routes = {}
    for src, dst, _desc in C.POPULAR:
        path = reg.plan(src, dst, 3)
        if not path:
            continue
        opts = []
        for e in path:
            for o in e.options:
                d = o.to_dict()
                if d["label"] not in [x["label"] for x in opts]:
                    opts.append(d)
        routes[(src, dst)] = {
            "hops": len(path),
            "steps": [{"src": e.src, "dst": e.dst, "engine": e.engine, "label": e.label}
                      for e in path],
            "engines": [e.engine for e in path],
            "options": opts[:12],
        }

    return {
        "cats": cats,
        "cat_by_key": {c["key"]: c for c in cats},
        "targets": targets,
        "formats": reg.formats(),
        "routes": routes,
        "edge_count": reg.edge_count(),
        "format_count": len(reg.formats()),
        "cat_count": len(cats),
    }


# --------------------------------------------------------------------------
# 渲染
# --------------------------------------------------------------------------

def rel_prefix(path: str) -> str:
    depth = path.count("/")
    return "../" * depth


def abs_url(path: str) -> str:
    # 首页的规范地址用目录形式，避免同一页面出现 index.html 与 / 两个版本
    if not path or path == "index.html":
        return f"{BASE}/"
    return f"{BASE}/{path}"


def render(page: dict) -> str:
    path = page["path"]
    prefix = rel_prefix(path)
    nav = []
    for label, href in C.NAV:
        active = href == path or (path.startswith("convert/") and href == "formats.html")
        cur = ' aria-current="page"' if active else ""
        nav.append(f'<a class="nav-link" href="{prefix}{href}"{cur}>{label}</a>')

    footer = [
        '<div class="footer-col footer-about">'
        '<h2>格式转盘 DialFile</h2>'
        '<p>一个转盘，转出你要的格式。Windows 桌面版格式转换工具，'
        '394 种格式、9639 条转换路线，全部在本机离线完成。</p>'
        f'<p><a href="{C.SITE["repo"]}" rel="noopener">GitHub 仓库</a> · '
        f'<a href="{C.SITE["issues"]}" rel="noopener">问题反馈</a></p>'
        '</div>'
    ]
    for col in C.FOOTER:
        items = []
        for label, href in col["links"]:
            if href == "ISSUES":
                url, rel = C.SITE["issues"], ' rel="noopener"'
            elif href == "RELEASES":
                url, rel = C.RELEASE["all"], ' rel="noopener"'
            elif href == "LICENSE":
                url, rel = C.SITE["license"], ' rel="noopener"'
            elif href.startswith("http"):
                url, rel = href, ' rel="noopener"'
            else:
                url, rel = f"{prefix}{href}", ""
            items.append(f'<li><a href="{url}"{rel}>{label}</a></li>')
        footer.append(f'<div class="footer-col"><h2>{col["title"]}</h2>'
                      f'<ul>{"".join(items)}</ul></div>')

    jsonld = "".join(
        f'<script type="application/ld+json">{json.dumps(x, ensure_ascii=False)}</script>'
        for x in page.get("jsonld", []))

    html = TPL
    rep = {
        "{{TITLE}}": page["title"],
        "{{DESC}}": page["desc"],
        "{{KEYWORDS}}": page.get("keywords", ""),
        "{{ROBOTS}}": page.get("robots", "index, follow"),
        "{{CANON}}": abs_url(path),
        "{{PREFIX}}": prefix,
        "{{OG_TYPE}}": page.get("og_type", "website"),
        "{{OG_TITLE}}": page.get("og_title", page["title"]),
        "{{OG_IMAGE}}": abs_url("assets/img/og.png"),
        "{{JSONLD}}": jsonld,
        "{{NAV}}": "\n      ".join(nav),
        "{{FOOTER}}": "\n    ".join(footer),
        "{{BODY}}": page["body"],
        "{{YEAR}}": str(date.today().year),
        "{{REPO}}": C.SITE["repo"],
    }
    for k, v in rep.items():
        html = html.replace(k, v)
    return html


def write(path: str, html: str) -> None:
    out = DIST / path
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, "utf-8")


# --------------------------------------------------------------------------
# 附属文件
# --------------------------------------------------------------------------

def write_sitemap(pages: list[dict]) -> None:
    rows = []
    for p in pages:
        if p.get("robots", "").startswith("noindex"):
            continue
        rows.append(
            "<url>"
            f"<loc>{abs_url(p['path'])}</loc>"
            f"<lastmod>{BUILD_DATE}</lastmod>"
            f"<changefreq>{p.get('changefreq', 'monthly')}</changefreq>"
            f"<priority>{p.get('priority', '0.6')}</priority>"
            "</url>")
    xml = ('<?xml version="1.0" encoding="UTF-8"?>\n'
           '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
           + "\n".join(rows) + "\n</urlset>\n")
    (DIST / "sitemap.xml").write_text(xml, "utf-8")


def write_robots() -> None:
    (DIST / "robots.txt").write_text(
        "User-agent: *\n"
        "Allow: /\n"
        "\n"
        f"Sitemap: {abs_url('sitemap.xml')}\n", "utf-8")


def write_manifest() -> None:
    m = {
        "name": "格式转盘 DialFile",
        "short_name": "格式转盘",
        "description": "一个转盘，转出你要的格式。本机离线的 Windows 格式转换工具。",
        "lang": "zh-CN",
        "start_url": "./index.html",
        "display": "browser",
        "background_color": "#0b0d1f",
        "theme_color": "#0b0d1f",
        "icons": [
            {"src": "assets/img/icon-192.png", "sizes": "192x192", "type": "image/png"},
            {"src": "assets/img/icon-512.png", "sizes": "512x512", "type": "image/png"},
        ],
    }
    (DIST / "manifest.webmanifest").write_text(
        json.dumps(m, ensure_ascii=False, indent=2), "utf-8")


def copy_assets() -> None:
    src = HERE / "assets"
    for item in src.rglob("*"):
        if item.is_dir():
            continue
        rel = item.relative_to(src)
        out = DIST / "assets" / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(item, out)


# --------------------------------------------------------------------------

def write_cname() -> None:
    domain = C.SITE.get("custom_domain")
    if domain:
        (DIST / "CNAME").write_text(domain + "\n", "utf-8")


def main() -> int:
    data = load_registry()
    pages = P.build_all(data)
    DIST.mkdir(parents=True, exist_ok=True)

    for p in pages:
        write(p["path"], render(p))
    write_sitemap(pages)
    write_robots()
    write_manifest()
    write_cname()
    copy_assets()
    (DIST / ".nojekyll").write_text("", "utf-8")

    # 只清理上一版残留的文件（正常重建时几乎没有），不做整目录删除
    keep = {p["path"] for p in pages} | {
        "sitemap.xml", "robots.txt", "manifest.webmanifest", ".nojekyll", "CNAME"}
    keep |= {f"assets/{p.relative_to(HERE / 'assets').as_posix()}"
             for p in (HERE / "assets").rglob("*") if p.is_file()}
    stale = [f for f in DIST.rglob("*")
             if f.is_file() and f.relative_to(DIST).as_posix() not in keep]
    for f in stale:
        f.unlink()

    print(f"页面 {len(pages)} 个 → {DIST}")
    print(f"格式 {data['format_count']} 种 · 转换路线 {data['edge_count']} 条 · "
          f"大类 {data['cat_count']} 个 · 转换落地页 {len(data['routes'])} 个")
    if stale:
        print(f"清理残留文件 {len(stale)} 个")

    if "--check" in sys.argv:
        import check_seo
        return check_seo.main(DIST)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
