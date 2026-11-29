const state = document.getElementById("conn-state");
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

socket.addEventListener("open", () => {
  setState("connected");
  setInterval(() => {
    if (socket.readyState === WebSocket.OPEN) {
      socket.send(JSON.stringify({ type: "ping" }));
    }
  }, 20000);
});

socket.addEventListener("message", (event) => {
  if (typeof event.data !== "string") return;
  const msg = JSON.parse(event.data);
  if (msg.type === "hello") {
    setState("waiting for video stream");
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
