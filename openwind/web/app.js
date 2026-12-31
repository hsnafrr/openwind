// Copyright (C) 2026 Hasan Aufar. Made by Hasan Aufar.
// SPDX-License-Identifier: AGPL-3.0-only
// Additional terms under section 7 apply, see NOTICE.md: keep "Made by Hasan Aufar" in the source and on the screen.
"use strict";
const $ = id => document.getElementById(id);
const make = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
let busy = false, pending = null, live = null, settings = {}, spoken = "en", voiceOK = true;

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

// ---- day and night
const dark = matchMedia("(prefers-color-scheme: dark)");
function theme() { document.documentElement.dataset.theme = localStorage.theme || (dark.matches ? "night" : "day"); wind.colour(); }
dark.onchange = theme; theme();

// ---- conversation
function add(el) {
  $("empty")?.remove(); document.body.classList.remove("fresh");
  const box = $("talk"), stick = box.scrollHeight - box.scrollTop - box.clientHeight < 90;
  $("log").append(el);
  if (stick) box.scrollTop = box.scrollHeight;
  return el;
}
const LABEL = { COMPLETED: "Done and checked", PARTIAL: "Partly done", FAILED: "Not done", CANCELLED: "Stopped", UNVERIFIED: "Not verified", INTERRUPTED: "Interrupted", RESUMED: "Continued in a new task",
  ANSWERED: "Answered", PLANNING: "Thinking", EXECUTING: "Working", VERIFYING: "Checking the result", WAITING_APPROVAL: "Waiting for you" };

function setBusy(on) { busy = on; $("stop").hidden = !on; wind.blow(on ? .8 : .25); if (!on) line("Ready"); }
let trail = null, draft = null;
const mute = () => { draft?.remove(); draft = null; };

const handlers = {
  state(s) {
    settings = s.settings; voiceOK = s.voice;
    for (const k of ["speak", "send_screen"]) $(k).checked = settings[k];
    for (const k of ["model", "whisper_model", "preview_ms", "language", "voice", "quiet_s"]) $(k).value = settings[k];
    document.querySelectorAll("#mode button").forEach(b => { b.ariaPressed = String(b.dataset.mode === settings.mode); });
    setBusy(s.busy); if (s.busy) line(LABEL[s.task?.status] || "Working");
    handlers.pending(s.pending);
    if (!s.guard) notice("The emergency stop could not start, so OpenWind will not use your mouse. Restart OpenWind.", "");
  },
  queued(list) { $("queued").hidden = !list.length; $("queued").textContent = "Next: " + list.join(" · "); },
  user(t) { worked = read = false; sentence = ""; held = null; live = trail = null; mute(); add(make("div", "me", t)); setBusy(true); line("Thinking"); },
  delta(t) { if (!live && !t.trim()) return; trail = null; if (!live) live = add(make("div", "ai", "")); live.textContent += t; talk(t); const b = $("talk"); b.scrollTop = b.scrollHeight; },
  cut() { live = null; worked = true; sentence = ""; },
  level(v) { if (v > .01) heardYou(); wind.level(v); $("mic").style.setProperty("--level", Math.min(1, v * 9)); },
  mic(on) { listening(on); },
  partial(t) { if (!draft) draft = add(make("div", "me live", "")); draft.textContent = t; },
  heard(d) { spoken = d.language; mute(); hint(""); },
  notice(t) { mute(); hint(t); },
  step(s) {
    worked = true;
    if (!trail) trail = add(make("ul", "steps"));
    const li = make("li", "", s.text); if (s.ms != null) li.append(make("time", "", (s.ms / 1000).toFixed(1) + " s"));
    trail.append(li); live = null; const b = $("talk"); b.scrollTop = b.scrollHeight;
  },
  plan(steps) { const ol = make("ol", "plan"); steps.forEach(s => ol.append(make("li", "", s))); add(ol); },
  status(s) { line(s.text || LABEL[s.status] || s.status); },
  memory(t) { add(make("p", "end", "Remembered: " + t)); },
  pending(p) {
    if (pending && !p) held = null;  // answered, so the question need not be read any more
    pending = p; $("ask").hidden = !p;
    if (!p) { $("text").placeholder = "Type, or / for a skill"; return; }
    show("talk"); requestAnimationFrame(() => { $("talk").scrollTop = $("talk").scrollHeight; });
    const q = p.kind === "question";
    $("askwhy").textContent = q ? "OpenWind asks" : `Allow this? ${p.why[0].toUpperCase()}${p.why.slice(1)}.`;
    $("asktext").textContent = p.text; $("askbtns").hidden = q;
    if (q) { $("text").placeholder = "Your answer"; $("text").focus(); }
    later(q ? p.text : (settings.language === "id" || settings.language === "auto" && spoken === "id") ? "Aku butuh izinmu dulu." : "I need your permission first.");
  },
  stopped(r) { hush(); line(r); },
  done(d) {
    live = trail = null; setBusy(false);
    const bad = ["FAILED", "CANCELLED", "UNVERIFIED"].includes(d.status);
    if (d.status !== "ANSWERED") {
      const e = make("p", "end" + (bad ? " bad" : "")); e.append(make("b", "", d.quick && !bad ? "Done without AI" : LABEL[d.status]), ` in ${d.seconds} s`);
      const why = d.quick && !bad ? "" : d.report?.evidence || (bad ? d.text : ""); if (why && d.status !== "UNVERIFIED") e.append(". " + why);
      if (d.status === "UNVERIFIED") e.append(". OpenWind acted but did not prove the result. Please check it.");
      add(e);
    }
    if (d.error && /log ?in|authenticat|401/i.test(d.text)) checkAccount();
    if (d.error || d.status === "CANCELLED") { sentence = ""; held = null; }
    else if (!d.actions && !d.quick) { if (worked && !read) utter(d.text); else talk("", true); }  // a plain answer to a question
    else if (!d.more) later((d.text || (id() ? "Selesai." : d.status === "COMPLETED" ? "Done." : "I am not sure it worked. Please check.")) + (id() ? " Ada lagi?" : " What's next?"));
  },
};
const empty = $("empty");
let events;
function connect() {
  events = new EventSource("/api/events");
  events.onmessage = m => { const e = JSON.parse(m.data); handlers[e.kind]?.(e.data); };
  events.onerror = () => line("OpenWind is not running");
}

