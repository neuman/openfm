// SPDX-License-Identifier: Apache-2.0
// custom/viewer3d.js — Studio PBR Three.js viewer for OpenFM-1.
//
// Upgrades NopeKit's viewer3d.js with Gripster's rendering pipeline:
//   - ACESFilmicToneMapping + SRGBColorSpace + PMREM RoomEnvironment IBL
//   - Z-up desk-oriented OrbitControls and hero 3/4 product framing
//   - Anti-z-fighting polygonOffset & renderOrder tuning for KiCad PCB layers
//   - Clean translucent shell depthWrite/DoubleSide handling so internal PCB
//     and 203 components stay crystal-clear through Atomic Purple / Clear shells
//   - Live material-name swatch repainting (`setMaterialColors`) for the
//     Gripster-style color picker on both Marketing and Engineering pages.

import { el, mount } from "../lib/dom.js";

let cached = null;

export async function loadThree() {
  if (!cached) {
    cached = (async () => {
      const THREE = await import("three");
      const [{ OrbitControls }, { GLTFLoader }] = await Promise.all([
        import("three/addons/controls/OrbitControls.js"),
        import("three/addons/loaders/GLTFLoader.js"),
      ]);
      let MeshoptDecoder = null;
      try {
        ({ MeshoptDecoder } = await import("three/addons/libs/meshopt_decoder.module.js"));
      } catch (_err) {
        MeshoptDecoder = null;
      }
      let RoomEnvironment = null;
      try {
        ({ RoomEnvironment } = await import("three/addons/environments/RoomEnvironment.js"));
      } catch (_err) {
        RoomEnvironment = null;
      }
      return { THREE, OrbitControls, GLTFLoader, MeshoptDecoder, RoomEnvironment };
    })().catch((err) => { cached = null; throw err; });
  }
  return cached;
}

function sanitise(name) {
  return String(name).replace(/\s/g, "_").replace(/[.:/[\]]/g, "");
}

const PCB_LAYER_ORDER = {
  pcb_soldermask: { order: 1, factor: -0.5 },
  pcb_traces:     { order: 2, factor: -1.0 },
  pcb_enig:       { order: 3, factor: -1.5 },
  pcb_silkscreen: { order: 4, factor: -2.0 },
};

