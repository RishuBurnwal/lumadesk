/* Text chat + full-duplex audio link.
   Shared by the host console (admin page) and the viewer page. The page declares its role
   with <body data-role="host|viewer">; the server only relays messages.

   Audio: one RTCPeerConnection per viewer on the host, so two viewers never share a peer.
   Signalling messages carry the viewer's session id, letting the host target its answers. */
(function () {
  const role = document.body.dataset.role === "host" ? "host" : "viewer";
  const chatForm = document.getElementById("chat-form");
  const chatLog = document.getElementById("chat-log");
  const chatText = document.getElementById("chat-text");
  const audioBtn = document.getElementById("audio-toggle");
  const audioStatus = document.getElementById("audio-status");
  const muteBtn = document.getElementById("audio-mute");
  const remoteAudio = document.getElementById("remote-audio");

  const DEFAULT_ICE = [{ urls: ["stun:stun.l.google.com:19302"] }];

  let socket = null;
  let localStream = null;
  let audioStarted = false;
  let viewers = 0;
  let viewerIds = [];
  let hostOnline = false;
  let viewerId = "";        // this page's session id when it is a viewer
  let iceServers = DEFAULT_ICE;

  /* viewer side: exactly one peer; host side: a map id -> peer entry */
  const peers = new Map();

  function setAudioStatus(text, bad) {
    if (!audioStatus) return;
    audioStatus.textContent = text;
    audioStatus.classList.toggle("error", Boolean(bad));
    audioStatus.classList.toggle("live", text.includes("connected"));
  }

  function markAudioButtonOn() {
    if (!audioBtn) return;
    audioBtn.textContent = "Audio on";
    audioBtn.classList.add("active");
    audioBtn.disabled = true;
  }

  function append(actor, text) {
    if (!chatLog) return;
    window.__chatReceived = (window.__chatReceived || 0) + 1;
    const row = document.createElement("div");
    row.className = "chat-row";
    const who = document.createElement("span");
    who.className = "chat-who";
    who.textContent = `${actor}: `;
    const body = document.createElement("span");
    body.className = "chat-body";
    body.textContent = text;
    row.append(who, body);
    chatLog.append(row);
    chatLog.scrollTop = chatLog.scrollHeight;
  }

  function send(payload) {
    if (socket && socket.readyState === WebSocket.OPEN) {
      socket.send(JSON.stringify(payload));
      if (payload.type === "chat") window.__chatSent = (window.__chatSent || 0) + 1;
      if (payload.type === "rtc") window.__rtcSent = (window.__rtcSent || 0) + 1;
      return true;
    }
    return false;
  }

  function sendChat() {
    const text = chatText ? chatText.value.trim() : "";
    if (!text) return;
    if (!send({ type: "chat", text })) {
      append("system", "chat is offline");
      return;
    }
    chatText.value = "";
  }

  if (chatForm) {
    chatForm.addEventListener("submit", (event) => {
      event.preventDefault();
      sendChat();
    });
  }

  /* --- ICE configuration (STUN/TURN) ------------------------------------ */
  async function loadIceServers() {
    try {
      const res = await fetch("/api/rtc-config", { cache: "no-store" });
      if (!res.ok) return;
      const data = await res.json();
      if (Array.isArray(data.iceServers) && data.iceServers.length) {
        iceServers = data.iceServers;
      }
    } catch (err) {
      // fall back to the built-in STUN list
    }
  }

  /* --- audio ------------------------------------------------------------ */
  function attachRemote(stream) {
    if (remoteAudio) {
      remoteAudio.srcObject = stream;
      const played = remoteAudio.play();
      if (played && played.catch) played.catch(() => {});
    }
    window.__audioConnected = true;
    setAudioStatus("audio: connected");
  }

  async function ensureStream() {
    if (!localStream) {
      localStream = await navigator.mediaDevices.getUserMedia({ audio: true, video: false });
    }
    return localStream;
  }

  function peerKey(id) {
    return id || "default";
  }

  function newPeer(id) {
    const key = peerKey(id);
    const existing = peers.get(key);
    if (existing) existing.pc.close();
    const entry = {
      id: id || "",
      pc: new RTCPeerConnection({ iceServers }),
      ready: false,
      pending: [],
      statsTimer: null,
    };
    entry.pc.onicecandidate = (event) => {
      if (!event.candidate) return;
      const payload = { type: "rtc", kind: "candidate", candidate: event.candidate.toJSON() };
      if (role === "host" && entry.id) payload.to = entry.id;
      send(payload);
    };
    entry.pc.onconnectionstatechange = () => {
      window.__audioState = entry.pc.connectionState;
      if (entry.pc.connectionState === "failed" || entry.pc.connectionState === "disconnected") {
        setAudioStatus(`audio: ${entry.pc.connectionState}`, true);
      }
    };
    entry.pc.ontrack = (event) => {
      if (event.streams && event.streams[0]) attachRemote(event.streams[0]);
    };
    peers.set(key, entry);
    window.__hostPeers = peers.size;
    watchStats(entry);
    return entry;
  }

  function watchStats(entry) {
    entry.statsTimer = setInterval(async () => {
      if (entry.pc.connectionState === "closed") {
        clearInterval(entry.statsTimer);
        return;
      }
      try {
        const stats = await entry.pc.getStats();
        stats.forEach((report) => {
          if (report.type === "inbound-rtp" && report.kind === "audio") {
            window.__audioBytesReceived = report.bytesReceived || 0;
          }
        });
      } catch (err) {
        // stats are best effort only
      }
    }, 500);
  }

  function preparePeer(id) {
    const entry = newPeer(id);
    if (localStream) {
      for (const track of localStream.getTracks()) entry.pc.addTrack(track, localStream);
    }
    return entry;
  }

  function flush(entry) {
    if (!entry || !entry.ready) return;
    while (entry.pending.length) {
      const candidate = entry.pending.shift();
      entry.pc.addIceCandidate(candidate).catch(() => {});
    }
  }

  async function offer(id) {
    const entry = peers.get(peerKey(id));
    if (!entry) return;
    const description = await entry.pc.createOffer();
    await entry.pc.setLocalDescription(description);
    const payload = { type: "rtc", kind: "offer", sdp: entry.pc.localDescription.sdp };
    if (role === "host" && id) payload.to = id;
    send(payload);
  }

  async function onOffer(sdp, from) {
    if (!audioStarted) {
      // Never open the microphone without a click: remember the offer until then.
      window.__pendingOffer = sdp;
      if (role === "viewer") window.__pendingOfferFrom = from || "";
      setAudioStatus("audio: host started a call - click Enable audio");
      return;
    }
    const entry = preparePeer(role === "host" ? from : "");
    await entry.pc.setRemoteDescription({ type: "offer", sdp });
    entry.ready = true;
    flush(entry);
    const answer = await entry.pc.createAnswer();
    await entry.pc.setLocalDescription(answer);
    const payload = { type: "rtc", kind: "answer", sdp: entry.pc.localDescription.sdp };
    if (role === "host" && from) payload.to = from;
    send(payload);
  }

  async function onAnswer(sdp, from) {
    const entry = peers.get(peerKey(role === "host" ? from : ""));
    if (!entry) return;
    await entry.pc.setRemoteDescription({ type: "answer", sdp });
    entry.ready = true;
    flush(entry);
  }

  function onCandidate(candidate, from) {
    const entry = peers.get(peerKey(role === "host" ? from : ""));
    if (entry && entry.ready) entry.pc.addIceCandidate(candidate).catch(() => {});
    else if (entry) entry.pending.push(candidate);
  }

  async function startAudio() {
    if (audioStarted) return;
    try {
      await ensureStream();
      audioStarted = true;
      markAudioButtonOn();
      if (muteBtn) muteBtn.disabled = false;
      if (role === "host") {
        if (viewerIds.length === 0) {
          setAudioStatus("audio: on, waiting for a viewer");
          return;
        }
        setAudioStatus("audio: connecting to viewer");
        for (const id of viewerIds) {
          preparePeer(id);
          await offer(id);
        }
      } else {
        preparePeer("");
        setAudioStatus(hostOnline ? "audio: waiting for host" : "audio: on, host offline");
        if (window.__pendingOffer) {
          const sdp = window.__pendingOffer;
          window.__pendingOffer = null;
          await onOffer(sdp, window.__pendingOfferFrom || "");
        }
      }
    } catch (err) {
      setAudioStatus(`audio: ${err.message}`, true);
    }
  }

  if (audioBtn) {
    audioBtn.addEventListener("click", () => {
      startAudio();
    });
  }
  if (muteBtn) {
    muteBtn.addEventListener("click", () => {
      if (!localStream) return;
      const enabled = !localStream.getAudioTracks().every((track) => track.enabled);
      for (const track of localStream.getAudioTracks()) track.enabled = enabled;
      muteBtn.textContent = enabled ? "Mute mic" : "Unmute mic";
      muteBtn.classList.toggle("muted", !enabled);
    });
  }

  /* --- incoming messages ------------------------------------------------ */
  // Synchronous on purpose: the caller uses the return value to decide whether the
  // message was consumed, and an async function would always return a truthy Promise.
  function handle(message) {
    if (!message || typeof message.type !== "string") return false;
    if (message.type === "hello") {
      if (message.jti && message.jti !== "host") viewerId = message.jti;
      window.__viewerId = viewerId;
      return false;  // let the page handle its own hello state
    }
    if (message.type === "chat") {
      const who = message.actor || message.from || "peer";
      append(who, message.text);
      return true;
    }
    if (message.type === "peer") {
      const previous = viewerIds;
      viewerIds = Array.isArray(message.viewer_ids) ? message.viewer_ids.slice() : [];
      viewers = Number(message.viewers) || 0;
      window.__peerCount = viewers;
      if (role === "host") {
        // open a peer for each newly attached viewer, close peers for departed ones
        const removed = previous.filter((id) => !viewerIds.includes(id));
        for (const id of removed) {
          const entry = peers.get(peerKey(id));
          if (entry) {
            clearInterval(entry.statsTimer);
            entry.pc.close();
            peers.delete(peerKey(id));
          }
        }
        window.__hostPeers = peers.size;
        if (audioStarted) {
          for (const id of viewerIds) {
            if (!peers.has(peerKey(id))) {
              preparePeer(id);
              offer(id).catch(() => {});
            }
          }
        }
      }
      if (audioStarted && role === "viewer") {
        setAudioStatus(
          viewers > 0 ? "audio: viewer online" : "audio: on, waiting for a viewer"
        );
      }
      return true;
    }
    if (message.type === "host") {
      hostOnline = Boolean(message.online);
      window.__hostOnline = hostOnline;
      if (role === "viewer" && audioStarted && !hostOnline) {
        setAudioStatus("audio: on, host offline");
      }
      return true;
    }
    if (message.type === "rtc") {
      const from = typeof message.from === "string" ? message.from : "";
      if (message.kind === "offer") onOffer(message.sdp, from).catch((err) => {
        setAudioStatus(`audio: ${err.message}`, true);
      });
      if (message.kind === "answer") onAnswer(message.sdp, from).catch(() => {});
      if (message.kind === "candidate") {
        if (message.candidate) onCandidate(message.candidate, from);
      }
      return true;
    }
    return false;
  }

  function attach(ws) {
    socket = ws;
  }

  function disconnect() {
    socket = null;
    for (const entry of peers.values()) {
      clearInterval(entry.statsTimer);
      entry.pc.close();
    }
    peers.clear();
    audioStarted = false;
  }

  loadIceServers();
  window.LumadeskLink = { attach, handle, disconnect, startAudio, role };
})();