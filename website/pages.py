"""各个页面的正文与结构化数据（JSON-LD）。

每个 build_xxx() 返回一个 dict：
    path / title / desc / keywords / body / jsonld / og_type / priority / changefreq
"""

from __future__ import annotations

import html as _html

import content as C

V = C.RELEASE["version"]
TAG = C.RELEASE["tag"]
DL = C.RELEASE["url"]
REPO = C.SITE["repo"]


# --------------------------------------------------------------------------
# 小工具
# --------------------------------------------------------------------------

def esc(s: object) -> str:
    return _html.escape(str(s), quote=True)


def page(path, title, desc, body, *, keywords="", jsonld=None, og_type="website",
         og_title=None, priority="0.7", changefreq="monthly", robots="index, follow"):
    return {
        "path": path, "title": title, "desc": desc, "keywords": keywords,
        "body": body, "jsonld": jsonld or [], "og_type": og_type,
        "og_title": og_title or title, "priority": priority,
        "changefreq": changefreq, "robots": robots,
    }


ICONS = {
    "dial": '<circle cx="12" cy="12" r="8.5" fill="none" stroke="currentColor" stroke-width="2.4"/>'
            '<circle cx="12" cy="12" r="3" fill="currentColor"/>',
    "route": '<path d="M4 18h4a3 3 0 0 0 3-3V9a3 3 0 0 1 3-3h6" fill="none" stroke="currentColor" '
             'stroke-width="2.2" stroke-linecap="round"/><path d="M17 3l4 3-4 3" fill="none" '
             'stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>',
    "batch": '<rect x="3.5" y="4" width="12" height="12" rx="2.5" fill="none" stroke="currentColor" '
             'stroke-width="2"/><path d="M8.5 20h10a2.5 2.5 0 0 0 2.5-2.5V8" fill="none" '
             'stroke="currentColor" stroke-width="2" stroke-linecap="round"/>',
    "offline": '<path d="M12 3l7 3v6c0 4.2-2.9 7.7-7 9-4.1-1.3-7-4.8-7-9V6z" fill="none" '
               'stroke="currentColor" stroke-width="2" stroke-linejoin="round"/>'
               '<path d="M9 12l2.2 2.2L15.5 10" fill="none" stroke="currentColor" stroke-width="2" '
               'stroke-linecap="round" stroke-linejoin="round"/>',
    "options": '<path d="M5 7h14M5 12h14M5 17h14" stroke="currentColor" stroke-width="2" '
               'stroke-linecap="round"/><circle cx="9" cy="7" r="2" fill="currentColor"/>'
               '<circle cx="15" cy="12" r="2" fill="currentColor"/>'
               '<circle cx="10" cy="17" r="2" fill="currentColor"/>',
    "ffmpeg": '<rect x="3" y="5" width="18" height="14" rx="3" fill="none" stroke="currentColor" '
              'stroke-width="2"/><path d="M10 9.5v5l4.5-2.5z" fill="currentColor"/>',
    "desktop": '<rect x="3" y="4" width="18" height="12" rx="2.5" fill="none" stroke="currentColor" '
               'stroke-width="2"/><path d="M8 20h8M12 16v4" stroke="currentColor" stroke-width="2" '
               'stroke-linecap="round"/>',
    "theme": '<path d="M20 14.5A8.5 8.5 0 0 1 9.5 4a7 7 0 1 0 10.5 10.5Z" fill="currentColor"/>',
    "shield": '<path d="M12 3l7 3v6c0 4.2-2.9 7.7-7 9-4.1-1.3-7-4.8-7-9V6z" fill="none" '
              'stroke="currentColor" stroke-width="2"/>',
    "bolt": '<path d="M13 3L5 14h6l-1 7 8-11h-6z" fill="currentColor"/>',
}


def ico(name: str) -> str:
    return (f'<span class="card-ico"><svg viewBox="0 0 24 24" width="22" height="22" '
            f'aria-hidden="true">{ICONS.get(name, ICONS["dial"])}</svg></span>')


def sec(eyebrow: str, title: str, sub: str, inner: str, *, alt: bool = False,
        tight: bool = False, hid: str = "") -> str:
    cls = "section" + (" alt" if alt else "") + (" tight" if tight else "")
    idattr = f' id="{hid}"' if hid else ""
    head = f'<div class="section-head"><span class="eyebrow">{eyebrow}</span>' \
           f'<h2>{title}</h2><p>{sub}</p></div>' if title else ""
    return f'<section class="{cls}"{idattr}><div class="wrap">{head}{inner}</div></section>'


def shot(src: str, alt: str, caption: str = "", prefix: str = "", cls: str = "shot") -> str:
    cap = f"<figcaption>{caption}</figcaption>" if caption else ""
    return (f'<figure><img class="{cls}" src="{prefix}assets/img/{src}" alt="{esc(alt)}" '
            f'width="1164" height="721" loading="lazy" decoding="async">{cap}</figure>')


def breadcrumb(items: list[tuple[str, str]], prefix: str = "") -> str:
    lis = []
    for i, (label, href) in enumerate(items):
        if i == len(items) - 1:
            lis.append(f'<li aria-current="page">{esc(label)}</li>')
        else:
            lis.append(f'<li><a href="{prefix}{href}">{esc(label)}</a></li>')
    return (f'<nav class="breadcrumb" aria-label="面包屑"><div class="wrap">'
            f'<ol>{"".join(lis)}</ol></div></nav>')


def engine_pill(engine: str) -> str:
    builtin = {"builtin", "pillow", "mupdf", "docx", "openpyxl", "pptx", "reportlab",
               "fonttools", "ebooklib", "extract_msg", "archive", "ffmpeg"}
    label = {
        "builtin": "内置引擎", "pillow": "内置 · Pillow", "mupdf": "内置 · MuPDF",
        "docx": "内置 · python-docx", "openpyxl": "内置 · openpyxl",
        "pptx": "内置 · python-pptx", "reportlab": "内置 · ReportLab",
        "fonttools": "内置 · fontTools", "ebooklib": "内置 · ebooklib",
        "extract_msg": "内置 · extract-msg", "archive": "内置 · 压缩引擎",
        "ffmpeg": "FFmpeg（已内置）", "libreoffice": "需 LibreOffice",
        "ghostscript": "需 Ghostscript", "calibre": "需 calibre",
        "fontforge": "需 FontForge", "pandoc": "需 Pandoc",
    }.get(engine, engine)
    cls = "pill ok" if engine in builtin else "pill opt"
    return f'<span class="{cls}">{esc(label)}</span>'


CAT_DESC = {
    "image": "照片、截图、设计稿和相机 RAW。常见格式装好即用，HEIC、AVIF、JXL 等也能直接读。",
    "vector": "SVG、AI、EPS、PS 等矢量图，可转成位图或 PDF。",
    "pdf": "PDF 读写与处理：转图片、转文档、压缩、拆分、加水印、加页码、加密，以及 PDF/A 归档。",
    "document": "Word、OpenDocument、WPS、Pages、邮件等文档格式。旧版 doc / wps 需要 LibreOffice。",
    "spreadsheet": "Excel、OpenDocument、WPS 表格等。xlsx / csv 由内置引擎直接处理。",
    "presentation": "PowerPoint、Keynote、OpenDocument 演示文稿，可转 PDF 或逐页导出图片。",
    "text": "纯文本、Markdown、HTML、LaTeX、reStructuredText、Org、Jupyter Notebook 等。",
    "ebook": "EPUB、MOBI、AZW、FB2、漫画 CBZ/CBR 等。mobi / azw3 输出需要 calibre。",
    "video": "MP4、MOV、MKV、WEBM、AVI、蓝光 TS 等，由内置 FFmpeg 处理。",
    "audio": "MP3、FLAC、WAV、AAC、OPUS、MIDI 等，由内置 FFmpeg 处理。",
    "subtitle": "SRT、ASS、WebVTT、LRC、SAMI 等字幕格式互转。",
    "archive": "ZIP、7Z、TAR、GZ、BZ2、XZ、ZST 等。rar 解压需要 7-Zip。",
    "font": "TTF、OTF、WOFF、WOFF2、EOT 等网页与桌面字体。",
    "data": "JSON、YAML、TOML、XML、CSV、vCard 等结构化数据互转。",
    "model3d": "GLB、glTF、STL、OBJ、3MF、PLY 等 3D 模型。",
    "geo": "GeoJSON、KML、KMZ、GPX、Shapefile 等地理信息数据。",
    "cad": "DWG、DXF 等 CAD 图纸，可转 PDF、SVG 或图片。",
    "palette": "ASE、ACO、GPL 等调色板文件。",
}

