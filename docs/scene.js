// The accuracy table of the sample paper as a scene: each block is a stored result, and the number on it is the printed one.
// All data comes from the table in the page, so the scene and the table cannot disagree.
import DIGITS from "./digits.js";
import * as THREE from "./vendor/three.module.min.js";

const stage = document.getElementById("stage"), table = document.getElementById("numbers"), answer = document.getElementById("answer");
const buttons = [...table.querySelectorAll("button")], calm = matchMedia("(prefers-reduced-motion: reduce)");
const colNames = [...table.querySelectorAll("thead th")].slice(1).map(x => x.textContent), rowNames = [...table.querySelectorAll("tbody th")].map(x => x.textContent);
const tags = Object.fromEntries([...document.querySelectorAll(".tag")].map(x => [x.id, x]));
const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x)), mix = (a, b, t) => a + (b - a) * t, soft = t => t * t * (3 - 2 * t);

const matte = (color, more) => new THREE.MeshStandardMaterial({ color, roughness: .82, ...more });
// An architect's model: everything is plaster, and only the problems have a colour.
const faces = { match: matte("#25282d"), wrong: matte("#d80f04", { envMapIntensity: .3 }), rounding: matte("#eaa800"), unsure: matte("#8d959d"), "not found": matte("#a9b0b7") };
const plaster = matte("#dfe3e7"), ghost = matte("#ffffff", { transparent: true, opacity: .4, depthWrite: false }), pearl = matte("#ffffff");
const blockShape = new THREE.BoxGeometry(1.7, 1, .8).translate(0, .5, 0), touchShape = new THREE.BoxGeometry(1.7, .8, .4), unseen = new THREE.MeshBasicMaterial({ visible: false });
const STEP = 2.4, HALF = .295, PER_POINT = 1.5; // HALF: half the height of a digit. PER_POINT: how far a number floats for each point it is off, drawn larger than life
const height = value => .55 + (value - 77.5) / 20 * 2.3;

let chosen = null, wake = () => {};
function choose(button) {
  chosen = button;
  for (const b of buttons) b.setAttribute("aria-pressed", b === button);
  answer.innerHTML = "<b></b><p></p>";
  answer.firstChild.textContent = `${button.dataset.verdict}: ${button.textContent}`;
  answer.lastChild.textContent = `${button.dataset.name}. ${button.dataset.why}`;
  wake();
}
for (const b of buttons) b.addEventListener("click", () => choose(b));
const star = buttons.find(b => b.dataset.status === "wrong");
choose(star);

try { await start(); } catch (error) { console.warn("No 3D here, showing the picture instead.", error); document.documentElement.classList.add("no-3d"); }

