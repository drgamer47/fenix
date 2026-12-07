"""Excel files (.xlsx), saved in Documents\\Fenix. Existing files are never overwritten."""
import datetime
import os
import re
from pathlib import Path

from . import computer, events, shifts

# Formulas allowed in generated sheets: arithmetic and everyday functions. Anything that can reach outside the
# workbook (links, web requests, other files, DDE) is written as plain text instead of a formula.
SAFE_FUNCTIONS = {"SUM", "AVERAGE", "MIN", "MAX", "COUNT", "COUNTA", "COUNTIF", "COUNTIFS", "SUMIF", "SUMIFS", "IF",
                  "IFERROR", "AND", "OR", "NOT", "ROUND", "ROUNDUP", "ROUNDDOWN", "ABS", "TODAY", "DATE", "WEEKDAY",
                  "TEXT", "SUMPRODUCT", "VLOOKUP", "INDEX", "MATCH"}
MAX_ROWS, MAX_SHEETS = 5000, 12


def _folder() -> Path:
    documents = computer.known_folders().get("documents") or os.path.expanduser("~/Documents")
    folder = Path(documents) / "Fenix"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _new_path(name: str) -> Path:
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", re.sub(r"\.xlsx$", "", name.strip(), flags=re.I))
    stem = " ".join(stem.split()).strip(". ")[:80] or "Spreadsheet"
    path, n = _folder() / f"{stem}.xlsx", 2
    while path.exists():
        path, n = _folder() / f"{stem} ({n}).xlsx", n + 1
    return path


def _safe_formula(text: str, sheet_names: tuple = ()) -> bool:
    body = re.sub(r'"[^"]*"', '""', text[1:])  # words inside quoted text aren't functions
    for name in sheet_names:  # references to this workbook's own sheets are fine; any other "!" is not
        quoted = name.replace("'", "''")
        body = re.sub(rf"(?<![\w\]'|]){re.escape(f'{chr(39)}{quoted}{chr(39)}!')}", "", body, flags=re.I)
        body = re.sub(rf"(?<![\w.\]'|]){re.escape(name)}!", "", body, flags=re.I)
    if any(c in body for c in "|[]!'\\"):
        return False
    return all(f.upper() in SAFE_FUNCTIONS for f in re.findall(r"([A-Za-z_][A-Za-z0-9_.]*)\s*\(", body))


def _value(cell, sheet_names: tuple = ()):
    """Turn what Claude sends (mostly text) into numbers, dates and checked formulas."""
    if not isinstance(cell, str):
        return cell, None
    text = cell.strip()
    if text.startswith("="):
        return text, "formula" if _safe_formula(text, sheet_names) else "text"
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        try:
            return datetime.date.fromisoformat(text), "date"
        except ValueError:
            return cell, None
    money = re.fullmatch(r"(-)?\$([\d,]+(\.\d+)?)", text)
    if money:
        return float(money[2].replace(",", "")) * (-1 if money[1] else 1), "money"
    if re.fullmatch(r"-?(0|[1-9]\d{0,14})(\.\d+)?", text):  # leading zeros (codes, IDs) stay text
        return (float(text) if "." in text else int(text)), None
    return cell, None


def _fill(ws, rows: list, header: bool = True, sheet_names: tuple = ()) -> list:
    """Write the rows; returns the cells whose formulas weren't allowed."""
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    widths, blocked = {}, []
    for r, row in enumerate(rows[:MAX_ROWS], 1):
        for c, raw in enumerate(list(row)[:50], 1):
            value, kind = _value(raw, sheet_names)
            cell = ws.cell(r, c, value)
            if kind == "text":
                cell.data_type = "s"  # shown as written, never run
                blocked.append(f"{ws.title}!{cell.coordinate}")
            elif kind == "date":
                cell.number_format = "mmm d, yyyy"
            elif kind == "money":
                cell.number_format = '"$"#,##0.00'
            widths[c] = max(widths.get(c, 8), min(len(str(raw)) + 2, 48) if kind != "formula" else 14)
            if header and r == 1:
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = PatternFill("solid", fgColor="7C3014")
                cell.alignment = Alignment(vertical="center")
    for c, width in widths.items():
        ws.column_dimensions[get_column_letter(c)].width = width
    if header and len(rows) > 1:
        ws.freeze_panes = "A2"
    return blocked


def _add_chart(ws, kind: str, rows: list):
    """Chart the numeric columns against the first column."""
    from openpyxl.chart import BarChart, LineChart, PieChart, Reference
    cols = max(len(r) for r in rows)
    if kind not in ("bar", "line", "pie") or len(rows) < 2 or cols < 2:
        return
    chart = {"bar": BarChart, "line": LineChart, "pie": PieChart}[kind]()
    last = min(len(rows), MAX_ROWS)
    while last > 2 and str((rows[last - 1] or [""])[0]).strip().lower().startswith(("total", "grand total")):
        last -= 1  # a totals row isn't one more category
    for c in range(2, (2 if kind == "pie" else min(cols, 9)) + 1):
        chart.add_data(Reference(ws, min_col=c, min_row=1, max_row=last), titles_from_data=True)
    chart.set_categories(Reference(ws, min_col=1, min_row=2, max_row=last))
    chart.title = ws.title
    ws.add_chart(chart, ws.cell(2, cols + 2).coordinate)