// ---- input
async function send(text) {
  text = text.trim(); if (!text) return;
  $("slash").hidden = true;
  if (pending?.kind === "question") { const id = pending.id; $("text").value = ""; add(make("div", "me", text)); return quiet(act("answer", { id, value: text })); }
  if (/^(stop|berhenti|hentikan|cancel|batal)[.! ]*$/i.test(text) && busy) { $("text").value = ""; return quiet(act("stop")); }
  if (pending && /^(yes|no|ok|okay|sure|allow|deny|ya|tidak|boleh|jangan)\b.{0,20}$/i.test(text)) return hint("Use the buttons to allow or refuse");
  hush(); hint(""); heardYou();
  try { await act("send", { text, screen: settings.send_screen !== false }); $("text").value = ""; size(); } catch { /* hint already shown */ }
}
const size = () => { $("send").hidden = !$("text").value.trim(); const t = $("text"); t.style.height = "auto"; t.style.height = t.scrollHeight + 2 + "px"; };
$("form").onsubmit = e => { e.preventDefault(); send($("text").value); };
let woke = 0;
$("text").oninput = () => { heardYou(); size(); slash(); if (Date.now() - woke > 60000) { woke = Date.now(); quiet(act("ready")); } };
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
$("new").onclick = async () => { try { await act("new"); $("log").replaceChildren(empty); document.body.classList.add("fresh"); live = trail = draft = null; hint(""); } catch { /* shown */ } };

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
    $("memlist").replaceChildren(...(m.length ? m.map(k => row(k.content, k.kind, "Forget", async li => { await act("forget", { id: k.id }); li.remove(); })) : none("Nothing yet. Tell OpenWind something worth remembering.")));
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
for (const k of ["model", "whisper_model", "language", "voice"]) $(k).onchange = e => quiet(act("settings", { [k]: e.target.value }));
$("preview_ms").onchange = e => quiet(act("settings", { preview_ms: +e.target.value }));
$("theme").value = localStorage.theme || ""; $("theme").onchange = e => { localStorage.theme = e.target.value; theme(); };
document.querySelectorAll("#mode button").forEach(b => { b.onclick = () => quiet(act("settings", { mode: b.dataset.mode })); });

