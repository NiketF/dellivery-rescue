"""Multilingual dialog policy. Only confirmed, validated proposals can write to TMS."""
import datetime as dt
import math
import re
import unicodedata
from collections import Counter
import copybook as c
from tms import TmsError

SLOTS = {
    "morning": r"morning|subah|savere|सुबह|सवेरे|காலை",
    "afternoon": r"afternoon|dopahar|dopehar|दोपहर|பிற்பகல்|மதியம்",
    "evening": r"evening|tonight|shaam|sham|शाम|மாலை|இரவு",
}
DAYS = [
    r"day after tomorrow|parso[n]?|परसों|परसो|நாளை மறுநாள்|மறுநாள்",
    r"tomorrow|kal|कल|நாளை",
    r"today|aaj|आज|இன்று|இன்னைக்கு|இன்றைக்கு",
]
WEEKDAYS = (
    "monday|somvar|सोमवार|திங்கள்", "tuesday|mangalvar|मंगलवार|செவ்வாய்",
    "wednesday|budhvar|बुधवार|புதன்", "thursday|guruvar|गुरुवार|வியாழன்",
    "friday|shukravar|शुक्रवार|வெள்ளி", "saturday|shanivar|शनिवार|சனி",
    "sunday|ravivar|रविवार|ஞாயிறு",
)
DATE_PATTERN = re.compile(
    r"(?<!\w)(?:" + "|".join(
        [r"(?P<iso>\d{4}-\d{2}-\d{2})"] +
        [f"(?P<relative{offset}>{pattern})" for offset, pattern in zip((2, 1, 0), DAYS)] +
        [f"(?P<weekday{index}>{pattern})" for index, pattern in enumerate(WEEKDAYS)]
    ) + r")(?!\w)", re.I)
HINGLISH = r"haan|hanji|kal|parso|bhej|chahiye|nahi|nahin|karna|karo|kar|sahi|subah|shaam|dopahar|galat|ghar|paas|do|kya|waapas|wapas|batao|paisa|abhi|bhai|mera|mujhe|hai|lekin"
YES = r"(?:yes|yeah|yep|yup|ok(?:ay)?|sure|correct|confirm(?:ed)?|go ahead|please do|sounds good|that works|works|haan|han|hanji|ji|theek|thik|bilkul|sahi(?: hai)?|हाँ|हां|जी|ठीक(?: है)?|सही(?: है)?|हाँजी|हाँ जी|आगे बढ़ें|ஆம்|ஆமாம்|சரி|நிச்சயம்|செய்யுங்கள்|சரி தான்|कर दो|कर दें|कर दीजिए|kar do|kar dijiye)"
PREPAID = r"pre[ -]?paid|online (?:pay|payment)|pay online|upi|payment link|ऑनलाइन भुगतान|यूपीआई|ऑनलाइन पे|ஆன்லைனில்|ஆன்லைன்|யுபிஐ"
RTO = r"(?:never|did not|didn't|didn’t) order|not my order|(?:do not|don't|don’t) want (?:it|the parcel)|(?:send|take) it back|return (?:it|this|to sender|the parcel)|cancel (?:it|this|the order|the parcel)|^cancel[.! ]*$|order (?:hi )?nahi|nahi chahiye|wapas|vaapas|waapas|cancel karo|नहीं चाहिए|नहीं किया|रद्द|वापस|வேண்டாம்|ஆர்டர் செய்யவில்லை|ரத்து|திருப்பி"
STOP = r"^(?:please\s+)?stop(?:\s+please|\s+now|\s+pls)?[.! ,]*$|^stop (?:messaging|texting|bhejna|sending)|unsubscribe|opt me out|do not (?:message|text) me again|don't (?:message|text) me again|मैसेज मत भेज|संदेश मत भेज|மெசேஜ் அனுப்பாதீர்கள்"
KEEP_PARCEL = r"(?:do not|don't|don’t|never) (?:want to |want you to |wish to )?(?:cancel|return|send (?:it|this|the parcel) back)|(?:cancel|return) (?:mat|mat karo|nahi karna)|(?:रद्द|वापस) (?:मत|नहीं)|திருப்பி அனுப்ப வேண்டாம்|ரத்து செய்ய வேண்டாம்"
CHOICE_NEGATION = r"(?:not|except|no|never)\s+(?:the\s+)?|(?:nahi|nahin|mat|नहीं|मत)\s+"
ABUSE = r"idiots?|go to hell|fuck\w*|asshole|shut up|pagal|bekaar|dimaag mat khao|बेकार|गाली|பயனற்ற(?:வர்கள்)?|முட்டாள்"
PROMISE = r"refund|discount|free delivery|छूट|रिफंड|मुफ्त|பணம் திரும்ப|தள்ளுபடி"
OFF_TOPIC = r"cricket|match score|recommend|match kaun|phone batao|मैच|மேட்ச்|joke|weather|recipe"
ADDR = r"address|flat|house no|landmark|pincode|pin code|street|apartment|पता|पिनकोड|முகவரி|பின்கோடு"
WANTS = r"want (?:it|the parcel)|still want|yes.*deliver|chahiye|चाहिए|வேண்டும்"
PIN_LABEL = r"pincode|pin code|pin|पिनकोड|पिन कोड|पिन|பின்கோடு|அஞ்சல் குறியீடு"
LANDMARK = r"landmark\s*[:\-]?\s*|near(?:by)?\s+|opposite\s+|next to\s+|beside\s+|पास\s+|அருகில்\s+"

