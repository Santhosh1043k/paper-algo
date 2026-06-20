"""
app.py  -- the dashboard.  Run with:  streamlit run app.py

Flow:  fetch data -> compute signal -> alert on a fresh BUY/SELL ->
you click to paper-trade (or enable auto paper-execute) -> P&L updates.
No real orders are placed. Everything here is paper.
"""
import datetime as dt
import pandas as pd
import streamlit as st

from data import fetch_history, active_backend
from signals import generate_signal, add_indicators
from paper_engine import PaperBroker
from alerts import send_alert
import screener
import scoreboard
import swarm
import cache
import news
from universe import NIFTY_50

st.set_page_config(page_title="Paper Algo Dashboard", layout="wide")

# ---------------- session state ----------------
if "broker" not in st.session_state:
    st.session_state.broker = PaperBroker(starting_cash=100000.0)
if "last_action" not in st.session_state:
    st.session_state.last_action = {}     # symbol -> last signal action seen
if "alert_log" not in st.session_state:
    st.session_state.alert_log = []       # list of dicts
if "pred_log" not in st.session_state:
    st.session_state.pred_log = []        # scoreboard for measuring edge

broker = st.session_state.broker

# ---------------- sidebar ----------------
st.sidebar.header("Settings")

_backend = active_backend()
_live = _backend.startswith("Angel")
st.sidebar.caption(("🟢 " if _live else "🟡 ") + f"Data source: {_backend}")
symbols = [s.strip() for s in st.sidebar.text_input(
    "Watchlist (yfinance tickers)",
    "^NSEI, ^NSEBANK, RELIANCE.NS").split(",") if s.strip()]
interval = st.sidebar.selectbox("Interval", ["5m", "15m", "1h", "1d"], index=0)
period = st.sidebar.selectbox("History", ["5d", "1mo", "3mo"], index=0)
default_qty = st.sidebar.number_input("Default qty per paper trade", 1, 10000, 10)
auto_exec = st.sidebar.checkbox("Auto paper-execute on signal", value=False)

st.sidebar.markdown("---")
tg_token = st.sidebar.text_input("Telegram token (optional)", type="password")
tg_chat = st.sidebar.text_input("Telegram chat id (optional)")

st.sidebar.markdown("---")
refresh = st.sidebar.button("Refresh data", use_container_width=True)
if st.sidebar.button("Reset paper account", use_container_width=True):
    broker.reset()
    st.session_state.last_action = {}
    st.session_state.alert_log = []
    st.session_state.pred_log = []
    st.rerun()

# ---------------- header metrics ----------------
st.title("Paper Algo Dashboard")
st.caption(f"{'🟢 LIVE' if _live else '🟡 DELAYED'} · {_backend} · paper trading, "
           "no real orders. Baseline signal = EMA9/21 cross + RSI guard.")

# pull data + LTPs first so metrics are accurate
data_by_symbol, ltps = {}, {}
for sym in symbols:
    try:
        df = fetch_history(sym, interval=interval, period=period)
        if not df.empty:
            data_by_symbol[sym] = df
            ltps[sym] = float(df["close"].iloc[-1])
    except Exception as e:
        st.warning(f"{sym}: {e}")

m = st.columns(4)
m[0].metric("Equity", f"Rs {broker.equity(ltps):,.0f}")
m[1].metric("Cash", f"Rs {broker.cash:,.0f}")
m[2].metric("Realized P&L", f"Rs {broker.realized_pnl():,.0f}")
m[3].metric("Total costs paid", f"Rs {broker.total_costs:,.0f}")

st.markdown("---")

