const state = document.getElementById("conn-state");
const statsEl = document.getElementById("stream-stats");
const canvas = document.getElementById("screen");
const ctx2d = canvas.getContext("2d");
const dialog = document.getElementById("still-there");
const dialogText = document.getElementById("still-there-text");

function setState(text) {
  state.textContent = text;
}

document.getElementById("logout").addEventListener("click", async () => {
  await fetch("/api/logout", { method: "POST" });
  window.location.href = "/login";
});

document.getElementById("still-there-ok").addEventListener("click", () => {
  socket.send(JSON.stringify({ type: "still_here" }));
  dialog.close();
  setState("connected");
});

const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
const socket = new WebSocket(`${proto}//${window.location.host}/ws`);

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
  createImageBitmap(blob).then((bitmap) => drawFrame(header, bitmap)).catch(() => {});
}

socket.binaryType = "blob";
socket.addEventListener("open", () => {
  setState("connected");
  if (window.LumadeskLink) window.LumadeskLink.attach(socket);
  setInterval(() => {
    if (socket.readyState === WebSocket.OPEN) {
      socket.send(JSON.stringify({ type: "ping" }));
    }
  }, 20000);
});

socket.addEventListener("message", (event) => {
  if (typeof event.data !== "string") {
    handleBinary(event.data);
    return;
  }
  const msg = JSON.parse(event.data);
  if (window.LumadeskLink && window.LumadeskLink.handle(msg)) return;
  if (msg.type === "hello") {
    setState("waiting for video stream");
  } else if (msg.type === "frame") {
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
  }
});

socket.addEventListener("close", (event) => {
  if (window.LumadeskLink) window.LumadeskLink.disconnect();
  if (event.code === 4000 || event.code === 1008) {
    setState("session ended");
    window.location.href = "/login?next=/";
    return;
  }
  setState("disconnected");
});

socket.addEventListener("error", () => setState("connection error"));

/* --- input (D15/D16) ----------------------------------------------------
   Normalised 0..1 coordinates; printable characters go as event.key,
   everything else through the server-side KeyboardEvent.code whitelist. */
function sendInput(payload) {
  if (socket.readyState !== WebSocket.OPEN) return;
  socket.send(JSON.stringify(payload));
}

function normalise(event) {
  const rect = canvas.getBoundingClientRect();
  const x = Math.min(1, Math.max(0, (event.clientX - rect.left) / rect.width));
  const y = Math.min(1, Math.max(0, (event.clientY - rect.top) / rect.height));
  return { x, y };
}

let lastMove = 0;
canvas.addEventListener("pointermove", (event) => {
  const now = performance.now();
  if (now - lastMove < 33) return; // ~30 moves/s is plenty
  lastMove = now;
  sendInput({ type: "mouse", action: "move", ...normalise(event) });
});

canvas.addEventListener("pointerdown", (event) => {
  const button = ["left", "middle", "right"][event.button] || "left";
  sendInput({ type: "mouse", action: "down", button, ...normalise(event) });
  canvas.setPointerCapture(event.pointerId);
});

canvas.addEventListener("pointerup", (event) => {
  const button = ["left", "middle", "right"][event.button] || "left";
  sendInput({ type: "mouse", action: "up", button, ...normalise(event) });
});

canvas.addEventListener("contextmenu", (event) => event.preventDefault());

canvas.addEventListener("wheel", (event) => {
  event.preventDefault();
  sendInput({ type: "wheel", dx: -Math.round(event.deltaX), dy: -Math.round(event.deltaY) });
}, { passive: false });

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

for (const button of document.querySelectorAll(".toolbar-keys button")) {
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
