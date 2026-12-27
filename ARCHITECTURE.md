# Dellivery Rescue architecture

## Request flow

```mermaid
flowchart LR
    TMS["Dellivery TMS sandbox"] -->|"Paginated open NDR feed"| Poll["Polling worker"]
    TMS -->|"Lookup by AWB"| Eval["Evaluator or private desk import"]
    Poll --> Store["SQLite conversations and timeline"]
    Eval --> Store
    Chat["WhatsApp-style web chat"] --> Agent["Orchestrator and multilingual dialog"]
    Store <--> Agent
    Agent -->|"Validated, confirmed write with stable operation ID"| TMS
    Store <--> Ops["Ops desk and human takeover"]
```

The authenticated polling mode imports open NDRs when TMS_API_KEY is set. The public practice workspace uses independent sample cases. A judge can import a fresh sandbox AWB through Desk guide, or call the two evaluator endpoints with a sandbox key. Both paths use the same dialog and real TMS client.

## Main files

- **server.py** serves the desk, customer chat and judge endpoints. It starts polling and timers.
- **service.py** owns conversation state, messages, the timeline, reductions from a TMS operation to a visible outcome, and takeover.
- **agent.py** collects details, asks for clarification and requires confirmation. **copybook.py** contains the localized customer templates.
- **tms.py** implements authenticated requests, pagination, retry with backoff, a per-key rate limiter and idempotency headers.
- **evaluate.py** runs the supplied conversation corpus offline. **test_rescue.py** covers targeted regressions.

## Data model and operation flow

- **threads** provides a unique conversation per workspace and NDR. Its payload tracks the AWB, reason, language, status, draft, customer messages, timeline and any outstanding write.
- **suppressions** stores a workspace and keyed contact fingerprint after STOP. Existing and later threads for that contact in the workspace consult it.
- **settings** stores the local secret used for contact fingerprints and demo sessions. Tenant API keys used by evaluator and imported chats stay in process memory.

The agent first proposes a change with its exact details. After confirmation the orchestrator saves the operation before sending it. Every retry carries the same ID and payload. A successful transport response is recorded in the timeline. If retries are exhausted, the desk shows an unverified update. Taking over clears any unconfirmed proposal. STOP blocks outreach immediately even when the sandbox is temporarily unavailable.

## Trade-offs

- One application process with SQLite keeps the pilot simple. The free hosted instance can sleep and reset local state on restart. A durable rollout needs persistent storage and an agreed transcript retention policy.
- The web channel supports live chat, a single unanswered-chat reminder and takeover. It does not deliver WhatsApp push notifications to real phones.
- The local character n-gram classifier helps route uncertain messages. Templates and policy checks govern consent, language and writes. No external model sees customer PII. Private transcripts can still contain an address supplied by the customer.
- The console reports confirmed rescue actions, including new slots, address changes and payment-link requests. Measure actual rescues from final TMS delivery outcomes before reporting money saved.

See [discovery](docs/discovery.md) and [walkthrough](docs/walkthrough.md).
