const state = {
  view: location.hash === "#review" ? "review" : "overview",
  stats: null,
  messages: [],
  reviews: [],
  selectedId: null,
  fingerprint: "",
  error: "",
};

const COPY = {
  billing: "Billing",
  technical: "Technical",
  sales: "Sales",
  account: "Account",
  feedback: "Feedback",
  spam: "Spam",
  other: "Other",
  low: "Low",
  medium: "Medium",
  high: "High",
  urgent: "Urgent",
  positive: "Positive",
  neutral: "Neutral",
  negative: "Negative",
  email: "Email",
  chat: "Chat",
  form: "Form",
  api: "API",
};

const REASONS = {
  high_confidence: "Cleared the confidence gate",
  low_confidence: "Below the confidence gate",
  sensitive_content: "Sensitive policy · a person sends this",
};

function el(tag, attrs, children) {
  const node = document.createElement(tag);
  Object.entries(attrs || {}).forEach(([key, value]) => {
    if (value == null || value === false) return;
    if (key === "class") node.className = value;
    else if (key === "text") node.textContent = String(value);
    else if (key.startsWith("on") && typeof value === "function") {
      node.addEventListener(key.slice(2).toLowerCase(), value);
    } else node.setAttribute(key, String(value));
  });
  (children || []).forEach((child) => {
    if (child == null) return;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  });
  return node;
}

function hashHue(value) {
  let hash = 0;
  for (const char of value) hash = (hash * 31 + char.charCodeAt(0)) >>> 0;
  return hash % 360;
}

function senderParts(sender) {
  const match = sender.match(/^\s*([^<]+?)\s*<([^>]+)>\s*$/);
  if (match) return { name: match[1], email: match[2] };
  if (sender.includes("@")) return { name: sender, email: sender };
  return { name: sender, email: "" };
}

function initials(name) {
  if (name.includes("@")) return name.slice(0, 2).toUpperCase();
  const parts = name.split(/\s+/).filter(Boolean);
  return ((parts[0]?.[0] || "?") + (parts[1]?.[0] || "")).toUpperCase();
}

function avatar(sender) {
  const { name } = senderParts(sender);
  const hue = hashHue(name);
  const light = document.documentElement.dataset.theme !== "light";
  const color = light ? `hsl(${hue} 80% 78%)` : `hsl(${hue} 55% 28%)`;
  const background = `hsl(${hue} 70% 52% / 0.18)`;
  return el("span", {
    class: "avatar",
    style: `color:${color};background:${background}`,
    text: initials(name),
    "aria-hidden": "true",
  });
}

function ago(iso) {
  const seconds = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (seconds < 45) return "just now";
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 36) return `${hours}h ago`;
  return `${Math.round(hours / 24)}d ago`;
}

function percent(confidence) {
  return `${Math.round(confidence * 100)}%`;
}

function barClass(confidence) {
  if (confidence >= 0.8) return "high";
  if (confidence >= 0.6) return "mid";
  return "low";
}

function pill(kind, label) {
  return el("span", { class: `pill ${kind}`, text: label || COPY[kind] || kind });
}

function confidence(value) {
  return el("div", { class: "conf" }, [
    el("b", { text: percent(value) }),
    el("div", { class: "meter", role: "img", "aria-label": `Confidence ${percent(value)}` }, [
      el("span", { class: barClass(value), style: `width:${Math.round(value * 100)}%` }),
    ]),
  ]);
}

function deliveryLine(delivery) {
  if (delivery.outcome === "success") {
    const noun = delivery.attempts === 1 ? "attempt" : "attempts";
    return `Delivered · HTTP ${delivery.last_status_code} · ${delivery.attempts} ${noun}`;
  }
  if (delivery.outcome === "failed") {
    return `Failed · ${delivery.last_error || "error"} · ${delivery.attempts} attempts`;
  }
  if (delivery.outcome === "skipped") return "Webhook URL not configured";
  return "Held — nothing sent yet";
}

function toast(text) {
  const node = el("div", { class: "toast", text });
  document.getElementById("toasts").append(node);
  setTimeout(() => node.remove(), 3400);
}

function errorText(payload) {
  if (!payload) return "Request failed";
  if (Array.isArray(payload.detail)) return payload.detail.map((item) => item.msg).join(" ");
  return payload.detail || "Request failed";
}

