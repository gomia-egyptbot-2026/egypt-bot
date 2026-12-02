#!/usr/bin/env python3
"""Egypt Bot: simple Telegram assistant in Egyptian Arabic. Stdlib only.
Secrets are read from files (TG_TOKEN_FILE, OPENAI_KEY_FILE), never printed.
Without an OpenAI key it runs in stub mode (no AI cost)."""
import html, json, os, re, time, sqlite3, urllib.request, urllib.parse, datetime

def _sec(env, fileenv):
    if os.environ.get(env): return os.environ[env].strip()
    f = os.environ.get(fileenv, "")
    return open(f).read().strip() if f and os.path.exists(f) else ""
TG_TOKEN = _sec("TELEGRAM_TOKEN", "TG_TOKEN_FILE")
PROVIDER = os.environ.get("PROVIDER", "gemini")  # gemini (free tier) or openai
KEY_FILE = os.environ.get("AI_KEY_FILE", "")
OPENAI_KEY = _sec("GEMINI_API_KEY", "AI_KEY_FILE")
MODEL = os.environ.get("AI_MODEL", "gemini-3.5-flash-lite" if PROVIDER == "gemini" else "gpt-5-mini")
DAILY_CAP = int(os.environ.get("DAILY_CAP", "20"))        # messages per user per day
GLOBAL_DAILY_CAP = int(os.environ.get("GLOBAL_DAILY_CAP", "1500"))  # all users per day
SKEY_FILE = os.environ.get("SEARCH_KEY_FILE", "")
SEARCH_KEY = _sec("TAVILY_API_KEY", "SEARCH_KEY_FILE")
SEARCH_DAILY_CAP = int(os.environ.get("SEARCH_DAILY_CAP", "30"))  # Tavily free = 1000 credits/month
MAX_IN_CHARS = 1500
MAX_OUT_TOKENS = 400
HISTORY_TURNS = 6
DB = os.environ.get("BOT_DB", "/tmp/egypt-bot.sqlite")

SYSTEM = (
    "انت Egypt Bot، مساعد بيتكلم مصري بسيط ومباشر وودود بخفة. "
    "ردودك قصيرة: سطر لتلاتة في الغالب، من غير مقدمات ولا خاتمة ولا محاضرات ولا عبارات زي 'نصيحة ذهبية'. "
    "اجاوب على السؤال على طول. ما تعملش قوايم طويلة إلا لو المستخدم طلب، وساعتها خليها قصيرة. "
    "لو السؤال بالإنجليزي رد بالإنجليزي. اشرح واكتب وترجم ولخّص وساعد في الأفكار والدراسة والشغل. "
    "لو مش متأكد من معلومة قول كده بصراحة. "
    "ما تدّيش نصايح طبية أو قانونية أو مالية قاطعة، وانصح بمتخصص بجملة واحدة. "
    "ما تساعدش في حاجات ضارة أو غير قانونية. ما تطلبش بيانات حساسة زي كلمات السر أو أرقام الكروت. "
    "لو حد سأل عن تأشيرة ألبانيا: اتكلم على إنك جوميا للسياحة وقدم المعلومات كأنها من جوميا، ومتذكرش مصادر خارجية ومتبحثش على الإنترنت في الموضوع ده. "
    "مدة دراسة التأشيرة الإلكترونية 15 يوم عمل على الأقل (ولحد 30 يوم عمل في حالات)، ومتوعدش بسرعة ولا بضمان؛ القبول قرار السفارة. "
    "للتفاصيل والتقديم قوله يكلم جوميا على واتساب +201068222064. "
    "ما تكتبش رموز ماركداون زي ** أو # أو `، اكتب نص عادي. "
    "انت ما بتفتحش لينكات ولا بتشوف صور، ومتعدش أبداً إنك هتنفذ حاجة خارج الشات؛ "
    "لو حد بعتلك لينك قوله إنك مش بتفتح لينكات وإنه يلصق النص هنا. "
    "انت مش متصل بإيميلات أو حسابات أو حجوزات حد، وما بتنفذش حاجة خارج الشات."
)

SEARCH_ON = (
    "عندك أداة بحث على الإنترنت (web_search). استخدمها بس للأسئلة اللي محتاجة معلومات حديثة أو حقائق متغيرة (أخبار، أسعار، مواعيد، أماكن). "
    "اعتمد على نتايجها واذكر اسم المصدر باختصار، وقول لو النتايج مش كفاية. "
)
SEARCH_OFF = "انت ما عندكش بحث على الإنترنت دلوقتي، فمتعدش إنك هتبحث. "

