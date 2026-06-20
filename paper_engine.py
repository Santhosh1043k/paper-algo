"""
paper_engine.py
A simple, honest paper-trading broker. No real orders are placed anywhere.
It just tracks cash, positions, realistic costs, and a trade log, and saves
state to a JSON file so it survives restarts.

Costs are simulated so your paper P&L is not fantasy: intraday equity
brokerage is modelled as min(Rs.20, 0.03% of turnover). STT/exchange/GST
are approximated with a small extra bps. Tune COST_* for your segment.
"""
import json
import os
import datetime as dt

# --- crude cost model (intraday equity-ish). Tune for F&O separately. ---
BROKERAGE_FLAT = 20.0          # Rs per executed order, cap
BROKERAGE_PCT = 0.0003         # 0.03%
OTHER_CHARGES_BPS = 0.0010     # ~10 bps lumped (STT+exchange+GST+stamp), rough


def trade_cost(turnover: float) -> float:
    brokerage = min(BROKERAGE_FLAT, BROKERAGE_PCT * turnover)
    other = OTHER_CHARGES_BPS * turnover
    return round(brokerage + other, 2)


class PaperBroker:
    def __init__(self, starting_cash: float = 100000.0,
                 state_path: str = "paper_state.json"):
        self.state_path = state_path
        if os.path.exists(state_path):
            self._load()
        else:
            self.starting_cash = starting_cash
            self.cash = starting_cash
            self.positions = {}   # symbol -> {"qty": int, "avg_price": float}
            self.trades = []      # executed trade log
            self.total_costs = 0.0
            self._save()

    # ---------- persistence ----------
    def _load(self):
        with open(self.state_path) as f:
            d = json.load(f)
        self.starting_cash = d.get("starting_cash", d["cash"])
        self.cash = d["cash"]
        self.positions = d["positions"]
        self.trades = d["trades"]
        self.total_costs = d.get("total_costs", 0.0)

    def _save(self):
        with open(self.state_path, "w") as f:
            json.dump({
                "starting_cash": self.starting_cash,
                "cash": self.cash,
                "positions": self.positions,
                "trades": self.trades,
                "total_costs": self.total_costs,
            }, f, indent=2)

    # ---------- orders ----------
    def buy(self, symbol: str, qty: int, price: float, note: str = ""):
        turnover = qty * price
        cost = trade_cost(turnover)
        if turnover + cost > self.cash:
            return {"ok": False, "reason": "insufficient paper cash"}
        self.cash -= (turnover + cost)
        self.total_costs += cost
        pos = self.positions.get(symbol, {"qty": 0, "avg_price": 0.0})
        new_qty = pos["qty"] + qty
        pos["avg_price"] = (pos["avg_price"] * pos["qty"] + turnover) / new_qty
        pos["qty"] = new_qty
        self.positions[symbol] = pos
        self._record("BUY", symbol, qty, price, cost, note)
        return {"ok": True, "cost": cost}

    def sell(self, symbol: str, qty: int, price: float, note: str = ""):
        pos = self.positions.get(symbol)
        if not pos or pos["qty"] < qty:
            return {"ok": False, "reason": "not enough qty to sell"}
        turnover = qty * price
        cost = trade_cost(turnover)
        self.cash += (turnover - cost)
        self.total_costs += cost
        realized = (price - pos["avg_price"]) * qty - cost
        pos["qty"] -= qty
        if pos["qty"] == 0:
            del self.positions[symbol]
        else:
            self.positions[symbol] = pos
        self._record("SELL", symbol, qty, price, cost, note, realized=realized)
        return {"ok": True, "cost": cost, "realized": round(realized, 2)}

    def _record(self, side, symbol, qty, price, cost, note, realized=None):
        self.trades.append({
            "time": dt.datetime.now().isoformat(timespec="seconds"),
            "side": side, "symbol": symbol, "qty": qty,
            "price": round(price, 2), "cost": cost,
            "realized": None if realized is None else round(realized, 2),
            "note": note,
        })
        self._save()

    # ---------- valuation ----------
    def unrealized(self, prices: dict):
        out = {}
        for s, p in self.positions.items():
            ltp = prices.get(s, p["avg_price"])
            out[s] = {
                "qty": p["qty"], "avg": round(p["avg_price"], 2), "ltp": ltp,
                "pnl": round((ltp - p["avg_price"]) * p["qty"], 2),
            }
        return out

    def holdings_value(self, prices: dict):
        return sum(p["qty"] * prices.get(s, p["avg_price"])
                   for s, p in self.positions.items())

    def equity(self, prices: dict):
        return round(self.cash + self.holdings_value(prices), 2)

    def realized_pnl(self):
        return round(sum(t["realized"] for t in self.trades
                         if t["realized"] is not None), 2)

    def reset(self):
        if os.path.exists(self.state_path):
            os.remove(self.state_path)
        self.__init__(self.starting_cash, self.state_path)
