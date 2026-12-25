// Hero scene: Earth with the three workers of a check. Decoration only: nothing here is a data display.
// Build:  npm i three@0.188.0 esbuild && npx esbuild src/withdrawal/scene/scene.js --bundle --minify --format=iife --outfile=src/withdrawal/static/scene.js
// land.json holds Natural Earth coastline samples (public domain): latitude, longitude pairs in tenths of a degree.
import { ACESFilmicToneMapping, AdditiveBlending, BackSide, BoxGeometry, CapsuleGeometry, CatmullRomCurve3, CircleGeometry, Color, ConeGeometry, CylinderGeometry, DirectionalLight, ExtrudeGeometry, Group, HemisphereLight, InstancedMesh, Mesh, MeshBasicMaterial, MeshPhysicalMaterial, MeshStandardMaterial, Object3D, PerspectiveCamera, PMREMGenerator, PointLight, Scene, ShaderMaterial, Shape, SphereGeometry, TorusGeometry, TubeGeometry, Vector3, WebGLRenderer } from "three";
import { RoundedBoxGeometry } from "three/examples/jsm/geometries/RoundedBoxGeometry.js";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
import land from "./land.json";

const GREEN = 0x4dae88, MINT = 0x7ff0c3, VIOLET = 0x9b6bff, LILAC = 0xd3bfff;
const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
const at = (lat, lon, r) => { const a = lat * Math.PI / 180, o = lon * Math.PI / 180; return new Vector3(Math.cos(a) * Math.sin(o) * r, Math.sin(a) * r, Math.cos(a) * Math.cos(o) * r); };

function earth() {
  const g = new Group();
  g.add(new Mesh(new SphereGeometry(2, 72, 48), new MeshStandardMaterial({ color: 0x0b1b26, roughness: .55, metalness: .35, envMapIntensity: .5 })));
  const n = land.length / 2, dots = new InstancedMesh(new CircleGeometry(.021, 7), new MeshBasicMaterial({ color: 0xffffff, toneMapped: false }), n), o = new Object3D(), c = new Color();
  for (let i = 0; i < n; i++) {
    o.position.copy(at(land[i * 2] / 10, land[i * 2 + 1] / 10, 2.012)); o.lookAt(o.position.clone().multiplyScalar(2)); o.updateMatrix(); dots.setMatrixAt(i, o.matrix);
    dots.setColorAt(i, c.setHex(MINT).multiplyScalar(.28 + ((i * 37) % 100) / 100 * .5));
  }
  g.add(dots); g.userData.pulses = [];
  // Lagos, London, New York, Singapore, Sao Paulo, Nairobi, Tokyo, Mumbai
  const P = [[6.5, 3.4], [51.5, 0], [40.7, -74], [1.3, 103.8], [-23.5, -46.6], [-1.3, 36.8], [35.7, 139.7], [19, 72.8]];
  for (const [a, b] of [[0, 1], [0, 7], [1, 2], [2, 4], [0, 4], [7, 3], [3, 6], [5, 1], [5, 3]]) {
    const A = at(...P[a], 2.01), B = at(...P[b], 2.01), h = 2.05 + A.distanceTo(B) * .27;
    const curve = new CatmullRomCurve3(Array.from({ length: 13 }, (_, i) => { const t = i / 12; return A.clone().lerp(B, t).normalize().multiplyScalar(2.01 + (h - 2.01) * Math.sin(t * Math.PI)); }));
    g.add(new Mesh(new TubeGeometry(curve, 44, .0065, 5), new MeshBasicMaterial({ color: VIOLET, transparent: true, opacity: .6 })));
    const p = new Mesh(new SphereGeometry(.032, 12, 12), new MeshBasicMaterial({ color: LILAC, toneMapped: false })); p.userData = { curve, off: a * .31 + b * .17 }; g.add(p); g.userData.pulses.push(p);
  }
  return g;
}

const halo = () => new Mesh(new SphereGeometry(2.42, 64, 48), new ShaderMaterial({
  side: BackSide, transparent: true, depthWrite: false, blending: AdditiveBlending,
  vertexShader: "varying vec3 n;varying vec3 v;void main(){n=normalize(normalMatrix*normal);vec4 p=modelViewMatrix*vec4(position,1.);v=normalize(-p.xyz);gl_Position=projectionMatrix*p;}",
  fragmentShader: "varying vec3 n;varying vec3 v;void main(){float f=clamp(-dot(n,v),0.,1.);float g=pow(f,2.6)*1.9;gl_FragColor=vec4(mix(vec3(.42,.24,1.),vec3(.3,.85,.68),clamp(n.y*.5+.5,0.,1.))*g,g);}" }));

