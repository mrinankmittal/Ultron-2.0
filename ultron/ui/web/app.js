/* Panel glue: renders what Python sends, forwards what the user does. No business logic. */
(function () {
  const $ = (id) => document.getElementById(id);
  const badge = $("state-badge");
  const conn = $("connection");
  const transcriptEl = $("transcript");
  const replyEl = $("reply");
  const activityEl = $("activity");
  const historyEl = $("history");
  const sysEl = $("sysinfo");
  const errorBar = $("error-bar");
  const form = $("input-form");
  const input = $("text-input");
  const stopBtn = $("stop-btn");
  const micBtn = $("mic-btn");
  const orbCanvas = $("orb");
  let listening = false;

  const orb = new window.UltronOrb($("orb"));
  const LABELS = {
    idle: "Idle", listening: "Listening", thinking: "Thinking",
    speaking: "Speaking", error: "Error", stopping: "Stopping",
  };

  function timeLabel(at) {
    const d = at ? new Date(at * 1000) : new Date();
    return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
  }

  function prepend(list, node, max) {
    list.insertBefore(node, list.firstChild);
    while (list.children.length > max) list.removeChild(list.lastChild);
  }

  function setState(payload) {
    const state = (payload && payload.state) || "idle";
    badge.className = "badge " + state;
    badge.textContent = LABELS[state] || state;
    badge.title = (payload && payload.detail) || "";
    orb.setState(state);
    if (state === "stopping") {
      input.disabled = true;
      stopBtn.disabled = true;
      micBtn.disabled = true;
      setTimeout(() => window.close(), 300);
    }
  }

  function setListening(on) {
    listening = !!on;
    micBtn.setAttribute("aria-pressed", listening ? "true" : "false");
    micBtn.textContent = listening ? "Mic on" : "Mic off";
    if (!listening) orb.setMicLevel(0);
  }

  function toggleMic() {
    if (micBtn.disabled) return;
    eel.set_listening(!listening)((ok) => {
      if (ok === false && !listening) showError("The microphone could not be started. See the activity feed.");
    });
  }

  function addActivity(item) {
    const li = document.createElement("li");
    li.className = item.status || "ok";
    li.innerHTML =
      '<span class="dot"></span><span><span class="kind"></span><span class="msg"></span></span><time></time>';
    li.querySelector(".kind").textContent = item.kind || "";
    li.querySelector(".msg").textContent = item.message || "";
    li.querySelector("time").textContent = timeLabel(item.at);
    prepend(activityEl, li, 50);
  }

  function addHistory(text) {
    const li = document.createElement("li");
    li.innerHTML = '<span class="dot"></span><span class="msg"></span><time></time>';
    li.querySelector(".msg").textContent = text;
    li.querySelector("time").textContent = timeLabel();
    prepend(historyEl, li, 30);
  }

  function showError(message) {
    errorBar.textContent = message;
    errorBar.hidden = false;
    clearTimeout(showError.timer);
    showError.timer = setTimeout(() => { errorBar.hidden = true; }, 8000);
  }

  function renderSystem(info) {
    sysEl.innerHTML = "";
    Object.entries(info || {}).forEach(([key, value]) => {
      const dt = document.createElement("dt");
      const dd = document.createElement("dd");
      dt.textContent = key.replace(/_/g, " ");
      dd.textContent = value;
      sysEl.append(dt, dd);
    });
  }

  // ----- Python -> JS -------------------------------------------------------------
  eel.expose(on_state);
  function on_state(payload) { setState(payload); }

  eel.expose(on_transcript);
  function on_transcript(payload) { transcriptEl.textContent = payload.text || ""; }

  eel.expose(on_reply);
  function on_reply(payload) { replyEl.textContent = payload.text || ""; }

  eel.expose(on_activity);
  function on_activity(item) { addActivity(item); }

  eel.expose(on_level);
  function on_level(level) { orb.setLevel(level); }

  eel.expose(on_mic_level);
  function on_mic_level(level) { orb.setMicLevel(level); }

  eel.expose(on_listening);
  function on_listening(payload) { setListening(payload && payload.on); }

  eel.expose(on_error);
  function on_error(payload) {
    showError((payload.source ? payload.source + ": " : "") + payload.message);
    addActivity({ kind: payload.source || "error", message: payload.message, status: "failed" });
  }

  // ----- JS -> Python -------------------------------------------------------------
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const text = input.value.trim();
    if (!text) return;
    transcriptEl.textContent = text;
    addHistory(text);
    input.value = "";
    eel.submit_text(text)();
  });

  stopBtn.addEventListener("click", () => {
    stopBtn.disabled = true;
    eel.request_stop()();
  });

  micBtn.addEventListener("click", toggleMic);
  orbCanvas.addEventListener("click", toggleMic);

  // ----- Boot ---------------------------------------------------------------------
  function markConnection(ok) {
    conn.textContent = ok ? "connected" : "disconnected";
    conn.className = "conn " + (ok ? "online" : "offline");
  }

  function boot() {
    eel.get_snapshot()((snap) => {
      markConnection(true);
      document.title = `${snap.name} ${snap.version}`;
      setState(snap.state);
      setListening(snap.listening);
      micBtn.disabled = !snap.mic_available;
      renderSystem(Object.assign({ version: snap.version }, snap.system));
      (snap.activity || []).forEach(addActivity);
      const replies = snap.replies || [];
      if (replies.length) replyEl.textContent = replies[replies.length - 1];
      input.focus();
    });
  }

  // eel.js opens its websocket on DOMContentLoaded (its listener was registered first,
  // because eel.js loads in <head>), so ours runs after the socket object exists.
  document.addEventListener("DOMContentLoaded", () => {
    if (!window.eel || !eel._websocket) {
      markConnection(false);
      showError("eel.js did not load; open the panel from the ULTRON process.");
      return;
    }
    eel._websocket.addEventListener("open", boot);
    eel._websocket.addEventListener("close", () => {
      markConnection(false);
      if (badge.className.indexOf("stopping") === -1) {
        setState({ state: "error", detail: "disconnected" });
      }
    });
    if (eel._websocket.readyState === WebSocket.OPEN) boot();
  });
})();
