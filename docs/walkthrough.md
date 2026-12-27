# Walkthrough

1. Open the desk. Choose a shipment and open **Customer chat**. Show how the opening question follows the NDR reason.
2. Type a delivery day and time. Use a day that is valid in IST. Show the confirmation before approving it. Check the timeline for the write request and confirmation. In the demo workspace, these are simulated. For live TMS proof, use the evaluator routes or a desk configured with a sandbox key.
3. Choose the Tamil payment case. Type “ஆன்லைனில் செலுத்தலாமா?” and then “ஆம், சரி”. The agent asks for consent first. The TMS handles the payment link.
4. Open a different chat. Take over from the desk and send a reply. Send STOP from the customer window. Check that the desk marks the chat opted out. The automation and operator cannot send more messages.
5. Show the corpus evaluation and explain the difference between a rescue action and a parcel confirmed delivered.

## Explain a wrong reschedule to the ops head

“I would stop automation on that case and check the conversation and the TMS timeline. I would confirm the customer's requested slot with the desk. If the TMS already accepted a wrong slot, I would ask the desk to correct it through its approved process and check that the courier sees the updated run. I would use the same operation ID if only the response was missing. Then I would add the incident to our test set and check recent cases for the same error.”

## Scope and the first week

Use a web chat for the pilot, a single polling worker and one results queue. This keeps the team focused on correct writes and customer consent. Track outreach time, contact and reply rates, confirmed dispositions, TMS write errors, incorrect reschedules and opt-outs. Use final TMS delivery outcomes to measure RTO and re-attempt success. Compare with similar shipments outside the pilot.
