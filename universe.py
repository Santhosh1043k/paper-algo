"""
universe.py
Stock universes to screen. Tickers are in yfinance/.NS form so BOTH data
backends (Angel One and yfinance) understand them -- angel.py strips the
suffix and resolves via searchScrip, yfinance uses it directly.

Index constituents drift over time; update NIFTY_50 if the index is
reconstituted. (Educational tool -- an out-of-date name just gets skipped.)
"""

NIFTY_50 = [
    "RELIANCE.NS", "HDFCBANK.NS", "ICICIBANK.NS", "INFY.NS", "TCS.NS",
    "ITC.NS", "LT.NS", "KOTAKBANK.NS", "AXISBANK.NS", "SBIN.NS",
    "BHARTIARTL.NS", "BAJFINANCE.NS", "HINDUNILVR.NS", "ASIANPAINT.NS", "MARUTI.NS",
    "SUNPHARMA.NS", "TITAN.NS", "ULTRACEMCO.NS", "NESTLEIND.NS", "WIPRO.NS",
    "ONGC.NS", "NTPC.NS", "POWERGRID.NS", "M&M.NS", "TATAMOTORS.NS",
    "TATASTEEL.NS", "JSWSTEEL.NS", "ADANIENT.NS", "ADANIPORTS.NS", "COALINDIA.NS",
    "BAJAJFINSV.NS", "HCLTECH.NS", "GRASIM.NS", "DRREDDY.NS", "CIPLA.NS",
    "BPCL.NS", "BRITANNIA.NS", "DIVISLAB.NS", "EICHERMOT.NS", "HEROMOTOCO.NS",
    "HINDALCO.NS", "INDUSINDBK.NS", "APOLLOHOSP.NS", "BAJAJ-AUTO.NS", "SBILIFE.NS",
    "HDFCLIFE.NS", "TECHM.NS", "TATACONSUM.NS", "LTIM.NS", "SHRIRAMFIN.NS",
]