# --------------------------------------------------------------------------
# JSON-LD
# --------------------------------------------------------------------------


def ld_software() -> dict:
    return {
        "@context": "https://schema.org",
        "@type": "SoftwareApplication",
        "name": "格式转盘 DialFile",
        "alternateName": "DialFile",
        "applicationCategory": "UtilitiesApplication",
        "operatingSystem": "Windows 10, Windows 11",
        "softwareVersion": V,
        "releaseNotes": C.RELEASE["notes"],
        "downloadUrl": DL,
        "installUrl": C.RELEASE["notes"],
        "fileSize": C.RELEASE["size"],
        "license": "https://opensource.org/licenses/MIT",
        "isAccessibleForFree": True,
        "offers": {"@type": "Offer", "price": "0", "priceCurrency": "CNY"},
        "description": "一个转盘，转出你要的格式。Windows 桌面版格式转换工具，"
                       "支持 394 种格式、9639 条转换路线，全部在本机离线完成。",
        "url": C.SITE["base_url"],
        "image": f"{C.SITE['base_url']}/assets/img/og.png",
        "publisher": {"@type": "Organization", "name": "格式转盘 DialFile",
                      "url": C.SITE["base_url"]},
        "featureList": [
            "394 种格式、9639 条转换路线、18 个大类",
            "转盘式界面，键盘、鼠标滚轮、拖动都能操作",
            "批量转换，逐个进度，失败不影响其他文件",
            "全部在本机离线完成，文件不上传",
            "内置 FFmpeg，音视频转换开箱即用",
        ],
    }


def ld_website() -> dict:
    return {
        "@context": "https://schema.org",
        "@type": "WebSite",
        "name": "格式转盘 DialFile",
        "url": C.SITE["base_url"],
        "inLanguage": "zh-CN",
        "description": "格式转盘官网：Windows 桌面版格式转换工具，支持 394 种格式，"
                       "本机离线、免费开源。",
    }


def ld_breadcrumb(items: list[tuple[str, str]]) -> dict:
    return {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": n,
             "item": f"{C.SITE['base_url']}/{h}" if h else C.SITE["base_url"]}
            for i, (n, h) in enumerate(items)
        ],
    }


def ld_faq(items: list[dict]) -> dict:
    return {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": x["q"],
             "acceptedAnswer": {"@type": "Answer", "text": x["a"]}}
            for x in items
        ],
    }


def ld_howto(name: str, steps: list[str]) -> dict:
    return {
        "@context": "https://schema.org",
        "@type": "HowTo",
        "name": name,
        "step": [{"@type": "HowToStep", "position": i + 1, "text": s}
                 for i, s in enumerate(steps)],
    }


def faq_html(items: list[dict], prefix: str = "") -> str:
    out = []
    for x in items:
        out.append(
            f'<details><summary>{esc(x["q"])}</summary>'
            f'<div class="faq-body"><p>{esc(x["a"])}</p></div></details>')
    return f'<div class="faq">{"".join(out)}</div>'


# --------------------------------------------------------------------------
# 首页
# --------------------------------------------------------------------------

def build_index(data: dict) -> dict:
    pills = "".join(f'<span class="pill">{esc(p)}</span>' for p in C.HERO["pills"])
    stats = "".join(f'<div class="stat"><b>{esc(n)}</b><span>{esc(l)}</span></div>'
                    for n, l in C.STATS)
    steps = "".join(
        f'<div class="step"><div class="num">{i + 1}</div><h3>{esc(t)}</h3><p>{esc(d)}</p></div>'
        for i, (t, d) in enumerate(C.STEPS))
    feats = "".join(
        f'<article class="card">{ico(f["icon"])}<h3>{esc(f["title"])}</h3>'
        f'<p>{esc(f["desc"])}</p></article>' for f in C.FEATURES)

    cats = "".join(
        f'<a class="cat" href="formats.html#{c["key"]}"><b>{esc(c["label"])}'
        f'<span>{c["count"]} 种</span></b>'
        f'<div class="sample">{esc(" · ".join(c["formats"][:6]).upper())}</div></a>'
        for c in data["cats"])

    popular = "".join(
        f'<li><a class="chip" href="convert/{s}-to-{d}.html">{s.upper()} → {d.upper()}</a></li>'
        for (s, d) in data["routes"])

    gallery = (
        '<div class="grid cols-2">'
        + shot("dial.png", "格式转盘主界面：外圈是分类，内圈是目标格式，中心显示当前目标格式和开始转换按钮",
               "转盘主界面：外圈分类、内圈格式、中心是当前目标和「开始转换」")
        + shot("done.png", "转换完成后的界面：任务列表显示每个文件的结果，右侧可以直接打开、另存为或定位文件夹",
               "转换完成：逐个文件显示结果，可打开、另存为、定位文件夹或整批打包")
        + shot("settings.png", "设置页：输出位置、深色主题、窗口置顶、关闭到托盘和全局热键",
               "设置页：输出位置、主题、窗口置顶、关闭到托盘、全局热键")
        + shot("theme-light.png", "浅色主题下的转盘界面", "浅色主题：和深色一样好用，白天不刺眼")
        + "</div>")

    optional = "".join(
        f'<tr><td><b>{esc(o["name"])}</b></td><td>{esc(o["size"])}</td>'
        f'<td>{esc(o["use"])}</td><td>{esc(o["how"])}</td></tr>' for o in C.OPTIONAL)

    body = f"""
<section class="hero"><div class="wrap hero-grid">
  <div>
    <span class="eyebrow">Windows 桌面版 · {TAG}</span>
    <h1>{C.HERO["title_html"]}</h1>
    <p class="hero-sub">{esc(C.HERO["sub"])}</p>
    <div class="hero-actions">
      <a class="btn primary big" href="download.html">免费下载<span class="btn-sub">{esc(C.RELEASE["size"])} · Windows 10/11</span></a>
      <a class="btn big" href="formats.html">查看支持的格式</a>
    </div>
    <div class="hero-meta">{pills}</div>
  </div>
  <div>{shot("dial.png", "格式转盘主界面：外圈是分类，内圈是目标格式，中心显示当前目标格式和开始转换按钮")}</div>
</div></section>

{sec("数据", "一个转盘背后是多大的格式库",
     "格式、路线、分类数量都来自程序内置的注册表，官网上的数字和软件里显示的完全一致。",
     f'<div class="stats">{stats}</div>', alt=True, tight=True)}

{sec("上手", "三步就能转好一个文件",
     "没有复杂的设置面板，也没有层层展开的菜单。", f'<div class="steps">{steps}</div>')}

{sec("能力", "转换器该有的都有，不该有的一概没有",
     "我们把常用的做扎实，把用不上的东西全部砍掉。",
     f'<div class="grid cols-4">{feats}</div>', alt=True)}

{sec("格式", "18 个大类，394 种格式",
     "程序会自动规划格式之间的最佳路径，必要时经由 PDF、图片这类枢纽格式中转，最多 3 跳。",
     f'<div class="cat-grid">{cats}</div>'
     f'<div style="margin-top:26px"><h3>热门转换</h3>'
     f'<ul class="chips">{popular}</ul>'
     f'<p style="margin-top:16px"><a href="formats.html">查看全部 {data["format_count"]} 种格式 →</a></p></div>')}

{sec("界面", "真实界面，不是效果图",
     "下面这些截图都取自程序本身。", gallery, alt=True)}

{sec("组件", "装好就能用，需要更多再补",
     "主程序和 FFmpeg 已经打包在安装包里；体积大的引擎是可选的，"
     "可以安装时勾选，也可以以后自己装上。",
     '<div class="table-wrap"><table><thead><tr>'
     '<th>组件</th><th>体积</th><th>用来做什么</th><th>怎么装</th></tr></thead>'
     f'<tbody>{optional}</tbody></table></div>'
     '<p class="note" style="margin-top:18px">没装的组件不影响主程序，'
     '只是对应的格式用不了；转换时程序会明确告诉你是缺哪个组件。</p>')}

{sec("常见问题", "关于价格、隐私、格式和使用方法的简短回答",
     "更多问题见常见问题页面。", faq_html(C.FAQ[:6]) +
     '<p style="margin-top:18px"><a href="faq.html">查看全部常见问题 →</a></p>', alt=True)}

<section class="section"><div class="wrap"><div class="cta">
  <h2>现在就把它装到电脑上</h2>
  <p>免费下载，无需注册，装完就能用。文件全程留在你的电脑里。</p>
  <div class="hero-actions">
    <a class="btn primary big" href="download.html">下载 {TAG}</a>
    <a class="btn big" href="{REPO}" rel="noopener">在 GitHub 上查看源码</a>
  </div>
</div></div></section>
"""

    return page(
        "index.html",
        f"格式转盘 DialFile —— 一个转盘，转出你要的格式 | 本机离线文件格式转换工具",
        f"格式转盘（DialFile）是 Windows 桌面版格式转换工具：支持 {data['format_count']} 种格式、"
        f"{data['edge_count']} 条转换路线、{data['cat_count']} 个大类，"
        "转盘式界面、批量转换、完全本机离线、免费开源 MIT。",
        body,
        keywords="格式转换,文件转换,格式转盘,DialFile,离线转换,图片转换,PDF转换,视频转换,批量转换,Windows",
        jsonld=[ld_website(), ld_software()],
        priority="1.0", changefreq="weekly")