# ---------------- Top Movers Today (Nifty 50 screener) ----------------
def _style_movers(frame):
    def colour_signal(v):
        return {"BUY": "color:#16a34a;font-weight:600",
                "SELL": "color:#dc2626;font-weight:600"}.get(v, "color:gray")

    def colour_change(v):
        return "color:#16a34a" if v > 0 else ("color:#dc2626" if v < 0 else "")

    sty = frame.style
    cell = sty.map if hasattr(sty, "map") else sty.applymap  # pandas 2.1+ -> .map
    cell(colour_signal, subset=["signal"])
    cell(colour_change, subset=["change_%"])
    return sty.format({"price": "{:,.2f}", "change_%": "{:+.2f}%",
                       "rsi": "{:.0f}", "confidence": "{:.2f}"})


st.subheader("🔥 Top Movers Today — Nifty 50")
sc1, sc2, sc3 = st.columns([1, 1, 2])
scan_clicked = sc1.button("Scan Nifty 50", use_container_width=True)
top_n = sc2.slider("Show top", 5, 25, 10)
view = sc3.radio("View", ["Gainers", "Losers", "Signals only"],
                 horizontal=True, label_visibility="collapsed")

if scan_clicked:
    bar = st.progress(0.0, text="Scanning Nifty 50…")
    res, hist = screener.scan(
        NIFTY_50,
        progress=lambda i, n: bar.progress(i / n, text=f"Scanning {i}/{n}…"))
    bar.empty()
    st.session_state.scan_df = res
    st.session_state.scan_hist = hist
    st.session_state.scan_time = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    st.session_state.scan_from_cache = False
    cache.save(res, hist, st.session_state.scan_time)
    # log fresh BUY/SELL signals into the on-screen alert feed (once per scan)
    actionable = res[res["signal"].isin(["BUY", "SELL"])]
    for _, r in actionable.iterrows():
        st.session_state.alert_log.insert(0, {
            "time": st.session_state.scan_time, "symbol": r["symbol"],
            "action": r["signal"], "price": r["price"], "reason": r["why"]})
    # persist them to the edge scoreboard so we can grade them later
    scoreboard.log_predictions([
        {"symbol": r["symbol"], "ticker": r["ticker"],
         "action": r["signal"], "price": r["price"]}
        for _, r in actionable.iterrows()])

# restore the last scan from local cache so it survives restarts / reloads
if st.session_state.get("scan_df") is None:
    cached = cache.load()
    if cached is not None:
        st.session_state.scan_df = cached.get("summary")
        st.session_state.scan_hist = cached.get("histories", {})
        st.session_state.scan_time = cached.get("time", "-")
        st.session_state.scan_from_cache = True

scan_df = st.session_state.get("scan_df")
if scan_df is None or scan_df.empty:
    st.info("Click **Scan Nifty 50** to rank today's movers and get BUY / SELL / HOLD "
            "signals. A scan reads each stock once, so it takes ~20-40s.")
