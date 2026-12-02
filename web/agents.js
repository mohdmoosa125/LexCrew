// The agents as a 3D room. Real runs arrive from /api/activity; "Play a sample" is clearly marked.
// All text is added with textContent, never as HTML.
// Look: a bright marble hall; every agent in a suit at a white desk on a glowing plinth, and Nexus (the supervisor)
// at a dark judge's bench with a gold scales emblem in the middle.
import * as THREE from "./three.module.min.js";
import { computer, judgeBench, runScreen, FLOOR, SEAT, SIT_Z } from "./computers.js";

const $ = id => document.getElementById(id);
const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
const COLORS = {                  // bright jewel tones, shown on dark graphite (at least 4.5:1)
  user: 0x4aa8ff, jallad: 0xe5e7eb, legal_researcher: 0x34d399, case_researcher: 0x2fd3e0, legal_analysis: 0xfb923c,
  opposing_counsel: 0xf87171, citation_checker: 0xa3e635, compliance: 0xc084fc, explainer: 0x818cf8,
  answer_writer: 0xf472b6, lawyer: 0xfacc15,
};
// names shown on this page (from the LexCrew whiteboard); the ids stay the server's
const NAMES = {
  user: ["You", "asks the question"], jallad: ["Nexus", "Supervisor"], legal_researcher: ["LexScan", "Legal Researcher"],
  case_researcher: ["CaseTrace", "Case Researcher"], legal_analysis: ["Insight", "Legal Analysis"],
  opposing_counsel: ["Counterpoint", "Opposing Counsel"], citation_checker: ["CiteProof", "Citation Checker"],
  compliance: ["RiskShield", "Compliance"], explainer: ["Outline", "Explainer"], answer_writer: ["Scribe", "Answer Writer"],
  lawyer: ["Lawyer Review", "Human Lawyer"],
};
function rename(info) {
  if (!NAMES[info.id]) return info;
  const [name, role] = NAMES[info.id];
  return { ...info, name, engine: info.engine && info.id !== "user" ? `${role} · ${info.engine}` : role };
}
// places around the supervisor (id "jallad"), in the order the work usually flows (degrees; 90 is nearest the camera)
const ANGLES = {
  user: 90, legal_researcher: 126, case_researcher: 162, legal_analysis: 198, opposing_counsel: 234,
  citation_checker: 270, compliance: 306, explainer: 342, answer_writer: 18, lawyer: 54,
};
const css = id => "#" + COLORS[id].toString(16).padStart(6, "0");
const WHITE = new THREE.Color(0xffffff), STEEL = 0x9a9ea3;
const light = id => new THREE.Color(COLORS[id]).lerp(WHITE, 0.12);   // glows
const tint = (color, amount, base = STEEL) => new THREE.Color(base).lerp(new THREE.Color(color), amount);

// ------------------------------------------------------------------ the room

const canvas = $("scene");
let renderer;
try {
  renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
} catch (error) {
  $("state").textContent = "This browser cannot draw 3D. The conversation is still listed on the right.";
}
const scene = new THREE.Scene();
scene.fog = new THREE.Fog(0x8a8a88, 30, 62);
const camera = new THREE.PerspectiveCamera(42, 1, 0.1, 100);

// a soft grey studio for the metal to reflect: bright above, dark below
function studio() {
  const board = document.createElement("canvas");
  board.width = 16;
  board.height = 256;
  const pen = board.getContext("2d"), fade = pen.createLinearGradient(0, 0, 0, 256);
  fade.addColorStop(0, "#ffffff");
  fade.addColorStop(0.3, "#c8c8c6");
  fade.addColorStop(0.55, "#8a8a88");
  fade.addColorStop(1, "#2a2a29");
  pen.fillStyle = fade;
  pen.fillRect(0, 0, 16, 256);
  const map = new THREE.CanvasTexture(board);
  map.colorSpace = THREE.SRGBColorSpace;
  const room = new THREE.Scene();
  room.add(new THREE.Mesh(new THREE.SphereGeometry(10, 32, 16), new THREE.MeshBasicMaterial({ map, side: THREE.BackSide })));
  const pmrem = new THREE.PMREMGenerator(renderer);
  const env = pmrem.fromScene(room, 0.03).texture;
  pmrem.dispose();
  return env;
}
if (renderer) scene.environment = studio();

