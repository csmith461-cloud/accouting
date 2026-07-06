#!/usr/bin/env python3
"""Spend — a local, file-based spending analyzer.

Run:  python3 app.py         (then open http://localhost:8321)

No dependencies beyond the Python standard library. All data lives in
data.db (SQLite) next to this file. Import bank statements as CSV or
OFX/QFX exported from your bank's website.
"""

import hashlib
import json
import os
import re
import sys
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

import db
import importers
from categorizer import CATEGORIES, categorize, normalize_merchant
from recurring import detect_recurring

PORT = int(os.environ.get("SPEND_PORT", "8321"))
STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")

# Categories that move money around rather than spend/earn it.
NON_FLOW = ("Transfers", "Credit Card Payment")


def month_bounds(month):
    """month: 'YYYY-MM' -> (first_day, first_day_of_next_month) ISO strings."""
    y, m = int(month[:4]), int(month[5:7])
    start = f"{y:04d}-{m:02d}-01"
    y2, m2 = (y + 1, 1) if m == 12 else (y, m + 1)
    return start, f"{y2:04d}-{m2:02d}-01"


def user_rules(conn):
    return [(r["pattern"], r["category"]) for r in
            conn.execute("SELECT pattern, category FROM rules ORDER BY id DESC")]


def txn_hash(account_id, date, amount, description, occurrence, fitid=None):
    if fitid:
        key = f"{account_id}|fitid|{fitid}"
    else:
        key = f"{account_id}|{date}|{amount:.2f}|{description.strip().upper()}|{occurrence}"
    return hashlib.sha1(key.encode()).hexdigest()


def import_transactions(conn, txns, account_id, source_file):
    """Insert parsed transactions, skipping ones already in the DB."""
    rules = user_rules(conn)
    now = datetime.now().isoformat(timespec="seconds")
    imported = duplicates = 0
    seen = {}
    for t in txns:
        key = (t["date"], round(t["amount"], 2), t["description"].strip().upper())
        occurrence = seen.get(key, 0)
        seen[key] = occurrence + 1
        h = txn_hash(account_id, t["date"], t["amount"], t["description"], occurrence, t.get("fitid"))
        category = categorize(t["description"], rules, t["amount"])
        try:
            conn.execute(
                "INSERT INTO transactions (account_id, date, description, merchant, amount,"
                " category, hash, source_file, imported_at) VALUES (?,?,?,?,?,?,?,?,?)",
                (account_id, t["date"], t["description"], normalize_merchant(t["description"]),
                 round(t["amount"], 2), category, h, source_file, now))
            imported += 1
        except db.sqlite3.IntegrityError:
            duplicates += 1
    conn.commit()
    return imported, duplicates


def get_or_create_account(conn, name, acct_type="checking"):
    row = conn.execute("SELECT id FROM accounts WHERE name = ?", (name,)).fetchone()
    if row:
        return row["id"]
    cur = conn.execute("INSERT INTO accounts (name, type) VALUES (?, ?)", (name, acct_type))
    conn.commit()
    return cur.lastrowid


# ---------------------------------------------------------------------------
# API handlers — each returns (status, payload)
# ---------------------------------------------------------------------------

def api_bootstrap(conn, q, body):
    accounts = db.rows_to_dicts(conn.execute("SELECT * FROM accounts ORDER BY name"))
    months = [r["m"] for r in conn.execute(
        "SELECT DISTINCT substr(date, 1, 7) AS m FROM transactions ORDER BY m DESC")]
    count = conn.execute("SELECT COUNT(*) AS n FROM transactions").fetchone()["n"]
    return 200, {"accounts": accounts, "categories": CATEGORIES, "months": months,
                 "transaction_count": count}


