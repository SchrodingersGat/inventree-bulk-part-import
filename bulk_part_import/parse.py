"""Combine the workbook contents with suggested fields and warnings."""

from pathlib import PurePath
from typing import Any

from django.utils.translation import gettext_lazy as _

from .columns import FIELDS, IDENTIFIER_FIELDS, suggest_fields
from .workbook import read_workbook


def parse_workbook(
    data: bytes, filename: str, max_rows: int, custom_columns: dict | None = None
) -> dict[str, Any]:
    """Read a workbook, and suggest how each column should be imported.

    Arguments:
        data: The contents of the file
        filename: The name of the file
        max_rows: The maximum number of data rows to allow
        custom_columns: Additional column names to recognise

    Raises:
        WorkbookError: If the workbook cannot be read
    """
    workbook = read_workbook(data, filename, max_rows)
    fields, duplicates, assumed = suggest_fields(workbook.headers, custom_columns)

    warnings = []

    def warn(code, message, column=None, lines=()):
        warnings.append({
            "code": code,
            "message": str(message),
            "column": column,
            "lines": list(lines),
        })

    if workbook.ignored_sheets:
        warn(
            "ignored_sheets",
            _("Only the sheet '%(sheet)s' was read") % {"sheet": workbook.sheet},
        )

    if "name" not in fields and "ipn" not in fields:
        warn("no_identifier", _("Select the column which holds the part name or IPN"))

    if assumed is not None:
        warn(
            "assumed_field",
            _("'%(column)s' could be the name or the IPN. Check the selected field.")
            % {"column": workbook.headers[assumed]},
            column=assumed,
        )

    for idx in duplicates:
        warn(
            "duplicate_column",
            _("'%(column)s' was not used, as another column is used for the same field")
            % {"column": workbook.headers[idx]},
            column=idx,
        )

    columns = []

    for idx, header in enumerate(workbook.headers):
        converted = [row.line for row in workbook.rows if idx in row.converted]
        errors = [row.line for row in workbook.rows if idx in row.errors]
        name = header or _("Column %(number)s") % {"number": idx + 1}

        if converted and fields[idx] in IDENTIFIER_FIELDS:
            warn(
                "converted_value",
                _(
                    "'%(column)s' has values stored as numbers or dates. "
                    "Leading zeros may be missing."
                )
                % {"column": name},
                column=idx,
                lines=converted,
            )

        if errors:
            warn(
                "cell_error",
                _("'%(column)s' contains Excel errors") % {"column": name},
                column=idx,
                lines=errors,
            )

        columns.append({
            "index": idx,
            "header": header,
            "field": fields[idx],
            "converted_lines": converted,
        })

    return {
        "filename": PurePath(filename).name,
        "sheet": workbook.sheet,
        "fields": [
            {
                "key": key,
                "label": str(info["label"]),
                "identifier": key in IDENTIFIER_FIELDS,
            }
            for key, info in FIELDS.items()
        ],
        "columns": columns,
        "rows": [{"line": row.line, "values": row.values} for row in workbook.rows],
        "warnings": warnings,
    }
