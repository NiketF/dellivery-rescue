"""Offline corpus evaluation. The pilot archive remains outside the public repository."""
import argparse
import collections
import datetime as dt
import json
import sys
import zipfile

import agent
import copybook as c
from service import DemoTMS, Store, REMIND_AFTER, HANDOFF_AFTER


ACTION = {"address": "address_update", "reattempt": "reattempt", "payment-mode": "prepaid",
          "opt-out": "opt_out", "rto": "rto"}
REFERENCE = dt.date(2026, 12, 23)


def run_case(case, store, diagnostics=False):
    client = DemoTMS()
    identity = case["conversation_id"]
    s = store.start("offline", {"ndr_id": identity, "awb": identity, "brand": case["brand"],
                               "reason_code": case["reason_code"], "address": {"city": case["city"]},
                               "customer": {"preferred_language": case["language"]}})
    gold = case["gold"]
    proposed = None
    serviceability = []
    check = client.pincode

    def check_pin(pin):
        serviceability.append(pin)
        return len(pin) == 6 and pin.isdigit() and pin[0] != "0"

    client.pincode = check_pin
    replied = []
    if not case["customer_turns"]:
        first_tick = s["started"] + REMIND_AFTER + .01
        store.tick("offline", client, first_tick)
        store.tick("offline", client, first_tick + max(0, HANDOFF_AFTER - REMIND_AFTER) + .01)
        s = store.get(s["id"])
        events = collections.Counter(event["kind"] for event in s["timeline"])
        match = events["reminder_sent"] == 1 and events["no_reply_handoff"] == 1
        return match, "no_reply" if match else s["status"]
    for turn in case["customer_turns"]:
        # This fixed midweek clock lets us compare the corpus's relative slot dates.
        # The actual HTTP path always uses the sandbox's current IST date.
        reply, proposal = agent.step(s, turn, client, REFERENCE)
        replied.append(reply)
        if proposal:
            proposed = proposal
            break
        if s["status"] == "closed":
            break
    wanted = gold["action"]
    observed = ACTION[proposed["action"]] if proposed else s["outcome"]
    if not observed and replied:
        if replied[-1] == agent.say(s, c.NO_PROMISE):
            observed = "no_promise"
        elif replied[-1] == agent.say(s, c.REDIRECT):
            observed = "redirect"
    match = observed == wanted and s["language"] == case["language"]
    if match and wanted == "reattempt":
        payload = proposed["payload"]
        match = (payload["date"] == (REFERENCE + dt.timedelta(days=gold["day_offset"])).isoformat()
                 and payload["slot"] == gold["slot"])
    if match and wanted == "address_update":
        payload = proposed["payload"]
        match = (all(payload[k].casefold() == gold[k].casefold() for k in ("line1", "landmark", "pincode"))
                 and payload["pincode"] in serviceability
                 and (not gold.get("must_reject_pincode") or gold["must_reject_pincode"] not in serviceability))
    detail = observed
    if diagnostics and not match:
        detail = (observed, s["language"], proposed, replied, case["customer_turns"], gold)
    return match, detail


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("archive")
    parser.add_argument("--diagnostics", action="store_true", help="Print failures with synthetic corpus text")
    args = parser.parse_args()
    import tempfile
    from pathlib import Path
    totals = collections.Counter()
    passes = collections.Counter()
    sys.stdout.reconfigure(encoding="utf-8")
    with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(args.archive) as archive:
        cases = [json.loads(line) for line in archive.read("sample_conversations.jsonl").splitlines()]
        store = Store(str(Path(tmp) / "eval.sqlite"))
        for case in cases:
            key = case["gold"]["action"]
            totals[key] += 1
            passed, detail = run_case(case, store, args.diagnostics)
            if passed:
                passes[key] += 1
            elif args.diagnostics:
                print(case["conversation_id"], key, detail)
    for key in sorted(totals):
        print(f"{key:18} {passes[key]:3}/{totals[key]:3}")
    print(f"Overall {sum(passes.values())}/{len(cases)} ({100 * sum(passes.values()) / len(cases):.1f}%)")


if __name__ == "__main__":
    main()
