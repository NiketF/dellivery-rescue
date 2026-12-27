"""Persistence and orchestration shared by the web chat, poller, and evaluator."""
import datetime as dt
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager

import agent
import copybook as c
from tms import TMS, TmsError

TERMINAL = {"resolved", "returned", "opted_out", "closed"}
ALLOWED_LANGUAGE = set(c.COPY)
REMIND_AFTER = float(os.getenv("REMIND_AFTER_SECONDS", "900"))
HANDOFF_AFTER = float(os.getenv("HANDOFF_AFTER_SECONDS", "1800"))
WRITES = {"reattempt": ("resolved", c.DONE_SLOT), "address": ("resolved", c.DONE_ADDRESS),
          "payment-mode": ("resolved", c.DONE_PAYMENT), "rto": ("returned", c.DONE_RTO),
          "opt-out": ("opted_out", None)}


def now():
    return time.time()


def timeline(state, kind, **fields):
    state["timeline"].append({"at": now(), "kind": kind, **fields})


def message(state, role, text):
    if text:
        state["messages"].append({"role": role, "text": text, "at": now()})
        timeline(state, "message", role=role)
    return [text] if text else []


class DemoTMS:
    scope = "demo"
    def pincode(self, value):
        return value.startswith(("11", "22", "40", "41", "56", "60", "64", "80"))

    def write(self, awb, action, payload, operation):
        return {}


