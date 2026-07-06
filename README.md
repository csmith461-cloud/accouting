# Spend — a local, file-based spending analyzer

A personal finance dashboard in the spirit of Rocket Money / Monarch, but with
**no bank API connections and no cloud**. You export statements from your
bank's website (CSV or OFX/QFX) and drop them in. Everything runs locally and
all data stays in a single SQLite file on your machine.

## Quick start

Requires only Python 3.8+ — **no packages to install**.

```bash
python3 app.py
```

Then open http://localhost:8321 (it opens automatically). Go to the
**Import** tab and drop in a statement file. Two sample statements are
included in `sample_data/` if you want to try it out first.

## Features

- **Statement import** — CSV auto-detection for Chase, Bank of America,
  American Express, Capital One, Discover, Citi, and USAA exports, plus
  OFX/QFX files from any bank. Unknown CSVs get a column-mapping step.
- **Safe re-imports** — overlapping statement exports are fine; duplicate
  transactions are detected and skipped.
- **Auto-categorization** — ~250 built-in merchant rules assign categories on
  import. Add your own rules (yours win), or answer "always categorize this
  merchant as X" while editing a transaction.
- **Dashboard** — monthly income vs. spending trend, spending by category,
  top merchants, month-over-month change, budget progress.
- **Recurring charge detection** — finds subscriptions and bills by looking
  for regular intervals (weekly → yearly) with consistent amounts, estimates
  your total monthly recurring cost, and flags inactive ones.
- **Budgets** — set monthly limits per category and track progress.
- **Search & filters** — by month, category, account, or free text; edit
  categories inline; add notes; export everything back to CSV.

## How to get statements from your bank

Every major bank has a "download" or "export" button on the transactions /
activity page. Choose **CSV** (sometimes called "Excel" or "spreadsheet") or
**Quicken (QFX/OFX)** format. Download a date range, then drop the file into
the Import tab. Repeat monthly — overlap is handled.

## Where your data lives

`data.db` (SQLite), next to `app.py`. Back it up by copying that one file.
Delete it to start over. Set `SPEND_DB=/path/to/file.db` or `SPEND_PORT=9000`
to override the defaults.

## Layout

| File | Purpose |
|---|---|
| `app.py` | HTTP server + JSON API (stdlib only) |
| `db.py` | SQLite schema and connection helpers |
| `importers.py` | CSV/OFX parsing, bank-format detection, column guessing |
| `categorizer.py` | Categories, built-in rules, merchant-name normalization |
| `recurring.py` | Recurring charge / subscription detection |
| `static/` | Frontend (vanilla HTML/CSS/JS, no build step) |
| `sample_data/` | Fake statements for trying the app |
