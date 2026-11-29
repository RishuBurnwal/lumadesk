/* Clipboard relay + HTTP file transfers shared by the viewer and the host console.
   The clipboard API is only available in a secure context (https or localhost), so the
   controls disable themselves with a clear note when the page is served over plain http. */
window.LumadeskTransfer = (function () {
  let socket = null;
  let role = "viewer";
  let autoTimer = null;
  let lastRead = "";

  function $(id) {
    return document.getElementById(id);
  }

  function sendClipboard(text) {
    if (socket && socket.readyState === WebSocket.OPEN) {
      socket.send(JSON.stringify({ type: "clipboard", text }));
    }
  }

  function fmtSize(bytes) {
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
  }

  async function refreshFiles() {
    const list = $("file-list");
    if (!list) return;
    try {
      const res = await fetch("/api/files", { cache: "no-store" });
      if (!res.ok) return;
      const data = await res.json();
      list.innerHTML = "";
      if (!data.files || !data.files.length) {
        const empty = document.createElement("span");
        empty.className = "muted-inline";
        empty.textContent = "no files yet";
        list.append(empty);
        return;
      }
      for (const file of data.files) {
        const row = document.createElement("div");
        row.className = "file-row";
        const link = document.createElement("a");
        link.href = `/api/files/${file.id}`;
        link.download = file.name;
        link.textContent = `${file.name} (${fmtSize(file.size)})`;
        const meta = document.createElement("span");
        meta.className = "muted-inline";
        meta.textContent = ` sha256 ${String(file.sha256 || "").slice(0, 12)}…`;
        row.append(link, meta);
        list.append(row);
      }
    } catch (err) {
      // listing is best effort
    }
  }

  async function sendFile() {
    const input = $("file-input");
    const note = $("clipboard-note");
    const file = input && input.files ? input.files[0] : null;
    if (!file) {
      if (note) note.textContent = "choose a file first";
      return;
    }
    const headers = {
      "X-File-Name": file.name,
      "Content-Type": file.type || "application/octet-stream",
    };
    if (role === "host") headers["X-RL-Admin"] = "1";
    try {
      const res = await fetch("/api/files", { method: "POST", headers, body: file });
      if (note) note.textContent = res.ok ? `sent ${file.name}` : `upload failed (${res.status})`;
      input.value = "";
      refreshFiles();
    } catch (err) {
      if (note) note.textContent = "upload failed";
    }
  }

  function startAuto() {
    stopAuto();
    autoTimer = setInterval(async () => {
      try {
        const text = await navigator.clipboard.readText();
        if (text && text !== lastRead) {
          lastRead = text;
          sendClipboard(text);
        }
      } catch (err) {
        // permission may be revoked at any time; just skip this tick
      }
    }, 2000);
  }

  function stopAuto() {
    if (autoTimer) clearInterval(autoTimer);
    autoTimer = null;
  }

  function init(pageRole) {
    role = pageRole === "host" ? "host" : "viewer";
    const box = $("clipboard-box");
    if (!box) return;
    const note = $("clipboard-note");
    const share = $("clipboard-send");
    const copy = $("clipboard-copy");
    const auto = $("clipboard-auto");
    const fileSend = $("file-send");

    if (!window.isSecureContext) {
      if (note) note.textContent = "Clipboard needs https or localhost; files still work.";
      for (const control of [share, copy, auto]) {
        if (control) control.disabled = true;
      }
    }

    if (share) {
      share.addEventListener("click", async () => {
        try {
          const text = await navigator.clipboard.readText();
          box.value = text;
          sendClipboard(text);
          if (note) note.textContent = "clipboard sent";
        } catch (err) {
          if (note) note.textContent = "the browser blocked clipboard read";
        }
      });
    }
    if (copy) {
      copy.addEventListener("click", async () => {
        try {
          await navigator.clipboard.writeText(box.value);
          if (note) note.textContent = "copied";
        } catch (err) {
          if (note) note.textContent = "the browser blocked clipboard write";
        }
      });
    }
    if (auto) {
      auto.addEventListener("change", () => (auto.checked ? startAuto() : stopAuto()));
    }
    if (fileSend) fileSend.addEventListener("click", sendFile);
    refreshFiles();
    setInterval(refreshFiles, 4000);
  }

  function attach(ws) {
    socket = ws;
  }

  /* Synchronous on purpose: the caller uses the return value to skip its own handling. */
  function handle(message) {
    if (!message || message.type !== "clipboard") return false;
    const box = $("clipboard-box");
    const auto = $("clipboard-auto");
    if (box) box.value = message.text || "";
    if (auto && auto.checked) {
      navigator.clipboard.writeText(message.text || "").catch(() => {});
    }
    return true;
  }

  return { init, attach, handle };
})();