# --------------------------------------------------------------------------
# 功能页
# --------------------------------------------------------------------------

OPTIONS_TABLE = [
    ("图片", "质量、缩放、裁剪、转灰度、旋转、去除元数据、透明底填充色、DPI"),
    ("PDF", "页范围、压缩、图片质量、渲染分辨率、转灰度、页面旋转、水印文字与不透明度、加页码、打开密码、拆分方式与参数"),
    ("视频", "视频编码、画质（CRF）、编码速度、分辨率、帧率、保留字幕轨、起始时间、时长、均分段落数"),
    ("音频", "音频编码、音频码率、音量归一化、起始时间、时长"),
    ("GIF", "GIF 帧率、最大宽度、播放速度"),
    ("文档", "纸张、页边距、正文字号、保留图片、文本编码"),
    ("表格", "工作表、CSV 分隔符、文本编码、首行是否是表头、导出全部工作表"),
    ("演示文稿", "渲染分辨率、包含备注、合并为单文件"),
    ("电子书", "书名、作者、语言、保留封面、生成目录"),
    ("压缩包", "解压密码、压缩级别、保留目录结构"),
    ("字体", "子集化字符、输出封装、去除子例程"),
    ("数据", "缩进、文本编码、键排序、首行是否是表头"),
    ("地理数据", "纬度列名、经度列名、输入坐标系、UTM 带号、小数位"),
    ("CAD", "线条颜色、线宽、背景色、视角、渲染倍率"),
    ("字幕", "文本编码、帧率、是否写 UTF-8 BOM"),
]


def build_features(data: dict) -> dict:
    feats = "".join(
        f'<article class="card">{ico(f["icon"])}<h3>{esc(f["title"])}</h3>'
        f'<p>{esc(f["desc"])}</p></article>' for f in C.FEATURES)
    opts = "".join(f'<tr><td><b>{esc(a)}</b></td><td>{esc(b)}</td></tr>' for a, b in OPTIONS_TABLE)

    body = f"""
{breadcrumb([("首页", "index.html"), ("功能", "features.html")])}
<div class="page-head"><div class="wrap">
  <span class="eyebrow">功能</span>
  <h1>功能特性</h1>
  <p>格式转盘把「选格式」这件事做成了转盘，其余部分都按桌面软件该有的样子做：
     批量、离线、可调参数、结果就在手边。</p>
</div></div>

{sec("总览", "八个核心能力", "下面逐条展开。", f'<div class="grid cols-4">{feats}</div>', alt=True)}

{sec("转盘", "转盘是怎么工作的", "外圈、内圈、中心各管一件事。", f'''
<div class="grid cols-3">
  <article class="card"><h3>外圈：分类</h3><p>图片、文档、表格、演示、PDF、电子书、音视频、字幕、压缩包……共 {data["cat_count"]} 个大类，外加一个「推荐」分类，装着当前文件最常用的目标格式。</p></article>
  <article class="card"><h3>内圈：目标格式</h3><p>当前分类下能转出的格式。程序只会列出真正可用的目标，不会给你一个转不了的选项。</p></article>
  <article class="card"><h3>中心：当前目标</h3><p>显示「源格式 → 目标格式」和待转换的文件数量，正中间就是「开始转换」按钮。</p></article>
</div>
<p class="note" style="margin-top:18px">操作方式：鼠标滚轮或拖动内圈转动，方向键换格式、换分类，直接点扇区也能选中；
指针永远指向正上方那一格，所以「当前选中的」永远一目了然。</p>
''', hid="dial")}

{sec("路由", "没有直接转换？程序自己找路", "把每条转换当成图上的一条边。", f'''
<div class="prose">
  <p>格式之间不是两两都能直接转的。格式转盘把每条转换实现成图上的一条边，
     转换时用最短路径算法（Dijkstra）在图上找一条最省事的链路：优先走直接的边，
     没有就直接的边就经由 PDF、图片这类「枢纽格式」中转，最多 3 跳。</p>
  <p>所以你只需要选目标格式。比如某个冷门格式不能直接转成你要的结果，
     程序会先把它转成枢纽格式，再转成目标，中间过程完全自动。
     当前注册表里共有 <b>{data["edge_count"]}</b> 条转换路线，
     组合上多跳中转之后，可达的转换组合超过 4 万种。</p>
  <p class="note">右侧的「目标」区域会显示当前这条链路经过了哪些步骤，
     点开「选项」还能看到每一步能调哪些参数。</p>
</div>
''', alt=True, hid="route")}

{sec("批量", "一次转一批，失败不影响其他", "批量是默认能力，不是高级功能。", f'''
<div class="grid cols-2">
  <article class="card"><h3>并行转换</h3><p>多个文件同时处理，任务列表里逐个显示进度和耗时。
     吃 CPU 的引擎（FFmpeg、LibreOffice）会自动限制并发，不会把电脑卡死。</p></article>
  <article class="card"><h3>互不影响</h3><p>某个文件格式损坏或缺少引擎时，只有它自己失败，
     其余文件照常完成，结束后会明确告诉你是哪个文件、什么原因。</p></article>
  <article class="card"><h3>整批打包</h3><p>转换完点「打包保存」，可以把这一批结果存成一个 ZIP，
     发给别人或归档都方便。</p></article>
  <article class="card"><h3>再转一批</h3><p>点「再转一批」清空任务列表，接着处理下一组文件，不用重启程序。</p></article>
</div>
''', hid="batch")}

{sec("参数", "每个格式都有能调的参数", "不动它就用默认值，想精细控制时也够用。", f'''
<p class="section-head" style="margin-bottom:20px">选中目标格式后点右侧的「选项」，可以调下面这些参数（不同格式显示的参数不同）：</p>
<div class="table-wrap"><table><thead><tr><th>格式类别</th><th>可调参数</th></tr></thead>
<tbody>{opts}</tbody></table></div>
''', alt=True, hid="options")}

{sec("输出", "结果就在你手边", "转换完不用到处找文件。", f'''
<div class="grid cols-2">
  <article class="card"><h3>默认写在源文件旁边</h3><p>文件名不变、扩展名换成目标格式，一眼就能对上。
     想统一放一个地方，可以在「设置 → 输出位置」里改成固定文件夹。</p></article>
  <article class="card"><h3>四种后续操作</h3><p>每个结果后面直接给：打开、另存为、所在文件夹；
     整批还有「打开输出文件夹」和「打包保存」。</p></article>
</div>
''', hid="output")}

{sec("外壳", "它是一个正经的桌面软件", "不是套了个网页壳，是按桌面软件的习惯做的。", f'''
<div class="grid cols-3">
  <article class="card">{ico("desktop")}<h3>无边框窗口</h3><p>自绘标题栏，窗口可以拖动、最大化、最小化，和系统窗口一样顺手。</p></article>
  <article class="card">{ico("bolt")}<h3>全局热键</h3><p>默认 Ctrl+Alt+D 随时唤出或隐藏窗口，热键可以在设置里改成你习惯的组合。</p></article>
  <article class="card">{ico("shield")}<h3>托盘与置顶</h3><p>关闭按钮默认缩到托盘而不是退出；窗口可以设为始终置顶，边看边转。</p></article>
  <article class="card">{ico("batch")}<h3>单实例接力</h3><p>已经开着程序时再拖文件进去，会直接交给它处理，不会开出一堆窗口。</p></article>
  <article class="card">{ico("theme")}<h3>三种主题</h3><p>浅色、深色、跟随系统，标题栏的月亮按钮或「关于」页都能一键切换。</p></article>
  <article class="card">{ico("offline")}<h3>关于页</h3><p>简介、主题、更新、声明、赞助和 GitHub 入口都在这里，版本号和更新检查也在这。</p></article>
</div>
''', alt=True, hid="shell")}

{sec("隐私", "离线，是默认状态", "不是「可以离线」，是「本来就离线」。", f'''
<div class="prose">
  <p>所有转换都在本机完成：没有上传、没有账号、没有遥测、没有广告。
     程序只有一个联网动作——「检查更新」时去 GitHub 读取最新版本号，
     而且这一步可以在「关于 → 更新」里关掉。</p>
  <p>安装可选组件（LibreOffice、Ghostscript、7-Zip）时会联网下载安装包，
     这件事由你在安装时决定，程序不会自作主张。</p>
  <p><a href="privacy.html">查看完整隐私政策 →</a></p>
</div>
''', hid="privacy")}
"""

    return page(
        "features.html",
        "功能特性 —— 格式转盘 DialFile | 转盘选格式、批量转换、参数可调",
        "格式转盘的功能特性：转盘式选格式、自动多跳路由、批量转换、几十项可调转换参数、"
        "内置 FFmpeg、托盘与全局热键、深浅主题，全部在本机离线完成。",
        body,
        keywords="格式转盘功能,转盘界面,批量转换,转换参数,离线转换,全局热键",
        jsonld=[ld_breadcrumb([("首页", ""), ("功能", "features.html")])],
        priority="0.8")


