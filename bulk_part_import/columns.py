"""Match the columns of a workbook to the fields which can be imported."""

import re

from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _

# Fields which can be imported, with the column names recognised for each.
# If several columns match the same field, the name listed first is preferred.
FIELDS: dict[str, dict] = {
    "ipn": {
        "label": _("IPN"),
        "columns": ["ipn", "internal part number", "internal part no"],
    },
    "name": {"label": _("Name"), "columns": ["name", "part name"]},
    "revision": {
        "label": _("Revision"),
        "columns": ["revision", "part revision", "rev"],
    },
    "description": {
        "label": _("Description"),
        "columns": ["description", "part description", "desc"],
    },
    "assembly": {
        "label": _("Assembly"),
        "columns": ["assembly", "is assembly", "type", "part type"],
    },
    "category": {
        "label": _("Category"),
        "columns": ["category", "part category", "category path"],
    },
    "units": {
        "label": _("Units"),
        "columns": ["units", "unit", "uom", "unit of measure"],
    },
    "keywords": {"label": _("Keywords"), "columns": ["keywords"]},
    "link": {"label": _("Link"), "columns": ["link", "url"]},
    "image": {
        "label": _("Image"),
        "columns": ["image", "image name", "image file", "image filename", "picture"],
    },
    "manufacturer": {
        "label": _("Manufacturer"),
        "columns": ["manufacturer", "manufacturer name", "mfr", "mfg"],
    },
    "mpn": {
        "label": _("Manufacturer Part Number"),
        "columns": [
            "mpn",
            "manufacturer part number",
            "manufacturer part no",
            "mfr part number",
            "mfg part number",
        ],
    },
    "supplier": {
        "label": _("Supplier"),
        "columns": ["supplier", "supplier name", "vendor", "vendor name"],
    },
    "sku": {
        "label": _("Supplier Part Number"),
        "columns": [
            "sku",
            "supplier part number",
            "supplier part no",
            "vendor part number",
            "vendor part no",
        ],
    },
}

# These could mean either the IPN or the name, depending on the other columns
PART_NUMBER_COLUMNS = ["part number", "part no", "part num", "pn"]

# Values which identify a record, so a lost leading zero would be a different record
IDENTIFIER_FIELDS = ["ipn", "name", "revision", "mpn", "sku"]


def normalize(name: str) -> str:
    """Simplify a column name for comparison, ignoring case, spaces and punctuation."""
    return " ".join(re.findall(r"\w+", name.replace("_", " ").casefold()))


def parse_custom_columns(value: str) -> dict[str, str]:
    """Parse the plugin setting which defines additional column names.

    Arguments:
        value: Text in the format 'Drawing Number = ipn; Vendor Code = sku'

    Returns:
        A map of normalized column names to field names

    Raises:
        ValidationError: If the text is not in the correct format
    """
    columns = {}

    for entry in str(value or "").split(";"):
        if not entry.strip():
            continue

        column, _separator, field_name = entry.rpartition("=")
        column = normalize(column)
        field_name = field_name.strip().lower()

        if not column:
            raise ValidationError(
                _("Enter each column in the format: Column Name = field")
            )

        if field_name not in FIELDS:
            raise ValidationError(
                _("Unknown field '%(field)s'. Use one of: %(options)s")
                % {"field": field_name, "options": ", ".join(FIELDS)}
            )

        columns[column] = field_name

    return columns


def suggest_fields(
    headers: list[str], custom: dict[str, str] | None = None
) -> tuple[list[str | None], list[int], int | None]:
    """Suggest a field for each column. A field is never suggested for two columns.

    Arguments:
        headers: The column headers
        custom: Additional column names, which take priority over the built-in names

    Returns:
        A tuple of:
        - The suggested field for each column (None if the column is not recognised)
        - Columns which were recognised, but whose field is taken by another column
        - The column which was assumed to be the IPN or name, if any
    """
    custom = custom or {}
    names = [normalize(header) for header in headers]
    fields: list[str | None] = [None] * len(headers)
    recognised = set()

    for field_name, info in FIELDS.items():
        options = [column for column, target in custom.items() if target == field_name]

        # A custom name may override the built-in meaning of a column
        options += [column for column in info["columns"] if column not in custom]

        matches = [
            idx
            for option in options
            for idx, name in enumerate(names)
            if name == option
        ]

        recognised.update(matches)

        if matches:
            fields[matches[0]] = field_name

    assumed = None

    for idx, name in enumerate(names):
        if name not in PART_NUMBER_COLUMNS or name in custom:
            continue

        recognised.add(idx)

        # A new part must have a name, so fill that first
        for field_name in ["name", "ipn"]:
            if field_name not in fields:
                fields[idx] = field_name
                assumed = idx if assumed is None else assumed
                break

    duplicates = [idx for idx in sorted(recognised) if fields[idx] is None]

    return fields, duplicates, assumed
