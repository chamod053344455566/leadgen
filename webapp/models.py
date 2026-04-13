"""
Database schema and helpers.
All data stored in SQLite at .tmp/app.db
"""
import json
import os
import sqlite3
from datetime import datetime, timezone

DB_PATH = os.path.join(os.path.dirname(__file__), "..", ".tmp", "app.db")


def get_conn() -> sqlite3.Connection:
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_conn()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            name        TEXT NOT NULL,
            email       TEXT NOT NULL UNIQUE,
            password    TEXT NOT NULL,
            plan        TEXT DEFAULT 'free',
            created_at  TEXT DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS searches (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id      INTEGER NOT NULL,
            name         TEXT NOT NULL,
            provinces    TEXT NOT NULL,
            status       TEXT DEFAULT 'pending',
            total_found  INTEGER DEFAULT 0,
            excel_path   TEXT,
            created_at   TEXT DEFAULT (datetime('now')),
            finished_at  TEXT,
            FOREIGN KEY (user_id) REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS leads (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            search_id     INTEGER NOT NULL,
            kvk_number    TEXT,
            company_name  TEXT,
            address       TEXT,
            postcode      TEXT,
            city          TEXT,
            province      TEXT,
            sbi_code      TEXT,
            sbi_desc      TEXT,
            growth_score  REAL DEFAULT 0,
            vacancy_count INTEGER DEFAULT 0,
            news_count    INTEGER DEFAULT 0,
            web_results   INTEGER DEFAULT 0,
            headlines     TEXT DEFAULT '[]',
            enriched_at   TEXT,
            FOREIGN KEY (search_id) REFERENCES searches(id)
        );
    """)
    conn.commit()
    conn.close()


# ── User helpers ─────────────────────────────────────────────────────────────

def create_user(name: str, email: str, password_hash: str) -> int:
    conn = get_conn()
    cur = conn.execute(
        "INSERT INTO users (name, email, password) VALUES (?,?,?)",
        (name, email, password_hash)
    )
    conn.commit()
    uid = cur.lastrowid
    conn.close()
    return uid


def get_user_by_email(email: str) -> sqlite3.Row | None:
    conn = get_conn()
    row = conn.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
    conn.close()
    return row


def get_user_by_id(uid: int) -> sqlite3.Row | None:
    conn = get_conn()
    row = conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    conn.close()
    return row


# ── Search helpers ────────────────────────────────────────────────────────────

def create_search(user_id: int, name: str, provinces: list[str]) -> int:
    conn = get_conn()
    cur = conn.execute(
        "INSERT INTO searches (user_id, name, provinces) VALUES (?,?,?)",
        (user_id, name, json.dumps(provinces))
    )
    conn.commit()
    sid = cur.lastrowid
    conn.close()
    return sid


def get_searches(user_id: int) -> list[sqlite3.Row]:
    conn = get_conn()
    rows = conn.execute(
        "SELECT * FROM searches WHERE user_id=? ORDER BY created_at DESC",
        (user_id,)
    ).fetchall()
    conn.close()
    return rows


def get_search(search_id: int, user_id: int) -> sqlite3.Row | None:
    conn = get_conn()
    row = conn.execute(
        "SELECT * FROM searches WHERE id=? AND user_id=?",
        (search_id, user_id)
    ).fetchone()
    conn.close()
    return row


def update_search_status(search_id: int, status: str, total: int = 0, excel: str = ""):
    conn = get_conn()
    finished = datetime.now(timezone.utc).isoformat() if status in ("done", "error") else None
    conn.execute(
        "UPDATE searches SET status=?, total_found=?, excel_path=?, finished_at=? WHERE id=?",
        (status, total, excel, finished, search_id)
    )
    conn.commit()
    conn.close()


# ── Lead helpers ──────────────────────────────────────────────────────────────

def save_leads(search_id: int, companies: list[dict]):
    conn = get_conn()
    conn.execute("DELETE FROM leads WHERE search_id=?", (search_id,))
    for c in companies:
        conn.execute("""
            INSERT INTO leads
              (search_id, kvk_number, company_name, address, postcode,
               city, province, sbi_code, sbi_desc, growth_score,
               vacancy_count, news_count, web_results, headlines, enriched_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, (
            search_id,
            c.get("kvk_number", ""),
            c.get("company_name", ""),
            c.get("address", ""),
            c.get("postcode", ""),
            c.get("city", ""),
            c.get("province", ""),
            c.get("sbi_code", ""),
            c.get("sbi_desc", ""),
            float(c.get("growth_score", 0)),
            int(c.get("vacancy_count", 0)),
            int(c.get("news_count", 0)),
            int(c.get("web_results", 0)),
            json.dumps(c.get("headlines", [])),
            c.get("enriched_at", ""),
        ))
    conn.commit()
    conn.close()


def get_leads(search_id: int, min_score: float = 0,
              province: str = "", city: str = "",
              sort: str = "growth_score") -> list[sqlite3.Row]:
    allowed_sorts = {"growth_score", "company_name", "city", "news_count", "vacancy_count"}
    sort_col = sort if sort in allowed_sorts else "growth_score"

    conn = get_conn()
    query = "SELECT * FROM leads WHERE search_id=? AND growth_score>=?"
    params: list = [search_id, min_score]

    if province:
        query += " AND province=?"
        params.append(province)
    if city:
        query += " AND city LIKE ?"
        params.append(f"%{city}%")

    query += f" ORDER BY {sort_col} DESC"
    rows = conn.execute(query, params).fetchall()
    conn.close()
    return rows


def get_stats(user_id: int) -> dict:
    conn = get_conn()
    total_searches = conn.execute(
        "SELECT COUNT(*) FROM searches WHERE user_id=?", (user_id,)
    ).fetchone()[0]
    total_leads = conn.execute(
        "SELECT COALESCE(SUM(total_found),0) FROM searches WHERE user_id=?", (user_id,)
    ).fetchone()[0]
    high_leads = conn.execute(
        """SELECT COUNT(*) FROM leads l
           JOIN searches s ON l.search_id=s.id
           WHERE s.user_id=? AND l.growth_score>=50""",
        (user_id,)
    ).fetchone()[0]
    conn.close()
    return {"total_searches": total_searches, "total_leads": total_leads, "high_leads": high_leads}
