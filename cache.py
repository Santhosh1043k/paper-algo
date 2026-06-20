"""
cache.py
Tiny on-disk cache for the last Nifty-50 scan (leaderboard + chart histories),
so it survives app restarts and browser reloads -- no need to re-scan every time.
Saved to scan_cache.pkl in the project folder.
"""
import os
import pickle

PATH = "scan_cache.pkl"


def save(summary_df, histories, scan_time) -> None:
    try:
        with open(PATH, "wb") as f:
            pickle.dump({"summary": summary_df,
                         "histories": histories,
                         "time": scan_time}, f)
    except Exception:
        pass            # caching is best-effort; never break the app over it


def load():
    """Return {summary, histories, time} from the last scan, or None."""
    if not os.path.exists(PATH):
        return None
    try:
        with open(PATH, "rb") as f:
            return pickle.load(f)
    except Exception:
        return None