def api_preview(conn, q, body):
    filename = body.get("filename", "upload.csv")
    content = body.get("content", "")
    if importers.is_ofx(filename, content):
        result = importers.parse_ofx(content)
        return 200, {"kind": "ofx", "detected": result["detected"],
                     "count": len(result["transactions"]),
                     "sample": result["transactions"][:8], "errors": result["errors"][:5]}
    headers, rows = importers.sniff_csv(content)
    fmt = importers.detect_format(headers) if headers else None
    guessed = None
    if not fmt:
        guessed = importers.guess_mapping(headers, rows)
    detected = fmt["name"] if fmt else ("Generic CSV" if guessed else None)
    sample_txns, errors = [], []
    if fmt or guessed:
        try:
            parsed = importers.parse_csv(content)
            sample_txns = parsed["transactions"][:8]
            errors = parsed["errors"][:5]
        except ValueError as e:
            errors = [str(e)]
    return 200, {
        "kind": "csv", "detected": detected,
        "columns": headers, "raw_sample": rows[:5],
        "guessed_mapping": guessed if not fmt else None,
        "needs_mapping": not fmt and not guessed,
        "count": None, "sample": sample_txns, "errors": errors,
    }


def api_import(conn, q, body):
    filename = body.get("filename", "upload.csv")
    content = body.get("content", "")
    account_name = (body.get("account") or "").strip() or "Default"
    account_type = body.get("account_type", "checking")
    flip = bool(body.get("flip_signs"))
    mapping = body.get("mapping")  # optional manual column mapping
    if importers.is_ofx(filename, content):
        result = importers.parse_ofx(content)
    else:
        sign = -1 if flip else 1
        try:
            result = importers.parse_csv(content, mapping=mapping, sign=sign)
        except ValueError as e:
            return 400, {"error": str(e)}
    txns = result["transactions"]
    if not txns:
        return 400, {"error": "No transactions could be parsed from this file.",
                     "details": result["errors"][:10]}
    account_id = get_or_create_account(conn, account_name, account_type)
    imported, duplicates = import_transactions(conn, txns, account_id, filename)
    return 200, {"imported": imported, "duplicates": duplicates,
                 "detected": result["detected"], "errors": result["errors"][:10],
                 "account": account_name}


def api_transactions(conn, q, body):
    where, params = ["1=1"], []
    if q.get("month"):
        start, end = month_bounds(q["month"][0])
        where.append("date >= ? AND date < ?")
        params += [start, end]
    if q.get("category"):
        where.append("category = ?")
        params.append(q["category"][0])
    if q.get("account_id"):
        where.append("account_id = ?")
        params.append(int(q["account_id"][0]))
    if q.get("q"):
        where.append("(description LIKE ? OR merchant LIKE ? OR notes LIKE ?)")
        needle = f"%{q['q'][0]}%"
        params += [needle, needle, needle]
    if q.get("merchant"):
        where.append("merchant = ?")
        params.append(q["merchant"][0])
    limit = min(int(q.get("limit", [200])[0]), 1000)
    offset = int(q.get("offset", [0])[0])
    sql_where = " AND ".join(where)
    total = conn.execute(f"SELECT COUNT(*) n FROM transactions WHERE {sql_where}", params).fetchone()["n"]
    rows = conn.execute(
        f"""SELECT t.*, a.name AS account_name FROM transactions t
            LEFT JOIN accounts a ON a.id = t.account_id
            WHERE {sql_where} ORDER BY date DESC, t.id DESC LIMIT ? OFFSET ?""",
        params + [limit, offset])
    return 200, {"total": total, "transactions": db.rows_to_dicts(rows)}


def api_update_transaction(conn, q, body, txn_id):
    row = conn.execute("SELECT * FROM transactions WHERE id = ?", (txn_id,)).fetchone()
    if not row:
        return 404, {"error": "Transaction not found"}
    category = body.get("category", row["category"])
    notes = body.get("notes", row["notes"])
    conn.execute("UPDATE transactions SET category = ?, notes = ? WHERE id = ?",
                 (category, notes, txn_id))
    applied = 0
    if body.get("create_rule") and category != row["category"]:
        pattern = body.get("rule_pattern") or row["merchant"]
        if pattern:
            conn.execute("INSERT INTO rules (pattern, category) VALUES (?, ?)", (pattern, category))
            cur = conn.execute(
                "UPDATE transactions SET category = ? WHERE id != ? AND upper(description) LIKE ?",
                (category, txn_id, f"%{pattern.upper()}%"))
            applied = cur.rowcount
    conn.commit()
    return 200, {"ok": True, "also_recategorized": applied}