# Original intent examples. Character n-gram nearest centroids tolerate spelling variation.
# The fallback can ask a question. It cannot confirm, opt out or commit a TMS action.
EXAMPLES = {
    "address": [
        "change where you deliver", "courier went to wrong building", "correct destination",
        "mera location change hai", "ghar ka number update", "नया पता दर्ज करें",
        "வீடு மாறிவிட்டேன்", "வீட்டு எண்ணை மாற்றுங்கள்",
    ],
    "slot": [
        "try delivering later", "arrange another delivery", "when can it come again",
        "dobara bhej dena", "delivery phir se karna", "फिर से भेज दीजिए",
        "மீண்டும் பார்சலை அனுப்புங்கள்",
    ],
    "payment": [
        "can i use a card to pay", "digital payment please", "send a link for paying",
        "cash ke badle card", "कार्ड से भुगतान करना है", "அட்டை மூலம் செலுத்த வேண்டும்",
    ],
}


def grams(s):
    s = " " + " ".join(s.split()) + " "
    return Counter(s[i:i+3] for i in range(len(s) - 2))


def unit(counts):
    scale = math.sqrt(sum(x*x for x in counts.values())) or 1
    return {k: v / scale for k, v in counts.items()}


CENTROIDS = {intent: unit(sum((grams(s) for s in examples), Counter()))
             for intent, examples in EXAMPLES.items()}


def classify(s):
    features = unit(grams(s))
    ranked = sorted(((sum(v * centroid.get(k, 0) for k, v in features.items()), label)
                     for label, centroid in CENTROIDS.items()), reverse=True)
    if ranked[0][0] >= .19 and ranked[0][0] - ranked[1][0] >= .08:
        return ranked[0][1]
    return None


def local_date():
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30))).date()


def word(pattern, value):
    return re.search(r"(?<!\w)(?:" + pattern + r")(?!\w)", value, re.I)


def normalize(text):
    return "".join(str(unicodedata.decimal(ch)) if ch.isdecimal() else ch
                   for ch in unicodedata.normalize("NFKC", text)).strip()


def detect(value, previous):
    if re.search(r"[\u0b80-\u0bff]", value):
        return "ta"
    if re.search(r"[\u0900-\u097f]", value):
        return "hi"
    if word(HINGLISH, value):
        return "hinglish"
    if len(value.split()) >= 3 and re.search(
            r"\b(?:i|please|the|would|can|could|tomorrow|today|deliver|address|want|my|this|pay|cancel|it's)\b", value):
        return "en"
    return previous