// poured concrete: soft clouds, fine grain and small pores; tiles without seams
function concrete(tone, repeatX, repeatY) {
  const size = 512, board = document.createElement("canvas");
  board.width = board.height = size;
  const pen = board.getContext("2d");
  pen.fillStyle = `rgb(${tone},${tone},${tone - 2})`;
  pen.fillRect(0, 0, size, size);
  for (let i = 0; i < 70; i++) {
    const x = Math.random() * size, y = Math.random() * size, r = 30 + Math.random() * 130;
    const shade = Math.random() < 0.5 ? "0,0,0" : "255,255,255", cloud = pen.createRadialGradient(0, 0, 0, 0, 0, r);
    cloud.addColorStop(0, `rgba(${shade},0.045)`);
    cloud.addColorStop(1, `rgba(${shade},0)`);
    pen.fillStyle = cloud;
    for (const dx of [-size, 0, size]) for (const dy of [-size, 0, size]) {
      pen.setTransform(1, 0, 0, 1, x + dx, y + dy);
      pen.fillRect(-r, -r, r * 2, r * 2);
    }
  }
  pen.setTransform(1, 0, 0, 1, 0, 0);
  const grain = pen.getImageData(0, 0, size, size), dots = grain.data;
  for (let i = 0; i < dots.length; i += 4) {
    const n = (Math.random() - 0.5) * 14;
    dots[i] += n; dots[i + 1] += n; dots[i + 2] += n;
  }
  pen.putImageData(grain, 0, 0);
  for (let i = 0; i < 700; i++) {
    pen.fillStyle = `rgba(60,60,60,${0.1 + Math.random() * 0.3})`;
    pen.beginPath();
    pen.arc(Math.random() * size, Math.random() * size, 0.4 + Math.random() * 1.5, 0, Math.PI * 2);
    pen.fill();
  }
  const texture = new THREE.CanvasTexture(board);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.wrapS = texture.wrapT = THREE.RepeatWrapping;
  texture.repeat.set(repeatX, repeatY);
  if (renderer) texture.anisotropy = renderer.capabilities.getMaxAnisotropy();
  return texture;
}

// polished light marble: soft clouds and a few faint veins, no pores
function marble(tone, repeat) {
  const size = 1024, board = document.createElement("canvas");
  board.width = board.height = size;
  const pen = board.getContext("2d");
  pen.fillStyle = `rgb(${tone},${tone},${tone + 1})`;
  pen.fillRect(0, 0, size, size);
  for (let i = 0; i < 90; i++) {
    const x = Math.random() * size, y = Math.random() * size, r = 60 + Math.random() * 220;
    const shade = Math.random() < 0.55 ? "120,122,126" : "255,255,255", cloud = pen.createRadialGradient(0, 0, 0, 0, 0, r);
    cloud.addColorStop(0, `rgba(${shade},0.06)`);
    cloud.addColorStop(1, `rgba(${shade},0)`);
    pen.fillStyle = cloud;
    for (const dx of [-size, 0, size]) for (const dy of [-size, 0, size]) {
      pen.setTransform(1, 0, 0, 1, x + dx, y + dy);
      pen.fillRect(-r, -r, r * 2, r * 2);
    }
  }
  pen.setTransform(1, 0, 0, 1, 0, 0);
  pen.lineCap = "round";
  for (let i = 0; i < 14; i++) {                    // veins
    let x = Math.random() * size, y = Math.random() * size;
    pen.strokeStyle = `rgba(110,112,118,${0.05 + Math.random() * 0.08})`;
    pen.lineWidth = 0.8 + Math.random() * 1.8;
    pen.beginPath();
    pen.moveTo(x, y);
    for (let k = 0; k < 6; k++) {
      const nx = x + (Math.random() - 0.3) * 260, ny = y + (Math.random() - 0.5) * 200;
      pen.quadraticCurveTo((x + nx) / 2 + (Math.random() - 0.5) * 80, (y + ny) / 2 + (Math.random() - 0.5) * 80, nx, ny);
      x = nx; y = ny;
    }
    pen.stroke();
  }
  const texture = new THREE.CanvasTexture(board);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.wrapS = texture.wrapT = THREE.RepeatWrapping;
  texture.repeat.set(repeat, repeat);
  if (renderer) texture.anisotropy = renderer.capabilities.getMaxAnisotropy();
  return texture;
}

