// The agents as a 3D room. Real runs arrive from /api/activity; "Play a sample" is clearly marked.
// All text is added with textContent, never as HTML.
// Without a lawyer's login the server hides what people typed: questions arrive as "(a question)",
// answers as "(an answer)"; who spoke to whom, and when, is the same, so the room moves as before.
import * as THREE from "./three.module.min.js";

const $ = id => document.getElementById(id);
const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
const COLORS = {                  // deep enough to read as text on white
  user: 0x0071e3, jallad: 0x85601b, legal_researcher: 0x1d7f55, case_researcher: 0x0f7882, legal_analysis: 0x9a5b00,
  opposing_counsel: 0xc4373c, citation_checker: 0x4b7414, compliance: 0xbd4f0c, explainer: 0x4355c9,
  answer_writer: 0xa8318a, lawyer: 0x7d6200,
};
// places around Jallad, in the order the work usually flows (degrees; 90 is nearest the camera)
const ANGLES = {
  user: 90, legal_researcher: 126, case_researcher: 162, legal_analysis: 198, opposing_counsel: 234,
  citation_checker: 270, compliance: 306, explainer: 342, answer_writer: 18, lawyer: 54,
};
const css = id => "#" + COLORS[id].toString(16).padStart(6, "0");

// ------------------------------------------------------------------ the room

const canvas = $("scene");
let renderer;
try {
  renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
} catch (error) {
  $("state").textContent = "This browser cannot draw 3D. The conversation is still listed on the right.";
}
const scene = new THREE.Scene();
scene.fog = new THREE.Fog(0xf7f2e9, 26, 52);
const camera = new THREE.PerspectiveCamera(42, 1, 0.1, 100);
scene.add(new THREE.HemisphereLight(0xfff6e6, 0xbfae92, 2.1));
const sun = new THREE.DirectionalLight(0xffedcc, 1.2);
sun.position.set(6, 12, 8);
scene.add(sun);
const floor = new THREE.Mesh(new THREE.CircleGeometry(11.5, 72),
  new THREE.MeshStandardMaterial({ color: 0xd9bd94, roughness: 0.85 }));
floor.rotation.x = -Math.PI / 2;
scene.add(floor);
const grid = new THREE.PolarGridHelper(11.4, 20, 5, 72, 0xb7955f, 0xc9ab7d);
grid.position.y = 0.01;
scene.add(grid);

const solid = (color, extra) => new THREE.MeshStandardMaterial({ color, roughness: 0.45, metalness: 0.05, ...extra });
const glow = (color, opacity = 1) => new THREE.MeshBasicMaterial({ color, transparent: opacity < 1, opacity });

function piece(geometry, material, x = 0, y = 0, z = 0, parent) {
  const mesh = new THREE.Mesh(geometry, material);
  mesh.position.set(x, y, z);
  parent.add(mesh);
  return mesh;
}

function label(name, engine, color) {
  const board = document.createElement("canvas");
  board.width = 512;
  board.height = 128;
  const pen = board.getContext("2d");
  pen.textAlign = "center";
  pen.font = "600 46px Segoe UI, sans-serif";
  pen.fillStyle = color;
  pen.fillText(name, 256, 52);
  pen.font = "30px Segoe UI, sans-serif";
  pen.fillStyle = "#3b2416";
  pen.fillText(engine, 256, 98, 500);
  const texture = new THREE.CanvasTexture(board);
  texture.colorSpace = THREE.SRGBColorSpace;
  const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map: texture, transparent: true, depthWrite: false }));
  sprite.scale.set(3.1, 0.78, 1);
  return sprite;
}

