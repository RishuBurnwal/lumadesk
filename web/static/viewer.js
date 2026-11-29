const state = document.getElementById("conn-state");

function setState(text) {
  state.textContent = text;
}

document.getElementById("logout").addEventListener("click", async () => {
  await fetch("/api/logout", { method: "POST" });
  window.location.href = "/login";
});

const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
const socket = new WebSocket(`${proto}//${window.location.host}/ws`);

socket.addEventListener("open", () => setState("connected"));
socket.addEventListener("message", (event) => {
  if (typeof event.data === "string") {
    const msg = JSON.parse(event.data);
    if (msg.type === "hello") setState("waiting for video stream");
  }
});
socket.addEventListener("close", (event) => {
  setState(event.code === 1008 ? "not authorized or not approved" : "disconnected");
});
socket.addEventListener("error", () => setState("connection error"));