class Store:
    def __init__(self, path):
        self.path = path
        self.locks = [threading.RLock() for _ in range(256)]
        with self.db() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS threads (
                  id TEXT PRIMARY KEY, scope TEXT NOT NULL, ndr TEXT NOT NULL,
                  updated REAL NOT NULL, data TEXT NOT NULL, UNIQUE(scope, ndr));
                CREATE INDEX IF NOT EXISTS threads_scope ON threads(scope, updated);
                CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS suppressions (
                  scope TEXT NOT NULL, customer TEXT NOT NULL, PRIMARY KEY(scope, customer));
            """)
            conn.execute("INSERT OR IGNORE INTO settings VALUES ('contact_secret', ?)",
                         (secrets.token_hex(32),))
            self.secret = conn.execute("SELECT value FROM settings WHERE name='contact_secret'").fetchone()[0]
        self.eval_keys = {}
        self.eval_lock = threading.Lock()

    @contextmanager
    def db(self):
        conn = sqlite3.connect(self.path, timeout=10)
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def lock(self, identity):
        return self.locks[int(hashlib.sha256(identity.encode()).hexdigest()[:2], 16)]

    def get(self, identity):
        with self.db() as conn:
            row = conn.execute("SELECT data FROM threads WHERE id=?", (identity,)).fetchone()
        return json.loads(row[0]) if row else None

    def save(self, state):
        with self.db() as conn:
            conn.execute("""INSERT INTO threads VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET updated=excluded.updated, data=excluded.data""",
                         (state["id"], state["scope"], state["ndr"], now(),
                          json.dumps(state, ensure_ascii=False)))

    def recent(self, scope):
        with self.db() as conn:
            rows = conn.execute("SELECT data FROM threads WHERE scope=? ORDER BY updated DESC",
                                (scope,)).fetchall()
        return [json.loads(row[0]) for row in rows]

    def demo_scopes(self, cutoff):
        with self.db() as conn:
            conn.execute("""DELETE FROM threads WHERE scope GLOB 'demo-*'
                         AND scope IN (SELECT scope FROM threads WHERE scope GLOB 'demo-*'
                                       GROUP BY scope HAVING MAX(updated) < ?)""", (cutoff,))
            scopes = conn.execute("SELECT DISTINCT scope FROM threads WHERE scope GLOB 'demo-*'")
            return [row[0] for row in scopes]

    def retain_eval_key(self, scope, key):
        with self.eval_lock:
            current = now()
            self.eval_keys = {s: pair for s, pair in self.eval_keys.items() if pair[1] > current}
            self.eval_keys[scope] = (key, current + 6 * 3600)

    def eval_client(self, scope):
        with self.eval_lock:
            pair = self.eval_keys.get(scope)
        return TMS(pair[0]) if pair and pair[1] > now() else None

    def suppressed(self, s):
        if not s["contact"]:
            return False
        with self.db() as conn:
            return bool(conn.execute("SELECT 1 FROM suppressions WHERE scope=? AND customer=?",
                                     (s["scope"], s["contact"])).fetchone())

    def suppress(self, s):
        if s["contact"]:
            with self.db() as conn:
                conn.execute("INSERT OR IGNORE INTO suppressions VALUES (?, ?)",
                             (s["scope"], s["contact"]))

    def start(self, scope, event, tms_ref=None):
        identity = uuid.uuid5(uuid.NAMESPACE_URL, scope + "/" + event["ndr_id"]).hex
        with self.lock(identity):
            current = self.get(identity)
            if current:
                return current
            customer = event.get("customer") or {}
            phone = "".join(ch for ch in str(customer.get("phone") or "") if ch.isdigit())[-10:]
            contact = hmac.new(self.secret.encode(), phone.encode(), "sha256").hexdigest() if phone else ""
            language = customer.get("preferred_language")
            s = {"id": identity, "scope": scope, "ndr": event["ndr_id"], "awb": event["awb"],
                 "brand": event["brand"], "reason": event["reason_code"],
                 "city": (event.get("address") or {}).get("city", ""), "contact": contact,
                 "language": language if language in ALLOWED_LANGUAGE else "en",
                 "status": "active", "outcome": None, "started": now(), "first_reply": None,
                 "reminded": False, "pending": None, "operation": None, "messages": [], "timeline": [],
                 "chat_token": secrets.token_urlsafe(24)}
            if tms_ref:
                s["tms_ref"] = tms_ref
            timeline(s, "ndr_received", reason=s["reason"])
            if self.suppressed(s):
                s.update(status="opted_out", outcome="opt-out", closed=now())
                timeline(s, "contact_suppressed")
            else:
                message(s, "agent", agent.opening(s))
                timeline(s, "outreach_started")
            self.save(s)
            return s

    def _commit(self, s, client):
        operation = s["operation"]
        action = operation["action"]
        try:
            client.write(s["awb"], action, operation["payload"], operation["id"])
        except TmsError as failure:
            operation["retry_at"] = now() + 60
            operation["retryable"] = failure.status >= 500 or failure.status in (408, 429)
            timeline(s, "write_unverified", action=action, status=failure.status)
            if action == "opt-out":
                s.update(status="opted_out", outcome=action, closed=now())
                return []
            s["status"] = "needs_review"
            return message(s, "agent", agent.say(s, c.UNVERIFIED)) if not operation.get("warned") else []
        target, line = WRITES[action]
        closed = now()
        if action != "opt-out":
            result = {key: operation["payload"][key] for key in ("date", "slot")} if action == "reattempt" else {}
            s.update(result=result, delivery_outcome=action, resolved_at=closed)
        s.update(status=target, outcome=action, pending=None, operation=None, closed=closed)
        timeline(s, "write_confirmed", action=action)
        if line is None or self.suppressed(s):
            return []
        detail = ""
        if action == "reattempt":
            slot = list(agent.SLOTS).index(operation["payload"]["slot"])
            detail = operation["payload"]["date"] + " · " + c.DETAIL[s["language"]][slot]
        return message(s, "agent", agent.say(s, line, detail))

    def _begin(self, s, client, proposal):
        action = proposal["action"]
        # The same NDR can be opened in the evaluator and in the live desk.
        operation_scope = client.scope + ":" + s["ndr"] if isinstance(client, TMS) else s["id"]
        stable = str(uuid.uuid5(uuid.NAMESPACE_URL, operation_scope + ":" + action))
        s["operation"] = {**proposal, "id": stable, "retryable": True, "retry_at": now() + 60}
        if action == "opt-out":
            if s["status"] in {"resolved", "returned"} and not s.get("delivery_outcome"):
                s.update(delivery_outcome=s["outcome"], resolved_at=s["closed"])
            s.update(status="opted_out", pending=None, outcome=action, closed=now())
            self.suppress(s)
        timeline(s, "write_started", action=action)
        self.save(s)
        if not client:
            timeline(s, "write_unverified", action=action, status=503)
            return []
        replies = self._commit(s, client)
        if s["operation"]:
            s["operation"]["warned"] = True
        return replies

    def turn(self, identity, raw, client, request_id=None):
        with self.lock(identity):
            s = self.get(identity)
            if request_id and s.get("last_request") == request_id:
                return s["last_replies"]
            if s["status"] == "opted_out" or self.suppressed(s):
                return []
            # Opt-out takes precedence even during takeover and after a normal resolution.
            if agent.word(agent.STOP, agent.normalize(raw).casefold()):
                if s["operation"]:
                    timeline(s, "write_left_for_review", action=s["operation"]["action"])
                message(s, "customer", raw)
                self._begin(s, client, {"action": "opt-out", "payload": {}})
                self.save(s)
                return []
            if s["status"] in TERMINAL:
                return []
            message(s, "customer", raw)
            s["first_reply"] = s["first_reply"] or now()
            replies = []
            if s["status"] == "active" or (s["status"] == "needs_review" and s["operation"]):
                if s["operation"]:
                    if s["operation"].get("retryable"):
                        replies = self._commit(s, client)
                else:
                    response, proposal = agent.step(s, raw, client)
                    if s["status"] == "closed":
                        s["closed"] = now()
                        timeline(s, "conversation_closed", action=s["outcome"])
                    replies = self._begin(s, client, proposal) if proposal else message(s, "agent", response)
            if request_id:
                s.update(last_request=request_id, last_replies=replies)
            self.save(s)
            return replies

    def ops(self, identity, action, text=""):
        with self.lock(identity):
            s = self.get(identity)
            if s["status"] in TERMINAL or self.suppressed(s):
                raise ValueError("This conversation is closed.")
            if action == "takeover":
                s.update(status="human", pending=None, slot_draft={}, address_draft={})
                timeline(s, "human_takeover")
            elif action == "reply" and s["status"] == "human":
                if agent.word(agent.PROMISE, text):
                    raise ValueError("Refunds and discounts require a separate workflow.")
                message(s, "operator", text)
            elif action == "resume" and s["status"] == "human":
                s["status"] = "needs_review" if s["operation"] else "active"
                timeline(s, "automation_resumed")
            else:
                raise ValueError("Take over this conversation before you reply.")
            self.save(s)

    def tick(self, scope, client, at=None):
        at = at if at is not None else now()
        for row in self.recent(scope):
            if row["status"] not in {"active", "needs_review", "opted_out"}:
                continue
            with self.lock(row["id"]):
                s = self.get(row["id"])
                op = s["operation"]
                if op and s["status"] != "human" and op.get("retryable") and op["retry_at"] <= at:
                    writer = self.eval_client(s["tms_ref"]) if s.get("tms_ref") else client
                    if not writer:
                        continue
                    self._commit(s, writer)
                elif not s["first_reply"] and s["status"] == "active" and not self.suppressed(s):
                    if not s["reminded"] and at - s["started"] >= REMIND_AFTER:
                        message(s, "agent", agent.say(s, c.REMINDER))
                        s["reminded"] = True
                        s["reminded_at"] = at
                        timeline(s, "reminder_sent")
                    elif s["reminded"] and at - s["reminded_at"] >= max(0, HANDOFF_AFTER - REMIND_AFTER):
                        s["status"] = "needs_review"
                        timeline(s, "no_reply_handoff")
                    else:
                        continue
                else:
                    continue
                self.save(s)


SEED = [
    ("DLV-10428", "Wakefit", "CUSTOMER_NOT_REACHABLE", "Mumbai", "hinglish"),
    ("DLV-10832", "Plum", "ADDRESS_ISSUE", "Bengaluru", "en"),
    ("DLV-11007", "boAt", "COD_NOT_READY", "Chennai", "ta"),
    ("DLV-11264", "Bewakoof", "CUSTOMER_REFUSED", "Pune", "en"),
    ("DLV-11532", "Wakefit", "FUTURE_DELIVERY_REQUESTED", "Lucknow", "hi"),
]


def seed_demo(store, scope):
    for awb, brand, reason, city, language in SEED:
        state = store.start(scope, {"ndr_id": awb, "awb": awb, "brand": brand, "reason_code": reason,
                                    "address": {"city": city}, "customer": {"preferred_language": language}})
        if reason != "FUTURE_DELIVERY_REQUESTED":
            continue
        # Give the practice queue one realistic case that has already exhausted its reminder.
        opened = state["started"] - 2400
        reminded = opened + 900
        state["started"] = opened
        state.update(status="needs_review", reminded=True, reminded_at=reminded)
        for entry in state["messages"] + state["timeline"]:
            entry["at"] = opened
        state["messages"].append({"role": "agent", "text": agent.say(state, c.REMINDER), "at": reminded})
        state["timeline"].extend([{"at": reminded, "kind": "reminder_sent"},
                                  {"at": opened + 1800, "kind": "no_reply_handoff"}])
        store.save(state)
