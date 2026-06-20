"""
swarm.py
A lightweight, on-demand LLM "analyst swarm". Several persona agents each look
at ONE stock's technical snapshot and independently vote BUY / SELL / HOLD with
a one-line reason. Votes are tallied into a consensus + a deliberately
CONSERVATIVE size hint.

Powered by Google Gemini's free API tier. READ ONLY: it forms an opinion, it
NEVER places an order. Educational, not financial advice.

We intentionally DO NOT do Kelly sizing here: a vote count is not a calibrated
probability, and Kelly on an overestimated edge is how accounts blow up. The
size hint is a small, capped, qualitative suggestion only.

Setup:
  1. Free key: https://aistudio.google.com/apikey
  2. Put it in .env as:  GEMINI_API_KEY=...
"""
import os
import re
import json
import time

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# Free-tier quota for a given model can be 0 on some keys, so we try a few in
# order and use whichever the key allows. Override with GEMINI_MODEL in .env.
_FALLBACK_MODELS = ["gemini-2.0-flash-lite", "gemini-2.5-flash-lite",
                    "gemini-2.5-flash", "gemini-2.0-flash"]


def _models():
    forced = os.environ.get("GEMINI_MODEL")
    return [forced] if forced else _FALLBACK_MODELS

# (name, personality) -- a deliberately diverse panel so votes aren't all alike
PERSONAS = [
    ("Trend Follower",
     "You trade WITH the trend: lean BUY when the trend is up, SELL when down."),
    ("Contrarian",
     "You fade extremes: lean SELL into overbought strength, BUY into oversold weakness."),
    ("Momentum Trader",
     "You chase strong momentum and fresh breakouts; avoid flat or choppy names."),
    ("Mean-Reversion Trader",
     "You expect stretched prices to snap back toward their moving average."),
    ("Risk Manager",
     "You are cautious; you only approve a trade on a clean setup, otherwise HOLD."),
    ("Pattern Reader",
     "You weight the candlestick pattern most heavily for the next few days."),
]

# crowd-reaction personas for the NEWS sentiment swarm (MiroFish's real use case:
# how different market participants react to news)
SENTIMENT_PERSONAS = [
    ("Retail Trader",
     "an emotional retail investor who reacts fast to headlines and hype"),
    ("Institutional Analyst",
     "a sober analyst who weighs the real fundamental impact of the news"),
    ("Financial Media",
     "a journalist gauging the dominant narrative and how loud it is"),
    ("Contrarian",
     "a skeptic who fades crowd over-reactions to news"),
]


def available() -> bool:
    return bool(os.environ.get("GEMINI_API_KEY"))


def _client():
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise RuntimeError(
            "No GEMINI_API_KEY. Get a free key at "
            "https://aistudio.google.com/apikey and add it to .env")
    try:
        from google import genai
    except ImportError as e:
        raise RuntimeError(
            "Install the swarm dep: pip install google-genai") from e
    return genai.Client(api_key=key)


def _format_facts(s: dict) -> str:
    return "\n".join([
        f"Symbol: {s.get('symbol')}",
        f"Last price: Rs {s.get('price')}",
        f"Change today: {s.get('change_pct')}%",
        f"Change last 5 days: {s.get('change_5d')}%",
        f"Trend: {s.get('trend')}",
        f"RSI(14): {s.get('rsi')}",
        f"Candlestick pattern: {s.get('pattern') or 'none'}",
        f"Simple-rule baseline says: {s.get('baseline')}",
    ])


def _parse_panel(text: str):
    """Parse a JSON array of {persona, vote, reason} from the model output."""
    text = (text or "").strip()
    if "```" in text:
        text = re.sub(r"```(json)?", "", text).strip("` \n")
    m = re.search(r"\[.*\]", text, re.DOTALL)
    items = []
    if m:
        try:
            for o in json.loads(m.group(0)):
                vote = str(o.get("vote", "HOLD")).upper()
                if vote not in ("BUY", "SELL", "HOLD"):
                    vote = "HOLD"
                items.append({
                    "persona": str(o.get("persona", "Analyst"))[:30],
                    "vote": vote,
                    "reason": str(o.get("reason", ""))[:90],
                })
        except Exception:
            pass
    return items


