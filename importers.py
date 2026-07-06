"""Statement parsers: CSV (with bank-format auto-detection) and OFX/QFX.

Every parser returns a list of dicts:
    {date: 'YYYY-MM-DD', description: str, amount: float, fitid: str|None}
with the convention that spending is NEGATIVE and income is POSITIVE.
"""

import csv
import io
import re
from datetime import datetime

DATE_FORMATS = [
    "%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%m-%d-%Y", "%m-%d-%y",
    "%Y/%m/%d", "%d %b %Y", "%b %d, %Y", "%B %d, %Y", "%Y%m%d",
]


def parse_date(value):
    value = value.strip().strip('"')
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(value, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    raise ValueError(f"Unrecognized date: {value!r}")


def parse_amount(value):
    """Parse '$1,234.56', '(45.00)' (negative), '-45.00', '45.00 CR' etc."""
    s = str(value).strip().replace("$", "").replace(",", "")
    if not s:
        raise ValueError("empty amount")
    negative = False
    if s.startswith("(") and s.endswith(")"):
        negative = True
        s = s[1:-1]
    if s.upper().endswith(" CR"):
        s = s[:-3]
    if s.upper().endswith(" DR"):
        negative = True
        s = s[:-3]
    amount = float(s)
    return -amount if negative else amount


# ---------------------------------------------------------------------------
# Known bank CSV formats, matched by header signature.
# sign: +1 means the file already uses spending-negative;
#       -1 means charges are positive in the file and must be flipped.
# ---------------------------------------------------------------------------
KNOWN_FORMATS = [
    {
        "name": "Chase Credit Card",
        "headers": {"transaction date", "post date", "description", "amount"},
        "date": "Transaction Date", "desc": "Description", "amount": "Amount", "sign": 1,
    },
    {
        "name": "Chase Checking",
        "headers": {"details", "posting date", "description", "amount"},
        "date": "Posting Date", "desc": "Description", "amount": "Amount", "sign": 1,
    },
    {
        "name": "Bank of America",
        "headers": {"date", "description", "amount", "running bal."},
        "date": "Date", "desc": "Description", "amount": "Amount", "sign": 1,
    },
    {
        "name": "American Express",
        "headers": {"date", "description", "amount"},
        "date": "Date", "desc": "Description", "amount": "Amount", "sign": -1,
    },
    {
        "name": "Capital One",
        "headers": {"transaction date", "posted date", "description", "debit", "credit"},
        "date": "Transaction Date", "desc": "Description",
        "debit": "Debit", "credit": "Credit", "sign": 1,
    },
    {
        "name": "Discover",
        "headers": {"trans. date", "post date", "description", "amount"},
        "date": "Trans. Date", "desc": "Description", "amount": "Amount", "sign": -1,
    },
    {
        "name": "Citi",
        "headers": {"status", "date", "description", "debit", "credit"},
        "date": "Date", "desc": "Description",
        "debit": "Debit", "credit": "Credit", "sign": 1,
    },
    {
        "name": "USAA",
        "headers": {"date", "description", "original description", "category", "amount", "status"},
        "date": "Date", "desc": "Original Description", "amount": "Amount", "sign": 1,
    },
]


def sniff_csv(text):
    """Return (headers, rows) for a CSV payload; headers is [] for headerless files."""
    text = text.lstrip("﻿")
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    reader = csv.reader(io.StringIO(text), dialect)
    rows = [r for r in reader if any(cell.strip() for cell in r)]
    if not rows:
        return [], []
    first = rows[0]
    if _looks_like_header(first):
        return [h.strip() for h in first], rows[1:]
    return [], rows


def _looks_like_header(row):
    """A header row has no parseable dates or amounts in it."""
    for cell in row:
        cell = cell.strip()
        if not cell:
            continue
        try:
            parse_date(cell)
            return False
        except ValueError:
            pass
        try:
            parse_amount(cell)
            return False
        except ValueError:
            pass
    return True


def detect_format(headers):
    lowered = {h.lower() for h in headers}
    best = None
    for fmt in KNOWN_FORMATS:
        if fmt["headers"] <= lowered:
            # Prefer the most specific signature (largest header set).
            if best is None or len(fmt["headers"]) > len(best["headers"]):
                best = fmt
    return best


def guess_mapping(headers, rows):
    """Heuristic column guess for unknown CSVs. Returns dict of column names or None."""
    if headers:
        lowered = [h.lower() for h in headers]
        date_col = desc_col = amount_col = debit_col = credit_col = None
        for i, h in enumerate(lowered):
            if date_col is None and "date" in h:
                date_col = headers[i]
            if desc_col is None and any(k in h for k in ("description", "payee", "merchant", "memo", "name", "details")):
                desc_col = headers[i]
            if amount_col is None and h in ("amount", "amount (usd)", "transaction amount"):
                amount_col = headers[i]
            if debit_col is None and ("debit" in h or "withdrawal" in h):
                debit_col = headers[i]
            if credit_col is None and ("credit" in h or "deposit" in h):
                credit_col = headers[i]
        if date_col and desc_col and (amount_col or debit_col or credit_col):
            return {
                "date": date_col, "desc": desc_col, "amount": amount_col,
                "debit": debit_col, "credit": credit_col,
            }
        return None
    # Headerless: classify columns from data (e.g. Wells Fargo).
    if not rows:
        return None
    sample = rows[: min(len(rows), 20)]
    ncols = max(len(r) for r in sample)
    date_col = amount_col = desc_col = None
    for i in range(ncols):
        values = [r[i] for r in sample if i < len(r) and r[i].strip()]
        if not values:
            continue
        if date_col is None and _mostly(values, _is_date):
            date_col = i
            continue
        if amount_col is None and _mostly(values, _is_amount):
            amount_col = i
            continue
    if date_col is None or amount_col is None:
        return None
    # Description = the column with the longest average text among the rest.
    best_len = -1
    for i in range(ncols):
        if i in (date_col, amount_col):
            continue
        values = [r[i] for r in sample if i < len(r)]
        avg = sum(len(v.strip()) for v in values) / max(len(values), 1)
        if avg > best_len:
            best_len, desc_col = avg, i
    if desc_col is None:
        return None
    return {"date": date_col, "desc": desc_col, "amount": amount_col,
            "debit": None, "credit": None}


def _mostly(values, pred, threshold=0.8):
    hits = sum(1 for v in values if pred(v))
    return hits / len(values) >= threshold


def _is_date(v):
    try:
        parse_date(v)
        return True
    except ValueError:
        return False


def _is_amount(v):
    try:
        parse_amount(v)
        return True
    except ValueError:
        return False


def _cell(row, headers, col):
    """Fetch a cell by header name (str) or index (int)."""
    if col is None:
        return ""
    if isinstance(col, int):
        return row[col] if col < len(row) else ""
    for i, h in enumerate(headers):
        if h.lower() == str(col).lower():
            return row[i] if i < len(row) else ""
    return ""


def parse_csv(text, mapping=None, sign=1):
    """Parse CSV text into normalized transactions.

    mapping: {date, desc, amount, debit, credit} of header names or indexes.
    sign: multiply amounts by this (use -1 when charges are positive in the file).
    Rows that fail to parse are collected in `errors` rather than aborting.
    """
    headers, rows = sniff_csv(text)
    fmt = detect_format(headers) if headers else None
    detected = None
    if mapping is None:
        if fmt:
            detected = fmt["name"]
            sign = fmt["sign"] * sign  # compose format sign with a user-requested flip
            mapping = {k: fmt.get(k) for k in ("date", "desc", "amount", "debit", "credit")}
        else:
            mapping = guess_mapping(headers, rows)
            if mapping is None:
                raise ValueError("Could not auto-detect columns in this CSV.")
            detected = "Generic CSV (auto-detected columns)"
    txns, errors = [], []
    for lineno, row in enumerate(rows, start=2 if headers else 1):
        try:
            date = parse_date(_cell(row, headers, mapping.get("date")))
            desc = _cell(row, headers, mapping.get("desc")).strip()
            if mapping.get("amount") not in (None, ""):
                amount = parse_amount(_cell(row, headers, mapping["amount"])) * sign
            else:
                debit = _cell(row, headers, mapping.get("debit")).strip()
                credit = _cell(row, headers, mapping.get("credit")).strip()
                if debit:
                    amount = -abs(parse_amount(debit))
                elif credit:
                    amount = abs(parse_amount(credit))
                else:
                    raise ValueError("no amount")
            if not desc:
                desc = "(no description)"
            txns.append({"date": date, "description": desc, "amount": round(amount, 2), "fitid": None})
        except (ValueError, IndexError) as e:
            errors.append(f"line {lineno}: {e}")
    return {"transactions": txns, "detected": detected, "errors": errors}


# ---------------------------------------------------------------------------
# OFX / QFX
# ---------------------------------------------------------------------------
_STMTTRN_RE = re.compile(r"<STMTTRN>(.*?)(?:</STMTTRN>|(?=<STMTTRN>))", re.DOTALL | re.IGNORECASE)


def _ofx_field(block, tag):
    m = re.search(rf"<{tag}>([^<\r\n]*)", block, re.IGNORECASE)
    return m.group(1).strip() if m else ""


def parse_ofx(text):
    txns, errors = [], []
    blocks = _STMTTRN_RE.findall(text)
    for i, block in enumerate(blocks, 1):
        try:
            raw_date = _ofx_field(block, "DTPOSTED")[:8]
            date = datetime.strptime(raw_date, "%Y%m%d").strftime("%Y-%m-%d")
            amount = float(_ofx_field(block, "TRNAMT"))
            name = _ofx_field(block, "NAME")
            memo = _ofx_field(block, "MEMO")
            desc = name or memo or "(no description)"
            if memo and memo != name and len(memo) > len(name):
                desc = memo
            fitid = _ofx_field(block, "FITID") or None
            txns.append({"date": date, "description": desc, "amount": round(amount, 2), "fitid": fitid})
        except (ValueError, IndexError) as e:
            errors.append(f"transaction {i}: {e}")
    if not blocks:
        errors.append("No <STMTTRN> records found in OFX file.")
    return {"transactions": txns, "detected": "OFX/QFX", "errors": errors}


def is_ofx(filename, text):
    if filename.lower().endswith((".ofx", ".qfx", ".qbo")):
        return True
    head = text[:1000].upper()
    return "<OFX>" in head or "OFXHEADER" in head