// a soft glowing ring painted on a square, used under each neon ring so the light seems to bloom on the floor
const POOL = (() => {
  const board = document.createElement("canvas");
  board.width = board.height = 256;
  const pen = board.getContext("2d"), halo = pen.createRadialGradient(128, 128, 0, 128, 128, 128);
  halo.addColorStop(0, "rgba(255,255,255,0)");
  halo.addColorStop(0.6, "rgba(255,255,255,0)");
  halo.addColorStop(0.8, "rgba(255,255,255,0.95)");
  halo.addColorStop(0.87, "rgba(255,255,255,0.4)");
  halo.addColorStop(1, "rgba(255,255,255,0)");
  pen.fillStyle = halo;
  pen.fillRect(0, 0, 256, 256);
  const texture = new THREE.CanvasTexture(board);
  texture.colorSpace = THREE.SRGBColorSpace;
  return texture;
})();

// things the floor mirror should not reflect (the floor itself, flat glows, name tags) live on layer 1
const NO_MIRROR = 1;
camera.layers.enable(NO_MIRROR);
const hideFromMirror = object => object.traverse(part => part.layers.set(NO_MIRROR));

scene.add(new THREE.HemisphereLight(0xf6f6f4, 0x6a6a68, 1.3));
const fill = new THREE.DirectionalLight(0xffffff, 0.35);
fill.position.set(-10, 8, 6);
scene.add(fill);
const spot = new THREE.SpotLight(0xfffaf2, 2.6, 0, 0.62, 0.85, 0);         // the light from above
spot.position.set(0, 18, 5);
spot.castShadow = true;
spot.shadow.mapSize.set(2048, 2048);
spot.shadow.camera.near = 6;
spot.shadow.camera.far = 40;
spot.shadow.bias = -0.0004;
spot.shadow.normalBias = 0.02;
scene.add(spot, spot.target);
const wash = new THREE.SpotLight(0xffffff, 1.8, 0, 0.5, 1, 0);             // the bright patch on the back wall
wash.position.set(0, 13, 6);
wash.target.position.set(0, 7, -14);
scene.add(wash, wash.target);

// the floor: polished marble that mirrors the room. Each frame the scene is drawn once from a camera reflected
// under the floor (into mirror.target), and the floor blends that picture in softly.
const mirror = { target: new THREE.WebGLRenderTarget(2, 2), camera: new THREE.PerspectiveCamera(), matrix: new THREE.Matrix4() };
const BIAS = new THREE.Matrix4().set(0.5, 0, 0, 0.5, 0, 0.5, 0, 0.5, 0, 0, 0.5, 0.5, 0, 0, 0, 1);
const floorSurface = new THREE.MeshStandardMaterial({ color: 0xffffff, map: marble(190, 5), roughness: 0.3, metalness: 0.05, envMapIntensity: 0.8 });
floorSurface.onBeforeCompile = shader => {
  shader.uniforms.mirrorMap = { value: mirror.target.texture };
  shader.uniforms.mirrorMatrix = { value: mirror.matrix };
  shader.uniforms.mirrorStrength = { value: 0.38 };
  shader.vertexShader = "uniform mat4 mirrorMatrix;\nvarying vec4 vMirror;\n" + shader.vertexShader.replace(
    "#include <project_vertex>", "#include <project_vertex>\n\tvMirror = mirrorMatrix * modelMatrix * vec4( transformed, 1.0 );");
  shader.fragmentShader = "uniform sampler2D mirrorMap;\nuniform float mirrorStrength;\nvarying vec4 vMirror;\n" + shader.fragmentShader.replace(
    "#include <tonemapping_fragment>",
    "vec4 seen = texture2DProj( mirrorMap, vMirror );\n\tgl_FragColor.rgb = mix( gl_FragColor.rgb, seen.rgb, mirrorStrength * seen.a );\n#include <tonemapping_fragment>");
};
const floor = new THREE.Mesh(new THREE.CircleGeometry(30, 96), floorSurface);
floor.rotation.x = -Math.PI / 2;
floor.receiveShadow = true;
hideFromMirror(floor);
scene.add(floor);
const grid = new THREE.PolarGridHelper(11.4, 20, 5, 72, 0x9a9b9e, 0xa5a6a9);   // faint joints between the marble slabs
grid.material.transparent = true;
grid.material.opacity = 0.3;
grid.position.y = 0.01;
hideFromMirror(grid);
scene.add(grid);

