"""Bounded, sparse cutting reports. Spreadsheet text is always an inline string."""
from decimal import Decimal
from io import BytesIO
from itertools import zip_longest
import re
from textwrap import wrap
from xml.sax.saxutils import escape, quoteattr
from zipfile import ZIP_DEFLATED, ZipFile


XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
OFFICE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PACKAGE = "http://schemas.openxmlformats.org/package/2006/relationships"
MAX_REPORT_BYTES = 12 * 1024 * 1024
MAX_ROWS = 100_000
XML_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")
TURKISH = dict(zip("ĞğİıŞş", range(129, 135), strict=True))
GLYPHS = "/Gbreve /gbreve /Idotaccent /dotlessi /Scedilla /scedilla"
STATUSES = {
    "GLOBAL_OPTIMAL": ("Küresel optimum (kanıtlı)", "Global optimal (proven)"),
    "FEASIBLE_NOT_PROVEN": ("Uygun · kanıtlanmadı", "Feasible · not proven"),
    "PROVEN_INFEASIBLE": ("Kanıtlı olarak çözümsüz", "Proven infeasible"),
    "UNKNOWN": ("Belirsiz", "Unknown"),
    "INVALID_INPUT": ("Geçersiz girdi", "Invalid input"),
    "UNSUPPORTED_CONSTRAINT": ("Desteklenmeyen kısıt", "Unsupported constraint"),
    "SOLVER_CRASHED": ("Çözücü çöktü", "Solver crashed"),
    "CANCELLED": ("İptal edildi", "Cancelled"),
}
GOALS = {
    "stock_count": ("Çubuk sayısı (min)", "Bar count (min)"),
    "material_cost": ("Malzeme maliyeti (min)", "Material cost (min)"),
    "total_stock_length": ("Toplam stok uzunluğu (min)", "Total stock length (min)"),
    "scrap_length": ("Geri kazanılamaz fire (min)", "Non-recoverable scrap (min)"),
    "distinct_patterns": ("Farklı desen sayısı (min)", "Distinct patterns (min)"),
    "reusable_remnant": ("Kullanılabilir artık (maks)", "Reusable remnant (max)"),
}
PRICE_LABELS = {
    "complete": ("Tam fiyatlandırılmış", "Fully priced"),
    "partial": ("Kısmen fiyatlandırılmış", "Partially priced"),
    "missing": ("Fiyat bilgisi yok", "No pricing data"),
    "restricted": ("Finansal erişim gerekli", "Financial access required"),
}


def summary_rows(result, lang, pricing_status):
    en = int(lang == "en")
    kpis = result.get("kpis", {})
    currency = kpis.get("currency", "")

    def format_value(key, value):
        if value is None:
            return "—"
        if key in {"stock_count", "distinct_patterns"}:
            return value
        amount = f"{Decimal(value).scaleb(-2):,.2f}"
        if not en:
            amount = amount.translate(str.maketrans(",.", ".,"))
        unit = currency if key == "material_cost" else "mm"
        return f"{amount} {unit}".rstrip()

    proof = result.get("certification", {})
    levels = proof.get("levels_proven", 0)
    yield (("Durum", "Status")[en], STATUSES.get(result["status"], STATUSES["UNKNOWN"])[en])
    yield (("Fiziksel olarak doğrulanmış plan", "Physically verified plan")[en],
           ("Evet", "Yes")[en])
    yield (("Bağımsız kanıtlı hedef sayısı", "Independently proven goals")[en], levels)
    yield (("Tahmini malzeme maliyeti", "Estimated material cost")[en],
           PRICE_LABELS[pricing_status][en], format_value("material_cost", kpis.get("material_cost")))
    for entry in result.get("objective_vector", []):
        key = entry["key"]
        value = entry.get("value")
        if key == "material_cost" and value is None:
            state = PRICE_LABELS[pricing_status][en]
        else:
            state = (("Kanıtlı", "Proven") if entry["proven"] else ("Açık hedef", "Open goal"))[en]
        yield (GOALS[key][en], format_value(key, value), state)
    objectives = result["objectives"]
    for bound in proof.get("conditional_bounds", []):
        key, prefix, lower = bound["objective"], bound["prefix"], bound["lower"]
        level = len(prefix)
        if not 0 < level <= levels or objectives[level:level+1] != [key]:
            continue
        maximum = key == "reusable_remnant"
        label = ("Koşullu üst sınır", "Conditional upper bound") if maximum else ("Koşullu alt sınır", "Conditional lower bound")
        context = (f"İlk {level} kanıtlı hedef sabit", f"First {level} proven goals fixed")
        yield (GOALS[key][en], label[en], format_value(key, -lower if maximum else lower), context[en])


