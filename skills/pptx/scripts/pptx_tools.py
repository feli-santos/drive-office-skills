# /// script
# requires-python = ">=3.10"
# dependencies = ["python-pptx==1.0.2"]
# ///
# SPDX-License-Identifier: MIT

"""Inspect PPTX slides, create a sample, or replace text in slide runs."""

import argparse
from io import BytesIO
import json
from pathlib import Path
from zipfile import BadZipFile

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.exc import PackageNotFoundError
from pptx.util import Inches


def table_rows(table):
    for row in table.rows:
        yield [(column, cell) for column, cell in enumerate(row.cells, 1) if not cell.is_spanned]


def describe_frame(frame):
    return {"text": frame.text, "paragraphs": [[run.text for run in p.runs] for p in frame.paragraphs]}


def describe_shapes(shapes):
    for shape in shapes:
        kind = shape.shape_type
        item = {"id": shape.shape_id, "name": shape.name, "type": kind.name if kind is not None else None}
        if kind == MSO_SHAPE_TYPE.GROUP:
            item["shapes"] = list(describe_shapes(shape.shapes))
        if shape.has_text_frame:
            item["text_frame"] = describe_frame(shape.text_frame)
        if shape.has_table:
            item["rows"] = [
                [{"column": column, **describe_frame(cell.text_frame)} for column, cell in row]
                for row in table_rows(shape.table)
            ]
        yield item


def slide_frames(shapes):
    for shape in shapes:
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from slide_frames(shape.shapes)
        if shape.has_text_frame:
            yield shape.text_frame
        if shape.has_table:
            for row in table_rows(shape.table):
                for _, cell in row:
                    yield cell.text_frame


def inspect(presentation):
    slides = []
    for index, slide in enumerate(presentation.slides, 1):
        # Accessing notes_slide without this guard would create a notes part.
        notes = slide.notes_slide.notes_text_frame if slide.has_notes_slide else None
        slides.append({"number": index, "has_notes_slide": slide.has_notes_slide,
                       "notes": describe_frame(notes) if notes is not None else None,
                       "shapes": list(describe_shapes(slide.shapes))})
    return {"size_emu": {"width": presentation.slide_width, "height": presentation.slide_height},
            "slides": slides}


def replace(slides, old, new):
    count = 0
    for slide in slides:
        for frame in slide_frames(slide.shapes):
            for paragraph in frame.paragraphs:
                for run in paragraph.runs:
                    text = run.text
                    if old in text:
                        count += text.count(old)
                        run.text = text.replace(old, new)
    return count


def sample():
    presentation = Presentation()
    cover = presentation.slides.add_slide(presentation.slide_layouts[0])
    cover.shapes.title.text = "Field kit practice"
    cover.placeholders[1].text = "Synthetic inventory exercise"
    cover.notes_slide.notes_text_frame.text = "Presenter cue: KIT-17 is the practice reference."

    slide = presentation.slides.add_slide(presentation.slide_layouts[5])
    slide.shapes.title.text = "Inventory check"
    box = slide.shapes.add_textbox(Inches(1), Inches(2), Inches(8), Inches(0.5))
    line = box.text_frame.paragraphs[0]
    line.add_run().text = "Catalog reference: "
    marker = line.add_run()
    marker.text = "KIT-17"
    marker.font.bold = True
    table = slide.shapes.add_table(2, 2, Inches(1), Inches(3), Inches(8), Inches(1.15)).table
    for row, entries in enumerate((("Item", "Status"), ("KIT-17", "Ready for practice"))):
        for column, text in enumerate(entries):
            table.cell(row, column).text = text
    return presentation


def pptx_path(value):
    path = Path(value)
    if path.suffix.lower() != ".pptx":
        raise argparse.ArgumentTypeError("expected a .pptx path")
    return path


def write_new(presentation, output):
    data = BytesIO()
    presentation.save(data)
    with output.open("xb") as stream:
        stream.write(data.getbuffer())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("sample", help="write a synthetic slide deck").add_argument("output", type=pptx_path)
    commands.add_parser("inspect", help="report slide text and speaker notes as JSON").add_argument("input", type=pptx_path)
    edit = commands.add_parser("replace", help="replace literal text in slide runs, not notes")
    edit.add_argument("input", type=pptx_path)
    edit.add_argument("output", type=pptx_path)
    edit.add_argument("old")
    edit.add_argument("new")
    edit.add_argument("--slide", type=int, help="limit to one slide (1-based)")
    edit.add_argument("--expect", type=int, help="require exactly this many replacements")
    args = parser.parse_args()

    try:
        if args.command == "sample":
            write_new(sample(), args.output)
            return
        if not args.input.is_file():
            parser.error("input must be an existing .pptx file")
        presentation = Presentation(args.input)
        if args.command == "inspect":
            print(json.dumps(inspect(presentation), indent=2))
            return
        if not args.old or args.old == args.new:
            parser.error("old must be nonempty and different from new")
        if any(ord(c) < 32 or ord(c) == 127 for c in args.old + args.new):
            parser.error("old and new must not contain ASCII control characters")
        if args.expect is not None and args.expect < 1:
            parser.error("--expect must be positive")
        slides = presentation.slides
        if args.slide is not None:
            if not 1 <= args.slide <= len(slides):
                parser.error(f"--slide must be between 1 and {len(slides)}")
            slides = [slides[args.slide - 1]]
        count = replace(slides, args.old, args.new)
        if not count or (args.expect is not None and count != args.expect):
            parser.error(f"found {count} eligible matches; expected {args.expect or 'at least 1'}; no output written")
        write_new(presentation, args.output)
        print(json.dumps({"replacements": count}))
    except (OSError, BadZipFile, PackageNotFoundError, KeyError, ValueError, SyntaxError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