async function refresh() {
  try {
    const [statsRes, messagesRes, reviewsRes] = await Promise.all([
      fetch("/api/stats"),
      fetch("/api/messages?limit=20"),
      fetch("/api/review-queue"),
    ]);
    if (!statsRes.ok || !messagesRes.ok || !reviewsRes.ok) throw new Error("status");
    const stats = await statsRes.json();
    const messages = await messagesRes.json();
    const reviews = await reviewsRes.json();
    const fingerprint = JSON.stringify({ stats, messages, reviews, view: state.view });
    state.error = "";
    state.stats = stats;
    state.messages = messages;
    state.reviews = reviews;
    if (!messages.some((item) => item.id === state.selectedId)) {
      state.selectedId = messages[0]?.id || null;
    }
    if (fingerprint === state.fingerprint) return;
    state.fingerprint = fingerprint;
    render();
  } catch {
    state.error = "The console could not reach the triage API.";
    render();
  }
}

function render() {
  const main = document.getElementById("main");
  const count = document.getElementById("review-count");
  const mode = document.getElementById("mode-chip");
  if (state.stats) {
    count.textContent = String(state.stats.pending_review);
    const label = state.stats.triage_mode === "llm" ? "LLM" : "Offline rules";
    mode.textContent = `${label} · ${state.stats.confidence_threshold.toFixed(2)}`;
  }
  document.querySelectorAll(".views button").forEach((button) => {
    button.classList.toggle("active", button.dataset.view === state.view);
  });
  main.replaceChildren();
  if (state.error) {
    main.append(el("div", { class: "error-banner", text: state.error }));
    return;
  }
  if (!state.stats) return;
  main.append(state.view === "review" ? renderReview() : renderOverview());
}

function renderOverview() {
  const stats = state.stats;
  const recent = state.messages.slice(0, 8);
  const selected = state.messages.find((item) => item.id === state.selectedId) || recent[0];
  const wrap = el("div", {}, [
    el("div", { class: "page-head" }, [
      el("div", {}, [
        el("p", { class: "kicker", text: "Overview" }),
        el("h1", { text: "Triage console" }),
      ]),
      el("p", {
        class: "lede",
        text: `${stats.total} fictional messages in the synthetic inbox. High-confidence items can leave on their own. Sensitive ones wait.`,
      }),
    ]),
    el("section", { class: "kpis", "aria-label": "Triage statistics" }, [
      kpi("Ingested", stats.total, "Synthetic demo inbox", 1, true),
      kpi("Auto-dispatched", stats.auto_dispatched, "Cleared the gate", ratio(stats.auto_dispatched, stats.total)),
      kpi("Awaiting review", stats.pending_review, "Human checkpoint", ratio(stats.pending_review, stats.total)),
      kpi("Avg confidence", percent(stats.average_confidence), "Across this inbox", stats.average_confidence),
    ]),
    el("div", { class: "layout" }, [
      messagePanel(recent, stats.total, selected?.id),
      selected ? inspector(selected) : emptyInbox(),
    ]),
    policy(stats),
  ]);
  return wrap;
}

function ratio(part, whole) {
  if (!whole) return 0;
  return part / whole;
}

function kpi(label, value, foot, meter, accent) {
  return el("article", { class: accent ? "kpi accent" : "kpi" }, [
    el("div", { class: "kpi-label", text: label }),
    el("div", { class: "kpi-value", text: String(value) }),
    el("div", { class: "kpi-meter" }, [el("span", { style: `width:${Math.round(meter * 100)}%` })]),
    el("div", { class: "kpi-foot", text: foot }),
  ]);
}

function messagePanel(messages, total, selectedId) {
  const body = el("tbody");
  messages.forEach((message) => {
    const person = senderParts(message.sender);
    const selected = message.id === selectedId;
    body.append(
      el(
        "tr",
        {
          class: selected ? "is-selected" : "",
          tabIndex: "0",
          onClick: () => select(message.id),
          onKeydown: (event) => {
            if (event.key === "Enter" || event.key === " ") {
              event.preventDefault();
              select(message.id);
            }
          },
        },
        [
          el("td", {}, [
            el("div", { class: "cell" }, [
              el("div", { class: "who" }, [
                avatar(message.sender),
                el("div", {}, [el("strong", { text: person.name }), el("span", { text: person.email || COPY[message.source] })]),
              ]),
            ]),
          ]),
          el("td", {}, [el("div", { class: "cell" }, [el("span", { class: "subject", text: message.subject })])]),
          el("td", {}, [
            el("div", { class: "cell labels" }, [
              pill(message.classification.category),
              pill(message.classification.priority),
            ]),
          ]),
          el("td", {}, [el("div", { class: "cell" }, [confidence(message.classification.confidence)])]),
          el("td", {}, [
            el("div", { class: "cell" }, [
              pill(
                message.routing.decision === "auto_dispatch" ? "auto" : "review",
                message.routing.decision === "auto_dispatch" ? "Auto" : "Review",
              ),
            ]),
          ]),
        ],
      ),
    );
  });
  return el("section", { class: "panel" }, [
    el("div", { class: "panel-head" }, [
      el("h2", { text: "Latest messages" }),
      el("span", { class: "quiet", text: total ? `Showing ${messages.length} of ${total}` : "Empty inbox" }),
    ]),
    messages.length
      ? el("div", { class: "table-scroll" }, [
          el("table", {}, [
            el("thead", {}, [
              el("tr", {}, ["Sender", "Subject", "Class", "Confidence", "Route"].map((label) => el("th", { text: label }))),
            ]),
            body,
          ]),
        ])
      : emptyInbox(),
  ]);
}

