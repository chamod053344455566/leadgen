"""
Step 2 — Enrich companies with growth signals via Serper.dev.

For each company we run TWO Serper searches:
  1. Web search  → online presence score + vacancy mentions
  2. News search → recent news mentions (last ~1 year)

Scoring signals extracted:
  - web_results   : total Google results (proxy for company size/visibility)
  - vacancy_count : mentions of "vacature" / "hiring" in web results
  - news_count    : number of news articles found
  - headlines     : up to 5 recent headlines

Results cached in SQLite per company for CACHE_MAX_AGE_DAYS.
"""
import json
import os
import sqlite3
import sys
import time
from datetime import datetime, timedelta, timezone

import requests
from tenacity import retry, stop_after_attempt, wait_exponential

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from config.settings import (
    SERPER_API_KEY, CACHE_DB, CACHE_MAX_AGE_DAYS,
    REQUEST_DELAY_SEC, RETRY_MAX_ATTEMPTS, RETRY_WAIT_INITIAL,
)

VACANCY_KEYWORDS = ["vacature", "vacancy", "hiring", "werken bij", "job opening", "wij zoeken"]
GROWTH_KEYWORDS  = ["groei", "expansie", "investering", "nieuw pand", "uitbreiding",
                     "growth", "expansion", "investment", "new facility"]


# ── Cache ────────────────────────────────────────────────────────────────────

def _get_conn() -> sqlite3.Connection:
    os.makedirs(os.path.dirname(CACHE_DB), exist_ok=True)
    conn = sqlite3.connect(CACHE_DB)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS enrichment_cache (
            kvk_number TEXT PRIMARY KEY,
            data       TEXT,
            updated_at TEXT
        )
    """)
    conn.commit()
    return conn


def _cache_get(conn, kvk: str) -> dict | None:
    cutoff = (datetime.now(timezone.utc) - timedelta(days=CACHE_MAX_AGE_DAYS)).isoformat()
    row = conn.execute(
        "SELECT data FROM enrichment_cache WHERE kvk_number=? AND updated_at>?",
        (kvk, cutoff),
    ).fetchone()
    return json.loads(row[0]) if row else None


def _cache_set(conn, kvk: str, data: dict) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO enrichment_cache VALUES (?,?,?)",
        (kvk, json.dumps(data), datetime.now(timezone.utc).isoformat()),
    )
    conn.commit()


# ── Serper calls ─────────────────────────────────────────────────────────────

@retry(stop=stop_after_attempt(RETRY_MAX_ATTEMPTS),
       wait=wait_exponential(multiplier=RETRY_WAIT_INITIAL, min=2, max=30))
def _serper_web(query: str) -> dict:
    resp = requests.post(
        "https://google.serper.dev/search",
        json={"q": query, "gl": "nl", "hl": "nl", "num": 10},
        headers={"X-API-KEY": SERPER_API_KEY},
        timeout=10,
    )
    resp.raise_for_status()
    return resp.json()


@retry(stop=stop_after_attempt(RETRY_MAX_ATTEMPTS),
       wait=wait_exponential(multiplier=RETRY_WAIT_INITIAL, min=2, max=30))
def _serper_news(query: str) -> dict:
    resp = requests.post(
        "https://google.serper.dev/news",
        json={"q": query, "gl": "nl", "hl": "nl", "num": 10},
        headers={"X-API-KEY": SERPER_API_KEY},
        timeout=10,
    )
    resp.raise_for_status()
    return resp.json()


# ── Enrichment logic ─────────────────────────────────────────────────────────

def _enrich_via_serper(company_name: str, kvk: str, city: str) -> dict:
    if not SERPER_API_KEY:
        return {"vacancy_count": 0, "news_count": 0, "headlines": [],
                "web_results": 0, "vacancy_source": "none"}

    signals = {}

    # ── 1. Web search: presence + vacancies ──────────────────────────────────
    web_query = f'"{company_name}" {city}'
    try:
        web_data    = _serper_web(web_query)
        organic     = web_data.get("organic", [])
        answer_box  = web_data.get("answerBox", {})
        knowledge   = web_data.get("knowledgeGraph", {})

        # Count vacancy signals across all snippets + titles
        all_text = " ".join(
            (r.get("title", "") + " " + r.get("snippet", "")).lower()
            for r in organic
        )
        vacancy_hits = sum(all_text.count(kw) for kw in VACANCY_KEYWORDS)
        growth_hits  = sum(all_text.count(kw) for kw in GROWTH_KEYWORDS)

        signals["web_results"]   = len(organic)
        signals["vacancy_count"] = vacancy_hits
        signals["growth_web"]    = growth_hits
        signals["has_knowledge_panel"] = bool(knowledge)
        signals["vacancy_source"] = "serper_web"
    except Exception as e:
        signals["web_results"]   = 0
        signals["vacancy_count"] = 0
        signals["growth_web"]    = 0
        signals["has_knowledge_panel"] = False
        signals["vacancy_source"] = "error"

    time.sleep(REQUEST_DELAY_SEC)

    # ── 2. News search: recent mentions ──────────────────────────────────────
    news_query = f'"{company_name}" {city}'
    try:
        news_data = _serper_news(news_query)
        news      = news_data.get("news", [])
        headlines = [r.get("title", "") for r in news[:5]]
        signals["news_count"] = len(news)
        signals["headlines"]  = headlines
    except Exception:
        signals["news_count"] = 0
        signals["headlines"]  = []

    signals["revenue_info"] = ""
    signals["enriched_at"]  = datetime.now(timezone.utc).isoformat()
    return signals


def enrich_company(company: dict, conn) -> dict:
    kvk = company["kvk_number"]

    cached = _cache_get(conn, kvk)
    if cached:
        return {**company, **cached}

    signals = _enrich_via_serper(
        company_name=company.get("company_name", ""),
        kvk=kvk,
        city=company.get("city", ""),
    )
    _cache_set(conn, kvk, signals)
    return {**company, **signals}


def enrich_all(companies: list[dict]) -> list[dict]:
    # Clear old cache so re-enrichment picks up the new logic
    conn = _get_conn()
    conn.execute("DELETE FROM enrichment_cache")
    conn.commit()

    enriched = []
    total = len(companies)
    for i, c in enumerate(companies):
        enriched.append(enrich_company(c, conn))
        if i % 25 == 0:
            print(f"  Enriched {i}/{total}  |  "
                  f"last: {c.get('company_name','')[:40]}")
    conn.close()
    return enriched


if __name__ == "__main__":
    import csv
    from config.settings import RAW_CSV

    with open(RAW_CSV, encoding="utf-8") as f:
        companies = list(csv.DictReader(f))

    result = enrich_all(companies)
    print(f"Done: {len(result)} companies enriched.")