def _run_panel(client, prompt: str):
    """Send ONE prompt, trying models in order until one with free quota answers.
    Returns (votes, model_used); raises a clear message if all fail."""
    last = None
    rate_limited = False
    for model in _models():
        try:
            resp = client.models.generate_content(model=model, contents=prompt)
            votes = _parse_panel(getattr(resp, "text", ""))
            if votes:
                return votes, model
            last = RuntimeError("Could not parse the swarm's response.")
        except Exception as e:
            last = e
            if "429" in str(e) or "RESOURCE_EXHAUSTED" in str(e):
                rate_limited = True
                continue          # no free quota for this model -> try the next
            raise
    if rate_limited:
        raise RuntimeError(
            "Every free Gemini model is rate-limited or has 0 free quota for your "
            "key right now. Wait ~a minute and retry, or set GEMINI_MODEL in .env "
            "to a model your account allows (see https://ai.dev/rate-limit).")
    raise last if last else RuntimeError("Swarm call failed.")


def _size_hint(decision: str, consensus: float) -> str:
    if decision == "HOLD" or consensus < 0.6:
        return "No trade — the swarm is too split to act."
    if consensus >= 0.8:
        return "Strong agreement — a SMALL paper position is reasonable (not Kelly)."
    return "Moderate agreement — only a TINY starter position (not Kelly)."


def _tally(votes, model) -> dict:
    counts = {"BUY": 0, "SELL": 0, "HOLD": 0}
    for v in votes:
        counts[v["vote"]] = counts.get(v["vote"], 0) + 1
    n = len(votes)
    decision = max(counts, key=counts.get)
    agree = counts[decision]
    consensus = agree / n
    return {
        "decision": decision,
        "consensus": f"{agree}/{n}",
        "consensus_frac": round(consensus, 2),
        "counts": counts,
        "size_hint": _size_hint(decision, consensus),
        "model": model,
        "votes": votes,
    }


def consult(snapshot: dict) -> dict:
    """Technical swarm: persona analysts vote from the indicator snapshot. ONE
    API call. Raises on rate-limit / parse failure (no fake consensus)."""
    client = _client()
    panel = "\n".join(f"- {name}: {desc}" for name, desc in PERSONAS)
    prompt = (
        "You are a panel of independent stock analysts, each with a distinct "
        "style:\n"
        f"{panel}\n\n"
        "Given the snapshot below, EACH analyst votes for the NEXT FEW DAYS. "
        "Reply with ONLY a JSON array, one object per analyst in the same order:\n"
        '[{"persona":"Trend Follower","vote":"BUY|SELL|HOLD","reason":"<=12 words"}]\n\n'
        f"Snapshot:\n{_format_facts(snapshot)}\n")
    votes, model = _run_panel(client, prompt)
    return _tally(votes, model)


def consult_sentiment(snapshot: dict, headlines) -> dict:
    """News-sentiment swarm (MiroFish's real use case): market-participant
    personas react to recent HEADLINES + price context and vote BUY (net-bullish),
    SELL (net-bearish) or HOLD. ONE API call."""
    client = _client()
    panel = "\n".join(f"- {name}: {desc}" for name, desc in SENTIMENT_PERSONAS)
    news = "\n".join(f"- {h}" for h in headlines) if headlines else \
        "(no recent headlines found)"
    ctx = (f"{snapshot.get('symbol')} at Rs {snapshot.get('price')}, "
           f"today {snapshot.get('change_pct')}%, trend {snapshot.get('trend')}, "
           f"RSI {snapshot.get('rsi')}.")
    prompt = (
        "You are a panel of market participants reacting to NEWS, each with a "
        "distinct viewpoint:\n"
        f"{panel}\n\n"
        "Read the headlines and price context, then EACH participant votes for "
        "the NEXT FEW DAYS by sentiment: BUY if the news makes you net-bullish, "
        "SELL if net-bearish, HOLD if neutral or unclear. Reply with ONLY a JSON "
        "array, one object per participant in the same order:\n"
        '[{"persona":"Retail Trader","vote":"BUY|SELL|HOLD","reason":"<=12 words"}]\n\n'
        f"Price context: {ctx}\n\nRecent headlines:\n{news}\n")
    votes, model = _run_panel(client, prompt)
    result = _tally(votes, model)
    result["headlines"] = headlines
    return result
