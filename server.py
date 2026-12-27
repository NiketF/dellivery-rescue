"""HTTP routes for the Dellivery pilot. Run with Python 3.11 or later."""
import hmac
import json
import logging
import os
import re
import secrets
import statistics
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from http.cookies import SimpleCookie, CookieError
from pathlib import Path
from urllib.parse import urlsplit

import agent
from service import DemoTMS, Store, seed_demo
from tms import TMS, TmsError

WEB = Path(__file__).resolve().parent / "web"
FILES = {"/": ("index.html", "text/html"), "/chat": ("index.html", "text/html"),
         "/app.js": ("app.js", "text/javascript"), "/style.css": ("style.css", "text/css"),
         "/brand.png": ("brand.png", "image/png")}
EVAL = os.getenv("ENABLE_EVAL", "").lower() in {"1", "true"}
KEY = os.getenv("TMS_API_KEY", "")
OPS = os.getenv("OPS_TOKEN", "")
if KEY and len(OPS) < 20:
    raise SystemExit("Set an OPS_TOKEN of at least 20 characters before enabling live polling.")

STORE = Store(os.getenv("DB_PATH", "rescue.sqlite"))
CLIENT = TMS(KEY) if KEY else DemoTMS()
SCOPE = "ops-" + CLIENT.scope if KEY else None
DEMO_AGE = 24 * 60 * 60
log = logging.getLogger("rescue")


def public(s, chat=False):
    fields = ("awb", "brand", "status", "language", "reason", "outcome", "result")
    if chat:
        return {**{k: s.get(k) for k in (*fields, "messages")},
                "demo": s["scope"].startswith("demo-") and not s.get("tms_ref"),
                "can_confirm": s["status"] == "active" and bool(s.get("pending")) and not s.get("operation")}
    return {**{k: s.get(k) for k in (*fields, "id", "city", "started", "first_reply", "closed")},
            "awaiting_confirmation": s["status"] == "active" and bool(s.get("pending")),
            "sandbox_linked": bool(s.get("tms_ref"))}


def metrics(rows):
    contacted = sum(any(m["role"] == "agent" for m in s["messages"]) for s in rows)
    resolved = [s for s in rows if s.get("delivery_outcome") or s["status"] in {"resolved", "returned"}]
    rescued = sum((s.get("delivery_outcome") or s["outcome"]) != "rto" for s in resolved)
    minutes = [max(0, (s.get("resolved_at") or s["closed"]) - s["started"]) / 60 for s in resolved]
    return {"contacted": contacted, "resolved": len(resolved), "rescued": rescued,
            "rescued_pct": round(100 * rescued / contacted, 1) if contacted else 0,
            "median_minutes": round(statistics.median(minutes), 1) if minutes else None}


