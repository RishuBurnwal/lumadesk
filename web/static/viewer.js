const state = document.getElementById("conn-state");
const statsEl = document.getElementById("stream-stats");
const canvas = document.getElementById("screen");
const ctx2d = canvas.getContext("2d");
const dialog = document.getElementById("still-there");
const dialogText = document.getElementById("still-there-text");
const waiting = document.getElementById("waiting");
const waitingDetail = document.getElementById("waiting-detail");

function setState(text) {
  state.textContent = text;
}

function setPending(text = "") {
  if (waiting) waiting.hidden = false;
  if (canvas) canvas.hidden = true;
  if (waitingDetail) waitingDetail.textContent = text;
  setState("waiting for host approval");
}

function clearPending() {
  if (waiting) waiting.hidden = true;
  if (canvas) canvas.hidden = false;
}

/* Poll while a session exists but the host has not approved it yet. */
function pollApproval() {
  fetch("/api/session", { cache: "no-store" })
    .then((res) => {
      if (res.status === 401) {
        window.location.href = "/login?next=/";
        return null;
      }
      return res.json();
    })
    .then((data) => {
      if (!data) return;
      if (data.approved) {
        clearPending();
        window.location.reload();
        return;
      }
      setPending(`signed in as ${data.username}`);
      setTimeout(pollApproval, 3000);
    })
    .catch(() => setTimeout(pollApproval, 4000));
}

document.getElementById("logout").addEventListener("click", async () => {
  await fetch("/api/logout", { method: "POST" });
  window.location.href = "/login";
});

document.getElementById("still-there-ok").addEventListener("click", () => {
  if (socket && socket.readyState === WebSocket.OPEN) {
    socket.send(JSON.stringify({ type: "still_here" }));
  }
  dialog.close();
  setState("connected");
});

const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
let socket = null;
let pingTimer = null;
let attempts = 0;
let reconnectTimer = null;
let stopped = false;

let pendingHeader = null;
let lastFrameAt = 0;
let fps = 0;
let streaming = false;

function updateStats(header) {
  const now = performance.now();
  if (lastFrameAt) {
    const instant = 1000 / Math.max(1, now - lastFrameAt);
    fps = fps === 0 ? instant : fps * 0.8 + instant * 0.2;
  }
  lastFrameAt = now;
  if (header) {
    statsEl.textContent =
      ` · ${header.w}x${header.h} · q${header.q} · ${fps.toFixed(1)} fps · ${header.kb} KB`;
  }
}

function drawFrame(header, bitmap) {
  if (!streaming) {
    streaming = true;
    setState("streaming");
  }
  if (canvas.width !== header.w || canvas.height !== header.h) {
    canvas.width = header.w;
    canvas.height = header.h;
  }
  ctx2d.drawImage(bitmap, 0, 0, header.w, header.h);
  if (bitmap.close) bitmap.close();

  // cursor overlay (D13): header cursor is monitor-relative, scale to the frame
  const scaleX = header.w / Math.max(1, header.monitor[2]);
  const scaleY = header.h / Math.max(1, header.monitor[3]);
  const cx = header.cursor[0] * scaleX;
  const cy = header.cursor[1] * scaleY;
  ctx2d.save();
  ctx2d.strokeStyle = "rgba(255, 210, 0, .95)";
  ctx2d.lineWidth = Math.max(1.5, header.w / 900);
  ctx2d.beginPath();
  ctx2d.arc(cx, cy, Math.max(6, header.w / 200), 0, Math.PI * 2);
  ctx2d.moveTo(cx - 14, cy); ctx2d.lineTo(cx + 14, cy);
  ctx2d.moveTo(cx, cy - 14); ctx2d.lineTo(cx, cy + 14);
  ctx2d.stroke();
  ctx2d.restore();

  updateStats(header);
}

function handleBinary(data) {
  if (!pendingHeader) return;
  const header = pendingHeader;
  pendingHeader = null;
  const blob = data instanceof Blob ? data : new Blob([data], { type: "image/jpeg" });
  createImageBitmap(blob).then((bitmap) => {
    if (!document.hidden) drawFrame(header, bitmap);
    else if (bitmap.close) bitmap.close();  // hidden tab: drop the frame
  }).catch(() => {});
}

