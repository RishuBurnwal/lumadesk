const statusLine = document.getElementById("status");

function setStatus(text, bad = false) {
  statusLine.textContent = text;
  statusLine.classList.toggle("error", bad);
}

async function api(path, options = {}) {
  const headers = { "X-RL-Admin": "1", ...(options.headers || {}) };
  if (options.body) headers["Content-Type"] = "application/json";
  const res = await fetch(path, { ...options, headers });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || `${res.status} ${res.statusText}`);
  return data;
}

async function guard(fn) {
  try {
    await fn();
  } catch (err) {
    setStatus(err.message, true);
  }
}

/* --- settings ----------------------------------------------------------- */
const SETTING_LABELS = {
  session_timeout_min: "Idle timeout (minutes)",
  session_max_hours: "Session length (hours)",
  max_viewers: "Max viewers",
  fps: "Frames per second",
  jpeg_quality: "JPEG quality",
  max_width: "Max width (px)",
  monitor_index: "Monitor index",
  view_only: "View only (block input)",
  require_approval: "Ask me to approve viewers",
  unattended: "Unattended (approve automatically)",
  shell_enabled: "Allow terminal access",
  log_retention_days: "Keep audit log (days)",
};

async function loadSettings() {
  const { settings, spec } = await api("/api/settings");
  const wrap = document.getElementById("settings-fields");
  wrap.replaceChildren();
  for (const [name, meta] of Object.entries(spec)) {
    const label = document.createElement("label");
    const title = document.createElement("span");
    title.className = "setting-name";
    title.textContent = SETTING_LABELS[name] || name;
    const input = document.createElement("input");
    input.dataset.name = name;
    input.dataset.kind = meta.kind;
    if (meta.kind === "bool") {
      input.type = "checkbox";
      input.checked = Boolean(settings[name]);
      label.classList.add("inline", "toggle");
      const switchWrap = document.createElement("span");
      switchWrap.className = "switch";
      const stateText = document.createElement("span");
      stateText.className = "switch-state";
      const paint = () => {
        stateText.textContent = input.checked ? "On" : "Off";
        stateText.classList.toggle("on", input.checked);
      };
      input.addEventListener("change", paint);
      switchWrap.append(input, stateText);
      label.append(title, switchWrap);
      paint();
    } else {
      input.type = "number";
      input.min = String(meta.lo);
      input.max = String(meta.hi);
      input.value = String(settings[name]);
      label.append(title, input);
    }
    wrap.append(label);
  }
}

document.getElementById("settings-form").addEventListener("submit", (event) => {
  event.preventDefault();
  guard(async () => {
    const values = {};
    for (const input of document.querySelectorAll("#settings-fields input")) {
      values[input.dataset.name] =
        input.dataset.kind === "bool" ? input.checked : Number(input.value);
    }
    await api("/api/settings", { method: "PUT", body: JSON.stringify(values) });
    setStatus("settings saved");
  });
});

/* --- users -------------------------------------------------------------- */
function button(text, onClick, cls = "") {
  const b = document.createElement("button");
  b.type = "button";
  b.textContent = text;
  b.className = cls;
  b.addEventListener("click", () => guard(onClick));
  return b;
}

async function loadUsers() {
  const { users } = await api("/api/users");
  const body = document.querySelector("#users-table tbody");
  body.replaceChildren();
  for (const user of users) {
    const row = document.createElement("tr");
    for (const cell of [user.username, user.can_control ? "yes" : "no",
      user.can_shell ? "yes" : "no"]) {
      const td = document.createElement("td");
      td.textContent = cell;
      row.append(td);
    }
    const actions = document.createElement("td");
    actions.className = "actions";
    actions.append(
      button("Reset password", async () => {
        const password = window.prompt(`New password for ${user.username} (min 10 chars)`);
        if (!password) return;
        await api(`/api/users/${encodeURIComponent(user.username)}/password`, {
          method: "POST", body: JSON.stringify({ password }),
        });
        setStatus(`password reset for ${user.username}`);
      }),
      button("Delete", async () => {
        if (!window.confirm(`Delete ${user.username}?`)) return;
        await api(`/api/users/${encodeURIComponent(user.username)}`, { method: "DELETE" });
        await loadUsers();
        setStatus(`deleted ${user.username}`);
      }, "danger"),
    );
    row.append(actions);
    body.append(row);
  }
}

document.getElementById("user-form").addEventListener("submit", (event) => {
  event.preventDefault();
  guard(async () => {
    const body = {
      username: document.getElementById("new-username").value,
      password: document.getElementById("new-password").value,
      can_control: document.getElementById("new-can-control").checked,
      can_shell: document.getElementById("new-can-shell").checked,
    };
    await api("/api/users", { method: "POST", body: JSON.stringify(body) });
    event.target.reset();
    document.getElementById("new-can-control").checked = true;
    await loadUsers();
    setStatus(`added ${body.username}`);
  });
});