# --------------------------------------------------------------------------
# 格式页
# --------------------------------------------------------------------------

def build_formats(data: dict) -> dict:
    toc = "".join(
        f'<li><a href="#{c["key"]}">{esc(c["label"])}（{c["count"]} 种）</a></li>'
        for c in data["cats"])
    sections = []
    for c in data["cats"]:
        chips = "".join(f'<li><span class="chip">{esc(f.upper())}</span></li>' for f in c["formats"])
        engines = "".join(engine_pill(e) for e in c["engines"])
        sections.append(
            f'<section class="section tight" id="{c["key"]}"><div class="wrap">'
            f'<h2>{esc(c["label"])} <span class="pill accent">{c["count"]} 种</span></h2>'
            f'<p style="color:var(--text-2);max-width:760px">{esc(CAT_DESC.get(c["key"], ""))}</p>'
            f'<div style="display:flex;flex-wrap:wrap;gap:6px;margin:10px 0">{engines}</div>'
            f'<ul class="chips">{chips}</ul></div></section>')

    rows = []
    cat_of = {}
    for c in data["cats"]:
        for f in c["formats"]:
            cat_of[f] = c["label"]
    for f in sorted(data["formats"]):
        rows.append(
            f'<tr><td><code>{esc(f.upper())}</code></td>'
            f'<td>{esc(cat_of.get(f, "—"))}</td>'
            f'<td class="num">{data["targets"].get(f, 0)}</td></tr>')

    popular = "".join(
        f'<li><a class="chip" href="convert/{s}-to-{d}.html">{s.upper()} → {d.upper()}</a></li>'
        for (s, d) in data["routes"])

    body = f"""
{breadcrumb([("首页", "index.html"), ("格式", "formats.html")])}
<div class="page-head"><div class="wrap">
  <span class="eyebrow">格式</span>
  <h1>支持 {data["format_count"]} 种格式、{data["edge_count"]} 条转换路线</h1>
  <p>下面是程序内置注册表的完整清单：{data["cat_count"]} 个大类、每种格式能转出多少种目标。
     清单由程序代码直接导出，和软件里显示的完全一致。</p>
</div></div>

<div class="wrap"><div class="toc"><h2>目录</h2><ol>{toc}</ol></div>
<h2 style="margin-top:0">热门转换</h2>
<ul class="chips" style="margin-bottom:8px">{popular}</ul>
<p style="color:var(--text-3);font-size:14px">点任意一项可以看具体怎么做、经过哪些步骤、能调哪些参数。</p>
</div>

{"".join(sections)}

{sec("清单", f"全部 {data['format_count']} 种格式一览",
     "「可转目标」是这种格式在最多 3 跳之内能转出的格式数量。",
     '<div class="table-wrap"><table><thead><tr>'
     '<th>格式</th><th>分类</th><th>可转目标</th></tr></thead>'
     f'<tbody>{"".join(rows)}</tbody></table></div>', alt=True, hid="all")}
"""
    return page(
        "formats.html",
        f"格式大全 —— {data['format_count']} 种格式、{data['edge_count']} 条转换路线 | 格式转盘",
        f"格式转盘支持 {data['cat_count']} 个大类共 {data['format_count']} 种格式："
        "图片、矢量、PDF、文档、表格、演示、文本、电子书、视频、音频、字幕、压缩包、字体、数据、"
        "3D 模型、地理数据、CAD、调色板，并提供 9639 条转换路线。",
        body,
        keywords="支持格式,格式列表,图片格式,文档格式,视频格式,音频格式,转换路线",
        jsonld=[ld_breadcrumb([("首页", ""), ("格式", "formats.html")])],
        priority="0.9", changefreq="weekly")


# --------------------------------------------------------------------------
# 下载页
# --------------------------------------------------------------------------