/* Tell the server to stop encoding while the tab is hidden (CPU saving). */
function sendStreamState() {
  if (socket && socket.readyState === WebSocket.OPEN) {
    socket.send(JSON.stringify({ type: "stream", paused: document.hidden }));
  }
}

function scheduleReconnect() {
  if (stopped || reconnectTimer) return;
  if (document.hidden) return;  // wait until the user comes back
  const delay = Math.min(30000, 1000 * Math.pow(2, attempts));
  attempts += 1;
  setState(`reconnecting in ${Math.round(delay / 1000)}s`);
  reconnectTimer = setTimeout(() => {
    reconnectTimer = null;
    connect();
  }, delay);
}

function connect() {
  if (reconnectTimer) {
    clearTimeout(reconnectTimer);
    reconnectTimer = null;
  }
  socket = new WebSocket(`${proto}//${window.location.host}/ws`);
  socket.binaryType = "blob";
  window.__ws = socket;
  socket.addEventListener("open", () => {
    attempts = 0;
    setState("connected");
    if (window.LumadeskLink) window.LumadeskLink.attach(socket);
    if (window.LumadeskTransfer) window.LumadeskTransfer.attach(socket);
    if (pingTimer) clearInterval(pingTimer);
    pingTimer = setInterval(() => {
      if (socket.readyState === WebSocket.OPEN) {
        socket.send(JSON.stringify({ type: "ping" }));
      }
    }, 20000);
    sendStreamState();
  });

  socket.addEventListener("message", (event) => {
    if (typeof event.data !== "string") {
      handleBinary(event.data);
      return;
    }
    const msg = JSON.parse(event.data);
    window.__lastMsg = msg.type;
    window.__msgLog = window.__msgLog || [];
    window.__msgLog.push(msg.type);
    if (window.__msgLog.length > 100) window.__msgLog.shift();
    if (msg.type === "rejected") {
      window.__rejected = (window.__rejected || 0) + 1;
      window.__lastReject = msg;
    }
    if (window.LumadeskLink && window.LumadeskLink.handle(msg)) return;
    if (window.LumadeskTransfer && window.LumadeskTransfer.handle(msg)) return;
    if (msg.type === "hello") {
      setState("waiting for video stream");
    } else if (msg.type === "frame") {
      window.__framesReceived = (window.__framesReceived || 0) + 1;
      pendingHeader = msg;
    } else if (msg.type === "no_capture") {
      setState(msg.message || "screen sharing unavailable");
    } else if (msg.type === "full") {
      setState(`viewer limit reached: ${msg.message}`);
    } else if (msg.type === "expiring") {
      dialogText.textContent =
        `This session ends in ${msg.seconds}s because of inactivity.`;
      if (!dialog.open) dialog.showModal();
      setState(`expires in ${msg.seconds}s`);
    } else if (msg.type === "pong") {
      // keep-alive only; never extends the idle timer (D6)
    } else if (msg.type === "shell_started") {
      if (term) {
        term.write(`\r\n[connected: ${msg.shell} - ${msg.note}]\r\n`);
        fitTerm();
      }
    } else if (msg.type === "shell_data") {
      if (term) {
        const bytes = Uint8Array.from(atob(msg.data), (c) => c.charCodeAt(0));
        term.write(bytes);
        window.__shellText = (window.__shellText || "") +
          new TextDecoder().decode(bytes);
      }
    } else if (msg.type === "shell_exit") {
      if (term) term.write("\r\n[shell exited]\r\n");
    } else if (msg.type === "shell_error") {
      if (term) term.write(`\r\n[error: ${msg.reason}]\r\n`);
    }
  });

  socket.addEventListener("close", (event) => {
    if (pingTimer) {
      clearInterval(pingTimer);
      pingTimer = null;
    }
    if (window.LumadeskLink) window.LumadeskLink.disconnect();
    if (event.code === 4000) {
      stopped = true;
      setState("session ended");
      window.location.href = "/login?next=/";
      return;
    }
    if (event.code === 1013) {
      stopped = true;
      setState("viewer limit reached");
      return;
    }
    // Any other close (1008, and 1006 when the server rejects the handshake before
    // accepting): ask the server whether we are signed out, pending, or just dropped.
    setState("checking session...");
    fetch("/api/session", { cache: "no-store" })
      .then((res) => (res.status === 401 ? null : res.json()))
      .then((data) => {
        if (!data) {
          stopped = true;
          window.location.href = "/login?next=/";
          return;
        }
        if (!data.approved) {
          setPending(`signed in as ${data.username}`);
          setTimeout(pollApproval, 3000);
          return;
        }
        scheduleReconnect();
      })
      .catch(() => scheduleReconnect());
  });

  socket.addEventListener("error", () => {
    // The close handler decides what to do; Chrome fires error+close for a refused
    // handshake (code 1006) when the host has not approved the session yet.
  });

  return socket;
}

