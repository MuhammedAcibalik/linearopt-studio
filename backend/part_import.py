"""Bounded CSV and macro-free XLSX parsing. Values are never evaluated."""
import csv
from decimal import Decimal, InvalidOperation
from io import BytesIO, StringIO
from pathlib import PurePosixPath
import re
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile
from zlib import error as CompressionError

MAX_ROWS = 2000
MAX_CELL = 256
MAX_EXPANDED = 8 * 1024 * 1024
NS = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
OFFICE_REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
HEADERS = {("code", "length_mm", "quantity"), ("kod", "uzunluk_mm", "adet")}


class InvalidImport(ValueError):
    pass


def csv_rows(data, locale):
    stream = StringIO(data.decode("utf-8-sig"), newline="")
    reader = csv.reader(stream, delimiter=";" if locale == "tr" else ",", strict=True)
    line = 1
    for values in reader:
        yield line, [(value, False) for value in values]
        line = reader.line_num + 1


def xml_document(archive, path):
    data = archive.read(path).decode("utf-8-sig")
    if "<!DOCTYPE" in data.upper() or "<!ENTITY" in data.upper():
        raise InvalidImport("unsafe_xml")
    return ElementTree.fromstring(data)


def text_runs(root):
    return "".join(tag.text or "" for tag in root.findall(".//s:t", NS))


def xlsx_rows(data):
    with ZipFile(BytesIO(data)) as archive:
        entries = archive.infolist()
        names = {entry.filename for entry in entries}
        if len(entries) > 64 or len(entries) != len(names) or sum(entry.file_size for entry in entries) > MAX_EXPANDED:
            raise InvalidImport("workbook_size")
        for entry in entries:
            path = PurePosixPath(entry.filename)
            if (path.is_absolute() or ".." in path.parts or "\\" in entry.filename or entry.flag_bits & 1
                    or entry.file_size > 4 * 1024 * 1024 or entry.file_size > 200 * max(1, entry.compress_size)
                    or entry.filename.lower().endswith(".bin") or "externallinks" in entry.filename.lower()):
                raise InvalidImport("unsafe_workbook")
        workbook = xml_document(archive, "xl/workbook.xml")
        sheet = workbook.find("s:sheets/s:sheet", NS)
        if sheet is None:
            raise InvalidImport("missing_worksheet")
        rels = xml_document(archive, "xl/_rels/workbook.xml.rels")
        if any(node.get("TargetMode") == "External" for node in rels):
            raise InvalidImport("external_workbook_reference")
        rel = next((node for node in rels if node.get("Id") == sheet.get(OFFICE_REL)), None)
        target = rel.get("Target", "") if rel is not None else ""
        path = target.removeprefix("/") if target.startswith("/") else "xl/" + target
        if not re.fullmatch(r"xl/worksheets/[A-Za-z0-9_.-]+\.xml", path):
            raise InvalidImport("unsafe_sheet_target")
        shared = []
        if "xl/sharedStrings.xml" in names:
            strings = xml_document(archive, "xl/sharedStrings.xml")
            shared = [text_runs(node) for node in strings.findall("s:si", NS)]
            if len(shared) > (MAX_ROWS + 1) * 4 or any(len(value) > MAX_CELL for value in shared):
                raise InvalidImport("shared_string_limit")
        root = xml_document(archive, path)
        if root.find(".//s:f", NS) is not None:
            raise InvalidImport("formula_not_allowed")
        previous = 0
        for row in root.findall("s:sheetData/s:row", NS):
            index = int(row.get("r", previous + 1))
            if not previous < index <= MAX_ROWS + 1:
                raise InvalidImport("worksheet_row_limit")
            previous = index
            values = []
            for cell in row.findall("s:c", NS):
                ref = cell.get("r", "")
                match = re.fullmatch(r"([A-D])([1-9][0-9]*)", ref)
                if not match or int(match[2]) != index:
                    raise InvalidImport("invalid_cell_reference")
                column = ord(match[1]) - ord("A")
                if column < len(values):
                    raise InvalidImport("duplicate_cell")
                values.extend([("", False)] * (column - len(values)))
                kind = cell.get("t", "n")
                value = cell.findtext("s:v", default="", namespaces=NS)
                if kind == "s":
                    position = int(value)
                    if not 0 <= position < len(shared):
                        raise InvalidImport("invalid_shared_string")
                    value = shared[position]
                elif kind == "inlineStr":
                    value = text_runs(cell)
                elif kind not in ("n", "str"):
                    raise InvalidImport("unsupported_cell_type")
                values.append((value, kind == "n"))
            yield index, values