function renderMirror(width, height) {
  const ratio = renderer.getPixelRatio() * 0.5;                              // half resolution: cheaper and slightly soft
  const w = Math.max(2, Math.floor(width * ratio)), h = Math.max(2, Math.floor(height * ratio));
  if (mirror.target.width !== w || mirror.target.height !== h) mirror.target.setSize(w, h);
  const eye = mirror.camera;
  eye.copy(camera);
  eye.layers.disable(NO_MIRROR);
  eye.position.y *= -1;
  eye.up.set(0, 1, 0);
  eye.lookAt(0, -1.1, 0);
  eye.updateMatrixWorld();
  mirror.matrix.copy(BIAS).multiply(eye.projectionMatrix).multiply(eye.matrixWorldInverse);
  renderer.shadowMap.autoUpdate = false;                                     // reuse the shadows from the main view
  renderer.setRenderTarget(mirror.target);
  renderer.clear();
  renderer.render(scene, eye);
  renderer.setRenderTarget(null);
  renderer.shadowMap.autoUpdate = true;
}
const wall = new THREE.Mesh(new THREE.CylinderGeometry(14, 14, 14, 120, 1, true, Math.PI / 2, Math.PI),   // light grey wall behind the room
  new THREE.MeshStandardMaterial({ color: 0xffffff, map: concrete(228, 6, 2), roughness: 0.95, envMapIntensity: 0.5,
                                   emissive: 0xd8d8d6, emissiveIntensity: 0.32, side: THREE.BackSide, fog: false }));
wall.position.y = 7;
wall.receiveShadow = true;
scene.add(wall);
const COLUMN = (() => {                                                      // a soft vertical band of light
  const board = document.createElement("canvas");
  board.width = 64;
  board.height = 256;
  const pen = board.getContext("2d"), across = pen.createLinearGradient(0, 0, 64, 0);
  across.addColorStop(0, "rgba(255,248,236,0)");
  across.addColorStop(0.5, "rgba(255,248,236,1)");
  across.addColorStop(1, "rgba(255,248,236,0)");
  pen.fillStyle = across;
  pen.fillRect(0, 0, 64, 256);
  pen.globalCompositeOperation = "destination-in";                          // fade out at the top and bottom
  const down = pen.createLinearGradient(0, 0, 0, 256);
  down.addColorStop(0, "rgba(0,0,0,0)");
  down.addColorStop(0.2, "rgba(0,0,0,1)");
  down.addColorStop(0.85, "rgba(0,0,0,1)");
  down.addColorStop(1, "rgba(0,0,0,0)");
  pen.fillStyle = down;
  pen.fillRect(0, 0, 64, 256);
  const texture = new THREE.CanvasTexture(board);
  texture.colorSpace = THREE.SRGBColorSpace;
  return texture;
})();
for (let i = 1; i < 10; i++) {                                              // light columns along the wall
  const a = Math.PI / 2 + (i / 10) * Math.PI;
  const band = new THREE.Mesh(new THREE.PlaneGeometry(1.3, 12),
    new THREE.MeshBasicMaterial({ map: COLUMN, transparent: true, opacity: 0.6, depthWrite: false, fog: false }));
  band.position.set(Math.sin(a) * 13.85, 6.5, Math.cos(a) * 13.85);
  band.lookAt(0, 6.5, 0);
  scene.add(band);
}

