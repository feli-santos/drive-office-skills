# /// script
# requires-python = ">=3.10"
# dependencies = ["python-docx==1.2.0"]
# ///
# SPDX-License-Identifier: MIT

"""Inspect DOCX body content, create a sample, or replace plain-run text."""

import argparse
from io import BytesIO
import json
from pathlib import Path
from zipfile import BadZipFile

from docx import Document
from docx.opc.exceptions import PackageNotFoundError
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph


def table_rows(table):
    """Yield one entry per visible cell, keeping its first grid coordinate."""
    seen = set()
    for row in table.rows:
        cells = []
        for column, cell in enumerate(row.cells, row.grid_cols_before + 1):
            # python-docx can expose the same XML cell at several grid positions.
            if cell._tc not in seen:
                seen.add(cell._tc)
                cells.append((column, cell))
        yield cells


def describe(block):
    if isinstance(block, Paragraph):
        return {"type": "paragraph", "style": block.style.name, "text": block.text,
                "runs": [run.text for run in block.runs]}
    return {"type": "table", "rows": [
        [{"column": column, "blocks": [describe(b) for b in cell.iter_inner_content()]}
         for column, cell in row]
        for row in table_rows(block)
    ]}


def paragraphs(block):
    if isinstance(block, Paragraph):
        yield block
    elif isinstance(block, Table):
        for row in table_rows(block):
            for _, cell in row:
                for child in cell.iter_inner_content():
                    yield from paragraphs(child)


def field_runs(document):
    """Find runs inside complex fields, including fields crossing paragraphs."""
    run_tag, marker_tag = qn("w:r"), qn("w:fldChar")
    depth = 0
    for element in document.element.body.iter(run_tag, marker_tag):
        if element.tag == marker_tag:
            kind = element.get(qn("w:fldCharType"))
            if kind == "begin":
                depth += 1
            elif kind == "end":
                depth = max(0, depth - 1)
        elif depth:
            yield element


def replace(document, blocks, old, new):
    excluded = set(field_runs(document))
    plain_tags = {qn("w:rPr"), qn("w:t")}
    count = 0
    for block in blocks:
        for paragraph in paragraphs(block):
            for run in paragraph.runs:
                # Run.text retains run properties but discards other run children.
                if run._element in excluded or any(c.tag not in plain_tags for c in run._element):
                    continue
                text = run.text
                if old in text:
                    count += text.count(old)
                    run.text = text.replace(old, new)
    return count


def sample():
    document = Document()
    document.add_heading("Field kit checklist", 0)
    document.add_paragraph("Catalog reference: ").add_run("KIT-17").bold = True
    table = document.add_table(rows=2, cols=2, style="Table Grid")
    table.cell(0, 0).text = "Item"
    table.cell(0, 1).text = "Status"
    table.cell(1, 0).text = "KIT-17"
    table.cell(1, 1).text = "Ready for practice"
    return document


def docx_path(value):
    path = Path(value)
    if path.suffix.lower() != ".docx":
        raise argparse.ArgumentTypeError("expected a .docx path")
    return path


def write_new(document, output):
    # Serialize first, then exclusively create the output; never replace an existing path.
    data = BytesIO()
    document.save(data)
    with output.open("xb") as stream:
        stream.write(data.getbuffer())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("sample", help="write a synthetic document").add_argument("output", type=docx_path)
    commands.add_parser("inspect", help="report ordered body content as JSON").add_argument("input", type=docx_path)
    edit = commands.add_parser("replace", help="replace literal text in eligible body runs")
    edit.add_argument("input", type=docx_path)
    edit.add_argument("output", type=docx_path)
    edit.add_argument("old")
    edit.add_argument("new")
    edit.add_argument("--block", type=int, help="limit to one top-level body block (1-based)")
    edit.add_argument("--expect", type=int, help="require exactly this many replacements")
    args = parser.parse_args()

    try:
        if args.command == "sample":
            write_new(sample(), args.output)
            return
        if not args.input.is_file():
            parser.error("input must be an existing .docx file")
        document = Document(args.input)
        blocks = list(document.iter_inner_content())
        if args.command == "inspect":
            print(json.dumps({"sections": len(document.sections), "body": [describe(b) for b in blocks]}, indent=2))
            return
        if not args.old or args.old == args.new:
            parser.error("old must be nonempty and different from new")
        if any(ord(c) < 32 or ord(c) == 127 for c in args.old + args.new):
            parser.error("old and new must not contain ASCII control characters")
        if args.expect is not None and args.expect < 1:
            parser.error("--expect must be positive")
        if args.block is not None:
            if not 1 <= args.block <= len(blocks):
                parser.error(f"--block must be between 1 and {len(blocks)}")
            blocks = [blocks[args.block - 1]]
        count = replace(document, blocks, args.old, args.new)
        if not count or (args.expect is not None and count != args.expect):
            parser.error(f"found {count} eligible matches; expected {args.expect or 'at least 1'}; no output written")
        write_new(document, args.output)
        print(json.dumps({"replacements": count}))
    except (OSError, BadZipFile, PackageNotFoundError, KeyError, ValueError, SyntaxError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