function robot(kind) {
  const tint = { agent: GREEN, gate: 0xdfe7e4, futureagi: VIOLET }[kind], glow = { agent: MINT, gate: 0xffffff, futureagi: LILAC }[kind];
  const shell = new MeshPhysicalMaterial({ color: tint, roughness: .28, metalness: .12, clearcoat: 1, clearcoatRoughness: .15 });
  const white = new MeshPhysicalMaterial({ color: 0xf1f4f3, roughness: .3, clearcoat: .8 }), dark = new MeshPhysicalMaterial({ color: 0x0a1014, roughness: .1, metalness: .4, clearcoat: 1 });
  const metal = new MeshStandardMaterial({ color: 0x8b9a9c, roughness: .35, metalness: .9 }), light = new MeshBasicMaterial({ color: glow, toneMapped: false });
  const r = new Group(), head = new Group(), add = (p, geo, mat, x = 0, y = 0, z = 0) => { const m = new Mesh(geo, mat); m.position.set(x, y, z); p.add(m); return m; };
  add(head, new RoundedBoxGeometry(.66, .5, .54, 6, .19), white);
  add(head, new RoundedBoxGeometry(.54, .32, .12, 5, .06), dark, 0, 0, .235);
  const eyes = [-.12, .12].map(x => add(head, new CapsuleGeometry(.034, .055, 6, 14), light, x, .015, .3));
  for (const s of [-1, 1]) { const e = add(head, new CylinderGeometry(.1, .1, .08, 24), shell, s * .355, 0, 0); e.rotation.z = Math.PI / 2; }
  add(head, new CylinderGeometry(.012, .012, .16, 8), metal, 0, .32, 0); add(head, new SphereGeometry(.042, 16, 16), light, 0, .42, 0);
  head.position.y = .5; r.add(head);
  add(r, new CylinderGeometry(.09, .11, .1, 20), metal, 0, .2, 0);
  const body = add(r, new SphereGeometry(.34, 40, 32), shell, 0, -.08, 0); body.scale.set(1, 1.06, .86);
  add(r, new TorusGeometry(.105, .018, 12, 32), metal, 0, -.02, .283); add(r, new CircleGeometry(.09, 32), light, 0, -.02, .296);
  add(r, new CylinderGeometry(.17, .11, .1, 28), metal, 0, -.43, 0);
  const jet = add(r, new ConeGeometry(.1, .3, 28, 8, true), new ShaderMaterial({ transparent: true, depthWrite: false, blending: AdditiveBlending, uniforms: { c: { value: new Color(kind === "gate" ? MINT : tint) } }, vertexShader: "varying float h;void main(){h=uv.y;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}", fragmentShader: "uniform vec3 c;varying float h;void main(){gl_FragColor=vec4(c*1.8,pow(1.-h,1.6)*.85);}" }), 0, -.62, 0); jet.rotation.x = Math.PI;
  const arm = s => { const a = new Group(); a.position.set(s * .37, .06, 0); add(a, new SphereGeometry(.085, 20, 20), metal); const l = add(a, new CapsuleGeometry(.056, .2, 8, 16), white, s * .06, -.16, .05); l.rotation.z = s * .3; add(a, new SphereGeometry(.078, 20, 20), shell, s * .11, -.32, .09); r.add(a); return a; };
  arm(-1); const right = arm(1), tool = new Group(); tool.position.set(.13, -.34, .2); right.add(tool); right.rotation.x = -1; tool.rotation.x = 1;
  if (kind === "agent") {
    add(tool, new TorusGeometry(.15, .025, 14, 40), metal, 0, .24, 0); add(tool, new CylinderGeometry(.022, .028, .2, 12), dark, 0, 0, 0);
    add(tool, new CircleGeometry(.14, 36), new MeshPhysicalMaterial({ color: 0xbffbe4, transparent: true, opacity: .32, roughness: .05 }), 0, .24, 0);
  } else if (kind === "gate") {
    const s = new Shape(); s.moveTo(0, .24); s.lineTo(.2, .16); s.lineTo(.2, -.02); s.quadraticCurveTo(.19, -.17, 0, -.27); s.quadraticCurveTo(-.19, -.17, -.2, -.02); s.lineTo(-.2, .16); s.closePath();
    const q = new ExtrudeGeometry(s, { depth: .04, bevelEnabled: true, bevelSize: .02, bevelThickness: .02, bevelSegments: 4 }); add(tool, q, new MeshPhysicalMaterial({ color: GREEN, roughness: .25, metalness: .3, clearcoat: 1 }), 0, .08, 0);
    const k1 = add(tool, new BoxGeometry(.035, .1, .02), light, -.045, .05, .075), k2 = add(tool, new BoxGeometry(.035, .19, .02), light, .035, .085, .075); k1.rotation.z = .8; k2.rotation.z = -.65;
  } else {
    add(tool, new RoundedBoxGeometry(.32, .42, .035, 4, .03), dark, 0, .1, 0);
    [[.2, MINT], [.13, LILAC], [.22, MINT], [.09, 0xff7d92]].forEach(([w, c], i) => add(tool, new BoxGeometry(w, .03, .01), new MeshBasicMaterial({ color: c }), -.12 + w / 2, .23 - i * .085, .022));
  }
  r.userData = { head, eyes, jet }; return r;
}