function select(id) {
  state.selectedId = id;
  state.fingerprint = "";
  render();
}

function inspector(message) {
  const person = senderParts(message.sender);
  const classification = message.classification;
  return el("aside", { class: "panel inspector" }, [
    el("div", { class: "inspector-top" }, [
      pill(
        message.routing.decision === "auto_dispatch" ? "auto" : "review",
        message.routing.decision === "auto_dispatch" ? "Auto-dispatched" : "Needs a person",
      ),
      el("span", { class: "quiet", text: ago(message.created_at) }),
    ]),
    el("div", { class: "who" }, [
      avatar(message.sender),
      el("div", {}, [el("strong", { text: person.name }), el("span", { text: person.email || COPY[message.source] })]),
    ]),
    el("h2", { text: message.subject }),
    el("p", { class: "message-body", text: message.body }),
    el("div", { class: "row-between" }, [
      confidence(classification.confidence),
      pill(classification.sentiment),
    ]),
    el("div", { class: "meta" }, [
      meta("Intent", classification.intent),
      meta("Delivery", deliveryLine(message.delivery)),
    ]),
    el("div", { class: "draft" }, [
      el("span", { class: "kicker", text: "Suggested reply" }),
      el("p", { text: classification.suggested_reply }),
    ]),
    el("div", { class: "signal-wrap" }, [
      el("span", { class: "kicker", text: "Signals" }),
      el(
        "div",
        { class: "signals" },
        (classification.signals.length ? classification.signals : ["none"]).map((signal) =>
          el("span", { class: "signal", text: signal }),
        ),
      ),
    ]),
    el("p", {
      class: "model",
      text: `${classification.model} · ${message.idempotency_key || message.id.slice(0, 8)}`,
    }),
  ]);
}

function meta(label, value) {
  return el("div", {}, [el("span", { text: label }), el("strong", { text: value })]);
}

function policy(stats) {
  const gate = stats.confidence_threshold.toFixed(2);
  return el("section", { class: "policy", "aria-label": "Routing policy" }, [
    step("01", "Classify", "Category, priority, sentiment, intent, and a draft reply."),
    step("02", "Gate", `Auto-send at ${gate} and above. Refunds, legal, and erasure always wait.`),
    step("03", "Deliver", "Webhook with exponential backoff, or a person in the review queue."),
  ]);
}

function step(number, title, text) {
  return el("article", {}, [
    el("div", { class: "step", text: number }),
    el("h3", { text: title }),
    el("p", { text }),
  ]);
}

function renderReview() {
  const reviews = state.reviews;
  const featured = reviews[0];
  const side = reviews.slice(1, 3);
  const rest = reviews.slice(3);
  const head = el("div", { class: "page-head review-head" }, [
    el("div", {}, [
      el("p", { class: "kicker", text: "Human review" }),
      el("h1", { text: reviews.length ? `${reviews.length} waiting` : "Queue is clear" }),
    ]),
    el("p", {
      class: "lede",
      text: "Low-confidence mail and anything sensitive stays here until someone approves or rejects it. Approval is what sends the webhook.",
    }),
  ]);
  if (!featured) {
    return el("div", {}, [
      head,
      el("section", { class: "panel empty" }, [
        el("h2", { text: "Nothing is waiting" }),
        el("p", { text: "New low-confidence or sensitive messages will land here." }),
      ]),
    ]);
  }
  return el("div", {}, [
    head,
    el("div", { class: "review-layout" }, [
      reviewCard(featured, true),
      el("div", { class: "stack" }, side.map((item) => reviewCard(item, false))),
    ]),
    rest.length ? el("div", { class: "mini-list" }, rest.map(miniRow)) : null,
  ]);
}