def build_download(data: dict) -> dict:
    optional = "".join(
        f'<tr><td><b>{esc(o["name"])}</b></td><td>{esc(o["size"])}</td>'
        f'<td>{esc(o["use"])}</td><td>{esc(o["how"])}</td></tr>'
        for o in C.OPTIONAL if not o["builtin"])

    body = f"""
{breadcrumb([("首页", "index.html"), ("下载", "download.html")])}
<div class="page-head"><div class="wrap">
  <span class="eyebrow">下载</span>
  <h1>下载格式转盘 {TAG}</h1>
  <p>一个安装包，装完就能用。主程序和 FFmpeg 都在包里，不需要另外装任何运行环境。</p>
</div></div>

<section class="section tight"><div class="wrap"><div class="grid cols-2">
  <div class="card">
    <h3>Windows 安装包（推荐）</h3>
    <p style="margin-bottom:16px">适用于 64 位的 Windows 10（1809 及以上）与 Windows 11。</p>
    <a class="btn primary big" href="{DL}" rel="noopener">下载 {esc(C.RELEASE["file"])}</a>
    <p style="margin-top:14px;color:var(--text-3);font-size:14px">
      版本 {TAG} · {esc(C.RELEASE["size"])} · 发布于 {esc(C.RELEASE["date"])}</p>
    <div class="copy-row" style="margin-top:10px">
      <code id="sha">{esc(C.RELEASE["sha256"])}</code>
      <button class="btn small" type="button" data-copy="{esc(C.RELEASE["sha256"])}">复制 SHA256</button>
    </div>
    <p style="margin-top:12px;color:var(--text-3);font-size:13.5px">
      校验方法：PowerShell 里运行
      <code>Get-FileHash {esc(C.RELEASE["file"])} -Algorithm SHA256</code>，
      结果应与上面一致。</p>
  </div>
  <div class="card">
    <h3>安装前需要知道</h3>
    <ul style="color:var(--text-2);font-size:15px">
      <li>默认装给当前用户，<b>不需要管理员权限</b>。</li>
      <li>目标电脑没有 WebView2 运行时的话，安装包会自动补装（需联网，约 1~2 分钟）。</li>
      <li>缺少 .NET Framework 4.7.2 及以上时，安装包会提示并尝试安装 4.8。</li>
      <li>VC++ 运行库已经随程序内置，不用装。</li>
      <li>安装时会先弹一张「环境检查」清单，告诉你哪些已就绪、哪些要补。</li>
      <li>装完可以直接从开始菜单或桌面图标启动。</li>
    </ul>
    <p style="margin-top:14px"><a href="{C.RELEASE['all']}" rel="noopener">查看全部版本 →</a></p>
  </div>
</div></div></section>

{sec("步骤", "安装步骤", "整个过程一分钟左右。", f'''
<ol class="prose" style="font-size:16px">
  <li>下载 <code>{esc(C.RELEASE["file"])}</code>，双击运行。</li>
  <li>看一眼「环境检查」清单，点确定继续。</li>
  <li>选择安装位置（默认在当前用户目录下），需要的话勾选可选组件。</li>
  <li>点「安装」，完成后勾选「启动格式转盘」即可。</li>
</ol>
<p class="note">如果你要装可选组件（LibreOffice / Ghostscript / 7-Zip），
请在安装向导里选择「为所有用户安装」，或右键安装包选「以管理员身份运行」。
以「仅为我安装」方式安装时，这些组件会被跳过，主程序不受影响。</p>
''', alt=True, hid="install")}

{sec("组件", "可选组件", "不装也能用，只是对应的格式用不了。", f'''
<div class="table-wrap"><table><thead><tr>
<th>组件</th><th>体积</th><th>用来做什么</th><th>怎么装</th></tr></thead>
<tbody>{optional}</tbody></table></div>
<p class="note" style="margin-top:16px">已经装过这些程序的话，格式转盘会自动找到并使用，不会重复下载。</p>
''', hid="optional")}

{sec("其他", "其他获取方式", "不想装安装包，或者想自己动手。", f'''
<div class="grid cols-2">
  <article class="card"><h3>从源码运行</h3>
    <p>需要 Python 3.13。克隆仓库后执行
    <code>pip install -r requirements.txt</code>，
    再运行 <code>python tools/fetch_deps.py</code> 下载 FFmpeg，
    最后 <code>python dialfile.py</code> 启动桌面版。</p></article>
  <article class="card"><h3>自己打包</h3>
    <p>仓库里有完整的打包脚本：<code>python build_desktop.py</code> 生成绿色目录，
    <code>python build_installer.py</code> 生成安装包（需要 Inno Setup）。
    详见 README。</p></article>
</div>
''', alt=True, hid="other")}
"""
    return page(
        "download.html",
        f"下载格式转盘 {TAG} —— Windows 安装包 | 本机离线格式转换工具",
        f"下载格式转盘 DialFile {TAG}：适用于 64 位 Windows 10 / 11 的安装包，"
        f"{C.RELEASE['size']}，内置 FFmpeg，无需管理员权限，并提供 SHA256 校验值。",
        body,
        keywords="下载,安装包,Windows,格式转盘下载,DialFile下载",
        jsonld=[ld_breadcrumb([("首页", ""), ("下载", "download.html")]), ld_software()],
        priority="0.9", changefreq="weekly")


# --------------------------------------------------------------------------
# 使用教程
# --------------------------------------------------------------------------

