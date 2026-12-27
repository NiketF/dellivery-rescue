"use strict";
const $ = (id) => document.getElementById(id);
const terminal = new Set(["resolved", "returned", "closed", "opted_out"]);
const statuses = {
  active: "In progress", needs_review: "Needs review", human: "With an operator",
  resolved: "Rescue recorded", returned: "Return recorded", closed: "Closed", opted_out: "Opted out"
};
const reasons = {
  ADDRESS_ISSUE: "Address issue", CUSTOMER_NOT_REACHABLE: "Customer unreachable",
  COD_NOT_READY: "Cash unavailable", CUSTOMER_REFUSED: "Delivery refused",
  FUTURE_DELIVERY_REQUESTED: "Future delivery requested"
};
const events = {
  ndr_received: "Delivery exception imported", outreach_started: "Outreach started",
  write_started: "Transport update requested", write_confirmed: "Transport update recorded",
  write_unverified: "Transport update could not be verified", reminder_sent: "Reminder sent",
  no_reply_handoff: "No reply · sent to the desk", human_takeover: "Operator took over",
  automation_resumed: "Automation resumed", contact_suppressed: "Opt-out applied",
  conversation_closed: "Conversation closed", write_left_for_review: "Earlier update left for review",
  message: "Chat message"
};
const outcomes = {
  reattempt: "New delivery slot", address: "Address correction", "payment-mode": "Payment link requested",
  rto: "Return to sender", "opt-out": "Opt-out", close_politely: "Chat closed"
};
const languageName = {en: "English", hinglish: "Hinglish", hi: "Hindi", ta: "Tamil"};
const clock = new Intl.DateTimeFormat(undefined, {hour: "numeric", minute: "2-digit"});
const historyTime = new Intl.DateTimeFormat(undefined, {month: "short", day: "numeric", hour: "numeric", minute: "2-digit"});
let token = sessionStorage.getItem("desk-token") || "";
let rows = [];
let selected = null;
let current = null;
let refreshing = false;
let detailVersion = 0;

function el(tag, text, className) {
  const element = document.createElement(tag);
  if (text !== undefined) element.textContent = text;
  if (className) element.className = className;
  return element;
}

async function api(path, body, auth = token) {
  const response = await fetch(path, {
    method: body === undefined ? "GET" : "POST",
    headers: {...(auth ? {Authorization: "Bearer " + auth} : {}),
      ...(body === undefined ? {} : {"Content-Type": "application/json"})},
    ...(body === undefined ? {} : {body: JSON.stringify(body)})
  });
  if (!response.headers.get("content-type")?.includes("application/json")) {
    throw new Error("The service is starting or unavailable. Wait a moment and try again.");
  }
  const data = await response.json();
  if (!response.ok) {
    const error = new Error(data.error || "The request failed.");
    error.code = response.status;
    throw error;
  }
  return data;
}

function errorAt(id, error) {
  $(id).hidden = !error;
  $(id).textContent = error ? error.message : "";
}

function renderMessages(target, messages, labels = ["Dellivery", "Customer", "Operator"]) {
  const signature = JSON.stringify(messages);
  if (target.dataset.signature === signature) return;
  const atBottom = target.scrollHeight - target.scrollTop - target.clientHeight < 70;
  const first = !target.dataset.signature;
  target.dataset.signature = signature;
  const roles = {agent: labels[0], customer: labels[1], operator: labels[2]};
  target.replaceChildren(...messages.map((line) => {
    const card = el("div", undefined, "bubble " + line.role);
    const text = el("p", line.text);
    text.dir = "auto";
    card.append(text, el("small", roles[line.role] + " · " + clock.format(line.at * 1000)));
    return card;
  }));
  if (atBottom || first) target.scrollTop = target.scrollHeight;
}

function pick(id, focusOnMobile) {
  if (id === selected && current) return;
  selected = id;
  current = null;
  $("detail").hidden = true;
  $("empty").hidden = false;
  $("empty").querySelector("p").textContent = id ? "Loading conversation…" : "Select a shipment to view its conversation.";
  $("reply-text").value = "";
  $("thread").replaceChildren();
  delete $("thread").dataset.signature;
  showTab(false);
  renderQueue();
  if (!id) return;
  const mobile = focusOnMobile && matchMedia("(max-width: 710px)").matches;
  if (focusOnMobile && !mobile) $("queue-list").querySelector("[aria-current=true]")?.focus();
  loadDetail(mobile).catch((err) => errorAt("error", err));
}

