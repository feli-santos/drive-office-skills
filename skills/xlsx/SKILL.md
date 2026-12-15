---
name: xlsx
description: Create, inspect, and make small edits to Excel .xlsx workbooks. Use for worksheet data, formulas, formatting, and local verification before returning or uploading a workbook.
license: MIT
compatibility: The bundled helper uses uv and Python 3.10 or newer. First run may need network access to fetch Python or packages.
---

# XLSX workbooks

## Choose the workflow

1. Work on a local copy. Check the format and identify the worksheet, cell addresses, and expected types before editing. Inspect the smallest region needed; previews may contain private values or formulas.
2. For a new workbook, use openpyxl to write typed values (numbers and dates, not preformatted strings), set number formats separately, and use stable headers. Store identifiers whose leading zeros or full digits matter as text. Set text explicitly for untrusted strings so a leading `=` is not interpreted as a formula.
3. For an edit, open with `data_only=False` and save a distinct `.xlsx`. Use `data_only=True` only in a separate read-only pass to see cached results. openpyxl does not calculate formulas, and saving can clear cached results. Never save a workbook loaded with `data_only=True` to make an edit.
4. Reopen the output independently. Check worksheet names, the intended cells and their types, and representative unchanged formulas and formats. If calculated results matter, recalculate and save a copy in Excel or another suitable spreadsheet engine, then check the results. For presentation-sensitive work, also review the layout in a spreadsheet viewer.

## Local helper

Run from this skill directory, or substitute an absolute path to [the script](scripts/xlsx_tools.py). Paths below are examples; use a private scratch directory for the inputs and outputs. No global Python packages are needed.

```sh
uv run --script scripts/xlsx_tools.py sample ./fixture.xlsx
uv run --script scripts/xlsx_tools.py inspect ./fixture.xlsx
uv run --script scripts/xlsx_tools.py set-cell ./fixture.xlsx ./edited.xlsx Inventory B2 12
uv run --script scripts/xlsx_tools.py inspect ./edited.xlsx
uv run --script scripts/xlsx_tools.py inspect ./edited.xlsx --data-only --rows 3
```

- `sample OUTPUT` creates a synthetic inventory with quantity, unit cost, and stock value columns.
- `inspect INPUT [--rows N] [--data-only]` emits one JSON object to stdout. `data_only` indicates whether caches were requested. Each worksheet in `sheets` has `name`, `state`, `max_row`, `max_column`, and `preview`. The preview shows up to eight columns and five rows by default. Use `--rows 0` for dimensions only (valid range: 0–50). Reported dimensions are producer-supplied and may not describe the actual populated area. Dates and times use ISO strings; durations use Python's duration string. The preview is not a complete export.
- `set-cell INPUT OUTPUT SHEET CELL VALUE_JSON` sets one literal in an existing worksheet. Specify one A1 address and one JSON scalar: for example, `12`, `true`, `null` (clear the cell), or `'"=literal text"'` in a POSIX shell. Use `null` instead of empty text and use strings for integers longer than 15 digits. Strings are not evaluated as formulas. The command refuses formula cells, array-formula ranges, merged ranges, and protected worksheets. The helper does not overwrite an existing output.

## Limits and optional tools

- This helper handles ordinary, unencrypted `.xlsx` files. Use a format-specific workflow for legacy Excel files, macro-enabled workbooks, templates, or CSV/TSV. A CSV export cannot preserve workbook sheets, formulas, and formatting together.
- An openpyxl save rewrites the workbook. Do not assume that shapes, advanced Excel features, embedded objects, or signatures survive. Use a native workflow when those must be preserved. For separate image work, openpyxl may need Pillow; the bundled helper does not depend on it. Use trusted files of manageable size; read-only mode is not a sandbox.
- See the [openpyxl tutorial](https://openpyxl.readthedocs.io/en/stable/tutorial.html) and [read-only mode notes](https://openpyxl.readthedocs.io/en/stable/optimized.html).

## Google Drive handoff

Use the Google Drive skill or an authorized connector only for transfer. For an existing XLSX binary, download the original without converting it to Sheets. For a native Google Sheet, export an XLSX snapshot only if a separate workbook deliverable is wanted; editing that snapshot does not update the Sheet. Keep the source untouched while verifying the local output. Upload a new file by default; replace an existing XLSX version only when requested, after checking the target ID, account, and whether the source changed. Return the verified local path or the resulting Drive link as appropriate.
