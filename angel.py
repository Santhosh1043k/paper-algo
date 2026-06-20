"""
angel.py
Angel One SmartAPI data backend -- READ ONLY.

It implements the same two functions as data.py's yfinance version:
    fetch_history(symbol, interval, period) -> DataFrame[open,high,low,close,volume]
    fetch_ltp(symbol)                       -> float
so the dashboard runs on real-time Angel One data without any other change.

SAFETY: this module ONLY reads market data (getCandleData, ltpData). It never
places, modifies, or cancels an order. There is deliberately NO placeOrder /
order / trade call anywhere in this file. Your account cannot be traded from here.

Credentials are read from environment variables -- never hard-code them. Put them
in a local ".env" file (see .env.example); they are loaded automatically:
    ANGEL_API_KEY      - API key from your SmartAPI app (smartapi.angelone.in)
    ANGEL_CLIENT_CODE  - your Angel One login id (e.g. A123456)
    ANGEL_PIN          - your login MPIN (or password)
    ANGEL_TOTP_SECRET  - TOTP secret from smartapi.angelone.in/enable-totp
"""
import os
import datetime as dt
from zoneinfo import ZoneInfo

import pandas as pd

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

IST = ZoneInfo("Asia/Kolkata")

# app interval string  ->  SmartAPI interval enum
_INTERVAL_MAP = {
    "1m": "ONE_MINUTE",
    "5m": "FIVE_MINUTE",
    "15m": "FIFTEEN_MINUTE",
    "30m": "THIRTY_MINUTE",
    "1h": "ONE_HOUR",
    "1d": "ONE_DAY",
}

# app history string  ->  lookback in days
_PERIOD_DAYS = {"1d": 1, "5d": 5, "1mo": 31, "3mo": 93}

# yfinance-style index tickers -> (exchange, tradingsymbol, fixed token).
# Index tokens are constants, so we hard-code them and never need a lookup.
_INDEX_ALIASES = {
    "^NSEI": ("NSE", "Nifty 50", "99926000"),
    "^NSEBANK": ("NSE", "Nifty Bank", "99926009"),
    "^NSEFIN": ("NSE", "Nifty Fin Service", "99926037"),
    "^BSESN": ("BSE", "SENSEX", "99919000"),
}


# ---------------------------------------------------------------------------
# login (lazy singleton -- happens on first data call, not on import)
# ---------------------------------------------------------------------------
_session = None


def _get_session():
    global _session
    if _session is not None:
        return _session

    creds = {
        "ANGEL_API_KEY": os.environ.get("ANGEL_API_KEY"),
        "ANGEL_CLIENT_CODE": os.environ.get("ANGEL_CLIENT_CODE"),
        "ANGEL_PIN": os.environ.get("ANGEL_PIN"),
        "ANGEL_TOTP_SECRET": os.environ.get("ANGEL_TOTP_SECRET"),
    }
    missing = [k for k, v in creds.items() if not v]
    if missing:
        raise RuntimeError(
            "Missing Angel One credentials: " + ", ".join(missing) +
            ". Set them in a .env file (see .env.example).")

    try:
        from SmartApi import SmartConnect
        import pyotp
    except ImportError as e:
        raise RuntimeError(
            "Install the SmartAPI deps: pip install smartapi-python pyotp") from e

    obj = SmartConnect(api_key=creds["ANGEL_API_KEY"])
    totp = pyotp.TOTP(creds["ANGEL_TOTP_SECRET"]).now()
    data = obj.generateSession(creds["ANGEL_CLIENT_CODE"], creds["ANGEL_PIN"], totp)
    if not data or not data.get("status"):
        raise RuntimeError(f"Angel One login failed: {data}")

    _session = obj
    return obj


# ---------------------------------------------------------------------------
# symbol -> (exchange, tradingsymbol, token) resolver
#
# Equities are resolved via the SmartAPI searchScrip endpoint (goes through the
# normal API host). We deliberately do NOT download the big static scrip-master
# file -- many corporate firewalls reject that path.
# ---------------------------------------------------------------------------
_resolved = {}      # original symbol -> (exchange, tradingsymbol, token)


def _resolve(symbol: str, obj):
    """Map a user ticker to (exchange, tradingsymbol, token). token is None if
    nothing matched."""
    if symbol in _resolved:
        return _resolved[symbol]

    up = symbol.strip().upper()

    # indices: fixed tokens, no API call needed
    if up in _INDEX_ALIASES:
        res = _INDEX_ALIASES[up]
        _resolved[symbol] = res
        return res

    if up.endswith(".NS"):
        exch, base = "NSE", up[:-3]
    elif up.endswith(".BO"):
        exch, base = "BSE", up[:-3]
    else:
        exch, base = "NSE", up.replace("-EQ", "")

    want = base + "-EQ"          # NSE cash trading symbols look like RELIANCE-EQ
    res = (exch, want, None)
    try:
        rows = (obj.searchScrip(exch, base) or {}).get("data") or []
        match = next((r for r in rows
                      if str(r.get("tradingsymbol", "")).upper() == want), None)
        match = match or (rows[0] if rows else None)
        if match:
            res = (match.get("exchange", exch),
                   match.get("tradingsymbol", want),
                   str(match.get("symboltoken")))
    except Exception:
        pass

    _resolved[symbol] = res
    return res


# ---------------------------------------------------------------------------
# public data functions (same shapes as the yfinance version)
# ---------------------------------------------------------------------------
def _candles_to_df(rows) -> pd.DataFrame:
    cols = ["open", "high", "low", "close", "volume"]
    if not rows:
        return pd.DataFrame(columns=cols)
    df = pd.DataFrame(rows, columns=["timestamp"] + cols)
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    return df.set_index("timestamp")[cols].dropna()


def fetch_history(symbol: str, interval: str = "5m",
                  period: str = "5d") -> pd.DataFrame:
    obj = _get_session()
    exch, tsym, token = _resolve(symbol, obj)
    if token is None:
        raise RuntimeError(f"Could not map '{symbol}' to an Angel One token.")

    now = dt.datetime.now(IST)
    frm = now - dt.timedelta(days=_PERIOD_DAYS.get(period, 5))
    params = {
        "exchange": exch,
        "symboltoken": token,
        "interval": _INTERVAL_MAP.get(interval, "FIVE_MINUTE"),
        "fromdate": frm.strftime("%Y-%m-%d %H:%M"),
        "todate": now.strftime("%Y-%m-%d %H:%M"),
    }
    resp = obj.getCandleData(params)
    if not resp or not resp.get("status"):
        raise RuntimeError(f"SmartAPI candle error for {symbol}: {resp}")
    return _candles_to_df(resp.get("data"))


def fetch_ltp(symbol: str) -> float:
    obj = _get_session()
    exch, tsym, token = _resolve(symbol, obj)
    if token is None:
        raise RuntimeError(f"Could not map '{symbol}' to an Angel One token.")
    resp = obj.ltpData(exch, tsym, token)
    if not resp or not resp.get("status"):
        raise RuntimeError(f"SmartAPI ltp error for {symbol}: {resp}")
    return float(resp["data"]["ltp"])