else:
    buys = scan_df[scan_df["signal"] == "BUY"]
    sells = scan_df[scan_df["signal"] == "SELL"]
    k = st.columns(3)
    k[0].metric("🟢 BUY signals", len(buys))
    k[1].metric("🔴 SELL signals", len(sells))
    k[2].metric("Last scan", st.session_state.get("scan_time", "-"))
    if st.session_state.get("scan_from_cache"):
        st.caption("↻ Restored from local cache — click **Scan Nifty 50** to refresh with live prices.")

    for _, r in buys.iterrows():
        st.success(f"BUY  {r['symbol']}  @ Rs {r['price']:,.2f}  ·  {r['why']}")
    for _, r in sells.iterrows():
        st.error(f"SELL  {r['symbol']}  @ Rs {r['price']:,.2f}  ·  {r['why']}")

    if view == "Gainers":
        table = scan_df.sort_values("change_%", ascending=False).head(top_n)
    elif view == "Losers":
        table = scan_df.sort_values("change_%", ascending=True).head(top_n)
    else:
        table = scan_df[scan_df["signal"] != "HOLD"].sort_values(
            "confidence", ascending=False)

    cols = ["symbol", "price", "change_%", "signal", "pattern", "rsi",
            "confidence", "why"]
    st.dataframe(_style_movers(table[cols]), use_container_width=True,
                 hide_index=True)
    st.caption("Signals are educational technical labels (EMA9/21 trend + RSI + "
               "candlestick pattern), not financial advice. Everything here is paper.")

    # charts for the displayed movers (home-page style: chart + signal + trade)
    st.markdown("##### Charts")
    hist = st.session_state.get("scan_hist", {})
    for _, r in table.head(top_n).iterrows():
        df_h = hist.get(r["symbol"])
        if df_h is None or df_h.empty:
            continue
        colour = {"BUY": "green", "SELL": "red", "HOLD": "gray"}[r["signal"]]
        left, right = st.columns([2, 1])
        with left:
            st.markdown(f"**{r['symbol']}** — Rs {r['price']:,.2f} "
                        f"({r['change_%']:+.2f}%)")
            di = add_indicators(df_h).tail(120)
            st.line_chart(di[["close", "ema_fast", "ema_slow"]])
        with right:
            st.markdown(f"### :{colour}[{r['signal']}]")
            st.write(f"**Pattern:** {r['pattern']}")
            st.write(f"**RSI:** {r['rsi']:.0f}")
            st.write(f"**Why:** {r['why']}")
            tb1, tb2 = st.columns(2)
            if tb1.button(f"Paper BUY {default_qty}", key=f"mov_buy_{r['symbol']}"):
                out = broker.buy(r["ticker"], default_qty, r["price"], note="screener")
                st.toast(str(out)); st.rerun()
            if tb2.button(f"Paper SELL {default_qty}", key=f"mov_sell_{r['symbol']}"):
                out = broker.sell(r["ticker"], default_qty, r["price"], note="screener")
                st.toast(str(out)); st.rerun()

            if st.button("🐟 Ask the Swarm", key=f"swarm_btn_{r['symbol']}"):
                di_full = add_indicators(df_h)
                ema_f = float(di_full["ema_fast"].iloc[-1])
                ema_s = float(di_full["ema_slow"].iloc[-1])
                chg5 = ((float(df_h["close"].iloc[-1]) / float(df_h["close"].iloc[-6])
                         - 1) * 100) if len(df_h) >= 6 else r["change_%"]
                snap = {
                    "symbol": r["symbol"], "price": r["price"],
                    "change_pct": r["change_%"], "change_5d": round(chg5, 2),
                    "trend": "up (EMA9>EMA21)" if ema_f > ema_s else "down (EMA9<EMA21)",
                    "rsi": r["rsi"], "pattern": r["pattern"], "baseline": r["signal"],
                }
                with st.spinner("Consulting the analyst swarm…"):
                    try:
                        out = swarm.consult(snap)
                        st.session_state[f"swarmres_{r['symbol']}"] = out
                        if out["decision"] in ("BUY", "SELL"):
                            scoreboard.log_predictions([{
                                "symbol": r["symbol"], "ticker": r["ticker"],
                                "action": out["decision"], "price": r["price"]}],
                                source="swarm")
                    except Exception as e:
                        st.session_state[f"swarmres_{r['symbol']}"] = {"error": str(e)}

            sw = st.session_state.get(f"swarmres_{r['symbol']}")
            if sw and "error" in sw:
                st.error(f"Swarm unavailable: {sw['error']}")
            elif sw:
                dc = {"BUY": "green", "SELL": "red", "HOLD": "gray"}[sw["decision"]]
                st.markdown(f"**🐟 Swarm: :{dc}[{sw['decision']}]** "
                            f"({sw['consensus']} agree)")
                st.caption(f"{sw['size_hint']}  ·  via {sw.get('model', '?')}")
                for v in sw["votes"]:
                    icon = {"BUY": "🟢", "SELL": "🔴", "HOLD": "⚪"}[v["vote"]]
                    st.write(f"{icon} **{v['persona']}** — {v['reason']}")

            if st.button("📰 News Sentiment", key=f"sent_btn_{r['symbol']}"):
                with st.spinner("Fetching news & polling the crowd…"):
                    heads = news.fetch_headlines(r["ticker"], r["symbol"])
                    snap2 = {
                        "symbol": r["symbol"], "price": r["price"],
                        "change_pct": r["change_%"], "rsi": r["rsi"],
                        "trend": "recently up" if r["change_%"] > 0 else "recently down",
                    }
                    try:
                        out = swarm.consult_sentiment(snap2, heads)
                        st.session_state[f"sentres_{r['symbol']}"] = out
                        if out["decision"] in ("BUY", "SELL"):
                            scoreboard.log_predictions([{
                                "symbol": r["symbol"], "ticker": r["ticker"],
                                "action": out["decision"], "price": r["price"]}],
                                source="sentiment")
                    except Exception as e:
                        st.session_state[f"sentres_{r['symbol']}"] = {"error": str(e)}

            se = st.session_state.get(f"sentres_{r['symbol']}")
            if se and "error" in se:
                st.error(f"Sentiment unavailable: {se['error']}")
            elif se:
                lean = {"BUY": "Bullish", "SELL": "Bearish", "HOLD": "Mixed"}[se["decision"]]
                sc = {"BUY": "green", "SELL": "red", "HOLD": "gray"}[se["decision"]]
                st.markdown(f"**📰 News sentiment: :{sc}[{lean}]** "
                            f"({se['consensus']} agree)")
                for v in se["votes"]:
                    icon = {"BUY": "🟢", "SELL": "🔴", "HOLD": "⚪"}[v["vote"]]
                    st.write(f"{icon} **{v['persona']}** — {v['reason']}")
                if se.get("headlines"):
                    with st.expander("Headlines used"):
                        for h in se["headlines"]:
                            st.write(f"• {h}")
                else:
                    st.caption("No recent headlines found — judged on price context only.")
        st.markdown("---")

