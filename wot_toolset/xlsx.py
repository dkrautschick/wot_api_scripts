"""A small writer for Excel workbooks (.xlsx), standard library only.

One sheet per table, with a bold header row that stays in place when
scrolling, a filter on every column, real numbers and real dates.

Only what the exports need is implemented: text, numbers, booleans and
dates, written as inline strings without a shared-string table.
"""
from __future__ import annotations

import io
import re
import time
import zipfile
from typing import Any, List, Optional, Sequence, Tuple
from xml.sax.saxutils import escape

TEXT, NUMBER, BOOL, DATE = "text", "number", "bool", "date"

# Characters XML 1.0 does not allow, even escaped.
_ILLEGAL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]")
_SHEET_NAME_FORBIDDEN = re.compile(r"[\[\]:*?/\\]")
MAX_SHEET_NAME = 31
MAX_COLUMN_WIDTH = 60

STYLE_DEFAULT, STYLE_HEADER, STYLE_DATE = 0, 1, 2

CONTENT_TYPES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>
%s</Types>"""

ROOT_RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>
</Relationships>"""

STYLES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>
<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>
<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>
<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
<cellXfs count="3">
<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>
<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>
<xf numFmtId="22" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>
</cellXfs>
<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>
</styleSheet>"""


def column_letter(index: int) -> str:
    """0 -> A, 25 -> Z, 26 -> AA."""
    letters = ""
    index += 1
    while index:
        index, remainder = divmod(index - 1, 26)
        letters = chr(65 + remainder) + letters
    return letters


def excel_date(epoch_seconds: float) -> float:
    """Excel's day count for a moment in local time."""
    local = time.localtime(epoch_seconds)
    offset = local.tm_gmtoff or 0
    return (epoch_seconds + offset) / 86400.0 + 25569.0


def _text(value: Any) -> str:
    return escape(_ILLEGAL.sub("", str(value)))


def _cell(ref: str, value: Any, kind: str) -> str:
    if value is None or value == "":
        return ""
    if kind == BOOL or isinstance(value, bool):
        return '<c r="%s" t="inlineStr"><is><t>%s</t></is></c>' % (ref, "ja" if value else "nein")
    if isinstance(value, (int, float)):
        if kind == DATE:
            return '<c r="%s" s="%d"><v>%.8f</v></c>' % (ref, STYLE_DATE, excel_date(value))
        return '<c r="%s"><v>%r</v></c>' % (ref, value)
    return '<c r="%s" t="inlineStr"><is><t xml:space="preserve">%s</t></is></c>' % (ref, _text(value))


def sheet_names(titles: Sequence[str]) -> List[str]:
    """Valid, unique sheet names for the given titles."""
    names: List[str] = []
    for title in titles:
        base = _SHEET_NAME_FORBIDDEN.sub(" ", title).strip().strip("'") or "Tabelle"
        name = base[:MAX_SHEET_NAME].strip()
        counter = 2
        while name.lower() in (n.lower() for n in names):
            suffix = " %d" % counter
            name = base[:MAX_SHEET_NAME - len(suffix)].strip() + suffix
            counter += 1
        names.append(name)
    return names


def _sheet_xml(columns: Sequence[Tuple[str, str]], rows: Sequence[Sequence[Tuple[Any, str]]]) -> str:
    """``columns``: (label, type). ``rows``: per cell (value, type)."""
    widths = [len(label) + 2 for label, _ in columns]
    lines = []
    header = "".join(
        '<c r="%s1" s="%d" t="inlineStr"><is><t>%s</t></is></c>' % (column_letter(i), STYLE_HEADER, _text(label))
        for i, (label, _) in enumerate(columns)
    )
    lines.append('<row r="1">%s</row>' % header)
    for row_index, row in enumerate(rows, start=2):
        cells = []
        for column_index, (value, kind) in enumerate(row):
            cells.append(_cell("%s%d" % (column_letter(column_index), row_index), value, kind))
            if value is not None:
                length = 16 if kind == DATE else len(str(value))
                if length + 2 > widths[column_index]:
                    widths[column_index] = length + 2
        lines.append('<row r="%d">%s</row>' % (row_index, "".join(cells)))
    cols = "".join(
        '<col min="%d" max="%d" width="%d" customWidth="1"/>' % (i + 1, i + 1, min(width, MAX_COLUMN_WIDTH))
        for i, width in enumerate(widths)
    )
    last = "%s%d" % (column_letter(max(len(columns), 1) - 1), len(rows) + 1)
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
        "</sheetView></sheetViews>"
        "<cols>%s</cols><sheetData>%s</sheetData>%s</worksheet>"
        % (cols, "".join(lines), '<autoFilter ref="A1:%s"/>' % last if columns else "")
    )


def write_workbook(sheets: Sequence[Tuple[str, Sequence[Tuple[str, str]], Sequence[Sequence[Tuple[Any, str]]]]]) -> bytes:
    """Build a workbook from ``(title, columns, rows)`` per sheet."""
    names = sheet_names([title for title, _, _ in sheets])
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        overrides = "".join(
            '<Override PartName="/xl/worksheets/sheet%d.xml" ContentType="application/vnd.openxmlformats-officedocument.'
            'spreadsheetml.worksheet+xml"/>\n' % (i + 1)
            for i in range(len(sheets))
        )
        archive.writestr("[Content_Types].xml", CONTENT_TYPES % overrides)
        archive.writestr("_rels/.rels", ROOT_RELS)
        archive.writestr("xl/styles.xml", STYLES)
        archive.writestr(
            "xl/workbook.xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>%s</sheets></workbook>'
            % "".join(
                '<sheet name="%s" sheetId="%d" r:id="rId%d"/>' % (escape(name, {'"': "&quot;"}), i + 1, i + 1)
                for i, name in enumerate(names)
            ),
        )
        archive.writestr(
            "xl/_rels/workbook.xml.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">%s'
            '<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" '
            'Target="styles.xml"/></Relationships>'
            % (
                "".join(
                    '<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
                    'worksheet" Target="worksheets/sheet%d.xml"/>' % (i + 1, i + 1)
                    for i in range(len(sheets))
                ),
                len(sheets) + 1,
            ),
        )
        for i, (_, columns, rows) in enumerate(sheets):
            archive.writestr("xl/worksheets/sheet%d.xml" % (i + 1), _sheet_xml(columns, rows))
    return buffer.getvalue()