function renderQueue() {
  const search = $("search").value.trim().toLowerCase();
  const filter = $("filter").value;
  $("queue-all").setAttribute("aria-pressed", String(filter !== "needs_review"));
  $("queue-review").setAttribute("aria-pressed", String(filter === "needs_review"));
  $("review-count").textContent = rows.filter((row) => row.status === "needs_review").length;
  const priority = {needs_review: 0, human: 1, active: 2};
  const shown = rows.filter((row) => (!filter || filter === row.status) &&
    (!search || (row.awb + " " + row.brand).toLowerCase().includes(search)))
    .sort((a, b) => (priority[a.status] ?? 3) - (priority[b.status] ?? 3));
  $("count").textContent = shown.length + (shown.length === 1 ? " shipment" : " shipments");
  const focused = document.activeElement?.closest(".row")?.dataset.id;
  const signature = JSON.stringify(shown.map(({id, status}) => [id, status, id === selected]));
  const target = $("queue-list");
  if (target.dataset.signature === signature) return;
  target.dataset.signature = signature;
  target.replaceChildren(...shown.map((row) => {
    const button = el("button", undefined, "row");
    button.type = "button";
    button.dataset.id = row.id;
    if (row.id === selected) button.setAttribute("aria-current", "true");
    const shipment = el("span", undefined, "shipment");
    shipment.append(el("strong", row.awb), el("small", row.brand));
    button.append(shipment, el("span", reasons[row.reason], "issue"),
      el("span", statuses[row.status], "case-status " + row.status));
    button.addEventListener("click", () => pick(row.id, true));
    return button;
  }));
  if (!shown.length) target.append(el("p", "No shipments match these filters.", "empty"));
  if (focused) target.querySelector('[data-id="' + focused + '"]')?.focus({preventScroll: true});
}

function outcomeCard(s) {
  const isDemo = !$("demo").hidden && !s.sandbox_linked;
  const pending = s.timeline.some((event) => event.kind === "write_unverified" ||
    event.kind === "write_left_for_review");
  const slot = s.result?.date ? " · " + s.result.date + ", " + s.result.slot + " IST" : "";
  const recorded = isDemo ? "This action was saved in the demo." : "The transport system confirmed the update.";
  const summaries = {
    active: s.awaiting_confirmation ? ["Waiting for customer confirmation", "The proposed change has not been saved."] :
      ["Automation is on", "The chat collects the change and asks the customer to confirm before saving."],
    needs_review: ["Review this shipment", pending ? "Check the transport system before trying another update." :
      s.timeline.some((event) => event.kind === "no_reply_handoff") ?
        "The customer has not replied after one reminder. Take over to follow up." :
        "Read the conversation, then take over if the customer needs help."],
    human: ["An operator is handling this chat", "Reply to the customer below, or resume automation."],
    resolved: [(outcomes[s.outcome] || "Rescue recorded") + slot,
      s.outcome === "payment-mode" ? recorded + " Payment can still be pending." : recorded],
    returned: ["Return to sender recorded", recorded],
    opted_out: ["Customer opted out", pending ? "Outreach has stopped. Check Shipment history for the transport update." :
      "Outreach has stopped for this customer."],
    closed: ["Conversation closed", "Check the conversation for the reason."]
  };
  const [title, hint] = summaries[s.status] || ["Shipment", ""];
  $("case-next").dataset.state = s.awaiting_confirmation ? "awaiting_confirmation" : s.status;
  if ($("case-summary").textContent !== title) $("case-summary").textContent = title;
  if ($("case-hint").textContent !== hint) $("case-hint").textContent = hint;
}

