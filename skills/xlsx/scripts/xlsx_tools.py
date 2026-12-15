# SPDX-License-Identifier: MIT
# /// script
# requires-python = ">=3.10"
# dependencies = ["openpyxl>=3.1.5,<3.2", "defusedxml>=0.7.1,<1"]
# ///
"""Create, inspect, and make one literal edit to an ordinary XLSX workbook."""

import argparse
from datetime import date, time, timedelta
from io import BytesIO
import json
import math
from pathlib import Path
import re
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from defusedxml.common import DefusedXmlException
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font
from openpyxl.utils.cell import coordinate_to_tuple
from openpyxl.utils.exceptions import IllegalCharacterError, InvalidFileException
from openpyxl.worksheet.cell_range import CellRange
from openpyxl.worksheet.formula import ArrayFormula, DataTableFormula
from openpyxl.worksheet.worksheet import Worksheet


def xlsx_path(value: str) -> Path:
    path = Path(value)
    if path.suffix.lower() != ".xlsx":
        raise argparse.ArgumentTypeError("expected an .xlsx path")
    return path


def save_new(workbook: Workbook, output: Path) -> None:
    # Serialize before creating the destination. Exclusive mode also rejects aliases
    # of the input, including existing symlinks and hard links.
    with BytesIO() as data:
        workbook.save(data)
        with output.open("xb") as destination:
            destination.write(data.getbuffer())


def sample(output: Path) -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Inventory"
    sheet.append(["Item", "Quantity", "Unit cost", "Stock value"])
    for row, (item, quantity, cost) in enumerate(
        [("Paper flags", 8, 1.25), ("Binder tabs", 6, 2.50), ("Index cards", 4, 3.75)], 2
    ):
        sheet.append([item, quantity, cost, f"=B{row}*C{row}"])
        sheet[f"C{row}"].number_format = "0.00"
        sheet[f"D{row}"].number_format = "0.00"
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    for column, width in zip("ABCD", (20, 12, 12, 14), strict=True):
        sheet.column_dimensions[column].width = width
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    save_new(workbook, output)


def preview_value(value):
    if isinstance(value, (date, time)):
        return value.isoformat()
    if isinstance(value, timedelta):
        return str(value)
    if isinstance(value, ArrayFormula):
        return {"array_formula": value.text, "range": value.ref}
    if isinstance(value, DataTableFormula):
        return {"data_table_range": value.ref}
    return value


def inspect(input_path: Path, rows: int, data_only: bool) -> dict:
    with input_path.open("rb") as source:
        workbook = load_workbook(source, read_only=True, data_only=data_only, keep_links=False)
        try:
            sheets = []
            for sheet in workbook.worksheets:
                max_row = min(rows, sheet.max_row) if sheet.max_row is not None else rows
                max_col = min(8, sheet.max_column) if sheet.max_column is not None else 8
                preview = []
                if max_row and max_col:
                    preview = [
                        [preview_value(value) for value in row]
                        for row in sheet.iter_rows(
                            min_row=1, max_row=max_row, min_col=1, max_col=max_col,
                            values_only=True,
                        )
                    ]
                sheets.append({
                    "name": sheet.title,
                    "state": sheet.sheet_state,
                    "max_row": sheet.max_row,
                    "max_column": sheet.max_column,
                    "preview": preview,
                })
            return {"data_only": data_only, "sheets": sheets}
        finally:
            workbook.close()


def literal(raw: str):
    try:
        value = json.loads(raw)
    except (ValueError, RecursionError):
        raise ValueError("VALUE_JSON must be a JSON scalar") from None
    if isinstance(value, (list, dict)) or (isinstance(value, float) and not math.isfinite(value)):
        raise ValueError("VALUE_JSON must be null, a boolean, a finite number, or a string")
    if isinstance(value, int) and abs(value) >= 10**15:
        raise ValueError("integers over 15 digits should be supplied as JSON strings")
    if isinstance(value, str):
        if not value:
            raise ValueError("use JSON null to clear a cell; empty text does not round-trip")
        try:
            units = len(value.encode("utf-16-le")) // 2
        except UnicodeEncodeError:
            raise ValueError("text contains invalid Unicode") from None
        if units > 32767:
            raise ValueError("text exceeds the Excel cell size limit")
        if "\ufffe" in value or "\uffff" in value:
            raise ValueError("text contains characters that cannot be stored in XLSX")
    return value


