import collections
import datetime as dt
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

import agent
import copybook as c
from service import DemoTMS, Store, HANDOFF_AFTER, REMIND_AFTER
from tms import TMS


def event(awb="DLV-TEST-1", language="en"):
    return {"ndr_id": awb, "awb": awb, "brand": "Test Store", "reason_code": "CUSTOMER_NOT_REACHABLE",
            "address": {"city": "Mumbai"}, "customer": {"preferred_language": language,
                                                        "phone": "9999999999"}}


class LostResponse(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        operation = self.headers.get("Idempotency-Key")
        self.server.requests.append((self.path, payload, operation))
        if operation not in self.server.applied:
            self.server.applied[operation] = payload
            # Commit the operation, then drop its HTTP response.
            self.close_connection = True
            return
        raw = b'{"ok":true}'
        self.send_response(200)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


class RescueTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(str(Path(self.tmp.name) / "db.sqlite"))

    def test_lost_write_response_uses_same_key_and_only_one_commit(self):
        upstream = ThreadingHTTPServer(("127.0.0.1", 0), LostResponse)
        upstream.requests = []
        upstream.applied = {}
        thread = threading.Thread(target=upstream.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(upstream.server_close)
        self.addCleanup(upstream.shutdown)
        with patch.dict(os.environ, {"TMS_BASE_URL": f"http://127.0.0.1:{upstream.server_port}"}):
            client = TMS("test-lost-response")
        s = self.store.start("test", event())
        with patch.object(agent, "local_date", return_value=dt.date(2026, 12, 23)):
            self.assertTrue(self.store.turn(s["id"], "I am available tomorrow afternoon", client))
            self.assertEqual(upstream.requests, [])
            messages = self.store.turn(s["id"], "Yes, correct", client, "confirm-once")
            self.assertEqual(self.store.turn(s["id"], "Yes, correct", client, "confirm-once"), messages)
        self.assertEqual(len(upstream.requests), 2)
        self.assertEqual(upstream.requests[0], upstream.requests[1])
        self.assertEqual(len(upstream.applied), 1)
        self.assertEqual(next(iter(upstream.applied.values()))["slot"], "afternoon")
        self.assertEqual(self.store.get(s["id"])["status"], "resolved")

    def test_opt_out_preserves_recorded_rescue(self):
        client = DemoTMS()
        s = self.store.start("test", event())
        with patch.object(agent, "local_date", return_value=dt.date(2026, 12, 23)):
            self.store.turn(s["id"], "Tomorrow afternoon", client)
            self.store.turn(s["id"], "Yes, correct", client)
        resolved = self.store.get(s["id"])
        self.store.turn(s["id"], "STOP", client)
        suppressed = self.store.get(s["id"])
        self.assertEqual(suppressed["status"], "opted_out")
        self.assertEqual(suppressed["delivery_outcome"], "reattempt")
        self.assertEqual(suppressed["resolved_at"], resolved["resolved_at"])

    def test_opt_out_applies_during_human_takeover_and_to_next_shipment(self):
        client = DemoTMS()
        first = self.store.start("test", event())
        self.store.ops(first["id"], "takeover")
        self.assertEqual(self.store.turn(first["id"], "STOP", client), [])
        self.assertEqual(self.store.turn(first["id"], "Hi", client), [])
        with self.assertRaises(ValueError):
            self.store.ops(first["id"], "reply", "Hello")
        second = self.store.start("test", event("DLV-TEST-2"))
        self.assertEqual(second["status"], "opted_out")
        self.assertEqual(second["messages"], [])

    def test_one_reminder_and_handoff(self):
        s = self.store.start("test", event(language="ta"))
        for delay in (REMIND_AFTER + .1, REMIND_AFTER + HANDOFF_AFTER + 1,
                      REMIND_AFTER + HANDOFF_AFTER + 2):
            self.store.tick("test", DemoTMS(), s["started"] + delay)
        s = self.store.get(s["id"])
        found = collections.Counter(entry["kind"] for entry in s["timeline"])
        self.assertEqual(found["reminder_sent"], 1)
        self.assertEqual(found["no_reply_handoff"], 1)
        self.assertEqual(s["status"], "needs_review")
        self.assertEqual(self.store.turn(s["id"], "Tomorrow morning", DemoTMS()), [])
        self.assertEqual(self.store.get(s["id"])["status"], "needs_review")

    def test_sunday_is_not_offered(self):
        s = self.store.start("test", event())
        reply, proposal = agent.step(s, "Tomorrow morning", DemoTMS(), dt.date(2026, 12, 26))
        self.assertEqual(reply, agent.say(s, c.ASK_SLOT))
        self.assertIsNone(proposal)
        self.assertIsNone(s["pending"])

    def test_explicit_keep_request_and_negated_slot(self):
        s = self.store.start("test", event())
        today = dt.date(2026, 12, 23)
        reply, write = agent.step(s, "I don't want to return the parcel. Tomorrow afternoon, not morning.",
                                  DemoTMS(), today)
        self.assertIsNone(write)
        self.assertIn("afternoon", reply)
        self.assertEqual(s["pending"]["action"], "reattempt")
        self.assertEqual(s["pending"]["payload"]["slot"], "afternoon")

    def test_ambiguous_or_negated_day_clears_old_proposal(self):
        s = self.store.start("test", event())
        today = dt.date(2026, 12, 23)
        agent.step(s, "Tomorrow afternoon", DemoTMS(), today)
        reply, write = agent.step(s, "Not tomorrow, Friday or Saturday afternoon", DemoTMS(), today)
        self.assertEqual(reply, agent.say(s, c.ASK_SLOT))
        self.assertIsNone(write)
        self.assertIsNone(s["pending"])

    def test_opt_out_works_with_polite_suffix_when_sandbox_is_unavailable(self):
        s = self.store.start("test", event())
        self.assertEqual(self.store.turn(s["id"], "STOP please", None), [])
        current = self.store.get(s["id"])
        self.assertEqual(current["status"], "opted_out")
        self.assertEqual(current["operation"]["action"], "opt-out")
        self.assertTrue(self.store.suppressed(current))

    def test_takeover_invalidates_a_previous_proposal(self):
        s = self.store.start("test", event())
        client = DemoTMS()
        with patch.object(agent, "local_date", return_value=dt.date(2026, 12, 23)):
            self.store.turn(s["id"], "Tomorrow afternoon", client)
            self.store.ops(s["id"], "takeover")
            self.store.ops(s["id"], "resume")
            self.store.turn(s["id"], "Yes, correct", client)
        current = self.store.get(s["id"])
        self.assertIsNone(current["pending"])
        self.assertIsNone(current["outcome"])

    def test_refusal_beats_the_previous_proposal(self):
        s = self.store.start("test", event())
        today = dt.date(2026, 12, 23)
        agent.step(s, "Tomorrow morning", DemoTMS(), today)
        response, proposal = agent.step(s, "No, cancel the parcel", DemoTMS(), today)
        self.assertIsNone(proposal)
        self.assertIn("return to sender", response)
        self.assertEqual(s["pending"]["action"], "rto")


if __name__ == "__main__":
    unittest.main()
