// The Settings page: which Ollama model each agent uses. Everything from the server is added as TEXT, never as HTML.
"use strict";

let state = null;
let listed = null;                      // the model list, asked once
const OTHER = "\u0000other";

// like call() in common.js, but keeps the server's reason when it refuses.
// csrfToken and accessStatus() come from common.js: the login made on the Lawyer page also counts here.
async function send(url, body, again) {
  const headers = { "Content-Type": "application/json", "X-Nyaya": "1" };
  if (csrfToken) headers["X-CSRF-Token"] = csrfToken;
  const response = await fetch(url, { method: "POST", headers, body: JSON.stringify(body) });
  const data = await response.json().catch(() => ({}));
  if (response.status === 401 || response.status === 403) {
    // maybe the login happened in another tab after this page was opened: ask once, then try once more
    const access = again ? null : await accessStatus().catch(() => null);
    if (access && access.logged_in) return send(url, body, true);
    const adminOnly = response.status === 403 && csrfToken;
    throw new Error(adminOnly ? "Log in on the Lawyer page first, with the settings (admin) password"
                              : "Log in on the Lawyer page first");
  }
  if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : `request failed (${response.status})`);
  return data;
}

function modelList() {
  if (!listed) listed = send("/api/settings/models", {})
    .catch(error => ({ models: [], known: [], error: error.message }));
  return listed;
}

function option(value, text) {
  const node = el("option", "", text);
  node.value = value;
  return node;
}

function group(label, names) {
  const node = el("optgroup");
  node.label = label;
  node.append(...names.map(name => option(name, name)));
  return node;
}

function modelOptions(result, wanted) {
  const groups = [["Downloaded on this computer", result.models], ["Not downloaded yet", result.known]]
    .filter(([, names]) => names.length);
  const nodes = groups.map(([label, names]) => group(label, names));
  const all = groups.flatMap(([, names]) => names);
  if (wanted && !all.includes(wanted)) nodes.unshift(group("Chosen now", [wanted]));
  if (!wanted) nodes.unshift(option("", "choose a model…"));
  return [...nodes, option(OTHER, "Other… (type a name)")];
}

// model dropdown (+ a box to type a model name when it is not listed)
function picker(label, startModel) {
  const model = el("select"), typed = el("input");
  model.setAttribute("aria-label", `${label}: model`);
  typed.setAttribute("aria-label", `${label}: model name`);
  typed.placeholder = "type the Ollama model name";
  typed.spellcheck = false;
  typed.hidden = true;
  const hint = el("p", "note");
  hint.hidden = true;
  let onChange = () => {}, listing = null;
  const value = () => (model.value === OTHER ? typed.value.trim() : model.value);
  // a model has to be downloaded before an agent can use it
  const missing = () => listing && listing.models.length && listing.known.includes(model.value);

  model.replaceChildren(option("", "loading…"));
  modelList().then(result => {
    const first = startModel || state.default_model;
    model.replaceChildren(...modelOptions(result, first));
    model.value = first || "";
    listing = result;
    hint.textContent = result.error ? `Could not ask Ollama for its models: ${result.error}. Showing the built-in list.` : "";
    hint.hidden = !result.error;
    onChange();
  });
  model.onchange = () => { typed.hidden = model.value !== OTHER; onChange(); };
  typed.oninput = () => onChange();
  return { model, typed, hint, value, missing, changed: fn => { onChange = fn; } };
}

// a row with Test and Save buttons for one agent, or for all of them
function row(agentId, label, chosenModel, saveText) {
  const pick = picker(label, chosenModel);
  const test = el("button", "ghost", "Test"), save = el("button", "pill-btn", saveText);
  const result = el("p", "fine result");
  const refresh = () => {
    const download = pick.missing();
    const ready = Boolean(pick.value()) && !download;
    test.disabled = !ready;
    save.disabled = !ready || (agentId !== "all" && pick.value() === chosenModel);
    result.className = "fine result";
    result.textContent = download ? `Not downloaded yet. Run  ollama pull ${pick.value()}  in a terminal, then reload this page.` : "";
  };
  pick.changed(refresh);
  refresh();
  test.onclick = async () => {
    test.disabled = true;
    result.className = "fine result";
    result.textContent = "Testing with a fixed question…";
    let reply;
    try { reply = await send("/api/settings/test", { model: pick.value() }); }
    catch (error) { reply = { ok: false, message: error.message }; }
    result.className = `fine result ${reply.ok ? "good" : "bad"}`;
    result.textContent = reply.ok ? `Works: ${reply.message}.` : `Does not work: ${reply.message}.`;
    test.disabled = false;
  };
  save.onclick = async () => {
    save.disabled = true;
    try {
      state = await send("/api/settings/agent", { agent: agentId, model: pick.value() });
      draw();
      announce(agentId === "all" ? "Saved for every agent." : `Saved for ${label}.`);
    } catch (error) {
      result.className = "fine result bad";
      result.textContent = error.message;
    }
  };
  return [pick.model, pick.typed, test, save, pick.hint, result];
}

function announce(text) {
  const note = el("p", "toast", text);
  note.setAttribute("role", "status");
  document.body.append(note);
  setTimeout(() => note.remove(), 2600);
}

function drawAgents() {
  document.getElementById("agents").replaceChildren(...state.agents.map(agent => {
    const box = el("div", "box agent");
    box.dataset.agent = agent.id;
    const head = el("div", "agent-head");
    head.append(el("b", "", agent.name), el("span", "pill ok", "Runs on this computer"));
    const line = el("div", "agent-row");
    line.append(...row(agent.id, agent.name, agent.model, "Save"));
    box.append(head, el("p", "fine", agent.does), line);
    return box;
  }));
}

function draw() {
  drawAgents();
  const everyone = document.getElementById("everyone");
  const reset = el("button", "ghost", `Back to ${state.default_model}`);
  reset.onclick = async () => {
    try {
      state = await send("/api/settings/agent", { agent: "all", model: state.default_model });
      draw();
      announce(`Every agent now uses ${state.default_model}.`);
    } catch (error) { announce(error.message); }
  };
  everyone.replaceChildren(...row("all", "every agent", state.agents[0].model, "Apply to all"), reset);
}

accessStatus().then(access => {
  if (access.logged_in && access.roles.includes("admin")) {
    document.getElementById("login-note").textContent = "You are logged in. Changes are saved to this computer.";
  }
}).catch(() => {});
fetch("/api/settings").then(response => response.json()).then(data => { state = data; draw(); })
  .catch(() => announce("Could not load the settings. Is webapp.py running?"));
