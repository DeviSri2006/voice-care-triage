"use strict";

const BASE = window.location.origin;
const mic = document.getElementById("mic");
const textInput = document.getElementById("textInput");
const sendBtn = document.getElementById("sendBtn");
const resetBtn = document.getElementById("resetBtn");
const lowConf = document.getElementById("lowConf");
const conversation = document.getElementById("conversation");
const summaryPanel = document.getElementById("summaryPanel");

const elState = document.getElementById("statusState");
const elLang = document.getElementById("statusLang");
const elSymptoms = document.getElementById("statusSymptoms");
const elLoc = document.getElementById("statusLoc");
const elAction = document.getElementById("statusAction");
const elEmerg = document.getElementById("statusEmerg");

const elSumSession = document.getElementById("sumSession");
const elSumLang = document.getElementById("sumLang");
const elSumSymptoms = document.getElementById("sumSymptoms");
const elSumEmerg = document.getElementById("sumEmerg");
const elSumLoc = document.getElementById("sumLoc");
const elSumAction = document.getElementById("sumAction");
const elSumMessage = document.getElementById("sumMessage");

let sessionId = null;
let recognition = null;
const synth = window.speechSynthesis || null;

function startRecognition() {
  if (!("webkitSpeechRecognition" in window) && !("SpeechRecognition" in window)) {
    appendMsg("bot", "Speech recognition is not supported in this browser. Please type instead.");
    return;
  }
  const Ctor = window.SpeechRecognition || window.webkitSpeechRecognition;
  recognition = new Ctor();
  recognition.lang = "en-IN";
  recognition.interimResults = false;
  recognition.maxAlternatives = 1;

  mic.classList.add("listening");

  recognition.onresult = (event) => {
    const transcript = event.results[0][0].transcript;
    textInput.value = transcript;
    appendMsg("user", transcript);
    sendTurn(transcript);
  };
  recognition.onend = () => {
    mic.classList.remove("listening");
    recognition = null;
  };
  recognition.onerror = () => {
    mic.classList.remove("listening");
    recognition = null;
  };
  recognition.start();
}

function stopRecognition() {
  if (recognition) {
    try { recognition.stop(); } catch (e) {}
    recognition = null;
  }
  mic.classList.remove("listening");
}

mic.addEventListener("click", () => {
  if (recognition) { stopRecognition(); } else { startRecognition(); }
});
mic.addEventListener("keydown", (e) => {
  if (e.key === "Enter" || e.key === " ") {
    e.preventDefault();
    if (recognition) { stopRecognition(); } else { startRecognition(); }
  }
});

textInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    const text = textInput.value.trim();
    if (!text) return;
    appendMsg("user", text);
    textInput.value = "";
    sendTurn(text);
  }
});

sendBtn.addEventListener("click", () => {
  const text = textInput.value.trim();
  if (!text) return;
  appendMsg("user", text);
  textInput.value = "";
  sendTurn(text);
});

function resetUiState() {
  sessionId = null;
  conversation.innerHTML = '<div class="msg system">New call started.</div>';
  summaryPanel.classList.add("hidden");
  [elState, elLang, elSymptoms, elLoc, elAction].forEach((el) => {
    if (el) el.textContent = "-";
  });
  if (elEmerg) {
    elEmerg.textContent = "No";
    elEmerg.className = "v badge badge-info";
  }
}

resetBtn.addEventListener("click", async () => {
  resetUiState();
  await startCall();
});

async function startCall() {
  try {
    const lang = "english";
    const res = await fetch(`${BASE}/api/call/start`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ language: lang }),
    });
    const data = await res.json();
    sessionId = data.session_id;
    if (data.prompt) {
      appendMsg("bot", data.prompt);
      speak(data.prompt);
    }
  } catch (e) {
    appendMsg("bot", "Unable to start the call. Is the server running?");
    console.error(e);
  }
}

async function sendTurn(text) {
  if (!sessionId) {
    await startCall();
    if (!sessionId) return;
  }
  try {
    const res = await fetch(`${BASE}/api/call/turn`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        session_id: sessionId,
        text: text,
        low_confidence: Boolean(lowConf && lowConf.checked),
      }),
    });
    const data = await res.json();
    renderTurn(data);
    if (!data.done && data.prompt) {
      appendMsg("bot", data.prompt);
      speak(data.prompt);
    }
    if (data.done) {
      await fetchSummary();
    }
  } catch (e) {
    appendMsg("bot", "Unable to process your turn. Is the server running?");
    console.error(e);
  }
}

async function fetchSummary() {
  if (!sessionId) return;
  try {
    const res = await fetch(`${BASE}/api/call/summary`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: sessionId }),
    });
    const data = await res.json();
    if (data && data.summary) {
      renderSummary(data.summary);
    }
  } catch (e) {
    console.error(e);
  }
}

