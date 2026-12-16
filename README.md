# BulkPartImport

Bulk part importer tool for InvenTree

## Installation

### InvenTree Plugin Manager

... todo ...

### Command Line 

To install manually via the command line, run the following command:

```bash
pip install inventree-bulk-part-import
```

## Configuration

| Setting | Description |
| --- | --- |
| Maximum Rows | Maximum number of rows allowed in a workbook (default 2000) |
| Additional Column Names | Extra column names to recognise, in the format `Drawing Number = ipn; Vendor Code = sku` |

The file size is limited by the InvenTree *Upload Size Limit* setting.

## Usage

Open the **Part Import** panel on the Parts page, or on any part category page. Drop a workbook onto the panel, then check the field selected for each column and press **Review changes**. To try it, use [demo/demo_parts.xlsx](demo/demo_parts.xlsx), which contains invented data.

The review lists each part which would be created or updated:

- Parts are matched by IPN (or by name, if there is no IPN) and revision. If the match is not certain, you must choose what to do.
- For an existing part, only the description and the assembly flag are updated. A blank cell never clears a value.
- Each new company must be confirmed individually, replaced with an existing company, or left out. A company which was matched by name can also be replaced.
- If a category does not exist, the row is flagged and the category selected for new parts is used.

Rows can be edited, skipped or removed. The workbook itself is not changed, and the review is lost if you leave the page.

The panel only displays a preview so far. It does not create or change any parts.

Workbooks can also be read via the API:

`POST /plugin/bulk-part-import/parse/` with the workbook (CSV, XLS or XLSX) as the `file` field.

The response contains the rows, a suggested field for each column, and any warnings. Nothing is saved. The user must be able to view parts, and either add or change them.

`POST /plugin/bulk-part-import/plan/` compares rows with the existing records, and returns what an import would do. Nothing is saved. For example:

```json
{
  "rows": [{"line": 2, "data": {"ipn": "BRK-1", "name": "Bracket"}}],
  "category": 3,
  "part_decisions": [{"key": "...", "action": "update", "part": 12}],
  "company_decisions": [{"key": "...", "action": "create"}]
}
```

Each part and company in the response has a `key`, which is used to send a decision.

Only the active sheet of an Excel file is read. The first row which is not blank must contain the column names.

## Development

Run `./run_tests.sh` inside the InvenTree devcontainer. Only use invented data in the tests.