def number(cell, locale):
    value, native = cell
    separator = "." if native or locale == "en" else ","
    raw = value.strip()
    if not re.fullmatch(r"\d{1,16}(?:" + re.escape(separator) + r"\d{1,12})?", raw, flags=re.ASCII):
        raise InvalidOperation()
    return Decimal(raw.replace(separator, "."))


def _length(cell, locale):
    """Decode only round-trip serializations of native XLSX numeric cells.

    Some writers emit 16 or 17 significant digits for a binary64 cell.
    Accept the shorter spelling only if it denotes the identical binary64
    value, is already on the hundredth grid and reproduces the XML exactly.
    No absolute tolerance, rounding of arbitrary decimals or quantity repair.
    """
    value, native = cell
    raw = value.strip()
    if native and re.fullmatch(r"[0-9]{1,7}\.[0-9]{3,18}", raw):
        typed = float(raw)
        shortest = str(typed)
        if (re.fullmatch(r"[0-9]{1,7}\.[0-9]{1,2}", shortest)
                and float(shortest) == typed
                and raw in (format(typed, ".16g"), format(typed, ".17g"))):
            return Decimal(shortest)
    return number(cell, locale)


def parse(data, file_format, locale):
    rows = []
    errors = []
    definitions = {}
    seen = 0
    has_header = False
    try:
        source = csv_rows(data, locale) if file_format == "csv" else xlsx_rows(data)
        for line, fields in source:
            if not any(value.strip() for value, _ in fields):
                continue
            if any(len(value) > MAX_CELL for value, _ in fields):
                raise InvalidImport("cell_limit")
            if not has_header:
                columns = [value.strip().lower() for value, _ in fields]
                if (tuple(columns[:3]) not in HEADERS or len(columns) not in (3, 4)
                        or (len(columns) == 4 and columns[3] not in ("material", "malzeme"))):
                    raise InvalidImport("expected_mm_header")
                has_header = True
                continue
            seen += 1
            if seen > MAX_ROWS:
                raise InvalidImport("row_limit")
            if len(fields) not in (3, 4):
                errors.append({"line": line, "code": "column_count"})
                continue
            code = fields[0][0].strip()
            material = fields[3][0].strip() if len(fields) == 4 else ""
            if (not code or len(code) > 64 or len(material) > 64
                    or code.startswith(("=", "@")) or material.startswith(("=", "@"))):
                errors.append({"line": line, "code": "part_identity"})
                continue
            material = material or "DEFAULT"
            try:
                length, count = _length(fields[1], locale), number(fields[2], locale)
                sign, digits, exponent = length.as_tuple()
                units = Decimal((sign, digits, exponent + 2))
                if not 0 < length <= 1_000_000 or units != units.to_integral_value():
                    raise InvalidOperation()
                if not 0 <= count <= 10**12 or count != count.to_integral_value():
                    raise InvalidOperation()
            except InvalidOperation:
                errors.append({"line": line, "code": "quantity_or_length"})
                continue
            signature = units, material
            if code in definitions and definitions[code] != signature:
                errors.append({"line": line, "code": "conflicting_code"})
                continue
            definitions[code] = signature
            decimal = format(length, "f")
            rows.append({"line": line, "code": code, "material": material,
                         "length_mm": decimal.rstrip("0").rstrip(".") if "." in decimal else decimal,
                         "quantity": int(count)})
    except (BadZipFile, UnicodeError, csv.Error, ElementTree.ParseError, KeyError,
            RuntimeError, OverflowError, CompressionError) as exc:
        raise InvalidImport("invalid_file") from exc
    except ValueError as exc:
        if isinstance(exc, InvalidImport):
            raise
        raise InvalidImport("invalid_file") from exc
    if not has_header or not seen:
        raise InvalidImport("empty_import")
    return {"rows": rows, "issues": errors}
