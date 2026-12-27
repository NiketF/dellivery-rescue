"use strict";
const $ = (id) => document.getElementById(id);
const terminal = new Set(["resolved", "returned", "closed", "opted_out"]);
const statuses = {
  active: "In progress", needs_review: "Needs review", human: "Human takeover",
  resolved: "Resolved", returned: "Returned", closed: "Closed", opted_out: "Opted out"
};
const reasons = {
  ADDRESS_ISSUE: "Address issue", CUSTOMER_NOT_REACHABLE: "Customer unreachable",
  COD_NOT_READY: "Cash unavailable", CUSTOMER_REFUSED: "Customer refused",
  FUTURE_DELIVERY_REQUESTED: "Future delivery requested"
};
const events = {
  ndr_received: "NDR imported", outreach_started: "Outreach started",
  write_started: "TMS update requested", write_confirmed: "TMS update confirmed",
  write_unverified: "TMS response unverified", reminder_sent: "Reminder sent",
  no_reply_handoff: "No reply · sent to ops", human_takeover: "Operator took over",
  automation_resumed: "Automation resumed", contact_suppressed: "Opt-out applied",
  conversation_closed: "Conversation closed", write_left_for_review: "Earlier update left for review",
  message: "Chat message"
};
const operations = {
  reattempt: "Re-attempt", address: "Address correction", "payment-mode": "Online payment",
  rto: "Return to sender", "opt-out": "Opt-out", close_politely: "Abuse / closed"
};
const clock = new Intl.DateTimeFormat(undefined, {hour: "numeric", minute: "2-digit"});
const historyTime = new Intl.DateTimeFormat(undefined, {month: "short", day: "numeric", hour: "numeric", minute: "2-digit"});
let token = sessionStorage.getItem("desk-token") || "";
let rows = [];
let selected = null;
let current = null;
let refreshing = false;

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

function renderMessages(target, messages) {
  const signature = JSON.stringify(messages);
  if (target.dataset.signature === signature) return;
  target.dataset.signature = signature;
  target.replaceChildren(...messages.map((line) => {
    const card = el("div", undefined, "bubble " + line.role);
    const role = {agent: "Dellivery", customer: "Customer", operator: "Operator"}[line.role];
    card.append(el("p", line.text), el("small", role + " · " + clock.format(line.at * 1000)));
    return card;
  }));
  target.scrollTop = target.scrollHeight;
}

function renderQueue() {
  const search = $("search").value.trim().toLowerCase();
  const filter = $("filter").value;
  const shown = rows.filter((row) => (!filter || filter === row.status) &&
    (!search || (row.awb + " " + row.brand).toLowerCase().includes(search)));
  $("count").textContent = shown.length + " shipments";
  $("queue-list").replaceChildren(...shown.map((row) => {
    const button = el("button", undefined, "row");
    button.type = "button";
    button.setAttribute("aria-current", String(row.id === selected));
    button.append(el("strong", row.awb), el("small", row.brand + " · " + reasons[row.reason]),
      el("span", statuses[row.status], "pill " + row.status));
    button.addEventListener("click", () => {
      if (row.id === selected && current) return;
      selected = row.id;
      current = null;
      $("detail").hidden = true;
      $("empty").hidden = false;
      $("empty").querySelector("p").textContent = "Loading conversation…";
      $("reply-text").value = "";
      showTab(false);
      renderQueue();
      button.closest("#queue-list").querySelector("[aria-current=true]")?.focus();
      loadDetail().catch((err) => errorAt("error", err));
    });
    return button;
  }));
  if (!shown.length) $("queue-list").append(el("p", "No shipments match these filters.", "empty"));
}

async function loadDetail() {
  if (!selected) return;
  const id = selected;
  const detail = await api("/api/ops/conversations/" + id);
  if (id !== selected) return;
  current = detail;
  $("empty").hidden = true;
  $("detail").hidden = false;
  $("awb").textContent = detail.awb;
  $("shipment-meta").textContent = [detail.brand, detail.city, reasons[detail.reason]].filter(Boolean).join(" · ");
  $("status").textContent = statuses[detail.status];
  $("status").className = "pill " + detail.status;
  $("customer-link").href = detail.chat_url;
  $("takeover").hidden = terminal.has(detail.status);
  $("takeover").textContent = detail.status === "human" ? "Resume automation" : "Take over";
  $("reply").hidden = detail.status !== "human" || !$("timeline").hidden;
  renderMessages($("thread"), detail.messages);
  $("timeline").replaceChildren(...detail.timeline.slice().reverse().map((event) => {
    const item = el("div", undefined, "timeline-item");
    item.append(el("strong", events[event.kind] || event.kind),
      el("time", [historyTime.format(event.at * 1000), operations[event.action], event.role, event.status]
        .filter(Boolean).join(" · ")));
    return item;
  }));
}

