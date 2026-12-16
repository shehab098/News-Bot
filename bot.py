import os, re, json, requests, feedparser
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from deep_translator import GoogleTranslator

# ====== إعدادات (عدّل اللي يناسبك) ======
FEEDS = [
    "https://www.fxstreet.com/rss/news",
    "https://www.investing.com/rss/news_11.rss",
]  # اتأكد إن اللينكات شغالة، وضيف/شيل مصادر براحتك
KEYWORDS = ["gold", "xau", "fed", "fomc", "powell", "cpi", "nfp",
            "inflation", "dollar", "treasury", "yields"]
FB_KEYWORDS = ["fomc", "powell", "cpi", "nfp", "fed"]  # الأخبار المهمة بس لفيسبوك
MAX_TG_PER_RUN = 5
MAX_FB_PER_RUN = 1
SEEN_FILE = "seen.json"
GRAPH = os.environ.get("GRAPH_VERSION", "v21.0")  # راجع آخر نسخة في دوكيومنتيشن فيسبوك

TG_TOKEN = os.environ["TG_TOKEN"]
TG_CHAT = os.environ["TG_CHAT"]            # مثال: @your_channel
FB_PAGE = os.environ.get("FB_PAGE_ID")
FB_TOKEN = os.environ.get("FB_TOKEN")


def match(text, words):
    pattern = r"\b(" + "|".join(map(re.escape, words)) + r")\b"
    return re.search(pattern, text.lower()) is not None


def translate(text):
    try:
        return GoogleTranslator(source="en", target="ar").translate(text)
    except Exception:
        return text


def send_tg(text):
    r = requests.post(
        f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage",
        data={"chat_id": TG_CHAT, "text": text},
        timeout=20,
    )
    print("TG:", r.status_code, r.text[:200])


def post_fb(text, link):
    if not (FB_PAGE and FB_TOKEN):
        return
    requests.post(
        f"https://graph.facebook.com/{GRAPH}/{FB_PAGE}/feed",
        data={"message": text, "link": link, "access_token": FB_TOKEN},
        timeout=20,
    )


# ====== مواعيد الجلسات (بتتظبط لوحدها مع التوقيت الصيفي) ======
SESSIONS = [
    ("سيدني 🇦🇺", "Australia/Sydney", 10, 0),
    ("طوكيو 🇯🇵", "Asia/Tokyo", 9, 0),
    ("لندن 🇬🇧", "Europe/London", 8, 0),
    ("البورصة الأمريكية 🇺🇸", "America/New_York", 9, 30),
]  # (الاسم، المنطقة الزمنية، ساعة الافتتاح، الدقيقة) بالتوقيت المحلي للجلسة
SESSION_ALERT_MIN = 20  # يبعت لو الجلسة هتفتح خلال 20 دقيقة (GitHub بيتأخر أحيانًا)
SHOW_TZ = ZoneInfo("Africa/Cairo")


def cairo_time(dt):
    t = dt.astimezone(SHOW_TZ)
    return t.strftime("%I:%M ") + ("ص" if t.hour < 12 else "م")


def check_sessions(seen):
    now = datetime.now(ZoneInfo("UTC"))
    for name, tz, hour, minute in SESSIONS:
        local = now.astimezone(ZoneInfo(tz))
        opening = local.replace(hour=hour, minute=minute, second=0, microsecond=0)
        mins = (opening - local).total_seconds() / 60
        if opening.weekday() >= 5 or not (0 < mins <= SESSION_ALERT_MIN):
            continue
        key = f"session:{opening.date()}:{name}"
        if key in seen:
            continue
        seen.add(key)
        cairo = cairo_time(opening)
        send_tg(
            f"⏰ باقي حوالي {round(mins)} دقيقة على افتتاح جلسة {name}\n"
            f"🕐 الساعة {cairo} بتوقيت القاهرة\n"
            f"⚡ السيولة والحركة غالبًا بتزيد مع الافتتاح"
        )