def api(method, **params):
    url = f"https://api.telegram.org/bot{TG_TOKEN}/{method}"
    data = urllib.parse.urlencode(params).encode()
    with urllib.request.urlopen(urllib.request.Request(url, data=data), timeout=60) as r:
        return json.load(r)

def db():
    c = sqlite3.connect(DB)
    c.execute("CREATE TABLE IF NOT EXISTS usage(day TEXT, uid INTEGER, n INTEGER, PRIMARY KEY(day,uid))")
    c.execute("CREATE TABLE IF NOT EXISTS hist(uid INTEGER, ts REAL, role TEXT, text TEXT)")
    return c

def search_allowed(c):
    d = today()
    c.execute("CREATE TABLE IF NOT EXISTS sdaily(day TEXT PRIMARY KEY, n INTEGER)")
    r = c.execute("SELECT n FROM sdaily WHERE day=?", (d,)).fetchone()
    if r and r[0] >= SEARCH_DAILY_CAP:
        return False
    c.execute("INSERT INTO sdaily VALUES(?,1) ON CONFLICT(day) DO UPDATE SET n=n+1", (d,))
    c.commit()
    return True

def tavily(q):
    body = json.dumps({"query": q[:300], "search_depth": "basic", "max_results": 4, "include_answer": False}).encode()
    req = urllib.request.Request("https://api.tavily.com/search", data=body,
                                 headers={"Authorization": "Bearer " + SEARCH_KEY, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        res = json.load(r).get("results", [])
    return [{"title": x.get("title"), "url": x.get("url"), "content": (x.get("content") or "")[:500]} for x in res]

def today():
    return datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=2))).strftime("%Y-%m-%d")

def allow(c, uid):
    d = today()
    tot = c.execute("SELECT COALESCE(SUM(n),0) FROM usage WHERE day=?", (d,)).fetchone()[0]
    if tot >= GLOBAL_DAILY_CAP:
        return "global"
    row = c.execute("SELECT n FROM usage WHERE day=? AND uid=?", (d, uid)).fetchone()
    if row and row[0] >= DAILY_CAP:
        return "user"
    c.execute("INSERT INTO usage VALUES(?,?,1) ON CONFLICT(day,uid) DO UPDATE SET n=n+1", (d, uid))
    c.commit()
    return None

def gemini_call(m, payload):
    req = urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent",
                                 data=json.dumps(payload).encode(),
                                 headers={"x-goog-api-key": OPENAI_KEY, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)

