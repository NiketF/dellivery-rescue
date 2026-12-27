# Dellivery Rescue

Dellivery Rescue opens a multilingual delivery chat when the transport management system (TMS) reports a failed delivery. It collects a correction, asks the customer to confirm it, and records the result in the TMS. The ops desk shows the queue, chat, timeline and pilot metrics.

[Live demo](https://dellivery-rescue-g285.onrender.com/) · [Walkthrough](docs/walkthrough.md) · [Service executive guide](docs/service-journey.md)

The public demo uses Render Free in Singapore. It can take about a minute to wake after inactivity. The demo starts a separate workspace in each browser and uses ephemeral storage. It can be reset by a restart or deploy. Its test hooks write to the supplied TMS sandbox, and no external AI provider is called.

## Run

Requires Python 3.11 or later. No packages or model API key are required.

    python server.py

Open http://localhost:8000. The default workspace uses fictional shipments. Select a row, open its customer chat, and try “Tomorrow morning” followed by “Yes”. The current Indian calendar still applies. For a reusable set of steps, see [the walkthrough](docs/walkthrough.md).

To run against the contest sandbox, create a dedicated key at the [sandbox API](https://d2fx6o52qv8n2b.cloudfront.net/). Pass these values as environment variables.

| Name | Purpose |
| --- | --- |
| TMS_API_KEY | Enables the real sandbox poller. Omit for the synthetic ops demo. |
| OPS_TOKEN | Team access token. Required with TMS_API_KEY. Use at least 20 characters. |
| ENABLE_EVAL | Set to 1 to enable the two official evaluator routes. Each caller supplies its own sandbox key on start. |
| DB_PATH | SQLite file, defaults to rescue.sqlite. Put it on a persistent writable volume for deployment. |
| PORT | Defaults to 8000. |
| REMIND_AFTER_SECONDS | Defaults to 900 after outreach. |
| HANDOFF_AFTER_SECONDS | Defaults to 1800 after outreach, and never before the reminder. |

Use one application instance behind HTTPS. The SQLite write journal and rate limiter assume one instance. Sandbox evaluator keys are held in process memory for six hours. After a restart or expiry, call the start hook again with the same key. Stored conversations are isolated by tenant and evaluator conversations are excluded from the public ops demo.

The deployment can leave TMS_API_KEY unset so judges can open the demo desk without a sign-in. With ENABLE_EVAL=1, their evaluator calls still perform real writes against their sandbox tenant. For a browser-to-sandbox check, open **Desk guide → Verify a shipment in the live sandbox**. Import one fresh AWB with its sandbox key, then use its **Live sandbox** customer chat. The key stays in process memory. After expiry or restart, import the same AWB and key to restore the connection. To exercise continuous paginated polling, run with TMS_API_KEY and OPS_TOKEN.

## Evaluator hooks

- POST /api/eval/conversations with awb and tms_api_key in JSON returns conversation_id and messages. It loads the NDR from that tenant's sandbox.
- POST /api/eval/conversations/{id}/messages with text in JSON returns messages. The handler waits for the TMS request and its retries. An unverified write stays in the timeline for review.

## Verify

    python -m unittest -v
    python evaluate.py <path-to-contest-pilot-zip>

The public corpus baseline was 300/300. The live sandbox check verified the re-attempt, address update, payment-link request, return, and opt-out through HTTP evaluator hooks. A local fault test verifies that two attempts with the same ID produce one write when the first response is dropped.

The corpus harness checks the outcome, language, selected slot or corrected address, and no-reply case with a fixed midweek reference date and stub serviceability. It does not measure the hidden evaluator, sandbox accuracy or live delivery results. The pilot data and sandbox credentials stay out of the repo.

## Design

1. A paginated poller imports open NDRs. Each unique tenant and NDR creates one outreach chat. The WhatsApp-style customer channel uses per-shipment links. Real WhatsApp delivery and outbound voice are outside the pilot.
2. A local multilingual intent classifier helps route unclear text. The structured dialog uses explicit extraction and per-language templates for proposals, corrections, opt-out and refusal. Classification alone cannot confirm or write an action. Free-form messages never go to an external model.
3. The orchestrator stores the confirmed operation before making a write. Every retry uses the same payload and idempotency key. It records confirmed results separately from unverified responses and can retry a stored operation after a restart when the tenant key is available.
4. The team can take over and reply, then resume automation. STOP immediately blocks further automated and operator messages. The database contains restricted chat text, including any address typed by the customer. The public demo uses fictional data. Phone numbers from the feed are converted to keyed contact fingerprints, and raw chat text and TMS credentials do not enter diagnostic logs.

See [discovery](docs/discovery.md) for client context, pilot metrics and rollout scope.

## Test access and feature status

The public demo requires no login. Open a customer chat from its shipment row. For a live test case, use **Desk guide → Verify a shipment in the live sandbox** with a fresh AWB and your own sandbox key. There are no shared test credentials. When running the full polling mode, use the team token you set in OPS_TOKEN.

Available: polling, multilingual web chat, confirmed TMS write-back, reminder and handoff, opt-out, timeline, ops takeover, evaluation hooks, and the offline corpus harness. The web chat is the pilot channel. Brand-level configuration, outbound voice and measured cost per delivered rescue are outside this build.

## AI usage log

- **Build assistance** — Codex assisted with implementation, the interface, testing, and documentation. The review used the brief, the source code, targeted tests, the live browser and TMS read-backs.
- **Runtime** — A small local multilingual intent classifier helps choose a clarification question. The dialog policy checks constraints and explicit consent before writing. There is no external LLM or third-party prompt log.
- **Validation** — The supplied 300 cases passed the offline corpus check. The live sandbox checks verified reschedule, address update, payment-link request, return and opt-out. A fault test covers a write that succeeds before its response is lost.

See [architecture](ARCHITECTURE.md) and [.env.example](.env.example). Copy the example settings as needed and export them into your shell or hosting environment.
