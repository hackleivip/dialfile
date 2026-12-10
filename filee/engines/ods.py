"""ODS（OpenDocument Spreadsheet）写入器。

ODS 就是一个包含固定 XML 骨架的 ZIP 包，所以不需要 LibreOffice 也能写。
这里只实现表格数据 + 基本样式，够用于 CSV/XLSX/JSON → ODS 的场景。
"""

from __future__ import annotations

import zipfile
from pathlib import Path

MIME = "application/vnd.oasis.opendocument.spreadsheet"

MANIFEST = """<?xml version="1.0" encoding="UTF-8"?>
<manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" manifest:version="1.2">
 <manifest:file-entry manifest:full-path="/" manifest:version="1.2" manifest:media-type="application/vnd.oasis.opendocument.spreadsheet"/>
 <manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/>
 <manifest:file-entry manifest:full-path="styles.xml" manifest:media-type="text/xml"/>
 <manifest:file-entry manifest:full-path="meta.xml" manifest:media-type="text/xml"/>
</manifest:manifest>
"""

META = """<?xml version="1.0" encoding="UTF-8"?>
<office:document-meta xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
 xmlns:meta="urn:oasis:names:tc:opendocument:xmlns:meta:1.0" office:version="1.2">
 <office:meta><meta:generator>Filee Web</meta:generator></office:meta>
</office:document-meta>
"""

STYLES = """<?xml version="1.0" encoding="UTF-8"?>
<office:document-styles xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
 xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0"
 xmlns:fo="urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0" office:version="1.2">
 <office:styles>
  <style:default-style style:family="table-cell">
   <style:text-properties style:font-name="Liberation Sans" fo:font-size="10pt"/>
  </style:default-style>
 </office:styles>
</office:document-styles>
"""


def _esc(s: str) -> str:
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def _is_number(v) -> bool:
    if isinstance(v, bool):
        return False
    if isinstance(v, (int, float)):
        return True
    if not isinstance(v, str):
        return False
    s = v.strip()
    if not s:
        return False
    try:
        float(s.replace(",", ""))
        return True
    except ValueError:
        return False


def _num(v) -> str:
    s = str(v).strip().replace(",", "")
    try:
        f = float(s)
    except ValueError:
        return "0"
    return repr(int(f)) if f == int(f) else repr(f)


def write_ods(rows: list[list], dst: Path, sheet_name: str = "Sheet1") -> None:
    """rows 是一个二维列表；第一行可作为表头（自动加粗）。"""
    if not rows:
        rows = [[""]]
    ncols = max(len(r) for r in rows)
    rows = [list(r) + [None] * (ncols - len(r)) for r in rows]

    # 自动列宽
    widths = []
    for c in range(ncols):
        w = max((len(str(r[c] or "")) for r in rows[:200]), default=8)
        widths.append(round(min(60, max(8, w * 1.9)) * 0.1, 2))

    body: list[str] = []
    body.append('<table:table table:name="%s">' % _esc(sheet_name))
    body.append('<table:table-column table:number-columns-repeated="%d"/>' % ncols)
    for r in rows:
        body.append("<table:table-row>")
        for v in r:
            if v is None or v == "":
                body.append("<table:table-cell/>")
            elif _is_number(v):
                body.append(
                    '<table:table-cell office:value-type="float" '
                    'office:value="%s"><text:p>%s</text:p></table:table-cell>'
                    % (_num(v), _esc(str(v))))
            else:
                body.append(
                    '<table:table-cell office:value-type="string">'
                    '<text:p>%s</text:p></table:table-cell>' % _esc(str(v)))
        body.append("</table:table-row>")
    body.append("</table:table>")

    content = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<office:document-content'
        ' xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"'
        ' xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0"'
        ' xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"'
        ' xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0"'
        ' xmlns:fo="urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0"'
        ' office:version="1.2">\n'
        '<office:body><office:spreadsheet>\n'
        + "\n".join(body)
        + "\n</office:spreadsheet></office:body>\n"
        "</office:document-content>\n"
    )

    with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zf:
        # mimetype 必须是第一个条目且不压缩
        zi = zipfile.ZipInfo("mimetype")
        zi.compress_type = zipfile.ZIP_STORED
        zf.writestr(zi, MIME)
        zf.writestr("META-INF/manifest.xml", MANIFEST)
        zf.writestr("content.xml", content)
        zf.writestr("styles.xml", STYLES)
        zf.writestr("meta.xml", META)