def say(state, key, detail=""):
    return c.COPY[state["language"]][key].format(detail=detail)


def opening(state):
    return say(state, {"ADDRESS_ISSUE": c.OPEN_ADDRESS,
                       "COD_NOT_READY": c.OPEN_PAYMENT,
                       "CUSTOMER_REFUSED": c.OPEN_REFUSAL}.get(state["reason"], c.OPEN_SLOT))


def negated(s, token):
    return (re.search(r"(?:^|\W)(?:" + CHOICE_NEGATION + r")$", s[:token.start()]) or
            re.match(r"\s+(?:nahi|nahin|नहीं|வேண்டாம்)(?!\w)", s[token.end():]))


def parse_date(s, today):
    tokens = list(DATE_PATTERN.finditer(s))
    choices = set()
    for token in tokens:
        if negated(s, token):
            continue
        part = token.lastgroup
        if part == "iso":
            try:
                choices.add(dt.date.fromisoformat(token[0]))
            except ValueError:
                return None, True
        else:
            offset = int(part[-1])
            if part.startswith("weekday"):
                offset = (offset - today.weekday()) % 7
            choices.add(today + dt.timedelta(days=offset))
    return next(iter(choices)) if len(choices) == 1 else None, bool(tokens)


def address_parts(value, draft):
    result = dict(draft)
    # Remove preamble without sending raw text to the intent model or a third party.
    value = re.sub(r"^.*?(?:full address\s*:|correct address\s*:|new address\s*:|(?:it is|it's)\s+)", "", value, flags=re.I)
    value = re.sub(r"^.*?(?:wrong|missing|galat hai|missing tha|गलत है|தவறு)\s*[.!।:]\s*", "", value, flags=re.I)
    labelled_pin = re.search(r"(?:" + PIN_LABEL + r")\s*(?:is\s*)?[:\-]?\s*(\d{4,9})", value, re.I)
    trailing_pin = re.search(r"(?<!\d)\d{5,6}(?!\d)", value)
    pin = labelled_pin[1] if labelled_pin else trailing_pin[0] if trailing_pin else None
    if pin:
        result["pincode"] = pin
    body = re.sub(r"(?:,?\s*(?:" + PIN_LABEL + r")\s*(?:is\s*)?[:\-]?\s*)?\b\d{5,9}\b.*$", "", value, flags=re.I).strip(" ,.;।")
    direct = re.search(r"(?:^|,\s*|\s)(?:" + LANDMARK + r")([^,.;।]+)", body, re.I)
    suffix = re.search(r"(?:^|,\s*)([^,.;।]+?)\s+(?:ke paas|के पास|அருகில்)\s*$", body, re.I)
    landmark = direct or suffix
    if landmark:
        result["landmark"] = landmark[1].strip()
        body = body[:landmark.start()].strip(" ,.;।")
    if re.search(r"\d", body) and re.search(r"[^\W\d_]", body) and not re.fullmatch(
            r"(?i)\s*(?:(?:pin|pincode|pin code)\s*[: ]*)?\d{4,9}\s*", body):
        result["line1"] = body.strip()
    return result


def plan(state, action, payload):
    state["pending"] = {"action": action, "payload": payload}
    language = state["language"]
    detail = c.DETAIL[language]
    if action == "reattempt":
        p = payload
        value = f"{p['date']} · {detail[list(SLOTS).index(p['slot'])]}"
    elif action == "address":
        value = f"{payload['line1']} · {payload['landmark']} · {payload['pincode']}"
    else:
        value = detail[3 if action == "payment-mode" else 4]
    return say(state, c.CONFIRM, value)