function renderTurn(data) {
  if (!data) return;
  elState.textContent = data.state || "-";
  elLang.textContent = data.language || "-";
  elSymptoms.textContent = (data.symptoms && data.symptoms.length) ? data.symptoms.join(", ") : "-";
  elEmerg.textContent = data.is_emergency ? "Yes" : "No";
  elEmerg.className = `v badge ${data.is_emergency ? "badge-danger" : "badge-info"}`;

  const loc = data.location || {};
  const locText = [loc.city, loc.area].filter(Boolean).join(", ");
  if (locText) {
    elLoc.textContent = locText;
  } else if (data.is_emergency) {
    elLoc.textContent = "Confirming location for dispatch...";
  } else {
    elLoc.textContent = "-";
  }

  if (data.action_taken === "clinic_booking") {
    elAction.textContent = "Clinic booking";
  } else if (data.action_taken === "emergency_dispatch" || data.is_emergency) {
    elAction.textContent = "Emergency dispatch";
  } else if (data.action_taken === "fallback") {
    elAction.textContent = "Fallback - contact help directly";
  } else {
    elAction.textContent = "-";
  }

  if (data.confirmation_question) {
    appendSystem(data.confirmation_question);
  }
}

function renderSummary(s) {
  summaryPanel.classList.remove("hidden");
  elSumSession.textContent = s.session_id || "-";
  elSumLang.textContent = s.language || "-";
  elSumSymptoms.textContent = (s.symptoms && s.symptoms.length) ? s.symptoms.join(", ") : "-";
  elSumEmerg.textContent = s.is_emergency ? "Yes" : "No";
  const loc = s.location || {};
  elSumLoc.textContent = [loc.city, loc.area].filter(Boolean).join(", ") || "-";
  elSumAction.textContent = s.action_taken || "-";
  elSumMessage.textContent = s.message || "-";

  summaryPanel.scrollIntoView({ behavior: "smooth", block: "start" });
  speak(`Call complete. Action: ${s.action_taken || "none"}. Location: ${loc.city || ""} ${loc.area || ""}.`);
}

function speak(text) {
  if (!text || !synth) return;
  try {
    synth.cancel();
    const u = new SpeechSynthesisUtterance(text);
    u.lang = "en-IN";
    u.rate = 0.95;
    synth.speak(u);
  } catch (e) {
    console.warn("Speech synthesis unavailable:", e);
  }
}

function buildMobileSummary(s) {
  const loc = s.location || {};
  return [
    "Voice Care Triage - Mobile Summary",
    "================================",
    "Session: " + (s.session_id || "-"),
    "Language: " + (s.language || "-"),
    "Symptoms: " + ((s.symptoms && s.symptoms.length) ? s.symptoms.join(", ") : "-"),
    "Emergency: " + (s.is_emergency ? "Yes" : "No"),
    "Location: " + ([loc.city, loc.area].filter(Boolean).join(", ") || "-"),
    "Action: " + (s.action_taken || "-"),
    "Details: " + (s.message || "-"),
    "",
    "This is an automated triage summary. In a real emergency, call your local emergency number.",
  ].join("\n");
}

function buildEmailSummary(s) {
  const loc = s.location || {};
  const prov = s.provider || {};
  return [
    "Voice Care Triage - Post-Call Summary",
    "=====================================",
    "Session ID: " + (s.session_id || "-"),
    "Language: " + (s.language || "-"),
    "Turns: " + (s.turn || "-"),
    "",
    "Symptoms: " + ((s.symptoms && s.symptoms.length) ? s.symptoms.join(", ") : "-"),
    "Emergency: " + (s.is_emergency ? "Yes" : "No"),
    "",
    "Location:",
    "  City: " + (loc.city || "-"),
    "  Area: " + (loc.area || "-"),
    "  Confirmed: " + (loc.confirmed ? "Yes" : "No"),
    "",
    "Action taken: " + (s.action_taken || "-"),
    "Message: " + (s.message || "-"),
    prov.name ? "Provider: " + prov.name : "",
    prov.contact ? "Contact: " + prov.contact : "",
    prov.slot ? "Slot: " + prov.slot : "",
    "",
    "---",
    "This is an automated triage summary. Not a substitute for professional medical advice.",
    "In a real emergency, call your local emergency number immediately.",
  ].filter(Boolean).join("\n");
}

document.getElementById("copyMobile").addEventListener("click", () => {
  if (!sessionId) return;
  fetch(`${BASE}/api/call/summary`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ session_id: sessionId }),
  })
    .then((r) => r.json())
    .then((d) => {
      const text = buildMobileSummary(d.summary);
      navigator.clipboard.writeText(text).then(() => alert("Mobile summary copied to clipboard."));
    });
});

document.getElementById("copyEmail").addEventListener("click", () => {
  if (!sessionId) return;
  fetch(`${BASE}/api/call/summary`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ session_id: sessionId }),
  })
    .then((r) => r.json())
    .then((d) => {
      const text = buildEmailSummary(d.summary);
      navigator.clipboard.writeText(text).then(() => alert("Email summary copied to clipboard."));
    });
});

function appendMsg(who, text) {
  const div = document.createElement("div");
  div.className = `msg ${who}`;
  div.textContent = text;
  conversation.appendChild(div);
  conversation.scrollTop = conversation.scrollHeight;
}

function appendSystem(text) {
  const div = document.createElement("div");
  div.className = "msg system";
  div.textContent = text;
  conversation.appendChild(div);
  conversation.scrollTop = conversation.scrollHeight;
}

startCall();