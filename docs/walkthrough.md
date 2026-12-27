# Dellivery walkthrough

## Two-minute demo

1. Open the [live delivery desk](https://dellivery-rescue-g285.onrender.com/). Select **Desk guide → Start fresh practice** if this browser already ran a demo.
2. Open **DLV-10428 → Open customer chat**. Choose the suggested afternoon slot and send it. Show the desk's **Waiting for customer confirmation** state. The transport update has not been sent.
3. Send the suggested confirmation. Back in the desk, open **Shipment history** and show the recorded slot. The demo moves from zero to one rescue action across five chats. This is a simulated outcome.
4. Select **Needs review**. Open the overdue shipment and show the reminder and handoff in Shipment history. Select **Take over chat** to show the operator's message box.

## Live sandbox proof

Open **Desk guide → Verify a shipment in the live sandbox**. Enter a fresh failed shipment's AWB and the key for your contest sandbox. Use a different shipment from practice and from any earlier sandbox write test. After import, the shipment is labeled **Live sandbox**. Open its customer chat, request a valid slot and confirm. Show **Transport update recorded** in Shipment history. Read the shipment in the sandbox to check the slot. Keep the key off screen.

The public practice cases use simulated writes. An imported sandbox case uses the supplied key for actual writes, as do the two separate evaluator routes. The import verifies one shipment at a time. A deployment with TMS_API_KEY configured polls the paginated NDR feed automatically.

## If the ops head asks about a wrong reschedule

“I would take over the chat and check the customer’s last explicit confirmation and the TMS timeline. If the request timed out, I would first check whether the TMS had saved it. The retry reuses the same operation ID. If the TMS saved the wrong slot, I would confirm the correct slot with the customer, have the desk follow its correction process, and verify what the courier sees. I tested wording such as ‘not morning’ and ‘I don't want to return the parcel’ because a mistaken proposal can lead to a mistaken confirmation.”

## What to measure in week one

Measure time from NDR to first outreach, customer replies, verified TMS updates, false reschedules, and opt-outs. Compare final RTO and re-attempt delivery rates with a matched group or baseline. A booked slot, corrected address, or payment link is a rescue action. It still needs a final delivery outcome before it counts as a rescued parcel.
