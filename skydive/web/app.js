"use strict";
const $ = id => document.getElementById(id);
const make = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
let busy = false, pending = null, live = null, settings = {}, lang = localStorage.lang || "auto", spoken = "en", voiceOK = true;

async function api(path, body) {
  const r = await fetch("/api/" + path, body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const d = await r.json();
  if (!r.ok) throw new Error(d.error || "Something went wrong");
  return d;
}
const act = (path, body = {}) => api(path, body).catch(e => { hint(e.message); throw e; });
const quiet = p => p.catch(() => {});
const hint = t => { $("hint").textContent = t; };
const line = t => { $("line").textContent = t; };

// ---- conversation
function add(el) {
  $("empty")?.remove();
  const box = $("talk"), stick = box.scrollHeight - box.scrollTop - box.clientHeight < 90;
  $("log").append(el);
  if (stick) box.scrollTop = box.scrollHeight;
  return el;
}
const LABEL = { COMPLETED: "Done and checked", PARTIAL: "Partly done", FAILED: "Not done", CANCELLED: "Stopped", UNVERIFIED: "Not verified", INTERRUPTED: "Interrupted", RESUMED: "Continued in a new task",
  ANSWERED: "Answered", PLANNING: "Thinking", EXECUTING: "Working", VERIFYING: "Checking the result", WAITING_APPROVAL: "Waiting for you" };

function setBusy(on) { busy = on; $("stop").hidden = !on; if (!on) line("Ready"); }

const handlers = {
  state(s) {
    settings = s.settings; voiceOK = s.voice;
    for (const k of ["speak", "send_screen"]) $(k).checked = settings[k];
    for (const k of ["model", "whisper_model", "preview_ms"]) $(k).value = settings[k];
    setBusy(s.busy); if (s.busy) line(LABEL[s.task?.status] || "Working");
    handlers.pending(s.pending);
    if (!s.guard) notice("The emergency stop could not start, so SkyDive will not use your mouse. Restart SkyDive.", "");
  },
  user(t) { live = null; add(make("div", "me", t)); setBusy(true); line("Thinking"); },
  delta(t) { if (!live) live = add(make("div", "ai", "")); live.textContent += t; const b = $("talk"); b.scrollTop = b.scrollHeight; },
  text(t) { if (!live) live = add(make("div", "ai", "")); live.textContent = t; live = null; },
  plan(steps) { const ol = make("ol", "plan"); steps.forEach(s => ol.append(make("li", "", s))); add(ol); },
  status(s) { line(s.text || LABEL[s.status] || s.status); if (s.text && s.status === "EXECUTING") add(make("p", "now", s.text)); },
  memory(t) { add(make("p", "now", "Remembered: " + t)); },
  pending(p) {
    pending = p; $("ask").hidden = !p;
    if (!p) { $("text").placeholder = "Type, or / for a skill"; return; }
    show("talk"); requestAnimationFrame(() => { $("talk").scrollTop = $("talk").scrollHeight; });
    const q = p.kind === "question";
    $("askwhy").textContent = q ? "SkyDive asks" : `Allow this? ${p.why[0].toUpperCase()}${p.why.slice(1)}.`;
    $("asktext").textContent = p.text; $("askbtns").hidden = q;
    if (q) { $("text").placeholder = "Your answer"; $("text").focus(); }
    say(q ? p.text : spoken === "id" ? "Aku butuh izinmu dulu." : "I need your permission first.");
  },
  stopped(r) { hush(); line(r); },
  done(d) {
    live = null; setBusy(false);
    const bad = ["FAILED", "CANCELLED", "UNVERIFIED"].includes(d.status);
    if (d.status !== "ANSWERED") {
      const e = make("p", "end" + (bad ? " bad" : "")); e.append(make("b", "", LABEL[d.status]));
      const why = d.report?.evidence || (bad ? d.text : ""); if (why && d.status !== "UNVERIFIED") e.append(". " + why);
      if (d.status === "UNVERIFIED") e.append(". SkyDive acted but did not prove the result. Please check it.");
      add(e);
    }
    if (d.error && /log ?in|authenticat|401/i.test(d.text)) checkAccount();
    if (!d.error && d.status !== "CANCELLED") say(d.text);
  },
};
let events;
function connect() {
  events = new EventSource("/api/events");
  events.onmessage = m => { const e = JSON.parse(m.data); handlers[e.kind]?.(e.data); };
  events.onerror = () => line("SkyDive is not running");
}

// ---- input
async function send(text) {
  text = text.trim(); if (!text) return;
  $("slash").hidden = true;
  if (pending?.kind === "question") { const id = pending.id; $("text").value = ""; add(make("div", "me", text)); return quiet(act("answer", { id, value: text })); }
  if (/^(stop|berhenti|hentikan|cancel|batal)[.! ]*$/i.test(text) && busy) { $("text").value = ""; return quiet(act("stop")); }
  if (pending) return hint("Use the buttons to allow or refuse");
  hush();
  try { await act("send", { text, screen: settings.send_screen !== false }); $("text").value = ""; size(); hint(""); } catch { /* hint already shown */ }
}
const size = () => { const t = $("text"); t.style.height = "auto"; t.style.height = t.scrollHeight + 2 + "px"; };
$("form").onsubmit = e => { e.preventDefault(); send($("text").value); };
$("text").oninput = () => { size(); slash(); };
$("text").onkeydown = e => {
  const items = [...$("slash").children], open = !$("slash").hidden && items.length, at = items.findIndex(i => i.ariaSelected === "true");
  if (open && (e.key === "ArrowDown" || e.key === "ArrowUp")) {
    e.preventDefault(); const to = (at + (e.key === "ArrowDown" ? 1 : items.length - 1)) % items.length;
    items.forEach((i, n) => { i.ariaSelected = String(n === to); }); items[to].scrollIntoView({ block: "nearest" });
  } else if (open && (e.key === "Tab" || e.key === "Enter")) { e.preventDefault(); items[Math.max(0, at)].click(); }
  else if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); send($("text").value); }
};
let slashN = 0;
async function slash() {
  const m = $("text").value.match(/^\/([\w:-]*)$/), n = ++slashN;
  if (!m) { $("slash").hidden = true; return; }
  const found = await api("skills?q=" + encodeURIComponent(m[1])).catch(() => []);
  if (n !== slashN) return;
  $("slash").replaceChildren(...found.slice(0, 8).map((s, i) => {
    const li = make("li", "", "/" + s.name); li.ariaSelected = String(!i); li.title = s.description;
    li.onclick = () => { $("text").value = `/${s.name} `; $("slash").hidden = true; $("text").focus(); }; return li;
  }));
  $("slash").hidden = !found.length;
}
document.querySelectorAll(".try").forEach(b => { b.onclick = () => send(b.textContent); });
$("stop").onclick = () => quiet(act("stop"));
$("allow").onclick = () => pending && quiet(act("answer", { id: pending.id, value: true }));
$("deny").onclick = () => pending && quiet(act("answer", { id: pending.id, value: false }));
$("new").onclick = async () => { try { await act("new"); $("log").replaceChildren(); hint("New chat"); } catch { /* shown */ } };