const solid = (color, extra) => new THREE.MeshStandardMaterial({ color, roughness: 0.45, metalness: 0.05, ...extra });
const glow = (color, opacity = 1) => new THREE.MeshBasicMaterial({ color, transparent: opacity < 1, opacity });
const STONE = solid(0xebe9e4, { roughness: 0.4 });

function piece(geometry, material, x = 0, y = 0, z = 0, parent) {
  const mesh = new THREE.Mesh(geometry, material);
  mesh.position.set(x, y, z);
  parent.add(mesh);
  return mesh;
}

// a dark name tag with a pointer: the name in bold capitals in the agent's colour, the job underneath in white
const NAME_FONT = "Oswald, Bahnschrift, 'Arial Narrow', Impact, sans-serif";
function label(name, engine, color) {
  const board = document.createElement("canvas");
  board.width = 512;
  board.height = 150;
  const pen = board.getContext("2d");
  const ENGINE_FONT = `500 27px ${NAME_FONT}`;
  const title = name.toUpperCase();
  pen.font = ENGINE_FONT;
  const under = pen.measureText(engine).width;
  pen.font = `600 46px ${NAME_FONT}`;
  const wide = Math.min(508, Math.max(pen.measureText(title).width, under, 180) + 44), left = (512 - wide) / 2;
  pen.beginPath();
  if (pen.roundRect) pen.roundRect(left, 4, wide, 116, 16); else pen.rect(left, 4, wide, 116);
  pen.moveTo(242, 119); pen.lineTo(256, 140); pen.lineTo(270, 119);            // pointer
  pen.fillStyle = "rgba(24,26,30,0.95)";
  pen.fill();
  pen.lineWidth = 4;
  pen.strokeStyle = color;
  pen.globalAlpha = 0.8;
  pen.stroke();
  pen.globalAlpha = 1;
  pen.textAlign = "center";
  pen.shadowColor = color;
  pen.shadowBlur = 8;
  pen.fillStyle = color;
  pen.fillText(title, 256, 58, wide - 30);
  pen.shadowBlur = 0;
  pen.font = ENGINE_FONT;
  pen.fillStyle = "#f2f3f5";
  pen.fillText(engine, 256, 100, wide - 30);
  const texture = new THREE.CanvasTexture(board);
  texture.colorSpace = THREE.SRGBColorSpace;
  const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map: texture, transparent: true, depthWrite: false, fog: false }));
  sprite.scale.set(3.5, 3.5 * 150 / 512, 1);
  hideFromMirror(sprite);
  return sprite;
}

