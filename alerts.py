"""
alerts.py
Free push alerts via Telegram. Optional -- if env vars are unset, it silently
no-ops so the app still runs.

Setup (2 minutes, free):
  1. In Telegram, message @BotFather -> /newbot -> copy the bot token.
  2. Message your new bot once (say "hi").
  3. Open https://api.telegram.org/bot<TOKEN>/getUpdates -> find your chat id.
  4. export TELEGRAM_TOKEN=... and TELEGRAM_CHAT_ID=...  (or set in app sidebar)
"""
import os
import urllib.parse
import urllib.request


def send_alert(message: str, token: str = None, chat_id: str = None) -> bool:
    token = token or os.getenv("TELEGRAM_TOKEN")
    chat_id = chat_id or os.getenv("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        return False  # not configured -> silent no-op
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    data = urllib.parse.urlencode({"chat_id": chat_id, "text": message}).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data),
                                    timeout=5) as r:
            return r.status == 200
    except Exception:
        return False
