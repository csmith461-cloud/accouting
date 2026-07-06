"""SQLite storage layer for the spending analyzer."""

import os
import sqlite3

DB_PATH = os.environ.get("SPEND_DB", os.path.join(os.path.dirname(__file__), "data.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    id   INTEGER PRIMARY KEY,
    name TEXT UNIQUE NOT NULL,
    type TEXT NOT NULL DEFAULT 'checking'
);

CREATE TABLE IF NOT EXISTS transactions (
    id          INTEGER PRIMARY KEY,
    account_id  INTEGER REFERENCES accounts(id),
    date        TEXT NOT NULL,              -- ISO YYYY-MM-DD
    description TEXT NOT NULL,
    merchant    TEXT NOT NULL,              -- normalized description
    amount      REAL NOT NULL,              -- negative = spending, positive = income
    category    TEXT NOT NULL DEFAULT 'Uncategorized',
    notes       TEXT NOT NULL DEFAULT '',
    hash        TEXT UNIQUE NOT NULL,       -- dedupe key across re-imports
    source_file TEXT,
    imported_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_txn_date ON transactions(date);
CREATE INDEX IF NOT EXISTS idx_txn_merchant ON transactions(merchant);
CREATE INDEX IF NOT EXISTS idx_txn_category ON transactions(category);

CREATE TABLE IF NOT EXISTS rules (
    id       INTEGER PRIMARY KEY,
    pattern  TEXT NOT NULL,                 -- case-insensitive substring match
    category TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS budgets (
    category      TEXT PRIMARY KEY,
    monthly_limit REAL NOT NULL
);
"""


def connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init():
    conn = connect()
    conn.executescript(SCHEMA)
    conn.commit()
    conn.close()


def rows_to_dicts(rows):
    return [dict(r) for r in rows]
