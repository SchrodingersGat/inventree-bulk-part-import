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
| Category Required | New parts cannot be imported without a category (default on) |
| Additional Column Names | Extra column names to recognise, in the format `Drawing Number = ipn; Vendor Code = sku` |

The file size is limited by the InvenTree *Upload Size Limit* setting.

## Usage

Open the **Part Import** panel on the Parts page, or on any part category page. Drop a workbook onto the panel, then check the field selected for each column and press **Review changes**. To try it, use [demo/demo_parts.xlsx](demo/demo_parts.xlsx), which contains invented data.

The review lists each part which would be created or updated:

- Parts are matched by IPN (or by name, if there is no IPN) and revision. If the match is not certain, you must choose what to do.
- For an existing part, only the description and the assembly flag are updated. A blank cell never clears a value.
- Each new company must be confirmed individually, replaced with an existing company, or left out. A company which was matched by name can also be replaced.
- If a category does not exist, or cannot contain parts, it must be corrected before those parts can be imported. A row with no category uses the category selected for new parts.
- By default, a new part with no category cannot be imported. Select a category for all new parts, or for each part. This can be turned off with the *Category Required* setting. Existing parts are not affected.

Rows can be edited, skipped or removed. The workbook itself is not changed, and the review is lost if you leave the page.

Press **Continue** to list the parts which are ready, then select which of them to import. Nothing is saved until you press **Import selected parts**. Parts which are not selected, or which have errors or open questions, stay in the review.

Each part is saved separately, along with its manufacturer and supplier parts. If anything fails, nothing is saved for that part and the others continue. If a record was changed by somebody else after the review, the part has to be checked again. Importing the same workbook again does not create duplicates.

Keep the page open until the import has finished. It takes a few minutes for 2000 parts. Images and attachments are not supported yet.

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

`POST /plugin/bulk-part-import/import/` saves up to 25 parts. It takes the same data as `plan/`, along with the parts which are approved:

```json
{"approved": [{"key": "...", "fingerprint": "..."}]}
```

The `fingerprint` is provided by `plan/`. The plan is calculated again before each part is saved, and the part is not saved if it is different. The response contains a `status` for each part: `created`, `updated`, `unchanged`, `changed` (check it again) or `failed`. To create a company which is used by more than one request, include its `roles` in the company decision.

Only the active sheet of an Excel file is read. The first row which is not blank must contain the column names.

## Development

Run `./run_tests.sh` inside the InvenTree devcontainer. Only use invented data in the tests.