async function refresh() {
  if (refreshing) return;
  refreshing = true;
  try {
    const info = await api("/api/ops/queue");
    $("login").hidden = true;
    $("desk").hidden = false;
    $("mode").hidden = false;
    $("mode-label").textContent = info.mode === "demo" ? "Demo workspace" : "TMS sandbox";
    rows = info.rows;
    selected ||= rows[0]?.id;
    const m = info.metrics;
    $("contacted").textContent = m.contacted;
    $("resolved").textContent = m.resolved;
    $("rescued").textContent = m.rescued_pct + "%";
    $("median").textContent = m.median_minutes === null ? "–" : m.median_minutes + " min";
    const focused = document.activeElement?.closest(".row");
    if (!focused || !$("queue-list").contains(focused)) renderQueue();
    await loadDetail();
    errorAt("error", null);
  } catch (err) {
    if (err.code === 401) {
      $("login").hidden = false;
      $("desk").hidden = true;
    }
    errorAt("error", err);
  } finally {
    refreshing = false;
  }
}

function showTab(timeline) {
  $("tab-chat").setAttribute("aria-pressed", String(!timeline));
  $("tab-time").setAttribute("aria-pressed", String(timeline));
  $("thread").hidden = timeline;
  $("timeline").hidden = !timeline;
  $("reply").hidden = timeline || current?.status !== "human";
}

function ops() {
  $("ops").hidden = false;
  $("search").addEventListener("input", renderQueue);
  $("filter").addEventListener("change", renderQueue);
  $("refresh").addEventListener("click", refresh);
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
    $("takeover").disabled = true;
    const action = current.status === "human" ? "resume" : "takeover";
    try {
      await api("/api/ops/conversations/" + current.id + "/" + action, {});
      await refresh();
    } catch (err) {
      errorAt("error", err);
    } finally {
      $("takeover").disabled = false;
    }
  });
  $("reply").addEventListener("submit", async (event) => {
    event.preventDefault();
    const text = $("reply-text");
    if (!text.value.trim() || !selected) return;
    const button = $("reply").querySelector("button");
    button.disabled = true;
    try {
      await api("/api/ops/conversations/" + selected + "/reply", {text: text.value});
      text.value = "";
      await loadDetail();
      errorAt("error", null);
    } catch (err) {
      errorAt("error", err);
    } finally {
      button.disabled = false;
    }
  });
  refresh();
  setInterval(() => {
    if (!document.hidden && $("login").hidden) refresh();
  }, 5000);
}

function chat() {
  $("chat").hidden = false;
  const [id, key] = location.hash.slice(1).split(".");
  const path = "/api/chat/" + encodeURIComponent(id);
  const input = $("chat-text");
  const button = $("chat-form").querySelector("button");
  let sending = false;
  let retry = null;
  function show(s) {
    $("chat-meta").textContent = s.brand + " · " + s.awb;
    renderMessages($("chat-thread"), s.messages);
    // A resolved customer can still exercise the opt-out right.
    $("chat-form").hidden = s.status === "opted_out";
    $("chat-foot").textContent = s.status === "opted_out" ? "Future outreach is disabled." :
      terminal.has(s.status) ? "This delivery chat has ended. Send STOP to opt out." :
      "Send STOP to opt out.";
  }
  async function read() {
    if (sending) return;
    try {
      const s = await api(path, undefined, key);
      if (!sending) show(s);
      errorAt("chat-error", null);
    } catch (err) {
      errorAt("chat-error", err);
    }
  }
  if (!id || !key) {
    $("chat-form").hidden = true;
    errorAt("chat-error", new Error("Open the customer chat link from the shipment."));
    return;
  }
  $("chat-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const text = input.value.trim();
    if (sending || !text) return;
    if (!retry || retry.text !== text) retry = {text, request_id: crypto.randomUUID()};
    sending = button.disabled = input.readOnly = true;
    try {
      show(await api(path, retry, key));
      input.value = "";
      retry = null;
      errorAt("chat-error", null);
    } catch (err) {
      errorAt("chat-error", err);
    } finally {
      sending = button.disabled = input.readOnly = false;
      if (!$("chat-form").hidden) input.focus();
    }
  });
  read();
  setInterval(() => { if (!document.hidden) read(); }, 3000);
}

if (location.pathname === "/chat") chat();
else ops();