async function loadDetail(focus = false) {
  if (!selected) return;
  const id = selected;
  const version = ++detailVersion;
  const s = await api("/api/ops/conversations/" + id);
  if (id !== selected || version !== detailVersion) return;
  current = s;
  $("empty").hidden = true;
  $("detail").hidden = false;
  $("awb").textContent = s.awb;
  $("shipment-meta").textContent = [s.brand, s.city, reasons[s.reason], languageName[s.language],
    s.sandbox_linked && "Live sandbox"].filter(Boolean).join(" · ");
  $("status").textContent = statuses[s.status];
  $("status").className = "case-status " + s.status;
  $("customer-link").href = s.chat_url;
  const hasPrimaryChatLink = !$("demo").hidden && s.status === "active";
  $("customer-link").className = hasPrimaryChatLink ? "primary" : "quiet";
  $("takeover").className = hasPrimaryChatLink ? "quiet" : "primary";
  $("takeover").hidden = terminal.has(s.status);
  $("takeover").textContent = s.status === "human" ? "Resume automation" : "Take over chat";
  $("reply").hidden = s.status !== "human" || !$("timeline").hidden;
  outcomeCard(s);
  renderMessages($("thread"), s.messages);
  const timeline = $("timeline");
  const signature = JSON.stringify(s.timeline);
  if (timeline.dataset.signature !== signature) {
    timeline.dataset.signature = signature;
    timeline.replaceChildren(...s.timeline.slice().reverse().map((event) => {
      const item = el("div", undefined, "timeline-item");
      item.append(el("strong", events[event.kind] || event.kind),
        el("time", [historyTime.format(event.at * 1000), outcomes[event.action],
          event.role && event.role[0].toUpperCase() + event.role.slice(1)].filter(Boolean).join(" · ")));
      return item;
    }));
  }
  if (focus) $("awb").focus();
}

async function refresh(fresh = false) {
  if (refreshing) return;
  refreshing = true;
  $("refresh").disabled = $("new-demo").disabled = true;
  try {
    const info = await api(fresh ? "/api/ops/demo" : "/api/ops/queue", fresh ? {} : undefined);
    $("login").hidden = true;
    $("desk").hidden = false;
    $("mode-label").hidden = false;
    $("demo").hidden = info.mode !== "demo";
    $("sandbox-proof").hidden = !info.can_import_sandbox;
    $("mode-label").textContent = info.mode === "demo" ? "Demo workspace" : "TMS sandbox";
    rows = info.rows;
    const m = info.metrics;
    $("contacted").textContent = m.contacted;
    $("resolved").textContent = m.resolved;
    $("resolved").title = m.rescued + " rescue actions, " + (m.resolved - m.rescued) + " returns";
    $("rescued").textContent = m.rescued_pct + "%";
    $("rescued").title = m.rescued + " rescue actions out of " + m.contacted + " chats started";
    $("median").textContent = m.median_minutes === null ? "—" : m.median_minutes < 1 ? "<1 min" : m.median_minutes + " min";
    if (fresh) {
      $("search").value = "";
      $("filter").value = "";
    }
    if (fresh || !rows.some((row) => row.id === selected)) {
      // Begin the public example on the simplest delivery rescue scenario.
      pick(rows.find((row) => row.awb === "DLV-10428")?.id || rows[0]?.id || null, false);
    } else {
      renderQueue();
      await loadDetail();
    }
    errorAt("error", null);
  } catch (err) {
    if (err.code === 401) {
      $("login").hidden = false;
      $("desk").hidden = true;
    }
    errorAt("error", err);
  } finally {
    $("initial").hidden = true;
    $("refresh").disabled = $("new-demo").disabled = refreshing = false;
  }
}

function showTab(activity) {
  $("tab-chat").setAttribute("aria-pressed", String(!activity));
  $("tab-time").setAttribute("aria-pressed", String(activity));
  $("thread").hidden = activity;
  $("timeline").hidden = !activity;
  $("reply").hidden = activity || current?.status !== "human";
}

async function opsAction(action, content, button) {
  if (!selected) return false;
  const id = selected;
  button.disabled = true;
  try {
    await api("/api/ops/conversations/" + id + "/" + action, content);
    if (selected === id) {
      await loadDetail();
      await refresh();
    }
    errorAt("error", null);
    return true;
  } catch (err) {
    errorAt("error", err);
    return false;
  } finally {
    button.disabled = false;
  }
}

