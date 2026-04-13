"""
Main orchestrator — runs the full lead-generation pipeline end-to-end.

Usage:
    python main.py
    python main.py --min-score 50
    python main.py --force-refresh
"""
import argparse
import csv
import os
import sys

from config.settings import RAW_CSV, TMP_DIR, DEFAULT_MIN_SCORE
from tools.fetch_manufacturing_companies import fetch_all, save_to_csv
from tools.enrich_growth_signals import enrich_all
from tools.calculate_growth_score import score_companies
from tools.export_to_excel import export


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Manufacturing leads generator")
    parser.add_argument("--min-score", type=int, default=DEFAULT_MIN_SCORE,
                        help="Minimum growth score to include in export")
    parser.add_argument("--force-refresh", action="store_true",
                        help="Ignore cache and re-fetch all data")
    return parser.parse_args()


def _load_csv(path: str) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _save_csv(companies: list[dict], path: str) -> None:
    if not companies:
        return
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(companies[0].keys()))
        writer.writeheader()
        writer.writerows(companies)


def main() -> None:
    args = parse_args()
    os.makedirs(TMP_DIR, exist_ok=True)

    # ── Step 1: Fetch ────────────────────────────────────────────────────────
    if args.force_refresh or not os.path.exists(RAW_CSV):
        print("[1/4] Fetching companies from OpenKvK...")
        companies = fetch_all()
        save_to_csv(companies)
    else:
        print(f"[1/4] Loading cached raw data from {RAW_CSV}")
        companies = _load_csv(RAW_CSV)

    print(f"      {len(companies)} companies loaded.")

    # ── Step 2: Enrich ───────────────────────────────────────────────────────
    print("[2/4] Enriching with vacancies + news signals...")
    enriched = enrich_all(companies)
    enriched_csv = os.path.join(TMP_DIR, "enriched_companies.csv")
    _save_csv(enriched, enriched_csv)

    # ── Step 3: Score ────────────────────────────────────────────────────────
    print("[3/4] Calculating growth scores...")
    scored = score_companies(enriched)
    scored_csv = os.path.join(TMP_DIR, "scored_companies.csv")
    _save_csv(scored, scored_csv)
    top5 = scored[:5]
    print("      Top 5 companies:")
    for c in top5:
        print(f"        {c['company_name']} — {c['growth_score']}")

    # ── Step 4: Export ───────────────────────────────────────────────────────
    print("[4/4] Generating Excel export...")
    out_path = export(scored, min_score=args.min_score)
    print(f"\nDone! File ready at: {out_path}")


if __name__ == "__main__":
    main()
