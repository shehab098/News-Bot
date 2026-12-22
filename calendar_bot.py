import os, json, requests
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

CAIRO = ZoneInfo("Africa/Cairo")
URL = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
TG_TOKEN = os.environ["TG_TOKEN"]
TG_CHAT = os.environ["TG_CHAT"]
FB_PAGE_ID = os.environ["FB_PAGE_ID"]
FB_TOKEN = os.environ["FB_TOKEN"]

DAYS = ["الاتنين", "التلات", "الأربع", "الخميس", "الجمعة", "السبت", "الأحد"]
ICON = {"High": "🔴", "Medium": "🟠"}
14: ICON = {"High": "🔴", "Medium": "🟠", "Low": "🟡"})

def send(text, fb=True):
    try:
        requests.post(f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage",
                      data={"chat_id": TG_CHAT, "text": text}, timeout=30)
    except Exception as ex:
        print("TG error:", ex)
    if fb:
        try:
            r = requests.post(f"https://graph.facebook.com/v19.0/{FB_PAGE_ID}/feed",
                              data={"message": text, "access_token": FB_TOKEN}, timeout=30)
            if r.status_code != 200:
                print("FB error:", r.text)
        except Exception as ex:
            print("FB error:", ex)


def load_state():
    try:
        return json.load(open("state.json"))
    except Exception:
        return []


def get_events():
    data = requests.get(URL, timeout=30).json()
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


def line(e):
    return f"{ICON[e['impact']]} {e['time']:%I:%M %p} - {e['title']}"


def main():
    sent = set(load_state())
    now = datetime.now(CAIRO)
    events = get_events()
    today = now.date()

    # ملخص الأسبوع: الاتنين الصبح
    key = f"week:{today}"
    if now.weekday() == 0 and now.hour >= 8 and key not in sent and events:
        msg = "📊 أخبار الدولار هذا الأسبوع (بتوقيت القاهرة)\n"
        last = None
        for e in events:
            if e["time"].date() != last:
                last = e["time"].date()
                msg += f"\n📅 {DAYS[last.weekday()]} {last:%d/%m}\n"
            msg += line(e) + "\n"
        send(msg)
        sent.add(key)

    # أخبار النهاردة: كل يوم الصبح
    key = f"day:{today}"
    todays = [e for e in events if e["time"].date() == today]
    if now.hour >= 8 and key not in sent:
        if todays:
            send("📅 أخبار الدولار النهاردة (بتوقيت القاهرة)\n\n"
                 + "\n".join(line(e) for e in todays))
        sent.add(key)

    for e in events:
        mins = (e["time"] - now).total_seconds() / 60

        # تنبيه قبل الخبر
        k = f"pre:{e['id']}"
        if 0 < mins <= 20 and k not in sent:
            send(f"⏰ بعد {int(mins)} دقيقة تقريباً\n{line(e)}\n"
                 f"التوقع: {e['forecast']} | السابق: {e['previous']}", fb=False)
            sent.add(k)

        # النتيجة بعد الخبر
        k = f"res:{e['id']}"
        if mins < 0 and mins > -180 and e["actual"] and k not in sent:
            send(f"✅ نتيجة الخبر\n{ICON[e['impact']]} {e['title']}\n\n"
                 f"الفعلي: {e['actual']}\nالتوقع: {e['forecast']}\n"
                 f"السابق: {e['previous']}")
            sent.add(k)

    json.dump(sorted(sent)[-600:], open("state.json", "w"))


if __name__ == "__main__":
    main()