function ops() {
  $("ops").hidden = false;
  $("guide").addEventListener("click", () => $("guide-dialog").showModal());
  $("search").addEventListener("input", renderQueue);
  $("filter").addEventListener("change", renderQueue);
  $("queue-all").addEventListener("click", () => {
    $("filter").value = "";
    renderQueue();
    if (!selected && rows.length) pick(rows[0].id, false);
  });
  $("queue-review").addEventListener("click", () => {
    $("filter").value = "needs_review";
    renderQueue();
    const review = rows.find((row) => row.status === "needs_review" &&
      (row.awb + " " + row.brand).toLowerCase().includes($("search").value.trim().toLowerCase()));
    if (!review) {
      pick(null, false);
      $("empty").querySelector("p").textContent = "No shipments need review in this view.";
    } else if (current?.status !== "needs_review") {
      pick(review.id, false);
    }
  });
  $("refresh").addEventListener("click", () => refresh());
  $("new-demo").addEventListener("click", () => {
    $("guide-dialog").close();
    refresh(true);
  });
  $("sandbox-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = $("sandbox-form").querySelector("button");
    button.disabled = true;
    errorAt("sandbox-error", null);
    try {
      const data = await api("/api/ops/sandbox", {
        awb: $("sandbox-awb").value.trim(),
        tms_api_key: $("sandbox-key").value.trim(),
      });
      $("sandbox-key").value = "";
      $("filter").value = "";
      $("search").value = "";
      $("guide-dialog").close();
      pick(data.conversation_id, false);
      await refresh();
    } catch (err) {
      errorAt("sandbox-error", err);
    } finally {
      button.disabled = false;
    }
  });
  $("tab-chat").addEventListener("click", () => showTab(false));
  $("tab-time").addEventListener("click", () => showTab(true));
  $("login").addEventListener("submit", (event) => {
    event.preventDefault();
    token = $("secret").value;
    sessionStorage.setItem("desk-token", token);
    $("secret").value = "";
    refresh();
  });
  $("takeover").addEventListener("click", async () => {
    if (!current) return;
    const action = current.status === "human" ? "resume" : "takeover";
    if (await opsAction(action, {}, $("takeover")) && action === "takeover" && current?.status === "human") {
      showTab(false);
      $("reply-text").focus();
    }
  });
  $("reply").addEventListener("submit", async (event) => {
    event.preventDefault();
    const text = $("reply-text");
    const value = text.value.trim();
    if (!value) return;
    if (await opsAction("reply", {text: value}, $("reply").querySelector("button")) && text.value.trim() === value) {
      text.value = "";
      if (!$("reply").hidden) text.focus();
    }
  });
  refresh();
  window.addEventListener("focus", () => { if ($("login").hidden) refresh(); });
  setInterval(() => {
    if (!document.hidden && $("login").hidden) refresh();
  }, 4500);
}