# ====== تأثير الجلسة على الدهب بعد الافتتاح ======
PRICE_URL = "https://query1.finance.yahoo.com/v8/finance/chart/GC=F?interval=5m&range=2d"
AFTER_WINDOW = (25, 50)  # يبعت لو عدّى على الافتتاح من 25 لـ 50 دقيقة


def gold_move_since(open_dt):
    try:
        resp = requests.get(PRICE_URL, headers={"User-Agent": "Mozilla/5.0"}, timeout=20)
        res = resp.json()["chart"]["result"][0]
        ts = res["timestamp"]
        q = res["indicators"]["quote"][0]
    except Exception:
        return None
    start = open_dt.timestamp()
    rows = [
        (t, o, h, l, c)
        for t, o, h, l, c in zip(ts, q["open"], q["high"], q["low"], q["close"])
        if t >= start and None not in (o, h, l, c)
    ]
    if len(rows) < 2:
        return None
    return rows[0][1], rows[-1][4], max(x[2] for x in rows), min(x[3] for x in rows)


def check_after_open(seen):
    now = datetime.now(ZoneInfo("UTC"))
    for name, tz, hour, minute in SESSIONS:
        local = now.astimezone(ZoneInfo(tz))
        opening = local.replace(hour=hour, minute=minute, second=0, microsecond=0)
        since = (local - opening).total_seconds() / 60
        if opening.weekday() >= 5 or not (AFTER_WINDOW[0] <= since <= AFTER_WINDOW[1]):
            continue
        key = f"after:{opening.date()}:{name}"
        if key in seen:
            continue
        data = gold_move_since(opening)
        if not data:
            continue  # لو فشل يحاول تاني في التشغيلة الجاية
        seen.add(key)
        first_open, last, high, low = data
        change = last - first_open
        pct = change / first_open * 100
        arrow = "🟢" if change >= 0 else "🔴"
        send_tg(
            f"📊 الدهب بعد افتتاح جلسة {name} بحوالي {round(since)} دقيقة\n"
            f"🕐 الافتتاح {cairo_time(opening)} بتوقيت القاهرة\n"
            f"{arrow} {change:+.1f}$ ({pct:+.2f}%)\n"
            f"من {first_open:.1f} إلى {last:.1f}\n"
            f"⬆️ الأعلى {high:.1f} | ⬇️ الأقل {low:.1f}\n"
            f"(أسعار تقريبية من عقود الدهب الآجلة)"
        )


# ====== تقويم الأخبار الاقتصادية (أمريكا) ======
CAL_URL = "https://nfs.faireconomy.media/ff_calendar_thisweek.xml"
FEED_TZ = ZoneInfo("UTC")  # لو ميعاد الأخبار طالع غلط ساعة أو أكتر، غيّر المنطقة دي
DAYS_AR = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"]
STARS = {"High": "🔴🔴🔴", "Medium": "🟡🟡"}
PRE_MIN = 20             # تنبيه قبل الخبر لو فاضل 20 دقيقة أو أقل
POST_WINDOW = (10, 45)   # النتيجة بعد الخبر بـ 10 لـ 45 دقيقة
ARABIC_TITLES = {
    "CPI": "مؤشر أسعار المستهلكين", "PPI": "مؤشر أسعار المنتجين",
    "GDP": "الناتج المحلي الإجمالي", "Non-Farm": "الوظائف خارج القطاع الزراعي",
    "Nonfarm": "الوظائف خارج القطاع الزراعي", "Unemployment": "معدل البطالة",
    "Jobless": "طلبات إعانة البطالة", "Interest Rate": "قرار الفائدة",
    "Retail Sales": "مبيعات التجزئة", "PCE": "مؤشر نفقات الاستهلاك الشخصي",
    "PMI": "مؤشر مديري المشتريات", "Trade Balance": "الميزان التجاري",
    "Durable Goods": "طلبات السلع المعمرة", "Consumer Confidence": "ثقة المستهلك",
    "FOMC": "بيان الفيدرالي", "Fed": "الفيدرالي", "Housing": "بيانات الإسكان",
    "ISM": "مؤشر ISM", "ADP": "وظائف ADP", "Powell": "تصريحات باول",
}