// a small robot for each agent, a plain figure for the two humans
function figure(id) {
  const color = COLORS[id], human = id === "user" || id === "lawyer";
  const body = new THREE.Group();
  const skin = solid(color), dark = solid(0x3b2416), shell = solid(0xffffff);
  piece(new THREE.CapsuleGeometry(0.42, 0.55, 6, 16), skin, 0, 0.98, 0, body);
  const head = piece(new THREE.SphereGeometry(0.34, 28, 20), human ? solid(0xf0c9a4, { metalness: 0 }) : shell, 0, 1.86, 0, body);
  if (!human) {
    for (const side of [-0.12, 0.12]) piece(new THREE.SphereGeometry(0.065, 12, 10), glow(color), side, 0.02, 0.305, head);
    piece(new THREE.CylinderGeometry(0.018, 0.018, 0.24), dark, 0, 0.43, 0, head);
    piece(new THREE.SphereGeometry(0.065, 12, 10), glow(color), 0, 0.57, 0, head);
  } else {
    for (const side of [-0.11, 0.11]) piece(new THREE.SphereGeometry(0.04, 10, 8), glow(0x24222d), side, 0.03, 0.31, head);
  }
  const arms = [-0.55, 0.55].map(side => piece(new THREE.CapsuleGeometry(0.11, 0.5, 4, 10), skin, side, 1.02, 0, body));
  if (id === "lawyer") {            // a gavel in hand
    const gavel = new THREE.Group();
    piece(new THREE.CylinderGeometry(0.04, 0.04, 0.55), solid(0x8a5a32), 0, 0, 0, gavel);
    piece(new THREE.CylinderGeometry(0.13, 0.13, 0.34), solid(0x8a5a32), 0, 0.3, 0, gavel).rotation.z = Math.PI / 2;
    gavel.position.set(0.72, 1.05, 0.18);
    body.add(gavel);
  }
  return { body, head, arms };
}

const people = {};
function build(info) {
  const { id, name, engine } = info;
  const group = new THREE.Group();
  const boss = id === "jallad";
  if (!boss) {
    const angle = THREE.MathUtils.degToRad(ANGLES[id]);
    group.position.set(Math.cos(angle) * 7.2, 0, Math.sin(angle) * 7.2);
  }
  piece(new THREE.CylinderGeometry(boss ? 1.5 : 0.9, boss ? 1.75 : 1.05, boss ? 0.55 : 0.22, 40), solid(boss ? 0x4a1d12 : 0xfffdf9),
        0, boss ? 0.27 : 0.11, 0, group);
  const ring = piece(new THREE.TorusGeometry(boss ? 1.62 : 1.0, 0.045, 8, 64), glow(COLORS[id], 0.4), 0,
                     boss ? 0.57 : 0.25, 0, group);
  ring.rotation.x = Math.PI / 2;
  const { body, head, arms } = figure(id);
  const lift = boss ? 0.42 : 0.08;
  if (boss) body.scale.setScalar(1.28);
  body.position.y = lift;
  if (!boss) body.rotation.y = Math.atan2(-group.position.x, -group.position.z);        // face the supervisor
  group.add(body);
  let halo = null;
  if (boss) {
    halo = piece(new THREE.TorusGeometry(0.62, 0.05, 10, 48), glow(0xc9a24d), 0, 3.55, 0, group);
    halo.rotation.x = Math.PI / 2;
  }
  const tag = label(name, engine, css(id));
  tag.position.y = boss ? 4.15 : 3.05;
  group.add(tag);
  const sparks = new THREE.Group();            // circle the agent while it works
  for (let i = 0; i < 6; i++) piece(new THREE.BoxGeometry(0.11, 0.11, 0.11), glow(COLORS[id]), 0, 0, 0, sparks);
  sparks.visible = false;
  group.add(sparks);
  scene.add(group);

  let link = null;
  if (!boss) {
    const line = new THREE.BufferGeometry().setFromPoints(arc(new THREE.Vector3(), group.position).getPoints(40));
    link = new THREE.Line(line, new THREE.LineBasicMaterial({ color: COLORS[id], transparent: true, opacity: 0.28 }));
    scene.add(link);
  }
  people[id] = { ...info, group, body, head, arms, ring, sparks, halo, link, lift, working: false, talking: 0,
                 phase: Math.random() * 7 };
}

function arc(from, to) {
  const a = from.clone().setY(2.1), b = to.clone().setY(2.1);
  const middle = a.clone().add(b).multiplyScalar(0.5).setY(4.6);
  return new THREE.QuadraticBezierCurve3(a, middle, b);
}