function reviewCard(message, featured) {
  const person = senderParts(message.sender);
  const classification = message.classification;
  return el("article", { class: `review-card ${classification.priority}` }, [
    el("div", { class: "row-between" }, [
      el("div", { class: "who" }, [
        avatar(message.sender),
        el("div", {}, [el("strong", { text: person.name }), el("span", { text: `${ago(message.created_at)} · ${COPY[message.source]}` })]),
      ]),
      pill(classification.priority),
    ]),
    el(featured ? "h3" : "h3", { text: message.subject }),
    el("div", { class: "labels" }, [
      pill(classification.category),
      pill(classification.sentiment),
      pill("review", "Needs a person"),
    ]),
    el("p", { class: "hold", text: REASONS[message.routing.reason] || message.routing.reason }),
    confidence(classification.confidence),
    featured ? el("p", { class: "hold", text: classification.intent }) : null,
    featured ? el("p", { class: "message-body", text: message.body }) : null,
    featured
      ? el("div", { class: "draft" }, [
          el("span", { class: "kicker", text: "Suggested reply" }),
          el("p", { text: classification.suggested_reply }),
        ])
      : null,
    actions(message.review.id, featured),
  ]);
}

function miniRow(message) {
  const person = senderParts(message.sender);
  return el("article", { class: "mini" }, [
    el("div", { class: "who" }, [
      avatar(message.sender),
      el("div", {}, [el("strong", { text: person.name }), el("span", { text: ago(message.created_at) })]),
    ]),
    el("div", {}, [
      el("strong", { text: message.subject }),
      el("div", { class: "hold", text: REASONS[message.routing.reason] || message.routing.reason }),
    ]),
    confidence(message.classification.confidence),
    actions(message.review.id),
  ]);
}

function actions(reviewId, featured) {
  return el("div", { class: "actions" }, [
    el(
      "button",
      { class: "btn primary", type: "button", onClick: () => decide(reviewId, "approve") },
      [featured ? "Approve and dispatch" : "Approve"],
    ),
    el("button", { class: "btn ghost", type: "button", onClick: () => decide(reviewId, "reject") }, ["Reject"]),
  ]);
}

async function decide(reviewId, action) {
  const note =
    action === "approve"
      ? "Approved from the demonstration console."
      : "Rejected from the demonstration console.";
  const response = await fetch(`/api/review-queue/${reviewId}/${action}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ note }),
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    toast(errorText(payload));
    return;
  }
  toast(action === "approve" ? "Approved and dispatched." : "Rejected. Nothing was sent.");
  state.fingerprint = "";
  await refresh();
}

function emptyInbox() {
  return el("div", { class: "empty" }, [
    el("h2", { text: "Inbox is empty" }),
    el("p", { text: "Load the fictional sample set, or triage a message of your own." }),
    el("button", { class: "btn primary", type: "button", onClick: loadSamples }, ["Load sample inbox"]),
  ]);
}

async function loadSamples() {
  const response = await fetch("/api/demo/seed", { method: "POST" });
  if (!response.ok) {
    toast("Sample inbox could not be loaded.");
    return;
  }
  state.fingerprint = "";
  await refresh();
}

function setView(view) {
  state.view = view;
  const next = view === "review" ? "#review" : "#overview";
  if (location.hash !== next) history.replaceState(null, "", next);
  state.fingerprint = "";
  render();
}

function bindChrome() {
  document.querySelectorAll(".views button").forEach((button) => {
    button.addEventListener("click", () => setView(button.dataset.view));
  });
  document.getElementById("theme-toggle").addEventListener("click", () => {
    const next = document.documentElement.dataset.theme === "light" ? "dark" : "light";
    document.documentElement.dataset.theme = next;
    localStorage.setItem("triage-theme", next);
    state.fingerprint = "";
    render();
  });
  const dialog = document.getElementById("composer");
  document.getElementById("open-composer").addEventListener("click", () => dialog.showModal());
  document.getElementById("close-composer").addEventListener("click", () => dialog.close());
  document.getElementById("cancel-composer").addEventListener("click", () => dialog.close());
  document.getElementById("composer-form").addEventListener("submit", onSubmit);
  window.addEventListener("hashchange", () => {
    const view = location.hash === "#review" ? "review" : "overview";
    if (view !== state.view) setView(view);
  });
}

async function onSubmit(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const data = Object.fromEntries(new FormData(form));
  const body = {
    source: data.source,
    sender: String(data.sender || "").trim(),
    subject: String(data.subject || "").trim(),
    body: String(data.body || "").trim(),
  };
  const key = String(data.idempotency_key || "").trim();
  if (key) body.idempotency_key = key;
  const button = form.querySelector("button[type=submit]");
  button.disabled = true;
  try {
    const response = await fetch("/api/messages", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      toast(errorText(payload));
      return;
    }
    form.reset();
    document.getElementById("composer").close();
    state.selectedId = payload.id;
    toast(payload.routing.decision === "auto_dispatch" ? "Triaged and dispatched." : "Triaged into the review queue.");
    setView("overview");
    state.fingerprint = "";
    await refresh();
  } finally {
    button.disabled = false;
  }
}

document.addEventListener("DOMContentLoaded", () => {
  bindChrome();
  refresh();
  setInterval(refresh, 5000);
});
