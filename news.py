"""
news.py
Best-effort, free news headlines for a ticker -- input for the sentiment swarm.
Tries yfinance first, then Google News RSS. Returns [] on any failure and never
raises, so the UI degrades gracefully if a corporate firewall blocks a source.
"""
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET


def _from_yfinance(ticker: str, limit: int):
    try:
        import yfinance as yf
    except ImportError:
        return []
    try:
        items = yf.Ticker(ticker).news or []
    except Exception:
        return []
    out = []
    for it in items:
        title = it.get("title")
        if not title and isinstance(it.get("content"), dict):
            title = it["content"].get("title")
        if title:
            out.append(title.strip())
        if len(out) >= limit:
            break
    return out


def _from_google(query: str, limit: int):
    try:
        url = ("https://news.google.com/rss/search?q="
               + urllib.parse.quote(f"{query} stock when:7d"))
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=15) as r:
            root = ET.fromstring(r.read())
        out = []
        for item in root.iter("item"):
            title = item.findtext("title")
            if title:
                out.append(title.strip())
            if len(out) >= limit:
                break
        return out
    except Exception:
        return []


def fetch_headlines(ticker: str, name: str = None, limit: int = 6):
    """Recent headlines for a ticker. yfinance first, Google News as fallback."""
    heads = _from_yfinance(ticker, limit)
    if not heads:
        query = name or ticker.replace(".NS", "").replace(".BO", "")
        heads = _from_google(query, limit)
    return heads