class ReportLimit(ValueError):
    pass


def write_cell(value):
    if type(value) is int and abs(value) < 10**15:
        return f'<c><v>{value}</v></c>'
    clean = XML_CONTROL.sub("\ufffd", str(value))
    return f'<c t="inlineStr"><is><t xml:space="preserve">{escape(clean)}</t></is></c>'


class Workbook:
    def __init__(self, title="Cutting plan"):
        self.stream = BytesIO()
        self.archive = ZipFile(self.stream, "w", ZIP_DEFLATED)
        self.row = 0
        self.size = 0
        self.archive.writestr("[Content_Types].xml", """<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>
</Types>""")
        self.archive.writestr("_rels/.rels", f'<Relationships xmlns="{PACKAGE}"><Relationship Id="rId1" Type="{OFFICE}/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        self.archive.writestr("xl/_rels/workbook.xml.rels", f'<Relationships xmlns="{PACKAGE}"><Relationship Id="rId1" Type="{OFFICE}/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
        self.archive.writestr("xl/workbook.xml", f'<workbook xmlns="{NS}" xmlns:r="{OFFICE}"><sheets><sheet name={quoteattr(title)} sheetId="1" r:id="rId1"/></sheets></workbook>')
        self.sheet = self.archive.open("xl/worksheets/sheet1.xml", "w")
        widths = (40, 37, 26, 32, 60, 17, 16, 16, 16)
        columns = "".join(f'<col min="{i}" max="{i}" width="{width}" customWidth="1"/>'
                          for i, width in enumerate(widths, 1))
        self.sheet.write(f'<worksheet xmlns="{NS}"><cols>{columns}</cols><sheetData>'.encode())

    def add(self, cells):
        self.row += 1
        row = (f'<row r="{self.row}">' + "".join(write_cell(v) for v in cells) + "</row>").encode()
        self.size += len(row)
        if self.row > MAX_ROWS or self.size > MAX_REPORT_BYTES:
            raise ReportLimit("Workbook size exceeded")
        self.sheet.write(row)

    def finish(self):
        self.sheet.write(b"</sheetData></worksheet>")
        self.close()
        return self.stream.getvalue()

    def close(self):
        self.sheet.close()
        self.archive.close()


def pdf_display(value):
    text = []
    for char in str(value):
        if char in TURKISH:
            text.append(char)
            continue
        try:
            byte = char.encode("cp1252")[0]
        except UnicodeEncodeError:
            byte = 0
        text.append(char if byte >= 32 and byte not in TURKISH.values() else f"[U+{ord(char):04X}]")
    return "".join(text)


def pdf_text(value):
    encoded = bytearray()
    for char in pdf_display(value):
        encoded.append(TURKISH[char] if char in TURKISH else char.encode("cp1252")[0])
    return f"<{encoded.hex()}>"


def unicode_map():
    assigned = {value: key for key, value in TURKISH.items()}
    rows = []
    for byte in range(32, 256):
        try:
            text = assigned[byte] if byte in assigned else bytes([byte]).decode("cp1252")
        except UnicodeDecodeError:
            continue
        rows.append(f"<{byte:02x}> <{ord(text):04x}>")
    parts = ["begincmap", "/CMapName /LinearOpt def", "/CMapType 2 def",
             "1 begincodespacerange", "<00> <ff>", "endcodespacerange"]
    for offset in range(0, len(rows), 80):
        block = rows[offset:offset+80]
        parts += [f"{len(block)} beginbfchar", *block, "endbfchar"]
    parts += ["endcmap", "CMapName currentdict /CMap defineresource pop"]
    return (" /CIDInit /ProcSet findresource begin\n12 dict begin\n" + "\n".join(parts) + "\nend end").encode()


class Pdf:
    def __init__(self, title):
        self.title = title
        self.stream = BytesIO(b"%PDF-1.4\n%\xE2\xE3\xCF\xD3\n")
        self.stream.seek(0, 2)
        self.offsets, self.pages, self.lines = {}, [], []
        self.columns = []
        self.row = 0

    def object(self, number, content):
        self.offsets[number] = self.stream.tell()
        self.stream.write(f"{number} 0 obj\n".encode() + content + b"\nendobj\n")

    def stream_object(self, number, content):
        self.object(number, f"<< /Length {len(content)} >>\nstream\n".encode() + content + b"\nendstream")

    def page(self):
        page = 5 + 2 * len(self.pages)
        self.pages.append(page)
        self.object(page, f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 842 595] /Resources << /Font << /F1 3 0 R >> >> /Contents {page+1} 0 R >>".encode())
        commands = ["0.067 0.290 0.420 rg 0 548 842 47 re f",
                    f"1 1 1 rg BT /F1 18 Tf 34 567 Td {pdf_text(self.title)} Tj ET",
                    "0.067 0.290 0.420 rg"]
        for i, line in enumerate(self.lines):
            y = 522 - i * 12
            if i % 2 == 0:
                commands.append(f"0.921 0.953 0.969 rg 30 {y-3} 782 12 re f 0.067 0.290 0.420 rg")
            commands.append(f"BT /F1 9 Tf 34 {y} Td {pdf_text(line)} Tj ET")
        commands.append(f"BT /F1 9 Tf 34 18 Td {pdf_text(len(self.pages))} Tj ET")
        self.stream_object(page+1, "\n".join(commands).encode())
        self.lines.clear()
        if self.stream.tell() > MAX_REPORT_BYTES:
            raise ReportLimit("PDF size exceeded")

    def add(self, cells):
        self.row += 1
        if self.row > MAX_ROWS:
            raise ReportLimit("PDF row limit exceeded")
        if len(cells) == 9:
            widths = (7, 13, 13, 9, 16, 14, 11, 11, 11)
            columns = [wrap(pdf_display(value), width) for value, width in zip(cells, widths, strict=True)]
            lines = ["  ".join(cell.ljust(width) for cell, width in zip(row, widths, strict=True)).rstrip()
                     for row in zip_longest(*columns, fillvalue="")]
            header = not self.columns
            if header:
                if len(self.lines) + len(lines) > 41:
                    self.page()
                self.columns = lines
            elif len(lines) <= 41 - len(self.columns) and len(self.lines) + len(lines) > 41:
                self.page()
                self.lines.extend(self.columns)
        else:
            lines = wrap("  |  ".join(pdf_display(value) for value in cells), 125) or [""]
            header = False
        for part in lines:
            if len(self.lines) == 41:
                self.page()
                if not header:
                    self.lines.extend(self.columns)
            self.lines.append(part)

    def finish(self):
        if self.lines or not self.pages:
            self.page()
        pages = " ".join(f"{page} 0 R" for page in self.pages)
        self.object(1, b"<< /Type /Catalog /Pages 2 0 R >>")
        self.object(2, f"<< /Type /Pages /Count {len(self.pages)} /Kids [{pages}] >>".encode())
        self.object(3, f"<< /Type /Font /Subtype /Type1 /BaseFont /Courier /Encoding << /Type /Encoding /BaseEncoding /WinAnsiEncoding /Differences [129 {GLYPHS}] >> /ToUnicode 4 0 R >>".encode())
        self.stream_object(4, unicode_map())
        start = self.stream.tell()
        total = len(self.offsets) + 1
        self.stream.write(f"xref\n0 {total}\n0000000000 65535 f \n".encode())
        for i in range(1, total):
            self.stream.write(f"{self.offsets[i]:010} 00000 n \n".encode())
        self.stream.write(f"trailer\n<< /Size {total} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n".encode())
        return self.stream.getvalue()
