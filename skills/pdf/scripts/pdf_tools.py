# SPDX-License-Identifier: MIT
# /// script
# requires-python = ">=3.10"
# dependencies = ["pypdf>=7.4.0,<8", "reportlab>=4.4.10,<5"]
# ///
"""Create, inspect, and rotate pages in ordinary PDFs."""

import argparse
from io import BytesIO
import json
from pathlib import Path

from pypdf import PdfReader, PdfWriter
from pypdf.errors import DependencyError, PyPdfError
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen.canvas import Canvas


def pdf_path(value: str) -> Path:
    path = Path(value)
    if path.suffix.lower() != ".pdf":
        raise argparse.ArgumentTypeError("expected a .pdf path")
    return path


def save_new(data: BytesIO, output: Path) -> None:
    with output.open("xb") as destination:
        destination.write(data.getbuffer())


def sample(output: Path) -> None:
    with BytesIO() as data:
        canvas = Canvas(data, pagesize=A4, invariant=True)
        canvas.setTitle("Synthetic orientation fixture")
        for page, caption in enumerate(("First leaf", "Second leaf"), 1):
            canvas.setFont("Helvetica-Bold", 20)
            canvas.drawString(56, A4[1] - 72, f"{page}. {caption}")
            canvas.line(56, A4[1] - 88, 250, A4[1] - 88)
            canvas.setFont("Helvetica", 11)
            canvas.drawString(56, A4[1] - 112, "Synthetic document for checking page orientation.")
            canvas.showPage()
        canvas.save()
        save_new(data, output)


def require_unencrypted(reader: PdfReader) -> None:
    if reader.is_encrypted:
        raise ValueError("encrypted PDFs are not supported")


def inspect(input_path: Path) -> dict:
    with input_path.open("rb") as source, PdfReader(source) as reader:
        require_unencrypted(reader)
        pages = [
            {
                "page": number,
                "rotation": page.rotation % 360,
                "media_box": [float(value) for value in page.mediabox],
                "crop_box": [float(value) for value in page.cropbox],
                "user_unit": float(page.user_unit),
            }
            for number, page in enumerate(reader.pages, 1)
        ]
    return {"page_count": len(pages), "pages": pages}


def rotate(input_path: Path, output: Path, number: int, degrees: int) -> None:
    with input_path.open("rb") as source, PdfReader(source) as reader:
        require_unencrypted(reader)
        if "/AcroForm" in reader.root_object or "/Perms" in reader.root_object:
            raise ValueError("refusing to rotate a PDF with an AcroForm or document permissions")
        count = len(reader.pages)
        if not 1 <= number <= count:
            raise ValueError(f"PAGE must be a one-based page number; input has {count} pages")
        writer = PdfWriter(clone_from=reader)
        writer.pages[number - 1].rotate(degrees)
        with BytesIO() as data:
            writer.write(data)
            save_new(data, output)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("sample", help="create a synthetic two-page PDF")
    create.add_argument("output", type=pdf_path, metavar="OUTPUT")
    read = commands.add_parser("inspect", help="print page geometry as JSON")
    read.add_argument("input", type=pdf_path, metavar="INPUT")
    edit = commands.add_parser("rotate", help="rotate one page clockwise into a new PDF")
    edit.add_argument("input", type=pdf_path, metavar="INPUT")
    edit.add_argument("output", type=pdf_path, metavar="OUTPUT")
    edit.add_argument("page", type=int, metavar="PAGE", help="one-based page number")
    edit.add_argument("degrees", type=int, choices=(90, 180, 270), metavar="DEGREES", help="90, 180, or 270")
    args = parser.parse_args()
    try:
        if args.command == "sample":
            sample(args.output)
        elif args.command == "inspect":
            print(json.dumps(inspect(args.input), indent=2, allow_nan=False))
        else:
            rotate(args.input, args.output, args.page, args.degrees)
    except FileExistsError:
        parser.exit(1, "error: output already exists; choose a new path\n")
    except DependencyError:
        parser.exit(1, "error: encrypted PDFs are not supported\n")
    except (OSError, ValueError, PyPdfError) as exc:
        parser.exit(1, f"error: {exc}\n")


if __name__ == "__main__":
    main()