// a person seated at a desk: white round head with small black eyes, a suit (the coat in the agent's colour,
// or black for Nexus), white shirt, dark tie, charcoal trousers and black shoes
function figure(id) {
  const color = COLORS[id], z = SIT_Z, black = id === "jallad";
  const body = new THREE.Group();
  const cloth = solid(black ? 0x17191c : tint(color, 0.78, 0x1b1d22), { roughness: 0.72 });   // coat
  const lapel = solid(black ? 0x0e0f11 : tint(color, 0.45, 0x1b1d22), { roughness: 0.6 });
  const shirt = solid(0xf4f3ef, { roughness: 0.6 }), tie = solid(0x202328, { roughness: 0.45 });
  const pants = solid(0x2a2d33, { roughness: 0.8 });
  const shoe = solid(0x16171a, { roughness: 0.35, metalness: 0.2 });
  piece(new THREE.CapsuleGeometry(0.29, 0.38, 8, 20), cloth, 0, SEAT + 0.44, z, body);                     // coat
  piece(new THREE.CylinderGeometry(0.13, 0.15, 0.1, 18), shirt, 0, SEAT + 0.9, z, body);                   // collar
  piece(new THREE.BoxGeometry(0.17, 0.3, 0.03), shirt, 0, SEAT + 0.64, z + 0.262, body).rotation.x = -0.3; // shirt front
  piece(new THREE.BoxGeometry(0.075, 0.06, 0.04), tie, 0, SEAT + 0.78, z + 0.24, body).rotation.x = -0.4;  // knot
  piece(new THREE.BoxGeometry(0.055, 0.32, 0.025), tie, 0, SEAT + 0.58, z + 0.287, body).rotation.x = -0.2; // tie
  for (const side of [-1, 1]) {
    const flap = piece(new THREE.BoxGeometry(0.06, 0.34, 0.03), lapel, side * 0.095, SEAT + 0.62, z + 0.272, body);  // lapels
    flap.rotation.set(-0.25, 0, side * 0.32);
  }
  for (const y of [0.36, 0.24]) piece(new THREE.SphereGeometry(0.02, 10, 8), lapel, 0, SEAT + y, z + 0.293, body); // buttons
  for (const side of [-0.13, 0.13]) {
    piece(new THREE.CapsuleGeometry(0.1, 0.36, 4, 12), pants, side, SEAT + 0.1, z + 0.2, body).rotation.x = Math.PI / 2;  // thighs
    piece(new THREE.CapsuleGeometry(0.09, 0.4, 4, 12), pants, side, (SEAT + FLOOR) / 2 + 0.06, z + 0.4, body);           // shins
    piece(new THREE.BoxGeometry(0.15, 0.08, 0.26), shoe, side, FLOOR + 0.04, z + 0.46, body);                            // shoes
  }
  const head = piece(new THREE.SphereGeometry(0.3, 28, 20), solid(0xf4f3f0, { roughness: 0.3 }), 0, SEAT + 1.2, z, body);
  for (const side of [-0.09, 0.09]) {                                       // small black eyes with a white outline
    const eye = piece(new THREE.SphereGeometry(0.02, 16, 12), glow(0x0b0b0c), side, 0.03, 0.29, head);
    piece(new THREE.TorusGeometry(0.024, 0.006, 8, 28), glow(0xffffff), 0, 0, 0.003, eye);
  }
  const arms = [-0.37, 0.37].map(side => {                       // pivot at the shoulder so the hands reach the keyboard
    const shoulder = new THREE.Group();
    shoulder.position.set(side, SEAT + 0.7, z);
    body.add(shoulder);
    piece(new THREE.CapsuleGeometry(0.085, 0.42, 4, 12), cloth, 0, -0.3, 0, shoulder);                         // sleeve
    piece(new THREE.CylinderGeometry(0.088, 0.088, 0.05, 14), shirt, 0, -0.49, 0, shoulder);                    // cuff
    piece(new THREE.SphereGeometry(0.075, 12, 10), solid(0xf4f3f0, { roughness: 0.3 }), 0, -0.57, 0, shoulder);   // hand
    return shoulder;
  });
  return { body, head, arms };
}

// a white plinth with a neon ring (and soft glow) in the given colour; returns the ring that pulses
function plinth(radius, color, parent) {
  piece(new THREE.CylinderGeometry(radius - 0.1, radius, FLOOR, 72), STONE, 0, FLOOR / 2, 0, parent);
  const ring = piece(new THREE.TorusGeometry(radius - 0.08, 0.035, 10, 120), glow(color, 0.85), 0, FLOOR, 0, parent);
  ring.rotation.x = Math.PI / 2;
  for (const [grow, tube, opacity, y] of [[-0.05, 0.11, 0.2, FLOOR], [0.07, 0.04, 0.9, 0.02]]) {
    piece(new THREE.TorusGeometry(radius + grow, tube, 10, 120), glow(color, opacity), 0, y, 0, parent).rotation.x = Math.PI / 2;
  }
  const half = (radius + 0.07) / 0.8;                                        // the pool's brightest band sits under the floor ring
  const pool = piece(new THREE.PlaneGeometry(half * 2, half * 2), new THREE.MeshBasicMaterial({
    map: POOL, color, transparent: true, opacity: 0.6, depthWrite: false }), 0, 0.012, 0, parent);
  pool.rotation.x = -Math.PI / 2;
  hideFromMirror(pool);
  return ring;
}

