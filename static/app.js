const $ = (sel) => document.querySelector(sel);
const LABEL = { gemini: "Gemini", ollama: "Ollama" };
const history = []; // only successful exchanges are kept
let busy = false;

/* ---------- helpers ---------- */
function esc(s) {
  return s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

// Minimal, safe formatting: code fences, inline code, bold, line breaks.
function renderText(text) {
  return text
    .split("```")
    .map((part, i) => {
      if (i % 2 === 1) {
        const code = part.replace(/^[\w+-]*\n/, "").trim();
        return `<pre><code>${esc(code)}</code></pre>`;
      }
      return esc(part)
        .replace(/`([^`\n]+)`/g, "<code>$1</code>")
        .replace(/\*\*([^*\n]+)\*\*/g, "<strong>$1</strong>")
        .replace(/\n/g, "<br>");
    })
    .join("");
}

const ms = (n) => (n == null ? "–" : n >= 1000 ? (n / 1000).toFixed(1) + " s" : n + " ms");
const clock = (t) => new Date(t * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });

async function api(path, options) {
  const res = await fetch(path, options);
  let data = null;
  try { data = await res.json(); } catch (_) {}
  return { ok: res.ok, status: res.status, data };
}

/* ---------- route track ---------- */
function resetTrack() {
  const track = $("#track");
  track.dataset.route = "idle";
  for (const name of ["gemini", "ollama"]) {
    const node = $(`#node-${name}`);
    node.dataset.state = "idle";
    node.querySelector(".node-meta").textContent = "Not used this time";
  }
}

function showPending() {
  resetTrack();
  $("#meta-request").textContent = "Sent to the gateway";
  const g = $("#node-gemini");
  g.dataset.state = "pending";
  g.querySelector(".node-meta").textContent = "Trying first…";
}

function describe(a) {
  if (a.status === "success") return "Answered in " + ms(a.latency_ms);
  if (a.status === "skipped") return "Skipped after repeated failures";
  return "Failed: " + (a.error || "unknown error");
}

function showRoute(attempts, usedFallback) {
  resetTrack();
  $("#track").dataset.route = usedFallback ? "fallback" : "primary";
  for (const a of attempts) {
    const node = $(`#node-${a.provider}`);
    node.dataset.state = a.status;
    node.querySelector(".node-meta").textContent = describe(a);
  }
}

/* ---------- messages ---------- */
function addMessage(kind, who, html, footHtml = "") {
  $("#empty")?.remove();
  const el = document.createElement("div");
  el.className = `msg ${kind}`;
  el.innerHTML = `<div class="who">${esc(who)}</div><div class="text">${html}</div>${footHtml ? `<div class="foot">${footHtml}</div>` : ""}`;
  const box = $("#messages");
  box.appendChild(el);
  box.scrollTop = box.scrollHeight;
  return el;
}

async function send(text) {
  busy = true;
  $("#send").disabled = true;
  addMessage("user", "You", renderText(text));
  const wait = addMessage("assistant thinking", "Gateway", "Routing your query…");
  showPending();

  let result;
  try {
    result = await api("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message: text, history }),
    });
  } catch (_) {
    result = { ok: false, status: 0, data: null };
  }
  wait.remove();

  if (result.ok) {
    const d = result.data;
    history.push({ role: "user", content: text }, { role: "assistant", content: d.reply });
    const foot =
      `<span class="badge ${d.provider}">Answered by ${LABEL[d.provider] || d.provider}</span>` +
      `<span>${ms(d.total_latency_ms)}</span>` +
      (d.fallback_used ? `<span>Gemini failed, so Ollama answered</span>` : "");
    addMessage("assistant", LABEL[d.provider] || d.provider, renderText(d.reply), foot);
    showRoute(d.attempts, d.fallback_used);
  } else if (result.status === 503 && result.data) {
    const lines = result.data.attempts.map((a) => `${LABEL[a.provider]}: ${a.error || a.status}`).join("\n");
    addMessage("assistant error", "Gateway", renderText(`${result.data.error}\n${lines}`));
    showRoute(result.data.attempts, false);
  } else if (result.status === 422) {
    addMessage("assistant error", "Gateway", "That message could not be sent. Check that it isn't empty or too long.");
    resetTrack();
  } else {
    addMessage("assistant error", "Gateway", "Can't reach the gateway server. Make sure it is running.");
    resetTrack();
  }

  busy = false;
  $("#send").disabled = false;
  $("#prompt").focus();
  refreshStats();
}

/* ---------- stats, health, log ---------- */
async function refreshStats() {
  const { ok, data } = await api("/api/stats");
  if (!ok) return;
  $("#s-total").textContent = data.total_requests;
  $("#s-rate").textContent = data.success_rate == null ? "–" : data.success_rate + "%";
  $("#s-fallback").textContent = data.fallback_requests;
  $("#s-latency").textContent = ms(data.avg_latency_ms);

  const tbody = $("#provider-table tbody");
  tbody.innerHTML = Object.entries(data.providers)
    .map(([name, p]) => {
      const note = p.circuit === "open" ? " (paused)" : p.simulated_down ? " (simulated down)" : "";
      return `<tr><td>${LABEL[name] || name}${note}</td><td>${p.successes}</td><td>${p.failures}</td><td>${ms(p.avg_latency_ms)}</td></tr>`;
    })
    .join("");
  $("#sim-gemini").checked = !!data.providers.gemini?.simulated_down;

  const log = $("#log-body");
  if (!data.recent.length) {
    log.innerHTML = '<tr><td colspan="5" class="muted">No requests yet.</td></tr>';
    return;
  }
  log.innerHTML = data.recent
    .map((r) => {
      const route = !r.success
        ? '<span class="tag-failed">Failed</span>'
        : r.fallback_used
        ? '<span class="tag-fallback">Fallback</span>'
        : '<span class="tag-direct">Direct</span>';
      return `<tr><td>${clock(r.timestamp)}</td><td>${esc(r.prompt_preview)}</td><td>${r.provider_used ? LABEL[r.provider_used] : "None"}</td><td>${ms(r.total_latency_ms)}</td><td>${route}</td></tr>`;
    })
    .join("");
}

async function refreshHealth() {
  const { ok, data } = await api("/api/health");
  if (!ok) return;
  $("#providers").innerHTML = Object.values(data)
    .map((p) => `<li><span class="dot" data-ok="${p.ok}"></span><span>${esc(p.label)}</span><small>${esc(p.detail)}</small></li>`)
    .join("");
}

/* ---------- events ---------- */
$("#composer").addEventListener("submit", (e) => {
  e.preventDefault();
  const text = $("#prompt").value.trim();
  if (!text || busy) return;
  $("#prompt").value = "";
  send(text);
});

$("#prompt").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    $("#composer").requestSubmit();
  }
});

$("#sim-gemini").addEventListener("change", async (e) => {
  await api("/api/simulate", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ provider: "gemini", down: e.target.checked }),
  });
  refreshStats();
});

$("#reset").addEventListener("click", async () => {
  await api("/api/stats/reset", { method: "POST" });
  refreshStats();
});

refreshStats();
refreshHealth();
setInterval(refreshStats, 5000);
setInterval(refreshHealth, 20000);
