"""
signals.py
A deliberately TRANSPARENT baseline signal: EMA crossover with an RSI filter.
This is NOT the LLM swarm. The point of phase 1 is to get the whole pipeline
(data -> signal -> alert -> paper trade -> P&L) working with a signal you can
fully understand and debug. Once this loop is solid and logged, you swap
generate_signal() for the MiroFish/ensemble version and COMPARE the two on the
same logged scoreboard.
"""
import pandas as pd


def ema(series: pd.Series, span: int) -> pd.Series:
    return series.ewm(span=span, adjust=False).mean()


def rsi(series: pd.Series, period: int = 14) -> pd.Series:
    delta = series.diff()
    gain = delta.clip(lower=0).rolling(period).mean()
    loss = (-delta.clip(upper=0)).rolling(period).mean()
    rs = gain / loss.replace(0, 1e-9)
    return 100 - (100 / (1 + rs))


def add_indicators(df: pd.DataFrame,
                   fast: int = 9, slow: int = 21) -> pd.DataFrame:
    df = df.copy()
    df["ema_fast"] = ema(df["close"], fast)
    df["ema_slow"] = ema(df["close"], slow)
    df["rsi"] = rsi(df["close"])
    return df


def detect_candle_pattern(df: pd.DataFrame):
    """Most-recent candlestick pattern as (name, bias).
    bias is 'bull', 'bear' or 'neutral'. Beginner-friendly classics only."""
    if len(df) < 2:
        return ("", "neutral")
    o1 = float(df["open"].iloc[-1]); h1 = float(df["high"].iloc[-1])
    l1 = float(df["low"].iloc[-1]);  c1 = float(df["close"].iloc[-1])
    o0 = float(df["open"].iloc[-2]); c0 = float(df["close"].iloc[-2])

    body = abs(c1 - o1)
    rng = max(h1 - l1, 1e-9)
    upper_wick = h1 - max(c1, o1)
    lower_wick = min(c1, o1) - l1

    # current green candle fully covers previous red body -> bullish
    if c0 < o0 and c1 > o1 and c1 >= o0 and o1 <= c0:
        return ("Bullish Engulfing", "bull")
    # current red candle fully covers previous green body -> bearish
    if c0 > o0 and c1 < o1 and o1 >= c0 and c1 <= o0:
        return ("Bearish Engulfing", "bear")
    # small body up top, long lower wick -> buyers rejected the lows
    if body / rng < 0.4 and lower_wick > 2 * body and upper_wick < body:
        return ("Hammer", "bull")
    # small body at bottom, long upper wick -> sellers rejected the highs
    if body / rng < 0.4 and upper_wick > 2 * body and lower_wick < body:
        return ("Shooting Star", "bear")
    # tiny body -> indecision
    if body / rng < 0.1:
        return ("Doji", "neutral")
    return ("", "neutral")


def generate_signal(df: pd.DataFrame) -> dict:
    """
    Combine a transparent trend/momentum read (EMA9/21 + RSI) with a classic
    candlestick pattern into BUY / SELL / HOLD, each with a plain-English reason.

    Returns: {action, reason, confidence(0-1), price, pattern, rsi}
    EDUCATIONAL ONLY -- a label to learn from on paper money, not financial advice.
    """
    price = float(df["close"].iloc[-1]) if len(df) else 0.0
    if len(df) < 25:
        return {"action": "HOLD", "reason": "not enough price history yet",
                "confidence": 0.0, "price": price, "pattern": "", "rsi": 0.0}

    d = add_indicators(df)
    last, prev = d.iloc[-1], d.iloc[-2]
    price = float(last["close"])
    rsi_now = float(last["rsi"])
    up_trend = last["ema_fast"] > last["ema_slow"]
    crossed_up = prev["ema_fast"] <= prev["ema_slow"] and last["ema_fast"] > last["ema_slow"]
    crossed_dn = prev["ema_fast"] >= prev["ema_slow"] and last["ema_fast"] < last["ema_slow"]
    pat_name, pat_bias = detect_candle_pattern(df)

    # Weigh the evidence. Positive score -> buy side, negative -> sell side.
    score = 0
    reasons = []
    if crossed_up:
        score += 2; reasons.append("EMA crossed up (uptrend may be starting)")
    elif up_trend:
        score += 1; reasons.append("in an uptrend (fast EMA above slow)")
    if crossed_dn:
        score -= 2; reasons.append("EMA crossed down (downtrend may be starting)")
    elif not up_trend:
        score -= 1; reasons.append("in a downtrend (fast EMA below slow)")
    if pat_bias == "bull":
        score += 1; reasons.append(f"{pat_name} candle (bullish)")
    elif pat_bias == "bear":
        score -= 1; reasons.append(f"{pat_name} candle (bearish)")
    if rsi_now >= 75:
        score -= 1; reasons.append(f"RSI {rsi_now:.0f} (overbought, may pull back)")
    elif rsi_now <= 25:
        score += 1; reasons.append(f"RSI {rsi_now:.0f} (oversold, may bounce)")

    if score >= 2:
        action = "BUY"
    elif score <= -2:
        action = "SELL"
    else:
        action = "HOLD"

    conf = round(min(1.0, abs(score) / 4.0), 2)   # label for ranking, not a probability
    reason = "; ".join(reasons) if reasons else "no clear setup"
    return {"action": action, "reason": reason, "confidence": conf,
            "price": price, "pattern": pat_name, "rsi": round(rsi_now, 1)}
