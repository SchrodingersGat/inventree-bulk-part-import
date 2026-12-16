"""Tests for reading workbooks."""

import io
import zipfile
from datetime import datetime
from unittest import mock

import openpyxl
from django.test import SimpleTestCase

from bulk_part_import import workbook
from bulk_part_import.workbook import WorkbookError, read_workbook

from .helpers import HEADERS, edit_sheet, make_csv, make_xls, make_xlsx


class WorkbookTestCase(SimpleTestCase):
    """Base class for workbook tests."""

    def read(self, data, filename="parts.csv", max_rows=100):
        """Read a workbook."""
        return read_workbook(data, filename, max_rows)

    def assert_error(self, text, data, filename="parts.csv", **kwargs):
        """Check that a workbook is rejected, with the expected message."""
        with self.assertRaises(WorkbookError) as cm:
            self.read(data, filename, **kwargs)

        self.assertIn(text, str(cm.exception))


class CsvTests(WorkbookTestCase):
    """Tests for CSV files."""

    def test_basic(self):
        """Values are text, with surrounding spaces removed."""
        book = self.read(make_csv([HEADERS, [" 00123 ", "A", "Bracket"]]))

        self.assertEqual(book.headers, HEADERS)
        self.assertEqual(book.rows[0].values, ["00123", "A", "Bracket"])
        self.assertEqual(book.rows[0].converted, [])

    def test_encodings(self):
        """The encodings saved by Excel are all supported."""
        rows = [HEADERS, ["P1", "A", "Ø5 café"]]

        for encoding in ["utf-8", "utf-8-sig", "cp1252", "utf-16"]:
            with self.subTest(encoding=encoding):
                book = self.read(make_csv(rows, encoding=encoding))
                self.assertEqual(book.headers, HEADERS)
                self.assertEqual(book.rows[0].values, rows[1])

    def test_invalid_text(self):
        """A file which is not text is rejected."""
        self.assert_error("not valid text", b"Name\n\x81\x8d\x8f")

    def test_delimiters(self):
        """The delimiter is detected from the header."""
        for delimiter in [",", ";", "\t"]:
            with self.subTest(delimiter=delimiter):
                data = make_csv([HEADERS, ["P1", "A", "x"]], delimiter=delimiter)
                self.assertEqual(self.read(data).headers, HEADERS)

    def test_delimiter_after_blank_row(self):
        """A blank row above the header does not affect the delimiter."""
        book = self.read(b",,\nName,Revision\nP1,A\n")
        self.assertEqual(book.headers, ["Name", "Revision"])

    def test_line_numbers(self):
        """Line numbers match the file, with blank lines and line breaks in values."""
        data = b'\nName,Description\nP1,"two\nlines"\n\n , \nP2,x\n'
        book = self.read(data)

        self.assertEqual([row.line for row in book.rows], [3, 7])
        self.assertEqual(book.rows[0].values, ["P1", "two\nlines"])

    def test_unclosed_quote(self):
        """An unclosed quote is reported, as it would swallow the rows below."""
        self.assert_error("line 3", b'Name,Description\nP1,x\nP2,"open\nP3,y\n')

    def test_uneven_rows(self):
        """Every row has a value for every column."""
        book = self.read(b"Name,Revision\nP1\nP2,A,extra\n")

        self.assertEqual(book.headers, ["Name", "Revision", ""])
        self.assertEqual(book.rows[0].values, ["P1", "", ""])
        self.assertEqual(book.rows[1].values, ["P2", "A", "extra"])

    def test_null_characters(self):
        """Null characters are removed, as the database cannot store them."""
        self.assertEqual(self.read(b"Name\nP\x001\n").rows[0].values, ["P1"])