/* Reconnect immediately when the network returns or the tab becomes visible again. */
window.addEventListener("online", () => {
  if (!socket || socket.readyState === WebSocket.CLOSED) {
    attempts = 0;
    connect();
  }
});

document.addEventListener("visibilitychange", () => {
  if (!document.hidden) {
    if (!socket || socket.readyState === WebSocket.CLOSED) {
      attempts = 0;
      connect();
    } else {
      sendStreamState();
    }
  } else {
    sendStreamState();
  }
});

/* --- terminal (T21) --------------------------------------------------- */
const termToggle = document.getElementById("terminal-toggle");
const termPanel = document.getElementById("terminal-panel");
const termShell = document.getElementById("terminal-shell");
const termElevation = document.getElementById("terminal-elevation");
const termClose = document.getElementById("terminal-close");
const termHost = document.getElementById("terminal");
let term = null;

function b64utf8(text) {
  const bytes = new TextEncoder().encode(text);
  let binary = "";
  for (const b of bytes) binary += String.fromCharCode(b);
  return btoa(binary);
}

function termSend(payload) {
  if (socket && socket.readyState === WebSocket.OPEN) socket.send(JSON.stringify(payload));
}

const SHELL_LABELS = {
  powershell: "Windows PowerShell",
  cmd: "Command Prompt",
  pwsh: "PowerShell",
  bash: "Bash",
  zsh: "Zsh",
  sh: "Shell",
};

async function loadTerminalAvailability() {
  try {
    const res = await fetch("/api/session", { cache: "no-store" });
    if (!res.ok) return;
    const data = await res.json();
    const nameEl = document.getElementById("viewer-name");
    if (nameEl) nameEl.textContent = `you: ${data.display_name || "client"}`;
    if (data.approved && data.can_shell && data.shell_enabled && (data.shells || []).length) {
      termToggle.hidden = false;
      termShell.innerHTML = "";
      for (const name of data.shells) {
        const option = document.createElement("option");
        option.value = name;
        option.textContent = SHELL_LABELS[name] || name;
        termShell.append(option);
      }
    } else {
      termToggle.hidden = true;
    }
  } catch (err) {
    // terminal stays hidden when the session cannot be read
  }
}

function fitTerm() {
  if (!term || termPanel.hidden) return;
  const cols = Math.max(20, Math.floor(termHost.clientWidth / 8));
  const rows = Math.max(5, Math.floor(termHost.clientHeight / 17));
  term.resize(cols, rows);
  termSend({ type: "shell_resize", rows, cols });
}

function ensureTerm() {
  if (term || !window.Terminal) return term;
  term = new window.Terminal({
    convertEol: true,
    fontSize: 13,
    cursorBlink: true,
    theme: { background: "#0b1220", foreground: "#e2e8f0" },
  });
  term.open(termHost);
  window.__term = term;
  term.onData((text) => termSend({ type: "shell_input", data: b64utf8(text) }));
  return term;
}

function closeTerminalUi() {
  termSend({ type: "shell_close" });
  termPanel.hidden = true;
  termToggle.textContent = "Open terminal";
}

if (termToggle) {
  termToggle.addEventListener("click", () => {
    if (termPanel.hidden) {
      ensureTerm();
      termPanel.hidden = false;
      termToggle.textContent = "Terminal open";
      termSend({
        type: "shell_open",
        shell: termShell.value,
        admin: termElevation.value === "admin",
      });
      setTimeout(fitTerm, 60);
    } else {
      closeTerminalUi();
    }
  });
  termClose.addEventListener("click", closeTerminalUi);
  window.addEventListener("resize", fitTerm);
  loadTerminalAvailability();
}

