"""Bounded spreadsheet parsing and safe report serialization."""

import csv
import io
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import PurePath
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile, ZipFile

from defusedxml.common import DefusedXmlException
from fastapi import HTTPException
from openpyxl import Workbook, load_workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.utils import get_column_letter
from openpyxl.utils.exceptions import InvalidFileException

MAX_UPLOAD = 5 * 1024 * 1024
MAX_IMPORT_ROWS = 2000
MAX_COLUMNS = 24
MAX_REPORT_ROWS = 20000
MAX_REPORT_BYTES = 32 * 1024 * 1024
IMPORT_FIELDS = (
    "name",
    "email",
    "phone",
    "organization",
    "registration_number",
    "registration_source",
    "specializations",
)
ALIASES = {
    "doctor_name": "name",
    "hcp_name": "name",
    "email_address": "email",
    "e_mail": "email",
    "mobile": "phone",
    "phone_number": "phone",
    "hospital": "organization",
    "specialty": "specializations",
    "specialization": "specializations",
}


def parse_upload(filename: str, content: bytes):
    suffix = PurePath(filename).suffix.lower()
    if suffix not in {".csv", ".xlsx"}:
        raise HTTPException(422, "Upload a CSV or Excel (.xlsx) file.")
    if not content:
        raise HTTPException(422, "The uploaded file is empty.")
    if len(content) > MAX_UPLOAD:
        raise HTTPException(413, "Upload a file of up to 5 MB.")
    try:
        if suffix == ".csv":
            stream = io.StringIO(content.decode("utf-8-sig"), newline="")
            return parse_rows(csv.reader(stream, strict=True))
        with ZipFile(io.BytesIO(content)) as archive:
            entries = archive.infolist()
            if (
                len(entries) > 1000
                or sum(item.file_size for item in entries) > 32 * 1024 * 1024
                or any(item.flag_bits & 1 for item in entries)
            ):
                raise HTTPException(422, "Excel file is too large or encrypted.")
        workbook = load_workbook(
            io.BytesIO(content), read_only=True, data_only=False, keep_links=False
        )
        try:
            sheet = workbook.worksheets[0]
            sheet.reset_dimensions()
            return parse_rows(
                (tuple(cell for cell in row) for row in sheet.iter_rows()), excel=True
            )
        finally:
            workbook.close()
    except (
        UnicodeError,
        csv.Error,
        BadZipFile,
        InvalidFileException,
        ParseError,
        DefusedXmlException,
        ValueError,
        KeyError,
        IndexError,
        OSError,
        TypeError,
        OverflowError,
        RuntimeError,
    ):
        raise HTTPException(
            422, "Cannot read this spreadsheet. Use a valid UTF-8 CSV or .xlsx file."
        ) from None


def cell_text(cell, excel: bool):
    if excel:
        if cell.data_type in {"f", "e"}:
            raise ValueError(
                "Formulas and Excel errors are not accepted. Paste values instead."
            )
        cell = cell.value
    if cell is None:
        return ""
    value = str(cell).strip()
    if "\x00" in value:
        raise ValueError("Null characters are not allowed.")
    return value


def parse_rows(rows, excel=False):
    header = next(rows, None)
    if not header or len(header) > MAX_COLUMNS:
        raise HTTPException(422, "The first row must contain the column headers.")
    names = []
    for cell in header:
        name = re.sub(r"[\s-]+", "_", cell_text(cell, excel).lower())
        names.append(ALIASES.get(name, name))
    while names and not names[-1]:
        names.pop()
    if (
        len(names) != len(set(names))
        or not {"name", "email"} <= set(names)
        or set(names) - set(IMPORT_FIELDS)
    ):
        raise HTTPException(
            422,
            "Use the template headers: "
            + ", ".join(IMPORT_FIELDS)
            + ". Name and email are required.",
        )
    result = []
    for row_number, row in enumerate(rows, 2):
        if row_number > MAX_IMPORT_ROWS + 1:
            raise HTTPException(
                422,
                f"A file can contain at most {MAX_IMPORT_ROWS} data rows. "
                "Split larger files.",
            )
        try:
            cells = [cell_text(cell, excel) for cell in row]
            if not any(cells):
                continue
            if len(cells) > MAX_COLUMNS or any(cells[len(names) :]):
                raise ValueError("Unexpected values in extra columns.")
            result.append((row_number, dict(zip(names, cells)), None))
        except ValueError as error:
            result.append((row_number, {}, str(error)))
    if not result:
        raise HTTPException(422, "The spreadsheet contains no data rows.")
    return result


def safe_value(value):
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).isoformat()
    if isinstance(value, str):
        # Preserve text while preventing spreadsheet formula execution.
        value = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", "", value)
        normalized = re.sub(r"^[\s\ufeff]+", "", unicodedata.normalize("NFKC", value))
        if normalized.startswith(("=", "+", "-", "@")) or value.startswith(
            ("\t", "\r", "\n")
        ):
            value = "'" + value
        return value
    return value


def make_report(sections, file_format):
    output = io.BytesIO()
    if file_format == "csv":
        wrapper = io.TextIOWrapper(
            output, encoding="utf-8-sig", newline="", write_through=True
        )
        writer = csv.writer(wrapper)
        if len(sections) == 1:
            _, headers, rows = sections[0]
            writer.writerow(headers)
            writer.writerows([safe_value(value) for value in row] for row in rows)
        else:
            headers = list(
                dict.fromkeys(
                    header for _, columns, _ in sections for header in columns
                )
            )
            writer.writerow(["Report type", *headers])
            for title, columns, rows in sections:
                for row in rows:
                    values = dict(zip(columns, row))
                    writer.writerow(
                        [title, *(safe_value(values.get(header)) for header in headers)]
                    )
        wrapper.detach()
    else:
        if any(
            isinstance(value, str) and len(safe_value(value)) > 32767
            for _, _, rows in sections
            for row in rows
            for value in row
        ):
            raise HTTPException(
                422, "A report cell exceeds Excel's text limit. Export as CSV instead."
            )
        workbook = Workbook(write_only=True)
        for title, headers, rows in sections:
            sheet = workbook.create_sheet(title if len(sections) > 1 else "Report")
            sheet.freeze_panes = "A2"
            for index, header in enumerate(headers, 1):
                sheet.column_dimensions[get_column_letter(index)].width = max(
                    14, len(header) + 3
                )
            sheet.append(headers)
            for row in rows:
                cells = []
                for value in row:
                    value = safe_value(value)
                    if isinstance(value, str):
                        cell = WriteOnlyCell(sheet, value=value)
                        cell.data_type = "s"
                        cells.append(cell)
                    else:
                        cells.append(value)
                sheet.append(cells)
            sheet.auto_filter.ref = (
                f"A1:{get_column_letter(len(headers))}{len(rows) + 1}"
            )
        workbook.save(output)
        workbook.close()
    return output.getvalue()
