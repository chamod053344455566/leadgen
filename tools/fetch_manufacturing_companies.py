"""
Step 1 — Fetch manufacturing companies from the KvK web search API.

Uses the same internal API that kvk.nl uses in the browser — no API key required.

Strategy:
  Search industry keywords × major NH/ZH cities → filter by postcode → deduplicate.
"""
import csv
import os
import sys
import time

import requests
from tenacity import retry, stop_after_attempt, wait_exponential

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from config.settings import (
    TMP_DIR, RAW_CSV,
    REQUEST_DELAY_SEC, RETRY_MAX_ATTEMPTS, RETRY_WAIT_INITIAL,
)

SEARCH_API = "https://web-api.kvk.nl/zoeken/v3/search"

HEADERS = {
    "User-Agent":  "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Referer":     "https://www.kvk.nl/",
    "Origin":      "https://www.kvk.nl",
    "Accept":      "application/json, application/hal+json",
    "profileid":   "5C10A89D-635E-49CC-94B8-042DD533B64A",
}

PAGE_SIZE = 10

# Postcode ranges: Noord-Holland 1000–1999, Zuid-Holland 2000–3299
def _in_target_province(postcode: str) -> str | None:
    """Return province name if postcode is in NH or ZH, else None."""
    clean = postcode.replace(" ", "")[:4]
    try:
        num = int(clean)
    except ValueError:
        return None
    if 1000 <= num <= 1999:
        return "Noord-Holland"
    if 2000 <= num <= 3299:
        return "Zuid-Holland"
    return None

# Industry search terms for manufacturing (SBI Section C)
INDUSTRY_TERMS = [
    "metaalproducten", "metaal constructie", "plaatwerk lassen",
    "machinefabriek", "machine apparaten", "verspaning CNC",
    "voedingsmiddelen productie", "bakkerij productie", "vleesverwerking",
    "textiel kleding productie", "papier karton", "drukkerij",
    "chemische productie", "verf lak coating",
    "kunststof rubber", "spuitgieten",
    "elektronica assemblage", "elektrotechnische fabricage",
    "meubelfabrikant", "houtverwerking",
    "farmaceutisch productie",
    "scheepsbouw reparatie",
    "auto carrosserie productie",
    "recycling herverwerking",
    "maakbedrijf productie",
]

# Major cities in Noord-Holland and Zuid-Holland
NH_CITIES = [
    "Amsterdam", "Haarlem", "Zaandam", "Alkmaar", "Hoorn",
    "Purmerend", "Hilversum", "Hoofddorp", "Heerhugowaard",
    "Den Helder", "Enkhuizen", "Beverwijk", "Amstelveen",
]
ZH_CITIES = [
    "Rotterdam", "Den Haag", "Dordrecht", "Leiden", "Delft",
    "Zoetermeer", "Gouda", "Schiedam", "Vlaardingen", "Spijkenisse",
    "Alphen aan den Rijn", "Westland", "Ridderkerk", "Barendrecht",
    "Capelle aan den IJssel", "Hellevoetsluis", "Brielle",
]


@retry(
    stop=stop_after_attempt(RETRY_MAX_ATTEMPTS),
    wait=wait_exponential(multiplier=RETRY_WAIT_INITIAL, min=2, max=30),
)
def _search_page(query: str, start: int) -> dict:
    params = {
        "q":                   query,
        "language":            "nl",
        "site":                "kvk2014",
        "size":                PAGE_SIZE,
        "start":               start,
        "inschrijvingsstatus": "ingeschreven",
    }
    resp = requests.get(SEARCH_API, params=params, headers=HEADERS, timeout=15)
    resp.raise_for_status()
    return resp.json()


def _extract_company(item: dict) -> dict | None:
    if item.get("set") != "hr-handelsregister":
        return None
    if not item.get("actief"):
        return None

    bezoek = item.get("bezoeklocatie") or {}
    post   = item.get("postlocatie") or {}
    postcode = (bezoek.get("postcode") or post.get("postcode") or "").strip()

    province = _in_target_province(postcode)
    if not province:
        return None

    acts = item.get("activiteiten") or []
    sbi_code = acts[0].get("sbiCode", "") if acts else ""
    sbi_desc = acts[0].get("sbiOmschrijving", "") if acts else item.get("activiteitomschrijving", "")

    return {
        "kvk_number":   item.get("kvkNummer", ""),
        "company_name": item.get("naam", ""),
        "address":      f"{bezoek.get('straat', '')} {bezoek.get('huisnummer', '')}".strip(),
        "postcode":     postcode,
        "city":         bezoek.get("plaats") or post.get("plaats", ""),
        "province":     province,
        "sbi_code":     sbi_code,
        "sbi_desc":     sbi_desc,
    }


def _search_combo(industry: str, city: str, seen: set, companies: list) -> int:
    """Search one industry+city combination, add new companies. Returns count added."""
    query = f"{industry} {city}"
    start = 0
    added = 0

    while True:
        try:
            data = _search_page(query, start)
        except Exception as e:
            print(f"    Error [{query}] start={start}: {e}")
            break

        inner = data.get("data", data)
        items = inner.get("items", [])
        total = inner.get("numberOfHits", 0)

        if not items:
            break

        for item in items:
            c = _extract_company(item)
            if c and c["kvk_number"] and c["kvk_number"] not in seen:
                seen.add(c["kvk_number"])
                companies.append(c)
                added += 1

        start += PAGE_SIZE
        time.sleep(REQUEST_DELAY_SEC)

        # Cap at 200 results per query to keep runtime reasonable
        if start >= min(total, 200):
            break

    return added


def fetch_all() -> list[dict]:
    seen: set[str] = set()
    companies: list[dict] = []

    all_cities = NH_CITIES + ZH_CITIES
    total_combos = len(INDUSTRY_TERMS) * len(all_cities)
    done = 0

    for industry in INDUSTRY_TERMS:
        for city in all_cities:
            added = _search_combo(industry, city, seen, companies)
            done += 1
            if done % 20 == 0 or added > 0:
                print(f"  [{done}/{total_combos}] '{industry} {city}' → +{added} | Total: {len(companies)}")

    return companies


def save_to_csv(companies: list[dict]) -> None:
    os.makedirs(TMP_DIR, exist_ok=True)
    if not companies:
        print("No companies found.")
        return
    fieldnames = list(companies[0].keys())
    with open(RAW_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(companies)
    print(f"\nSaved {len(companies)} companies → {RAW_CSV}")


if __name__ == "__main__":
    data = fetch_all()
    save_to_csv(data)
