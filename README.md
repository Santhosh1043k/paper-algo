# Paper Algo Dashboard (free, local, paper-only)

A local Streamlit dashboard that pulls **real-time** Indian market data, screens
the Nifty 50 for today's movers, generates **BUY / SELL / HOLD** signals three
different ways, and lets you **paper-trade** them with realistic costs and a
running P&L. **No real orders are ever placed.** The whole point is to find out —
for ₹0 and zero risk — whether any of these signals actually has an edge *before*
you'd ever risk a rupee.

> ⚠️ Educational tool. Everything is paper trading. Nothing here is financial advice.

---

## What it does

1. **Live data** — real-time prices via Angel One SmartAPI (falls back to free,
   ~15-min-delayed yfinance if no key). A 🟢 LIVE / 🟡 DELAYED badge always shows
   which source is active.
2. **🔥 Top Movers Today** — scans the Nifty 50, ranks by today's % change, and
   shows a leaderboard + per-stock charts. Cached to disk so it survives restarts.
3. **Three signal sources**, all comparable:
   - **`baseline`** — transparent rule: EMA9/21 trend + RSI + candlestick pattern.
   - **🐟 `swarm`** — an LLM panel of analyst personas vote on the indicators.
   - **📰 `sentiment`** — an LLM panel of market participants react to recent **news**.
4. **📊 Edge Scoreboard** — every BUY/SELL is logged and graded ~3 trading days
   later against what price actually did. A **hit-rate by source** table tells you
   which (if any) signal beats a coin flip.
5. **Paper trading** — buy/sell with simulated brokerage + charges, tracked P&L,
   persisted across restarts.

---

## Files

| File | Role |
|---|---|
| [app.py](app.py) | The Streamlit dashboard (entry point). |
| [data.py](data.py) | Data dispatcher — Angel One when `ANGEL_API_KEY` is set, else yfinance. Same interface either way. |
| [angel.py](angel.py) | Angel One SmartAPI backend — **read-only** (login, symbol resolver via `searchScrip`, live candles + LTP). No order calls anywhere. |
| [signals.py](signals.py) | Baseline signal: EMA9/21 + RSI + candlestick patterns → BUY/SELL/HOLD with plain-English reasons. |
| [screener.py](screener.py) | Scans a universe, ranks by today's move, attaches a signal + keeps histories for charts. |
| [universe.py](universe.py) | The Nifty 50 ticker list. |
| [swarm.py](swarm.py) | LLM swarm (Google Gemini free tier): `consult()` = technical analysts, `consult_sentiment()` = news-reaction crowd. |
| [news.py](news.py) | Best-effort free headlines (yfinance, then Google News RSS). Never raises. |
| [scoreboard.py](scoreboard.py) | Persistent prediction log + grading, tagged by source. |
| [cache.py](cache.py) | Disk cache of the last scan (leaderboard + chart histories). |
| [paper_engine.py](paper_engine.py) | Paper portfolio: cash, positions, simulated costs, P&L. |
| [alerts.py](alerts.py) | Optional free Telegram push. |

**Local state files** (auto-created, keep private): `paper_state.json` (trades),
`scoreboard.json` (edge log), `scan_cache.pkl` (last scan), `.env` (secrets).

---

## Setup

### 1. Configure credentials

Copy [.env.example](.env.example) to `.env` and fill in what you have:

```env
# Angel One SmartAPI (real-time data) — optional; without it you get delayed yfinance
ANGEL_API_KEY=...
ANGEL_CLIENT_CODE=...        # your Angel One login id
ANGEL_PIN=...               # login MPIN / password
ANGEL_TOTP_SECRET=...       # from https://smartapi.angelone.in/enable-totp (the base32 secret)

# LLM swarm — optional; free key at https://aistudio.google.com/apikey
GEMINI_API_KEY=...
# GEMINI_MODEL=gemini-2.0-flash   # optional override; otherwise it auto-picks a model your key allows
```

`.env` holds your real trading login — **never share or commit it.**

### 2. Install dependencies

This project's venv is invoked directly (its activation scripts aren't present).
From the project folder:

```cmd
venv\Scripts\python.exe -m pip install -r requirements.txt
```

> The project lives under `C:\Program Files\`, so if pip reports "Access is
> denied", run the command in a terminal opened **as Administrator**.

### 3. Run

```cmd
venv\Scripts\python.exe -m streamlit run app.py
```

Opens at `http://localhost:8501`.

> **Restart, don't just rerun, after editing a module** (`data.py`, `signals.py`,
> `swarm.py`, etc.). Streamlit caches imported modules; only `app.py` edits are
> picked up by a plain rerun. Stop with Ctrl+C and relaunch.

---

## Using it

1. Click **Scan Nifty 50** — ranks today's movers (~20–40s, cached afterwards).
2. For any stock: read the baseline signal + chart, hit **🐟 Ask the Swarm** for
   the analyst panel, or **📰 News Sentiment** for the crowd's reaction to news.
3. Paper-trade with the BUY/SELL buttons.
4. Come back over the next few days and click **Grade matured signals** in the
   **Edge Scoreboard** to see the hit-rate by source.

**The discipline:** scan + fire all three signal types on a few stocks for ~2–3
weeks, then read the scoreboard. A real edge needs to clear ~55% over 30+ graded
signals. If it doesn't, you learned that for free.

---

## Notes & caveats

- **Firewall-resilient data.** `angel.py` resolves symbols via the SmartAPI
  (`searchScrip`) rather than the big static instrument file, which corporate
  firewalls often block.
- **Gemini free tier is shared.** Swarm, sentiment, and the model fallback all
  draw on the same free quota. Heavy clicking → a clear "wait a minute" 429
  message. The swarm auto-tries several models to find one your key allows.
- **News can be sparse or off-topic** for some tickers — the "Headlines used"
  expander lets you judge the input before trusting the lean.
- **No Kelly, no auto-execution.** Size hints are deliberately small and
  qualitative; a vote count is not a calibrated probability.

---

## About "MiroFish"

The viral idea that inspired this (feed candles → a MiroFish swarm → auto buy/sell
with Kelly sizing) does not match what MiroFish actually is: a heavy, Python-only
**social-opinion simulation** engine that reads *news/scenarios*, simulates how
*people* react over many rounds, and outputs a *narrative report* — not price
predictions or buy/sell signals. The **📰 News Sentiment** swarm here captures
MiroFish's *legitimate* use case (crowd-reaction-to-news → sentiment) for ₹0,
with no Zep, no paid LLM, and no heavy install.

## Roadmap

1. **✅ Edge Scoreboard** — done; measure before trusting.
2. **Realtime ticks** — Angel One SmartWebSocket, inside the existing Python app
   (no rewrite). After there's edge data worth streaming for.
3. **Real MiroFish** — only if `sentiment` shows edge on the scoreboard: stand it
   up as a separate Docker service for occasional **news-catalyst** sentiment sims
   (needs a Zep key + a paid LLM key).

---

## Reminder

Paper trading is unregulated and risk-free; live automated trading in India is
not (algo orders require exchange registration and an Algo-ID via your broker).
Stay in paper until the **numbers**, not the hype, say otherwise. Not financial advice.