const chatCopy = {
  en: {
    locale: "en-IN", meta: "Delivery help", input: "Type a message", send: "Send", customer: "You", operator: "Support",
    stop: "Stop messages", stopTitle: "Stop messages?", keep: "Keep chat", stopBody: "Dellivery will stop sending messages about deliveries on this contact.",
    foot: "Dellivery will never ask for your card details here.", waiting: "Checking your reply…", retry: "Try again",
    active: ["Let's sort out your delivery", "Reply here to tell us what works for you."],
    confirm: ["Please check the proposed change", "Confirm it or type a correction."],
    human: ["Dellivery support", "A support executive is handling this chat."],
    review: ["With the service desk", "The team can read your messages here."],
    done: ["Delivery update recorded", "See the latest message for details."],
    payment: ["Payment link requested", "Follow the link from Dellivery to complete payment."],
    returned: ["Return recorded", "The parcel will be returned to the sender."],
    opted_out: ["Messages stopped", "Dellivery will stop contacting you through this chat."],
    closed: ["This conversation is closed", "You can still stop future messages."],
    yes: "Yes, correct", edit: "Make a correction", slot: "afternoon", retrySlot: "Try a new slot",
    address: "Correct the address", online: "I want to pay online", refusal: "I did not order this. Please return it.",
    sampleAddress: "Correct address: Flat 42, Lakeview Apartments, near the main gate, pincode 560038"
  },
  hinglish: {
    locale: "en-IN", meta: "Delivery help", input: "Message likhiye", send: "Bhejein", customer: "Aap", operator: "Support",
    stop: "Messages band karein", stopTitle: "Messages band karein?", keep: "Chat rakhein", stopBody: "Dellivery is contact par delivery messages bhejna band karegi.",
    foot: "Card details yahan share na karein.", waiting: "Aapka reply check ho raha hai…", retry: "Phir se try karein",
    active: ["Delivery mein help", "Yahan reply karke batayein kya theek rahega."],
    confirm: ["Change check kijiye", "Confirm karein ya correction likhein."],
    human: ["Dellivery support", "Support team is chat ko dekh rahi hai."],
    review: ["Service desk ke paas", "Team aapke messages yahan padh sakti hai."],
    done: ["Delivery update save ho gaya", "Latest message mein details dekhein."],
    payment: ["Payment link request ho gayi", "Payment ke liye Dellivery ka link use karein."],
    returned: ["Return save ho gaya", "Parcel sender ko wapas jayega."],
    opted_out: ["Messages band ho gaye", "Dellivery is chat par aur messages nahi bhejegi."],
    closed: ["Yeh chat band hai", "Aap aage ke messages abhi bhi band kar sakte hain."],
    yes: "Haan sahi hai", edit: "Correction likhein", slot: "dopahar", retrySlot: "Naya delivery slot",
    address: "Address sahi karein", online: "Mujhe online pay karna hai", refusal: "Maine order nahi kiya. Wapas bhejiye.",
  },
  hi: {
    locale: "hi-IN", meta: "डिलीवरी सहायता", input: "संदेश लिखें", send: "भेजें", customer: "आप", operator: "सहायता टीम",
    stop: "संदेश बंद करें", stopTitle: "संदेश बंद करें?", keep: "चैट रखें", stopBody: "Dellivery इस संपर्क पर डिलीवरी संदेश भेजना बंद कर देगी।",
    foot: "अपने कार्ड की जानकारी यहाँ साझा न करें।", waiting: "आपका जवाब देखा जा रहा है…", retry: "फिर कोशिश करें",
    active: ["डिलीवरी में मदद", "क्या ठीक रहेगा, यहाँ लिखें।"],
    confirm: ["बदलाव जाँचें", "पुष्टि करें या सुधार लिखें।"],
    human: ["Dellivery सहायता", "सहायता टीम यह चैट देख रही है।"],
    review: ["ऑपरेशन्स टीम के पास", "टीम आपके संदेश यहाँ पढ़ सकती है।"],
    done: ["डिलीवरी बदलाव दर्ज हुआ", "जानकारी के लिए अंतिम संदेश देखें।"],
    payment: ["भुगतान लिंक का अनुरोध हुआ", "भुगतान के लिए Dellivery का लिंक खोलें।"],
    returned: ["वापसी दर्ज हुई", "पार्सल प्रेषक को वापस जाएगा।"],
    opted_out: ["संदेश बंद हैं", "Dellivery इस चैट पर और संदेश नहीं भेजेगी।"],
    closed: ["यह चैट बंद है", "आप आगे आने वाले संदेश बंद कर सकते हैं।"],
    yes: "हाँ, सही है", edit: "सुधार लिखें", slot: "दोपहर", retrySlot: "नई डिलीवरी का समय",
    address: "पता सुधारें", online: "मैं ऑनलाइन भुगतान करना चाहता हूँ", refusal: "मैंने ऑर्डर नहीं किया। वापस भेजें।"
  },
  ta: {
    locale: "ta-IN", meta: "விநியோக உதவி", input: "செய்தியை எழுதவும்", send: "அனுப்பு", customer: "நீங்கள்", operator: "உதவிக் குழு",
    stop: "செய்திகளை நிறுத்து", stopTitle: "செய்திகளை நிறுத்தவா?", keep: "தொடரவும்", stopBody: "இந்தத் தொடர்புக்கு விநியோகச் செய்திகளை அனுப்புவதை Dellivery நிறுத்தும்.",
    foot: "அட்டை விவரங்களை இங்கு பகிர வேண்டாம்.", waiting: "உங்கள் பதிலைச் சரிபார்க்கிறோம்…", retry: "முயற்சி செய்",
    active: ["விநியோக உதவி", "உங்களுக்கு எது வசதி என்பதை இங்கே எழுதுங்கள்."],
    confirm: ["மாற்றத்தைச் சரிபார்க்கவும்", "உறுதிப்படுத்துங்கள் அல்லது திருத்தத்தை எழுதுங்கள்."],
    human: ["Dellivery உதவி", "ஒரு உதவியாளர் இந்த உரையாடலைக் கவனிக்கிறார்."],
    review: ["சேவைக் குழுவிடம் உள்ளது", "உங்கள் செய்திகளை குழு இங்கே படிக்கலாம்."],
    done: ["விநியோக மாற்றம் பதிவு செய்யப்பட்டது", "விவரங்களுக்கு கடைசிச் செய்தியைப் பார்க்கவும்."],
    payment: ["கட்டண இணைப்பு கோரப்பட்டது", "கட்டணத்திற்கு Dellivery அனுப்பிய இணைப்பைப் பயன்படுத்தவும்."],
    returned: ["திருப்பி அனுப்புவது பதிவு செய்யப்பட்டது", "பார்சல் அனுப்புநரிடம் திருப்பப்படும்."],
    opted_out: ["செய்திகள் நிறுத்தப்பட்டன", "இந்த உரையாடலில் Dellivery மேலும் செய்திகளை அனுப்பாது."],
    closed: ["இந்த உரையாடல் முடிந்தது", "எதிர்காலச் செய்திகளை இன்னும் நிறுத்தலாம்."],
    yes: "ஆம், சரி", edit: "திருத்தத்தை எழுதுங்கள்", slot: "பிற்பகல்", retrySlot: "புதிய விநியோக நேரம்",
    address: "முகவரியைத் திருத்து", online: "ஆன்லைனில் செலுத்தலாமா?", refusal: "ஆர்டர் செய்யவில்லை. திருப்பி அனுப்புங்கள்."
  }
};

