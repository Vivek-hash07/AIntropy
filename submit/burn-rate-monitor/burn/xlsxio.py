"""A small xlsx reader and writer.

The desk does not evaluate formulas. Months and dates are text, so a serial
number is not guessed. Numbers are decimal text, not binary floats.
"""

from __future__ import annotations

import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET


_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PKG = "http://schemas.openxmlformats.org/package/2006/relationships"
_CT = "http://schemas.openxmlformats.org/package/2006/content-types"


class Refused(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _col_index(ref: str) -> int:
    letters = "".join(ch for ch in ref if ch.isalpha())
    index = 0
    for ch in letters:
        index = index * 26 + (ord(ch.upper()) - 64)
    return index - 1


def _letter(index: int) -> str:
    index += 1
    chars = []
    while index:
        index, rem = divmod(index - 1, 26)
        chars.append(chr(65 + rem))
    return "".join(reversed(chars))


def _escape(value: str) -> str:
    return (
        value.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def write_xlsx(path: Path, sheets: dict[str, list[list]]) -> None:
    """Write a workbook. Each sheet is a list of rows of str, number, or None."""
    path.parent.mkdir(parents=True, exist_ok=True)
    names = list(sheets)
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            "[Content_Types].xml",
            _content_types(len(names)),
        )
        archive.writestr("_rels/.rels", _root_rels())
        archive.writestr("xl/workbook.xml", _workbook(names))
        archive.writestr("xl/_rels/workbook.xml.rels", _workbook_rels(len(names)))
        for index, name in enumerate(names, start=1):
            archive.writestr(f"xl/worksheets/sheet{index}.xml", _sheet_xml(sheets[name]))


def read_xlsx(path: Path) -> dict[str, list[dict[str, str]]]:
    if not path.is_file():
        raise Refused(f"missing file {path.name}")
    try:
        archive = zipfile.ZipFile(path)
    except zipfile.BadZipFile as exc:
        raise Refused("the file is not an xlsx workbook") from exc
    with archive:
        try:
            workbook = ET.fromstring(archive.read("xl/workbook.xml"))
        except KeyError as exc:
            raise Refused("the workbook has no workbook.xml") from exc
        names = []
        for node in workbook.iter():
            if _local(node.tag) == "sheet" and node.attrib.get("name"):
                names.append(node.attrib["name"])
        tables: dict[str, list[dict[str, str]]] = {}
        for index, name in enumerate(names, start=1):
            try:
                xml = archive.read(f"xl/worksheets/sheet{index}.xml")
            except KeyError as exc:
                raise Refused(f"missing worksheet for {name}") from exc
            tables[name] = _rows(ET.fromstring(xml))
        return tables


def _rows(root: ET.Element) -> list[dict[str, str]]:
    matrix: list[list[str]] = []
    for row in root.iter():
        if _local(row.tag) != "row":
            continue
        cells: dict[int, str] = {}
        for cell in list(row):
            if _local(cell.tag) != "c":
                continue
            if any(_local(child.tag) == "f" for child in list(cell)):
                raise Refused("a cell contains a formula; paste values")
            ref = cell.attrib.get("r", "")
            kind = cell.attrib.get("t", "")
            if kind == "inlineStr":
                text = "".join(node.text or "" for node in cell.iter() if _local(node.tag) == "t")
            else:
                values = [node.text or "" for node in cell.iter() if _local(node.tag) == "v"]
                text = values[0] if values else ""
            if ref:
                cells[_col_index(ref)] = text
        if cells:
            width = max(cells) + 1
            matrix.append([cells.get(index, "") for index in range(width)])
    if not matrix:
        return []
    headers = [item.strip() for item in matrix[0]]
    if len(headers) != len(set(headers)):
        raise Refused("a sheet repeats a column name")
    records = []
    for raw in matrix[1:]:
        if not any(cell.strip() for cell in raw):
            continue
        padded = raw + [""] * (len(headers) - len(raw))
        records.append({headers[index]: padded[index].strip() for index in range(len(headers))})
    return records


def _sheet_xml(rows: list[list]) -> str:
    body = ["<?xml version=\"1.0\" encoding=\"UTF-8\"?>", f'<worksheet xmlns="{_NS}"><sheetData>']
    for r_index, row in enumerate(rows, start=1):
        body.append(f'<row r="{r_index}">')
        for c_index, value in enumerate(row):
            if value is None or value == "":
                continue
            ref = f"{_letter(c_index)}{r_index}"
            if isinstance(value, (int, float)):
                body.append(f'<c r="{ref}"><v>{value}</v></c>')
            else:
                body.append(f'<c r="{ref}" t="inlineStr"><is><t>{_escape(str(value))}</t></is></c>')
        body.append("</row>")
    body.append("</sheetData></worksheet>")
    return "".join(body)


def _content_types(count: int) -> str:
    overrides = "".join(
        f'<Override PartName="/xl/worksheets/sheet{index}.xml" '
        f'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        for index in range(1, count + 1)
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<Types xmlns="{_CT}">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        f"{overrides}</Types>"
    )


def _root_rels() -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<Relationships xmlns="{_PKG}">'
        f'<Relationship Id="rId1" Type="{_REL}/officeDocument" Target="xl/workbook.xml"/>'
        "</Relationships>"
    )


def _workbook(names: list[str]) -> str:
    sheets = "".join(
        f'<sheet name="{_escape(name)}" sheetId="{index}" r:id="rId{index}"/>'
        for index, name in enumerate(names, start=1)
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<workbook xmlns="{_NS}" xmlns:r="{_REL}">'
        f"<sheets>{sheets}</sheets></workbook>"
    )


def _workbook_rels(count: int) -> str:
    rows = "".join(
        f'<Relationship Id="rId{index}" Type="{_REL}/worksheet" Target="worksheets/sheet{index}.xml"/>'
        for index in range(1, count + 1)
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<Relationships xmlns="{_PKG}">{rows}</Relationships>'
    )
