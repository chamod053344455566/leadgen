"""
Step 3 — Calculate growth score (0–100) for each enriched company.

Weights (from spec):
  40% vacancies
  35% news / growth mentions
  25% revenue / size indicators

Bonus points:
  +10 if any signal < 90 days old
  +5  if vacancy count is high relative to implied company size
"""
from datetime import datetime, timedelta, timezone
from config.settings import (
    WEIGHT_VACANCIES, WEIGHT_NEWS, WEIGHT_REVENUE, RECENT_SIGNAL_DAYS
)


def _vacancy_score(row: dict) -> float:
    """Vacancy keyword hits in web results (0–100)."""
    count = int(row.get("vacancy_count") or 0)
    return min(count * 20, 100)   # 1 hit=20, 2=40, 5+=100


def _news_score(row: dict) -> float:
    """News articles found (0–100)."""
    count = int(row.get("news_count") or 0)
    return min(count * 20, 100)   # 1 article=20, 5+=100


def _revenue_score(row: dict) -> float:
    """
    Proxy for company size/visibility:
      - web_results  : number of Google results (more = bigger/more active)
      - knowledge panel present = established company
      - growth keyword hits in web snippets
    """
    web   = int(row.get("web_results") or 0)
    kp    = str(row.get("has_knowledge_panel", "")).lower() in ("true", "1")
    gweb  = int(row.get("growth_web") or 0)

    score = 0.0
    score += min(web * 8, 60)     # up to 60 pts for web presence
    score += 20 if kp else 0      # knowledge panel = well-known brand
    score += min(gweb * 5, 20)    # growth keyword mentions in snippets
    return min(score, 100)


def _bonus(row: dict) -> float:
    bonus = 0.0
    if int(row.get("vacancy_count") or 0) >= 3:
        bonus += 5
    if int(row.get("news_count") or 0) >= 2:
        bonus += 5
    return bonus


def calculate_score(row: dict) -> float:
    raw = (
        WEIGHT_VACANCIES * _vacancy_score(row)
        + WEIGHT_NEWS    * _news_score(row)
        + WEIGHT_REVENUE * _revenue_score(row)
    )
    return min(raw + _bonus(row), 100.0)


def score_companies(companies: list[dict]) -> list[dict]:
    for c in companies:
        c["growth_score"] = round(calculate_score(c), 1)
    return sorted(companies, key=lambda x: x["growth_score"], reverse=True)


if __name__ == "__main__":
    import csv
    from config.settings import TMP_DIR
    import os

    enriched_csv = os.path.join(TMP_DIR, "enriched_companies.csv")
    with open(enriched_csv, encoding="utf-8") as f:
        companies = list(csv.DictReader(f))

    scored = score_companies(companies)
    for c in scored[:5]:
        print(c["company_name"], "—", c["growth_score"])
