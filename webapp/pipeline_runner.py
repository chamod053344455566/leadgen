"""
Background pipeline runner with SSE broadcast.
Runs the full pipeline for a given search_id and user config.
"""
import json
import os
import queue
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from tools.fetch_manufacturing_companies import (
    NH_CITIES, ZH_CITIES, INDUSTRY_TERMS, _search_combo, save_to_csv
)
from tools.enrich_growth_signals import enrich_all
from tools.calculate_growth_score import score_companies
from tools.export_to_excel import export
from webapp.models import save_leads, update_search_status
from config.settings import SERPER_API_KEY

# Registry: search_id → list of subscriber queues
_subscribers: dict[int, list[queue.Queue]] = {}


def subscribe(search_id: int) -> queue.Queue:
    q: queue.Queue = queue.Queue(maxsize=500)
    _subscribers.setdefault(search_id, []).append(q)
    return q


def unsubscribe(search_id: int, q: queue.Queue):
    if search_id in _subscribers:
        try:
            _subscribers[search_id].remove(q)
        except ValueError:
            pass


def _broadcast(search_id: int, msg: dict):
    for q in list(_subscribers.get(search_id, [])):
        try:
            q.put_nowait(msg)
        except queue.Full:
            pass


def _step(search_id: int, msg: str):
    _broadcast(search_id, {"type": "step", "msg": msg})


def run_pipeline(search_id: int, provinces: list[str]):
    update_search_status(search_id, "running")
    try:
        # ── Step 1: Fetch ─────────────────────────────────────────────────
        _step(search_id, "Step 1/3 — Fetching companies from KvK...")

        # Build city list based on selected provinces
        cities = []
        if "Noord-Holland" in provinces:
            cities += NH_CITIES
        if "Zuid-Holland" in provinces:
            cities += ZH_CITIES

        all_queries = [(ind, city) for ind in INDUSTRY_TERMS for city in cities]
        total_q = len(all_queries)

        seen: set[str] = set()
        companies: list[dict] = []

        for idx, (industry, city) in enumerate(all_queries, start=1):
            added = _search_combo(industry, city, seen, companies)

            nh = sum(1 for c in companies if c["province"] == "Noord-Holland")
            zh = sum(1 for c in companies if c["province"] == "Zuid-Holland")

            _broadcast(search_id, {
                "type":  "progress",
                "step":  1,
                "done":  idx,
                "of":    total_q,
                "query": f"{industry} · {city}",
                "added": added,
                "total": len(companies),
                "nh":    nh,
                "zh":    zh,
            })

        _step(search_id, f"Found {len(companies)} unique manufacturing companies.")

        # ── Step 2: Enrich ────────────────────────────────────────────────
        if SERPER_API_KEY and SERPER_API_KEY != "your_serper_key_here":
            _step(search_id, "Step 2/3 — Enriching with growth signals (Serper)...")
        else:
            _step(search_id, "Step 2/3 — Skipping enrichment (no Serper key)...")

        enriched = enrich_all(companies)

        # ── Step 3: Score + Save ──────────────────────────────────────────
        _step(search_id, "Step 3/3 — Scoring and saving results...")
        scored = score_companies(enriched)

        save_leads(search_id, scored)

        excel_path = export(scored, min_score=0)
        update_search_status(search_id, "done", total=len(scored), excel=excel_path)

        high = sum(1 for c in scored if float(c.get("growth_score", 0)) >= 50)
        _broadcast(search_id, {
            "type":  "done",
            "total": len(scored),
            "high":  high,
            "search_id": search_id,
        })

    except Exception as e:
        update_search_status(search_id, "error")
        _broadcast(search_id, {"type": "error", "msg": str(e)})