// ---- account
function notice(text, button, fn) {
  const n = $("notice"); n.hidden = !text; n.firstElementChild.textContent = text || "";
  n.lastElementChild.hidden = !button; n.lastElementChild.textContent = button; n.lastElementChild.onclick = fn;
}
async function checkAccount() {
  const a = await api("account");
  $("account").textContent = a.loggedIn ? `Signed in to Claude${a.plan ? `, ${a.plan} plan` : ""}.` : "Not signed in to Claude.";
  if (!a.found) notice("Claude Code is not installed. Get it from claude.com/claude-code, then restart OpenWind.", "");
  else if (!a.loggedIn) notice("Sign in to Claude Code once so OpenWind can use your plan.", "Sign in", async () => {
    await act("login"); hint("Finish in the window that opened");
    for (let i = 0; i < 40; i++) { await new Promise(r => setTimeout(r, 4000)); if ((await api("account")).loggedIn) return checkAccount(); }
  });
  else notice("");
}

// ---- speaking
let sentence = "";
let worked = false, read = false, held = null, heldTimer = 0, heardAt = Date.now();
const id = () => settings.language === "id" || (settings.language === "auto" && spoken === "id");
const heardYou = () => { heardAt = Date.now(); };
// Reads an answer aloud while the rest is still being written. While OpenWind works it says nothing:
// the first sentence waits until a second one starts, because a command may still follow it.
function talk(t, end) {
  if (worked) return;
  sentence += t;
  for (let m; (m = sentence.match(/^([\s\S]*?[.!?:])\s+(?=\S)/));) { read = true; utter(m[1]); sentence = sentence.slice(m[0].length); }
  if (end) { utter(sentence); sentence = ""; }
}
// Never interrupts: results and questions wait until the user has been silent for a while.
function later(text) { held = text; clearTimeout(heldTimer); heldCheck(); }
function heldCheck() {
  if (!held) return;
  const left = heardAt + (settings.quiet_s ?? 10) * 1000 - Date.now();
  if (left > 0 || take || holding || (busy && !pending)) { heldTimer = setTimeout(heldCheck, Math.max(200, left)); return; }
  const t = held; held = null; utter(t);
}
function utter(text) {
  text = text.trim();
  if (!settings.speak || !text) return;
  if (take || holding) { later(text); return; }  // you are talking
  const local = settings.language === "id" || (settings.language === "auto" && (spoken === "id" || /\b(yang|sudah|kamu|tidak|belum|dan|untuk|di|ini|itu|aku)\b/i.test(text)));
  const u = new SpeechSynthesisUtterance(text.replace(/[*_#`]/g, "").slice(0, 700));
  u.lang = local ? "id-ID" : "en-US";
  const v = speechSynthesis.getVoices().filter(x => x.lang.replace("_", "-").startsWith(local ? "id" : "en-US"));
  const own = v.filter(x => x.localService);
  u.voice = settings.voice === "natural" ? v.find(x => /natural/i.test(x.name)) || v[0] : own.find(x => /zira|andika/i.test(x.name)) || own[0] || v[0];
  u.voice ||= null; u.rate = 1.1;
  aloud = speechSynthesis.speaking ? [...aloud, text].slice(-6) : [text]; speechSynthesis.speak(u);
}
const hush = () => { sentence = ""; speechSynthesis.cancel(); };
speechSynthesis.getVoices();
setTimeout(() => { const u = new SpeechSynthesisUtterance("ready"); u.volume = 0; speechSynthesis.speak(u); }, 1500);  // the first words of a session start late, so spend them now

// ---- listening. Holding the button uses the native microphone in OpenWind; hands-free streams the same microphone here. No browser permission is needed.
let line_in = null, holding = false, free = false, take = null, before = [], quietFor = 0, loud = 0, guess = null, over = false, aloud = [], floor = .004, echoUntil = 0;
function listening(on) {
  $("mic").classList.toggle("on", on); wind.blow(on ? 1 : busy ? .8 : .25);
  heardYou();
  if (on) { hush(); hint("Listening, release to send"); } else { $("mic").style.setProperty("--level", 0); hint(""); line(busy ? "Working" : "Writing down what you said"); }
}
function hold(on) {
  if (on === holding) return;
  holding = on; if (on) { take = null; hush(); }
  quiet(act("mic", { on }));
}
$("mic").onpointerdown = e => { e.preventDefault(); $("mic").setPointerCapture(e.pointerId); hold(true); };
$("mic").onpointerup = $("mic").onpointercancel = () => hold(false);
$("mic").onkeydown = e => { if (e.key === " " || e.key === "Enter") { e.preventDefault(); if (!e.repeat) hold(true); } };
$("mic").onkeyup = $("mic").onblur = () => hold(false);

async function openMic() {
  if (line_in) return;
  if (!voiceOK) throw new Error("Voice needs: pip install faster-whisper");
  const me = line_in = new AbortController();
  let r;
  try { r = await fetch("/api/audio", { signal: me.signal }); if (!r.ok) throw new Error((await r.json()).error); }
  catch (e) { if (line_in === me) line_in = null; throw e; }
  quiet(act("warm"));
  pump(r.body.getReader(), me);
}
async function pump(reader, me) {
  let bytes = new Uint8Array(0);
  try {
    for (;;) {
      const { value, done } = await reader.read(); if (done) break;
      const all = new Uint8Array(bytes.length + value.length); all.set(bytes); all.set(value, bytes.length);
      let at = 0;
      for (; at + 1024 <= all.length; at += 1024) block(Float32Array.from(new Int16Array(all.slice(at, at + 1024).buffer), x => x / 32768));
      bytes = all.slice(at);
    }
  } catch { /* switched off */ }
  if (line_in === me) { closeMic(); free = $("free").checked = false; hint("The microphone stopped"); }
}
function closeMic() { const l = line_in; line_in = null; l?.abort(); take = guess = null; before = []; loud = quietFor = 0; }
function block(b) {
  if (!free || holding) return;
  if (speechSynthesis.speaking) echoUntil = Date.now() + 500;
  const talking = Date.now() < echoUntil;
  const level = Math.sqrt(b.reduce((s, x) => s + x * x, 0) / b.length);
  const voice = level > Math.max(.006, floor * 3.5);
  if (voice) { wind.level(level); if (!talking && (take || loud >= 3)) heardYou(); }
  if (!take) {
    if (!voice) floor = floor * .97 + level * .03;
    before = [...before, b].slice(-12); loud = voice ? loud + 1 : 0;
    if (loud >= 5) { if (!talking) hush(); over = talking; take = [...before]; quietFor = 0; guess = null; hint("Listening"); }
  } else {
    over ||= talking; take.push(b); quietFor = voice ? 0 : quietFor + 1;
    if (voice) guess = null;  // still talking, so an early transcript is out of date
    else if (quietFor === 5) { const g = guess = { blocks: [...take] }; write(g).then(() => { if (guess === g) settle(); }); }
    settle();
  }
}
// Writing starts 0.16 s into a pause, not after it. A plain command runs as soon as it is read;
// anything else waits until the pause is long enough to be the end, longer if the sentence sounds unfinished.
const OPEN_END = /(?:\b(?:and|or|then|but|so|to|the|a|an|of|in|on|for|with|my|um|uh|dan|atau|lalu|terus|tapi|untuk|yang|di|ke|dengan)|,|\.\.\.|\u2026)[.\s]*$/i;
async function write(g) {
  const n = g.blocks.length * 512; if (n < 6000) { g.text = ""; return; }
  const pcm = new Int16Array(n); g.blocks.forEach((b, i) => b.forEach((x, j) => { pcm[i * 512 + j] = Math.max(-1, Math.min(1, x)) * 32767; }));
  try {
    const r = await fetch("/api/stt", { method: "POST", body: pcm.buffer }), d = await r.json();
    if (!r.ok) throw new Error(d.error);
    Object.assign(g, d);
  } catch (e) { g.text = ""; g.error = e.message; }
}
const words = t => t.toLowerCase().match(/[\p{L}\p{N}]+/gu) || [];
function isEcho(text) {  // the speakers play our own voice into the microphone: most of its words were just read aloud
  const said = new Set(aloud.flatMap(words)), w = words(text);
  return !w.length || w.filter(x => said.has(x)).length / w.length > .5;
}
function settle() {
  const g = guess; if (!take) return;
  if (take.length > 900 && !g) { const f = guess = { blocks: [...take] }; write(f).then(() => { if (guess === f) { quietFor = 99; settle(); } }); return; }
  if (!g || g.text == null) return;
  if (!(g.instant || quietFor >= (OPEN_END.test(g.text) ? 40 : 14))) return;
  const echo = over && isEcho(g.text);
  take = guess = null; before = []; loud = 0;
  if (echo) return hint(free ? "Just talk" : "");
  if (g.text) { spoken = g.language; hint(""); send(g.text); } else hint(g.error || "I did not catch that");
}
$("free").onchange = async e => {
  free = e.target.checked;
  try { if (free) { await openMic(); hint("Just talk"); } else { closeMic(); hint(""); } }
  catch (x) { free = e.target.checked = false; hint(x.message); }
};

connect();
checkAccount().catch(e => hint(e.message));
$("quiet_s").onchange = e => quiet(act("settings", { quiet_s: Number(e.target.value) }));