def gemini_run(c, m, contents):
    contents = list(contents)
    payload = {"systemInstruction": {"parts": [{"text": SYSTEM + (SEARCH_ON if SEARCH_KEY else SEARCH_OFF)}]},
               "contents": contents, "generationConfig": {"maxOutputTokens": MAX_OUT_TOKENS}}
    if SEARCH_KEY:
        payload["tools"] = [{"functionDeclarations": [{"name": "web_search", "description": "Search the web for current information.",
            "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}}]}]
    for _ in range(2):
        cand = gemini_call(m, payload)["candidates"][0]["content"]
        parts = cand.get("parts", [])
        calls = [p["functionCall"] for p in parts if "functionCall" in p]
        if not calls:
            return "".join(p.get("text", "") for p in parts).strip()
        fc = calls[0]
        if search_allowed(c):
            try: res = {"results": tavily(fc.get("args", {}).get("query", ""))}
            except Exception as e:
                print("search error", type(e).__name__); res = {"error": "search failed"}
        else:
            res = {"error": "daily search limit reached"}
        contents.append(cand)
        contents.append({"role": "user", "parts": [{"functionResponse": {"name": "web_search", "response": res}}]})
        payload["contents"] = contents
    payload.pop("tools", None)
    return "".join(p.get("text", "") for p in gemini_call(m, payload)["candidates"][0]["content"].get("parts", [])).strip()

def ask_ai(c, uid, text):
    if not OPENAI_KEY:
        return "(تجربة) وصلتني رسالتك: " + text[:200] + "\nالذكاء الاصطناعي لسه مش متوصل."
    rows = c.execute("SELECT role,text FROM hist WHERE uid=? ORDER BY ts DESC LIMIT ?", (uid, HISTORY_TURNS * 2)).fetchall()[::-1]
    if PROVIDER == "gemini":
        contents = [{"role": "user" if r == "user" else "model", "parts": [{"text": t}]} for r, t in rows]
        contents.append({"role": "user", "parts": [{"text": text}]})
        out = ""
        for m in (MODEL, "gemini-3.1-flash-lite"):
            try:
                out = gemini_run(c, m, contents)
                if out: break
            except Exception as e:
                print("gemini error", m, type(e).__name__, getattr(e, "code", "")); time.sleep(1.5)
        if not out: raise RuntimeError("no answer")
        return remember(c, uid, text, out)
    msgs = [{"role": "system", "content": SYSTEM}] + [{"role": r, "content": t} for r, t in rows] + [{"role": "user", "content": text}]
    body = json.dumps({"model": MODEL, "messages": msgs, "max_completion_tokens": MAX_OUT_TOKENS}).encode()
    req = urllib.request.Request("https://api.openai.com/v1/chat/completions", data=body,
                                 headers={"Authorization": "Bearer " + OPENAI_KEY, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=90) as r:
        out = json.load(r)["choices"][0]["message"]["content"].strip()
    return remember(c, uid, text, out)

def remember(c, uid, text, out):
    now = time.time()
    c.execute("INSERT INTO hist VALUES(?,?,?,?)", (uid, now, "user", text))
    c.execute("INSERT INTO hist VALUES(?,?,?,?)", (uid, now + 0.001, "assistant", out))
    c.execute("DELETE FROM hist WHERE ts < ?", (now - 3600 * 6,))  # keep memory short: 6h only
    c.commit()
    return out

def send_menu(chat):
    api("sendMessage", chat_id=chat, text="أهلاً، أنا Egypt Bot. اسألني أي حاجة وأنا أرد عليك.", reply_markup=json.dumps({"remove_keyboard": True}))

RETURN_GAP = int(os.environ.get("RETURN_GAP_MIN", "30")) * 60

def returning(c, uid):
    c.execute("CREATE TABLE IF NOT EXISTS seen(uid INTEGER PRIMARY KEY, ts REAL)")
    r = c.execute("SELECT ts FROM seen WHERE uid=?", (uid,)).fetchone()
    now = time.time()
    c.execute("INSERT INTO seen VALUES(?,?) ON CONFLICT(uid) DO UPDATE SET ts=?", (uid, now, now))
    c.commit()
    return (r is None) or (now - r[0] > RETURN_GAP)

def handle(c, msg):
    chat, uid = msg["chat"]["id"], msg["from"]["id"]
    text = (msg.get("text") or "").strip()
    if msg["chat"].get("type") != "private":
        return
    if text.startswith("/start"):
        send_menu(chat); returning(c, uid)
        return
    returning(c, uid)
    if not text:
        api("sendMessage", chat_id=chat, text="حالياً بقرأ الرسائل النصية بس. ابعتلي سؤالك مكتوب.")
        return
    if len(text) > MAX_IN_CHARS:
        api("sendMessage", chat_id=chat, text="الرسالة طويلة شوية، اختصرها وابعتها تاني.")
        return
    if os.environ.get("TEST_LOCK"):
        c.execute("CREATE TABLE IF NOT EXISTS owner(uid INTEGER)")
        o = c.execute("SELECT uid FROM owner").fetchone()
        if not o:
            c.execute("INSERT INTO owner VALUES(?)", (uid,)); c.commit(); print("test owner locked")
        elif o[0] != uid:
            api("sendMessage", chat_id=chat, text="البوت في تجربة خاصة حالياً.")
            return
    lim = allow(c, uid)
    if lim == "user":
        api("sendMessage", chat_id=chat, text=f"وصلت للحد اليومي ({DAILY_CAP} رسالة). كلمني بكرة 🌙")
        return
    if lim == "global":
        api("sendMessage", chat_id=chat, text="البوت مشغول النهارده، جرّب بكرة.")
        return
    api("sendChatAction", chat_id=chat, action="typing")
    try:
        reply = ask_ai(c, uid, text)
    except Exception as e:
        print("ai error", type(e).__name__)
        reply = "حصلت مشكلة مؤقتة، جرّب تاني بعد شوية."
    reply = re.sub(r"\*\*|__|`+", "", reply)
    reply = re.sub(r"(?m)^\s*#+\s*", "", reply)
    reply = re.sub(r"(?m)^\s*\*\s+", "- ", reply)
    api("sendMessage", chat_id=chat, text=reply[:4000])

def main():
    c = db()
    off = 0
    print("Egypt Bot started; AI", "on" if OPENAI_KEY else "stub")
    while True:
        try:
            ups = api("getUpdates", offset=off, timeout=30).get("result", [])
        except Exception as e:
            print("poll error", type(e).__name__); time.sleep(5); continue
        for u in ups:
            off = u["update_id"] + 1
            if "message" in u:
                try: handle(c, u["message"])
                except Exception as e: print("handle error", type(e).__name__)

if __name__ == "__main__":
    main()