/* --- sessions ----------------------------------------------------------- */
function timeLeft(seconds) {
  if (seconds <= 0) return "expired";
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  return m > 0 ? `${m}m ${s}s` : `${s}s`;
}

async function loadSessions() {
  const { sessions } = await api("/api/sessions");
  const body = document.querySelector("#sessions-table tbody");
  body.replaceChildren();
  for (const session of sessions) {
    const row = document.createElement("tr");
    if (!session.approved) row.classList.add("pending-row");
    const cells = [
      session.display_name || "client",
      session.username,
      session.ip || "-",
      session.approved ? "yes" : "pending",
      session.active ? timeLeft(session.idle_left) : "expired",
      new Date(session.expires_at * 1000).toLocaleTimeString(),
    ];
    for (const cell of cells) {
      const td = document.createElement("td");
      td.textContent = cell;
      row.append(td);
    }
    const actions = document.createElement("td");
    actions.className = "actions";
    if (!session.approved) {
      actions.append(button("Approve", async () => {
        await api(`/api/sessions/${encodeURIComponent(session.jti)}/approve`, { method: "POST" });
        await loadSessions();
        setStatus(`approved ${session.username}`);
      }, "approve"));
    }
    actions.append(button("Revoke", async () => {
      await api(`/api/sessions/${encodeURIComponent(session.jti)}/revoke`, { method: "POST" });
      await loadSessions();
      setStatus(`revoked ${session.username}`);
    }, "danger"));
    row.append(actions);
    body.append(row);
  }
  const pending = sessions.filter((s) => !s.approved).length;
  const indicator = document.getElementById("pending-count");
  if (indicator) {
    indicator.textContent = pending ? `${pending} waiting for approval` : "";
    indicator.hidden = pending === 0;
  }
}

document.getElementById("disconnect-all").addEventListener("click", () => {
  guard(async () => {
    const { revoked } = await api("/api/sessions/disconnect_all", { method: "POST" });
    await loadSessions();
    setStatus(`disconnected ${revoked} session(s)`);
  });
});

/* --- audit -------------------------------------------------------------- */
async function loadAudit() {
  const event = document.getElementById("audit-event").value.trim();
  const query = event ? `?event=${encodeURIComponent(event)}` : "";
  const { entries } = await api(`/api/audit${query}`);
  const body = document.querySelector("#audit-table tbody");
  body.replaceChildren();
  for (const entry of entries) {
    const row = document.createElement("tr");
    const cells = [
      new Date(entry.ts * 1000).toLocaleString(),
      entry.event,
      entry.actor || "-",
      entry.detail || "",
    ];
    for (const cell of cells) {
      const td = document.createElement("td");
      td.textContent = cell;
      row.append(td);
    }
    body.append(row);
  }
}

document.getElementById("audit-filter").addEventListener("submit", (event) => {
  event.preventDefault();
  guard(async () => {
    await loadAudit();
    setStatus("audit refreshed");
  });
});

/* --- host console link (chat + audio) ----------------------------------- */
const linkState = document.getElementById("link-state");

function connectHostLink() {
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  const socket = new WebSocket(`${proto}//${window.location.host}/ws/host`);
  if (window.LumadeskLink) window.LumadeskLink.attach(socket);
  socket.addEventListener("open", () => {
    if (window.LumadeskTransfer) window.LumadeskTransfer.attach(socket);
    if (linkState) linkState.textContent = "online";
  });
  socket.addEventListener("message", (event) => {
    if (typeof event.data !== "string") return;
    let message;
    try {
      message = JSON.parse(event.data);
    } catch (err) {
      return;
    }
    if (window.LumadeskLink) window.LumadeskLink.handle(message);
    if (window.LumadeskTransfer && window.LumadeskTransfer.handle(message)) return;
    if (message.type === "peer" && linkState) {
      const names = (message.viewers_info || []).map((v) => v.name || "client");
      linkState.textContent = names.length
        ? `viewer(s): ${names.join(", ")}`
        : "waiting for viewer";
    }
  });
  socket.addEventListener("close", () => {
    if (linkState) linkState.textContent = "offline (retrying)";
    if (window.LumadeskLink) window.LumadeskLink.disconnect();
    setTimeout(connectHostLink, 3000);
  });
  socket.addEventListener("error", () => socket.close());
}

/* --- boot --------------------------------------------------------------- */
if (window.LumadeskTransfer) window.LumadeskTransfer.init("host");
connectHostLink();
guard(async () => {
  await Promise.all([loadSettings(), loadUsers(), loadSessions(), loadAudit()]);
  setStatus("ready");
});
setInterval(() => guard(loadSessions), 5000);
