"""
scoreboard.py
Persistent prediction log + grading -- the honest answer to "does this signal
actually work?". Every BUY/SELL is recorded with its entry price, then graded a
few trading days later against what price actually did.

READ ONLY w.r.t. the market: it records signals and later checks the price. It
never places an order. State is saved to scoreboard.json so it survives restarts
and accumulates over a week+, which is the only way a hit-rate means anything.
"""
import os
import json
import datetime as dt

import pandas as pd

PATH = "scoreboard.json"
HORIZON_DAYS = 3      # grade a signal on the close ~3 trading days later


def _load():
    if os.path.exists(PATH):
        with open(PATH) as f:
            return json.load(f)
    return []


def _save(rows):
    with open(PATH, "w") as f:
        json.dump(rows, f, indent=2, default=str)


def log_predictions(preds, source: str = "baseline") -> int:
    """Record new BUY/SELL signals. preds: iterable of dicts with
    symbol, ticker, action, price. source tags who made the call ("baseline" =
    simple rule, "swarm" = LLM panel) so the two can be compared. Deduped by
    (date, symbol, action, source). Returns how many were added.
    """
    rows = _load()
    seen = {(r["date"], r["symbol"], r["action"], r.get("source", "baseline"))
            for r in rows}
    today = dt.date.today().isoformat()
    added = 0
    for p in preds:
        key = (today, p["symbol"], p["action"], source)
        if key in seen:
            continue
        rows.append({
            "date": today,
            "logged_at": dt.datetime.now().isoformat(timespec="seconds"),
            "source": source,
            "symbol": p["symbol"],
            "ticker": p.get("ticker", p["symbol"]),
            "action": p["action"],
            "entry_price": float(p["price"]),
            "horizon_days": HORIZON_DAYS,
            "outcome_price": None,
            "return_pct": None,
            "win": None,
        })
        seen.add(key)
        added += 1
    _save(rows)
    return added


def grade(fetch_history) -> int:
    """Fill in outcomes for predictions whose horizon has elapsed.
    fetch_history(ticker, interval, period) -> DataFrame with a datetime index
    and a 'close' column. Returns how many were newly graded.
    """
    rows = _load()
    graded = 0
    cache = {}
    for r in rows:
        if r["outcome_price"] is not None:
            continue
        entry_date = dt.date.fromisoformat(r["date"])
        if (dt.date.today() - entry_date).days < r["horizon_days"]:
            continue                      # not enough time has passed yet

        df = cache.get(r["ticker"])
        if df is None:
            try:
                df = fetch_history(r["ticker"], "1d", "3mo")
            except Exception:
                df = None
            cache[r["ticker"]] = df
        if df is None or df.empty:
            continue

        dates = [d.date() if hasattr(d, "date") else d for d in df.index]
        future = [c for d, c in zip(dates, df["close"]) if d > entry_date]
        if len(future) < r["horizon_days"]:
            continue                      # outcome bar not available yet

        out_price = float(future[r["horizon_days"] - 1])
        ret = (out_price - r["entry_price"]) / r["entry_price"] * 100
        r["outcome_price"] = round(out_price, 2)
        r["return_pct"] = round(ret, 2)
        # BUY is right if price rose; SELL is right if price fell
        r["win"] = bool(ret > 0) if r["action"] == "BUY" else bool(ret < 0)
        graded += 1

    _save(rows)
    return graded


def summary() -> pd.DataFrame:
    """All logged predictions as a DataFrame (empty if none yet)."""
    return pd.DataFrame(_load())