class APIError(Exception):
    def __init__(self, code, detail):
        self.code = code
        self.detail = detail


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def send_data(self, code, body, content_type):
        self.send_response(code)
        self.send_header("Content-Type", content_type if content_type.startswith("image/") else content_type + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; base-uri 'none'; frame-ancestors 'none'")
        if getattr(self, "demo_cookie", None):
            self.send_header("Set-Cookie", self.demo_cookie)
        self.end_headers()
        self.wfile.write(body)

    def json(self, value, code=200):
        self.send_data(code, json.dumps(value, ensure_ascii=False).encode(), "application/json")

    def body(self):
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 1 <= size <= 16_384:
                raise ValueError
            value = json.loads(self.rfile.read(size))
            if not isinstance(value, dict):
                raise ValueError
            return value
        except (ValueError, UnicodeError):
            raise APIError(400, "Send a valid JSON object.") from None

    def token(self):
        return self.headers.get("Authorization", "").removeprefix("Bearer ")

    def require_ops(self):
        if KEY and not hmac.compare_digest(self.token().encode(), OPS.encode()):
            raise APIError(401, "Enter your team access token.")

    def ops_scope(self, create=False, fresh=False):
        if KEY:
            return SCOPE
        value = ""
        if not fresh:
            try:
                cookie = SimpleCookie(self.headers.get("Cookie", ""))
                value = cookie["rescue_demo"].value if "rescue_demo" in cookie else ""
            except CookieError:
                pass
        identity, _, signature = value.partition(".")
        if re.fullmatch(r"[a-f0-9]{32}", identity) and hmac.compare_digest(
                signature.encode(), self.demo_signature(identity).encode()):
            scope = "demo-" + identity
            if STORE.recent(scope):
                return scope
        if not create:
            return None
        identity = secrets.token_hex(16)
        scope = "demo-" + identity
        seed_demo(STORE, scope)
        secure = "; Secure" if self.headers.get("X-Forwarded-Proto") == "https" else ""
        self.demo_cookie = (f"rescue_demo={identity}.{self.demo_signature(identity)}; "
                            f"Path=/; Max-Age={DEMO_AGE}; HttpOnly; SameSite=Lax{secure}")
        return scope

    def demo_signature(self, identity):
        return hmac.digest(STORE.secret.encode(), identity.encode(), "sha256").hex()

    def find(self, identity, kind):
        s = STORE.get(identity)
        if not s:
            raise APIError(404, "Conversation not found.")
        if kind == "eval" and s["scope"].startswith("eval-"):
            return s
        if kind == "ops" and s["scope"] == self.ops_scope():
            return s
        if kind == "chat" and (s["scope"] == SCOPE or s["scope"].startswith("demo-")) and hmac.compare_digest(
                s["chat_token"].encode(), self.token().encode()):
            return s
        raise APIError(404, "Conversation not found.")

    def text_value(self, body, key="text", maximum=1200):
        value = body.get(key)
        if not isinstance(value, str) or not value.strip() or len(value) > maximum:
            raise APIError(400, "Check the submitted fields.")
        return value.strip()

    def lookup_sandbox(self):
        body = self.body()
        awb = self.text_value(body, "awb", 80)
        if not re.fullmatch(r"[A-Za-z0-9_-]+", awb):
            raise APIError(400, "Invalid AWB.")
        key = self.text_value(body, "tms_api_key", 200)
        if not re.fullmatch(r"[\x21-\x7e]+", key):
            raise APIError(400, "Invalid sandbox key.")
        client = TMS(key)
        event = client.lookup(awb)
        if not event:
            raise APIError(404, "NDR not found for that AWB.")
        return key, client, event

    def dispatch(self, method):
        path = urlsplit(self.path).path
        if method == "GET" and path in FILES:
            name, media = FILES[path]
            return self.send_data(200, (WEB / name).read_bytes(), media)
        if path == "/healthz" and method == "GET":
            return self.json({"ok": True, "eval_enabled": EVAL, "mode": "tms" if KEY else "demo"})

        if path.startswith("/api/eval/"):
            if not EVAL or method != "POST":
                raise APIError(404, "Route not found.")
            if path == "/api/eval/conversations":
                key, client, event = self.lookup_sandbox()
                scope = "eval-" + client.scope
                STORE.retain_eval_key(scope, key)
                s = STORE.start(scope, event)
                intro = next((m["text"] for m in s["messages"] if m["role"] == "agent"), None)
                return self.json({"conversation_id": s["id"],
                                  "messages": [{"text": intro}] if intro and s["status"] not in
                                               {"opted_out", "closed"} else []})
            route = re.fullmatch(r"/api/eval/conversations/([a-f0-9]{32})/messages", path)
            if route:
                s = self.find(route[1], "eval")
                client = STORE.eval_client(s["scope"])
                if not client:
                    raise APIError(409, "Start the conversation again with the sandbox key.")
                replies = STORE.turn(s["id"], self.text_value(self.body()), client)
                return self.json({"messages": [{"text": reply} for reply in replies]})

        if path.startswith("/api/ops/"):
            self.require_ops()
            if method == "POST" and path == "/api/ops/sandbox":
                scope = self.ops_scope()
                if KEY or not EVAL or not scope:
                    raise APIError(404, "Open the demo workspace before importing a sandbox shipment.")
                key, client, event = self.lookup_sandbox()
                if client.shipment(event["awb"]).get("opted_out"):
                    raise APIError(409, "This test shipment has already opted out. Use a fresh test shipment.")
                reference = scope + ":" + client.scope
                STORE.retain_eval_key(reference, key)
                state = STORE.start(scope, event, tms_ref=reference)
                return self.json({"conversation_id": state["id"]})
            restart = method == "POST" and path == "/api/ops/demo"
            if restart and KEY:
                raise APIError(404, "Route not found.")
            if restart or (method == "GET" and path == "/api/ops/queue"):
                rows = STORE.recent(self.ops_scope(create=True, fresh=restart))
                return self.json({"rows": [public(s) for s in rows], "metrics": metrics(rows),
                                  "mode": "sandbox" if KEY else "demo",
                                  "can_import_sandbox": EVAL and not KEY})
            route = re.fullmatch(r"/api/ops/conversations/([a-f0-9]{32})(?:/(takeover|resume|reply))?", path)
            if route:
                s = self.find(route[1], "ops")
                if method == "GET" and not route[2]:
                    result = public(s)
                    result.update(messages=s["messages"], timeline=s["timeline"],
                                  chat_url="/chat#" + s["id"] + "." + s["chat_token"])
                    return self.json(result)
                if method == "POST" and route[2]:
                    text = self.text_value(self.body()) if route[2] == "reply" else ""
                    try:
                        STORE.ops(s["id"], route[2], text)
                    except ValueError as exc:
                        raise APIError(409, str(exc)) from None
                    return self.json({"ok": True})
        route = re.fullmatch(r"/api/chat/([a-f0-9]{32})", path)
        if route:
            s = self.find(route[1], "chat")
            if method == "POST":
                body = self.body()
                request_id = body.get("request_id")
                if request_id is not None and (not isinstance(request_id, str) or len(request_id) > 80):
                    raise APIError(400, "Invalid request ID.")
                client = STORE.eval_client(s["tms_ref"]) if s.get("tms_ref") else CLIENT
                text = self.text_value(body)
                if not client and not agent.word(agent.STOP, agent.normalize(text).casefold()):
                    raise APIError(409, "Sandbox connection expired. Ask the desk to import this shipment again.")
                STORE.turn(s["id"], text, client, request_id)
                s = STORE.get(s["id"])
            return self.json(public(s, chat=True))
        raise APIError(404, "Route not found.")

    def handle_route(self, method):
        try:
            self.dispatch(method)
        except APIError as exc:
            self.json({"error": exc.detail}, exc.code)
        except TmsError as exc:
            code = exc.status if exc.status in (400, 401, 403, 404, 429) else 503
            self.json({"error": "The sandbox could not complete the request."}, code)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as exc:
            log.error("Request failed (%s)", type(exc).__name__)
            self.json({"error": "Something went wrong."}, 500)

    def do_GET(self):
        self.handle_route("GET")

    def do_POST(self):
        self.handle_route("POST")


def poll():
    page = 1
    while True:
        try:
            if KEY:
                feed = CLIENT.page(page)
                for event in feed["data"]:
                    STORE.start(SCOPE, event)
                page = feed.get("next_page") or 1
                STORE.tick(SCOPE, CLIENT)
            else:
                for scope in STORE.demo_scopes(time.time() - DEMO_AGE):
                    STORE.tick(scope, CLIENT)
            with STORE.eval_lock:
                scopes = [scope for scope in STORE.eval_keys if scope.startswith("eval-")]
            for scope in scopes:
                client = STORE.eval_client(scope)
                if client:
                    STORE.tick(scope, client)
        except (TmsError, KeyError, ValueError, OSError) as exc:
            log.warning("Background sync deferred (%s)", type(exc).__name__)
        time.sleep(3 if KEY else 10)


if __name__ == "__main__":
    threading.Thread(target=poll, daemon=True, name="ndr-poller").start()
    port = int(os.getenv("PORT", "8000"))
    print(f"Dellivery Rescue listening on port {port}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