// ---- lists
function row(title, text, button, fn) {
  const li = make("li"); li.append(make("b", "", title));
  if (button) { const b = make("button", "", button); b.onclick = () => fn(li); li.append(b); }
  if (text) li.append(make("p", "", text)); return li;
}
const none = t => { const p = make("li", "dim", t); return [p]; };
const tabs = {
  async skills() {
    const s = await api("skills?q=" + encodeURIComponent($("skillq").value));
    $("skilllist").replaceChildren(...(s.length ? s.map(k => row("/" + k.name, k.description, "Use", () => { show("talk"); $("text").value = `/${k.name} `; $("text").focus(); })) : none("No skill matches that.")));
  },
  async memory() {
    const m = await api("memories");
    $("memlist").replaceChildren(...(m.length ? m.map(k => row(k.content, k.kind, "Forget", async li => { await act("forget", { id: k.id }); li.remove(); })) : none("Nothing yet. Tell SkyDive something worth remembering.")));
  },
  async history() {
    const t = await api("tasks");
    $("tasklist").replaceChildren(...(t.length ? t.map(k => row(k.text, `${LABEL[k.status] || k.status}, ${new Date(k.created * 1000).toLocaleString()}`,
      k.status === "INTERRUPTED" ? "Continue" : "", () => { show("talk"); quiet(act("resume", { id: k.id })); })) : none("No tasks yet.")));
  },
  settings() { return checkAccount(); },
};
function show(tab) {
  document.querySelectorAll("main section").forEach(s => { s.hidden = s.id !== tab; });
  document.querySelectorAll("nav button").forEach(b => { b.dataset.tab === tab ? b.setAttribute("aria-current", "page") : b.removeAttribute("aria-current"); });
  Promise.resolve(tabs[tab]?.()).catch(e => hint(e.message));
}
document.querySelectorAll("nav button").forEach(b => { b.onclick = () => show(b.dataset.tab); });
$("skillq").oninput = () => quiet(tabs.skills());
for (const k of ["speak", "send_screen"]) $(k).onchange = e => { if (k === "speak" && !e.target.checked) hush(); quiet(act("settings", { [k]: e.target.checked })); };
for (const k of ["model", "whisper_model"]) $(k).onchange = e => quiet(act("settings", { [k]: e.target.value }));
$("preview_ms").onchange = e => quiet(act("settings", { preview_ms: +e.target.value }));
$("lang").value = lang; $("lang").onchange = e => { lang = localStorage.lang = e.target.value; };