def make_spreadsheet(filename: str, sheets: list) -> str:
    """Create an Excel file.

    Args:
        filename: Name without folder, e.g. "Budget".
        sheets: [{"name": "...", "rows": [[header...], [cells...]], "chart": "bar"|"line"|"pie" or ""}].
    """
    from openpyxl import Workbook
    if not sheets:
        return "There's nothing to put in the file."
    wb = Workbook()
    wb.remove(wb.active)
    tabs = []
    for i, sheet in enumerate(sheets[:MAX_SHEETS], 1):
        rows = [r if isinstance(r, list) else [r] for r in sheet.get("rows") or []]
        title = re.sub(r"[\[\]:*?/\\]", " ", str(sheet.get("name") or f"Sheet{i}")).strip()[:31] or f"Sheet{i}"
        tabs.append((wb.create_sheet(title), rows, str(sheet.get("chart") or "")))
    names = tuple(ws.title for ws, _, _ in tabs)  # all known first: a formula may point at a later sheet
    blocked = []
    for ws, rows, chart in tabs:
        if rows:
            blocked += _fill(ws, rows, sheet_names=names)
            _add_chart(ws, chart, rows)
    path = _new_path(filename)
    wb.save(path)
    if blocked:
        return (f"Saved {path}, but {len(blocked)} formulas aren't allowed and show as plain text instead of results "
                f"({', '.join(blocked[:8])}). Allowed: arithmetic, references within this file and everyday functions.")
    return f"Saved {path}"


def export_pay(date: str = "") -> str:
    """Excel timesheet for a pay period: each day from the shift log and schedule, with pay formulas.

    Args:
        date: Any day in the pay period, YYYY-MM-DD; empty = current.
    """
    from openpyxl import Workbook
    from openpyxl.styles import Font
    cfg = shifts._settings()
    if not (cfg["hourly_rate"] and cfg["period_start"]):
        return "Pay isn't set up yet, so there's nothing to export. Use set_pay first."
    start, end = shifts._period(events._date(date) if date else datetime.date.today(), cfg)
    log = shifts.entries()
    scheduled = {o["date"] for o in events.between(start, end, with_log=False) if o["kind"] in ("work", "shift")}
    typical = cfg["typical_hours_low"]
    rows = [["Date", "Day", "Status", "Clock in", "Clock out", "Worked hours", "Sick hours", "Holiday hours", "Shifts"]]
    d = start
    while d <= end:
        iso = d.isoformat()
        entry = log.get(iso)
        if entry or iso in scheduled:
            day = {"date": d, "entry": entry, "scheduled": iso in scheduled}
            t = shifts._totals([day], cfg, typical)
            status = shifts.describe(entry) if entry else "Scheduled (estimated length)"
            entry = entry or {}
            rows.append([iso, d.strftime("%a"), status[:1].upper() + status[1:],
                         events._clock(entry["clock_in"]) if entry.get("clock_in") else "",
                         events._clock(entry["clock_out"]) if entry.get("clock_out") else "",
                         t["worked"], t["sick_hours"], t["holiday_hours"], t["shifts"]])
        d += datetime.timedelta(days=1)
    last = max(len(rows), 2)

    wb = Workbook()
    sheet = wb.active
    sheet.title = "Timesheet"
    _fill(sheet, rows)
    sheet.column_dimensions["C"].width = 52

    total = lambda col: f"=SUM(Timesheet!{col}2:{col}{last})"
    summary = wb.create_sheet("Pay", 0)
    lines = [
        ("Pay period", f"{start:%b %d} to {end:%b %d, %Y}", None),
        ("Payday", (end + datetime.timedelta(days=cfg["payday_days_after"])).strftime("%a %b %d, %Y"), None),
        ("Hourly rate", cfg["hourly_rate"], "$"), ("Overtime rate", cfg["overtime_rate"], "$"),
        ("Overtime after (hours)", cfg["overtime_after_hours"], None), ("Bonus per shift", cfg["bonus_per_shift"], "$"),
        ("Deductions (%)", cfg["deduction_percent"], None),
        ("Worked hours", total("F"), None), ("Sick hours", total("G"), None), ("Holiday hours", total("H"), None),
        ("Shifts clocked", total("I"), None),
        ("Overtime hours", "=IF(B5>0,MAX(0,B8-B5),0)", None),
        ("Regular pay", "=(B8-B12)*B3", "$"), ("Overtime pay", "=B12*B4", "$"), ("Shift bonuses", "=B11*B6", "$"),
        ("Sick pay", "=B9*B3", "$"), ("Holiday pay", "=B10*B3", "$"),
        ("Gross", "=SUM(B13:B17)", "$"), ("Estimated take-home", "=B18*(1-B7/100)", "$"),
    ]
    for r, (label, value, fmt) in enumerate(lines, 1):
        summary.cell(r, 1, label).font = Font(bold=label in ("Gross", "Estimated take-home"))
        cell = summary.cell(r, 2, value)
        if fmt:
            cell.number_format = '"$"#,##0.00'
    summary.column_dimensions["A"].width = 24
    summary.column_dimensions["B"].width = 26

    path = _new_path(f"Pay {start:%b %d} to {end:%b %d %Y}")
    wb.save(path)
    estimated = sum(1 for r in rows[1:] if r[2].startswith("Scheduled"))
    note = f" {estimated} days aren't logged yet and use {typical:g} hours; edit them and the totals update." if estimated else ""
    return f"Saved {path}.{note}"
