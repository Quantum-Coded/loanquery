"""Export the YAML data dictionary to a formatted Excel workbook (one sheet per section).
Run: python -m dictionary.export_excel   -> dictionary/data_dictionary.xlsx
"""
from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from dictionary.loader import join_edges, load_dictionary

OUT = Path(__file__).resolve().parent / "data_dictionary.xlsx"
HEAD = PatternFill("solid", fgColor="1F4E78")


def _sheet(wb, title, header, rows, widths):
    ws = wb.create_sheet(title)
    ws.append(header)
    for r in rows:
        ws.append(r)
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = HEAD
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    return ws


def export(path: Path = OUT) -> Path:
    d = load_dictionary()
    wb = Workbook()
    about = wb.active
    about.title = "About"
    for k, v in d["dataset"].items():
        about.append([k, v])
    about.column_dimensions["A"].width = 18
    about.column_dimensions["B"].width = 90
    about["A1"].font = Font(bold=True)
    _sheet(wb, "Tables", ["table", "description", "primary_key", "n_columns"],
           [[t, s["description"], s["primary_key"], len(s["columns"])] for t, s in d["tables"].items()], [22, 70, 18, 12])
    cols = []
    for t, s in d["tables"].items():
        fks = {fk["column"]: fk["references"] for fk in s.get("foreign_keys", [])}
        for c in s["columns"]:
            cols.append([t, c["name"], c["type"], c["description"], "PK" if c["name"] == s["primary_key"] else "",
                         fks.get(c["name"], ""), "YES" if c["pii"] else "no"])
    ws = _sheet(wb, "Columns", ["table", "column", "type", "description", "pk", "fk_references", "pii"], cols,
                [20, 26, 10, 70, 6, 28, 6])
    red = Font(bold=True, color="C00000")
    for row in ws.iter_rows(min_row=2):
        if row[6].value == "YES":
            row[6].font = red
    _sheet(wb, "Joins", ["from_table", "to_table", "on"], [list(e) for e in join_edges()], [20, 20, 60])
    _sheet(wb, "Business Terms", ["term", "synonyms", "maps_to", "definition"],
           [[b["term"], ", ".join(b.get("synonyms", [])), ", ".join(b["maps_to"]), b["definition"]] for b in d["business_terms"]],
           [16, 45, 55, 60])
    wb.save(path)
    return path


if __name__ == "__main__":
    print("written", export())