def build_guide(data: dict) -> dict:
    keys = "".join(f'<tr><td><kbd>{esc(k)}</kbd></td><td>{esc(v)}</td></tr>'
                   for k, v in C.SHORTCUTS)
    scenes = []
    for s in C.SCENES:
        lis = "".join(f"<li>{esc(x)}</li>" for x in s["steps"])
        scenes.append(f'<article class="card"><h3>{esc(s["title"])}</h3>'
                      f'<ol style="color:var(--text-2);font-size:15px">{lis}</ol></article>')

    body = f"""
{breadcrumb([("首页", "index.html"), ("使用教程", "guide.html")])}
<div class="page-head"><div class="wrap">
  <span class="eyebrow">使用教程</span>
  <h1>从安装到会用，只要五分钟</h1>
  <p>这一页按「先上手、再导览、最后是常见场景」的顺序写，看完就能熟练使用。</p>
</div></div>

{sec("快速开始", "三步转好第一个文件", "装好之后的第一件事。", f'''
<div class="steps">
  <div class="step"><div class="num">1</div><h3>添加文件</h3><p>把文件拖进窗口，或点右侧「添加」（Ctrl+O）。列表里会显示每个文件的扩展名和大小。</p></div>
  <div class="step"><div class="num">2</div><h3>选目标格式</h3><p>外圈选分类，内圈选格式。程序默认会停在最常用的目标上，比如图片会停在 JPG。</p></div>
  <div class="step"><div class="num">3</div><h3>开始转换</h3><p>点中心的「开始转换」或按 Enter。进度走完后，结果就在源文件旁边。</p></div>
</div>
<p class="note" style="margin-top:20px">想一次处理很多文件：一次全选拖进来就行，
程序会并行转换，任务列表里逐个显示进度。</p>
''', hid="quickstart")}

{sec("界面导览", "界面上的每一块是干什么的", "左边是转盘，右边是文件与任务。", f'''
<div class="grid cols-2">
  {shot("dial.png", "格式转盘主界面，左侧是转盘，右侧是文件、目标、输出位置和任务列表", "主界面：左边转盘，右边文件与任务")}
  <div>
    <article class="card" style="margin-bottom:14px"><h3>顶部页签</h3>
      <p>转盘、队列、格式、引擎、设置、关于。日常只用「转盘」；想看当前任务详情去「队列」，
      想查某种格式能转成什么去「格式」，想知道哪些引擎可用去「引擎」。</p></article>
    <article class="card" style="margin-bottom:14px"><h3>右侧面板</h3>
      <p>文件列表 → 目标（源格式 → 目标格式 + 选项）→ 输出到 → 任务。
      转换完成后每个结果后面都有「打开 / 另存为 / 所在文件夹」。</p></article>
    <article class="card"><h3>标题栏</h3>
      <p>左边是程序名和版本号，右边依次是主题切换、最小化、最大化、关闭。
      窗口可以直接拖动标题栏移动。</p></article>
  </div>
</div>
''', alt=True, hid="tour")}

{sec("快捷键", "键盘就能完成全部操作", "不用离开键盘。", f'''
<div class="table-wrap" style="max-width:720px"><table><thead><tr>
<th>按键</th><th>作用</th></tr></thead><tbody>{keys}</tbody></table></div>
''', hid="shortcuts")}

{sec("场景", "五个最常见的场景", "照着做就行。", f'<div class="grid cols-2">{"".join(scenes)}</div>', alt=True, hid="scenes")}

{sec("技巧", "几个值得知道的小技巧", "用对了能省不少事。", f'''
<div class="grid cols-3">
  <article class="card"><h3>先看「目标」</h3><p>右侧「目标」会显示当前的转换链路，
  如果需要中转，这里会写清楚经过哪些步骤。</p></article>
  <article class="card"><h3>参数只影响当前这次</h3><p>「选项」里的参数改完只对这一次转换生效，
  不会改全局设置，也不会影响下一个文件。</p></article>
  <article class="card"><h3>输出位置可以固定</h3><p>「设置 → 输出位置」改成指定文件夹后，
  所有结果都写到那里，适合把转换结果统一归档。</p></article>
  <article class="card"><h3>拖不进来就用「添加」</h3><p>从资源管理器拖进窗口的文件拿不到路径，
  结果会写到默认输出目录；用「添加」按钮或命令行启动则按路径转换，结果在源文件旁边。</p></article>
  <article class="card"><h3>热键随时唤出</h3><p>默认 Ctrl+Alt+D 唤出或隐藏窗口，
  配合「关闭到托盘」，可以把它当成后台小工具用。</p></article>
  <article class="card"><h3>引擎缺失会明确提示</h3><p>某个格式需要 LibreOffice 等外部程序时，
  任务会失败并写明缺哪个组件，装上再转即可。</p></article>
</div>
''', hid="tips")}

{sec("排查", "遇到问题先看这里", "大多数问题都能自己解决。", f'''
<div class="prose">
  <h3>程序启动后没有窗口</h3>
  <p>多半是系统缺少 WebView2 运行时。重新运行安装包会自动补装；
  也可以从微软官网下载安装 WebView2 Runtime。</p>
  <h3>doc / xls / ppt / wps 转不了</h3>
  <p>这些旧版办公格式需要 LibreOffice。重新运行安装包并勾选该组件，
  或自行安装 LibreOffice 后重启程序。</p>
  <h3>rar 解压失败</h3>
  <p>需要 7-Zip。安装包里可以勾选，也可以自行安装。</p>
  <h3>结果没在源文件旁边</h3>
  <p>如果文件是从资源管理器拖进窗口的，结果会写到默认输出目录；
  用「添加」按钮或命令行参数进入的文件才会按路径转换。</p>
  <h3>转换报「格式不支持」</h3>
  <p>检查一下扩展名是否正确，以及目标格式是否在「格式」页签的可选范围内。
  也可以到 <a href="formats.html">格式大全</a> 查这种格式能转出多少种目标。</p>
</div>
''', alt=True, hid="troubleshoot")}
"""
    return page(
        "guide.html",
        "使用教程 —— 格式转盘 DialFile | 三步上手、界面导览、快捷键",
        "格式转盘使用教程：三步完成第一次转换、界面各区域说明、全部快捷键、"
        "五个常见场景（批量图片、PDF 导出图片、视频转音频、文档转 PDF、数据格式互转）与故障排查。",
        body,
        keywords="使用教程,怎么用,快速开始,快捷键,格式转换教程",
        jsonld=[ld_breadcrumb([("首页", ""), ("使用教程", "guide.html")]),
                ld_howto("用格式转盘转换文件", [
                    "把文件拖进窗口，或点右侧「添加」按钮。",
                    "在转盘上选好目标格式：外圈选分类，内圈选格式。",
                    "点「开始转换」或按 Enter，结果默认写在源文件旁边。",
                ])],
        priority="0.8")


# --------------------------------------------------------------------------
# 常见问题
# --------------------------------------------------------------------------

def build_faq(data: dict) -> dict:
    body = f"""
{breadcrumb([("首页", "index.html"), ("常见问题", "faq.html")])}
<div class="page-head"><div class="wrap">
  <span class="eyebrow">常见问题</span>
  <h1>常见问题</h1>
  <p>关于价格、隐私、支持格式和使用方法的简短回答。找不到答案？
     可以到 <a href="{C.SITE['issues']}" rel="noopener">GitHub Issues</a> 提问。</p>
</div></div>

<section class="section tight"><div class="wrap"><div class="prose">
{faq_html(C.FAQ)}
</div></div></section>
"""
    return page(
        "faq.html",
        "常见问题 —— 格式转盘 DialFile | 免费吗、会上传吗、支持哪些格式",
        "格式转盘的常见问题：是否免费、文件是否会上传、支持哪些操作系统和格式、"
        "是否需要装 Office、能否批量转换、结果保存在哪里、怎么更新和卸载。",
        body,
        keywords="常见问题,FAQ,免费,离线,隐私,支持格式,批量转换",
        jsonld=[ld_breadcrumb([("首页", ""), ("常见问题", "faq.html")]), ld_faq(C.FAQ)],
        priority="0.8")


# --------------------------------------------------------------------------
# 关于
# --------------------------------------------------------------------------