def api_delete_transaction(conn, q, body, txn_id):
    cur = conn.execute("DELETE FROM transactions WHERE id = ?", (txn_id,))
    conn.commit()
    return (200, {"ok": True}) if cur.rowcount else (404, {"error": "Not found"})


def api_dashboard(conn, q, body):
    month = q.get("month", [None])[0]
    if not month:
        row = conn.execute("SELECT MAX(substr(date,1,7)) m FROM transactions").fetchone()
        month = row["m"] or datetime.now().strftime("%Y-%m")
    start, end = month_bounds(month)
    ph = ",".join("?" * len(NON_FLOW))

    def flow(a, b):
        r = conn.execute(
            f"""SELECT COALESCE(SUM(CASE WHEN amount > 0 THEN amount END), 0) income,
                       COALESCE(SUM(CASE WHEN amount < 0 THEN -amount END), 0) spending
                FROM transactions WHERE date >= ? AND date < ? AND category NOT IN ({ph})""",
            [a, b, *NON_FLOW]).fetchone()
        return round(r["income"], 2), round(r["spending"], 2)

    income, spending = flow(start, end)
    prev_month = (datetime.strptime(start, "%Y-%m-%d").replace(day=1))
    prev_month = (prev_month.replace(year=prev_month.year - 1, month=12)
                  if prev_month.month == 1 else prev_month.replace(month=prev_month.month - 1))
    pm = prev_month.strftime("%Y-%m")
    p_start, p_end = month_bounds(pm)
    prev_income, prev_spending = flow(p_start, p_end)

    series = db.rows_to_dicts(conn.execute(
        f"""SELECT substr(date,1,7) month,
                   ROUND(COALESCE(SUM(CASE WHEN amount > 0 THEN amount END), 0), 2) income,
                   ROUND(COALESCE(SUM(CASE WHEN amount < 0 THEN -amount END), 0), 2) spending
            FROM transactions WHERE category NOT IN ({ph})
            GROUP BY month ORDER BY month DESC LIMIT 12""", NON_FLOW))
    series.reverse()

    cats = db.rows_to_dicts(conn.execute(
        f"""SELECT category, ROUND(SUM(-amount), 2) amount, COUNT(*) count
            FROM transactions
            WHERE date >= ? AND date < ? AND amount < 0 AND category NOT IN ({ph})
            GROUP BY category ORDER BY amount DESC""", [start, end, *NON_FLOW]))

    merchants = db.rows_to_dicts(conn.execute(
        f"""SELECT merchant, ROUND(SUM(-amount), 2) amount, COUNT(*) count
            FROM transactions
            WHERE date >= ? AND date < ? AND amount < 0 AND category NOT IN ({ph})
            GROUP BY merchant ORDER BY amount DESC LIMIT 10""", [start, end, *NON_FLOW]))

    budgets = db.rows_to_dicts(conn.execute("SELECT * FROM budgets ORDER BY category"))
    spent_by_cat = {c["category"]: c["amount"] for c in cats}
    for b in budgets:
        b["spent"] = spent_by_cat.get(b["category"], 0)

    all_txns = db.rows_to_dicts(conn.execute(
        f"SELECT merchant, date, amount, category FROM transactions WHERE category NOT IN ({ph})",
        NON_FLOW))
    rec = detect_recurring(all_txns)
    rec_monthly = round(sum(r["monthly_cost"] for r in rec if r["active"]), 2)

    return 200, {
        "month": month,
        "income": income, "spending": spending, "net": round(income - spending, 2),
        "prev_month": pm, "prev_income": prev_income, "prev_spending": prev_spending,
        "series": series, "categories": cats, "merchants": merchants,
        "budgets": budgets, "recurring_monthly": rec_monthly,
        "recurring_active_count": sum(1 for r in rec if r["active"]),
    }