st.markdown("---")

# ---------------- per-symbol panels ----------------
for sym in symbols:
    if sym not in data_by_symbol:
        continue
    df = data_by_symbol[sym]
    sig = generate_signal(df)
    action, price, conf, reason = sig["action"], sig["price"], sig["confidence"], sig["reason"]

    # detect a FRESH signal (changed since last refresh) -> alert + log
    prev_action = st.session_state.last_action.get(sym)
    is_fresh = action in ("BUY", "SELL") and action != prev_action
    st.session_state.last_action[sym] = action

    if is_fresh:
        msg = f"{action} {sym} @ {price:.2f} | {reason} (conf {conf})"
        st.session_state.alert_log.insert(0, {
            "time": dt.datetime.now().strftime("%H:%M:%S"),
            "symbol": sym, "action": action, "price": round(price, 2),
            "reason": reason})
        # scoreboard entry: record prediction so you can grade it later
        st.session_state.pred_log.append({
            "time": dt.datetime.now().isoformat(timespec="seconds"),
            "symbol": sym, "action": action, "price": round(price, 2),
            "confidence": conf})
        send_alert(msg, tg_token or None, tg_chat or None)
        if auto_exec:
            if action == "BUY":
                broker.buy(sym, default_qty, price, note="auto:" + reason)
            else:
                broker.sell(sym, default_qty, price, note="auto:" + reason)

    color = {"BUY": "green", "SELL": "red", "HOLD": "gray"}[action]
    left, right = st.columns([2, 1])
    with left:
        st.subheader(sym)
        d = add_indicators(df).tail(120)
        st.line_chart(d[["close", "ema_fast", "ema_slow"]])
    with right:
        st.markdown(f"### :{color}[{action}]")
        st.write(f"**LTP:** Rs {price:,.2f}")
        st.write(f"**Why:** {reason}")
        st.write(f"**Confidence (label, not probability):** {conf}")
        b1, b2 = st.columns(2)
        if b1.button(f"Paper BUY {default_qty}", key=f"buy_{sym}"):
            r = broker.buy(sym, default_qty, price, note="manual")
            st.toast(str(r)); st.rerun()
        if b2.button(f"Paper SELL {default_qty}", key=f"sell_{sym}"):
            r = broker.sell(sym, default_qty, price, note="manual")
            st.toast(str(r)); st.rerun()
    st.markdown("---")

