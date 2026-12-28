'use strict';
// What the unassisted display draws, on the real GPU with the production shaders (never shown; a standalone check, not part of `pnpm test`):
//   node_modules/.bin/electron tests/unassisted-pixels.cjs [OUTPUT_DIR under testcases/]
// 1. A slice pane with labels, contours and a removal effect set up equals, pixel for pixel, the same pane of a case that has no labels at all.
// 2. The cut wall: exchanging the vertex colours of tumour and of cortex changes no pixel; different scan brightness does look different.
// The assisted display is the control: there the overlay and the tints must show.
const {app, BrowserWindow} = require('electron');
const fs = require('node:fs');
const path = require('node:path');
const root = path.resolve(__dirname, '../..');
const output = path.resolve(process.argv.slice(2).find(a => !a.startsWith('-') && !a.endsWith('.cjs')) ?? path.join(root, 'testcases/outputs/field-display/pixels'));
if (!output.startsWith(path.join(root, 'testcases') + path.sep)) throw Error('Keep generated evidence under testcases/');
fs.mkdirSync(output, {recursive: true});
app.setPath('userData', path.join(output, 'user-data'));
const at = name => JSON.stringify(path.join(root, 'desktop', name));
const source = `
import * as THREE from ${at('node_modules/three/build/three.module.js')};
import {vertexShader, fragmentShader} from ${at('src/viewer/shaders.ts')};
import {cavityWallFinish} from ${at('src/viewer/cavityWallFinish.ts')};
import {installCorticalSignal} from ${at('src/viewer/cranialDepth.ts')};
import {WALL_TISSUE_LINEAR} from ${at('src/viewer/cavityTissue.ts')};
import {unassistedUniform} from ${at('src/field-display.ts')};
const N = 128;
export function verify() {
  const renderer = new THREE.WebGLRenderer({antialias: false}), errors = [];
  renderer.debug.onShaderError = (gl, program, vs, fs) => errors.push(gl.getShaderInfoLog(fs) || gl.getShaderInfoLog(vs) || gl.getProgramInfoLog(program));
  const target = new THREE.WebGLRenderTarget(N, N, {depthBuffer: true}), shape = [8, 8, 8], size = 512;
  const read = (scene, camera) => { renderer.setRenderTarget(target); renderer.setClearColor(0, 1); renderer.clear(); renderer.render(scene, camera);
    const out = new Uint8Array(N * N * 4); renderer.readRenderTargetPixels(target, 0, 0, N, N, out); return out; };
  const texture = (data, format, type) => { const t = new THREE.Data3DTexture(data, 8, 8, 8); t.format = format; t.type = type; t.unpackAlignment = 1; t.needsUpdate = true; return t; };
  const scan = Float32Array.from({length: size}, (_, i) => 10 + i % 90), mri = texture(scan, THREE.RedFormat, THREE.FloatType);
  const differing = (a, b) => { let n = 0; for (let i = 0; i < a.length; i += 4) if (a[i] !== b[i] || a[i + 1] !== b[i + 1] || a[i + 2] !== b[i + 2]) n++; return n; };
  // --- the slice pane ---
  const pane = ({labels, sourceOnly, contours = 0, effect = 0}) => {
    const mask = new Uint8Array(size * 4); if (labels) for (let i = 0; i < size; i++) if (i % 8 > 2 && Math.floor(i / 8) % 8 > 2 && Math.floor(i / 64) > 2) mask[4 * i] = 1;
    const removed = new Uint8Array(size).fill(effect), one = new Uint8Array(1), uniforms = {};
    for (const [, type, name, count] of (vertexShader + fragmentShader).matchAll(/uniform\\s+(?:highp\\s+|lowp\\s+|mediump\\s+)?(\\w+)\\s+(\\w+)(?:\\[(\\w+)\\])?;/g)) {
      const value = {int: () => 0, float: () => 0, vec2: () => new THREE.Vector2(), vec3: () => new THREE.Vector3(), vec4: () => new THREE.Vector4(), mat4: () => new THREE.Matrix4()}[type];
      if (!value) { const t = new THREE.Data3DTexture(one, 1, 1, 1); t.format = THREE.RedFormat; t.unpackAlignment = 1; t.needsUpdate = true; uniforms[name] = {value: t}; continue; }
      const n = count ? Number(count) || 128 : 0;
      uniforms[name] ??= {value: n ? type === 'float' || type === 'int' ? new Float32Array(n) : Array.from({length: n}, value) : value()};
    }
    const set = (name, value) => { if (!uniforms[name]) throw Error('The slice shader has no ' + name); uniforms[name].value = value; };
    set('uMri', mri); set('uLabels', texture(mask, THREE.RGBAFormat, THREE.UnsignedByteType)); set('uRemoved', texture(removed, THREE.RedFormat, THREE.UnsignedByteType));
    set('uShape', new THREE.Vector3(...shape)); set('uHigh', new THREE.Vector3(7, 7, 7)); set('uCursor', new THREE.Vector3(3, 3, 3)); set('uAxes', new THREE.Vector3(0, 1, 2));
    set('uRect', new THREE.Vector4(0, 0, 1, 1)); set('uResolution', new THREE.Vector2(N, N)); set('uWindow', new THREE.Vector2(0, 100)); set('uOverlay', .5);
    set('uReplayActive', effect ? 1 : 0); set('uSliceContours', contours); set('uSelectedLayer', -1); set('uSourceOnly', sourceOnly); set('uLayerCount', labels ? 1 : 0);
    uniforms.uLayerCodes.value[0].set(0, 1); uniforms.uLayerEnabled.value[0] = 1; uniforms.uLayerOpacities.value[0] = .66; uniforms.uColors.value[0].set(1, .2, .2);
    const material = new THREE.ShaderMaterial({vertexShader, fragmentShader, glslVersion: THREE.GLSL3, uniforms, toneMapped: false, side: THREE.DoubleSide});
    const scene = new THREE.Scene(); scene.add(new THREE.Mesh(new THREE.PlaneGeometry(2, 2), material));
    return read(scene, new THREE.OrthographicCamera(-1, 1, 1, -1, -1, 1));
  };
  const bare = pane({labels: false, sourceOnly: 0}), grey = [...bare].some((v, i) => i % 4 < 3 && v > 30);
  const slices = {scanDrawn: grey, unassistedFill: differing(bare, pane({labels: true, sourceOnly: 1})), unassistedContour: differing(bare, pane({labels: true, sourceOnly: 1, contours: 1})),
    unassistedEffect: differing(bare, pane({labels: true, sourceOnly: 1, effect: 1})), assistedFill: differing(bare, pane({labels: true, sourceOnly: 0})),
    assistedContour: differing(bare, pane({labels: true, sourceOnly: 0, contours: 1})), assistedEffect: differing(bare, pane({labels: true, sourceOnly: 0, effect: 1}))};
  // --- the cut wall: left half labelled tumour rim, right half labelled cortex; the scan at two levels ---
  const wall = ({levels, on, swap = false}) => {
    unassistedUniform.value = on;
    const values = Float32Array.from({length: size}, (_, i) => levels[Math.floor(i / 64) < 4 ? 0 : 1] * 100);   // x is the slowest axis
    const material = new THREE.MeshStandardMaterial({side: THREE.DoubleSide}); material.userData.bandShading = 'front';
    installCorticalSignal(material, {texture: texture(values, THREE.RedFormat, THREE.FloatType), window: [0, 100], contrast: .9, worldToVoxel: new THREE.Matrix4()}, true);
    cavityWallFinish(material, undefined, undefined, undefined, 'front', [0, 0, 1]);
    const quad = (x0, x1, tint, tissue) => {
      const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute([x0, 1, 3, x1, 1, 3, x1, 6, 3, x0, 6, 3], 3));
      g.setAttribute('normal', new THREE.Float32BufferAttribute([0, 0, 1, 0, 0, 1, 0, 0, 1, 0, 0, 1], 3)); g.setIndex([0, 1, 2, 0, 2, 3]);
      const put = (name, v) => g.setAttribute(name, new THREE.Float32BufferAttribute(Array.from({length: 4}, () => v).flat(), v.length));
      put('cavityDepth', [0]); put('bloodFilm', [0]); put('clotFilm', [0]); put('cavityKeep', [1]); put('cavityOpen', [1]); put('wallTint', tint); put('wallTissue', tissue);
      const mesh = new THREE.Mesh(g, material); mesh.frustumCulled = false; return mesh;
    };
    const scene = new THREE.Scene(), lamp = new THREE.DirectionalLight(0xffffff, 3); lamp.position.set(3.5, 3.5, 20); lamp.target.position.set(3.5, 3.5, 0); scene.add(lamp, lamp.target);
    const tumour = [WALL_TISSUE_LINEAR[2], [0, 0, 1, 0]], cortex = [WALL_TISSUE_LINEAR[1], [0, 1, 0, 0]];
    scene.add(quad(1, 3.5, ...(swap ? cortex : tumour)), quad(3.5, 6, ...(swap ? tumour : cortex)));
    const camera = new THREE.OrthographicCamera(1, 6, 6, 1, .1, 50); camera.position.z = 20; camera.updateMatrixWorld();
    const out = read(scene, camera), mean = (a, b) => { const sum = [0, 0, 0]; let n = 0; for (let y = 24; y < N - 24; y++) for (let x = a; x < b; x++) { n++; for (let c = 0; c < 3; c++) sum[c] += out[4 * (y * N + x) + c]; } return sum.map(v => v / n); };
    const srgb = c => { const v = c / 255; return 255 * (v <= .0031308 ? 12.92 * v : 1.055 * v ** (1 / 2.4) - .055); };
    const left = mean(8, 40).map(srgb), right = mean(N - 40, N - 8).map(srgb);
    return {pixels: out, left, right, distance: Math.hypot(...left.map((v, i) => v - right[i]))};
  };
  const walls = {unassistedEqualScan: wall({levels: [.3, .3], on: true}), unassistedDifferentScan: wall({levels: [.2, .75], on: true}), assistedEqualScan: wall({levels: [.3, .3], on: false})};
  // The same place with the two labels exchanged: tissue detail that belongs to the place cancels, and only what the label changes is left.
  const swapped = {}; for (const [key, on] of [['unassisted', true], ['assisted', false]]) swapped[key] = differing(wall({levels: [.3, .3], on}).pixels, wall({levels: [.3, .3], on, swap: true}).pixels);
  for (const w of Object.values(walls)) delete w.pixels;
  return {slices, walls, swapped, errors, renderer: renderer.getContext().getParameter(renderer.getContext().RENDERER)};
}`;
app.whenReady().then(async () => {
  let failed = [];
  try {
    const fixture = path.join(output, 'fixture.ts'); fs.writeFileSync(fixture, source);
    const {build} = await import('vite');
    const result = await build({configFile: false, logLevel: 'error', define: {'process.env.NODE_ENV': '"production"'}, build: {write: false, minify: false, lib: {entry: fixture, name: 'UnassistedPixels', formats: ['iife']}}});
    const bundle = (Array.isArray(result) ? result : [result]).flatMap(item => item.output).find(item => item.type === 'chunk').code;
    const window = new BrowserWindow({width: 300, height: 300, show: false, webPreferences: {nodeIntegration: false, contextIsolation: true, sandbox: true}});
    await window.loadURL('data:text/html,<title>Unassisted display pixels</title>');
    const report = await window.webContents.executeJavaScript(bundle + ';UnassistedPixels.verify()', true), {slices: s, walls: w, swapped} = report;
    const need = (name, ok) => { if (!ok) failed.push(name); };
    need('shaders compile', !report.errors.length); need('the pane draws the scan', s.scanDrawn);
    for (const key of ['unassistedFill', 'unassistedContour', 'unassistedEffect']) need(key + ' equals the source scan', s[key] === 0);
    for (const key of ['assistedFill', 'assistedContour', 'assistedEffect']) need(key + ' shows the overlay', s[key] > 100);
    need('exchanging the tumour and cortex labels changes no pixel of the unassisted wall', swapped.unassisted === 0);
    need('exchanging them changes the assisted wall', swapped.assisted > 1000);
    need('different scan brightness looks different', w.unassistedDifferentScan.distance > 25);
    need('the assisted display tints tumour', w.assistedEqualScan.distance > 20);
    fs.writeFileSync(path.join(output, 'report.json'), JSON.stringify({passed: !failed.length, failed, ...report}, null, 1));
    console.log(JSON.stringify({passed: !failed.length, failed, slices: s, swapped, walls: Object.fromEntries(Object.entries(w).map(([k, v]) => [k, v.distance])), errors: report.errors.map(e => e?.slice(0, 600))}, null, 1));
  } catch (error) { failed = ['error']; console.error(error); }
  app.exit(failed.length ? 1 : 0);
});
