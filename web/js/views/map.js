"use strict";
/* Plimsoll Portal - view: map (warehouse digital map, M1 slice 1, 11 Dec 2026)

   The approved Harbourline Sydney DC layout in 3D, coloured by LIVE stock.
   Layout: data/layout.json, generated from layout/harbourline-sydney-lab/*.csv
   (scripts/layout-json.py). Stock and capacity: Core's /api/stock and
   /api/locations, the same calls every other view makes.

   Most of the layout is live in Core (migrations 005 and 006). What is not -
   QC, returns and quarantine, which wait for stock status - is drawn as PLANNED,
   and the map says so rather than showing empty bays that could be used.

   three.js r128 is self-hosted in vendor/three (MIT) and loaded only when this
   view opens, so the other views stay as light as they were. It uses no eval,
   so script-src 'self' is unchanged. One renderer lives for the whole session:
   a quiet refresh repaints the view's HTML, the canvas is re-attached, and only
   the colours change.
*/

const MAP = { scene: null, layout: null, live: {}, building: null };

const loadScript = src => new Promise((ok, fail) => {
  if (document.querySelector(`script[src="${src}"]`)) return ok();
  const s = document.createElement("script"); s.src = src; s.onload = ok; s.onerror = () => fail(new Error(`${src} did not load`));
  document.head.append(s);
});
const mapLayout = async () => {
  if (MAP.layout) return MAP.layout;
  const r = await fetch("data/layout.json", { cache: "no-cache" });
  if (!r.ok) throw new Error(`Layout file: ${r.status}`);
  return (MAP.layout = await r.json());
};

views.map = {
  title: "Map", sub: "Harbourline Sydney DC, live stock in 3D",
  async load() {
    const [stock, locs, layout] = await Promise.all([get("/api/stock"), locList(), mapLayout()]);
    return { stock, locs, layout };
  },
  paint(d) {
    const slots = d.layout.racks.reduce((n, r) => n + r.bays * r.levels, 0) + d.layout.floor.length;
    const live = d.locs.length, held = new Set(d.stock.lines.filter(l => l.qty > 0).map(l => l.location)).size;
    // Planned = drawn from the layout but not (yet) a location in Core.
    const codes = new Set(d.locs.map(l => l.code)), kept = new Set(d.layout.existing.map(e => e.slot_it_occupies));
    const pad = n => String(n).padStart(2, "0");
    let inCore = 0;
    for (const r of d.layout.racks) for (let b = 1; b <= r.bays; b++) for (let l = 1; l <= r.levels; l++) {
      const f = `WH01-${r.aisle}-${r.rack}-B${pad(b)}-L${pad(l)}`; if (codes.has(f) || kept.has(f)) inCore++; }
    for (const f of d.layout.floor) if (codes.has(f.code) || kept.has(f.code)) inCore++;
    const planned = slots - inCore;
    return `<section class="map-wrap">
      <div class="map-stage" id="map-stage">
        <div class="map-msg" id="map-msg">Loading the building…</div>
        <div class="map-bar">
          <div class="seg sm" role="group" aria-label="Camera views">
            ${[["overview", "Whole site"], ["racking", "Pallet racking"], ["pick", "Pick faces"], ["docks", "Docks"], ["top", "Plan"]]
              .map(([k, l]) => `<button type="button" data-mapview="${k}" aria-selected="${(ui.mapView || "overview") === k}">${l}</button>`).join("")}
          </div>
        </div>
        <aside class="map-info" id="map-info" hidden aria-live="polite"></aside>
      </div>
      <ul class="map-key" aria-label="Map key">
        <li><i class="k-empty"></i>Empty, ready for putaway</li>
        <li><i class="k-held"></i>Holding stock</li>
        <li><i class="k-near"></i>80% full or more</li>
        <li><i class="k-full"></i>Full</li>
        <li><i class="k-plan"></i>Planned, not yet in Plimsoll</li>
      </ul>
      <p class="map-note">${fmt(live)} live locations, ${fmt(held)} holding stock, coloured from Core on every refresh.${planned ? `
        ${fmt(planned)} more are planned in the layout and not yet in Plimsoll: QC, returns and quarantine wait for stock status, so nothing can be picked from them by mistake.` : ""} Click any bay.</p>
    </section>`;
  },
  after(d) {
    MAP.live = liveByCode(d);
    const host = $("#map-stage");
    if (MAP.scene) { MAP.scene.attach(host); MAP.scene.paint(MAP.live); return; }
    if (MAP.building) return void MAP.building.then(s => { if (s) { s.attach($("#map-stage")); s.paint(MAP.live); } });
    MAP.building = (async () => {
      try {
        await loadScript("vendor/three/three.min.js"); await loadScript("vendor/three/OrbitControls.js");
        await document.fonts.load('700 100px "Barlow Semi Condensed"').catch(() => {});
        const probe = document.createElement("canvas");
        if (!(probe.getContext("webgl") || probe.getContext("experimental-webgl"))) throw new Error("This browser has WebGL turned off, so the 3D map can't draw. The Stock view lists the same locations.");
        MAP.scene = buildMap(d.layout);
        const h = $("#map-stage"); if (h) { MAP.scene.attach(h); MAP.scene.paint(MAP.live); }
        return MAP.scene;
      } catch (e) {
        const m = $("#map-msg"); if (m) { m.textContent = e.message; m.classList.add("bad"); }
        MAP.building = null; return null;
      }
    })();
  },
};

