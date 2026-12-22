import os, sys, json, requests
from datetime import datetime
from zoneinfo import ZoneInfo

CAIRO = ZoneInfo("Africa/Cairo")
URL = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
STATE_FILE = "state.json"
CACHE_FILE = "calendar_cache.json"
CACHE_TTL_SECONDS = 3 * 3600
TG_TOKEN = os.environ["TG_TOKEN"]
TG_CHAT = os.environ["TG_CHAT"]

DAYS = ["الاتنين", "التلات", "الأربع", "الخميس", "الجمعة", "السبت", "الأحد"]
ICON = {"High": "🔴", "Medium": "🟠", "Low": "🟡"}


def send(text):
    try:
        r = requests.post(
            f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage",
            data={"chat_id": TG_CHAT, "text": text},
            timeout=30,
        )
        data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        if r.status_code != 200 or not data.get("ok"):
            print(f"TG error ({r.status_code}):", r.text)
            return False
        return True
    except Exception as ex:
        print("TG error:", ex)
        return False


def load_state():
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return []
    except Exception as ex:
        print("State load error:", ex)
        return []


def save_state(sent):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(sorted(sent)[-600:], f, ensure_ascii=False)


def load_cache():
    try:
        with open(CACHE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return None
    except Exception as ex:
        print("Cache load error:", ex)
        return None


def save_cache(data, now):
    with open(CACHE_FILE, "w", encoding="utf-8") as f:
        json.dump({"fetched_at": now.isoformat(), "data": data}, f, ensure_ascii=False)


def parse_events(data):
    out = []
    for e in data:
        if e.get("country") != "USD" or e.get("impact") not in ICON:
            continue
        out.append({
            "id": f"{e['date']}|{e['title']}",
            "title": e["title"],
            "impact": e["impact"],
            "time": datetime.fromisoformat(e["date"]).astimezone(CAIRO),
            "forecast": e.get("forecast") or "-",
            "previous": e.get("previous") or "-",
            "actual": e.get("actual") or "",
        })
    return sorted(out, key=lambda x: x["time"])


def get_events(now):
    cache = load_cache()
    if cache and cache.get("fetched_at") and isinstance(cache.get("data"), list):
        fetched_at = datetime.fromisoformat(cache["fetched_at"]).astimezone(CAIRO)
        age = (now - fetched_at).total_seconds()
        same_week = fetched_at.isocalendar()[:2] == now.isocalendar()[:2]
        if same_week and 0 <= age < CACHE_TTL_SECONDS:
            return parse_events(cache["data"])

    try:
        r = requests.get(URL, timeout=30, headers={"User-Agent": "NewsBot/1.0"})
        r.raise_for_status()
        data = r.json()
        save_cache(data, now)
        return parse_events(data)
    except Exception as ex:
        if cache and isinstance(cache.get("data"), list):
            print("Feed fetch error, using cached events:", ex)
            return parse_events(cache["data"])
        raise


def line(e):
    return f"{ICON[e['impact']]} {e['time']:%I:%M %p} - {e['title']}"


def main():
    sent = set(load_state())
    now = datetime.now(CAIRO)
    events = get_events(now)
    today = now.date()
    failed = False

    key = f"week:{today}"
    if now.weekday() == 0 and now.hour >= 8 and key not in sent and events:
        msg = "📊 أخبار الدولار هذا الأسبوع (بتوقيت القاهرة)\n"
        last = None
        for e in events:
            if e["time"].date() != last:
                last = e["time"].date()
                msg += f"\n📅 {DAYS[last.weekday()]} {last:%d/%m}\n"
            msg += line(e) + "\n"
        if send(msg):
            sent.add(key)
        else:
            failed = True

    key = f"day:{today}"
    todays = [e for e in events if e["time"].date() == today]
    if now.hour >= 8 and key not in sent:
        if todays:
            msg = "📅 أخبار الدولار النهاردة (بتوقيت القاهرة)\n\n" + "\n".join(line(e) for e in todays)
            if send(msg):
                sent.add(key)
            else:
                failed = True
        else:
            sent.add(key)

    for e in events:
        mins = (e["time"] - now).total_seconds() / 60

        k = f"pre:{e['id']}"
        if 0 < mins <= 20 and k not in sent:
            mins_left = max(1, round(mins))
            msg = (
                f"⏰ بعد {mins_left} دقيقة تقريباً\n{line(e)}\n"
                f"التوقع: {e['forecast']} | السابق: {e['previous']}"
            )
            if send(msg):
                sent.add(k)
            else:
                failed = True

        k = f"res:{e['id']}"
        if -180 < mins < 0 and e["actual"] and k not in sent:
            msg = (
                f"✅ نتيجة الخبر\n{ICON[e['impact']]} {e['title']}\n\n"
                f"الفعلي: {e['actual']}\nالتوقع: {e['forecast']}\n"
                f"السابق: {e['previous']}"
            )
            if send(msg):
                sent.add(k)
            else:
                failed = True

    save_state(sent)
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