def api_recurring(conn, q, body):
    # Transfers and card payments are money movement, not recurring spending.
    ph = ",".join("?" * len(NON_FLOW))
    txns = db.rows_to_dicts(conn.execute(
        f"SELECT merchant, date, amount, category FROM transactions WHERE category NOT IN ({ph})",
        NON_FLOW))
    return 200, {"recurring": detect_recurring(txns)}


def api_rules(conn, q, body, method):
    if method == "GET":
        return 200, {"rules": db.rows_to_dicts(conn.execute("SELECT * FROM rules ORDER BY id DESC"))}
    pattern = (body.get("pattern") or "").strip()
    category = (body.get("category") or "").strip()
    if not pattern or not category:
        return 400, {"error": "pattern and category are required"}
    conn.execute("INSERT INTO rules (pattern, category) VALUES (?, ?)", (pattern, category))
    conn.commit()
    return 200, {"ok": True}


def api_delete_rule(conn, q, body, rule_id):
    cur = conn.execute("DELETE FROM rules WHERE id = ?", (rule_id,))
    conn.commit()
    return (200, {"ok": True}) if cur.rowcount else (404, {"error": "Not found"})


def api_apply_rules(conn, q, body):
    only_uncat = body.get("only_uncategorized", True)
    rules = user_rules(conn)
    where = "WHERE category = 'Uncategorized'" if only_uncat else ""
    rows = conn.execute(f"SELECT id, description, amount FROM transactions {where}").fetchall()
    changed = 0
    for r in rows:
        cat = categorize(r["description"], rules, r["amount"])
        if cat != "Uncategorized":
            conn.execute("UPDATE transactions SET category = ? WHERE id = ?", (cat, r["id"]))
            changed += 1
    conn.commit()
    return 200, {"recategorized": changed, "scanned": len(rows)}


def api_budgets(conn, q, body, method):
    if method == "GET":
        return 200, {"budgets": db.rows_to_dicts(conn.execute("SELECT * FROM budgets ORDER BY category"))}
    category = (body.get("category") or "").strip()
    limit = float(body.get("monthly_limit") or 0)
    if not category:
        return 400, {"error": "category required"}
    if limit <= 0:
        conn.execute("DELETE FROM budgets WHERE category = ?", (category,))
    else:
        conn.execute("INSERT INTO budgets (category, monthly_limit) VALUES (?, ?)"
                     " ON CONFLICT(category) DO UPDATE SET monthly_limit = excluded.monthly_limit",
                     (category, limit))
    conn.commit()
    return 200, {"ok": True}


def api_accounts(conn, q, body, method):
    if method == "GET":
        return 200, {"accounts": db.rows_to_dicts(conn.execute("SELECT * FROM accounts ORDER BY name"))}
    name = (body.get("name") or "").strip()
    if not name:
        return 400, {"error": "name required"}
    get_or_create_account(conn, name, body.get("type", "checking"))
    return 200, {"ok": True}


def export_csv(conn):
    rows = conn.execute(
        """SELECT t.date, a.name account, t.description, t.merchant, t.amount, t.category, t.notes
           FROM transactions t LEFT JOIN accounts a ON a.id = t.account_id
           ORDER BY t.date DESC""").fetchall()
    out = ["date,account,description,merchant,amount,category,notes"]
    for r in rows:
        cells = [r["date"], r["account"] or "", r["description"], r["merchant"],
                 f'{r["amount"]:.2f}', r["category"], r["notes"]]
        out.append(",".join('"' + str(c).replace('"', '""') + '"' for c in cells))
    return "\n".join(out)