def translate_title(title):
    for key, val in ARABIC_TITLES.items():
        if key.lower() in title.lower():
            return f"{val} ({title})"
    return title


def num(s):
    try:
        return float(re.sub(r"[^\d.\-]", "", s or ""))
    except ValueError:
        return None


def load_events():
    try:
        resp = requests.get(CAL_URL, headers={"User-Agent": "Mozilla/5.0"}, timeout=20)
        root = ET.fromstring(resp.content)
    except Exception:
        return []
    events = []
    for ev in root.findall("event"):
        impact = ev.findtext("impact", "")
        if ev.findtext("country", "") != "USD" or impact not in STARS:
            continue
        date_s = (ev.findtext("date") or "").strip()
        time_s = (ev.findtext("time") or "").strip().lower()
        try:
            dt = datetime.strptime(f"{date_s} {time_s}", "%m-%d-%Y %I:%M%p").replace(tzinfo=FEED_TZ)
        except ValueError:
            continue  # أخبار من غير ميعاد محدد
        title = (ev.findtext("title") or "").strip()
        events.append({
            "title": title,
            "ar": translate_title(title),
            "impact": impact,
            "dt": dt,
            "forecast": (ev.findtext("forecast") or "").strip(),
            "previous": (ev.findtext("previous") or "").strip(),
            "actual": (ev.findtext("actual") or "").strip(),
        })
    return sorted(events, key=lambda x: x["dt"])


def event_line(e):
    return (
        f"{STARS[e['impact']]} {cairo_time(e['dt'])} | {e['ar']}\n"
        f"   توقع: {e['forecast'] or '-'} | سابق: {e['previous'] or '-'}"
    )


def send_long(text):
    chunk = ""
    for block in text.split("\n\n"):
        if chunk and len(chunk) + len(block) > 3500:
            send_tg(chunk.strip())
            chunk = ""
        chunk += block + "\n\n"
    if chunk.strip():
        send_tg(chunk.strip())


def result_message(e, since):
    lines = [f"✅ نتيجة {e['ar']}", STARS[e["impact"]]]
    f, p = e["forecast"] or "-", e["previous"] or "-"
    if e["actual"]:
        a, fc = num(e["actual"]), num(e["forecast"])
        note = ""
        if a is not None and fc is not None:
            note = " (أعلى من التوقع)" if a > fc else " (أقل من التوقع)" if a < fc else " (مطابق للتوقع)"
        lines.append(f"الفعلي: {e['actual']}{note}\nالتوقع: {f} | السابق: {p}")
    else:
        lines.append(f"التوقع: {f} | السابق: {p}\n(الرقم الفعلي مش متاح في المصدر المجاني)")
    data = gold_move_since(e["dt"])
    if data:
        o, last, hi, lo = data
        ch = last - o
        lines.append(
            f"\n{'🟢' if ch >= 0 else '🔴'} الدهب بعد الخبر بحوالي {round(since)} دقيقة: "
            f"{ch:+.1f}$ ({ch / o * 100:+.2f}%)\nمن {o:.1f} إلى {last:.1f} | ⬆️ {hi:.1f} ⬇️ {lo:.1f}"
        )
    return "\n".join(lines)


