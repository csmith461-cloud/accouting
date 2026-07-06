"""Recurring charge / subscription detection.

Groups spending by normalized merchant and looks for regular intervals
with consistent amounts — the Rocket Money-style "here are all your
subscriptions" view.
"""

from datetime import datetime, timedelta
from statistics import median

# (label, expected days, tolerance, min occurrences)
PERIODS = [
    ("weekly", 7, 2, 4),
    ("biweekly", 14, 3, 3),
    ("monthly", 30.4, 6, 3),
    ("quarterly", 91, 12, 2),
    ("yearly", 365, 20, 2),
]

MONTHLY_FACTOR = {"weekly": 4.345, "biweekly": 2.17, "monthly": 1, "quarterly": 1 / 3, "yearly": 1 / 12}


def detect_recurring(transactions, today=None):
    """transactions: iterable of dicts with merchant, date, amount, category.

    Returns a list of recurring-charge summaries sorted by monthly cost.
    """
    today = today or datetime.now().date()
    groups = {}
    for t in transactions:
        if t["amount"] >= 0:
            continue  # spending only
        groups.setdefault(t["merchant"], []).append(t)

    results = []
    for merchant, txns in groups.items():
        if len(txns) < 2 or not merchant:
            continue
        txns.sort(key=lambda t: t["date"])
        dates = [datetime.strptime(t["date"], "%Y-%m-%d").date() for t in txns]
        amounts = [-t["amount"] for t in txns]
        gaps = [(dates[i + 1] - dates[i]).days for i in range(len(dates) - 1)]
        gaps = [g for g in gaps if g > 0]  # ignore same-day duplicates
        if not gaps:
            continue
        med_gap = median(gaps)
        period = None
        for label, days, tol, min_n in PERIODS:
            if abs(med_gap - days) <= tol and len(txns) >= min_n:
                # Most gaps must individually fit the period too.
                ok = sum(1 for g in gaps if abs(g - days) <= tol * 1.5)
                if ok / len(gaps) >= 0.6:
                    period = (label, days)
                    break
        if not period:
            continue
        med_amount = median(amounts)
        if med_amount <= 0:
            continue
        # Amount consistency: most charges within 30% of the median.
        close = sum(1 for a in amounts if abs(a - med_amount) <= max(0.3 * med_amount, 1.0))
        variable = close / len(amounts) < 0.7
        label, days = period
        last = dates[-1]
        next_expected = last + timedelta(days=round(days))
        active = (today - last).days <= days * 2 + 10
        results.append({
            "merchant": merchant,
            "category": txns[-1]["category"],
            "period": label,
            "count": len(txns),
            "typical_amount": round(med_amount, 2),
            "monthly_cost": round(med_amount * MONTHLY_FACTOR[label], 2),
            "variable": variable,
            "last_date": last.isoformat(),
            "next_expected": next_expected.isoformat(),
            "active": active,
            "total_spent": round(sum(amounts), 2),
        })
    results.sort(key=lambda r: (not r["active"], -r["monthly_cost"]))
    return results
