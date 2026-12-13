"use strict";
const $ = s => document.querySelector(s);
const S = {pid: null, n: 0, since: 0, projects: [], settings: {}, slots: [], presets: [], accounts: [], knowledge: [], lan: false, running: false, meta: null};
const esc = t => String(t).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
const api = async (url, method = "GET", body) => {
  const r = await fetch(url, {method, headers: {"Content-Type": "application/json"}, body: body === undefined ? undefined : JSON.stringify(body)});
  if (!r.ok) throw new Error(url + " -> " + r.status);
  return r.json();
};
const STAT = {idle: "Idle", running: "Working...", waiting_limit: "Waiting for limit reset (auto-run)", paused_limit: "Out of free messages", paused_steps: "Step limit reached", error: "Error (see log)", stopped: "Stopped"};

function md(t) { // tiny markdown: fences, inline code, bold
  return t.split(/```/).map((part, i) => i % 2 ? "<pre>" + esc(part.replace(/^\w*\n/, "")) + "</pre>"
    : esc(part).replace(/`([^`\n]+)`/g, "<code>$1</code>").replace(/\*\*([^*\n]+)\*\*/g, "<b>$1</b>").replace(/\n/g, "<br>")).join("");
}
function fmt(t) { // render <action> blocks as collapsible cards
  const re = /<action\s+([^>]*?)>([\s\S]*?)<\/action>/g; let out = "", last = 0, m;
  const ICON = {write_file: "&#128221;", append_file: "&#10133;", read_file: "&#128214;", list_dir: "&#128193;", run_command: "&#9654;&#65039;", delete_file: "&#128465;", note: "&#128204;"};
  while ((m = re.exec(t))) {
    out += md(t.slice(last, m.index)); last = re.lastIndex;
    const a = Object.fromEntries([...m[1].matchAll(/(\w+)="([^"]*)"/g)].map(x => [x[1], x[2]]));
    const lab = a.path || (a.type === "run_command" ? m[2].trim().slice(0, 70) : "");
    out += `<details class="act"><summary>${ICON[a.type] || "&#9881;"} <b>${esc(a.type || "?")}</b> ${esc(lab)} <span class="dim">(${m[2].length} chars)</span></summary><pre>${esc(m[2])}</pre></details>`;
  }
  return out + md(t.slice(last));
}
function msgEl(m) {
  const d = document.createElement("div");
  if (m.kind === "system") { d.className = "m system"; d.innerHTML = esc(m.content); }
  else if (m.kind === "tool") { d.className = "m tool"; d.innerHTML = `<details><summary>&#128295; Tool results <span class="dim">${new Date(m.ts * 1e3).toLocaleTimeString()}</span></summary><pre>${esc(m.content)}</pre></details>`; }
  else if (m.role === "user") { d.className = "m user"; d.innerHTML = md(m.content); }
  else { d.className = "m assistant"; d.innerHTML = `<div class="who">&#129302; ${esc(m.slot || "")} <span class="dim">${new Date(m.ts * 1e3).toLocaleTimeString()}</span></div>` + fmt(m.content); }
  return d;
}
function renderProjects() {
  const q = $("#search").value.toLowerCase(), box = $("#plist"); box.innerHTML = "";
  S.projects.filter(p => p.name.toLowerCase().includes(q)).forEach(p => {
    const d = document.createElement("div"); d.className = "proj" + (p.id === S.pid ? " sel" : ""); d.title = p.path + "\n" + (p.description || "");
    d.innerHTML = `<div class="n"><span class="dot ${p.status}"></span>${esc(p.name)}</div><div class="s">${STAT[p.status] || p.status} &middot; ${p.count} msgs</div>`;
    d.onclick = () => openProject(p.id); box.appendChild(d);
  });
}
function renderAccounts() {
  $("#accounts").innerHTML = S.accounts.map(a => {
    const t = a.state === "cooling" ? ` ${Math.floor(a.wait / 60)}m${a.wait % 60}s` : "";
    return `<span class="chip ${a.state}${a.active ? " active" : ""}" title="${esc(a.reason || a.state)}">${a.state === "ready" ? "&#128994;" : a.state === "cooling" ? "&#9203;" : "&#9899;"} ${esc(a.label)}${t}</span>`;
  }).join("") || '<span class="chip off" title="Open Settings > Accounts">No accounts yet</span>';
}
function renderStatus() {
  const m = S.meta; if (!m) { $("#statusbar").textContent = ""; return; }
  let t = STAT[m.status] || m.status;
  if (m.status === "waiting_limit" && m.wait_until) { const s = Math.max(0, Math.round(m.wait_until - Date.now() / 1e3)); t += ` - about ${Math.floor(s / 60)}m ${s % 60}s left`; }
  $("#statusbar").innerHTML = `<span class="dot ${m.status}"></span>${t} &middot; <span class="dim">${esc(m.path)}</span>`;
  $("#auto").checked = m.auto_run === null ? !!S.settings.auto_run : !!m.auto_run;
  $("#btnStop").style.display = S.running ? "" : "none";
}
async function openProject(pid) {
  S.pid = pid; S.n = 0; $("#chat").innerHTML = ""; S.meta = null; renderProjects(); $("#side").classList.remove("open");
  await poll(true);
}
function addLogs(list) {
  const el = $("#log"), stick = el.scrollTop + el.clientHeight >= el.scrollHeight - 30;
  list.forEach(e => {
    S.since = Math.max(S.since, e.id);
    const key = /SWITCH|LIMIT|REQUEST|REPLY|RUN \[|ACTION|NOTICE|START|END/.test(e.msg) && e.lvl !== "DEBUG";
    const s = document.createElement("div"); s.className = "l-" + e.lvl + (key ? " l-key" : "");
    s.textContent = `${e.t} ${e.lvl.padEnd(7)} ${e.src}: ${e.msg}`; el.appendChild(s);
  });
  while (el.childElementCount > 1500) el.firstChild.remove();
  if (stick) el.scrollTop = el.scrollHeight;
}
let polling = false;
async function poll(first) {
  if (polling) return; polling = true;
  try {
    const d = await api(`/api/poll?pid=${S.pid || ""}&n=${S.n}&since=${S.since}`);
    S.projects = d.projects; S.accounts = d.accounts; renderProjects(); renderAccounts(); addLogs(d.logs);
    if (d.project) {
      S.meta = d.project.meta; S.running = d.project.running; $("#title").textContent = S.meta.name;
      const chat = $("#chat"), stick = chat.scrollTop + chat.clientHeight >= chat.scrollHeight - 80 || first;
      d.project.messages.forEach(m => chat.appendChild(msgEl(m))); S.n = d.project.total;
      if (!S.n && !chat.children.length) chat.innerHTML = '<div class="empty"><img class="big-logo" src="/static/logo.svg" alt=""><h2>New project</h2><p>Describe the tool you want. Folder: ' + esc(S.meta.path) + '</p></div>';
      if (S.n && chat.querySelector(".empty")) chat.querySelector(".empty").remove();
      if (stick) chat.scrollTop = chat.scrollHeight;
      renderStatus();
    }
  } catch (e) { console.error(e); } finally { polling = false; }
}
async function send() {
  const t = $("#msg").value.trim(); if (!S.pid) { newProject(); return; }
  if (!t) return; $("#msg").value = "";
  await api(`/api/projects/${S.pid}/send`, "POST", {text: t}); poll();
}
function modal(html) { $("#card").innerHTML = html; $("#modal").classList.remove("hidden"); }
function closeModal() { $("#modal").classList.add("hidden"); }
function newProject() {
  modal(`<h3>&#10133; New project</h3>
  <div class="f"><label>Name</label><input id="np_name" placeholder="e.g. My Tool"></div>
  <div class="f"><label>Short description</label><input id="np_desc" placeholder="one line (optional)"></div>
  <div class="f"><label title="Leave empty to create it inside your tools folder. Fill it to continue a tool you already have (paste its folder path)">Existing folder (optional)</label><input id="np_path" placeholder="${esc(S.settings.tools_root)}\\...  (empty = new folder in tools root)"></div>
  <div style="display:flex;gap:8px;justify-content:flex-end"><button class="btn ghost" onclick="closeModal()">Cancel</button><button class="btn grad" id="np_ok">Create</button></div>`);
  $("#np_name").focus();
  const go = async () => { const name = $("#np_name").value.trim(); if (!name) return;
    const p = await api("/api/projects", "POST", {name, description: $("#np_desc").value, path: $("#np_path").value}); closeModal(); await poll(); openProject(p.id); $("#msg").focus(); };
  $("#np_ok").onclick = go; $("#card").onkeydown = e => { if (e.key === "Enter") go(); };
}
// ---------- settings
let tab = "general";
function settingsModal(t) {
  tab = t || tab; const s = S.settings;
  const tabs = ["general", "accounts", "network"].map(x => `<span class="tab ${tab === x ? "on" : ""}" onclick="settingsModal('${x}')">${{general: "&#9881;&#65039; General", accounts: "&#128273; Accounts", network: "&#127760; Network"}[x]}</span>`).join("");
  let body = "";
  if (tab === "general") body = `
   ${[["tools_root", "Tools folder (new projects go here)"], ["apps_root", "Apps folder"], ["cache_root", "Cache/temp folder (keeps C: empty)"], ["browser_path", "Browser exe (optional, e.g. a portable browser)"], ["max_steps", "Max steps per run"], ["cmd_timeout", "Command timeout (sec)"], ["context_chars", "Max characters sent per request"]].map(([k, l]) => `<div class="f"><label>${l}</label><input data-k="${k}" value="${esc(s[k])}"></div>`).join("")}
   <div class="f"><label>Command shell</label><select data-k="shell"><option ${s.shell === "cmd" ? "selected" : ""}>cmd</option><option ${s.shell === "powershell" ? "selected" : ""}>powershell</option></select></div>
   <div class="f"><label>Default auto-run</label><input type="checkbox" data-k="auto_run" ${s.auto_run ? "checked" : ""}></div>
   <div class="f"><label>Show log panel</label><input type="checkbox" data-k="show_log" ${s.show_log ? "checked" : ""}></div>
   <button class="btn grad" onclick="saveGeneral()">Save</button>`;
  if (tab === "accounts") body = `<p class="dim">One entry per provider account / model, used in the order shown. When one hits its limit the next takes over. Use only keys and accounts you are entitled to, and respect each provider's terms.</p>
   <div class="keyrow"><b>&#128273; Add account:</b><select id="preset" onchange="presetChanged()">${S.presets.map((p, i) => `<option value="${i}">${esc(p.label)}</option>`).join("")}</select>
   <button class="btn ghost" onclick="openKeyPage()" title="Opens the provider's page where you sign in with your account and create an API key. Then paste the key below.">&#127760; Sign in &amp; get key</button>
   <button class="btn ghost" onclick="addSlot()">&#10133; Add</button></div>
   <div id="slots"></div>
   <div style="display:flex;gap:8px;flex-wrap:wrap"><button class="btn grad" onclick="saveSlots()">&#128190; Save accounts</button><button class="btn ghost" onclick="api('/api/cooldown/clear','POST',{}).then(poll)" title="Forget all cooldowns and try every account again">&#9851;&#65039; Clear all cooldowns</button></div>`;
  if (tab === "network") { const url = `http://${location.hostname}:${location.port}/`; body = `<p>${S.lan ? "LAN mode is <b>ON</b>: open this on your phone (same Wi-Fi) using the address printed in the console window (it includes your private key)." : "Running <b>locally only</b> on this computer."}</p>
   <div class="f"><label>Startup choice</label><select data-k="net_mode"><option value="" ${!s.net_mode ? "selected" : ""}>Ask me each time</option><option value="local" ${s.net_mode === "local" ? "selected" : ""}>This computer only</option><option value="lan" ${s.net_mode === "lan" ? "selected" : ""}>Localhost port for other devices</option></select></div>
   <div class="f"><label>Remember my choice</label><input type="checkbox" data-k="remember_choice" ${s.remember_choice ? "checked" : ""}></div>
   <div class="f"><label>Port</label><input data-k="port" value="${esc(s.port)}"></div><button class="btn grad" onclick="saveGeneral()">Save (applies next start)</button>`; }
  modal(`<div style="display:flex;justify-content:space-between"><h3><img src="/static/logo.svg" style="width:22px;vertical-align:-4px;border-radius:6px"> Settings</h3><button class="icon" onclick="closeModal()" title="Close (Esc)">&#10006;</button></div><div class="tabs">${tabs}</div>${body}`);
  if (tab === "accounts") drawSlots();
}
async function saveGeneral() {
  const patch = {}; document.querySelectorAll("#card [data-k]").forEach(e => patch[e.dataset.k] = e.type === "checkbox" ? e.checked : e.value);
  S.settings = await api("/api/settings", "POST", patch); applySettings(); closeModal();
}
function applySettings() { $("#logwrap").classList.toggle("hidden", !S.settings.show_log); }
function drawSlots() {
  $("#slots").innerHTML = S.slots.map((s, i) => `<div class="slot" data-i="${i}">
   <input data-f="label" value="${esc(s.label)}" placeholder="Label" title="Name shown at the top" oninput="this.dataset.edited=1">
   <select data-f="kind"><option value="gemini" ${s.kind === "gemini" ? "selected" : ""}>Gemini</option><option value="openai" ${s.kind === "openai" ? "selected" : ""}>OpenAI-compatible</option></select>
   <input data-f="model" value="${esc(s.model)}" placeholder="model id (use List models)" title="Exact model id. Click 'List models' to choose from what your key can use.">
   <input data-f="base_url" value="${esc(s.base_url)}" placeholder="base url">
   <input data-f="api_key" type="password" value="${esc(s.api_key)}" placeholder="API key" title="Right-click to paste. Stored only on this PC in data/providers.json">
   <div class="ctl"><label><input type="checkbox" data-f="enabled" ${s.enabled !== false ? "checked" : ""}> enabled</label>
   <button class="btn grad sm" onclick="listModels(${i})" title="Ask the provider which models your key can use, then pick one">&#128203; List models</button>
   <button class="btn ghost sm" onclick="mv(${i},-1)" title="Higher priority">&#9650;</button><button class="btn ghost sm" onclick="mv(${i},1)" title="Lower priority">&#9660;</button>
   <button class="btn ghost sm" onclick="testSlot(${i})" title="Send a tiny test message">&#129514; Test</button>
   <button class="btn ghost sm" onclick="clearCd('${s.id || ""}')" title="Forget this account's cooldown">&#9851;&#65039; Reset</button>
   <button class="btn red sm" onclick="delSlot(${i})" title="Remove this account">&#128465;&#65039;</button><span class="dim" id="t${i}"></span></div>
   <div class="mlist" id="ml${i}"></div></div>`).join("");
}
function readSlots() {
  return [...document.querySelectorAll(".slot")].map(el => { const o = {...S.slots[+el.dataset.i]}; el.querySelectorAll("[data-f]").forEach(f => o[f.dataset.f] = f.type === "checkbox" ? f.checked : f.value); return o; });
}
function addSlot() { S.slots = readSlots(); const p = S.presets[+$("#preset").value]; S.slots.push({id: "", enabled: true, api_key: "", ...p}); drawSlots(); const last = document.querySelector(".slot:last-child [data-f=api_key]"); if (last && !p.api_key) last.focus(); }
function presetChanged() {}
function openKeyPage() { const p = S.presets[+$("#preset").value]; if (p.key_url) window.open(p.key_url, "_blank"); else alert("This provider has no sign-in page: just fill in the address and key."); }
async function listModels(i) {
  S.slots = readSlots(); const s = S.slots[i], box = $("#ml" + i); box.innerHTML = '<span class="dim">Asking the provider for models...</span>';
  let r; try { r = await api("/api/models", "POST", {id: s.id, label: s.label, kind: s.kind, base_url: s.base_url, api_key: s.api_key}); } catch (e) { r = {ok: false, error: String(e)}; }
  if (!r.ok) { box.innerHTML = `<span class="bad">${esc(r.error)}</span>`; return; }
  box.dataset.models = JSON.stringify(r.models);
  box.innerHTML = `<span class="okc">${r.models.length} models available. Click one to choose it:</span><input placeholder="filter, e.g. flash" oninput="filterModels(${i},this.value)"><select size="8" id="ms${i}" onchange="pickModel(${i},this.value)"></select>`;
  filterModels(i, "");
}
function filterModels(i, q) {
  const list = JSON.parse($("#ml" + i).dataset.models || "[]"), sel = $("#ms" + i); q = q.toLowerCase();
  sel.innerHTML = list.filter(m => (m.id + " " + m.name).toLowerCase().includes(q)).map(m => `<option value="${esc(m.id)}">${esc(m.id)}${m.name ? "  -  " + esc(m.name) : ""}</option>`).join("");
}
function pickModel(i, id) {
  const row = document.querySelector(`.slot[data-i="${i}"]`); row.querySelector("[data-f=model]").value = id;
  const lab = row.querySelector("[data-f=label]"); if (!lab.dataset.edited) lab.value = id;
  $("#t" + i).textContent = "Chosen: " + id + "  (press Save accounts)";
}
function mv(i, d) { S.slots = readSlots(); const j = i + d; if (j < 0 || j >= S.slots.length) return; [S.slots[i], S.slots[j]] = [S.slots[j], S.slots[i]]; drawSlots(); }
function delSlot(i) { S.slots = readSlots(); S.slots.splice(i, 1); drawSlots(); }
async function saveSlots() { const r = await api("/api/slots", "POST", {slots: readSlots()}); S.slots = r.slots; drawSlots(); poll(); }
async function testSlot(i) { await saveSlots(); const s = S.slots[i]; $("#t" + i).textContent = "testing..."; const r = await api(`/api/slots/${s.id}/test`, "POST", {}); $("#t" + i).textContent = r.ok ? "OK: " + r.reply : "FAILED: " + r.error; }
async function clearCd(id) { await api("/api/cooldown/clear", "POST", {id}); poll(); }
async function knowledgeModal(name) {
  const b = await api("/api/bootstrap"); S.knowledge = b.knowledge; name = name || S.knowledge[0] || "requirements.md";
  const k = await api("/api/knowledge/" + name);
  modal(`<div style="display:flex;justify-content:space-between"><h3>&#128218; Requirements & preferences</h3><button class="icon" onclick="closeModal()">&#10006;</button></div>
  <p class="dim">Every project reads these files before working: your rules, preferences, other tools' structures. Edit freely.</p>
  <div style="display:flex;gap:8px;margin-bottom:8px"><select id="kf" onchange="knowledgeModal(this.value)">${S.knowledge.map(n => `<option ${n === name ? "selected" : ""}>${esc(n)}</option>`).join("")}</select><button class="btn ghost" onclick="newKnow()">&#10133; New file</button></div>
  <textarea id="kt" rows="18" style="font-family:Consolas,monospace">${esc(k.text)}</textarea><br><br><button class="btn grad" onclick="saveKnow('${name}')">Save</button> <span id="ks" class="dim"></span>`);
}
async function saveKnow(n) { await api("/api/knowledge/" + n, "PUT", {text: $("#kt").value}); $("#ks").textContent = "Saved " + new Date().toLocaleTimeString(); }
function newKnow() { const n = prompt("File name (e.g. preferences, my_tools_structure):"); if (n) api("/api/knowledge/" + n, "PUT", {text: "# " + n + "\n"}).then(r => knowledgeModal(r.name)); }
// ---------- wiring
$("#btnNew").onclick = newProject; $("#btnSet").onclick = () => settingsModal(); $("#btnKnow").onclick = () => knowledgeModal();
$("#btnSend").onclick = send; $("#btnMenu").onclick = () => $("#side").classList.toggle("open");
$("#btnStop").onclick = () => S.pid && api(`/api/projects/${S.pid}/stop`, "POST", {});
$("#btnResume").onclick = () => S.pid && api(`/api/projects/${S.pid}/resume`, "POST", {}).then(poll);
$("#btnFolder").onclick = () => S.pid && api(`/api/projects/${S.pid}/open`, "POST", {}).then(r => { if (location.hostname !== "localhost" && location.hostname !== "127.0.0.1") alert(r.path); });
$("#btnFiles").onclick = async () => { if (!S.pid) return; const r = await api(`/api/projects/${S.pid}/files`); modal(`<div style="display:flex;justify-content:space-between"><h3>&#128196; Files</h3><button class="icon" onclick="closeModal()">&#10006;</button></div><pre>${esc(r.tree)}</pre>`); };
$("#btnDel").onclick = async () => { if (S.pid && confirm("Remove this project from AgentHub? Files on disk stay.")) { await api(`/api/projects/${S.pid}`, "DELETE"); S.pid = null; S.meta = null; $("#chat").innerHTML = ""; $("#title").textContent = "Pick or create a project"; poll(); } };
$("#btnLog").onclick = async () => { S.settings = await api("/api/settings", "POST", {show_log: !S.settings.show_log}); applySettings(); };
$("#auto").onchange = e => S.pid && api(`/api/projects/${S.pid}`, "PATCH", {auto_run: e.target.checked});
$("#search").oninput = renderProjects;
$("#msg").addEventListener("keydown", e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } });
document.addEventListener("keydown", e => {
  if (e.key === "Escape") { if (!$("#modal").classList.contains("hidden")) closeModal(); else if (S.running) $("#btnStop").click(); }
  else if (e.ctrlKey && e.key.toLowerCase() === "n") { e.preventDefault(); newProject(); }
  else if (e.ctrlKey && e.key.toLowerCase() === "k") { e.preventDefault(); $("#search").focus(); }
  else if (e.ctrlKey && e.key.toLowerCase() === "l") { e.preventDefault(); $("#btnLog").click(); }
  else if (e.ctrlKey && e.key === ",") { e.preventDefault(); settingsModal(); }
  else if (e.altKey && (e.key === "ArrowUp" || e.key === "ArrowDown")) { const i = S.projects.findIndex(p => p.id === S.pid), j = i + (e.key === "ArrowDown" ? 1 : -1); if (S.projects[j]) openProject(S.projects[j].id); }
});
$("#modal").addEventListener("mousedown", e => { if (e.target.id === "modal") closeModal(); });
// drag & drop files into the active project
let dc = 0;
addEventListener("dragenter", e => { e.preventDefault(); dc++; $("#drop").classList.add("on"); });
addEventListener("dragleave", () => { if (--dc <= 0) { dc = 0; $("#drop").classList.remove("on"); } });
addEventListener("dragover", e => e.preventDefault());
addEventListener("drop", async e => {
  e.preventDefault(); dc = 0; $("#drop").classList.remove("on"); if (!S.pid) { alert("Open a project first."); return; }
  const fd = new FormData(); [...e.dataTransfer.files].forEach(f => fd.append("files", f));
  await fetch(`/api/projects/${S.pid}/upload`, {method: "POST", body: fd}); poll();
});
(async () => {
  const b = await api("/api/bootstrap"); S.settings = b.settings; S.slots = b.slots; S.presets = b.presets; S.lan = b.lan; document.title = "AgentHub v" + b.version; $("#ver").textContent = "v" + b.version; applySettings();
  if (!b.slots.length) setTimeout(() => settingsModal("accounts"), 400);
  if (b.projects.length) S.pid = b.projects[0].id;
  await poll(true); setInterval(poll, 1500); setInterval(renderStatus, 1000);
})();