def build_about(data: dict) -> dict:
    third = "".join(
        f'<tr><td><b>{esc(o["name"])}</b></td><td>{esc(o["use"])}</td></tr>'
        for o in C.OPTIONAL)
    body = f"""
{breadcrumb([("首页", "index.html"), ("关于", "about.html")])}
<div class="page-head"><div class="wrap">
  <span class="eyebrow">关于</span>
  <h1>关于格式转盘</h1>
  <p>一个转盘，转出你要的格式。</p>
</div></div>

<section class="section tight"><div class="wrap"><div class="prose">
  <h2>它是什么</h2>
  <p>格式转盘（DialFile）是一款 Windows 桌面版的格式转换工具：把文件拖进窗口，
     在转盘上选好目标格式，点一下「开始转换」就好。
     覆盖 {data["cat_count"]} 个大类、{data["format_count"]} 种格式、{data["edge_count"]} 条转换路线，
     程序会自动规划最省事的那条路。</p>
  <p>所有转换都在你自己的电脑上完成：不上传文件、不联网、不收集任何个人信息。</p>

  <h2>为什么做成转盘</h2>
  <p>传统的转换工具要么让你在长长的下拉列表里翻格式，要么让你先选「输入类型」再选「输出类型」。
     格式转盘把这件事改成一个更符合直觉的动作：外圈是分类，内圈是格式，指针指向哪个就是哪个。
     滚轮、拖动、点扇区、方向键都能操作，选格式这件事本身变得很快。</p>

  <h2>几条设计原则</h2>
  <ul>
    <li><b>离线优先。</b>文件不出本机是默认状态，不是可选功能。</li>
    <li><b>能做就自动做。</b>多跳中转、并行转换、失败隔离，都不需要用户配置。</li>
    <li><b>该有的都有，不该有的不添。</b>没有账号、没有广告、没有水印、没有遥测。</li>
    <li><b>参数可以细调，但不调也能用。</b>默认值就是最常用的那一档。</li>
  </ul>

  <h2>技术栈</h2>
  <p>界面是自绘的无边框窗口加转盘式前端，转换内核由 Python 编写，
     格式注册表把每条转换建模成图上的一条边，路由用 Dijkstra 最短路径算法规划。
     图片、PDF、文档、表格、演示、电子书、字幕、压缩、字体、数据、3D、地理、CAD、调色板
     各有专门的引擎；音视频由内置的 FFmpeg 处理。</p>
</div></div></section>

{sec("版本", "当前版本", "", f'''
<div class="grid cols-3">
  <article class="card"><h3>版本</h3><p>{TAG}（发布于 {esc(C.RELEASE["date"])}）</p></article>
  <article class="card"><h3>平台</h3><p>64 位 Windows 10（1809 及以上）/ Windows 11</p></article>
  <article class="card"><h3>许可证</h3><p>MIT 开源，可自由使用、修改和再分发</p></article>
</div>
<p style="margin-top:18px"><a href="changelog.html">查看更新日志 →</a> ·
<a href="{C.RELEASE['notes']}" rel="noopener">本次发布说明 →</a></p>
''', alt=True, hid="version")}

{sec("组件", "第三方组件", "版权归各自作者所有，按其各自的许可协议授权。", f'''
<div class="table-wrap"><table><thead><tr><th>组件</th><th>用途</th></tr></thead>
<tbody>{third}</tbody></table></div>
<p class="note" style="margin-top:16px">FFmpeg 以 GPL-3.0 授权，随安装包分发，
许可证文本见仓库中的 <code>filee/bin/LICENSE-FFmpeg.txt</code>。
LibreOffice（MPL-2.0）、Ghostscript（AGPL-3.0）、7-Zip（LGPL-2.1）、calibre、FontForge
属于可选组件，不随安装包分发。</p>
''', hid="third-party")}

{sec("赞助", "请我喝杯咖啡", "如果这个小工具帮你省下了时间。", f'''
<div class="prose">
  <p>格式转盘完全免费，也没有广告。如果你觉得它有用，欢迎随手赞助一杯咖啡，金额随意。
     每一份支持，都是继续把它做下去的动力。</p>
  <p>赞助入口在程序的「关于」页：点「赞助」按钮会弹出微信收款码，扫码即可。</p>
</div>
''', alt=True, hid="sponsor")}

{sec("联系", "反馈与联系", "有问题、有想法都欢迎说。", f'''
<div class="grid cols-2">
  <article class="card"><h3>问题反馈</h3>
    <p>到 <a href="{C.SITE['issues']}" rel="noopener">GitHub Issues</a> 提交，
    附上文件格式、目标格式和报错信息更容易复现。</p></article>
  <article class="card"><h3>源码</h3>
    <p>全部源码在 <a href="{REPO}" rel="noopener">GitHub 仓库</a>，
    采用 MIT 许可，欢迎提 PR。</p></article>
</div>
''', hid="contact")}
"""
    return page(
        "about.html",
        "关于格式转盘 DialFile —— 设计理念、技术栈、许可证与联系方式",
        "关于格式转盘（DialFile）：为什么做成转盘、设计原则、技术栈、MIT 开源许可、"
        "第三方组件清单、赞助方式与问题反馈渠道。",
        body,
        keywords="关于,格式转盘,DialFile,开源,MIT,技术栈",
        jsonld=[ld_breadcrumb([("首页", ""), ("关于", "about.html")])],
        priority="0.6")


# --------------------------------------------------------------------------
# 隐私政策
# --------------------------------------------------------------------------

def build_privacy(data: dict) -> dict:
    body = f"""
{breadcrumb([("首页", "index.html"), ("隐私政策", "privacy.html")])}
<div class="page-head"><div class="wrap">
  <span class="eyebrow">隐私</span>
  <h1>隐私政策</h1>
  <p>一句话：你的文件从不离开你的电脑。</p>
</div></div>

<section class="section tight"><div class="wrap"><div class="prose">
  <h2>程序收集什么</h2>
  <p>格式转盘<b>不收集任何个人信息</b>：没有账号体系、没有登录、没有统计代码、
     没有崩溃上报、没有广告追踪。你不需要注册就能使用全部功能。</p>

  <h2>文件怎么处理</h2>
  <p>所有转换都在本机完成。你添加的文件只会被本机的转换引擎读取，
     转换结果写在你指定的位置（默认是源文件旁边）。
     文件内容不会被上传到任何服务器，也不会被任何人看到。</p>

  <h2>程序会联网吗</h2>
  <p>只有两种情况会联网，而且都由你决定：</p>
  <ul>
    <li><b>检查更新。</b>程序会访问 GitHub 的公开接口读取最新版本号。
    可以在「关于 → 更新」里关掉自动检查，也就不会联网了。</li>
    <li><b>安装可选组件。</b>安装向导里勾选 LibreOffice、Ghostscript、7-Zip 时，
    会从各自的官方地址下载安装包。不勾选就不下载。</li>
  </ul>
  <p>除此之外，程序完全离线可用：断网状态下所有已安装的格式照常转换。</p>

  <h2>本机保存了什么</h2>
  <p>程序会在当前用户目录下保存一份配置文件（<code>%APPDATA%\\DialFile</code>），
     内容是你的偏好设置：输出位置、主题、窗口置顶、关闭到托盘、全局热键、是否自动检查更新。
     这些数据只存在你的电脑上，不会上传。卸载程序时会一并删除。</p>
  <p>转换过程中的临时文件写在系统临时目录，转换结束后自动清理。</p>

  <h2>这个网站呢</h2>
  <p>本官网是纯静态页面，<b>不使用任何统计脚本、广告脚本或第三方追踪</b>，
     也不设置 Cookie。页面上的下载链接直接指向 GitHub Releases，
     你的下载行为不会被本站在后台记录。</p>

  <h2>变更</h2>
  <p>如果未来隐私政策有变化，会在更新日志里说明，并随新版本一起发布。</p>
</div></div></section>
"""
    return page(
        "privacy.html",
        "隐私政策 —— 格式转盘 DialFile | 文件不上传、不收集个人信息",
        "格式转盘的隐私政策：不收集任何个人信息，文件全部在本机转换，不上传服务器；"
        "只有检查更新和安装可选组件时会联网，且都可以关闭；官网不使用统计或追踪脚本。",
        body,
        keywords="隐私政策,不上传,离线,个人信息,数据安全",
        jsonld=[ld_breadcrumb([("首页", ""), ("隐私政策", "privacy.html")])],
        priority="0.5", changefreq="yearly")


# --------------------------------------------------------------------------
# 更新日志
# --------------------------------------------------------------------------

def build_changelog(data: dict) -> dict:
    body = f"""
{breadcrumb([("首页", "index.html"), ("更新日志", "changelog.html")])}
<div class="page-head"><div class="wrap">
  <span class="eyebrow">更新日志</span>
  <h1>更新日志</h1>
  <p>每个版本改了什么，都记在这里。</p>
</div></div>

<section class="section tight"><div class="wrap"><div class="prose">
  <h2>{TAG} <span class="pill accent">{esc(C.RELEASE["date"])}</span></h2>
  <ul>
    <li>关于页新增「官方网站」入口，可直接打开
        <a href="{C.SITE['base_url']}" rel="noopener">{esc(C.SITE['base_url'])}</a>。</li>
    <li>版本号升到 {V}。</li>
  </ul>
  <p><a href="{C.RELEASE['notes']}" rel="noopener">下载 {TAG} →</a></p>

  <h2>v1.0.1 <span class="pill accent">2026-12-10</span></h2>
  <ul>
    <li>赞助弹窗换上真实的微信收款码，并放大二维码显示，扫码更方便。</li>
    <li>赞助说明改为「用微信扫一扫上面的二维码即可」。</li>
  </ul>

  <h2>v1.0.0 <span class="pill accent">2026-12-10</span></h2>
  <ul>
    <li>首个正式版：转盘式界面，{data["cat_count"]} 个大类、{data["format_count"]} 种格式、
        {data["edge_count"]} 条转换路线。</li>
    <li>支持批量转换、并行处理、失败隔离、整批打包保存。</li>
    <li>内置 FFmpeg，音视频转换开箱即用。</li>
    <li>桌面外壳：无边框窗口、托盘图标、全局热键、窗口置顶、关闭到托盘、单实例接力。</li>
    <li>关于页：简介、主题切换、自动检查更新、声明、赞助、GitHub 入口。</li>
    <li>安装包支持环境检测，缺少 WebView2 或 .NET 时自动补装。</li>
  </ul>

  <p class="note">更早的开发记录见 <a href="{REPO}" rel="noopener">GitHub 仓库</a> 的提交历史。</p>
</div></div></section>
"""
    return page(
        "changelog.html",
        "更新日志 —— 格式转盘 DialFile",
        f"格式转盘的版本更新记录：{TAG} 关于页新增官方网站入口；"
        "v1.0.1 换上真实收款码；v1.0.0 首个正式版，支持 394 种格式、9639 条转换路线。",
        body,
        keywords="更新日志,版本,更新,changelog",
        jsonld=[ld_breadcrumb([("首页", ""), ("更新日志", "changelog.html")])],
        priority="0.5")