// ------------------------------------------------------------------ messages, bubbles, log

const flying = [], bubbles = [];

function send(event) {
  const from = people[event.from], to = people[event.to];
  if (!from || !to) return;
  from.talking = performance.now() + 900;
  from.spoke = performance.now();
  bubble(from, event);
  write(event);
  if (event.from !== "jallad" && event.from !== "user") from.working = false;
  if (event.from === "jallad" && event.kind === "task") people.jallad.working = false;
  const orb = new THREE.Mesh(new THREE.SphereGeometry(0.17, 16, 12), glow(COLORS[event.from]));
  const tail = [1, 2, 3, 4].map(i => new THREE.Mesh(new THREE.SphereGeometry(0.15 - i * 0.025, 10, 8), glow(COLORS[event.from], 0.55 - i * 0.11)));
  scene.add(orb, ...tail);
  const spoke = event.from === "jallad" ? to : from;
  flying.push({ orb, tail, curve: arc(from.group.position, to.group.position), start: performance.now(), event, to, spoke });
}

function arrived(flight) {
  const { event, to, spoke } = flight;
  if (event.kind === "task" && !(to.spoke > flight.start)) to.working = true;     // not if it has already replied
  if (event.to === "jallad" && ["result", "question"].includes(event.kind)) to.working = true;
  if (event.from === "jallad" && event.kind !== "task") to.working = false;
  if (spoke.link) spoke.link.material.opacity = 0.28;
}

function bubble(person, event) {
  for (let i = bubbles.length - 1; i >= 0; i--) if (bubbles[i].person === person) bubbles.splice(i, 1)[0].node.remove();
  const node = document.createElement("div");
  node.className = "bubble";
  const who = document.createElement("b");
  who.textContent = person.name;
  who.style.color = css(person.id);
  node.append(who, document.createTextNode(event.text.length > 130 ? event.text.slice(0, 128) + "…" : event.text));
  $("bubbles").append(node);
  bubbles.push({ node, person, until: performance.now() + 3200 });
}

function write(event) {
  const line = document.createElement("div");
  line.className = "line";
  const who = document.createElement("div");
  who.className = "who";
  who.textContent = people[event.from].name;
  who.style.color = css(event.from);
  const to = document.createElement("span");
  to.className = "to";
  to.textContent = ` → ${people[event.to].name}`;
  who.append(to);
  const text = document.createElement("div");
  text.textContent = event.text;
  line.append(who, text);
  $("log").append(line);
  $("log").scrollTop = $("log").scrollHeight;
}

// ------------------------------------------------------------------ playing events one at a time

let waiting = [], lastRun = [], nextAt = 0, lastSeq = null, sampling = false;

function clearStage() {
  waiting = [];
  for (const person of Object.values(people)) person.working = false;
  $("log").replaceChildren();
}

function play(now) {
  if (!waiting.length || now < nextAt) return;
  const event = waiting.shift();
  send(event);
  // Jallad hands work to both researchers at the same moment
  if (event.kind === "task" && waiting[0] && waiting[0].kind === "task" && waiting[0].from === event.from) send(waiting.shift());
  nextAt = now + (waiting.length > 14 ? 650 : 1250);
  $("state").textContent = sampling ? "SAMPLE (not a real run)" : "Showing a real run";
}

async function poll() {
  try {
    const data = await (await fetch(`/api/activity?after=${lastSeq ?? 0}`)).json();
    if (lastSeq === null) {                         // first look: keep it for replay, do not play old runs
      lastRun = fromLastQuestion(data.events);
      lastSeq = data.last;
      $("state").textContent = "Waiting for a question. Ask one here or in the chat.";
    } else if (data.events.length) {
      if (sampling) { sampling = false; clearStage(); }
      if (data.events.some(e => e.kind === "question")) lastRun = [];
      lastRun.push(...data.events);
      waiting.push(...data.events);
      lastSeq = data.last;
    } else if (data.last < lastSeq) lastSeq = data.last;       // the server was restarted
  } catch { $("state").textContent = "Cannot reach the server. Is webapp.py still running?"; }
  setTimeout(poll, 600);
}