const GOLD_GLOW = new THREE.Color(0xffc94a);
const people = {};
function build(info) {
  const { id, name, engine } = info;
  const group = new THREE.Group();
  const boss = id === "jallad";
  const { body, head, arms } = figure(id);
  let ring, screens, turntable = null;
  if (boss) {                                    // Nexus at the judge's bench, on a large plinth with a gold ring
    const dais = new THREE.Group(), back = -0.55;  // the whole dais turns to face whoever Nexus is talking with
    dais.scale.setScalar(1.4);
    group.add(dais);
    ring = plinth(1.6, GOLD_GLOW, dais);
    const pointer = piece(new THREE.CircleGeometry(0.13, 3), glow(GOLD_GLOW), 0, FLOOR + 0.006, 1.3, dais);   // gold arrow
    pointer.rotation.set(-Math.PI / 2, 0, -Math.PI / 2);
    const bench = judgeBench(css(id), back);
    dais.add(bench.group);
    body.position.z = back;
    dais.add(body);
    screens = bench.screens;
    turntable = dais;
  } else {                                       // every other agent at a white desk with a computer
    const angle = THREE.MathUtils.degToRad(ANGLES[id]);
    group.position.set(Math.cos(angle) * 7.2, 0, Math.sin(angle) * 7.2);
    ring = plinth(1.55, light(id), group);
    body.rotation.y = Math.atan2(-group.position.x, -group.position.z);        // face the supervisor
    const pc = computer(css(id), id === "lawyer" ? 2 : 1);
    pc.desk.rotation.y = body.rotation.y;
    group.add(pc.desk, body);
    screens = pc.screens;
  }
  const lift = body.position.y;
  const tag = label(name, engine, css(id));
  tag.position.y = boss ? 4.0 : 3.05;
  group.add(tag);
  const sparks = new THREE.Group();            // circle the agent while it works
  for (let i = 0; i < 6; i++) piece(new THREE.BoxGeometry(0.11, 0.11, 0.11), glow(light(id)), 0, 0, 0, sparks);
  sparks.visible = false;
  group.add(sparks);
  group.traverse(part => {
    if (part.isMesh && part.material.isMeshStandardMaterial) part.castShadow = part.receiveShadow = true;
  });
  scene.add(group);

  let link = null;
  if (!boss) {
    const line = new THREE.BufferGeometry().setFromPoints(arc(new THREE.Vector3(), group.position).getPoints(40));
    link = new THREE.Line(line, new THREE.LineBasicMaterial({ color: light(id), transparent: true, opacity: 0.35 }));
    scene.add(link);
  }
  people[id] = { ...info, group, body, head, arms, ring, sparks, screens, link, lift, turntable, facing: 0, working: false, talking: 0,
                 rest: boss ? -0.85 : -0.7, glowIdle: 0.85, bob: 0.4, phase: Math.random() * 7 };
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
  const other = event.from === "jallad" ? to : event.to === "jallad" ? from : null;
  if (other && other !== people.jallad) face(other);
  from.talking = performance.now() + 900;
  from.spoke = performance.now();
  bubble(from, event);
  write(event);
  if (event.from !== "jallad" && event.from !== "user") from.working = false;
  if (event.from === "jallad" && event.kind === "task") people.jallad.working = false;
  const orb = new THREE.Mesh(new THREE.SphereGeometry(0.17, 16, 12), glow(light(event.from)));
  const tail = [1, 2, 3, 4].map(i => new THREE.Mesh(new THREE.SphereGeometry(0.15 - i * 0.025, 10, 8), glow(light(event.from), 0.55 - i * 0.11)));
  scene.add(orb, ...tail);
  const spoke = event.from === "jallad" ? to : from;
  flying.push({ orb, tail, curve: arc(from.group.position, to.group.position), start: performance.now(), event, to, spoke });
}

// turn Nexus's dais towards someone (the dais faces +z when its angle is 0, which is towards "You")
function face(person) {
  const nexus = people.jallad;
  if (!nexus) return;
  const want = Math.atan2(person.group.position.x, person.group.position.z);
  let step = want - nexus.facing;
  step = Math.atan2(Math.sin(step), Math.cos(step));          // the short way round
  nexus.facing += step;
}

