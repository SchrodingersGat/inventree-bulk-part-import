"""Tests for matching columns to fields."""

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase

from bulk_part_import.columns import FIELDS, parse_custom_columns, suggest_fields


class SuggestFieldTests(SimpleTestCase):
    """Tests for suggesting a field for each column."""

    def test_ipn_and_name(self):
        """The IPN and name are separate fields."""
        fields, duplicates, assumed = suggest_fields(["Name", "IPN", "Colour"])
        self.assertEqual(fields, ["name", "ipn", None])
        self.assertEqual(duplicates, [])
        self.assertIsNone(assumed)

    def test_case_and_punctuation(self):
        """Case, spaces and punctuation are ignored."""
        fields, _, _ = suggest_fields(["  part_NAME ", "Rev.", "Supplier  Part-No"])
        self.assertEqual(fields, ["name", "revision", "sku"])

    def test_original_tool_columns(self):
        """The columns used by the original command line tool are recognised."""
        fields, duplicates, _ = suggest_fields([
            "Part Number",
            "Revision",
            "QTY",
            "Description",
            "Type",
            "Manufacturer Name",
            "Manufacturer Part Number",
            "Supplier Name",
            "Supplier Part Number",
        ])

        self.assertEqual(
            fields,
            [
                "name",
                "revision",
                None,
                "description",
                "assembly",
                "manufacturer",
                "mpn",
                "supplier",
                "sku",
            ],
        )
        self.assertEqual(duplicates, [])

    def test_part_number(self):
        """The meaning of 'Part Number' depends on the other columns."""
        for headers, expected, assumed in [
            (["Part Number"], ["name"], 0),
            (["Part Number", "Name"], ["ipn", "name"], 0),
            (["Part Number", "IPN"], ["name", "ipn"], 0),
            (["Part Number", "IPN", "Name"], [None, "ipn", "name"], None),
        ]:
            with self.subTest(headers=headers):
                result = suggest_fields(headers)
                self.assertEqual(result[0], expected)
                self.assertEqual(result[2], assumed)

    def test_duplicates(self):
        """A field is only suggested once, for the preferred column."""
        fields, duplicates, _ = suggest_fields(["Type", "Assembly", "Assembly"])
        self.assertEqual(fields, [None, "assembly", None])
        self.assertEqual(duplicates, [0, 2])

    def test_custom_columns(self):
        """Custom names are preferred, and can change the meaning of a built-in name."""
        custom = {"drawing": "ipn", "type": "category", "part number": "ipn"}

        self.assertEqual(
            suggest_fields(["IPN", "Drawing", "Type"], custom)[0],
            [None, "ipn", "category"],
        )
        self.assertEqual(suggest_fields(["Part Number"], custom), (["ipn"], [], None))


class CustomColumnTests(SimpleTestCase):
    """Tests for the setting which defines additional column names."""

    def test_valid(self):
        """Multiple columns can be defined."""
        self.assertEqual(
            parse_custom_columns(" Drawing No. = IPN ; Vendor Code=sku; "),
            {"drawing no": "ipn", "vendor code": "sku"},
        )
        self.assertEqual(parse_custom_columns(""), {})

    def test_invalid(self):
        """Mistakes are reported."""
        for value in ["Drawing", "= ipn", "Drawing = colour"]:
            with self.subTest(value=value), self.assertRaises(ValidationError):
                parse_custom_columns(value)

    def test_built_in_names_are_unique(self):
        """Each built-in column name belongs to a single field."""
        names = [name for info in FIELDS.values() for name in info["columns"]]
        self.assertEqual(len(names), len(set(names)))