function studio(renderer, scene) {
  renderer.toneMapping = ACESFilmicToneMapping; renderer.toneMappingExposure = 1.05;
  scene.environment = new PMREMGenerator(renderer).fromScene(new RoomEnvironment(), .04).texture; scene.environmentIntensity = .55;
  scene.add(new HemisphereLight(0xdfe9ff, 0x1a1030, .7)); const key = new DirectionalLight(0xffffff, 2.2); key.position.set(-3, 4, 6); scene.add(key);
  const rim = new PointLight(VIOLET, 60, 20); rim.position.set(4, 1.5, -2.5); scene.add(rim);
}

function start(canvas) {
  let renderer; try { renderer = new WebGLRenderer({ canvas, antialias: true, alpha: true }); } catch { canvas.hidden = true; return; }
  const scene = new Scene(), cam = new PerspectiveCamera(32, 1, .1, 60), world = new Group(), globe = earth(); studio(renderer, scene);
  globe.rotation.set(.12, -.1, 0); world.add(globe, halo()); scene.add(world);
  const crew = [["agent", [-1.72, -1.02, 1.75], .92, .32], ["gate", [1.75, 1.35, 1.2], .74, -.42], ["futureagi", [1.68, -1.2, 1.7], .86, -.38]].map(([k, p, s, yaw], i) => { const r = robot(k); r.position.set(...p); r.scale.setScalar(s); r.userData = { ...r.userData, p, yaw, i }; world.add(r); return r; });
  const look = { x: 0, y: 0 }; let on = true, raf = 0;
  addEventListener("pointermove", e => { look.x = e.clientX / innerWidth - .5; look.y = e.clientY / innerHeight - .5; }, { passive: true });
  function size() { const b = canvas.getBoundingClientRect(); if (!b.width) return; renderer.setPixelRatio(Math.min(devicePixelRatio || 1, 1.75)); renderer.setSize(b.width, b.height, false); cam.aspect = b.width / b.height; cam.position.set(0, .05, Math.max(10.4, 9.8 / cam.aspect)); cam.lookAt(0, 0, 0); cam.updateProjectionMatrix(); if (still) draw(2000); }
  function draw(ms) {
    const t = ms / 1000; globe.rotation.y = -.45 + t * .05;
    for (const p of globe.userData.pulses) p.position.copy(p.userData.curve.getPointAt((t * .16 + p.userData.off) % 1));
    for (const r of crew) {
      const u = r.userData, q = t * .8 + u.i * 2.1; r.position.set(u.p[0] + Math.sin(q * .6) * .06, u.p[1] + Math.sin(q) * .09, u.p[2]); r.rotation.set(Math.sin(q * .7) * .04, u.yaw + Math.sin(q * .5) * .1, Math.sin(q * .9) * .05);
      u.head.rotation.y += (look.x * .9 - u.yaw * .4 - u.head.rotation.y) * .06; u.head.rotation.x += (look.y * .5 - u.head.rotation.x) * .06;
      const blink = (t + u.i * 1.3) % 4.2 < .12 ? .1 : 1; u.eyes.forEach(e => e.scale.y = blink); u.jet.scale.y = 1 + Math.sin(t * 13 + u.i) * .14;
    }
    renderer.render(scene, cam);
  }
  const loop = ms => { raf = 0; draw(ms); if (on) raf = requestAnimationFrame(loop); };
  new ResizeObserver(size).observe(canvas); size();
  if (still) return;
  const wake = () => { if (on && !raf && !document.hidden) raf = requestAnimationFrame(loop); };
  new IntersectionObserver(([e]) => { on = e.isIntersecting; wake(); }).observe(canvas); document.addEventListener("visibilitychange", wake); wake();
}

// Used once, offline, to render the small robot pictures in static/ with the same models.
window.__portrait = (canvas, kind) => {
  const renderer = new WebGLRenderer({ canvas, antialias: true, alpha: true, preserveDrawingBuffer: true }), scene = new Scene(), cam = new PerspectiveCamera(27, 1, .1, 30); studio(renderer, scene);
  renderer.setSize(480, 480, false); const r = robot(kind); r.rotation.y = -.25; scene.add(r); cam.position.set(.03, .1, 4.3); cam.lookAt(.03, .02, 0); renderer.render(scene, cam);
};
const c = document.getElementById("earth"); if (c) start(c);
