"""Read an uploaded workbook (CSV or Excel) into clean rows of text.

Nothing in this module touches the database, and nothing is saved to disk.
Uploaded workbooks are untrusted, so every reader enforces limits as it reads.
"""

import codecs
import csv
import io
import re
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date, datetime, time
from pathlib import PurePath
from typing import Any

import structlog
from django.utils.translation import gettext_lazy as _

logger = structlog.get_logger("inventree")

SUPPORTED_FORMATS = ["csv", "xls", "xlsx"]

# More columns than this is almost certainly not a parts list
MAX_COLUMNS = 100

# A small .xlsx file can expand to many gigabytes ("zip bomb")
MAX_UNPACKED_SIZE = 25 * 1024 * 1024

# The last row of an Excel sheet. A damaged or hostile file may claim a higher number,
# and the library would create every blank row up to that point.
MAX_SHEET_ROWS = 1048576

# Characters which identify the actual content of a file
ZIP_SIGNATURE = b"PK\x03\x04"
OLE_SIGNATURE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"

CSV_DELIMITERS = [",", ";", "\t"]


class WorkbookError(Exception):
    """The workbook cannot be read. The message is safe to display to the user."""


@dataclass
class Row:
    """A single row of data.

    Attributes:
        line: The line (CSV) or row (Excel) number in the original file, starting from 1
        values: Text values, one for each column in the workbook
        converted: Indices of values which were stored as a number or date, not as text
        errors: Indices of values which hold an Excel error, such as #REF!
    """

    line: int
    values: list[str]
    converted: list[int] = field(default_factory=list)
    errors: list[int] = field(default_factory=list)


@dataclass
class Workbook:
    """The contents of a workbook.

    Attributes:
        headers: Column headers (an empty string if a column has no header)
        rows: Data rows. Blank rows are left out.
        sheet: Name of the sheet which was read (Excel only)
        ignored_sheets: Names of any other sheets in the file
    """

    headers: list[str]
    rows: list[Row]
    sheet: str = ""
    ignored_sheets: list[str] = field(default_factory=list)


class CellError(str):  # noqa: FURB189
    """The text of an Excel error value, such as #REF!."""


def clean_value(value: Any) -> str:
    """Convert a cell value to text."""
    if value is None:
        return ""

    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"

    # Excel stores every number as a float, so 10023 may be read as 10023.0
    if isinstance(value, float) and value.is_integer():
        value = int(value)

    if isinstance(value, datetime) and value.time() == time.min:
        value = value.date()

    if isinstance(value, (date, time)):
        return value.isoformat()

    # Null characters cannot be stored in the database
    return str(value).replace("\x00", "").strip()


def read_workbook(data: bytes, filename: str, max_rows: int) -> Workbook:
    """Read a workbook.

    Arguments:
        data: The contents of the file
        filename: The name of the file, used to determine the format
        max_rows: The maximum number of data rows to allow

    Raises:
        WorkbookError: If the file cannot be read, or exceeds a limit
    """
    file_format = PurePath(filename).suffix.lower().lstrip(".")

    if file_format not in SUPPORTED_FORMATS:
        raise WorkbookError(_("Unsupported file type. Use a CSV, XLS or XLSX file."))

    if not data:
        raise WorkbookError(_("The file is empty"))

    if file_format == "csv":
        return build_workbook(read_csv(data), max_rows)

    # The Excel libraries raise many different errors for a damaged file
    try:
        if file_format == "xlsx":
            return read_xlsx(data, max_rows)
        return read_xls(data, max_rows)
    except WorkbookError:
        raise
    except Exception as exc:  # noqa: BLE001
        # Log the type only, as the message may include workbook contents
        logger.warning("Failed to read workbook", error=type(exc).__name__)
        raise WorkbookError(_("The file is damaged or is not a valid Excel file"))


def build_workbook(
    lines: Iterator[tuple[int, list[Any]]], max_rows: int, **kwargs
) -> Workbook:
    """Convert raw lines into a workbook. The first line which is not blank is the header.

    Arguments:
        lines: Iterator of (line number, cell values)
        max_rows: The maximum number of data rows to allow
        kwargs: Additional attributes for the workbook
    """
    headers: list[str] | None = None
    rows: list[Row] = []
    width = 0

    for line, cells in lines:
        values = [clean_value(cell) for cell in cells]

        while values and not values[-1]:
            values.pop()

        if not values:
            continue

        if len(values) > MAX_COLUMNS:
            raise WorkbookError(
                _("The file has more than %(limit)s columns") % {"limit": MAX_COLUMNS}
            )

        width = max(width, len(values))

        if headers is None:
            headers = values
            continue

        if len(rows) >= max_rows:
            raise WorkbookError(
                _("The file has more than %(limit)s rows") % {"limit": max_rows}
            )

        # Trailing blank values have been removed, so only check the remainder
        cells = cells[: len(values)]

        rows.append(
            Row(
                line=line,
                values=values,
                converted=[
                    idx
                    for idx, cell in enumerate(cells)
                    if isinstance(cell, (int, float, date, time))
                    and not isinstance(cell, bool)
                ],
                errors=[
                    idx for idx, cell in enumerate(cells) if isinstance(cell, CellError)
                ],
            )
        )

    if headers is None:
        raise WorkbookError(_("The file is empty"))

    if not rows:
        raise WorkbookError(_("The file has column headers, but no data"))

    # Ensure that every row has a value for every column
    headers += [""] * (width - len(headers))

    for row in rows:
        row.values += [""] * (width - len(row.values))

    return Workbook(headers=headers, rows=rows, **kwargs)


