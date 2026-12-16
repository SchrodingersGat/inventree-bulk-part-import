"""Build workbooks for testing. All data is invented."""

import io
import zipfile

import openpyxl

HEADERS = ["Name", "Revision", "Description"]


def make_csv(rows, encoding="utf-8", delimiter=",") -> bytes:
    """Create a simple CSV file (values are not quoted)."""
    return "\r\n".join(delimiter.join(row) for row in rows).encode(encoding)


def make_xlsx(rows, extra_sheets=()) -> bytes:
    """Create an XLSX file, with the rows on the first sheet."""
    book = openpyxl.Workbook()
    book.active.title = "Parts"

    for row in rows:
        book.active.append(row)

    for name in extra_sheets:
        book.create_sheet(name)

    output = io.BytesIO()
    book.save(output)
    return output.getvalue()


def make_xls(rows) -> bytes:
    """Create an (older) XLS file."""
    import xlwt

    book = xlwt.Workbook()
    sheet = book.add_sheet("Parts")

    for y, row in enumerate(rows):
        for x, value in enumerate(row):
            if value is not None:
                sheet.write(y, x, value)

    output = io.BytesIO()
    book.save(output)
    return output.getvalue()


def edit_sheet(data: bytes, old: bytes, new: bytes) -> bytes:
    """Replace part of the XML for the first sheet of an XLSX file."""
    output = io.BytesIO()

    with (
        zipfile.ZipFile(io.BytesIO(data)) as source,
        zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as target,
    ):
        for info in source.infolist():
            content = source.read(info)

            if info.filename.endswith("sheet1.xml"):
                assert old in content  # noqa: S101
                content = content.replace(old, new)

            target.writestr(info.filename, content)

    return output.getvalue()
