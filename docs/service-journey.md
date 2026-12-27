# Service executive journey

## Start of shift

Open **Delivery exceptions**. Review cases marked **Needs review** first. Use a tracking ID or brand to find a customer’s shipment. Read the exception reason and conversation before replying. The status card explains whether the bot is active, waiting for confirmation, or has recorded the outcome.

## From first message to outcome

1. **Outreach.** The failed delivery enters the queue. The customer gets a question based on the courier’s reason. Messages can be in English, Hinglish, Hindi, or Tamil. The chat offers a relevant reply, and the customer can edit it or type their own.
2. **Correction and consent.** A customer can choose a delivery slot, correct an address, request online payment or confirm a refusal. The chat shows the proposed change and waits for an explicit confirmation. If the customer changes a detail, review the new proposal.
3. **Record and verify.** In **Shipment history**, find **Transport update recorded** after the customer confirms. Check that the outcome matches the customer’s choice. The desk counts an address change, re-attempt or payment request as a rescue action. Delivery and payment completion come from the TMS later.
4. **Take over.** Select **Take over** and send a message from the operator composer. The bot stops replying while the executive owns the case. Select **Resume automation** only when the customer can use the automated flow again.
5. **Close the case.** The outcome card shows a recorded rescue, return, closed chat or opt-out. A customer can still opt out after a normal resolution. Their delivery outcome stays in Activity.

## Exceptions to watch

- **Unverified update.** If a response is lost, the app retries with the same operation ID. Check the TMS timeline before charging a customer, booking again or correcting a courier run. If the TMS already accepted the update, continue from that record.
- **Invalid or unavailable details.** Ask for the missing house number, landmark or serviceable six-digit pincode. Offer today or one of the next three days, in IST, excluding Sunday. Ask the customer to confirm the corrected details.
- **Pending payment.** The TMS sends the payment link. Treat the request as pending until payment status changes in the TMS. Direct requests for refunds or discounts to the approved policy.
- **No response or a late reply.** The bot sends one reminder and moves the case to Needs review. If a customer replies after handoff, their message is visible to the desk and the case stays there until the operator acts.
- **Refusal or abuse.** Confirm return-to-sender on an explicit refusal. Politely close abusive chat. An abusive message alone does not confirm a return.
- **STOP.** Any state can receive an opt-out. The app stops outreach immediately and records the result in the TMS. Check Activity if the write is unverified. The operator should not attempt to continue the chat.
- **Network loss.** The customer can retry a failed send. The same client request ID is reused for that retry. The desk refreshes when the executive returns to it.
- **Expired demo link.** A fresh demo starts a new run. Use the chat link from that run. A restart on the free host can reset the sample workspace.

## Show the effect in a demo

Start on the **Customer unreachable** shipment. Open its chat, choose the suggested afternoon slot, and send it. Return to the desk to see the waiting-for-confirmation status. In chat, send the suggested confirmation. Back on the desk, check the saved slot, the **Shipment history** entry, and the change in the rescue count. Use **Desk guide → Start fresh practice** for a separate sample run. Demo activity is simulated. The contest evaluator sends its own sandbox key to exercise real TMS writes.
