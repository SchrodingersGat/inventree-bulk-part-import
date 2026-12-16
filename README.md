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

Open the **Part Import** panel on the Parts page, or on any part category page. Drop a workbook onto the panel, then check the field selected for each column. To try it, use [demo/demo_parts.xlsx](demo/demo_parts.xlsx), which contains invented data.

The panel only displays a preview so far. It does not create or change any parts.

Workbooks can also be read via the API:

`POST /plugin/bulk-part-import/parse/` with the workbook (CSV, XLS or XLSX) as the `file` field.

The response contains the rows, a suggested field for each column, and any warnings. Nothing is saved. The user must be able to view parts, and either add or change them.

Only the active sheet of an Excel file is read. The first row which is not blank must contain the column names.

## Development

Run `./run_tests.sh` inside the InvenTree devcontainer. Only use invented data in the tests.
