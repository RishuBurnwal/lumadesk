/* Text chat + full-duplex audio link (T23).
   Shared by the host console (admin page) and the viewer page. The page declares its role
   with <body data-role="host|viewer">; the server only relays messages. */
(function () {
  const role = document.body.dataset.role === "host" ? "host" : "viewer";
  const chatForm = document.getElementById("chat-form");
  const chatLog = document.getElementById("chat-log");
  const chatText = document.getElementById("chat-text");
  const audioBtn = document.getElementById("audio-toggle");
  const audioStatus = document.getElementById("audio-status");
  const muteBtn = document.getElementById("audio-mute");
  const remoteAudio = document.getElementById("remote-audio");

  let socket = null;
  let pc = null;
  let localStream = null;
  let audioStarted = false;
  let remoteReady = false;
  let viewers = 0;
  let hostOnline = false;
  let pendingOffer = null;
  const pendingCandidates = [];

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

  /* --- audio: one peer connection carries both microphones (full duplex) --- */
  function attachRemote(stream) {
    if (remoteAudio) {
      remoteAudio.srcObject = stream;
      const played = remoteAudio.play();
      if (played && played.catch) played.catch(() => {});
    }
    window.__audioConnected = true;
    setAudioStatus("audio: connected");
  }

  function flushCandidates() {
    if (!pc || !remoteReady) return;
    while (pendingCandidates.length) {
      const candidate = pendingCandidates.shift();
      pc.addIceCandidate(candidate).catch(() => {});
    }
  }

  function wire(peer) {
    peer.onicecandidate = (event) => {
      if (event.candidate) {
        send({ type: "rtc", kind: "candidate", candidate: event.candidate.toJSON() });
      }
    };
    peer.onconnectionstatechange = () => {
      window.__audioState = peer.connectionState;
      if (peer.connectionState === "failed" || peer.connectionState === "disconnected") {
        setAudioStatus(`audio: ${peer.connectionState}`, true);
      }
    };
    peer.ontrack = (event) => {
      if (event.streams && event.streams[0]) attachRemote(event.streams[0]);
    };
  }

  async function ensureStream() {
    if (!localStream) {
      localStream = await navigator.mediaDevices.getUserMedia({ audio: true, video: false });
    }
    return localStream;
  }

  function watchStats(peer) {
    const timer = setInterval(async () => {
      if (peer !== pc || peer.connectionState === "closed") {
        clearInterval(timer);
        return;
      }
      try {
        const stats = await peer.getStats();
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

  function newPeer() {
    if (pc) pc.close();
    pc = new RTCPeerConnection({ iceServers: [] });
    remoteReady = false;
    pendingCandidates.length = 0;
    wire(pc);
    return pc;
  }

  function preparePeer() {
    newPeer();
    for (const track of localStream.getTracks()) pc.addTrack(track, localStream);
    watchStats(pc);
    return pc;
  }

  async function offer() {
    if (!pc) return;
    const description = await pc.createOffer();
    await pc.setLocalDescription(description);
    send({ type: "rtc", kind: "offer", sdp: pc.localDescription.sdp });
  }

  async function startAudio() {
    if (audioStarted) return;
    try {
      await ensureStream();
      preparePeer();
      audioStarted = true;
      markAudioButtonOn();
      if (muteBtn) muteBtn.disabled = false;
      if (role === "host") {
        if (viewers > 0) {
          setAudioStatus("audio: connecting to viewer");
          await offer();
        } else {
          setAudioStatus("audio: on, waiting for a viewer");
        }
      } else {
        setAudioStatus(hostOnline ? "audio: waiting for host" : "audio: on, host offline");
        if (pendingOffer) {
          const sdp = pendingOffer;
          pendingOffer = null;
          await onOffer(sdp);
        }
      }
    } catch (err) {
      setAudioStatus(`audio: ${err.message}`, true);
    }
  }

  async function onOffer(sdp) {
    if (!audioStarted) {
      // Never open the microphone without a click: remember the offer until then.
      pendingOffer = sdp;
      setAudioStatus("audio: host started a call - click Enable audio");
      return;
    }
    preparePeer();  // a fresh peer per offer keeps re-connects clean
    await pc.setRemoteDescription({ type: "offer", sdp });
    remoteReady = true;
    flushCandidates();
    const answer = await pc.createAnswer();
    await pc.setLocalDescription(answer);
    send({ type: "rtc", kind: "answer", sdp: pc.localDescription.sdp });
  }

  async function onAnswer(sdp) {
    if (!pc) return;
    await pc.setRemoteDescription({ type: "answer", sdp });
    remoteReady = true;
    flushCandidates();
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

  function handle(message) {
    if (!message || typeof message.type !== "string") return false;
    if (message.type === "chat") {
      const who = message.actor || message.from || "peer";
      append(who, message.text);
      return true;
    }
    if (message.type === "peer") {
      const wasEmpty = viewers === 0;
      viewers = Number(message.viewers) || 0;
      window.__peerCount = viewers;
      if (audioStarted) {
        setAudioStatus(
          viewers > 0 ? "audio: viewer online" : "audio: on, waiting for a viewer"
        );
      }
      if (role === "host" && viewers > 0 && audioStarted && wasEmpty) {
        preparePeer();
        offer().catch(() => {});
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
      if (message.kind === "offer") onOffer(message.sdp).catch((err) => {
        setAudioStatus(`audio: ${err.message}`, true);
      });
      if (message.kind === "answer") onAnswer(message.sdp).catch(() => {});
      if (message.kind === "candidate") {
        const candidate = message.candidate;
        if (!candidate) return true;
        if (pc && remoteReady) pc.addIceCandidate(candidate).catch(() => {});
        else pendingCandidates.push(candidate);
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
    if (pc) {
      pc.close();
      pc = null;
    }
    audioStarted = false;
  }

  window.LumadeskLink = { attach, handle, disconnect, startAudio, role };
})();
