"""
screener.py
Scan a list of symbols, rank by today's move, and attach a BUY / SELL / HOLD
signal (with reason) to each. READ ONLY -- it only fetches data and computes
signals; it never places an order.

Uses DAILY candles so "today's % change" and the candlestick patterns are the
classic end-of-day ones a beginner reads about. One data call per symbol, with
a small pause so we stay under Angel One's rate limits.
"""
import time

import pandas as pd

from data import fetch_history
from signals import generate_signal


def scan(symbols, interval: str = "1d", period: str = "3mo",
         pause: float = 0.25, progress=None):
    """Scan symbols. Returns (summary_df, histories).

    summary_df : one ranked-ready row per symbol (price, today's %, signal...).
    histories  : {short_symbol -> OHLCV DataFrame} so the UI can draw charts
                 without re-fetching.

    progress: optional callback(done:int, total:int) for a UI progress bar.
    Symbols that error out (bad ticker, rate limit, no data) are skipped.
    """
    rows = []
    histories = {}
    total = len(symbols)
    for i, sym in enumerate(symbols, start=1):
        if progress:
            progress(i, total)
        try:
            df = fetch_history(sym, interval=interval, period=period)
        except Exception:
            df = None
        if df is None or len(df) < 2:
            continue

        short = sym.replace(".NS", "").replace(".BO", "")
        last_close = float(df["close"].iloc[-1])
        prev_close = float(df["close"].iloc[-2])
        change_pct = (last_close - prev_close) / prev_close * 100 if prev_close else 0.0
        sig = generate_signal(df)

        rows.append({
            "symbol": short,
            "ticker": sym,
            "price": round(last_close, 2),
            "change_%": round(change_pct, 2),
            "signal": sig["action"],
            "pattern": sig.get("pattern") or "-",
            "rsi": sig.get("rsi", 0.0),
            "confidence": sig["confidence"],
            "why": sig["reason"],
        })
        histories[short] = df
        if pause:
            time.sleep(pause)

    return pd.DataFrame(rows), histories