function nextDeliveryDay() {
  const parts = new Intl.DateTimeFormat("en", {timeZone: "Asia/Kolkata", day: "2-digit", month: "2-digit", year: "numeric"})
    .formatToParts(new Date());
  const values = Object.fromEntries(parts.map(({type, value}) => [type, value]));
  const next = new Date(Date.UTC(+values.year, +values.month - 1, +values.day + 1));
  if (next.getUTCDay() === 0) next.setUTCDate(next.getUTCDate() + 1);
  return next;
}

function quickReplies(s, copy) {
  if (s.status !== "active") return [];
  if (s.can_confirm) return [[copy.yes, copy.yes], [copy.edit, ""]];
  const next = nextDeliveryDay();
  const date = next.toISOString().slice(0, 10);
  const day = new Intl.DateTimeFormat(copy.locale, {weekday: "short", month: "short", day: "numeric", timeZone: "UTC"}).format(next);
  const delivery = [day + " · " + copy.slot, date + " " + copy.slot];
  if (s.reason === "ADDRESS_ISSUE") {
    return [[copy.address, s.demo && s.language === "en" ? copy.sampleAddress : ""], delivery];
  }
  if (s.reason === "COD_NOT_READY") return [[copy.online, copy.online], delivery];
  if (s.reason === "CUSTOMER_REFUSED") return [[copy.refusal, copy.refusal], delivery];
  return [delivery];
}