class ExcelTests(WorkbookTestCase):
    """Tests for XLSX and XLS files."""

    def test_number_conversion(self):
        """Numbers become text, and are marked as converted."""
        rows = [HEADERS, [10023, 1.5, None], ["00123", "A", "Bracket"]]

        for filename, data in [
            ("parts.xlsx", make_xlsx(rows)),
            ("PARTS.XLS", make_xls(rows)),
        ]:
            with self.subTest(filename=filename):
                book = self.read(data, filename)
                self.assertEqual(book.sheet, "Parts")
                self.assertEqual(book.rows[0].values, ["10023", "1.5", ""])
                self.assertEqual(book.rows[0].converted, [0, 1])
                self.assertEqual(book.rows[1].values, ["00123", "A", "Bracket"])
                self.assertEqual(book.rows[1].converted, [])
                self.assertEqual([row.line for row in book.rows], [2, 3])

    def test_dates(self):
        """Excel may turn a part number such as 3-4 into a date."""
        book = self.read(make_xlsx([["Name"], [datetime(2026, 4, 3)]]), "p.xlsx")

        self.assertEqual(book.rows[0].values, ["2026-04-03"])
        self.assertEqual(book.rows[0].converted, [0])

    def test_errors(self):
        """Excel error values are marked."""
        book = self.read(make_xlsx([["Name", "Units"], ["P1", "#REF!"]]), "p.xlsx")
        self.assertEqual(book.rows[0].errors, [1])

    def test_blank_rows(self):
        """Blank rows are skipped, but still counted in the line number."""
        data = make_xlsx([["Name"], ["P1"], [None], ["P2"]])
        self.assertEqual([r.line for r in self.read(data, "p.xlsx").rows], [2, 4])

    def test_active_sheet(self):
        """The active sheet is read, and the others are listed."""
        book = openpyxl.Workbook()
        book.active.append(["Wrong"])
        sheet = book.create_sheet("Second")
        sheet.append(["Name"])
        sheet.append(["P1"])
        book.active = sheet
        output = io.BytesIO()
        book.save(output)

        result = self.read(output.getvalue(), "p.xlsx")
        self.assertEqual(result.sheet, "Second")
        self.assertEqual(result.ignored_sheets, ["Sheet"])

    def test_active_sheet_xls(self):
        """The active sheet is also used for an XLS file."""
        import xlwt

        book = xlwt.Workbook()
        book.add_sheet("First").write(0, 0, "Wrong")
        sheet = book.add_sheet("Second")
        sheet.write(0, 0, "Name")
        sheet.write(1, 0, "P1")
        book.set_active_sheet(1)
        output = io.BytesIO()
        book.save(output)

        result = self.read(output.getvalue(), "p.xls")
        self.assertEqual(result.sheet, "Second")
        self.assertEqual(result.ignored_sheets, ["First"])

    def test_wrong_content(self):
        """The content must match the file extension."""
        xls = make_xls([["Name"], ["P1"]])
        xlsx = make_xlsx([["Name"], ["P1"]])

        self.assert_error("password protected", xls, "p.xlsx")
        self.assert_error("not a valid XLS file", xlsx, "p.xls")
        self.assert_error("not a valid XLSX file", b"Name\nP1", "p.xlsx")

    def test_damaged(self):
        """A damaged file gives a clear error, and not an exception."""
        xls = make_xls([["Name"], ["P1"]])
        xlsx = make_xlsx([["Name"], ["P1"]])

        self.assert_error("damaged", xlsx[: len(xlsx) // 2], "p.xlsx")
        self.assert_error("damaged", xls[:600], "p.xls")


class LimitTests(WorkbookTestCase):
    """Tests for limits on the workbook contents."""

    def test_format(self):
        """Only the supported file types are allowed."""
        for filename in ["parts.txt", "parts", "parts.xlsm", "csv"]:
            with self.subTest(filename=filename):
                self.assert_error("Unsupported", b"Name\nP1", filename)

    def test_empty(self):
        """A file without any data is rejected."""
        self.assert_error("empty", b"")
        self.assert_error("empty", b"\n , \n")
        self.assert_error("no data", b"Name\n\n")

    def test_rows(self):
        """The row limit does not count the header or blank rows."""
        rows = [["Name"], ["P1"], [""], ["P2"]]

        for filename, data in [
            ("p.csv", make_csv(rows)),
            ("p.xlsx", make_xlsx(rows)),
            ("p.xls", make_xls(rows)),
        ]:
            with self.subTest(filename=filename):
                self.assertEqual(len(self.read(data, filename, max_rows=2).rows), 2)
                self.assert_error("more than 1 rows", data, filename, max_rows=1)

    def test_columns(self):
        """The number of columns is limited."""
        for count in [100, 101, 300]:
            rows = [[f"C{i}" for i in range(count)], ["x"]]
            for filename, data in [("p.csv", make_csv(rows)), ("p.xlsx", make_xlsx(rows))]:
                with self.subTest(filename=filename, count=count):
                    if count > 100:
                        self.assert_error("more than 100 columns", data, filename)
                    else:
                        self.assertEqual(len(self.read(data, filename).headers), 100)

    def test_unpacked_size(self):
        """A file which expands to a huge size is rejected before it is opened."""
        output = io.BytesIO()

        with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("xl/worksheets/sheet1.xml", b"0" * (26 * 1024 * 1024))

        data = output.getvalue()
        self.assertLess(len(data), 100 * 1024)

        with mock.patch.object(openpyxl, "load_workbook") as load:
            self.assert_error("too large when unpacked", data, "p.xlsx")

        load.assert_not_called()

    def test_wrong_sheet_size(self):
        """Data is not hidden if the file declares the wrong sheet size."""
        data = edit_sheet(
            make_xlsx([["Name", "Rev"], ["P1", "A"]]), b'ref="A1:B2"', b'ref="A1"'
        )

        self.assertEqual(self.read(data, "p.xlsx").rows[0].values, ["P1", "A"])

    def test_huge_row_number(self):
        """A tiny file cannot force the server to create billions of blank rows."""
        data = edit_sheet(
            make_xlsx([["Name"], ["P1"]]),
            b"</sheetData>",
            b'<row r="999999999999"><c t="inlineStr"><is><t>P2</t></is></c></row></sheetData>',
        )

        self.assertEqual(len(self.read(data, "p.xlsx").rows), 1)

    def test_contents_not_logged(self):
        """Workbook contents are not written to the log."""
        with (
            mock.patch.object(workbook, "read_xlsx", side_effect=ValueError("secret")),
            mock.patch.object(workbook, "logger") as logger,
        ):
            self.assert_error("damaged", b"PK", "p.xlsx")

        self.assertNotIn("secret", str(logger.mock_calls))
