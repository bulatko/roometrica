// Library previews: every catalogue item built by the production makeFurniture() (web/furniture.js) and rendered
// with one camera recipe — 3/4 from the front-right and above, soft key light from the upper left, a soft shadow on
// a transparent floor, the item fitted and centred with the same margin. Driven by tools/render_library.py:
//   window.renderLibrary(catalog, {width, height, azimuth, elevation, margin}) -> [{id, png (data URL), frame}]
import * as THREE from 'three';
import {makeFurniture} from '/web/furniture.js';

const DEFAULTS = {width: 240, height: 200, azimuth: 32, elevation: 28, fov: 24, margin: .14, exposure: 1.08};
let renderer;

function setupRenderer(w, h) {
  if (!renderer) {
    renderer = new THREE.WebGLRenderer({antialias: true, alpha: true, preserveDrawingBuffer: true});
    renderer.setPixelRatio(1);
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.VSMShadowMap;
    renderer.setClearColor(0x000000, 0);
    document.body.append(renderer.domElement);
  }
  renderer.setSize(w, h, false);
  return renderer;
}

// A soft round contact shadow under the footprint (ambient occlusion of the floor): radial gradient, multiplied in.
let blobTexture;
function contactShadow(box) {
  if (!blobTexture) {
    const c = document.createElement('canvas'); c.width = c.height = 128;
    const x = c.getContext('2d'), g = x.createRadialGradient(64, 64, 8, 64, 64, 64);
    g.addColorStop(0, 'rgba(0,0,0,1)'); g.addColorStop(.55, 'rgba(0,0,0,.55)'); g.addColorStop(1, 'rgba(0,0,0,0)');
    x.fillStyle = g; x.fillRect(0, 0, 128, 128);
    blobTexture = new THREE.CanvasTexture(c);
  }
  const s = box.getSize(new THREE.Vector3()), m = new THREE.Mesh(new THREE.PlaneGeometry(1, 1),
    new THREE.MeshBasicMaterial({map: blobTexture, transparent: true, opacity: .2, depthWrite: false, color: '#000'}));
  m.rotation.x = -Math.PI / 2; m.scale.set(s.x * 1.25 + .08, s.z * 1.25 + .08, 1);
  m.position.set((box.min.x + box.max.x) / 2, box.min.y + .0008, (box.min.z + box.max.z) / 2); m.renderOrder = -1;
  return m;
}

function worldPoints(object) {
  const pts = [], v = new THREE.Vector3();
  object.updateMatrixWorld(true);
  object.traverse(o => {
    if (!o.isMesh || !o.visible) return;
    const p = o.geometry.attributes.position, step = Math.max(1, Math.floor(p.count / 4000));
    for (let i = 0; i < p.count; i += step) pts.push(v.fromBufferAttribute(p, i).applyMatrix4(o.matrixWorld).clone());
  });
  return pts;
}

// Perspective camera along (azimuth, elevation), moved and pulled back until the projected silhouette is centred and
// its larger relative side takes (1 - 2*margin) of the frame.
function fitCamera(camera, points, center, dir, opt) {
  const aspect = opt.width / opt.height, want = 1 - 2 * opt.margin;
  let target = center.clone(), dist = 2 * points.reduce((r, p) => Math.max(r, p.distanceTo(center)), .1) / Math.tan(opt.fov * Math.PI / 360);
  const right = new THREE.Vector3(), up = new THREE.Vector3(), q = new THREE.Vector3();
  let frame;
  for (let k = 0; k < 8; k++) {
    camera.position.copy(target).addScaledVector(dir, dist); camera.lookAt(target); camera.updateMatrixWorld(); camera.updateProjectionMatrix();
    let x0 = 1e9, x1 = -1e9, y0 = 1e9, y1 = -1e9;
    for (const p of points) { q.copy(p).project(camera); x0 = Math.min(x0, q.x); x1 = Math.max(x1, q.x); y0 = Math.min(y0, q.y); y1 = Math.max(y1, q.y); }
    frame = {x0, x1, y0, y1};
    const span = Math.max((x1 - x0) / 2, (y1 - y0) / 2), cx = (x0 + x1) / 2, cy = (y0 + y1) / 2;
    const halfH = dist * Math.tan(opt.fov * Math.PI / 360);
    right.setFromMatrixColumn(camera.matrixWorld, 0); up.setFromMatrixColumn(camera.matrixWorld, 1);
    target.addScaledVector(right, cx * halfH * aspect).addScaledVector(up, cy * halfH);
    dist *= span / want;
  }
  return frame;
}

function stage(item, catalog, opt) {
  const scene = new THREE.Scene();
  const object = makeFurniture({id: item.id, catalogId: item.id, kind: item.kind, size: item.size, color: item.color, position: [0, 0, 0], rotation: 0}, catalog);
  scene.add(object);
  object.updateMatrixWorld(true);
  const box = new THREE.Box3().setFromObject(object, true), size = box.getSize(new THREE.Vector3()), center = box.getCenter(new THREE.Vector3());
  const floorY = box.min.y;
  scene.add(new THREE.HemisphereLight('#ffffff', '#cfcac0', 1.25));
  const key = new THREE.DirectionalLight('#fff7ec', 2.3), reach = Math.max(size.x, size.y, size.z) * 2 + .5;
  key.position.set(center.x - reach * .4, floorY + reach * 1.6, center.z + reach * .3); key.target.position.copy(center);
  key.castShadow = true; key.shadow.mapSize.set(1024, 1024); key.shadow.radius = 9; key.shadow.blurSamples = 16; key.shadow.bias = -.0004; key.shadow.normalBias = .01;
  Object.assign(key.shadow.camera, {left: -reach, right: reach, top: reach, bottom: -reach, near: .05, far: reach * 4});
  scene.add(key, key.target);
  const fill = new THREE.DirectionalLight('#eef3ff', .75); fill.position.set(center.x + reach, floorY + reach * .5, center.z + reach); scene.add(fill);
  scene.add(new THREE.AmbientLight('#ffffff', .12));
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(reach * 6, reach * 6), new THREE.ShadowMaterial({opacity: .16}));
  floor.rotation.x = -Math.PI / 2; floor.position.set(center.x, floorY, center.z); floor.receiveShadow = true; scene.add(floor);
  scene.add(contactShadow(box));
  return {scene, object, center};
}

window.renderLibrary = function (catalog, options = {}) {
  const opt = {...DEFAULTS, ...options};
  const r = setupRenderer(opt.width, opt.height); r.toneMappingExposure = opt.exposure;
  const camera = new THREE.PerspectiveCamera(opt.fov, opt.width / opt.height, .01, 200);
  const az = opt.azimuth * Math.PI / 180, el = opt.elevation * Math.PI / 180;
  const dir = new THREE.Vector3(Math.sin(az) * Math.cos(el), Math.sin(el), Math.cos(az) * Math.cos(el));
  const out = [];
  for (const item of catalog) {
    const {scene, object, center} = stage(item, catalog, opt);
    const frame = fitCamera(camera, worldPoints(object), center, dir, opt);
    camera.near = .01; camera.far = 200; camera.updateProjectionMatrix();
    r.render(scene, camera);
    out.push({id: item.id, png: r.domElement.toDataURL('image/png'), frame});
    scene.traverse(o => { if (o.isMesh && o.parent !== object && !object.getObjectById(o.id)) { o.geometry.dispose(); } });
  }
  return out;
};
window.libraryReady = true;