async function start() {
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: "high-performance" });
  await document.fonts.load('600 60px "Instrument Sans"');
  renderer.toneMapping = THREE.NeutralToneMapping;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  stage.append(renderer.domElement);
  const scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera(26, 1, 1, 120), world = new THREE.Group();
  scene.add(world);
  scene.environment = studio(renderer);
  scene.environmentIntensity = .38;

  const sun = new THREE.DirectionalLight("#fff9f0", 2.5);
  sun.position.set(-7, 13, 5);
  sun.castShadow = true;
  sun.shadow.mapSize.setScalar(2048);
  sun.shadow.radius = 5; sun.shadow.bias = -.0004; sun.shadow.normalBias = .03;
  Object.assign(sun.shadow.camera, { left: -11, right: 11, top: 11, bottom: -11, near: 1, far: 34 });
  scene.add(sun, new THREE.HemisphereLight("#ffffff", "#aeb9c6", .75));
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(90, 90), new THREE.ShadowMaterial({ color: "#26313d", opacity: .42 }));
  floor.rotation.x = -Math.PI / 2; floor.receiveShadow = true;
  scene.add(floor);

  const cells = buttons.map((button, i) => {
    const { status, stored, runs } = button.dataset, row = Math.floor(i / colNames.length), col = i % colNames.length;
    const at = new THREE.Group(), number = new THREE.Group(), printed = parseFloat(button.textContent), known = stored !== "";
    at.position.set((col - (colNames.length - 1) / 2) * STEP, 0, (row - (rowNames.length - 1) / 2) * STEP);
    const body = new THREE.Mesh(digits(button.textContent), faces[status]), touch = new THREE.Mesh(touchShape, unseen);
    body.castShadow = body.receiveShadow = true;
    touch.userData.button = button; // easier to hit than the thin digits
    number.add(body, touch); at.add(number); world.add(at);
    let block = null;
    if (known) {
      block = new THREE.Mesh(blockShape, status === "unsure" ? ghost : plaster);
      block.castShadow = status !== "unsure"; block.receiveShadow = true;
      block.userData.button = button;
      at.add(block);
    }
    return { button, status, row, col, at, number, block, top: known ? height(+stored) : 0, gap: status === "wrong" ? (printed - stored) * PER_POINT : 0, runs: runs ? runs.split(" ").map(Number) : [], lift: 0 };
  });
  const hero = cells.find(c => c.button === star);

  // The runs behind the wrong number, at the same scale as its gap.
  const beads = hero.runs.map((run, i) => {
    const bead = new THREE.Mesh(new THREE.SphereGeometry(.15, 32, 20), run === Math.max(...hero.runs) ? faces.wrong : pearl);
    bead.castShadow = true;
    bead.position.set(-1.2 - i * .42, hero.top + (run - star.dataset.stored) * PER_POINT + .15, .1);
    hero.at.add(bead);
    return bead;
  });
  const signs = [
    ...colNames.map((name, i) => sign(name, (i - (colNames.length - 1) / 2) * STEP, rowNames.length / 2 * STEP + .55, 0, 1)),
    ...rowNames.map((name, i) => sign(name, -colNames.length / 2 * STEP - .15, (i - (rowNames.length - 1) / 2) * STEP, 1, i === hero.row)),
  ];
  function sign(text, x, z, right, stays) {
    const mesh = print(text, 3.2, .6, '600 58px "Instrument Sans"', "#4a5158", right ? "right" : "center");
    mesh.position.set(right ? x - 1.6 : x, .01, z); mesh.userData.stays = stays; world.add(mesh); return mesh;
  }

  // One view for each chapter. `span` and `high` are how much of the scene must fit beside the words.
  const views = [
    { turn: -.125, tilt: .6, span: 13.7, high: 10.6, aim: [0, .6, .5] },
    { turn: -.08, tilt: .58, span: 16.4, high: 12.4, aim: [1.7, 1.4, .3], raise: 1.25 },
    { turn: -.06, tilt: .7, span: 13, high: 12.9, aim: [-.3, .3, .4], cross: 1 },
    { turn: -.08, tilt: .3, span: 6.4, high: 5.6, aim: [hero.at.position.x - .5, .95, hero.at.position.z], cross: 1, alone: 1 },
    { turn: -.1, tilt: .68, span: 14.4, high: 12.3, aim: [-.45, .6, .5], explore: 1 },
  ];
  const now = { turn: -.6, tilt: .5, far: 40, ax: 0, ay: .7, az: .2, x: .25, y: 0, raise: 0, cross: 0, alone: 0, explore: 0 };
  const chapters = [...document.querySelectorAll(".story > section")], facts = document.querySelector(".facts");
  let spin = 0, spinTo = 0, lean = 0, leanTo = 0, hover = null, width = 0, tall = 0, small = false, last = 0, frame = 0, began = 0, anchors = [], ready = false;

  function measure() {
    width = stage.clientWidth; tall = stage.clientHeight; small = matchMedia("(max-width: 56rem)").matches;
    renderer.setPixelRatio(Math.min(devicePixelRatio, small ? 1.5 : 1.75));
    renderer.setSize(width, tall, false);
    camera.aspect = width / tall;
    anchors = chapters.map((s, i) => i ? s.offsetTop + (small ? s.offsetHeight - innerHeight : (s.offsetHeight - innerHeight) / 2) : 0);
    const lens = 2 * Math.tan(camera.fov * Math.PI / 360);
    chapters.forEach((chapter, i) => {
      const view = views[i], words = chapter.firstElementChild, top = i === 0 ? words.offsetHeight + 110 : 16, bottom = i === 0 ? 0 : words.offsetHeight + 30;
      const left = small ? 0 : words.getBoundingClientRect().right + 12, wide = width - left, room = small ? Math.max(tall * .28, innerHeight - top - bottom) : tall;
      // Labels beside the wrong number need extra room on a narrow screen.
      view.far = Math.max(view.span * (small && view.alone ? 1.6 : 1) * tall / wide, view.high * tall / room) / lens;
      view.x = (left + wide / 2) / width - (!small ? .5 : view.alone ? .64 : view.raise ? .42 : .5);
      view.y = small ? (top + room / 2) / tall - .5 : 0;
    });
    wake();
  }
  function wanted() {
    let i = 0;
    while (i < anchors.length - 1 && scrollY >= anchors[i + 1]) i++;
    const next = Math.min(i + 1, anchors.length - 1), t = next === i ? 0 : soft(clamp(((scrollY - anchors[i]) / (anchors[next] - anchors[i]) - .12) / .76));
    const out = {};
    for (const key of ["turn", "tilt", "far", "x", "y", "raise", "cross", "alone", "explore"]) out[key] = mix(views[i][key] || 0, views[next][key] || 0, t);
    ["ax", "ay", "az"].forEach((key, k) => { out[key] = mix(views[i].aim[k], views[next].aim[k], t); });
    return out;
  }

  const point = new THREE.Vector3();
  function pin(tag, on, x, y, z) {
    tag.style.opacity = on > .6 ? 1 : 0;
    if (on < .1) return;
    point.set(x, y, z).applyMatrix4(world.matrixWorld).project(camera);
    tag.style.transform = `translate(${Math.min((point.x + 1) / 2 * width, width - tag.offsetWidth - 12).toFixed(1)}px, ${((1 - point.y) / 2 * tall).toFixed(1)}px) translateY(-50%)`;
  }

  function draw(time) {
    frame = 0;
    began ||= time;
    const dt = Math.min(.12, (time - (last || time - 16)) / 1000), age = calm.matches ? 9 : (time - began) / 1000;
    last = time;
    const ease = rate => calm.matches ? 1 : 1 - Math.exp(-rate * dt), goal = wanted();
    let moving = age < 2.6 ? 1 : 0;
    const go = (from, to, rate) => { const next = mix(from, to, ease(rate)); moving = Math.max(moving, Math.abs(to - next)); return next; };
    for (const key in now) now[key] = go(now[key], goal[key], key === "turn" && age < 2.6 ? 1.9 : 4.2);
    spin = go(spin, spinTo, 9); lean = go(lean, leanTo, 4);

    for (const c of cells) {
      const inCross = c.row === hero.row || c.col === hero.col, keep = c === hero ? 1 : 1 - clamp(inCross ? now.alone : now.cross);
      const drop = clamp((age - .15 - (c.row + c.col) * .07) / .75), fall = (1 - drop) ** 2 * 11;
      const marked = c.button === chosen ? now.explore : 0;
      c.lift = go(c.lift, marked * .55 + (c.button === hover ? .16 : 0), 11);
      const top = c.top * keep;
      if (c.block) { c.block.scale.y = Math.max(.001, top); c.block.visible = keep > .02; }
      c.number.visible = keep > .02;
      if (c.status === "not found") { // nothing holds it up, so it lies on the floor
        c.number.position.y = mix(-.4, .12, keep) + c.lift + fall;
        c.number.rotation.set(-Math.PI / 2, .3, 0);
        continue;
      }
      const tilted = c.status === "rounding";
      // Until the close-up the gap is smaller, or the wrong number would hide the one behind it.
      const rest = top + HALF + c.gap * mix(.45, 1, now.alone) + (tilted ? .1 : 0);
      c.number.position.y = mix(-.4, rest, clamp(keep * 6)) + now.raise * keep + c.lift + fall;
      c.number.rotation.set(0, now.turn * .8 - spin - lean, tilted ? .13 * keep : 0); // the numbers turn to face you
    }
    beads.forEach((bead, i) => bead.scale.setScalar(Math.max(.001, soft(clamp(now.alone * 1.8 - .5 - i * .08)))));
    for (const s of signs) s.material.opacity = 1 - clamp(s.userData.stays ? now.alone * 1.4 : now.cross);

    world.rotation.y = spin + lean;
    const flat = Math.cos(now.tilt) * now.far;
    camera.position.set(now.ax + Math.sin(now.turn) * flat, now.ay + Math.sin(now.tilt) * now.far, now.az + Math.cos(now.turn) * flat);
    camera.lookAt(now.ax, now.ay, now.az);
    camera.setViewOffset(width, tall, -now.x * width, -now.y * tall, width, tall);
    camera.updateMatrixWorld(); world.updateMatrixWorld();
    const p = hero.at.position, near = now.alone;
    pin(tags.printed, near, p.x + 1.1, hero.number.position.y, p.z);
    pin(tags.average, near, p.x + .9, hero.top - .32, p.z + .2);
    const q = cells.find(c => c.row === hero.row && c.col === 3), up = clamp(now.raise / 1.25) * (1 - now.cross);
    pin(tags.number, up, q.at.position.x + 1.35, q.number.position.y, q.at.position.z);
    pin(tags.block, up, q.at.position.x + .9, q.top * .55, q.at.position.z);
    renderer.render(scene, camera);
    stage.dataset.ready = age > 2.6 && moving < .002 ? "still" : "moving";
    if (moving > .0008) wake(); else last = 0;
  }
  // Frames are drawn only while something moves and the scene is on screen.
  wake = () => { if (ready && !frame && !document.hidden && facts.getBoundingClientRect().top > 0) frame = requestAnimationFrame(draw); };

  const ray = new THREE.Raycaster(), spot = new THREE.Vector2(), solids = [];
  world.traverse(x => { if (x.userData.button) solids.push(x); });
  function under(e) {
    spot.set(e.clientX / width * 2 - 1, 1 - e.clientY / tall * 2);
    ray.setFromCamera(spot, camera);
    return ray.intersectObjects(solids).find(hit => hit.object.visible && hit.object.parent.visible)?.object.userData.button || null;
  }
  const canvas = renderer.domElement;
  let grab = null;
  canvas.addEventListener("pointerdown", e => { grab = { x: e.clientX, from: spinTo, far: 0 }; canvas.setPointerCapture(e.pointerId); });
  canvas.addEventListener("pointermove", e => {
    if (grab) { grab.far = Math.max(grab.far, Math.abs(e.clientX - grab.x)); spinTo = grab.from + (e.clientX - grab.x) * .006; wake(); return; }
    if (e.pointerType === "touch") return;
    const found = under(e);
    if (found !== hover) { hover = found; canvas.style.cursor = found ? "pointer" : "grab"; wake(); }
  });
  canvas.addEventListener("pointerup", e => {
    const found = grab && grab.far < 6 && under(e);
    grab = null;
    if (found) { choose(found); if (scrollY < anchors.at(-1) - innerHeight / 2) scrollTo({ top: anchors.at(-1), behavior: calm.matches ? "auto" : "smooth" }); }
  });
  canvas.addEventListener("pointercancel", () => { grab = null; });
  canvas.addEventListener("pointerleave", () => { hover = null; wake(); });
  addEventListener("pointermove", e => { if (e.pointerType === "mouse" && !calm.matches) { leanTo = (e.clientX / width - .5) * .16; wake(); } });
  addEventListener("scroll", () => { spinTo *= .9; wake(); }, { passive: true });
  document.addEventListener("visibilitychange", () => { last = 0; wake(); });
  canvas.addEventListener("webglcontextlost", () => { canvas.remove(); document.documentElement.classList.add("no-3d"); });
  new ResizeObserver(measure).observe(document.body);
  new ResizeObserver(measure).observe(stage);
  // Get the shaders ready first, so the opening move isn't cut short.
  await renderer.compileAsync(scene, camera);
  ready = true;
  measure();
}