# --------------------------------------------------------------------------
# 404
# --------------------------------------------------------------------------

def build_404(data: dict) -> dict:
    body = """
<section class="section"><div class="wrap"><div class="cta">
  <h1>这个页面找不到了</h1>
  <p>地址可能写错了，或者页面已经改版。可以从下面这些入口继续：查看支持的格式、下载安装包，或者回到首页。</p>
  <div class="hero-actions">
    <a class="btn primary big" href="index.html">回到首页</a>
    <a class="btn big" href="formats.html">格式大全</a>
    <a class="btn big" href="download.html">下载</a>
  </div>
</div></div></section>
"""
    return page("404.html", "页面不存在 —— 格式转盘 DialFile",
                "你访问的页面不存在或地址有误。可以回到格式转盘首页、查看支持的 394 种格式，或下载 Windows 安装包。",
                body, robots="noindex, follow", priority="0.1")


# --------------------------------------------------------------------------
# 转换落地页
# --------------------------------------------------------------------------

def build_convert(data: dict) -> list[dict]:
    out = []
    cat_label = {c["key"]: c["label"] for c in data["cats"]}
    from filee import registry as R  # 只为拿分类

    for (src, dst), route in data["routes"].items():
        desc = next(d for s, t, d in C.POPULAR if s == src and t == dst)
        scat = R.category_of(src)
        dcat = R.category_of(dst)
        steps = [e for e in route["steps"]]
        chain = " → ".join([src.upper()] + [s["dst"].upper() for s in steps])
        engines = "".join(dict.fromkeys(engine_pill(e) for e in route["engines"]))
        opts = "".join(f'<li>{esc(o["label"])}</li>' for o in route["options"])
        opts_block = (f'<h3>可以调的参数</h3><ul class="chips" style="gap:8px">{opts}</ul>'
                      if opts else "")
        hop_note = ("直接转换，一步完成。" if route["hops"] == 1 else
                   f"需要中转：程序会自动走 {route['hops']} 步链路（{chain}），你只需要选目标格式。")

        # 同分类的其他热门转换
        related = []
        for (s2, d2) in data["routes"]:
            if (s2, d2) == (src, dst):
                continue
            if R.category_of(s2) == scat or R.category_of(d2) == dcat:
                related.append((s2, d2))
        rel_html = "".join(
            f'<li><a class="chip" href="{s2}-to-{d2}.html">{s2.upper()} → {d2.upper()}</a></li>'
            for s2, d2 in related[:12])

        faq = [
            {"q": f"{src.upper()} 转 {dst.upper()} 需要联网吗？",
             "a": "不需要。格式转盘在本机完成转换，文件不会上传到任何服务器，断网也能用。"},
            {"q": f"{src.upper()} 转 {dst.upper()} 需要装别的软件吗？",
             "a": "主程序装好就能用。音视频相关格式由内置的 FFmpeg 处理；"
                  "只有少数旧版办公格式、rar 解压等需要额外的可选组件，转换失败时会明确提示缺哪个。"},
            {"q": f"一次能转多个 {src.upper()} 文件吗？",
             "a": "可以。一次拖进多个文件，程序会并行转换并逐个显示进度，"
                  "某个文件失败不影响其余文件，结束后还能整批打包成一个 ZIP。"},
        ]

        title = f"{src.upper()} 转 {dst.upper()} —— 格式转盘 DialFile | 本机离线转换"
        body = f"""
{breadcrumb([("首页", "index.html"), ("格式", "formats.html"),
             (f"{src.upper()} → {dst.upper()}", f"{src}-to-{dst}.html")], prefix="../")}
<div class="page-head"><div class="wrap">
  <span class="eyebrow">{esc(cat_label.get(scat, ""))} → {esc(cat_label.get(dcat, ""))}</span>
  <h1>{src.upper()} 转 {dst.upper()}</h1>
  <p>{esc(desc)}</p>
</div></div>

<section class="section tight"><div class="wrap"><div class="grid cols-2">
  <div>
    <h2>怎么做</h2>
    <ol class="prose">
      <li>把 <code>{src.upper()}</code> 文件拖进格式转盘窗口，或点右侧「添加」。</li>
      <li>外圈选「{esc(cat_label.get(dcat, "目标"))}」，内圈转到 <code>{dst.upper()}</code>。</li>
      <li>点「开始转换」（或按 Enter），结果默认写在源文件旁边。</li>
    </ol>
    <p class="note">{esc(hop_note)}</p>
    <h3>这条转换用到什么</h3>
    <div style="display:flex;flex-wrap:wrap;gap:6px;margin-bottom:18px">{engines}</div>
    {opts_block}
  </div>
  <div>
    {shot("dial.png", f"格式转盘界面：选中 {dst.upper()} 作为目标格式后开始转换", "", prefix="../")}
    <article class="card">
      <h3>为什么在本机转</h3>
      <p>在线转换网站要把文件传到别人的服务器，通常还限制大小和数量。
      格式转盘在你的电脑上完成转换：私密文件不外泄，几个 G 的视频和上百个文件都没问题，
      断网也能用，而且免费、无广告。</p>
    </article>
  </div>
</div></div></section>

{sec("相关", "相关的转换", "同一个大类里的其他常用转换。",
     f'<ul class="chips">{rel_html}</ul>', alt=True)}

{sec("常见问题", "关于这个转换的常见问题", "", faq_html(faq, prefix="../"))}

<section class="section"><div class="wrap"><div class="cta">
  <h2>现在就用格式转盘转 {src.upper()}</h2>
  <p>免费下载，{esc(C.RELEASE["size"])}，装完就能用。</p>
  <div class="hero-actions">
    <a class="btn primary big" href="../download.html">下载 {TAG}</a>
    <a class="btn big" href="../formats.html#{scat}">查看更多 {esc(cat_label.get(scat, ""))} 格式</a>
  </div>
</div></div></section>
"""
        out.append(page(
            f"convert/{src}-to-{dst}.html", title,
            f"{src.upper()} 转 {dst.upper()}：用格式转盘在本机离线完成，{desc}"
            f" 支持批量转换，文件不上传，免费开源。",
            body,
            keywords=f"{src}转{dst},{src} to {dst},{src.upper()}转{dst.upper()},格式转换,离线转换",
            jsonld=[ld_breadcrumb([("首页", ""), ("格式", "formats.html"),
                                   (f"{src.upper()} → {dst.upper()}", f"convert/{src}-to-{dst}.html")]),
                    ld_faq(faq), ld_software()],
            og_type="article", priority="0.7", changefreq="monthly"))
    return out


# --------------------------------------------------------------------------

def build_all(data: dict) -> list[dict]:
    pages = [
        build_index(data),
        build_features(data),
        build_formats(data),
        build_download(data),
        build_guide(data),
        build_faq(data),
        build_about(data),
        build_privacy(data),
        build_changelog(data),
        build_404(data),
    ]
    pages += build_convert(data)
    return pages
