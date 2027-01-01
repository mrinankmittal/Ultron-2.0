/* Panel glue: renders what Python sends, forwards what the user does. No business logic. */
(function () {
  const $ = (id) => document.getElementById(id);
  const badge = $("state-badge");
  const conn = $("connection");
  const transcriptEl = $("transcript");
  const replyEl = $("reply");
  const reportCard = $("report-card");
  const reportTitle = $("report-title");
  const reportBody = $("report-body");
  const reportScore = $("report-score");
  const reportCritic = $("report-critic");
  const reportFeedback = $("report-feedback");
  const reportClose = $("report-close");
  const researchGraph = $("research-graph");
  const researchGraphNodes = $("research-graph-nodes");
  const researchGraphCaption = $("research-graph-caption");
  const researchGraphHeading = $("research-graph-heading");
  const GRAPH_LABELS = {
    search: "Search",
    read: "Read",
    analysts: "Analysts",
    write: "Write",
    critic: "Critic",
    finalize: "Finalize",
  };
  const GRAPH_ORDER = Object.keys(GRAPH_LABELS);
  const GRAPH_FLOW = [
    { row: 1, col: 1, name: "search" },
    { row: 1, col: 2, edge: "→" },
    { row: 1, col: 3, name: "read" },
    { row: 1, col: 4, edge: "→" },
    { row: 1, col: 5, name: "analysts" },
    { row: 2, col: 5, edge: "↓" },
    { row: 3, col: 5, name: "write" },
    { row: 3, col: 4, edge: "←" },
    { row: 3, col: 3, name: "critic" },
    { row: 3, col: 2, edge: "←" },
    { row: 3, col: 1, name: "finalize" },
  ];
  const TRAVEL_LABELS = {
    guard: "Guard",
    supervisor: "Supervisor",
    weather: "Weather",
    flights: "Flights",
    hotels: "Hotels",
    budget: "Budget",
    itinerary: "Itinerary",
    approve: "Approve",
    finalize: "Finalize",
  };
  const awarenessChips = $("awareness-chips");
  const awarenessWorkspace = $("awareness-workspace");
  const awarenessOffer = $("awareness-offer");
  const awarenessNotices = $("awareness-notices");
  const awarenessDecisions = $("awareness-decisions");
  const activityEl = $("activity");
  const historyEl = $("history");
  const sysEl = $("sysinfo");
  const dataEl = $("data-tables");
  const dataCard = $("data-card");
  const docListEl = $("doc-list");
  const docUpload = $("doc-upload");
  const errorBar = $("error-bar");
  const form = $("input-form");
  const input = $("text-input");
  const stopBtn = $("stop-btn");
  const micBtn = $("mic-btn");
  const camBtn = $("cam-btn");
  const orbCanvas = $("orb");
  const visCanvas = $("visualiser");
  const visCtx = visCanvas ? visCanvas.getContext("2d") : null;
  const wakeHint = $("wake-hint");
  const confirmBox = $("confirm");
  const confirmText = $("confirm-text");
  const voiceStatus = $("voice-status");
  const voiceBar = document.querySelector(".voicebar");
  let connected = false;
  let latestBoard = {};
  const confirmYes = $("confirm-yes");
  const confirmNo = $("confirm-no");
  let listening = false;
  let cameraOn = false;
  let pendingConfirmId = null;
  let wakeWord = false;
  const visBars = new Array(24).fill(0);

  let orb = {
    setState() {},
    setLevel() {},
    setMicLevel() {},
    setGesture() {},
    setScale() {},
  };
  window.ultronOrb = orb;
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
    updateWakeHint(state);
    updateVoiceStatus(state);
    if (state === "stopping") {
      input.disabled = true;
      stopBtn.disabled = true;
      micBtn.disabled = true;
      if (camBtn) camBtn.disabled = true;
      setTimeout(() => window.close(), 300);
    }
  }

  function setListening(on) {
    listening = !!on;
    micBtn.setAttribute("aria-pressed", listening ? "true" : "false");
    micBtn.textContent = listening ? "Mic on" : "Mic off";
    if (voiceBar) voiceBar.classList.toggle("listening", listening);
    updateVoiceStatus();
    if (!listening) {
      orb.setMicLevel(0);
      drawVisualiser(0);
    }
    updateWakeHint();
  }

  function updateVoiceStatus(state) {
    if (!voiceStatus) return;
    const badgeState = state || (badge.className.replace("badge", "").trim()) || "idle";
    if (listening) voiceStatus.textContent = "ULTRON is listening...";
    else if (badgeState === "speaking") voiceStatus.textContent = "ULTRON is speaking.";
    else if (badgeState === "thinking" || badgeState === "executing") voiceStatus.textContent = "ULTRON is working.";
    else voiceStatus.textContent = "ULTRON is standing by.";
  }

  function updateWakeHint(state) {
    if (!wakeHint) return;
    const badgeState = state || (badge.className.replace("badge", "").trim()) || "idle";
    const waiting = wakeWord && listening && (badgeState === "idle" || badgeState === "listening");
    wakeHint.hidden = !waiting;
  }

  function drawVisualiser(level) {
    if (!visCtx || !visCanvas) return;
    const value = Math.max(0, Math.min(1, Number(level) || 0));
    visBars.shift();
    visBars.push(value);
    const width = visCanvas.width;
    const height = visCanvas.height;
    visCtx.clearRect(0, 0, width, height);
    const gap = 3;
    const barWidth = (width - gap * visBars.length) / visBars.length;
    visBars.forEach((bar, index) => {
      const barHeight = Math.max(2, bar * (height - 4));
      visCtx.fillStyle = `rgba(61, 255, 154, ${0.25 + bar * 0.75})`;
      visCtx.fillRect(index * (barWidth + gap), height - barHeight, barWidth, barHeight);
    });
  }

  function toggleMic() {
    if (micBtn.disabled) return;
    eel.set_listening(!listening)((ok) => {
      if (ok === false && !listening) showError("The microphone could not be started. See the activity feed.");
    });
  }

  function setCamera(on) {
    cameraOn = !!on;
    if (camBtn) {
      camBtn.setAttribute("aria-pressed", cameraOn ? "true" : "false");
      camBtn.textContent = cameraOn ? "Cam on" : "Cam off";
    }
    const idle = $("cam-idle");
    const box = $("cam-preview");
    if (idle) idle.hidden = cameraOn;
    if (box) box.hidden = !cameraOn;
    if (!cameraOn) {
      const img = $("cam-frame");
      if (img) img.removeAttribute("src");
      const hint = $("cam-hint");
      if (hint) hint.textContent = "Hold one hand up";
      if (orb && typeof orb.setGesture === "function") orb.setGesture({ name: "none" });
    }
  }

  function toggleCam() {
    if (!camBtn || camBtn.disabled) return;
    if (!window.eel || typeof eel.set_camera !== "function") {
      showError("Camera control is not available. Restart ULTRON.");
      return;
    }
    eel.set_camera(!cameraOn)((ok) => {
      if (ok === false && !cameraOn) showError("The camera could not be started. See the activity feed.");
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

  function asNodeList(raw) {
    if (Array.isArray(raw)) return raw.filter((item) => item && item.name);
    if (raw && typeof raw === "object") {
      return Object.keys(raw)
        .sort()
        .map((key) => raw[key])
        .filter((item) => item && item.name);
    }
    return [];
  }

  function defaultGraphNodes() {
    return GRAPH_ORDER.map((name) => ({ name: name, status: "pending", detail: "" }));
  }

  function renderGraph(nodes, kind) {
    if (!researchGraph || !researchGraphNodes) return;
    const list = asNodeList(nodes);
    const show = kind === "deep_research" || kind === "plan_trip" || list.length > 0;
    if (!show) {
      researchGraph.hidden = true;
      researchGraphNodes.replaceChildren();
      if (researchGraphCaption) researchGraphCaption.textContent = "";
      return;
    }
    if (researchGraphHeading) {
      researchGraphHeading.textContent = kind === "plan_trip" ? "Travel graph" : "Research graph";
    }
    if (kind === "plan_trip") {
      renderLinearGraph(list.length ? list : Object.keys(TRAVEL_LABELS).map((name) => ({
        name: name, status: "pending", detail: "",
      })), TRAVEL_LABELS);
      return;
    }
    const byName = {};
    (list.length ? list : defaultGraphNodes()).forEach((node) => {
      if (node && node.name) byName[node.name] = node;
    });
    const frag = document.createDocumentFragment();
    let caption = "";
    researchGraphNodes.className = "graph-flow";
    GRAPH_FLOW.forEach((cell) => {
      const item = document.createElement("div");
      item.style.gridRow = String(cell.row);
      item.style.gridColumn = String(cell.col);
      if (cell.edge) {
        item.className = "graph-edge";
        item.setAttribute("aria-hidden", "true");
        item.textContent = cell.edge;
      } else {
        const info = byName[cell.name] || { name: cell.name, status: "pending", detail: "" };
        item.className = "graph-node " + (info.status || "pending");
        item.setAttribute("role", "listitem");
        if (info.detail) item.title = info.detail;
        item.textContent = GRAPH_LABELS[cell.name] || cell.name;
        if (info.status === "running" || info.status === "failed") {
          caption = (GRAPH_LABELS[cell.name] || cell.name) +
            (info.status === "failed" ? " failed" : " running") +
            (info.detail ? " — " + info.detail : "");
        } else if (!caption && info.status === "ok" && cell.name === "finalize") {
          caption = "Report ready";
        }
      }
      frag.append(item);
    });
    researchGraphNodes.replaceChildren(frag);
    if (researchGraphCaption) {
      researchGraphCaption.textContent = caption || "Working through the graph…";
    }
    researchGraph.hidden = false;
  }

  function renderLinearGraph(list, labels) {
    const frag = document.createDocumentFragment();
    let caption = "";
    researchGraphNodes.className = "graph-flow graph-flow-linear";
    list.forEach((info, index) => {
      if (index) {
        const edge = document.createElement("div");
        edge.className = "graph-edge";
        edge.setAttribute("aria-hidden", "true");
        edge.textContent = "→";
        frag.append(edge);
      }
      const item = document.createElement("div");
      item.className = "graph-node " + (info.status || "pending");
      item.setAttribute("role", "listitem");
      if (info.detail) item.title = info.detail;
      const label = labels[info.name] || info.name;
      item.textContent = label;
      if (info.status === "running" || info.status === "failed") {
        caption = label + (info.status === "failed" ? " failed" : " running") +
          (info.detail ? " — " + info.detail : "");
      } else if (!caption && info.status === "ok" && info.name === "finalize") {
        caption = "Briefing ready";
      }
      frag.append(item);
    });
    researchGraphNodes.replaceChildren(frag);
    if (researchGraphCaption) {
      researchGraphCaption.textContent = caption || "Working through the graph…";
    }
    researchGraph.hidden = false;
  }

  function showReport(payload) {
    if (!reportCard) return;
    const nodes = asNodeList(payload && payload.nodes);
    const kind = (payload && payload.kind) || "";
    const isResearch = kind === "deep_research" || kind === "plan_trip" || nodes.length > 0;
    const hasBody = !!(payload && String(payload.body || "").trim());
    if (!payload || (!hasBody && !isResearch)) {
      reportCard.hidden = true;
      return;
    }
    renderGraph(nodes, kind);
    if (payload.title && reportTitle) reportTitle.textContent = payload.title;
    if (reportBody) {
      reportBody.textContent = hasBody
        ? payload.body
        : (isResearch ? "Working through the research graph…" : "");
    }
    if (hasBody || !isResearch) {
      if (reportScore) {
        reportScore.textContent = payload.score ? payload.score + " / 10" : "";
      }
      if (reportCritic && reportFeedback) {
        if (payload.extra) {
          reportFeedback.textContent = payload.extra;
          reportCritic.hidden = false;
        } else {
          reportFeedback.textContent = "";
          reportCritic.hidden = true;
        }
      }
      const scroller = reportCard.querySelector && reportCard.querySelector(".report-scroll");
      if (scroller) scroller.scrollTop = 0;
    }
    reportCard.hidden = false;
  }

  function hideReport() {
    if (reportCard) reportCard.hidden = true;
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

  const DATA_LABELS = {
    history: "Conversation history",
    notes: "Notes",
    water: "Water intake",
    tasks: "Tasks",
    reminders: "Reminders",
    documents: "Documents",
    workspace: "Workspace log",
    facts: "Kept facts",
    episodes: "Work episodes",
    procedures: "Procedures",
    decisions: "Decisions",
    notices: "Notices",
    delegations: "Delegations",
    audit: "Audit log",
    preferences: "Preferences",
  };

  function renderData(payload) {
    if (!dataEl) return;
    const summary = (payload && payload.summary) || payload || {};
    dataEl.innerHTML = "";
    Object.keys(DATA_LABELS).forEach((key) => {
      const li = document.createElement("li");
      const count = document.createElement("span");
      count.className = "count";
      count.textContent = `${DATA_LABELS[key]} — ${summary[key] ?? 0}`;
      const actions = document.createElement("div");
      actions.className = "row-actions";
      if (key === "documents") {
        const upload = document.createElement("button");
        upload.type = "button";
        upload.textContent = "Upload";
        upload.addEventListener("click", () => {
          if (docUpload) docUpload.click();
        });
        actions.appendChild(upload);
      }
      const btn = document.createElement("button");
      btn.type = "button";
      btn.textContent = "Delete";
      btn.addEventListener("click", () => {
        if (!window.confirm(`Delete all ${DATA_LABELS[key].toLowerCase()}? This cannot be undone.`)) {
          return;
        }
        eel.clear_data(key)((result) => {
          if (!result || !result.ok) {
            showError((result && result.error) || "Could not delete that table.");
            return;
          }
          loadData();
        });
      });
      actions.appendChild(btn);
      li.append(count, actions);
      dataEl.appendChild(li);
    });
    renderDocList((payload && payload.documents) || []);
  }

  function renderDocList(docs) {
    if (!docListEl) return;
    docListEl.innerHTML = "";
    if (!docs.length) {
      docListEl.hidden = true;
      return;
    }
    docs.forEach((doc) => {
      const li = document.createElement("li");
      const chunks = doc.chunks != null ? ` · ${doc.chunks} chunks` : "";
      li.textContent = (doc.name || doc.path || "") + chunks;
      docListEl.appendChild(li);
    });
    docListEl.hidden = false;
  }

  function readAsBase64(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => {
        const result = String(reader.result || "");
        const comma = result.indexOf(",");
        resolve(comma >= 0 ? result.slice(comma + 1) : result);
      };
      reader.onerror = () => reject(reader.error);
      reader.readAsDataURL(file);
    });
  }

  async function uploadFiles(fileList) {
    const files = Array.from(fileList || []);
    if (!files.length) return;
    if (!window.eel || typeof eel.upload_document !== "function") {
      showError("Upload is not available. Restart ULTRON.");
      return;
    }
    for (const file of files) {
      addActivity({ kind: "rag", message: "Indexing " + file.name, status: "running" });
      try {
        const b64 = await readAsBase64(file);
        await new Promise((resolve) => {
          eel.upload_document(file.name, b64)((result) => {
            if (!result || !result.ok) {
              showError((result && result.error) || "Could not index " + file.name);
              addActivity({
                kind: "rag",
                message: (result && result.error) || ("Could not index " + file.name),
                status: "failed",
              });
            } else {
              replyEl.textContent = result.message || "";
            }
            resolve();
          });
        });
      } catch (err) {
        showError("Could not read " + file.name);
        addActivity({ kind: "rag", message: "Could not read " + file.name, status: "failed" });
      }
    }
    if (docUpload) docUpload.value = "";
    loadData();
  }

  function loadData() {
    if (!window.eel || typeof eel.get_data !== "function") return;
    eel.get_data()((payload) => renderData(payload));
  }

  function renderBoard(board) {
    if (!awarenessWorkspace) return;
    const view = board || {};
    const workspace = view.workspace;
    const parts = workspace
      ? [workspace.process, workspace.project, workspace.workflow].filter(Boolean)
      : [];
    awarenessWorkspace.textContent = parts.length ? parts.join(" · ") : "No workspace recorded.";
    if (awarenessOffer) {
      awarenessOffer.hidden = !view.offer;
      awarenessOffer.textContent = view.offer ? "Waiting for approval. " + view.offer : "";
    }
    if (awarenessChips) {
      awarenessChips.innerHTML = "";
      if (view.focus) awarenessChips.appendChild(chip("Focus"));
      if (view.quiet && view.quiet !== "off") {
        awarenessChips.appendChild(chip("Quiet " + String(view.quiet).replace("-", "–")));
      }
    }
    fillBoardList(awarenessNotices, view.notices, "Nothing is waiting.");
    fillBoardList(awarenessDecisions, view.decisions, "No decision yet.");
    latestBoard = view;
    renderAgents(view);
    renderRings(view);
  }

  function renderAgents(view) {
    const list = $("agent-list");
    if (!list) return;
    const quiet = view.quiet && view.quiet !== "off";
    const research = (view.decisions || []).some((row) => String(row.action || "").indexOf("research") >= 0);
    const rows = [
      ["Context", view.workspace ? "On" : "Off"],
      ["Coding", view.offer ? "Waiting" : "Idle"],
      ["Gatekeeper", view.focus || quiet ? "Holding" : "Open"],
      ["Memory", (view.decisions || []).length ? "Ready" : "Idle"],
      ["Research", research ? "Suggested" : "Idle"],
    ];
    list.innerHTML = "";
    rows.forEach((row) => {
      const li = document.createElement("li");
      const name = document.createElement("span");
      const status = document.createElement("b");
      name.textContent = row[0];
      status.textContent = row[1];
      li.append(name, status);
      list.appendChild(li);
    });
  }

  function renderRings(view) {
    const notices = (view.notices || []).length;
    const quiet = view.quiet && view.quiet !== "off";
    setRing("ring-focus", view.focus ? 100 : quiet ? 55 : 20);
    setRing("ring-load", Math.min(100, notices * 34));
    setRing("ring-health", connected ? 100 : 15);
  }

  function setRing(id, pct) {
    const ring = $(id);
    if (!ring) return;
    ring.style.setProperty("--pct", String(pct));
    const value = ring.querySelector("b");
    if (value) value.textContent = String(pct);
  }

  function showView(name) {
    document.querySelectorAll(".nav-btn").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.view === name);
    });
    document.querySelectorAll("#dash > .card").forEach((card) => {
      const views = (card.dataset.views || "home").split(/\s+/);
      card.hidden = views.indexOf(name) === -1;
    });
  }

  function tickClock() {
    const dateEl = $("os-date");
    const timeEl = $("os-time");
    const now = new Date();
    if (dateEl) {
      dateEl.textContent = now.toLocaleDateString(undefined, {
        day: "numeric",
        month: "short",
        year: "numeric",
      });
    }
    if (timeEl) timeEl.textContent = now.toLocaleTimeString(undefined, { hour12: false });
  }

  function chip(text) {
    const span = document.createElement("span");
    span.className = "chip";
    span.textContent = text;
    return span;
  }

  function fillBoardList(list, rows, empty) {
    if (!list) return;
    list.innerHTML = "";
    const items = rows && rows.length ? rows : [{ summary: empty }];
    items.forEach((row) => {
      const li = document.createElement("li");
      const label = row.action || row.priority || "";
      const summary = row.summary || "";
      li.textContent = label ? label.replace(/_/g, " ") + " · " + summary : summary;
      li.title = summary;
      list.appendChild(li);
    });
  }

  function loadBoard() {
    if (!window.eel || typeof eel.get_snapshot !== "function") return;
    eel.get_snapshot()((snap) => renderBoard(snap && snap.board));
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
  function on_reply(payload) {
    replyEl.textContent = payload.text || "";
    loadData();
    loadBoard();
  }

  eel.expose(on_activity);
  function on_activity(item) {
    addActivity(item);
    loadBoard();
  }

  eel.expose(on_report);
  function on_report(payload) { showReport(payload); }

  eel.expose(on_level);
  function on_level(level) { orb.setLevel(level); }

  eel.expose(on_mic_level);
  function on_mic_level(level) {
    orb.setMicLevel(level);
    drawVisualiser(level);
  }

  eel.expose(on_listening);
  function on_listening(payload) { setListening(payload && payload.on); }

  eel.expose(on_camera);
  function on_camera(payload) { setCamera(payload && payload.on); }

  eel.expose(on_gesture);
  function on_gesture(payload) {
    if (orb && typeof orb.setGesture === "function") orb.setGesture(payload);
  }

  eel.expose(on_camera_frame);
  function on_camera_frame(payload) {
    const img = $("cam-frame");
    const hint = $("cam-hint");
    if (img && payload && payload.jpeg_b64) {
      img.src = "data:image/jpeg;base64," + payload.jpeg_b64;
    }
    if (hint && payload) hint.textContent = payload.hint || "";
  }

  // Confirmation: Python asks, the user answers once, Python tells us when to close.
  eel.expose(ask_confirmation);
  function ask_confirmation(payload) {
    if (!payload || !payload.request_id) return;
    pendingConfirmId = payload.request_id;
    confirmText.textContent = payload.summary || "Do this?";
    confirmBox.hidden = false;
    confirmNo.focus(); // Enter on the default button is the safe answer
  }

  eel.expose(close_confirmation);
  function close_confirmation(payload) {
    if (!payload || !pendingConfirmId || payload.request_id === pendingConfirmId) hideConfirm();
  }

  function hideConfirm() {
    pendingConfirmId = null;
    confirmBox.hidden = true;
    input.focus();
  }

  function answerConfirm(accepted) {
    const id = pendingConfirmId;
    hideConfirm();
    if (id) eel.confirm(id, !!accepted)();
  }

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

  if (docUpload) {
    docUpload.addEventListener("change", () => uploadFiles(docUpload.files));
  }
  if (dataCard) {
    dataCard.addEventListener("dragover", (event) => {
      event.preventDefault();
      dataCard.classList.add("drop-target");
    });
    dataCard.addEventListener("dragleave", () => dataCard.classList.remove("drop-target"));
    dataCard.addEventListener("drop", (event) => {
      event.preventDefault();
      dataCard.classList.remove("drop-target");
      if (event.dataTransfer) uploadFiles(event.dataTransfer.files);
    });
  }

  if (reportClose) reportClose.addEventListener("click", hideReport);
  micBtn.addEventListener("click", toggleMic);
  if (camBtn) camBtn.addEventListener("click", toggleCam);
  orbCanvas.addEventListener("click", toggleMic);
  confirmYes.addEventListener("click", () => answerConfirm(true));
  confirmNo.addEventListener("click", () => answerConfirm(false));
  confirmBox.addEventListener("click", (event) => {
    if (event.target === confirmBox) answerConfirm(false); // clicking the backdrop declines
  });
  document.addEventListener("keydown", (event) => {
    if (!confirmBox.hidden) {
      if (event.key === "Escape") {
        event.preventDefault();
        answerConfirm(false);
        return;
      }
      if (event.key === "Tab") {
        event.preventDefault();
        const next = document.activeElement === confirmNo ? confirmYes : confirmNo;
        next.focus();
      }
      return;
    }
    if (event.altKey && !event.ctrlKey && !event.metaKey) {
      const key = event.key.toLowerCase();
      if (key === "m") {
        event.preventDefault();
        toggleMic();
      } else if (key === "c") {
        event.preventDefault();
        toggleCam();
      }
    }
    if (event.key === "/" && document.activeElement !== input && event.target.tagName !== "INPUT") {
      event.preventDefault();
      input.focus();
    }
  });

  // ----- Boot ---------------------------------------------------------------------
  function markConnection(ok) {
    connected = !!ok;
    conn.textContent = ok ? "connected" : "disconnected";
    conn.className = "conn " + (ok ? "online" : "offline");
    renderRings(latestBoard);
  }

  function boot() {
    eel.get_snapshot()((snap) => {
      markConnection(true);
      document.title = `${snap.name} ${snap.version}`;
      setState(snap.state);
      wakeWord = !!(snap.system && snap.system.wake_word);
      setListening(snap.listening);
      micBtn.disabled = !snap.mic_available;
      setCamera(snap.camera_on);
      if (camBtn) camBtn.disabled = !snap.cam_available;
      renderSystem(Object.assign({ version: snap.version }, snap.system));
      renderBoard(snap.board);
      renderData({ summary: snap.data || {} });
      loadData();
      (snap.activity || []).forEach(addActivity);
      if (snap.pending_confirmation) ask_confirmation(snap.pending_confirmation);
      const replies = snap.replies || [];
      if (replies.length) replyEl.textContent = replies[replies.length - 1];
      if (snap.report) showReport(snap.report);
      input.focus();
    });
  }

  // eel.js opens its websocket on DOMContentLoaded (its listener was registered first,
  // because eel.js loads in <head>), so ours runs after the socket object exists.
  document.querySelectorAll(".nav-btn").forEach((btn) => {
    btn.addEventListener("click", () => showView(btn.dataset.view));
  });
  tickClock();
  setInterval(tickClock, 1000);
  renderAgents({});
  renderRings({});

  document.addEventListener("DOMContentLoaded", () => {
    if (typeof window.UltronOrb === "function") {
      orb = new window.UltronOrb($("orb"));
      window.ultronOrb = orb;
    }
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