if (window.LumadeskTransfer) window.LumadeskTransfer.init("viewer");

connect();

/* --- input (D15/D16) ----------------------------------------------------
   Normalised 0..1 coordinates; printable characters go as event.key,
   everything else through the server-side KeyboardEvent.code whitelist. */
function sendInput(payload) {
  if (!socket || socket.readyState !== WebSocket.OPEN) return;
  window.__inputSent = (window.__inputSent || 0) + 1;
  if (payload.type === "mouse") {
    window.__lastInput = payload;
    window.__mouseLog = window.__mouseLog || [];
    window.__mouseLog.push(payload);
    if (window.__mouseLog.length > 80) window.__mouseLog.shift();
  }
  if (payload.type === "wheel") {
    window.__wheelSent = (window.__wheelSent || 0) + 1;
    window.__lastWheel = payload;
  }
  if (payload.type === "key") {
    window.__keysSent = (window.__keysSent || 0) + 1;
    window.__lastKey = payload;
  }
  socket.send(JSON.stringify(payload));
}

function normalise(event) {
  const rect = canvas.getBoundingClientRect();
  const x = Math.min(1, Math.max(0, (event.clientX - rect.left) / rect.width));
  const y = Math.min(1, Math.max(0, (event.clientY - rect.top) / rect.height));
  return { x, y };
}

/* --- on-screen trackpad and keyboard ------------------------------------
   The screen canvas always behaves like a mouse. The Trackpad and Keyboard
   hot keys open floating pads: the trackpad moves the cursor relatively and
   supports gestures, the keyboard sends typed characters and special keys. */
const trackpadPanel = document.getElementById("trackpad-panel");
const trackpadSurface = document.getElementById("trackpad-surface");
const trackpadToggle = document.getElementById("trackpad-toggle");
const trackpadStatus = document.getElementById("trackpad-status");
const keyboardPanel = document.getElementById("keyboard-panel");
const keyboardToggle = document.getElementById("keyboard-toggle");
const remoteType = document.getElementById("remote-type");

function setPadStatus(text) {
  if (trackpadStatus) trackpadStatus.textContent = text;
}

let lastMove = 0;
let pendingRel = { x: 0, y: 0 };
let relTimer = 0;
function sendMoveRel(dx, dy) {
  pendingRel.x += dx;
  pendingRel.y += dy;
  if (relTimer) return;
  relTimer = setTimeout(() => {
    relTimer = 0;
    const p = pendingRel;
    pendingRel = { x: 0, y: 0 };
    const clamp = (v) => Math.max(-1, Math.min(1, v));
    if (p.x || p.y) {
      sendInput({ type: "mouse", action: "move_rel", dx: clamp(p.x), dy: clamp(p.y) });
    }
  }, 16);
}

let pendingWheel = { dx: 0, dy: 0 };
let wheelTimer = 0;
function sendWheel(dx, dy) {
  pendingWheel.dx += dx;
  pendingWheel.dy += dy;
  if (wheelTimer) return;
  wheelTimer = setTimeout(() => {
    wheelTimer = 0;
    const p = pendingWheel;
    pendingWheel = { dx: 0, dy: 0 };
    const clamp = (v) => Math.max(-2000, Math.min(2000, Math.round(v)));
    if (p.dx || p.dy) sendInput({ type: "wheel", dx: clamp(p.dx), dy: clamp(p.dy) });
  }, 40);
}

function clickButton(button) {
  sendInput({ type: "mouse", action: "down", button });
  sendInput({ type: "mouse", action: "up", button });
}

const padPointers = new Map();
let pad = null;

function padCentre() {
  let x = 0;
  let y = 0;
  for (const p of padPointers.values()) { x += p.x; y += p.y; }
  return { x: x / padPointers.size, y: y / padPointers.size };
}