# ---------------- positions / alerts / trades ----------------
c1, c2 = st.columns(2)
with c1:
    st.subheader("Open paper positions")
    un = broker.unrealized(ltps)
    if un:
        st.dataframe(pd.DataFrame(un).T, use_container_width=True)
    else:
        st.write("No open positions.")

    st.subheader("Recent alerts")
    if st.session_state.alert_log:
        st.dataframe(pd.DataFrame(st.session_state.alert_log[:20]),
                     use_container_width=True, hide_index=True)
    else:
        st.write("No signals yet.")

with c2:
    st.subheader("Trade log")
    if broker.trades:
        st.dataframe(pd.DataFrame(broker.trades[::-1]),
                     use_container_width=True, hide_index=True)
    else:
        st.write("No paper trades yet.")

# ---------------- Edge Scoreboard (does the signal actually work?) ----------------
st.markdown("---")
st.subheader("📊 Edge Scoreboard — is the signal any good?")
g1, g2 = st.columns([1, 3])
if g1.button("Grade matured signals", use_container_width=True):
    n = scoreboard.grade(fetch_history)
    st.toast(f"Graded {n} matured signal(s)")

sb = scoreboard.summary()
if sb.empty:
    st.info("No signals logged yet. Run **Scan Nifty 50** — every BUY/SELL is saved here, "
            f"then graded ~{scoreboard.HORIZON_DAYS} trading days later against what price "
            "actually did. Come back after a few days and click **Grade matured signals**.")
else:
    graded = sb[sb["win"].notna()]
    buys = graded[graded["action"] == "BUY"]
    sells = graded[graded["action"] == "SELL"]
    g = st.columns(4)
    g[0].metric("Signals logged", len(sb))
    g[1].metric("Graded", len(graded))
    g[2].metric("BUY hit-rate",
                f"{100 * buys['win'].mean():.0f}%" if len(buys) else "—")
    g[3].metric("SELL hit-rate",
                f"{100 * sells['win'].mean():.0f}%" if len(sells) else "—")

    if 0 < len(graded) < 30:
        st.warning(f"Only {len(graded)} graded so far. **Ignore the hit-rate until ~30+** — "
                   "small samples lie. A real edge needs to clear ~55% consistently.")

    if not graded.empty and "source" in graded.columns:
        brk = (graded.assign(w=graded["win"].astype(float))
               .groupby(["source", "action"])
               .agg(graded=("w", "size"), hit_rate=("w", "mean"))
               .reset_index())
        brk["hit_rate"] = (brk["hit_rate"] * 100).round(0).astype(int).astype(str) + "%"
        st.markdown("**Hit-rate by source** — simple rule vs LLM swarm:")
        st.dataframe(brk, use_container_width=True, hide_index=True)

    cols_show = [c for c in ["date", "source", "symbol", "action", "entry_price",
                             "outcome_price", "return_pct", "win"] if c in sb.columns]
    show = sb.sort_values("logged_at", ascending=False)[cols_show]
    st.dataframe(show, use_container_width=True, hide_index=True)
    st.caption(f"Each signal is graded on the close ~{scoreboard.HORIZON_DAYS} trading days "
               "later. BUY wins if price rose, SELL wins if it fell. This is the number that "
               "tells you whether to trust the signal — or move on. Educational, not advice.")

# session-only quick export of the per-symbol predictions
if st.session_state.pred_log:
    st.download_button(
        "Download prediction scoreboard (CSV)",
        pd.DataFrame(st.session_state.pred_log).to_csv(index=False),
        file_name="predictions.csv", mime="text/csv")