function chat() {
  $("chat").hidden = false;
  const [id, key] = location.hash.slice(1).split(".");
  const path = "/api/chat/" + encodeURIComponent(id);
  const input = $("chat-text");
  const button = $("chat-send");
  let sending = false;
  let reading = false;
  let turnVersion = 0;
  let confirmed = null;
  let failed = null;
  let copy = chatCopy.en;
  const dialog = $("stop-dialog");

  function setError(error) {
    errorAt("chat-error", error);
    $("chat-retry").hidden = !error;
  }
  function suggestions(s) {
    const replies = quickReplies(s, copy);
    const target = $("chat-suggestions");
    const signature = JSON.stringify(replies);
    if (target.dataset.signature !== signature) {
      target.dataset.signature = signature;
      target.replaceChildren(...replies.map(([label, text]) => {
        const choice = el("button", label);
        choice.type = "button";
        choice.addEventListener("click", () => {
          input.value = text;
          input.focus();
        });
        return choice;
      }));
    }
    target.hidden = sending || replies.length === 0;
  }
  function show(s) {
    confirmed = s;
    copy = chatCopy[s.language] || chatCopy.en;
    $("chat").lang = s.language === "hinglish" ? "hi-Latn" : s.language;
    $("chat-meta").textContent = s.brand + " · " + s.awb;
    $("chat-demo").hidden = !s.demo;
    const stage = s.status === "resolved" ? (s.outcome === "payment-mode" ? "payment" : "done") :
      s.status === "active" && s.can_confirm ? "confirm" : s.status === "needs_review" ? "review" : s.status;
    const [title, hint] = copy[stage] || copy.active;
    $("chat-context").hidden = false;
    if ($("chat-context-title").textContent !== title) $("chat-context-title").textContent = title;
    if ($("chat-context-body").textContent !== hint) $("chat-context-body").textContent = hint;
    input.placeholder = copy.input;
    input.setAttribute("aria-label", copy.input);
    button.textContent = copy.send;
    $("chat-retry").textContent = copy.retry;
    $("chat-busy").textContent = copy.waiting;
    $("chat-stop").textContent = copy.stop;
    $("chat-stop").hidden = s.status === "opted_out";
    $("chat-form").hidden = terminal.has(s.status);
    $("chat-foot").textContent = s.status === "opted_out" ? "" : copy.foot;
    renderMessages($("chat-thread"), s.messages, ["Dellivery", copy.customer, copy.operator]);
    suggestions(s);
  }
  async function read() {
    if (sending || reading) return;
    reading = true;
    const version = turnVersion;
    try {
      const result = await api(path, undefined, key);
      if (version !== turnVersion) return;
      show(result);
      if (!failed) setError(null);
    } catch (err) {
      if (!failed) {
        setError(err.code === 404 ? new Error("This chat link is no longer active. Ask the desk for a new link.") : err);
        if (err.code === 404) {
          $("chat-form").hidden = $("chat-stop").hidden = $("chat-suggestions").hidden = true;
        }
      }
    } finally {
      reading = false;
    }
  }
  async function send(text) {
    if (!text || sending) return;
    const previous = failed?.text === text ? failed : null;
    const payload = previous || {text, request_id: crypto.randomUUID()};
    ++turnVersion;
    sending = button.disabled = input.readOnly = true;
    $("chat-stop").disabled = true;
    $("chat-busy").hidden = false;
    $("chat-suggestions").hidden = true;
    setError(null);
    try {
      const result = await api(path, payload, key);
      failed = null;
      input.value = "";
      show(result);
    } catch (err) {
      failed = payload;
      setError(err);
    } finally {
      sending = button.disabled = input.readOnly = false;
      $("chat-stop").disabled = false;
      $("chat-busy").hidden = true;
      if (confirmed) suggestions(confirmed);
      if (!$("chat-form").hidden) input.focus();
    }
  }
  if (!id || !key) {
    errorAt("chat-error", new Error("Open the customer chat link from the delivery desk."));
    return;
  }
  $("chat-form").addEventListener("submit", (event) => {
    event.preventDefault();
    send(input.value.trim());
  });
  $("chat-retry").addEventListener("click", () => failed ? send(failed.text) : read());
  $("chat-stop").addEventListener("click", () => {
    dialog.returnValue = "";
    $("stop-title").textContent = copy.stopTitle;
    $("stop-body").textContent = copy.stopBody;
    $("stop-cancel").textContent = copy.keep;
    $("stop-confirm").textContent = copy.stop;
    dialog.showModal();
  });
  dialog.addEventListener("close", () => { if (dialog.returnValue === "stop") send("STOP"); });
  window.addEventListener("hashchange", () => location.reload());
  read();
  setInterval(() => { if (!document.hidden) read(); }, 3000);
}

if (location.pathname === "/chat") chat();
else ops();