function padDown(event) {
  event.preventDefault();
  trackpadSurface.setPointerCapture(event.pointerId);
  padPointers.set(event.pointerId, { x: event.clientX, y: event.clientY });
  if (padPointers.size === 1) {
    pad = {
      lastX: event.clientX, lastY: event.clientY,
      startX: event.clientX, startY: event.clientY,
      start: performance.now(), moved: false, dragging: false,
      twoFinger: false, scrolled: false,
      // Hold still, then move: press the left button so things can be dragged.
      longTimer: setTimeout(() => {
        if (pad && !pad.moved && padPointers.size === 1) {
          pad.dragging = true;
          sendInput({ type: "mouse", action: "down", button: "left" });
          setPadStatus("dragging");
        }
      }, 450),
    };
  } else if (padPointers.size === 2 && pad) {
    clearTimeout(pad.longTimer);
    pad.twoFinger = true;
    const centre = padCentre();
    pad.lastScrollX = centre.x;
    pad.lastScrollY = centre.y;
  }
}

function padMove(event) {
  const tracked = padPointers.get(event.pointerId);
  if (!tracked) return;
  tracked.x = event.clientX;
  tracked.y = event.clientY;
  if (!pad) return;
  event.preventDefault();
  if (padPointers.size >= 2) {
    const centre = padCentre();
    const dx = centre.x - pad.lastScrollX;
    const dy = centre.y - pad.lastScrollY;
    pad.lastScrollX = centre.x;
    pad.lastScrollY = centre.y;
    if (Math.abs(dx) + Math.abs(dy) > 1) {
      pad.scrolled = true;
      setPadStatus("scrolling");
      // Fingers follow the content, so dragging down scrolls up (wire sign flips).
      sendWheel(-dx * 2, -dy * 2);
    }
    return;
  }
  const distance = Math.hypot(event.clientX - pad.startX, event.clientY - pad.startY);
  if (!pad.moved && distance > 6) {
    pad.moved = true;
    clearTimeout(pad.longTimer);
  }
  if (!pad.moved && !pad.dragging) return;
  const dx = event.clientX - pad.lastX;
  const dy = event.clientY - pad.lastY;
  pad.lastX = event.clientX;
  pad.lastY = event.clientY;
  const rect = trackpadSurface.getBoundingClientRect();
  setPadStatus(pad.dragging ? "dragging" : "moving");
  sendMoveRel((dx / rect.width) * 1.8, (dy / rect.height) * 1.8);
}

function padUp(event) {
  if (!padPointers.has(event.pointerId)) return;
  padPointers.delete(event.pointerId);
  if (padPointers.size === 0 && pad) {
    clearTimeout(pad.longTimer);
    const duration = performance.now() - pad.start;
    if (pad.dragging) {
      sendInput({ type: "mouse", action: "up", button: "left" });
    } else if (pad.twoFinger) {
      if (!pad.scrolled && duration < 400) clickButton("right");
    } else if (!pad.moved && duration < 450) {
      clickButton("left");
    }
    pad = null;
    setPadStatus("ready");
  } else if (padPointers.size === 1 && pad) {
    clearTimeout(pad.longTimer);
    const only = padPointers.values().next().value;
    pad.lastX = only.x;
    pad.lastY = only.y;
    pad.moved = true;  // keep twoFinger so a two-finger tap still right-clicks
  }
}

trackpadSurface.addEventListener("pointerdown", padDown);
trackpadSurface.addEventListener("pointermove", padMove);
trackpadSurface.addEventListener("pointerup", padUp);
trackpadSurface.addEventListener("pointercancel", padUp);
trackpadSurface.addEventListener("contextmenu", (event) => event.preventDefault());

for (const button of document.querySelectorAll("[data-pad-click]")) {
  button.addEventListener("click", () => {
    clickButton(button.dataset.padClick);
    setPadStatus(`click ${button.dataset.padClick}`);
  });
}

function togglePanel(panel, toggle, labels) {
  const open = panel.hidden;
  panel.hidden = !open;
  toggle.textContent = open ? labels[0] : labels[1];
}

trackpadToggle.addEventListener("click", () => {
  togglePanel(trackpadPanel, trackpadToggle, ["Hide trackpad", "Trackpad"]);
  if (!trackpadPanel.hidden) setPadStatus("ready");
});
document.getElementById("trackpad-close").addEventListener("click", () => {
  trackpadPanel.hidden = true;
  trackpadToggle.textContent = "Trackpad";
});

