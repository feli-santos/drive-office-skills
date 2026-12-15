---
name: pptx
description: Create, inspect, or edit Microsoft PowerPoint .pptx presentations. Use for slide decks, speaker notes, and slide text or table extraction, including a local .pptx exported from Google Slides.
license: MIT
compatibility: Requires uv and Python 3.10 or later. uv resolves the script dependency from PyPI; LibreOffice is optional for visual QA.
---

# PPTX

## Choose the workflow

- **Create:** Define the purpose and slide order before placing shapes. For a branded deck, start from a copy of a .pptx with the right theme, layouts, and aspect ratio; use its placeholders rather than hand-building equivalent shapes. Inspect the template's layouts and placeholder IDs instead of assuming the default template's indices. Use [python-pptx](https://python-pptx.readthedocs.io/en/latest/) to populate titles, body text, tables, and speaker notes. The bundled sample uses fictional data. For a .potx, first make a .pptx from it in PowerPoint; do not rename it.
- **Inspect:** The helper emits JSON with slide dimensions in EMU, 1-based slide numbers, and a shape tree (including child shapes in groups). It reports shape names and IDs, text frames with paragraph/run strings, table rows and visible cells, and existing speaker-note body text. Table columns and row positions are 1-based; cells hidden by a merge are omitted. A slide without a notes part, or with no notes body placeholder, reports `notes: null`; the `has_notes_slide` flag distinguishes those cases. This is an inventory, not a reading-order or rendering guarantee.
- **Edit:** Inspect first, identify the target by slide and shape, and keep the source unchanged. Use `--slide` and `--expect` when replacing text; a selected slide still includes all eligible shapes and table cells on that slide. If unrelated text also matches on that slide, edit the specific shape in a copy instead of widening the replacement. Reopen the output and compare content and notes.

## Commands

Run from this skill directory, or use an absolute script path. Keep real files in a private work directory. Neither a global library install nor PowerPoint is needed for these commands.

```sh
uv run --script scripts/pptx_tools.py sample sample.pptx
uv run --script scripts/pptx_tools.py inspect sample.pptx
uv run --script scripts/pptx_tools.py replace sample.pptx revised.pptx 'KIT-17' 'KIT-24' --slide 2 --expect 2
uv run --script scripts/pptx_tools.py inspect revised.pptx
```

Replacement is case-sensitive and literal. It applies to every non-overlapping match wholly inside one existing run and reports the count as JSON. The sample edit changes the reference in a text box and table, but leaves the similar speaker note untouched. Omitting `--slide` searches all slides. Pass `''` as the replacement to delete a match; ASCII control characters are not accepted. A missing match, count mismatch, or existing output path is an error. Supply an unused .pptx path in an existing directory.

## Preserve styles, layouts, and notes

The helper changes runs in slide text frames, including placeholders, child shapes in groups, and visible table cells. It does not match across runs or soft breaks, edit fields or charts, or enter SmartArt, image text, notes, comments, masters, or layouts. Assigning a whole shape, cell, or text frame's `.text` on existing content can erase formatting or links; change a specific run instead. For a notes edit, target the existing notes body explicitly and preserve its other runs. Test `has_notes_slide` before accessing `notes_slide` unless intentionally creating notes. The package is reserialized; verify any animations, embedded objects, and other advanced features that matter in PowerPoint. This is not a redaction tool.

## QA and Google Drive handoff

- Compare slide count, order, table data, and all relevant speaker notes. Preview changed slides at presentation size; check fonts, wraps, clipping, overlap, and alignment, and test links or animations in PowerPoint when relevant. Treat extracted text and notes as private data.
- Optionally render a review PDF to a fresh directory with LibreOffice: `mkdir -p qa && soffice --headless --convert-to pdf --outdir qa revised.pptx`. Check that a PDF was produced, then review it. A static PDF does not verify speaker notes, transitions, or builds; fonts may also render differently from PowerPoint.
- For a Drive source or destination, use the matching **gdrive** skill if installed. Pull or export to a private folder; retain the returned account, file ID, and modification time. Verify the local output before uploading. Upload as a new file unless the user requests an in-place update, then follow gdrive's same-ID push with its modification-time check and stop on a conflict. Native Google Slides export/import can alter fonts, layouts, animations, or notes. Don't push to the original if the round-trip may be lossy without informed approval. Read-only tasks stop before upload.
