import os
import requests
from datetime import datetime
from zoneinfo import ZoneInfo

CAIRO = ZoneInfo("Africa/Cairo")
URL = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
TOKEN = os.environ["BOT_TOKEN"]
CHAT_ID = os.environ.get("CHAT_ID", "@UUUvrx")

def main():
    events = requests.get(URL, timeout=30).json()
    today = datetime.now(CAIRO).date()
    lines = []
    for e in events:
        if e.get("country") != "USD" or e.get("impact") not in ("High", "Medium"):
            continue
        t = datetime.fromisoformat(e["date"]).astimezone(CAIRO)
        if t.date() != today:
            continue
        icon = "🔴" if e["impact"] == "High" else "🟠"
        lines.append(f"{icon} {t:%I:%M %p} - {e['title']}")
    if not lines:
        return
    text = "📅 أخبار الدولار اليوم (بتوقيت القاهرة)\n\n" + "\n".join(lines)
    requests.post(
        f"https://api.telegram.org/bot{TOKEN}/sendMessage",
        data={"chat_id": CHAT_ID, "text": text},
        timeout=30,
    )

if __name__ == "__main__":
    main()
