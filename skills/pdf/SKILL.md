---
name: pdf
description: Create, inspect, and rotate PDF files. Use for PDF page geometry, document generation, scan and text-extraction triage, and verification before delivery or upload.
license: MIT
compatibility: The bundled helper uses uv and Python 3.10 or newer. First run may need network access to fetch Python or packages.
---

# PDF documents

## Choose the workflow

1. Stage an authorized local copy. Establish the intended page count, order, and orientation. Identify whether the PDF is a scan, has a text layer, or depends on features such as signatures or interactive forms before choosing a method.
2. For new PDFs, use ReportLab. Select page size and margins explicitly, handle text wrapping and page breaks, and use a font with the required glyphs. Use a layout tool such as ReportLab Platypus when text needs to flow across pages instead of placing every line with a canvas.
3. For page edits, write a distinct PDF. The bundled rotate operation changes one page's visual rotation without rasterizing it. It is for ordinary static PDFs, not for preserving digital signatures or modifying page content. A rewrite can invalidate signatures. Do not treat a rewrite, crop, or drawn box as sanitization or redaction.
4. Reopen the output. Check page count, order, and rotation against the original and visually review affected pages in a trusted viewer. For created PDFs, also check wrapping, margins, glyphs, and page breaks. JSON inspection tests structure, not appearance or PDF/A compliance.

## Local helper

Run from this skill directory, or substitute an absolute path to [the script](scripts/pdf_tools.py). Use a private scratch directory for document files. No global Python packages are needed.

```sh
uv run --script scripts/pdf_tools.py sample ./fixture.pdf
uv run --script scripts/pdf_tools.py inspect ./fixture.pdf
uv run --script scripts/pdf_tools.py rotate ./fixture.pdf ./rotated.pdf 2 90
uv run --script scripts/pdf_tools.py inspect ./rotated.pdf
```

- `sample OUTPUT` creates a synthetic two-page, text-based PDF with different page labels.
- `inspect INPUT` emits one JSON object to stdout, with `page_count` and an ordered `pages` array. Each page has a one-based `page` number, `rotation` in degrees, `media_box` and `crop_box` as `[left, bottom, right, top]`, and `user_unit` (one user-space unit is `user_unit / 72` inches). The boxes describe page geometry before the display rotation. The command does not extract document text.
- `rotate INPUT OUTPUT PAGE DEGREES` rotates one page clockwise relative to its current orientation. `PAGE` is one-based; `DEGREES` is `90`, `180`, or `270`. The helper does not overwrite an existing output and refuses encrypted PDFs, as well as rotation of PDFs with an AcroForm or document permissions entry.

## Limits and optional tools

- Only use the helper for trusted PDFs of manageable size. It is not a security scanner, validator, repair tool, PDF/A converter, or password handler. Interactive forms, signed documents, and jobs that require archival compliance need dedicated workflows.
- For text extraction, pypdf can read a text layer but cannot OCR a scanned image. Reading order and table structure are not guaranteed. When needed, use an approved local OCR tool (such as OCRmyPDF with Tesseract) and spot-check the text against the page images. Poppler's `pdftoppm` is an optional renderer for visual comparison. These tools are not required for the bundled commands.
- See [pypdf page rotation](https://pypdf.readthedocs.io/en/stable/user/cropping-and-transforming.html), [pypdf text extraction](https://pypdf.readthedocs.io/en/stable/user/extract-text.html), and the [ReportLab user guide](https://docs.reportlab.com/reportlab/userguide/ch2_graphics/).

## Google Drive handoff

Use the Google Drive skill or an authorized connector to download the source PDF and upload a verified result. For a native Google document, create a PDF export only when a snapshot is wanted; changing the PDF does not change the source. Upload a new PDF by default. If the user requests replacement, verify the file ID, account, and current version first, and do not change sharing permissions unless requested. Return the verified local path or resulting Drive link as appropriate.