# ---------------------------------------------------------------------------
# HTTP plumbing
# ---------------------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # quieter logs
        sys.stderr.write("%s - %s\n" % (self.log_date_time_string(), fmt % args))

    def _send(self, status, payload, content_type="application/json"):
        body = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_body(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length == 0:
            return {}
        raw = self.rfile.read(length)
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return {}

    def _serve_static(self, path):
        if path == "/":
            path = "/index.html"
        safe = os.path.normpath(path).lstrip("/\\")
        full = os.path.join(STATIC_DIR, safe)
        if not os.path.abspath(full).startswith(os.path.abspath(STATIC_DIR)) or not os.path.isfile(full):
            self._send(404, {"error": "Not found"})
            return
        ctype = {
            ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
            ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png",
        }.get(os.path.splitext(full)[1], "application/octet-stream")
        with open(full, "rb") as f:
            self._send(200, f.read(), ctype)

    def route(self, method):
        parsed = urlparse(self.path)
        path, q = parsed.path, parse_qs(parsed.query)
        conn = db.connect()
        try:
            body = self._read_body() if method in ("POST", "PATCH", "PUT") else {}
            m = re.match(r"^/api/transactions/(\d+)$", path)
            if m and method == "PATCH":
                return self._send(*api_update_transaction(conn, q, body, int(m.group(1))))
            if m and method == "DELETE":
                return self._send(*api_delete_transaction(conn, q, body, int(m.group(1))))
            m = re.match(r"^/api/rules/(\d+)$", path)
            if m and method == "DELETE":
                return self._send(*api_delete_rule(conn, q, body, int(m.group(1))))

            routes = {
                ("GET", "/api/bootstrap"): lambda: api_bootstrap(conn, q, body),
                ("POST", "/api/preview"): lambda: api_preview(conn, q, body),
                ("POST", "/api/import"): lambda: api_import(conn, q, body),
                ("GET", "/api/transactions"): lambda: api_transactions(conn, q, body),
                ("GET", "/api/dashboard"): lambda: api_dashboard(conn, q, body),
                ("GET", "/api/recurring"): lambda: api_recurring(conn, q, body),
                ("GET", "/api/rules"): lambda: api_rules(conn, q, body, "GET"),
                ("POST", "/api/rules"): lambda: api_rules(conn, q, body, "POST"),
                ("POST", "/api/rules/apply"): lambda: api_apply_rules(conn, q, body),
                ("GET", "/api/budgets"): lambda: api_budgets(conn, q, body, "GET"),
                ("PUT", "/api/budgets"): lambda: api_budgets(conn, q, body, "PUT"),
                ("GET", "/api/accounts"): lambda: api_accounts(conn, q, body, "GET"),
                ("POST", "/api/accounts"): lambda: api_accounts(conn, q, body, "POST"),
            }
            fn = routes.get((method, path))
            if fn:
                return self._send(*fn())
            if method == "GET" and path == "/api/export.csv":
                return self._send(200, export_csv(conn).encode("utf-8"),
                                  "text/csv; charset=utf-8")
            if method == "GET" and not path.startswith("/api/"):
                return self._serve_static(path)
            self._send(404, {"error": f"No route for {method} {path}"})
        except Exception as e:  # surface errors as JSON, don't kill the server
            self._send(500, {"error": f"{type(e).__name__}: {e}"})
        finally:
            conn.close()

    def do_GET(self):
        self.route("GET")

    def do_POST(self):
        self.route("POST")

    def do_PATCH(self):
        self.route("PATCH")

    def do_PUT(self):
        self.route("PUT")

    def do_DELETE(self):
        self.route("DELETE")


def main():
    db.init()
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    url = f"http://localhost:{PORT}"
    print(f"Spend is running at {url}  (Ctrl+C to stop)")
    print(f"Database: {db.DB_PATH}")
    if "--no-browser" not in sys.argv:
        try:
            webbrowser.open(url)
        except Exception:
            pass
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nBye!")


if __name__ == "__main__":
    main()
