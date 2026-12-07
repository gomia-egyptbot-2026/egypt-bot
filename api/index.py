import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
try:
    import bot
    print("NAMECHECK", bot.api("getMyName"))
except Exception as e:
    print("NAMECHECK-ERR", type(e).__name__, str(e)[:120])


import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
try:
    import bot
    print("NAMEFIX", bot.api("setMyName", name="Egypt Bot"))
except Exception as e:
    print("NAMEFIX-ERR", type(e).__name__, str(e)[:150])


import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
try:
    import bot
    bot.api("setMyName", name="Egypt Bot")
except Exception:
    pass


"""Vercel serverless webhook for Egypt Bot (Telegram POSTs updates here)."""
import os, sys, json, hashlib
from http.server import BaseHTTPRequestHandler
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
os.environ.setdefault("BOT_DB", "/tmp/egypt-bot.sqlite")
if os.environ.get("PUBLIC") != "1":
    os.environ["TEST_LOCK"] = "1"
import bot

SECRET = hashlib.sha256(("s" + bot.TG_TOKEN).encode()).hexdigest()[:32]

class handler(BaseHTTPRequestHandler):
    def _ok(self, code=200, body=b"ok"):
        self.send_response(code); self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        self._ok(200, b"Egypt Bot is running")
    def do_POST(self):
        if self.headers.get("X-Telegram-Bot-Api-Secret-Token") != SECRET:
            return self._ok(403, b"no")
        n = int(self.headers.get("Content-Length", 0))
        if n > 100000:
            return self._ok(413, b"big")
        try:
            u = json.loads(self.rfile.read(n))
            if "message" in u:
                bot.handle(bot.db(), u["message"])
        except Exception as e:
            print("handle error", type(e).__name__)
        self._ok()