export function createViewer({
  host,
  view,
  onSelect,
  onReady,
  onError,
  onProgress,
  onSpinStop,
  field = false,
  light,
  zUp = true,
}) {
  const isField = !!field || (view && view.kind === "field");
  const lightMode = light !== undefined ? light : ((view && view.meta && view.meta.light) || "");
  const isLit = isField && lightMode === "scene";

  const state = {
    explode: 0,
    isolate: null,
    wireframe: false,
    isolateNodes: null,
    tints: new Map(),
    materialColors: new Map(), // glTF material name -> { hex, alpha, roughness }
    paused: false,
    nodes: new Map(),
    movers: new Map(),
    order: [],
    highlights: new Map(),
    pins: [],
    missing: new Set(),
    flat: false,
    ready: false,
    disposed: false,
  };

  const canvasHost = el("div", { class: "viewer-canvas" });
  const pinLayer = el("div", { class: "pin-layer" });
  mount(host, canvasHost, pinLayer);

  let THREE, renderer, scene, camera, controls, root, raycaster, pointer;
  let Orbit = null;
  let envTarget = null;
  let dirty = true;
  let frameHandle = 0;
  const basePos = new Map();
  const baseMat = new Map();
  const origMatProps = new Map(); // Material -> snapshot for clean reset
  const clones = new Set();
  const fieldMats = new Map();
  let fileCamera = null;
  let home = null;
  let shift = 0;

  const invalidate = () => { dirty = true; };
  const failed = (err) => { if (!state.disposed && onError) onError(err); };

  async function start() {
    let mods;
    try {
      mods = await loadThree();
    } catch (err) {
      failed(new Error(
        "three.js did not load (" + (err && err.message ? err.message : err) + "). " +
        "The page is offline, or something blocks the CDN."
      ));
      return;
    }
    if (state.disposed) return;
    THREE = mods.THREE;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: "high-performance" });
    } catch (err) {
      failed(new Error("this browser gave no WebGL context: " + (err && err.message ? err.message : err)));
      return;
    }
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));

    if (isField) {
      renderer.outputColorSpace = THREE.LinearSRGBColorSpace;
      renderer.toneMapping = THREE.NoToneMapping;
    } else {
      // Gripster studio PBR tone mapping & color space
      renderer.outputColorSpace = THREE.SRGBColorSpace;
      renderer.toneMapping = THREE.ACESFilmicToneMapping;
      renderer.toneMappingExposure = 1.06;
    }
    canvasHost.appendChild(renderer.domElement);

    scene = new THREE.Scene();
    camera = new THREE.PerspectiveCamera(38, 1, 0.1, 10000);
    if (!isField && zUp) {
      camera.up.set(0, 0, 1);
    }

    if (isLit) {
      litRig();
    } else if (!isField) {
      // Studio IBL via PMREM RoomEnvironment (makes ENIG gold, copper traces,
      // brushed metal shafts, and translucent PETG pop realistically)
      if (mods.RoomEnvironment) {
        try {
          const pmrem = new THREE.PMREMGenerator(renderer);
          envTarget = pmrem.fromScene(new mods.RoomEnvironment(), 0.04);
          scene.environment = envTarget.texture;
          if ("environmentIntensity" in scene) scene.environmentIntensity = 0.78;
          pmrem.dispose();
        } catch (_err) {
          envTarget = null;
        }
      }
      // Studio 3-point key / cool-fill / warm-rim rig oriented for Z-up hardware
      const hemi = new THREE.HemisphereLight(0xf6f8ff, 0x3b3f4a, envTarget ? 0.65 : 1.35);
      if (zUp) hemi.position.set(0, 0, 1);
      scene.add(hemi);

      const key = new THREE.DirectionalLight(0xfffaf2, envTarget ? 1.55 : 2.1);
      key.position.set(140, -180, 260);
      const fill = new THREE.DirectionalLight(0xdbeafe, envTarget ? 0.65 : 0.9);
      fill.position.set(-200, 110, 130);
      const rim = new THREE.DirectionalLight(0xfff0dd, envTarget ? 0.55 : 0.75);
      rim.position.set(-80, 210, -120);
      scene.add(key, fill, rim);
    }

    Orbit = mods.OrbitControls;
    makeControls();

    raycaster = new THREE.Raycaster();
    pointer = new THREE.Vector2();

    try {
      root = await loadModel(mods.GLTFLoader, mods.MeshoptDecoder, view.src);
    } catch (err) {
      failed(new Error(`the model at ${view.src} did not load (${err && err.message ? err.message : err}).`));
      return;
    }
    if (state.disposed) {
      disposeSceneObjects();
      return;
    }

    if (isLit) litField(root);
    else if (isField) unlit(root);
    else tuneStudioMaterials(root);

    scene.add(root);
    indexNodes();
    readExplodeManifest();
    if (!isField && state.materialColors.size) applyMaterialColors();

    if (isLit && state.flat) applyFlat();
    if (isLit) {
      resize();
      firstLitView();
    } else if (isField) {
      resize();
      fitField();
    } else {
      frameHero();
    }
    home = camera.position.clone().sub(controls.target).normalize();
    state.ready = true;
    resize();
    loop();
    onReady && onReady(api);
  }

  function disposeSceneObjects() {
    controls && controls.dispose();
    envTarget && envTarget.dispose();
    renderer && renderer.dispose();
    renderer && renderer.forceContextLoss && renderer.forceContextLoss();
    renderer && renderer.domElement && renderer.domElement.remove();
    if (root) {
      root.traverse((obj) => {
        if (obj.geometry) obj.geometry.dispose();
        for (const m of [].concat(obj.material || [])) m && m.dispose && m.dispose();
      });
    }
  }

  function loadModel(GLTFLoader, MeshoptDecoder, src) {
    return new Promise((resolve, reject) => {
      const loader = new GLTFLoader();
      if (MeshoptDecoder) loader.setMeshoptDecoder(MeshoptDecoder);
      const progress = onProgress
        ? (ev) => onProgress(ev.loaded || 0, ev.lengthComputable ? ev.total : 0)
        : undefined;
      loader.load(src, (gltf) => {
        fileCamera = (gltf.cameras || []).find((c) => c && c.isPerspectiveCamera) || null;
        resolve(gltf.scene || gltf.scenes[0]);
      }, progress, reject);
    });
  }

  /** Tune glTF PBR materials for crisp PCB layers, translucent shells, and backlit TFT. */
  function tuneStudioMaterials(object) {
    object.traverse((obj) => {
      if (!obj.isMesh) return;
      const mats = Array.isArray(obj.material) ? obj.material : obj.material ? [obj.material] : [];
      for (const m of mats) {
        if (!m) continue;
        if (!origMatProps.has(m)) {
          origMatProps.set(m, {
            color: m.color ? m.color.clone() : null,
            opacity: m.opacity,
            transparent: m.transparent,
            roughness: m.roughness,
            depthWrite: m.depthWrite,
            side: m.side,
          });
        }
        const layer = PCB_LAYER_ORDER[m.name];
        if (layer) {
          m.polygonOffset = true;
          m.polygonOffsetFactor = layer.factor;
          m.polygonOffsetUnits = 1;
          obj.renderOrder = layer.order;
        }
        if (m.name === "tft_screen") {
          m.emissiveIntensity = 0.85;
        }
        if (m.transparent && m.opacity < 1) {
          // Critical for translucent Atomic Purple / Clear shells: do not write
          // depth so the populated PCB & components inside render cleanly from every angle.
          m.depthWrite = false;
          m.side = THREE.DoubleSide;
          obj.renderOrder = 10;
        }
        m.needsUpdate = true;
      }
    });
  }

  function unlit(object) {
    object.traverse((obj) => {
      if (!obj.isMesh) return;
      const old = obj.material;
      obj.material = new THREE.MeshBasicMaterial({
        vertexColors: !!(obj.geometry && obj.geometry.getAttribute("color")),
        toneMapped: false,
        side: THREE.DoubleSide,
      });
      for (const m of [].concat(old || [])) m && m.dispose && m.dispose();
    });
  }

  function litField(object) {
    object.traverse((obj) => {
      if (!obj.isMesh) return;
      const geometry = obj.geometry;
      const coloured = !!(geometry && geometry.getAttribute("color"));
      if (geometry && !geometry.getAttribute("normal")) geometry.computeVertexNormals();
      const old = obj.material;
      const mats = {
        lit: new THREE.MeshStandardMaterial({
          vertexColors: coloured, roughness: 0.6, metalness: 0,
          toneMapped: false, side: THREE.DoubleSide,
        }),
        flat: new THREE.MeshBasicMaterial({
          vertexColors: coloured, toneMapped: false, side: THREE.DoubleSide,
        }),
      };
      fieldMats.set(obj, mats);
      obj.material = mats.lit;
      for (const m of [].concat(old || [])) m && m.dispose && m.dispose();
    });
  }

  function litRig() {
    scene.add(camera);
    scene.add(new THREE.AmbientLight(0xffffff, 1.0));
    const aim = new THREE.Object3D();
    aim.position.set(0, 0, -1);
    camera.add(aim);
    const key = new THREE.DirectionalLight(0xffffff, 2.2); key.position.set(-0.6, 1.0, 0.8);
    const fill = new THREE.DirectionalLight(0xffffff, 0.5); fill.position.set(0.8, -0.4, 0.6);
    for (const light of [key, fill]) { light.target = aim; camera.add(light); }
  }

  function makeControls() {
    const old = controls;
    controls = new Orbit(camera, renderer.domElement);
    controls.enableDamping = true;
    controls.dampingFactor = 0.1;
    controls.addEventListener("change", invalidate);
    if (!old) return;
    controls.target.copy(old.target);
    controls.autoRotate = old.autoRotate;
    controls.autoRotateSpeed = old.autoRotateSpeed;
    old.dispose();
  }

  function orbitAbout(up) {
    if (camera.up.equals(up)) return;
    camera.up.copy(up);
    makeControls();
  }

  function nearestAxis(v) {
    const a = [v.x, v.y, v.z];
    const k = a.map(Math.abs).indexOf(Math.max(...a.map(Math.abs)));
    return new THREE.Vector3().setComponent(k, Math.sign(a[k]) || 1);
  }

  function applyFlat() {
    for (const [obj, mats] of fieldMats) {
      const material = state.flat ? mats.flat : mats.lit;
      material.wireframe = state.wireframe;
      obj.material = material;
      baseMat.set(obj, material);
    }
    invalidate();
  }

  function firstLitView() {
    if (!fileCamera) { frameObjects(null); return; }
    const box = boundsOf(null);
    if (box.isEmpty()) return;
    fileCamera.updateWorldMatrix(true, false);
    const position = new THREE.Vector3().setFromMatrixPosition(fileCamera.matrixWorld);
    const ahead = new THREE.Vector3(0, 0, -1).transformDirection(fileCamera.matrixWorld);
    const up = new THREE.Vector3(0, 1, 0).transformDirection(fileCamera.matrixWorld);
    const sight = new THREE.Ray(position, ahead);
    const size = (b) => b.getSize(new THREE.Vector3()).length();
    let aim = box;
    root.traverse((obj) => {
      if (!obj.isMesh) return;
      const part = new THREE.Box3().setFromObject(obj);
      if (!part.isEmpty() && sight.intersectsBox(part) && size(part) < size(aim)) aim = part;
    });
    if (size(aim) >= size(box) / 2) aim = box;
    const centre = aim.getCenter(new THREE.Vector3());
    const reach = Math.max(centre.clone().sub(position).dot(ahead), 1e-3);
    const radius = Math.max(box.getSize(new THREE.Vector3()).length() / 2, 1e-3);
    camera.fov = fileCamera.fov || camera.fov;
    orbitAbout(nearestAxis(up));
    camera.near = Math.max(reach / 1000, 1e-4);
    camera.far = (reach + radius) * 100;
    camera.position.copy(position);
    controls.target.copy(position).addScaledVector(ahead, reach);
    camera.updateProjectionMatrix();
    controls.update();
    invalidate();
  }

  function indexNodes() {
    root.traverse((obj) => {
      if (obj.isMesh) baseMat.set(obj, obj.material);
      if (!obj.name) return;
      if (!state.nodes.has(obj.name)) state.nodes.set(obj.name, obj);
      const alias = sanitise(obj.name);
      if (alias !== obj.name && !state.nodes.has(alias)) state.nodes.set(alias, obj);
      basePos.set(obj, obj.position.clone());
    });
  }

  function readExplodeManifest() {
    const manifest = (view.meta && view.meta.explode) || {};
    const movers = manifest.movers || {};
    const names = Object.keys(movers);
    names.sort((a, b) => (movers[a].rank ?? 0) - (movers[b].rank ?? 0) || a.localeCompare(b));
    for (const name of names) {
      const record = movers[name] || {};
      state.movers.set(name, {
        offset: (record.offset || [0, 0, 0]).map(Number),
        nodes: (record.nodes || [name]).map(String),
      });
    }
    state.order = names;
    if (!names.length) {
      state.order = Array.from(new Set(Array.from(state.nodes.values())
        .filter((o) => o.isMesh && o.name).map((o) => o.name)));
    }
  }

  function lookup(name) {
    return state.nodes.get(name) || state.nodes.get(sanitise(name)) || null;
  }

  function objectsFor(moverName) {
    const mover = state.movers.get(moverName);
    const names = mover ? mover.nodes : [moverName];
    return names.map(lookup).filter(Boolean);
  }

  function applyExplode() {
    if (!state.ready) return;
    const t = state.explode;
    const q = new THREE.Quaternion(), s = new THREE.Vector3(), p = new THREE.Vector3();
    for (const [name, mover] of state.movers) {
      const offset = new THREE.Vector3(mover.offset[0] || 0, mover.offset[1] || 0, mover.offset[2] || 0);
      for (const obj of objectsFor(name)) {
        const base = basePos.get(obj);
        if (!base) continue;
        const local = offset.clone();
        if (obj.parent) {
          obj.parent.updateWorldMatrix(true, false);
          obj.parent.matrixWorld.decompose(p, q, s);
          local.applyQuaternion(q.clone().invert());
          local.set(local.x / (s.x || 1), local.y / (s.y || 1), local.z / (s.z || 1));
        }
        obj.position.copy(base).addScaledVector(local, t);
      }
    }
    invalidate();
  }

  /** Gripster-style material-name repainting: updates the shared PBR materials
   *  in place (color in sRGB space, transparency, depthWrite, DoubleSide,
   *  roughness, renderOrder). */
  function applyMaterialColors() {
    if (!root || isField) return;
    const done = new Set();
    root.traverse((obj) => {
      if (!obj.isMesh) return;
      const base = baseMat.get(obj) || obj.material;
      const mats = Array.isArray(base) ? base : base ? [base] : [];
      for (const m of mats) {
        if (!m || !m.name) continue;
        const sw = state.materialColors.get(m.name);
        if (sw) {
          if (!done.has(m)) {
            done.add(m);
            m.color && m.color.setStyle(sw.hex, THREE.SRGBColorSpace);
            const alpha = sw.alpha ?? 1;
            m.transparent = alpha < 1;
            m.opacity = alpha;
            m.depthWrite = alpha >= 1;
            m.side = alpha < 1 ? THREE.DoubleSide : (PCB_LAYER_ORDER[m.name] ? THREE.DoubleSide : THREE.FrontSide);
            if (sw.roughness !== undefined && "roughness" in m) m.roughness = sw.roughness;
            m.needsUpdate = true;
          }
          if (!PCB_LAYER_ORDER[m.name]) {
            obj.renderOrder = (sw.alpha ?? 1) < 1 ? 10 : 0;
          }
        } else if (origMatProps.has(m) && !done.has(m)) {
          done.add(m);
          const orig = origMatProps.get(m);
          if (orig.color && m.color) m.color.copy(orig.color);
          m.opacity = orig.opacity;
          m.transparent = orig.transparent;
          if (orig.roughness !== undefined && "roughness" in m) m.roughness = orig.roughness;
          m.depthWrite = orig.transparent && orig.opacity < 1 ? false : orig.depthWrite;
          m.side = orig.transparent && orig.opacity < 1 ? THREE.DoubleSide : orig.side;
          m.needsUpdate = true;
          if (!PCB_LAYER_ORDER[m.name]) {
            obj.renderOrder = orig.transparent && orig.opacity < 1 ? 10 : 0;
          }
        }
      }
    });
    invalidate();
  }

  function applyVisibility() {
    const keep = state.isolateNodes || (state.isolate ? new Set(objectsFor(state.isolate)) : null);
    root.traverse((obj) => {
      if (!obj.isMesh) return;
      obj.visible = !keep || inSet(obj, keep);
      if (obj.material) obj.material.wireframe = state.wireframe;
    });
    invalidate();
  }

  function inSet(obj, keep) {
    for (let node = obj; node; node = node.parent) if (keep.has(node)) return true;
    return false;
  }

  function applyHighlights() {
    for (const [obj, material] of baseMat) {
      obj.material = material;
      material.wireframe = state.wireframe;
    }
    for (const clone of clones) clone.dispose && clone.dispose();
    clones.clear();
    applyMaterialColors();
    const painted = new Set();
    for (const [name, severity] of state.highlights) {
      for (const obj of objectsFor(name)) {
        obj.traverse((child) => {
          if (!child.isMesh) return;
          const source = baseMat.get(child) || child.material;
          const clone = source.clone();
          const colour = new THREE.Color(severity === "fail" ? 0xd7263d
            : severity === "warn" ? 0xd98a00 : 0x2f7fd1);
          if (clone.emissive) { clone.emissive = colour; clone.emissiveIntensity = 0.85; }
          else if (clone.color) clone.color = colour;
          clone.wireframe = state.wireframe;
          child.material = clone;
          clones.add(clone);
          painted.add(child);
        });
      }
    }
    for (const [name, css] of state.tints) {
      for (const obj of nodesFor([name])) {
        obj.traverse((child) => {
          if (!child.isMesh || painted.has(child)) return;
          const source = baseMat.get(child) || child.material;
          const clone = source.clone();
          if (clone.color) clone.color = new THREE.Color(css);
          clone.wireframe = state.wireframe;
          child.material = clone;
          clones.add(clone);
          painted.add(child);
        });
      }
    }
    invalidate();
  }

  function nodesFor(names) {
    const out = [];
    for (const name of names || []) {
      const obj = lookup(name);
      if (obj) out.push(obj); else out.push(...objectsFor(name));
    }
    return out;
  }

  function boundsOf(objects) {
    const box = new THREE.Box3();
    if (!objects || !objects.length) box.setFromObject(root);
    else for (const obj of objects) box.expandByObject(obj);
    return box;
  }

  function frameHero() {
    const box = boundsOf(null);
    if (box.isEmpty()) return;
    const size = box.getSize(new THREE.Vector3());
    const centre = box.getCenter(new THREE.Vector3());
    const radius = Math.max(size.length() / 2, 1e-3);
    const distance = (radius / Math.sin((camera.fov * Math.PI) / 360)) * 1.18;
    // Inviting 3/4 product-hero angle looking slightly down at the front keyboard & display
    const direction = zUp
      ? new THREE.Vector3(0.36, -0.92, 0.88).normalize().multiplyScalar(distance)
      : new THREE.Vector3(1, 0.75, 1).normalize().multiplyScalar(distance);
    camera.near = Math.max(distance / 1000, 0.1);
    camera.far = distance * 100;
    camera.updateProjectionMatrix();
    controls.target.copy(centre);
    camera.position.copy(centre).add(direction);
    controls.update();
    invalidate();
  }

  function frameObjects(objects) {
    const box = boundsOf(objects);
    if (box.isEmpty()) return;
    const size = box.getSize(new THREE.Vector3());
    const centre = box.getCenter(new THREE.Vector3());
    const radius = Math.max(size.length() / 2, 1e-3);
    const distance = (radius / Math.sin((camera.fov * Math.PI) / 360)) * 1.22;
    const direction = camera.position.clone().sub(controls.target);
    if (direction.lengthSq() < 1e-9) direction.set(0.36, -0.92, 0.88);
    direction.normalize().multiplyScalar(distance);
    camera.near = Math.max(distance / 1000, 0.1);
    camera.far = distance * 100;
    camera.updateProjectionMatrix();
    controls.target.copy(centre);
    camera.position.copy(centre).add(direction);
    controls.update();
    invalidate();
  }

  function frameAll() { if (isField && !isLit && state.ready) fitField(); else frameObjects(null); }

  function fitField() {
    const box = boundsOf(null);
    if (box.isEmpty()) return;
    const size = box.getSize(new THREE.Vector3());
    const centre = box.getCenter(new THREE.Vector3());
    const sides = [size.x, size.y, size.z];
    const thin = sides.indexOf(Math.min(...sides));
    const long = [0, 1, 2].filter((i) => i !== thin).sort((a, b) => sides[b] - sides[a]);
    const look = new THREE.Vector3().setComponent(thin, 1);
    const across = new THREE.Vector3().setComponent(long[1], 1);
    const tilt = (20 * Math.PI) / 180;
    const direction = look.clone().multiplyScalar(Math.cos(tilt))
      .add(across.clone().multiplyScalar(-Math.sin(tilt)));
    orbitAbout(across);
    const vfov = (camera.fov * Math.PI) / 180;
    const hfov = 2 * Math.atan(Math.tan(vfov / 2) * (camera.aspect || 1));
    const half = Math.max(sides[long[0]] / 2 / Math.tan(hfov / 2),
      sides[long[1]] / 2 / Math.tan(vfov / 2), 1e-3);
    const distance = half * 1.08 + sides[thin];
    camera.near = Math.max(distance / 1000, 1e-4);
    camera.far = distance * 100;
    camera.updateProjectionMatrix();
    controls.target.copy(centre);
    camera.position.copy(centre).add(direction.multiplyScalar(distance));
    controls.update();
    invalidate();
  }

  function goHome() {
    if (!state.ready || !home) return;
    if (isLit) { firstLitView(); return; }
    camera.position.copy(controls.target).add(home);
    frameHero();
  }

  function applyShift() {
    if (!camera) return;
    const w = canvasHost.clientWidth || 1;
    const h = canvasHost.clientHeight || 1;
    if (shift) camera.setViewOffset(w, h, -shift * w, 0, w, h);
    else camera.clearViewOffset();
    camera.updateProjectionMatrix();
  }

  function setPins(entries) {
    for (const pin of state.pins) pin.elem.remove();
    state.pins = [];
    state.missing = new Set();
    for (const { locator, verdict, severity, label, onclick } of entries) {
      let object = null;
      const placeable = Array.isArray(locator.position) && locator.position.length >= 3;
      if (!locator.target && !placeable) continue;
      if (locator.target) {
        object = lookup(locator.target);
        if (!object) {
          const objs = objectsFor(locator.target);
          object = objs.length ? objs[0] : null;
        }
        if (!object) { state.missing.add(locator.target); continue; }
      }
      const elem = el("button", {
        class: `pin sev-${severity}`, type: "button",
        title: label || locator.target || "",
        onclick: (ev) => { ev.stopPropagation(); onclick && onclick(locator, verdict); },
      },
        el("span", { class: "pin-shape", "aria-hidden": "true",
          text: severity === "fail" ? "✕" : severity === "warn" ? "▲" : "●" }),
        el("span", { class: "pin-text", text: label || locator.target || "here" }));
      pinLayer.appendChild(elem);
      state.pins.push({ locator, verdict, object, elem, position: locator.position });
    }
    invalidate();
    return state.missing;
  }

  const tmp = () => new THREE.Vector3();

  function updatePins() {
    if (!state.pins.length) return;
    const rect = renderer.domElement.getBoundingClientRect();
    const box = new THREE.Box3();
    for (const pin of state.pins) {
      let point;
      if (pin.object) {
        if (!pin.object.visible && state.isolate) { pin.elem.style.display = "none"; continue; }
        box.setFromObject(pin.object);
        if (box.isEmpty()) { pin.elem.style.display = "none"; continue; }
        point = box.getCenter(tmp());
      } else if (Array.isArray(pin.position) && pin.position.length >= 3) {
        point = new THREE.Vector3(...pin.position.slice(0, 3).map(Number));
      } else {
        pin.elem.style.display = "none";
        continue;
      }
      const projected = point.clone().project(camera);
      if (projected.z > 1) { pin.elem.style.display = "none"; continue; }
      pin.elem.style.display = "";
      pin.elem.style.left = `${((projected.x + 1) / 2) * rect.width}px`;
      pin.elem.style.top = `${((1 - projected.y) / 2) * rect.height}px`;
    }
  }

  function loop() {
    if (state.disposed || state.paused) { frameHandle = 0; return; }
    frameHandle = requestAnimationFrame(loop);
    const moved = controls.update();
    if (!dirty && !moved) return;
    dirty = false;
    renderer.render(scene, camera);
    updatePins();
  }

  function resize() {
    if (!renderer) return;
    const w = canvasHost.clientWidth || 1;
    const h = canvasHost.clientHeight || 1;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    applyShift();
    invalidate();
  }

  const observer = new ResizeObserver(resize);
  observer.observe(canvasHost);

  canvasHost.addEventListener("pointerdown", () => {
    if (!controls || !controls.autoRotate) return;
    controls.autoRotate = false;
    onSpinStop && onSpinStop();
  });

  canvasHost.addEventListener("pointerdown", (ev) => {
    if (!state.ready || ev.button !== 0) return;
    const rect = renderer.domElement.getBoundingClientRect();
    pointer.x = ((ev.clientX - rect.left) / rect.width) * 2 - 1;
    pointer.y = -((ev.clientY - rect.top) / rect.height) * 2 + 1;
    raycaster.setFromCamera(pointer, camera);
    const hit = raycaster.intersectObject(root, true).find((h) => h.object.visible);
    onSelect && onSelect(hit ? nameOf(hit.object) : null);
  });

  function nameOf(object) {
    for (let node = object; node; node = node.parent) {
      if (node === root) break;
      if (node.name) return node.name;
    }
    return "";
  }

  const api = {
    get ready() { return state.ready; },
    get movers() { return state.order.slice(); },
    get canExplode() { return !isField && state.movers.size > 0; },
    get nodeNames() { return Array.from(new Set(Array.from(state.nodes.keys()))); },
    get missing() { return Array.from(state.missing); },
    get field() { return isField; },
    get lit() { return isLit; },
    get flat() { return state.flat; },
    setFlat(on) { if (!isLit) return; state.flat = !!on; if (state.ready) applyFlat(); },
    setExplode(t) { if (isField) return; state.explode = Math.max(0, Math.min(1, Number(t) || 0)); applyExplode(); },
    setWireframe(on) { state.wireframe = !!on; applyHighlights(); applyVisibility(); },
    isolate(name) { if (isField) return; state.isolate = name || null; state.isolateNodes = null; applyVisibility(); if (name) frameObjects(objectsFor(name)); else frameAll(); },
    get isolated() { return state.isolate; },
    highlight(map) { if (isField) return; state.highlights = new Map(map || []); applyHighlights(); },
    frame(names) {
      const objects = (names || []).flatMap((n) => objectsFor(n));
      frameObjects(objects.length ? objects : null);
    },
    frameAll,
    setPins,
    isolateNodes(names) {
      if (isField) return;
      const objects = names && names.length ? nodesFor(names) : [];
      state.isolateNodes = objects.length ? new Set(objects) : null;
      state.isolate = null;
      applyVisibility();
      if (objects.length) frameObjects(objects); else frameAll();
    },
    /** Apply Gripster-style material swatches: Map<materialName, {hex, alpha, roughness}> */
    setMaterialColors(map) {
      if (isField) return;
      state.materialColors = new Map(map || []);
      if (state.ready) applyMaterialColors();
    },
    /** Check whether the loaded model contains any of our customizable named materials. */
    hasNamedMaterials(names) {
      if (!root) return false;
      const want = new Set(names || []);
      let found = false;
      root.traverse((obj) => {
        if (found || !obj.isMesh) return;
        const base = baseMat.get(obj) || obj.material;
        for (const m of [].concat(base || [])) {
          if (m && want.has(m.name)) { found = true; break; }
        }
      });
      return found;
    },
    tint(names, colour) {
      if (isField) return;
      for (const name of names || []) {
        if (colour) state.tints.set(String(name), String(colour));
        else state.tints.delete(String(name));
      }
      if (state.ready) applyHighlights();
    },
    clearTints() { state.tints = new Map(); if (state.ready) applyHighlights(); },
    setSpin(on) {
      if (!controls) return;
      controls.autoRotate = !!on;
      controls.autoRotateSpeed = 1.05;
      invalidate();
    },
    get spinning() { return !!(controls && controls.autoRotate); },
    pause(on) {
      const was = state.paused;
      state.paused = !!on;
      if (was && !state.paused && state.ready && !state.disposed && !frameHandle) { invalidate(); loop(); }
    },
    setFrameShift(fraction) {
      shift = Math.max(0, Math.min(0.4, Number(fraction) || 0));
      applyShift();
      invalidate();
    },
    home: goHome,
    reset() {
      state.explode = 0; state.isolate = null; state.isolateNodes = null; state.wireframe = false;
      state.highlights = new Map(); state.tints = new Map(); state.materialColors = new Map();
      applyExplode(); applyHighlights(); applyVisibility(); frameHero();
    },
    resize,
    dispose() {
      state.disposed = true;
      cancelAnimationFrame(frameHandle);
      observer.disconnect();
      disposeSceneObjects();
      for (const clone of clones) clone.dispose && clone.dispose();
      clones.clear();
      for (const [, mats] of fieldMats) { mats.lit.dispose(); mats.flat.dispose(); }
    },
  };

  start();
  return api;
}