keyboardToggle.addEventListener("click", () => {
  togglePanel(keyboardPanel, keyboardToggle, ["Hide keyboard", "Keyboard"]);
  if (!keyboardPanel.hidden) remoteType.focus();
  else remoteType.blur();
});
document.getElementById("keyboard-close").addEventListener("click", () => {
  keyboardPanel.hidden = true;
  keyboardToggle.textContent = "Keyboard";
  remoteType.blur();
});

canvas.addEventListener("pointerdown", (event) => {
  if (event.button > 2) return;
  const button = ["left", "middle", "right"][event.button] || "left";
  sendInput({ type: "mouse", action: "down", button, ...normalise(event) });
  canvas.setPointerCapture(event.pointerId);
});

canvas.addEventListener("pointermove", (event) => {
  const now = performance.now();
  if (now - lastMove < 33) return; // ~30 moves/s is plenty
  lastMove = now;
  sendInput({ type: "mouse", action: "move", ...normalise(event) });
});

canvas.addEventListener("pointerup", (event) => {
  const button = ["left", "middle", "right"][event.button] || "left";
  sendInput({ type: "mouse", action: "up", button, ...normalise(event) });
});

canvas.addEventListener("contextmenu", (event) => event.preventDefault());

canvas.addEventListener("wheel", (event) => {
  event.preventDefault();
  sendWheel(event.deltaX, event.deltaY);
}, { passive: false });

/* --- remote keyboard pad -------------------------------------------------- */
const SOFT_KEYS = new Set(["Backspace", "Enter", "Tab", "Escape", "Delete", "Home", "End",
  "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"]);

remoteType.addEventListener("keydown", (event) => {
  if (SOFT_KEYS.has(event.code) || event.key === "Enter") {
    sendInput({ type: "key",
      code: event.code === "Enter" || event.key === "Enter" ? "Enter" : event.code,
      action: "press" });
    event.preventDefault();
  }
});

remoteType.addEventListener("beforeinput", (event) => {
  if (event.inputType && event.inputType.startsWith("delete")) {
    sendInput({ type: "key", code: "Backspace", action: "press" });
    event.preventDefault();
  }
});

remoteType.addEventListener("input", (event) => {
  if (event.isComposing) return;  // wait for the IME to commit, then send the text
  const text = remoteType.value;
  remoteType.value = "";
  for (const ch of text) {
    if (ch === "\n" || ch === "\r") {
      sendInput({ type: "key", code: "Enter", action: "press" });
    } else if (ch.length === 1) {
      sendInput({ type: "key", key: ch, action: "press" });
    }
  }
});

const SENT_CODES = new Set([
  "Escape", "Tab", "Enter", "Backspace", "Delete", "Insert", "Home", "End",
  "PageUp", "PageDown", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight",
  "Space", "CapsLock", "PrintScreen", "ShiftLeft", "ShiftRight", "ControlLeft",
  "ControlRight", "AltLeft", "AltRight", "MetaLeft", "MetaRight",
  "F1", "F2", "F3", "F4", "F5", "F6", "F7", "F8", "F9", "F10", "F11", "F12",
]);

function typingInPage(event) {
  const el = event.target;
  return Boolean(el) && (el.tagName === "INPUT" || el.tagName === "TEXTAREA" ||
    el.isContentEditable);
}

window.addEventListener("keydown", (event) => {
  if (typingInPage(event)) return;  // chat/forms type locally, not on the remote machine
  if (event.key.length === 1 && !event.ctrlKey && !event.altKey && !event.metaKey) {
    sendInput({ type: "key", key: event.key, action: "press" });
    event.preventDefault();
    return;
  }
  if (SENT_CODES.has(event.code)) {
    sendInput({ type: "key", code: event.code, action: "down" });
    event.preventDefault();
  }
});

window.addEventListener("keyup", (event) => {
  if (typingInPage(event)) return;
  if (SENT_CODES.has(event.code)) {
    sendInput({ type: "key", code: event.code, action: "up" });
    event.preventDefault();
  }
});

for (const button of document.querySelectorAll(
  ".toolbar-keys button[data-combo], .toolbar-keys button[data-key]")) {
  button.addEventListener("click", () => {
    const combo = button.dataset.combo;
    if (combo) {
      sendInput({ type: "combo", codes: combo.split(",") });
    } else {
      sendInput({ type: "key", code: button.dataset.key, action: "press" });
    }
    canvas.focus();
  });
}