// Live state per location code: capacity from /api/locations, lines from /api/stock.
function liveByCode(d) {
  const by = {};
  for (const l of d.locs) by[l.code] = { code: l.code, zone: l.zone, capacity: l.capacity, dg: l.dg_class, lines: [], held: 0 };
  for (const s of d.stock.lines) { const b = by[s.location]; if (b && s.qty > 0) { b.lines.push(s); b.held += s.qty; } }
  return by;
}

// opts (the signed-out landing page reuses this scene):
//   active()  - while it returns true the scene draws; default: the Map view is open
//   auto      - slow auto-orbit, no zoom or pan, no clicks: a picture, not a tool
//   view      - starting camera preset
function buildMap(L, opts = {}) {
  const active = opts.active || (() => current === "map");
  const T = window.THREE, W = +L.warehouse.width_m, D = +L.warehouse.depth_m;
  const X = x => x - W / 2, Z = y => y - D / 2;
  const types = Object.fromEntries(L.types.map(t => [t.code, t]));
  const kept = {}; for (const e of L.existing) kept[e.slot_it_occupies] = e.code_kept;

  const renderer = new T.WebGLRenderer({ antialias: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.shadowMap.enabled = true; renderer.shadowMap.type = T.PCFSoftShadowMap;
  renderer.outputEncoding = T.LinearEncoding; renderer.toneMapping = T.NoToneMapping;   // colours render as written
  const scene = new T.Scene(); scene.background = new T.Color(0x081419);
  const camera = new T.PerspectiveCamera(42, 1, 0.5, 400);
  const controls = new T.OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true; controls.maxPolarAngle = Math.PI * 0.47; controls.minDistance = 6; controls.maxDistance = 140;
  if (opts.auto) { controls.autoRotate = !matchMedia("(prefers-reduced-motion: reduce)").matches; controls.autoRotateSpeed = 0.45; controls.enableZoom = false; controls.enablePan = false; }
  scene.add(new T.HemisphereLight(0xd6ecff, 0x16262c, 0.62));
  const sun = new T.DirectionalLight(0xfff4e6, 0.75); sun.position.set(-30, 60, 40); sun.castShadow = true;
  Object.assign(sun.shadow.camera, { left: -50, right: 50, top: 40, bottom: -40, far: 160 }); sun.shadow.mapSize.set(2048, 2048); sun.shadow.bias = -0.0005;
  scene.add(sun);
  for (const [x, y] of [[20, 26], [56, 24]]) { const p = new T.PointLight(0xdff2ff, 0.5, 60); p.position.set(X(x), 9, Z(y)); scene.add(p); }

  const M = c => new T.MeshStandardMaterial({ color: c, roughness: 0.7, metalness: 0.1 });
  const box = (w, h, d, mat, x, y, z, cast = true) => { const m = new T.Mesh(new T.BoxGeometry(w, h, d), mat); m.position.set(x, y, z); m.castShadow = cast; m.receiveShadow = true; scene.add(m); return m; };
  const flat = (w, h, mat, x, y, z) => { const m = new T.Mesh(new T.PlaneGeometry(w, h), mat); m.rotation.x = -Math.PI / 2; m.position.set(x, y, z); m.receiveShadow = true; scene.add(m); return m; };
  const tex = (draw, w, h) => { const c = document.createElement("canvas"); c.width = w; c.height = h; draw(c.getContext("2d"), w, h); const t = new T.CanvasTexture(c); t.anisotropy = 4; return t; };
  const decal = (text, x, z, w, h, color = "rgba(234,243,244,.78)") => {
    const t = tex((g, cw, ch) => { let s = 120; g.font = `700 ${s}px "Barlow Semi Condensed", sans-serif`; const mw = g.measureText(text).width; if (mw > cw * 0.92) g.font = `700 ${Math.floor(s * cw * 0.92 / mw)}px "Barlow Semi Condensed", sans-serif`;
      g.fillStyle = color; g.textAlign = "center"; g.textBaseline = "middle"; g.fillText(text, cw / 2, ch / 2); }, 1024, 256);
    const m = flat(w, h, new T.MeshBasicMaterial({ map: t, transparent: true, depthWrite: false }), x, 0.03, z); return m;
  };
  const sign = (text, x, y, z, w) => {
    const t = tex((g, cw, ch) => { g.fillStyle = "#0f2a33"; g.fillRect(0, 0, cw, ch); g.fillStyle = "#eaf3f4"; g.font = '700 150px "Barlow Semi Condensed", sans-serif'; g.textAlign = "center"; g.textBaseline = "middle"; g.fillText(text, cw / 2, ch / 2 + 6); }, 512, 256);
    const s = new T.Sprite(new T.SpriteMaterial({ map: t })); s.scale.set(w, w / 2, 1); s.position.set(x, y, z); scene.add(s);
  };

  // ground, slab, walls (north wall cut to door height), trailers
  flat(W + 40, 26, M(0x141c20), 0, -0.02, -D / 2 - 13);
  flat(W, D, new T.MeshStandardMaterial({ color: 0x283237, roughness: 0.55, metalness: 0.15 }), 0, 0, 0);
  const wall = M(0x3d4a50), door = M(0x1b2529);
  let cur = 0;
  for (const d of L.areas.filter(a => a.type.endsWith("DOCK")).concat([{ x_m: W, w_m: 0 }])) {
    if (+d.x_m > cur) box(+d.x_m - cur, 4.6, 0.3, wall, X((cur + +d.x_m) / 2), 2.3, Z(0) - 0.15);
    if (+d.w_m) { box(+d.w_m, 1.2, 0.3, wall, X(+d.x_m + d.w_m / 2), 4.0, Z(0) - 0.15); box(+d.w_m, 3.4, 0.12, door, X(+d.x_m + d.w_m / 2), 1.7, Z(0) - 0.2); cur = +d.x_m + +d.w_m; }
  }
  box(0.3, 0.5, D, wall, X(0) - 0.15, 0.25, 0); box(0.3, 0.5, D, wall, X(W) + 0.15, 0.25, 0); box(W, 0.5, 0.3, wall, 0, 0.25, Z(D) + 0.15);
  const trailer = (dx, stripe) => { box(2.5, 2.9, 13.6, M(0xe9eef0), X(dx), 2.55, Z(0) - 7.4); box(2.52, 0.35, 13.62, M(stripe), X(dx), 1.7, Z(0) - 7.4); box(2.5, 3.0, 2.6, M(0x26343a), X(dx), 1.9, Z(0) - 15.7); };
  trailer(5.5, 0x0f766e); trailer(56.5, 0xff8a4c); trailer(61.5, 0xff8a4c);

  // areas: tinted floor, yellow tape, a name on the floor
  const tint = { STAGING: 0x2b6fc0, QC: 0x5b7c99, PACKING: 0x5b7c99, DESPATCH_STAGING: 0xdf7330, RACKING: 0x2463b0, BULK: 0xad84e4, REPLENISHMENT: 0xf2c230, PICK: 0x149c84, RETURNS: 0x6b7fd6, QUARANTINE: 0xc2304a, HAZARDOUS: 0xff9f1c };
  const tapeM = new T.MeshBasicMaterial({ color: 0xf2c230 });
  const tape = (x, y, w, h, m = tapeM, t = 0.1) => { for (const [a, b, c, d] of [[x, y, w, t], [x, y + h - t, w, t], [x, y, t, h], [x + w - t, y, t, h]]) flat(c, d, m, X(a + c / 2), 0.015, Z(b + d / 2)); };
  const arrow = new T.Shape([[0, 0.5], [1.8, 0.5], [1.8, 1.1], [3, 0], [1.8, -1.1], [1.8, -0.5], [0, -0.5]].map(([a, b]) => new T.Vector2(a, b)));
  for (const a of L.areas) {
    const x = +a.x_m, y = +a.y_m, w = +a.w_m, h = +a.h_m;
    if (a.type.endsWith("DOCK")) continue;
    if (a.type === "WALKWAY") { flat(w, h, new T.MeshStandardMaterial({ color: 0x2f8f4e, transparent: true, opacity: 0.55 }), X(x + w / 2), 0.01, Z(y + h / 2)); continue; }
    if (a.type === "FORKLIFT_ROUTE") {
      for (let i = x + 4; i < x + w - 3; i += 9) { const m = new T.Mesh(new T.ShapeGeometry(arrow), new T.MeshBasicMaterial({ color: 0xeaf3f4, transparent: true, opacity: 0.45 })); m.rotation.x = -Math.PI / 2; m.rotation.z = a.restrictions.includes("westbound") ? Math.PI : 0; m.position.set(X(i), 0.02, Z(y + h / 2)); scene.add(m); }
      continue;
    }
    flat(w, h, new T.MeshStandardMaterial({ color: tint[a.type] || 0x31565f, transparent: true, opacity: a.type === "RACKING" || a.type === "PICK" ? 0.16 : 0.3 }), X(x + w / 2), 0.01, Z(y + h / 2));
    tape(x, y, w, h);
    const long = h > w * 2.5, lw = long ? Math.min(h * 0.9, w * 3.6) : Math.min(w * 0.9, 14);
    const d = decal(a.name, X(x + w / 2), Z(y + (long ? h / 2 : Math.min(2.2, h / 2))), lw, long ? lw / 4 : 3.4);
    if (long) d.rotation.z = Math.PI / 2;
    if (a.type === "QUARANTINE" || a.type === "HAZARDOUS") {
      const c = a.type === "QUARANTINE" ? 0xc2304a : 0xff9f1c, cage = new T.Mesh(new T.BoxGeometry(w, 2.6, h), new T.MeshBasicMaterial({ color: c, wireframe: true, transparent: true, opacity: 0.35 }));
      cage.position.set(X(x + w / 2), 1.3, Z(y + h / 2)); scene.add(cage);
    }
  }

  // slots: every location in the layout, with the code it will have
  const slots = [];
  const upr = M(0x2463b0), beam = M(0xe8742a), shelfUp = M(0x149c84), shelf = M(0x6f858b);
  for (const r of L.racks) {
    const x = +r.x_m, y = +r.y_m, dep = +r.depth_m, bw = +r.bay_width_m, bays = +r.bays, lev = +r.levels, pallet = r.location_type === "PALLET_RACK";
    const hgt = pallet ? 6.4 : 2.3, step = pallet ? 1.65 : 0.8, cx = X(x + dep / 2);
    for (let b = 0; b <= bays; b++) {
      for (const ox of [0.05, dep - 0.05]) box(0.09, hgt, 0.09, pallet ? upr : shelfUp, X(x + ox), hgt / 2, Z(y + b * bw));
      if (pallet) for (let h = 0.3; h < hgt; h += 1.2) { box(dep, 0.04, 0.04, upr, cx, h, Z(y + b * bw), false); const br = new T.Mesh(new T.BoxGeometry(0.035, 1.35, 0.035), upr); br.position.set(cx, h + 0.6, Z(y + b * bw)); br.rotation.z = (h / 1.2) % 2 < 1 ? 0.7 : -0.7; scene.add(br); }
    }
    for (let l = 1; l <= lev; l++) {
      const ly = pallet ? (l - 1) * step : 0.12 + (l - 1) * step;
      if (pallet && l > 1) for (const ox of [0.05, dep - 0.05]) box(0.08, 0.14, bays * bw, beam, X(x + ox), ly, Z(y + bays * bw / 2), false);
      if (!pallet) box(dep, 0.04, bays * bw, shelf, cx, ly, Z(y + bays * bw / 2), false);
      for (let b = 0; b < bays; b++) {
        const full = `WH01-${r.aisle}-${r.rack}-B${String(b + 1).padStart(2, "0")}-L${String(l).padStart(2, "0")}`;
        slots.push({ full, code: kept[full] || full, type: r.location_type, short: `${r.aisle}-${String(b + 1).padStart(2, "0")}-${l}`, aisle: r.aisle, rack: r.rack, bay: b + 1, level: l,
          cx, cy: (pallet ? ly + (l > 1 ? 0.07 : 0) : ly + 0.02) + step * 0.45, cz: Z(y + (b + 0.5) * bw), w: dep * 0.9, h: step * 0.82, d: bw * 0.9 });
      }
    }
    if (r.rack === "R01") sign(r.aisle, X(x + dep + (pallet ? 1.7 : 1.0)), pallet ? 7.3 : 3.3, Z(y - 0.6), pallet ? 2.4 : 1.6);
  }
  const laneM = new T.MeshBasicMaterial({ color: 0xeaf3f4, transparent: true, opacity: 0.5 });
  for (const f of L.floor) {
    const x = +f.x_m, y = +f.y_m, w = +f.w_m, h = +f.h_m;
    tape(x + 0.2, y + 0.2, w - 0.4, h - 0.4, laneM, 0.07);
    decal(f.code.slice(5), X(x + w / 2), Z(y + h - 0.9), Math.min(w, 4), 1.0, "rgba(234,243,244,.6)");
    slots.push({ full: f.code, code: kept[f.code] || f.code, type: f.location_type, short: f.code.slice(5), cx: X(x + w / 2), cy: 0.6, cz: Z(y + h / 2), w: w - 0.5, h: 1.2, d: h - 0.5 });
  }

  // one instanced box per slot: its colour is its state; it is also what a click hits
  const geo = new T.BoxGeometry(1, 1, 1);
  const cells = new T.InstancedMesh(geo, new T.MeshStandardMaterial({ transparent: true, opacity: 0.55, roughness: 0.6, depthWrite: false }), slots.length);
  const mtx = new T.Matrix4(), q = new T.Quaternion();
  slots.forEach((s, i) => { mtx.compose(new T.Vector3(s.cx, s.cy, s.cz), q, new T.Vector3(s.w, s.h, s.d)); cells.setMatrixAt(i, mtx); });
  scene.add(cells);
  const sel = new T.LineSegments(new T.EdgesGeometry(geo), new T.LineBasicMaterial({ color: 0x2dd4bf })); sel.visible = false; scene.add(sel);
  const hov = new T.LineSegments(new T.EdgesGeometry(geo), new T.LineBasicMaterial({ color: 0x7ee8d8 })); hov.visible = false; scene.add(hov);
  const place = (o, s) => { o.position.set(s.cx, s.cy, s.cz); o.scale.set(s.w + 0.06, s.h + 0.06, s.d + 0.06); o.visible = true; };

  // the brief's colours: green empty, blue holding, orange near capacity, red full; planned = faint grey
  const C = { empty: new T.Color(0x22c55e), held: new T.Color(0x3b82f6), near: new T.Color(0xf59e0b), full: new T.Color(0xef4444), plan: new T.Color(0x3a4c54) };
  const stateOf = (s, live) => { const v = s.code && live[s.code]; if (!v) return "plan"; const p = v.capacity ? v.held / v.capacity : 0; return p >= 1 ? "full" : p >= 0.8 ? "near" : v.held > 0 ? "held" : "empty"; };
  let live = {}, selected = null;
  const paint = (l) => {
    live = l || {};
    slots.forEach((s, i) => { s.state = stateOf(s, live); const show = s.state !== "plan"; mtx.compose(new T.Vector3(s.cx, s.cy, s.cz), q, new T.Vector3(s.w, show ? s.h : 0.04, s.d)); if (!show) mtx.setPosition(s.cx, s.cy - s.h / 2 + 0.02, s.cz); cells.setMatrixAt(i, mtx); cells.setColorAt(i, C[s.state]); });
    cells.instanceMatrix.needsUpdate = true; if (cells.instanceColor) cells.instanceColor.needsUpdate = true;
    if (selected) show(selected);
  };

  // the side panel: live numbers for live locations, plain truth for planned ones
  const show = (s) => {
    selected = s; place(sel, s);
    const el = $("#map-info"); if (!el) return;
    const t = types[s.type] || {}, v = s.code && live[s.code];
    const where = s.aisle ? `<dt>Aisle, rack</dt><dd>${esc(s.aisle)}, ${esc(s.rack)}</dd><dt>Bay, level</dt><dd>${s.bay}, ${s.level}</dd>` : "";
    const body = v ? (() => {
      const p = v.capacity ? Math.min(100, v.held / v.capacity * 100) : 0;
      return `<dl>${where}${v.dg ? `<dt>Accepts</dt><dd>Class ${esc(v.dg)} dangerous goods only</dd>` : ""}<dt>Capacity</dt><dd>${fmt(v.capacity)} units</dd><dt>Holds</dt><dd>${fmt(v.held)}, ${fmt(Math.max(0, v.capacity - v.held))} free</dd></dl>
        <div class="progress load bar-${p >= 100 ? "bad" : p >= 80 ? "warn" : "teal"}" role="progressbar" aria-label="${esc(v.code)} fill" aria-valuenow="${Math.round(p)}" aria-valuemin="0" aria-valuemax="100"><span style="width:${p}%"></span></div>
        ${v.lines.length ? `<ul>${v.lines.map(l => `<li><span class="sku">${esc(l.sku)}</span><b>${fmt(l.qty)}</b></li>`).join("")}</ul>` : `<p class="hint">Empty. Free for ${v.dg ? `class ${esc(v.dg)} goods` : "putaway"}.</p>`}
        <button type="button" class="btn btn-secondary btn-sm" data-mapstock="${esc(v.code)}">${ic("stock")}Show in Stock</button>`;
    })() : `<dl>${where}<dt>Type</dt><dd>${esc(t.name || s.type)}</dd><dt>Planned capacity</dt><dd>${fmt(+t.capacity_units)} units</dd></dl>
        <p class="hint">Planned in the approved layout, not yet a location in Plimsoll. Hold areas (QC, returns, quarantine) go live with stock status, so nothing is picked from them by mistake.</p>`;
    el.innerHTML = `<button type="button" class="icon-btn map-x" aria-label="Close">${ic("x")}</button>
      <h2>${esc(v ? v.code : s.short)}</h2><p class="sub">${esc(s.full)}${v && v.code !== s.full ? " · today's code kept" : ""}</p>${body}`;
    el.hidden = false;
  };

  // picking, camera presets, the frame loop
  const ray = new T.Raycaster(), ptr = new T.Vector2(), cvs = renderer.domElement;
  const hit = e => { const r = cvs.getBoundingClientRect(); ptr.set((e.clientX - r.left) / r.width * 2 - 1, -(e.clientY - r.top) / r.height * 2 + 1); ray.setFromCamera(ptr, camera); const h = ray.intersectObject(cells)[0]; return h ? slots[h.instanceId] : null; };
  cvs.addEventListener("pointermove", e => { if (e.pointerType !== "mouse" || opts.auto) return; const s = hit(e); if (s) place(hov, s); else hov.visible = false; cvs.style.cursor = s ? "pointer" : "grab"; });
  let down = null;
  cvs.addEventListener("pointerdown", e => { down = [e.clientX, e.clientY]; });
  if (!opts.auto) cvs.addEventListener("pointerup", e => { if (down && Math.hypot(e.clientX - down[0], e.clientY - down[1]) < 6) { const s = hit(e); if (s) show(s); } });
  const V = { overview: [[42, 46, 52], [0, 0, 2]], racking: [[X(10), 9, Z(44)], [X(14), 2, Z(24)]], pick: [[X(70), 6, Z(36)], [X(55), 1, Z(22)]], docks: [[X(36), 34, Z(40)], [X(36), 0, Z(3)]], top: [[0, 88, 0.1], [0, 0, 0]], hero: [[34, 26, 40], [-2, 0, 1]] };
  let anim = null;
  const go = (k, now) => { const [p, t] = V[k] || V.overview; if (now) { camera.position.set(...p); controls.target.set(...t); return; }
    anim = { p0: camera.position.clone(), t0: controls.target.clone(), p1: new T.Vector3(...p), t1: new T.Vector3(...t), s: performance.now() }; };
  go(opts.view || ui.mapView || "overview", true);
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  let running = false;
  const size = () => { const h = cvs.parentElement; if (!h) return; renderer.setSize(h.clientWidth, h.clientHeight, false); camera.aspect = h.clientWidth / Math.max(1, h.clientHeight); camera.updateProjectionMatrix(); };
  const ro = new ResizeObserver(size);
  const tick = now => {
    if (!active() || !cvs.isConnected) { running = false; return; }   // paused when not on screen
    if (anim) { const k = reduce ? 1 : Math.min(1, (now - anim.s) / 900), e = k < .5 ? 2 * k * k : 1 - (-2 * k + 2) ** 2 / 2;
      camera.position.lerpVectors(anim.p0, anim.p1, e); controls.target.lerpVectors(anim.t0, anim.t1, e); if (k === 1) anim = null; }
    controls.update(); renderer.render(scene, camera); requestAnimationFrame(tick);
  };
  return {
    go, paint,
    attach(host) {
      if (!host) return;
      host.prepend(cvs); ro.disconnect(); ro.observe(host); size();
      const m = host.querySelector("#map-msg"); if (m) m.remove();
      if (selected) show(selected);
      if (!running) { running = true; requestAnimationFrame(tick); }
    },
    clear() { selected = null; sel.visible = false; },
  };
}

// controls outside the canvas
document.addEventListener("click", e => {
  const v = e.target.closest("[data-mapview]");
  if (v) { ui.mapView = v.dataset.mapview; $$("[data-mapview]").forEach(b => b.setAttribute("aria-selected", b === v)); if (MAP.scene) MAP.scene.go(ui.mapView); return; }
  if (e.target.closest(".map-x")) { $("#map-info").hidden = true; if (MAP.scene) MAP.scene.clear(); return; }
  const s = e.target.closest("[data-mapstock]");
  if (s) { ui.stockQuery = s.dataset.mapstock; location.hash = "#stock"; }
});
