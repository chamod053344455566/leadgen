"""
Step 5 — Generate the formatted Excel export.

Produces deliverables/manufacturing_leads_YYYY-MM-DD.xlsx with:
  - Main sheet: frozen header, auto-filter, hyperlinks, conditional formatting
  - Raw Data sheet: full enrichment details
"""
import os
from datetime import date

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.formatting.rule import ColorScaleRule, CellIsRule
from openpyxl.utils import get_column_letter
from openpyxl.utils.dataframe import dataframe_to_rows

import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from config.settings import DELIVERABLES, DEFAULT_MIN_SCORE

# Colour palette
GREEN  = "FF92D050"
ORANGE = "FFFFC000"
RED    = "FFFF0000"
HEADER = "FF203864"


def _score_fill(score: float) -> PatternFill:
    if score >= 70:
        colour = "92D050"
    elif score >= 40:
        colour = "FFC000"
    else:
        colour = "FF0000"
    return PatternFill("solid", fgColor=colour)


def export(companies: list[dict], min_score: int = DEFAULT_MIN_SCORE) -> str:
    os.makedirs(DELIVERABLES, exist_ok=True)
    filename = f"manufacturing_leads_{date.today().isoformat()}.xlsx"
    filepath = os.path.join(DELIVERABLES, filename)

    # Filter
    filtered = [c for c in companies if float(c.get("growth_score", 0)) >= min_score]
    print(f"Exporting {len(filtered)} companies (score >= {min_score})")

    wb = Workbook()

    # ── Main sheet ──────────────────────────────────────────────────────────
    ws = wb.active
    ws.title = "Manufacturing Leads"

    headers = [
        "Company Name", "KvK Number", "Address", "Postcode", "City",
        "Province", "SBI Code", "SBI Description",
        "Growth Score", "Open Vacancies", "News Mentions", "Recent Headlines",
        "Revenue Info", "Enriched At", "Sources",
    ]
    ws.append(headers)

    # Style header row
    for col_idx, _ in enumerate(headers, start=1):
        cell = ws.cell(row=1, column=col_idx)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="203864")
        cell.alignment = Alignment(horizontal="center", wrap_text=True)

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}1"

    for row_idx, c in enumerate(filtered, start=2):
        score = float(c.get("growth_score", 0))
        kvk   = c.get("kvk_number", "")
        kvk_url = f"https://www.kvk.nl/zoeken/?source=all&q={kvk}"

        row_data = [
            c.get("company_name", ""),
            kvk,
            c.get("address", ""),
            c.get("postcode", ""),
            c.get("city", ""),
            c.get("province", ""),
            c.get("sbi_code", ""),
            c.get("sbi_desc", ""),
            score,
            c.get("vacancy_count", 0),
            c.get("news_count", 0),
            "; ".join(c.get("headlines", [])) if isinstance(c.get("headlines"), list) else c.get("headlines", ""),
            c.get("revenue_info", ""),
            c.get("enriched_at", ""),
            c.get("vacancy_source", ""),
        ]
        ws.append(row_data)

        # Hyperlink on KvK column
        kvk_cell = ws.cell(row=row_idx, column=2)
        kvk_cell.hyperlink = kvk_url
        kvk_cell.font = Font(color="0563C1", underline="single")

        # Colour code the Growth Score cell
        score_cell = ws.cell(row=row_idx, column=9)
        score_cell.fill = _score_fill(score)
        score_cell.font = Font(bold=True)

    # Column widths
    col_widths = [35, 16, 30, 10, 20, 16, 10, 30, 14, 14, 14, 60, 20, 22, 16]
    for i, w in enumerate(col_widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w

    # ── Raw Data sheet ───────────────────────────────────────────────────────
    ws_raw = wb.create_sheet("Raw Data")
    if filtered:
        df = pd.DataFrame(filtered)
        for r in dataframe_to_rows(df, index=False, header=True):
            ws_raw.append(r)

    # ── Summary sheet ────────────────────────────────────────────────────────
    ws_sum = wb.create_sheet("Summary")
    total     = len(companies)
    scored_ge70 = sum(1 for c in companies if float(c.get("growth_score", 0)) >= 70)
    scored_ge40 = sum(1 for c in companies if 40 <= float(c.get("growth_score", 0)) < 70)
    ws_sum.append(["Metric", "Value"])
    ws_sum.append(["Total companies fetched", total])
    ws_sum.append(["Companies exported (>= min score)", len(filtered)])
    ws_sum.append(["Green (score >= 70)", scored_ge70])
    ws_sum.append(["Orange (40–69)", scored_ge40])
    ws_sum.append(["Red (< 40)", total - scored_ge70 - scored_ge40])
    ws_sum.append(["Generated on", date.today().isoformat()])

    wb.save(filepath)
    print(f"Excel saved: {filepath}")
    return filepath


if __name__ == "__main__":
    import csv
    from config.settings import TMP_DIR

    scored_csv = os.path.join(TMP_DIR, "scored_companies.csv")
    with open(scored_csv, encoding="utf-8") as f:
        companies = list(csv.DictReader(f))
    export(companies)
