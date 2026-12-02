"""Webhook server for Render free web service. Telegram POSTs updates here."""
import os, json, hashlib, threading, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
if os.environ.get("PUBLIC") != "1":
    os.environ["TEST_LOCK"] = "1"   # owner-only until PUBLIC=1 is set
import bot

PATH = "/tg/" + hashlib.sha256(bot.TG_TOKEN.encode()).hexdigest()[:32]
SECRET = hashlib.sha256(("s" + bot.TG_TOKEN).encode()).hexdigest()[:32]
LOCK = threading.Lock()
SEEN = []

def work(update):
    with LOCK:
        try:
            c = bot.db()
            if "message" in update:
                bot.handle(c, update["message"])
        except Exception as e:
            print("handle error", type(e).__name__)

class H(BaseHTTPRequestHandler):
    def _ok(self, code=200, body=b"ok"):
        self.send_response(code); self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        self._ok(200, b"Egypt Bot is running")
    def do_POST(self):
        if self.path != PATH or self.headers.get("X-Telegram-Bot-Api-Secret-Token") != SECRET:
            return self._ok(403, b"no")
        n = int(self.headers.get("Content-Length", 0))
        if n > 100000: return self._ok(413, b"big")
        try: u = json.loads(self.rfile.read(n))
        except Exception: return self._ok(400, b"bad")
        uid = u.get("update_id")
        if uid in SEEN: return self._ok()
        SEEN.append(uid); del SEEN[:-200]
        threading.Thread(target=work, args=(u,), daemon=True).start()
        self._ok()
    def log_message(self, *a): pass

if __name__ == "__main__":
    base = os.environ.get("RENDER_EXTERNAL_URL", "").rstrip("/")
    if base and not os.environ.get("NO_SET_WEBHOOK"):
        r = bot.api("setWebhook", url=base + PATH, secret_token=SECRET, allowed_updates=json.dumps(["message"]), drop_pending_updates="false")
        print("webhook set:", r.get("ok"))
    port = int(os.environ.get("PORT", "10000"))
    print("listening", port)
    ThreadingHTTPServer(("0.0.0.0", port), H).serve_forever()