function fromLastQuestion(events) {
  const at = events.map(e => e.kind).lastIndexOf("question");
  return at < 0 ? [] : events.slice(at);
}

const say = (from, to, kind, text) => ({ from, to, kind, text });
const SAMPLE = [
  say("user", "jallad", "question", "Police are not registering my FIR. What can I do?"),
  say("jallad", "user", "say", "I have understood the question."),
  say("jallad", "legal_researcher", "task", "Search the Acts for this question."),
  say("jallad", "case_researcher", "task", "Find court judgments on this question."),
  say("legal_researcher", "jallad", "result", "Found 6 law sections."),
  say("case_researcher", "jallad", "result", "Found 5 judgment paragraphs."),
  say("jallad", "legal_analysis", "task", "Write the points, each with an exact quote."),
  say("legal_analysis", "jallad", "result", "Drafted 5 points."),
  say("jallad", "opposing_counsel", "task", "Attack these points. What does not fit?"),
  say("opposing_counsel", "jallad", "result", "Objected to 1 point."),
  say("jallad", "citation_checker", "task", "Check every quote against its source."),
  say("citation_checker", "jallad", "result", "Passed 4 and rejected 1."),
  say("jallad", "compliance", "task", "How risky is this answer?"),
  say("compliance", "jallad", "result", "Needs a lawyer."),
  say("jallad", "explainer", "task", "Lay out the points that survived."),
  say("explainer", "jallad", "result", "Laid out the checked points."),
  say("jallad", "answer_writer", "task", "Write the answer in plain words."),
  say("answer_writer", "jallad", "result", "Wrote the answer."),
  say("jallad", "lawyer", "task", "Please review this before the person sees it."),
  say("lawyer", "jallad", "result", "Approved."),
  say("jallad", "user", "answer", "Here is your answer."),
];

// ------------------------------------------------------------------ camera and drawing

let turn = 0, tilt = 0.58, distance = 22, spinning = !calm, drag = null;
canvas.addEventListener("pointerdown", e => { drag = [e.clientX, e.clientY]; canvas.setPointerCapture(e.pointerId); });
canvas.addEventListener("pointerup", () => { drag = null; });
canvas.addEventListener("pointermove", e => {
  if (!drag) return;
  turn -= (e.clientX - drag[0]) * 0.006;
  tilt = THREE.MathUtils.clamp(tilt + (e.clientY - drag[1]) * 0.004, 0.15, 1.35);
  drag = [e.clientX, e.clientY];
});
canvas.addEventListener("wheel", e => {
  e.preventDefault();
  distance = THREE.MathUtils.clamp(distance + e.deltaY * 0.012, 11, 34);
}, { passive: false });

