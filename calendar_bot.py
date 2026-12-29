import os, re, sys, json, requests
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

CAIRO = ZoneInfo("Africa/Cairo")
URL = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
TV_URL = "https://economic-calendar.tradingview.com/events"
STATE_FILE = "state.json"
CACHE_FILE = "calendar_cache.json"
CACHE_TTL_SECONDS = 3 * 3600
RESULT_WINDOW_MINUTES = 180
TG_TOKEN = os.environ["TG_TOKEN"]
TG_CHAT = os.environ["TG_CHAT"]

DAYS = ["الاتنين", "التلات", "الأربع", "الخميس", "الجمعة", "السبت", "الأحد"]
# نجمتين وتلات نجوم فقط (بدون أخبار النجمة الواحدة Low)
ICON = {"High": "🔴", "Medium": "🟠"}

# ربط أسماء ForexFactory بأسماء TradingView الشائعة
TV_ALIASES = {
    "core pce price index m/m": "core pce price index mom",
    "core pce price index y/y": "core pce price index yoy",
    "final gdp q/q": "gdp growth rate qoq final",
    "prelim gdp q/q": "gdp growth rate qoq prelim",
    "advance gdp q/q": "gdp growth rate qoq adv",
    "final gdp price index q/q": "gdp price index qoq final",
    "cb consumer confidence": "cb consumer confidence",
    "core durable goods orders m/m": "durable goods orders ex transp mom",
    "core retail sales m/m": "retail sales ex autos mom",
    "retail sales m/m": "retail sales mom",
    "unemployment claims": "initial jobless claims",
    "non-farm employment change": "non farm payrolls",
    "adp non-farm employment change": "adp employment change",
    "federal funds rate": "fed interest rate decision",
    "cpi m/m": "inflation rate mom",
    "core cpi m/m": "core inflation rate mom",
    "cpi y/y": "inflation rate yoy",
    "core cpi y/y": "core inflation rate yoy",
    "ppi m/m": "ppi mom",
    "core ppi m/m": "core ppi mom",
    "average hourly earnings m/m": "average hourly earnings mom",
    "unemployment rate": "unemployment rate",
    "ism manufacturing pmi": "ism manufacturing pmi",
    "ism services pmi": "ism services pmi",
    "jolts job openings": "jolts job openings",
    "prelim uom consumer sentiment": "michigan consumer sentiment prelim",
    "revised uom consumer sentiment": "michigan consumer sentiment final",
    "existing home sales": "existing home sales",
    "new home sales": "new home sales",
    "building permits": "building permits",
    "pending home sales m/m": "pending home sales mom",
    "empire state manufacturing index": "ny empire state manufacturing index",
    "philly fed manufacturing index": "philadelphia fed manufacturing index",
}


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


def _state_sort_key(k):
    m = re.search(r"(\d{4}-\d{2}-\d{2})", k)
    return (m.group(1) if m else "0000-00-00", k)


def save_state(sent):
    # احذف أقدم التواريخ فقط حتى لا تُحذف مفاتيح اليوم الحالي أبداً
    kept = sorted(set(sent), key=_state_sort_key)[-600:]
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(sorted(kept), f, ensure_ascii=False)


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


def norm_text(s):
    s = (s or "").lower()
    s = s.replace("m/m", " mom ").replace("q/q", " qoq ").replace("y/y", " yoy ")
    s = s.replace("non-farm", "non farm").replace("nonfarm", "non farm")
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    return " ".join(s.split())


def format_tv_value(val, unit=None, scale=None):
    if val is None or val == "":
        return ""
    if isinstance(val, float) and val.is_integer():
        val_str = str(int(val))
    else:
        val_str = str(val)
    scale_str = scale or ""
    unit_str = unit or ""
    if unit_str == "$":
        return f"${val_str}{scale_str}"
    return f"{val_str}{scale_str}{unit_str}"


def fetch_tv_events(start_dt, end_dt):
    params = {
        "from": start_dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
        "to": end_dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
        "countries": "US",
    }
    headers = {
        "Origin": "https://www.tradingview.com",
        "Referer": "https://www.tradingview.com/",
        "User-Agent": "Mozilla/5.0",
    }
    r = requests.get(TV_URL, params=params, headers=headers, timeout=20)
    r.raise_for_status()
    return r.json().get("result", [])