def check_calendar(seen):
    now = datetime.now(ZoneInfo("UTC"))
    now_c = now.astimezone(SHOW_TZ)
    events = load_events()
    if not events:
        return

    # 1) ملخص الأسبوع: أول تشغيلة يوم الاتنين الصبح
    iso = now_c.isocalendar()
    wkey = f"week:{iso[0]}-W{iso[1]}"
    if now_c.weekday() == 0 and 8 <= now_c.hour < 14 and wkey not in seen:
        seen.add(wkey)
        days = {}
        for e in events:
            days.setdefault(e["dt"].astimezone(SHOW_TZ).date(), []).append(e)
        text = "📅 أخبار الأسبوع (أمريكا - تأثير عالي ومتوسط)\n\n"
        for d in sorted(days):
            text += f"{DAYS_AR[d.weekday()]} {d.day}/{d.month}\n"
            text += "\n".join(event_line(e) for e in days[d]) + "\n\n"
        send_long(text + "🕐 بتوقيت القاهرة")

    # 2) أخبار اليوم: كل صباح (أيام الأسبوع)
    dkey = f"day:{now_c.date()}"
    if now_c.weekday() < 5 and 8 <= now_c.hour < 14 and dkey not in seen:
        seen.add(dkey)
        today = [e for e in events if e["dt"].astimezone(SHOW_TZ).date() == now_c.date()]
        if today:
            send_tg("🗓 أخبار النهارده\n\n" + "\n".join(event_line(e) for e in today) + "\n\n🕐 بتوقيت القاهرة")

    for e in events:
        mins = (e["dt"] - now).total_seconds() / 60
        base = f"{e['dt'].isoformat()}:{e['title']}"

        # 3) قبل الخبر
        if 0 < mins <= PRE_MIN and f"pre:{base}" not in seen:
            seen.add(f"pre:{base}")
            send_tg(
                f"⏰ باقي حوالي {round(mins)} دقيقة على خبر مهم\n\n"
                f"{STARS[e['impact']]} {e['ar']}\n"
                f"🕐 {cairo_time(e['dt'])} بتوقيت القاهرة\n"
                f"توقع: {e['forecast'] or '-'} | سابق: {e['previous'] or '-'}"
            )

        # 4) بعد الخبر: النتيجة + حركة الدهب
        since = -mins
        if POST_WINDOW[0] <= since <= POST_WINDOW[1] and f"post:{base}" not in seen:
            if not e["actual"] and since < 25:
                continue  # يستنى الرقم الفعلي يظهر في المصدر
            seen.add(f"post:{base}")
            send_tg(result_message(e, since))


def main():
    first_run = not os.path.exists(SEEN_FILE)
    seen = set(json.load(open(SEEN_FILE))) if not first_run else set()
    tg_count = fb_count = 0
    check_sessions(seen)
    check_after_open(seen)
    check_calendar(seen)

    for url in FEEDS:
        for e in feedparser.parse(url).entries[:15]:
            link = e.get("link", "")
            if not link or link in seen:
                continue
            seen.add(link)
            if first_run:
                continue  # أول تشغيل: يسجّل القديم من غير ما يبعته
            title = e.get("title", "")
            body = f"{title} {e.get('summary', '')}"
            if not match(body, KEYWORDS) or tg_count >= MAX_TG_PER_RUN:
                continue
            pub = e.get("published_parsed")
            when = ""
            if pub:
                when = f"🕐 {cairo_time(datetime(*pub[:6], tzinfo=ZoneInfo('UTC')))} بتوقيت القاهرة\n"
            msg = f"📰 {translate(title)}\n\n{title}\n\n{when}{link}"
            send_tg(msg)
            tg_count += 1
            if match(body, FB_KEYWORDS) and fb_count < MAX_FB_PER_RUN:
                post_fb(f"📰 {translate(title)}", link)
                fb_count += 1

    cutoff = (datetime.now(ZoneInfo("UTC")) - timedelta(days=14)).strftime("%Y-%m-%d")

    def keep(k):
        m = re.search(r"\d{4}-\d{2}-\d{2}", k)
        return not m or m.group(0) >= cutoff

    links = sorted(k for k in seen if k.startswith("http"))[-2000:]
    others = [k for k in seen if not k.startswith("http") and keep(k)]
    json.dump(links + others, open(SEEN_FILE, "w"))


if __name__ == "__main__":
    main()