const spot = new THREE.Vector3();
function frame(now) {
  const view = $("view"), width = view.clientWidth, height = view.clientHeight;
  if (renderer && (canvas.width !== Math.floor(width * renderer.getPixelRatio()) || canvas.height !== Math.floor(height * renderer.getPixelRatio()))) {
    renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
    renderer.setSize(width, height, false);
    camera.aspect = width / height;
    camera.updateProjectionMatrix();
  }
  play(now);
  const t = now / 1000;
  if (spinning && !drag) turn = Math.sin(t * 0.09) * 0.55;                  // sway, so the person stays in front
  const far = distance * Math.max(1, 1.35 / camera.aspect);
  camera.position.set(Math.sin(turn) * Math.cos(tilt) * far, Math.sin(tilt) * far, Math.cos(turn) * Math.cos(tilt) * far);
  camera.lookAt(0, 1.1, 0);

  for (const person of Object.values(people)) {
    const busy = person.working, talking = now < person.talking;
    person.body.position.y = person.lift + (calm ? 0 : Math.sin(t * (busy ? 6 : 1.6) + person.phase) * (busy ? 0.09 : 0.035));
    person.head.rotation.y = busy && !calm ? Math.sin(t * 3 + person.phase) * 0.45 : 0;
    person.arms[0].rotation.x = busy && !calm ? -0.9 + Math.sin(t * 13) * 0.35 : 0;      // typing
    person.arms[1].rotation.x = busy && !calm ? -0.9 + Math.cos(t * 13) * 0.35 : talking ? -1.2 : 0;
    person.ring.material.opacity = busy ? 0.7 + Math.sin(t * 7) * 0.3 : talking ? 0.9 : 0.4;
    person.sparks.visible = busy;
    person.sparks.children.forEach((spark, i) => {
      const a = t * 2.2 + (i / 6) * Math.PI * 2;
      spark.position.set(Math.cos(a) * 1.15, 1.5 + Math.sin(a * 2) * 0.35, Math.sin(a) * 1.15);
      spark.rotation.set(a, a, 0);
    });
    if (person.halo) person.halo.rotation.z = t * 0.8;
  }

  for (let i = flying.length - 1; i >= 0; i--) {
    const flight = flying[i], part = Math.min((now - flight.start) / 900, 1);
    flight.orb.position.copy(flight.curve.getPoint(part));
    flight.tail.forEach((dot, n) => dot.position.copy(flight.curve.getPoint(Math.max(part - (n + 1) * 0.035, 0))));
    if (flight.spoke.link) flight.spoke.link.material.opacity = 0.9;
    if (part === 1) {
      scene.remove(flight.orb, ...flight.tail);
      flying.splice(i, 1);
      arrived(flight);
    }
  }

  camera.updateMatrixWorld();
  for (let i = bubbles.length - 1; i >= 0; i--) {
    const { node, person, until } = bubbles[i];
    if (now > until) { node.remove(); bubbles.splice(i, 1); continue; }
    spot.copy(person.group.position).setY(person.id === "jallad" ? 4.6 : 3.5).project(camera);
    const half = node.offsetWidth / 2 + 6;
    node.style.left = `${THREE.MathUtils.clamp((spot.x + 1) / 2 * width, half, width - half)}px`;
    node.style.top = `${THREE.MathUtils.clamp((1 - spot.y) / 2 * height, node.offsetHeight + 48, height - 30)}px`;
  }
  if (renderer) renderer.render(scene, camera);
  requestAnimationFrame(frame);
}

// ------------------------------------------------------------------ buttons and asking

$("spin").onclick = () => { spinning = !spinning; $("spin").textContent = spinning ? "Pause turning" : "Turn the room"; };
$("replay").onclick = () => {
  if (!lastRun.length) { $("state").textContent = "No run to replay yet. Ask a question first."; return; }
  sampling = false;
  clearStage();
  waiting = [...lastRun];
};
$("sample").onclick = () => { clearStage(); sampling = true; waiting = [...SAMPLE]; };

const chatId = Array.from(crypto.getRandomValues(new Uint8Array(8)), b => b.toString(16).padStart(2, "0")).join("");
$("form").onsubmit = async event => {
  event.preventDefault();
  const message = $("box").value.trim();
  if (!message) return;
  $("box").value = "";
  $("send").disabled = true;
  sampling = false;
  clearStage();
  try {
    const response = await fetch("/api/ask", {
      method: "POST", headers: { "Content-Type": "application/json", "X-Nyaya": "1" },
      body: JSON.stringify({ chat_id: chatId, message }),
    });
    if (response.status === 429) {               // too many questions already waiting
      const data = await response.json().catch(() => ({}));
      $("state").textContent = typeof data.detail === "string" && data.detail
        ? data.detail : "The assistant is busy; please try again in a minute.";
    } else await response.text();                // the steps arrive through the activity log
  } catch { $("state").textContent = "Could not send. Is webapp.py still running?"; }
  $("send").disabled = false;
  $("box").focus();
};

const roster = await (await fetch("/api/agents")).json();
roster.forEach(build);
if (calm) $("spin").textContent = "Turn the room";
requestAnimationFrame(frame);
poll();