def match_tv_actual(ff_ev, tv_events):
    ff_raw = ff_ev["title"].strip().lower()
    alias = TV_ALIASES.get(ff_raw)
    ff_norm = norm_text(ff_ev["title"])
    ff_tokens = set(ff_norm.split())
    ff_ts = ff_ev["time"].timestamp()

    periods = {"mom", "qoq", "yoy"}
    ff_periods = ff_tokens & periods
    ff_is_core = "core" in ff_tokens
    ff_is_price_idx = "price" in ff_tokens and "index" in ff_tokens
    ff_stages = ff_tokens & {"final", "prelim", "preliminary", "advance", "adv"}

    near = []
    for tv in tv_events:
        if tv.get("actual") is None or not tv.get("date"):
            continue
        tv_ts = datetime.fromisoformat(tv["date"].replace("Z", "+00:00")).timestamp()
        if abs(tv_ts - ff_ts) > 180:
            continue
        near.append(tv)

    if not near:
        return None

    # 1) تطابق مباشر بالاسم المعرّف مسبقاً
    if alias:
        for tv in near:
            if norm_text(tv.get("title")) == alias:
                return tv

    # 2) تطابق ذكي مع قيود صارمة لمنع خلط الأخبار المتشابهة
    best_tv = None
    best_score = 0.0
    for tv in near:
        tv_norm = norm_text(tv.get("title"))
        tv_tokens = set(tv_norm.split())
        if ff_periods and (tv_tokens & periods) and not (ff_periods & tv_tokens):
            continue
        tv_is_core = "core" in tv_tokens or "ex" in tv_tokens
        if ff_is_core != tv_is_core:
            continue
        tv_is_price_idx = "price" in tv_tokens and "index" in tv_tokens
        if ff_is_price_idx != tv_is_price_idx:
            continue
        if ff_stages and (tv_tokens & {"final", "prelim", "preliminary", "advance", "adv"}) and not (ff_stages & tv_tokens):
            continue
        overlap = len(ff_tokens & tv_tokens) / max(1, len(ff_tokens | tv_tokens))
        if overlap > best_score:
            best_score = overlap
            best_tv = tv

    return best_tv if best_score >= 0.65 else None


def enrich_actuals(events, now, sent):
    pending = []
    for e in events:
        mins = (e["time"] - now).total_seconds() / 60
        k = f"res:{e['id']}"
        if -RESULT_WINDOW_MINUTES < mins <= 0 and not e["actual"] and k not in sent:
            pending.append(e)

    if not pending:
        return

    start_dt = min(e["time"] for e in pending) - timedelta(minutes=5)
    end_dt = max(e["time"] for e in pending) + timedelta(minutes=5)
    try:
        tv_events = fetch_tv_events(start_dt, end_dt)
    except Exception as ex:
        print("TV actuals fetch error:", ex)
        return

    for e in pending:
        tv = match_tv_actual(e, tv_events)
        if not tv:
            continue
        actual_str = format_tv_value(tv.get("actual"), tv.get("unit"), tv.get("scale"))
        if not actual_str:
            continue
        e["actual"] = actual_str
        # احتفظ بالتوقع/السابق من ForexFactory، ولو ناقصين خذهم من TradingView
        if e["forecast"] == "-" and tv.get("forecast") is not None:
            e["forecast"] = format_tv_value(tv.get("forecast"), tv.get("unit"), tv.get("scale"))
        if e["previous"] == "-" and tv.get("previous") is not None:
            e["previous"] = format_tv_value(tv.get("previous"), tv.get("unit"), tv.get("scale"))


def line(e):
    return f"{ICON[e['impact']]} {e['time']:%I:%M %p} - {e['title']}"


def main():
    sent = set(load_state())
    now = datetime.now(CAIRO)
    events = get_events(now)
    enrich_actuals(events, now, sent)
    today = now.date()
    failed = False
    sent_week_now = False

    # ملخص الأسبوع: الاتنين الساعة 8 الصبح فقط (من 8:00 إلى 8:59 ص بتوقيت القاهرة)
    week_key = f"week:{today}"
    if now.weekday() == 0 and now.hour == 8 and week_key not in sent and events:
        msg = "📊 أخبار الدولار هذا الأسبوع (بتوقيت القاهرة)\n"
        last = None
        for e in events:
            if e["time"].date() != last:
                last = e["time"].date()
                msg += f"\n📅 {DAYS[last.weekday()]} {last:%d/%m}\n"
            msg += line(e) + "\n"
        if send(msg):
            sent.add(week_key)
            # لا نكرر إرسال "أخبار النهاردة" يوم الاتنين طالما ملخص الأسبوع أُرسل للتو
            sent.add(f"day:{today}")
            sent_week_now = True
        else:
            failed = True

    # أخبار النهاردة: الساعة 8 الصبح فقط (ممنوع الإرسال بالليل أو في أي وقت تاني)
    day_key = f"day:{today}"
    todays = [e for e in events if e["time"].date() == today]
    if not sent_week_now and now.hour == 8 and day_key not in sent:
        if todays:
            msg = "📅 أخبار الدولار النهاردة (بتوقيت القاهرة)\n\n" + "\n".join(line(e) for e in todays)
            if send(msg):
                sent.add(day_key)
            else:
                failed = True
        else:
            sent.add(day_key)

    for e in events:
        mins = (e["time"] - now).total_seconds() / 60

        # تنبيه قبل الخبر بـ 20 دقيقة
        k = f"pre:{e['id']}"
        if 0 < mins <= 20 and k not in sent:
            mins_left = max(1, round(mins))
            msg = (
                f"⏰ بعد {mins_left} دقيقة تقريباً\n{line(e)}\n"
                f"المتوقع: {e['forecast']} | السابق: {e['previous']}"
            )
            if send(msg):
                sent.add(k)
            else:
                failed = True

        # نتيجة الخبر بعد صدوره (يلتقطها من TradingView بعد 5 دقائق تقريباً أو حتى 3 ساعات)
        k = f"res:{e['id']}"
        if -RESULT_WINDOW_MINUTES < mins <= 0 and e["actual"] and k not in sent:
            msg = (
                f"✅ نتيجة الخبر\n{ICON[e['impact']]} {e['title']}\n\n"
                f"الحالي: {e['actual']}\n"
                f"المتوقع: {e['forecast']}\n"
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
