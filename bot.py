import os, json, time, calendar
from datetime import datetime
from zoneinfo import ZoneInfo
import feedparser, requests

FEEDS = [
    "https://www.fxstreet.com/rss/news",
    "https://www.investing.com/rss/news_11.rss",
]
KEYWORDS = ["gold", "xau", "fed", "dollar", "usd", "inflation", "nfp", "powell", "oil"]
MAX_PER_RUN = 3
CAIRO = ZoneInfo("Africa/Cairo")

TG_TOKEN = os.environ["TG_TOKEN"]
TG_CHAT = os.environ["TG_CHAT"]
FB_PAGE_ID = os.environ["FB_PAGE_ID"]
FB_TOKEN = os.environ["FB_TOKEN"]


def load_seen():
    try:
        return set(json.load(open("seen.json")))
    except Exception:
        return None  # أول تشغيل


def translate(text):
    try:
        from deep_translator import GoogleTranslator
        return GoogleTranslator(source="auto", target="ar").translate(text)
    except Exception:
        return text


def send_tg(text):
    try:
        requests.post(
            f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage",
            data={"chat_id": TG_CHAT, "text": text},
            timeout=30,
        )
    except Exception as ex:
        print("TG error:", ex)


def send_fb(text):
    try:
        r = requests.post(
            f"https://graph.facebook.com/v19.0/{FB_PAGE_ID}/feed",
            data={"message": text, "access_token": FB_TOKEN},
            timeout=30,
        )
        if r.status_code != 200:
            print("FB error:", r.text)
    except Exception as ex:
        print("FB error:", ex)


def main():
    seen = load_seen()
    first_run = seen is None
    seen = seen or set()

    items = []
    for url in FEEDS:
        try:
            entries = feedparser.parse(url).entries
        except Exception as ex:
            print("Feed error:", url, ex)
            continue
        for e in entries:
            uid = e.get("id") or e.get("link")
            if uid and uid not in seen:
                items.append((uid, e))

    posted = 0
    for uid, e in items:
        seen.add(uid)
        if first_run:
            continue  # أول مرة: سجّل بس من غير نشر
        title = e.get("title", "")
        if posted >= MAX_PER_RUN:
            continue
        if not any(k in title.lower() for k in KEYWORDS):
            continue
        ts = e.get("published_parsed")
        if ts:
            when = datetime.fromtimestamp(calendar.timegm(ts), CAIRO)
        else:
            when = datetime.now(CAIRO)
        msg = (
            f"📰 {translate(title)}\n\n"
            f"🕒 {when:%I:%M %p} بتوقيت القاهرة\n"
            f"{e.get('link', '')}"
        )
        send_tg(msg)
        send_fb(msg)
        posted += 1
        time.sleep(2)

    json.dump(list(seen)[-2000:], open("seen.json", "w"))


if __name__ == "__main__":
    main()
