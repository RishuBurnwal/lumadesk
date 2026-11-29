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
  if (event.code === 4000 || event.code === 1008) {
    setState("session ended");
    window.location.href = "/login?next=/";
    return;
  }
  setState("disconnected");
});

socket.addEventListener("error", () => setState("connection error"));
