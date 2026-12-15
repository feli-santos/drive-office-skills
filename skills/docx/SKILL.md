---
name: docx
description: Create, inspect, or edit Microsoft Word .docx files. Use for Word documents, styled reports, and table or text extraction, including a local .docx exported from Google Docs.
license: MIT
compatibility: Requires uv and Python 3.10 or later. uv resolves the script dependency from PyPI; LibreOffice is optional for visual QA.
---

# DOCX

## Choose the workflow

- **Create:** Start with a blank document or a copy of an approved, unlocked .docx starter. Use named paragraph and character styles for headings, lists, and emphasis. Set margins and section breaks deliberately, and use real tables for tabular data. The bundled sample has only fictional data; adapt the sample code or use [python-docx](https://python-docx.readthedocs.io/en/latest/) for the actual deliverable. For a .dotx, first make a .docx from the template in Word; do not rename it.
- **Inspect:** Read the file locally. The helper emits an ordered JSON `body` of top-level paragraphs and tables, with paragraph style names, text, and direct-run strings. Body tables include nested tables; merged cells are listed once at their first grid position. Row positions and reported columns are 1-based. This is a content inventory, not a page layout or a complete export. Hyperlink labels may appear in paragraph text without a corresponding direct run.
- **Edit:** Keep the source. Compare paragraph text and run strings, then edit only the requested content. Use `--block` (the 1-based position in `body`) and `--expect` to constrain replacements. A table block includes the entire table and its nested cells. Reopen and inspect the new file before delivering it.

## Commands

Run from this skill directory; use an absolute script path when running elsewhere. Keep real files in a private work directory. Neither a global library install nor Word is needed for these commands.

```sh
uv run --script scripts/docx_tools.py sample sample.docx
uv run --script scripts/docx_tools.py inspect sample.docx
uv run --script scripts/docx_tools.py replace sample.docx revised.docx 'KIT-17' 'KIT-24' --block 2 --expect 1
uv run --script scripts/docx_tools.py inspect revised.docx
```

Replacement is case-sensitive and literal. It applies to every non-overlapping match wholly inside one eligible run in the chosen scope, and reports the count as JSON. The sample edit changes the bold body reference but leaves the same text in the table. Omit `--block` to search the whole body. Pass `''` as the replacement to delete a match; ASCII control characters are not accepted. A missing match, count mismatch, or existing output path is an error. Supply an unused .docx path in an existing directory.

## Preserve formatting and other content

The helper changes only direct body runs (including body table cells) that contain plain text and optional run properties. It skips runs with inline objects, tabs or breaks, and field runs and results; it does not enter hyperlinks, tracked changes, content controls, text boxes, headers/footers, comments, footnotes, or endnotes. It cannot match across runs, which may split a word invisibly. If a target is outside scope or spans runs, use Word or a purpose-built edit on a separate copy. Do not assign to `paragraph.text` or `cell.text` in a styled document to work around a split run; this rebuilds content and can discard formatting or other elements. The file is reserialized: no guarantee of lossless round-tripping for every Word feature. The helper is not a redaction tool.

## QA and Google Drive handoff

- Compare before/after content and expected match counts. For layout QA, open both files in Word when available and check changed pages and their neighbors for reflow, table clipping, and section or page breaks. Check that styles, headers/footers, comments, footnotes, and endnotes that matter are still present. Inspect output may contain confidential text; don't share the JSON by default.
- Optionally render a review PDF to a fresh directory with LibreOffice: `mkdir -p qa && soffice --headless --convert-to pdf --outdir qa revised.docx`. Check that it actually produced a PDF, then review the pages. Font substitution and pagination may differ from Word; this is not a fidelity guarantee or a replacement for native review.
- For a Drive source or destination, use the matching **gdrive** skill if installed. Pull or export to a private folder; retain the returned account, file ID, and modification time. Validate the local output first. Upload as a new file unless the user requests an in-place update; for that, follow gdrive's same-ID push with its modification-time check and stop on a conflict. Native Google Docs export/import can change suggestions, comments, and layout; do not push a lossy round-trip to the original without informed approval. Read-only tasks stop before upload.
