[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![PyPI](https://img.shields.io/pypi/v/inventree-bulk-part-import)](https://pypi.org/project/inventree-bulk-part-import/)
[![CI](https://github.com/SchrodingersGat/inventree-bulk-part-import/actions/workflows/ci.yaml/badge.svg)](https://github.com/SchrodingersGat/inventree-bulk-part-import/actions/workflows/ci.yaml)

# BulkPartImport

Bulk part importer tool for InvenTree

## Installation

### InvenTree Plugin Manager

Install via the plugin manager in the InvenTree admin center.

### Command Line 

To install manually via the command line, run the following command:

```bash
pip install inventree-bulk-part-import
```

## Configuration

| Setting | Description |
| --- | --- |
| Access Group | Only members of this group can see and use the import tool, including superusers (default blank, for all users). If the group is deleted, nobody has access until this setting is changed |
| Maximum Rows | Maximum number of rows allowed in a workbook (default 2000) |
| Category Required | New parts cannot be imported without a category (default on) |
| Additional Column Names | Extra column names to recognise, in the format `Drawing Number = ipn; Vendor Code = sku` |

Users also need permission to view parts, and to add or change them. The *Access Group* does not replace this.

The file size is limited by the InvenTree *Upload Size Limit* setting.

## Usage

Open the **Part Import** panel on the Parts page, or on any part category page. Drop a workbook onto the panel, then check the field selected for each column and press **Accept Columns**. To try it, use [demo/demo_parts.xlsx](demo/demo_parts.xlsx), which contains invented data, along with the [demo/images](demo/images) folder.

The review lists each part which would be created or updated:

- Parts are matched by IPN (or by name, if there is no IPN) and revision. If the match is not certain, you must choose what to do.
- For an existing part, only the description and the assembly flag are updated. A blank cell never clears a value.
- Each new company must be confirmed individually, replaced with an existing company, or left out. A company which was matched by name can also be replaced.
- If a category does not exist, or cannot contain parts, it must be corrected before those parts can be imported. A row with no category uses the category selected for new parts.
- By default, a new part with no category cannot be imported. Select a category for all new parts, or for each part. This can be turned off with the *Category Required* setting. Existing parts are not affected.

Rows can be edited, skipped or removed. The workbook itself is not changed, and the review is lost if you leave the page.

### Images

Drop images (or a folder of images) onto the review, as PNG, JPEG, GIF, WebP or BMP files. They are optional, and stay in the browser until the part is imported.

- If the workbook has an *Image* column, only the image with that name is used. Any folder in the name is ignored.
- Otherwise, the file name must be the same as the IPN, or the name of the part. Upper / lower case and the file extension are ignored. Characters which are not allowed in a file name, such as `/`, can be replaced by `_` or `-`.
- If more than one image matches a part, or an image matches more than one part, select the image to use.
- An image can be selected for any part which does not have one. An existing image is never replaced, and the image of a locked part is not changed.

Each image is uploaded after its part is saved. If this fails, the part is still imported, and the image can be sent again. Images which are embedded in the workbook are not read.

### Import

Press **Continue** to list the parts which are ready, then select which of them to import. Nothing is saved until you press **Import selected parts**. Parts which are not selected, or which have errors or open questions, stay in the review.

Each part is saved separately, along with its manufacturer and supplier parts. If anything fails, nothing is saved for that part and the others continue. If a record was changed by somebody else after the review, the part has to be checked again. Importing the same workbook again does not create duplicates.

Keep the page open until the import has finished.

## Development

Run `./run_tests.sh` inside the InvenTree devcontainer. Only use invented data in the tests.
