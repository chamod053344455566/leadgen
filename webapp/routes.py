"""
Main application routes.
"""
import json
import os
import queue
import threading

from flask import (
    Blueprint, Response, jsonify, redirect,
    render_template, request, send_file, url_for
)
from flask_login import current_user, login_required

from webapp import models
from webapp.pipeline_runner import run_pipeline, subscribe, unsubscribe
from config.settings import SERPER_API_KEY

bp = Blueprint("main", __name__)

SERPER_ACTIVE = bool(SERPER_API_KEY) and SERPER_API_KEY != "your_serper_key_here"


@bp.route("/")
@login_required
def dashboard():
    searches = models.get_searches(current_user.id)
    stats    = models.get_stats(current_user.id)
    return render_template("dashboard.html",
                           searches=searches,
                           stats=stats,
                           serper_active=SERPER_ACTIVE)


@bp.route("/search/new", methods=["GET", "POST"])
@login_required
def new_search():
    if request.method == "POST":
        name      = request.form.get("name", "").strip() or "Search"
        provinces = request.form.getlist("provinces")
        if not provinces:
            provinces = ["Noord-Holland", "Zuid-Holland"]

        sid = models.create_search(current_user.id, name, provinces)
        return redirect(url_for("main.run_view", search_id=sid))

    return render_template("new_search.html", serper_active=SERPER_ACTIVE)


@bp.route("/search/<int:search_id>/run")
@login_required
def run_view(search_id):
    search = models.get_search(search_id, current_user.id)
    if not search:
        return redirect(url_for("main.dashboard"))
    return render_template("run.html", search=search, serper_active=SERPER_ACTIVE)


@bp.route("/search/<int:search_id>/stream")
@login_required
def stream(search_id):
    search = models.get_search(search_id, current_user.id)
    if not search:
        return Response("data: {}\n\n", mimetype="text/event-stream")

    # Start pipeline in background if not already running
    if search["status"] in ("pending", "error"):
        provinces = json.loads(search["provinces"])
        t = threading.Thread(
            target=run_pipeline, args=(search_id, provinces), daemon=True
        )
        t.start()

    def generate():
        q = subscribe(search_id)
        try:
            while True:
                try:
                    msg = q.get(timeout=25)
                    yield f"data: {json.dumps(msg)}\n\n"
                    if msg.get("type") in ("done", "error"):
                        break
                except queue.Empty:
                    yield "data: {\"type\":\"ping\"}\n\n"
        finally:
            unsubscribe(search_id, q)

    return Response(
        generate(),
        mimetype="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@bp.route("/search/<int:search_id>/results")
@login_required
def results(search_id):
    search = models.get_search(search_id, current_user.id)
    if not search:
        return redirect(url_for("main.dashboard"))

    min_score = float(request.args.get("min_score", 0))
    province  = request.args.get("province", "")
    city      = request.args.get("city", "")
    sort      = request.args.get("sort", "growth_score")

    leads = models.get_leads(search_id, min_score=min_score,
                             province=province, city=city, sort=sort)

    high   = sum(1 for l in leads if l["growth_score"] >= 50)
    medium = sum(1 for l in leads if 25 <= l["growth_score"] < 50)
    low    = sum(1 for l in leads if l["growth_score"] < 25)

    return render_template("results.html",
                           search=search,
                           leads=leads,
                           high=high, medium=medium, low=low,
                           min_score=min_score,
                           province=province,
                           city=city,
                           sort=sort,
                           serper_active=SERPER_ACTIVE)


@bp.route("/search/<int:search_id>/download")
@login_required
def download(search_id):
    search = models.get_search(search_id, current_user.id)
    if search and search["excel_path"] and os.path.exists(search["excel_path"]):
        return send_file(search["excel_path"], as_attachment=True)
    return "File not ready", 404


@bp.route("/search/<int:search_id>/delete", methods=["POST"])
@login_required
def delete_search(search_id):
    conn = models.get_conn()
    conn.execute("DELETE FROM leads WHERE search_id=?", (search_id,))
    conn.execute(
        "DELETE FROM searches WHERE id=? AND user_id=?",
        (search_id, current_user.id)
    )
    conn.commit()
    conn.close()
    return redirect(url_for("main.dashboard"))
