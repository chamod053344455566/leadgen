"""
Web dashboard for the manufacturing leads pipeline.
Run: python app.py  →  open http://localhost:5000
"""
import csv
import json
import os
import queue
import threading
import time

from flask import Flask, Response, render_template, request, send_file

from config.settings import RAW_CSV, TMP_DIR, DEFAULT_MIN_SCORE
from tools.fetch_manufacturing_companies import (
    INDUSTRY_TERMS, NH_CITIES, ZH_CITIES,
    _search_combo, save_to_csv,
)
from tools.enrich_growth_signals import enrich_all
from tools.calculate_growth_score import score_companies
from tools.export_to_excel import export

app = Flask(__name__)

# Global state
_state = {
    "running": False,
    "last_excel": None,
}
_queues: list[queue.Queue] = []


def _broadcast(msg: dict):
    dead = []
    for q in _queues:
        try:
            q.put_nowait(msg)
        except queue.Full:
            dead.append(q)
    for q in dead:
        _queues.remove(q)


def _run_pipeline(force: bool):
    _state["running"] = True

    def step(msg):
        _broadcast({"type": "step", "msg": msg})

    try:
        # ── Step 1: Fetch ────────────────────────────────────────────────
        step("Step 1/4 — Fetching companies from KvK...")

        seen: set[str] = set()
        companies: list[dict] = []

        # Load cache if not forcing
        if not force and os.path.exists(RAW_CSV):
            step("Loading cached company list...")
            with open(RAW_CSV, encoding="utf-8") as f:
                companies = list(csv.DictReader(f))
            for c in companies:
                seen.add(c["kvk_number"])
            step(f"Loaded {len(companies)} cached companies.")
        else:
            all_cities  = NH_CITIES + ZH_CITIES
            all_queries = [(ind, city) for ind in INDUSTRY_TERMS for city in all_cities]
            total_q     = len(all_queries)

            for idx, (industry, city) in enumerate(all_queries, start=1):
                query = f"{industry} {city}"
                added = _search_combo(industry, city, seen, companies)

                nh = sum(1 for c in companies if c["province"] == "Noord-Holland")
                zh = sum(1 for c in companies if c["province"] == "Zuid-Holland")

                _broadcast({
                    "type":  "progress",
                    "done":  idx,
                    "of":    total_q,
                    "query": query,
                    "added": added,
                    "total": len(companies),
                    "nh":    nh,
                    "zh":    zh,
                })

            save_to_csv(companies)
            step(f"Fetched {len(companies)} unique companies.")

        # ── Step 2: Enrich ───────────────────────────────────────────────
        step("Step 2/4 — Enriching with vacancies & news signals...")
        enriched = enrich_all(companies)

        # ── Step 3: Score ────────────────────────────────────────────────
        step("Step 3/4 — Calculating growth scores...")
        scored = score_companies(enriched)

        enriched_csv = os.path.join(TMP_DIR, "scored_companies.csv")
        with open(enriched_csv, "w", newline="", encoding="utf-8") as f:
            if scored:
                w = csv.DictWriter(f, fieldnames=list(scored[0].keys()))
                w.writeheader()
                w.writerows(scored)

        # ── Step 4: Export ───────────────────────────────────────────────
        step("Step 4/4 — Generating Excel file...")
        out_path = export(scored, min_score=DEFAULT_MIN_SCORE)
        _state["last_excel"] = out_path

        high = sum(1 for c in scored if float(c.get("growth_score", 0)) >= 70)

        _broadcast({
            "type": "done",
            "file": os.path.basename(out_path),
            "high": high,
        })

    except Exception as e:
        _broadcast({"type": "error", "msg": str(e)})
    finally:
        _state["running"] = False


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/run")
def run():
    force = request.args.get("force") == "1"

    def stream():
        q: queue.Queue = queue.Queue(maxsize=500)
        _queues.append(q)

        if not _state["running"]:
            t = threading.Thread(target=_run_pipeline, args=(force,), daemon=True)
            t.start()
        else:
            q.put({"type": "step", "msg": "Pipeline already running — listening..."})

        try:
            while True:
                try:
                    msg = q.get(timeout=20)
                    yield f"data: {json.dumps(msg)}\n\n"
                    if msg.get("type") in ("done", "error"):
                        break
                except queue.Empty:
                    yield f"data: {json.dumps({'type':'step','msg':'...'})}\n\n"
        finally:
            if q in _queues:
                _queues.remove(q)

    return Response(stream(), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.route("/download")
def download():
    path = _state.get("last_excel")
    if path and os.path.exists(path):
        return send_file(path, as_attachment=True)
    return "No file ready yet.", 404


if __name__ == "__main__":
    print("Dashboard running at http://localhost:5000")
    app.run(debug=False, threaded=True, port=5000)