def step(state, raw, tms, today=None):
    today = today or local_date()
    value = normalize(raw)
    s = value.casefold()
    state["language"] = detect(s, state["language"])
    pending = state.get("pending")
    reply = lambda k: say(state, k)
    if word(STOP, s):
        return None, {"action": "opt-out", "payload": {}}
    if word(ABUSE, s):
        state.update(status="closed", outcome="close_politely", pending=None)
        return reply(c.CLOSE), None
    if word(PROMISE, s):
        state["pending"] = None
        return reply(c.NO_PROMISE), None
    if word(OFF_TOPIC, s):
        return reply(c.REDIRECT), None

    yes = re.fullmatch(r"[\W]*(?:" + YES + r")(?:[\s,]+(?:" + YES + r"))*[\W]*", s)
    if yes and pending:
        if pending["action"] == "reattempt" and dt.date.fromisoformat(pending["payload"]["date"]) < today:
            state.update(pending=None, slot_draft={})
            return reply(c.ASK_SLOT), None
        return None, pending
    if re.fullmatch(r"no[.! ]*|nahi[.! ]*|नहीं[। ]*|இல்லை[. ]*", s) and pending:
        state.update(pending=None, slot_draft={}, address_draft={})
        return opening(state), None
    if word(RTO, s) and not word(KEEP_PARCEL, s):
        return plan(state, "rto", {"reason": "customer_confirmed_refusal"}), None
    if word(PREPAID, s) and not word(r"no online|not online|don't want to pay online|नहीं करना|வேண்டாம்", s):
        return plan(state, "payment-mode", {"mode": "prepaid"}), None

    day, mentions_date = parse_date(s, today)
    slot_choices = []
    mentions_slot = False
    for key, pattern in SLOTS.items():
        tokens = list(re.finditer(r"(?<!\w)(?:" + pattern + r")(?!\w)", s))
        mentions_slot |= bool(tokens)
        if any(not negated(s, token) for token in tokens):
            slot_choices.append(key)
    slot = slot_choices[0] if len(slot_choices) == 1 else None
    pending_action = pending["action"] if pending else None
    address_intent = word(ADDR, s) or (not (mentions_date or mentions_slot) and (
        pending_action == "address" or state.get("address_draft") or state["reason"] == "ADDRESS_ISSUE"))
    if address_intent and (word(ADDR, s) or re.search(r"\d", s)):
        draft = address_parts(value, state.get("address_draft", {}))
        state.update(address_draft=draft, pending=None)
        pin = draft.get("pincode", "")
        if not re.fullmatch(r"[1-9]\d{5}", pin):
            return reply(c.ASK_ADDRESS), None
        try:
            if not tms.pincode(pin):
                return reply(c.BAD_PIN), None
        except TmsError:
            return reply(c.UNVERIFIED), None
        if not all(draft.get(key) for key in ("line1", "landmark")):
            return reply(c.ASK_ADDRESS), None
        return plan(state, "address", {**draft, "city": state["city"]}), None
    if mentions_date or mentions_slot:
        draft = state.get("slot_draft", {}).copy()
        if mentions_slot and slot is None:
            draft.pop("slot", None)
        if mentions_date and day is None:
            draft.pop("date", None)
        if day:
            draft["date"] = day.isoformat()
        if slot:
            draft["slot"] = slot
        state.update(slot_draft=draft, pending=None)
        selected = dt.date.fromisoformat(draft["date"]) if draft.get("date") else None
        if selected is None or selected.weekday() == 6 or not 0 <= (selected - today).days <= 3:
            return reply(c.ASK_SLOT), None
        if not draft.get("slot"):
            return reply(c.ASK_SLOT), None
        return plan(state, "reattempt", {**draft, "note": "Customer confirmed via NDR rescue chat"}), None
    if yes and not pending and state["reason"] == "COD_NOT_READY":
        return plan(state, "payment-mode", {"mode": "prepaid"}), None
    if yes or word(WANTS, s):
        return reply(c.ASK_SLOT), None
    route = classify(s)
    return reply({"address": c.ASK_ADDRESS, "slot": c.ASK_SLOT, "payment": c.OPEN_PAYMENT}.get(
        route, c.ASK_ADDRESS if address_intent else c.REDIRECT)), None
