"""
data.py
Market data layer. Two backends, same interface -- app.py never changes:

  * Angel One SmartAPI  (real-time)  -- used when ANGEL_API_KEY is set
  * yfinance            (free, ~15m delayed, ~60d history) -- the fallback

Both expose:
  fetch_history(symbol, interval, period) -> DataFrame[open,high,low,close,volume]
  fetch_ltp(symbol)                       -> float

Indian tickers (yfinance style, also understood by the Angel backend):
  - Nifty 50 index:   ^NSEI
  - Bank Nifty index: ^NSEBANK
  - Stocks:           RELIANCE.NS, TCS.NS, HDFCBANK.NS, INFY.NS ...

The Angel One backend (angel.py) is strictly READ ONLY -- it fetches prices and
never places an order. Switching backends is just setting credentials; no code
change needed.
"""
import os

import pandas as pd

# Load a local .env (if present) so ANGEL_* credentials are visible.
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

try:
    import yfinance as yf
except ImportError:
    yf = None


def _use_angel() -> bool:
    """Real-time Angel One backend is used when an API key is configured."""
    return bool(os.environ.get("ANGEL_API_KEY"))


def active_backend() -> str:
    """Human-readable name of the data source currently in use."""
    return "Angel One (real-time)" if _use_angel() else "yfinance (delayed ~15m)"


# ---------------------------------------------------------------------------
# yfinance backend (free fallback)
# ---------------------------------------------------------------------------
def _yf_history(symbol: str, interval: str = "5m",
                period: str = "5d") -> pd.DataFrame:
    if yf is None:
        raise RuntimeError("pip install yfinance")
    raw = yf.download(symbol, interval=interval, period=period,
                      progress=False, auto_adjust=False)
    if raw.empty:
        return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])
    if isinstance(raw.columns, pd.MultiIndex):
        raw.columns = raw.columns.get_level_values(0)
    raw = raw.rename(columns=str.lower)
    return raw[["open", "high", "low", "close", "volume"]].dropna()


def _yf_ltp(symbol: str) -> float:
    df = _yf_history(symbol, interval="1m", period="1d")
    if df.empty:
        raise RuntimeError(f"no data for {symbol}")
    return float(df["close"].iloc[-1])


# ---------------------------------------------------------------------------
# public interface -- dispatches to the active backend at call time
# ---------------------------------------------------------------------------
def fetch_history(symbol: str, interval: str = "5m",
                  period: str = "5d") -> pd.DataFrame:
    """Return a DataFrame with columns: open, high, low, close, volume."""
    if _use_angel():
        from angel import fetch_history as _angel_history
        return _angel_history(symbol, interval, period)
    return _yf_history(symbol, interval, period)


def fetch_ltp(symbol: str) -> float:
    """Last traded price (real-time on Angel One, delayed on yfinance)."""
    if _use_angel():
        from angel import fetch_ltp as _angel_ltp
        return _angel_ltp(symbol)
    return _yf_ltp(symbol)