// A number as one solid shape, centred on its own middle.
function digits(text) {
  const size = .82, shapes = [];
  let x = 0;
  for (const ch of text) {
    const { w, rings } = DIGITS[ch], points = ring => ring.flatMap((v, i) => i % 2 ? [] : [new THREE.Vector2((v + x) * size, ring[i + 1] * size)]);
    const [outside, ...holes] = rings.map(points), shape = new THREE.Shape(outside);
    shape.holes = holes.map(hole => new THREE.Path(hole));
    shapes.push(shape);
    x += w + .012;
  }
  const shape = new THREE.ExtrudeGeometry(shapes, { depth: .13, bevelEnabled: false });
  shape.center();
  return shape;
}

function print(text, w, h, font, color, align = "center") {
  const canvas = document.createElement("canvas"), k = 200;
  canvas.width = w * k; canvas.height = h * k;
  const pen = canvas.getContext("2d");
  Object.assign(pen, { font, fillStyle: color, textAlign: align, textBaseline: "middle" });
  pen.fillText(text, align === "right" ? canvas.width - 8 : canvas.width / 2, canvas.height * .54);
  const map = new THREE.CanvasTexture(canvas);
  map.colorSpace = THREE.SRGBColorSpace; map.anisotropy = 8;
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({ map, transparent: true, toneMapped: false, depthWrite: false }));
  mesh.rotation.x = -Math.PI / 2; mesh.renderOrder = 2;
  return mesh;
}

// Soft lamps in a pale room, for even light from all sides.
function studio(renderer) {
  const room = new THREE.Scene();
  room.background = new THREE.Color("#c5cad0");
  for (const [x, y, z, w, h, power] of [[0, 9, 0, 9, 9, 2.6], [-9, 4, 3, 5, 8, 4], [9, 3, -4, 3, 9, 3], [0, 3, 10, 12, 2, 1.6]]) {
    const box = new THREE.Mesh(new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({ color: new THREE.Color("#fff").multiplyScalar(power), side: THREE.DoubleSide }));
    box.position.set(x, y, z); box.lookAt(0, 0, 0); room.add(box);
  }
  const maker = new THREE.PMREMGenerator(renderer), map = maker.fromScene(room, .03).texture;
  maker.dispose();
  return map;
}