def decode_text(data: bytes) -> str:
    """Decode the contents of a CSV file."""
    # Excel saves "Unicode text" as UTF-16
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        encodings = ["utf-16"]
    else:
        # 'utf-8-sig' also removes the hidden leading character added by Excel
        encodings = ["utf-8-sig", "cp1252"]

    for encoding in encodings:
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue

    raise WorkbookError(
        _("The file is not valid text. Save it as UTF-8 and try again.")
    )


def find_delimiter(text: str) -> str:
    """Return the delimiter which splits the header into the most columns.

    Lines without any text are skipped, as Excel saves a blank row as ",,,".

    Excel uses a semicolon in regions where the comma is the decimal separator.
    """

    def count_columns(delimiter: str) -> int:
        reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
        try:
            return next(
                (len(row) for row in reader if re.search(r"\w", "".join(row))), 0
            )
        except csv.Error:
            return 0

    # The first delimiter (comma) is used if there is no difference
    return max(CSV_DELIMITERS, key=count_columns)


def read_csv(data: bytes) -> Iterator[tuple[int, list[Any]]]:
    """Read lines from a CSV file.

    Quoted values may contain line breaks, so track where each record starts.
    """
    text = decode_text(data)

    # Strict mode reports an unclosed quote, which would otherwise swallow later rows
    reader = csv.reader(
        io.StringIO(text, newline=""), delimiter=find_delimiter(text), strict=True
    )

    line = 1

    try:
        for row in reader:
            yield line, row
            line = reader.line_num + 1
    except csv.Error:
        raise WorkbookError(
            _("The file could not be read at line %(line)s. Check for unclosed quotes.")
            % {"line": line}
        )


def check_xlsx_size(data: bytes) -> None:
    """Check the unpacked size of an .xlsx file, without unpacking it.

    The sizes are declared by the file itself, but they can be trusted as a limit:
    Python will not read more than the declared size of each entry.
    """
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        size = sum(info.file_size for info in archive.infolist())

    if size > MAX_UNPACKED_SIZE:
        raise WorkbookError(
            _("The file is too large when unpacked (limit %(limit)s MB)")
            % {"limit": MAX_UNPACKED_SIZE // (1024 * 1024)}
        )


def read_xlsx(data: bytes, max_rows: int) -> Workbook:
    """Read the active sheet of an .xlsx file."""
    import openpyxl
    from openpyxl.cell.read_only import EMPTY_CELL

    if data.startswith(OLE_SIGNATURE):
        raise WorkbookError(
            _(
                "The file is password protected, or is an older XLS file with the wrong name"
            )
        )

    if not data.startswith(ZIP_SIGNATURE):
        raise WorkbookError(_("The file is not a valid XLSX file"))

    check_xlsx_size(data)

    # data_only: read the saved result of each formula, not the formula itself
    book = openpyxl.load_workbook(
        io.BytesIO(data), read_only=True, data_only=True, keep_links=False
    )

    try:
        sheet = book.active

        if sheet is None or not hasattr(sheet, "iter_rows"):
            raise WorkbookError(_("The active sheet does not contain a table"))

        # Some programs save the wrong sheet size, which would hide data
        sheet.reset_dimensions()

        def lines():
            # Read one column more than allowed, so that the limit can be reported
            rows = sheet.iter_rows(max_col=MAX_COLUMNS + 1, max_row=MAX_SHEET_ROWS)
            previous = None

            for idx, row in enumerate(rows, start=1):
                # The same object is returned for each missing row, so skip these quickly
                if row is previous:
                    continue

                previous = row

                # Skip blank rows before converting each cell, as a file may have many
                if all(cell.value is None for cell in row if cell is not EMPTY_CELL):
                    continue

                yield (
                    idx,
                    [
                        CellError(cell.value) if cell.data_type == "e" else cell.value
                        for cell in row
                    ],
                )

        return build_workbook(
            lines(),
            max_rows,
            sheet=sheet.title,
            ignored_sheets=[name for name in book.sheetnames if name != sheet.title],
        )
    finally:
        book.close()


def read_xls(data: bytes, max_rows: int) -> Workbook:
    """Read the active sheet of an (older) .xls file."""
    import xlrd

    if not data.startswith(OLE_SIGNATURE):
        raise WorkbookError(_("The file is not a valid XLS file"))

    # Discard library output, which would otherwise be written to the server log
    book = xlrd.open_workbook(file_contents=data, logfile=io.StringIO(), on_demand=True)

    try:
        names = book.sheet_names()

        # 'sheet_visible' marks the active sheet, but some programs only set 'sheet_selected'
        active = max(
            range(book.nsheets),
            key=lambda idx: (
                book.sheet_by_index(idx).sheet_visible,
                book.sheet_by_index(idx).sheet_selected,
            ),
        )
        sheet = book.sheet_by_index(active)

        def convert(cell):
            if cell.ctype == xlrd.XL_CELL_DATE:
                try:
                    return xlrd.xldate_as_datetime(cell.value, book.datemode)
                except (ValueError, OverflowError):
                    return cell.value
            if cell.ctype == xlrd.XL_CELL_BOOLEAN:
                return bool(cell.value)
            if cell.ctype == xlrd.XL_CELL_ERROR:
                return CellError(xlrd.error_text_from_code.get(cell.value, "#ERROR"))
            return cell.value

        return build_workbook(
            (
                (idx + 1, [convert(cell) for cell in sheet.row(idx)])
                for idx in range(sheet.nrows)
            ),
            max_rows,
            sheet=names[active],
            ignored_sheets=[name for i, name in enumerate(names) if i != active],
        )
    finally:
        book.release_resources()
