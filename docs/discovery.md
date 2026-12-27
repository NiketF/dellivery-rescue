# Dellivery NDR rescue pilot

## People and process

Customers want a clear way to get a missed parcel or refuse it. The 40-person NDR desk in Gurugram works from a spreadsheet and phones customers after courier attempts. They reach about 35%, often after a parcel has been marked for return. Couriers need one authoritative retry in their run. Brand teams pay ₹150–₹200 per return and need evidence that the pilot avoids returns without creating new delivery problems.

A non-delivery report (NDR) can mean unreachable customer, bad address, late delivery request, refusal or unavailable cash. The pilot polls the TMS and opens a web chat. The desk sees the conversation and can take over. A confirmed customer choice goes to TMS, which owns courier scheduling and online payment links.

## Pilot scope

- One sandbox integration, one web chat, four language variants and one ops queue.
- Collect and confirm retry day and slot, corrected address and landmark with serviceability check, online payment request, or refusal. Retry dates follow the IST calendar.
- One reminder for an unanswered chat. Send the case to ops if there is still no reply. Stop outreach immediately on opt-out.
- Outside this pilot are production WhatsApp routing, voice calls, refund or discount approval, courier routing, delivery confirmation, and tenant-wide brand policy configuration.

## Measure outcomes

| Measure | Definition and pilot target |
| --- | --- |
| Pilot RTO rate | NDR shipments eventually returned / all eligible pilot NDR shipments. Compare with the client’s 31% baseline. Four-week target below 24%. |
| Re-attempt success | Parcels delivered on a scheduled re-attempt / completed re-attempts. Four-week target above 70%. |
| Time to resolve | Time from first outreach to confirmed TMS disposition. Median under 2 hours. Track time from NDR to outreach separately, with a 30-minute target. |
| Coverage and burden | Track delivery-channel reach, reply rate, escalation rate, TMS failures, opt-outs, and confirmed outcomes by reason, language and brand. |
| Cost per verified rescue | Allocated channel, compute and ops costs / deliveries confirmed rescued. Compare with the ₹10 level discussed at kickoff. |

The desk counts a confirmed correction, retry or payment request as a rescue action. Measure actual delivery and return rates from final TMS status before claiming savings. In week one, compare pilot brands with a matched baseline or holdout, check response and re-attempt outcomes daily, and review false reschedules manually.

## Risks and controls

The TMS can return an error after a successful write. Keep one operation ID across retries and check the TMS timeline before a human sends a replacement action. Track rate limits and oldest unread NDR. If consent, address or slot is uncertain, ask the customer or hand the case to a person. Do not reply after STOP. Keep customer details out of model prompts and logs. Restrict production chat access and define transcript retention and deletion before introducing live customer records. Treat the web chat as a pilot stand-in until Dellivery approves a production channel and consent process.