// ---- account
function notice(text, button, fn) {
  const n = $("notice"); n.hidden = !text; n.firstElementChild.textContent = text || "";
  n.lastElementChild.hidden = !button; n.lastElementChild.textContent = button; n.lastElementChild.onclick = fn;
}
async function checkAccount() {
  const a = await api("account");
  $("account").textContent = a.loggedIn ? `Signed in to Claude${a.plan ? `, ${a.plan} plan` : ""}.` : "Not signed in to Claude.";
  if (!a.found) notice("Claude Code is not installed. Get it from claude.com/claude-code, then restart SkyDive.", "");
  else if (!a.loggedIn) notice("Sign in to Claude Code once so SkyDive can use your plan.", "Sign in", async () => {
    await act("login"); hint("Finish in the window that opened");
    for (let i = 0; i < 40; i++) { await new Promise(r => setTimeout(r, 4000)); if ((await api("account")).loggedIn) return checkAccount(); }
  });
  else notice("");
}

// ---- speaking
function say(text) {
  if (!settings.speak || !text) return;
  hush();
  const id = lang === "id" || (lang === "auto" && (spoken === "id" || /\b(yang|sudah|kamu|tidak|belum|dan|untuk|di|ini|itu|aku)\b/i.test(text)));
  const u = new SpeechSynthesisUtterance(text.replace(/[*_#`]/g, "").slice(0, 700));
  u.lang = id ? "id-ID" : "en-US";
  const v = speechSynthesis.getVoices().filter(x => x.lang.replace("_", "-").startsWith(id ? "id" : "en-US"));
  u.voice = v.find(x => /natural/i.test(x.name)) || v[0] || null; u.rate = 1.05;
  speechSynthesis.speak(u);
}
const hush = () => speechSynthesis.cancel();
speechSynthesis.getVoices();

// ---- listening: hold the mic, or hands-free with a simple voice detector
let audio, stream, holding = false, free = false, take = null, before = [], quietFor = 0, loud = 0, floor = .004;
async function openMic() {
  if (audio) return;
  if (!voiceOK) throw new Error("Voice needs: pip install faster-whisper");
  stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } })
    .catch(() => { throw new Error("Allow the microphone for this window"); });
  audio = new AudioContext(); await audio.audioWorklet.addModule("/mic.js");
  const node = new AudioWorkletNode(audio, "mic"); node.port.onmessage = e => block(e.data);
  audio.createMediaStreamSource(stream).connect(node); node.connect(audio.destination);
  quiet(act("warm"));
}
function closeMic() { stream?.getTracks().forEach(t => t.stop()); audio?.close(); audio = stream = null; take = null; before = []; loud = quietFor = 0; meter(0); }
const meter = v => { $("ring").style.setProperty("--level", 1 + Math.min(.55, v * 7)); };
function block(b) {
  const level = Math.sqrt(b.reduce((s, x) => s + x * x, 0) / b.length); meter(level);
  if (holding) { take?.push(b); return; }
  if (!free) return;
  const talking = speechSynthesis.speaking, voice = level > Math.max(.012, floor * 3.5) * (talking ? 2.2 : 1);
  if (!take) {
    if (!voice) floor = floor * .97 + level * .03;
    before = [...before, b].slice(-12); loud = voice ? loud + 1 : 0;
    if (loud >= 5) { hush(); take = [...before]; quietFor = 0; hint("Listening"); }  // barge-in: your voice silences SkyDive
  } else {
    take.push(b); quietFor = voice ? 0 : quietFor + 1;
    if (quietFor > 28 || take.length > 900) { const t = take; take = null; before = []; loud = 0; hear(t); }
  }
}
async function hear(blocks) {
  const n = blocks.length * 512; if (n < 6000) return hint("Hold a little longer");
  const pcm = new Int16Array(n); blocks.forEach((b, i) => b.forEach((x, j) => { pcm[i * 512 + j] = Math.max(-1, Math.min(1, x)) * 32767; }));
  hint("Writing down what you said");
  try {
    const r = await fetch("/api/stt", { method: "POST", headers: { "X-Language": lang }, body: pcm.buffer }), d = await r.json();
    if (!r.ok) throw new Error(d.error);
    if (!d.text) return hint("I did not catch that");
    spoken = d.language; hint(""); await send(d.text);
  } catch (e) { hint(e.message); }
}
async function hold(on) {
  if (on === holding) return;
  if (on) {
    holding = true; hush(); $("mic").classList.add("on"); take = []; hint("Listening, release to send");
    try { await openMic(); } catch (e) { holding = false; take = null; $("mic").classList.remove("on"); hint(e.message); }
    if (!holding && !free) closeMic();
  } else {
    holding = false; $("mic").classList.remove("on"); const t = take; take = null;
    if (!free) closeMic();
    if (t?.length) hear(t);
  }
}
$("mic").onpointerdown = e => { e.preventDefault(); $("mic").setPointerCapture(e.pointerId); hold(true); };
$("mic").onpointerup = $("mic").onpointercancel = () => hold(false);
$("mic").onkeydown = e => { if (e.key === " " || e.key === "Enter") { e.preventDefault(); if (!e.repeat) hold(true); } };
$("mic").onkeyup = () => hold(false);
$("free").onchange = async e => {
  free = e.target.checked;
  try { if (free) { await openMic(); hint("Microphone is on. Just talk."); } else { closeMic(); hint("Microphone is off"); } }
  catch (x) { free = e.target.checked = false; hint(x.message); }
};

connect();
checkAccount().catch(e => hint(e.message));