def set_cell(input_path: Path, output: Path, sheet_name: str, address: str, raw_value: str) -> None:
    if not re.fullmatch(r"[A-Za-z]{1,3}[1-9][0-9]{0,6}", address):
        raise ValueError("CELL must be a single A1 address")
    address = address.upper()
    row, column = coordinate_to_tuple(address)
    if row > 1_048_576 or column > 16_384:
        raise ValueError("CELL is outside the XLSX grid")
    value = literal(raw_value)
    with input_path.open("rb") as source:
        workbook = load_workbook(source, data_only=False, keep_links=True, rich_text=True)
    try:
        if workbook.template:
            raise ValueError("workbook templates are not supported")
        if sheet_name not in workbook.sheetnames or not isinstance(workbook[sheet_name], Worksheet):
            raise ValueError("SHEET must name an existing worksheet")
        sheet = workbook[sheet_name]
        if sheet.protection.sheet:
            raise ValueError("refusing to edit a protected worksheet")
        if address in sheet.merged_cells:
            raise ValueError("refusing to edit a merged range")
        cell = sheet[address]
        # Like Worksheet.array_formulae, scan instantiated cells rather than a potentially huge rectangular grid.
        data_tables = (c.value.ref for c in sheet._cells.values() if isinstance(c.value, DataTableFormula))
        if cell.data_type == "f" or any(
            address in CellRange(ref) for ref in (*sheet.array_formulae.values(), *data_tables)
        ):
            raise ValueError("refusing to replace a formula or edit an array-formula or data-table range")
        try:
            cell.value = value
        except IllegalCharacterError:
            raise ValueError("text contains characters that cannot be stored in XLSX") from None
        if isinstance(value, str):
            cell.data_type = "s"  # Keep leading '=' or Excel error tokens as text.
        save_new(workbook, output)
    finally:
        workbook.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("sample", help="create a synthetic workbook")
    create.add_argument("output", type=xlsx_path, metavar="OUTPUT")
    read = commands.add_parser("inspect", help="print a bounded worksheet preview as JSON")
    read.add_argument("input", type=xlsx_path, metavar="INPUT")
    read.add_argument("--rows", type=int, default=5, metavar="N", help="0 to 50 rows per sheet")
    read.add_argument("--data-only", action="store_true", help="read cached formula results")
    edit = commands.add_parser("set-cell", help="edit one literal cell into a new XLSX")
    edit.add_argument("input", type=xlsx_path, metavar="INPUT")
    edit.add_argument("output", type=xlsx_path, metavar="OUTPUT")
    edit.add_argument("sheet", metavar="SHEET")
    edit.add_argument("cell", metavar="CELL")
    edit.add_argument("value", metavar="VALUE_JSON")
    args = parser.parse_args()
    try:
        if args.command == "sample":
            sample(args.output)
        elif args.command == "inspect":
            if not 0 <= args.rows <= 50:
                raise ValueError("--rows must be between 0 and 50")
            print(json.dumps(inspect(args.input, args.rows, args.data_only), indent=2, allow_nan=False))
        else:
            set_cell(args.input, args.output, args.sheet, args.cell, args.value)
    except FileExistsError:
        parser.exit(1, "error: output already exists; choose a new path\n")
    except (OSError, ValueError, KeyError, InvalidFileException, BadZipFile, ParseError, DefusedXmlException) as exc:
        parser.exit(1, f"error: {exc}\n")


if __name__ == "__main__":
    main()