function arrived(flight) {
  const { event, to, spoke } = flight;
  if (event.kind === "task" && !(to.spoke > flight.start)) to.working = true;     // not if it has already replied
  if (event.to === "jallad" && ["result", "question"].includes(event.kind)) to.working = true;
  if (event.from === "jallad" && event.kind !== "task") to.working = false;
  if (spoke.link) spoke.link.material.opacity = 0.35;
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
  line.style.borderLeft = `3px solid ${css(event.from)}`;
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
  if (people.user) face(people.user);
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

const point = new THREE.Vector3();
let before = 0;
function frame(now) {
  const view = $("view"), width = view.clientWidth, height = view.clientHeight;
  if (renderer && (canvas.width !== Math.floor(width * renderer.getPixelRatio()) || canvas.height !== Math.floor(height * renderer.getPixelRatio()))) {
    renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
    renderer.setSize(width, height, false);
    camera.aspect = width / height;
    camera.updateProjectionMatrix();
  }
  play(now);
  const t = now / 1000, dt = Math.min((now - before) / 1000, 0.1);
  before = now;
  if (spinning && !drag) turn = Math.sin(t * 0.09) * 0.55;                  // sway, so the person stays in front
  const far = distance * Math.max(1, 1.35 / camera.aspect);
  camera.position.set(Math.sin(turn) * Math.cos(tilt) * far, Math.sin(tilt) * far, Math.cos(turn) * Math.cos(tilt) * far);
  camera.lookAt(0, 1.1, 0);

  for (const person of Object.values(people)) {
    const busy = person.working, talking = now < person.talking;
    person.body.position.y = person.lift + (calm ? 0 : Math.sin(t * (busy ? 6 : 1.6) + person.phase) * (busy ? 0.09 : 0.035) * person.bob);
    person.head.rotation.y = busy && !calm ? Math.sin(t * 3 + person.phase) * 0.45 : 0;
    person.arms[0].rotation.x = busy && !calm ? -0.9 + Math.sin(t * 13) * 0.35 : person.rest;      // typing
    person.arms[1].rotation.x = busy && !calm ? -0.9 + Math.cos(t * 13) * 0.35 : talking ? -1.2 : person.rest;
    person.ring.material.opacity = busy ? 0.7 + Math.sin(t * 7) * 0.3 : talking ? 1 : person.glowIdle;
    person.sparks.visible = busy;
    for (const screen of person.screens) runScreen(screen, busy, dt, calm);
    if (person.turntable) {                       // ease round towards whoever Nexus is talking with
      const table = person.turntable;
      table.rotation.y = calm ? person.facing : table.rotation.y + (person.facing - table.rotation.y) * (1 - Math.exp(-dt * 4));
    }
    person.sparks.children.forEach((spark, i) => {
      const a = t * 2.2 + (i / 6) * Math.PI * 2;
      spark.position.set(Math.cos(a) * 1.15, 1.5 + Math.sin(a * 2) * 0.35, Math.sin(a) * 1.15);
      spark.rotation.set(a, a, 0);
    });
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
    point.copy(person.group.position).setY(person.id === "jallad" ? 4.5 : 3.5).project(camera);
    const half = node.offsetWidth / 2 + 6;
    node.style.left = `${THREE.MathUtils.clamp((point.x + 1) / 2 * width, half, width - half)}px`;
    node.style.top = `${THREE.MathUtils.clamp((1 - point.y) / 2 * height, node.offsetHeight + 48, height - 30)}px`;
  }
  if (renderer) {
    renderMirror(width, height);
    renderer.render(scene, camera);
  }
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
    await response.text();                       // the steps arrive through the activity log
  } catch { $("state").textContent = "Could not send. Is webapp.py still running?"; }
  $("send").disabled = false;
  $("box").focus();
};

try {                                            // name plates are drawn once, so wait briefly for the fonts
  await Promise.race([Promise.all([document.fonts.load("600 46px Oswald"), document.fonts.load("500 27px Oswald")]),
                      new Promise(done => setTimeout(done, 1500))]);
} catch { /* offline: the fallback serif is fine */ }
const roster = await (await fetch("/api/agents")).json();
roster.map(rename).forEach(build);
if (calm) $("spin").textContent = "Turn the room";
requestAnimationFrame(frame);
poll();
