// The unassisted display draws no surface that is there only because of the lesion label, with or without a lesion sheet in the prepared surfaces.
import assert from 'node:assert/strict';
import {before, after, test} from 'node:test';
import * as THREE from 'three';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {createServer} from 'vite';

let server, cache, OperativeSourceScene, VolumeRenderer, mode;
const shape = [6, 6, 6], affine = [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]];
const layers = [{name: 'Cerebral cortex', kind: 'soft_tissue', displayKind: 'grayMatter'}, {name: 'Tumour rim', kind: 'tumor', displayKind: 'tumor'},
  {name: 'Vein', kind: 'vessel', displayKind: 'vein'}];
const sheet = (name, layer, z) => ({name, layers: [layer], body: null, positions: Float32Array.of(1, 1, z, 4, 1, z, 1, 4, z), normals: Float32Array.of(0, 0, 1, 0, 0, 1, 0, 0, 1),
  triangles: Uint32Array.of(0, 1, 2), cells: Int32Array.of(50, 50, 50), ownerCells: Int32Array.of(50, 50, 50)});
const scene = (...sheets) => new OperativeSourceScene({assetName: 'lesion', grid: {shape, affine}, surfaces: new Map(sheets.map(s => [s.name, s])), outlines: {}, vessels: null, tracts: [], loadMs: 0},
  layers, [0, 0, 1], () => new THREE.MeshStandardMaterial());
const display = which => { mode.chooseFieldDisplay(which); mode.showSandboxField(true); };
before(async () => {
  cache = await fs.mkdtemp(path.join(os.tmpdir(), 'unassisted-lesion-'));
  server = await createServer({root: fileURLToPath(new URL('../../', import.meta.url)), cacheDir: cache, logLevel: 'error', optimizeDeps: {noDiscovery: true, include: []},
    server: {middlewareMode: true, hmr: false, ws: false}, appType: 'custom'});
  ({OperativeSourceScene} = await server.ssrLoadModule('/src/viewer/operativeSourceScene.ts'));
  ({VolumeRenderer} = await server.ssrLoadModule('/src/viewer/VolumeRenderer.ts'));
  mode = await server.ssrLoadModule('/src/field-display.ts');
  display('unassisted');
});
after(async () => { await server?.close(); if (cache) await fs.rm(cache, {recursive: true, force: true}); });

test('a lesion layer is known by its kind, whichever spelling', () => {
  assert.deepEqual([...layers, {displayKind: 'tumorRim'}, {kind: 'soft_tissue', displayKind: 'tumorCore'}, undefined].map(layer => mode.isLesionLayer(layer)), [false, true, false, true, true, false]);
});

test('the sheet of the lesion is drawn in the assisted display only', () => {
  const drawn = scene(sheet('pial', 'Cerebral cortex', 4), sheet('tumourRim', 'Tumour rim', 3));
  const shown = () => { drawn.appearance(() => true, () => {}, false, [], true); return Object.fromEntries(drawn.group.children.filter(o => /^source-surface/.test(o.name)).map(o => [o.name.split(':')[1], o.visible])); };
  assert.deepEqual(shown(), {pial: true, tumourRim: false});
  assert.ok(!drawn.picks.some(mesh => /tumour/.test(mesh.name)), 'nor can it be pointed at');
  display('assisted'); assert.deepEqual(shown(), {pial: true, tumourRim: true}); display('unassisted');
});

test('the label surface of a lesion without a sheet is drawn in the assisted display only, and never leaves a hole', () => {
  const view = sourceScene => Object.assign(Object.create(VolumeRenderer.prototype), {volume: {compartments: layers}, visible: {}, workspaceSettings: {operativeView: 'surgeon'}, sourceScene});
  const withPia = view(scene(sheet('pial', 'Cerebral cortex', 4))), without = view(undefined);
  const lesion = r => r.surfaceVisible('Tumour rim');
  assert.equal(lesion(withPia), false); assert.equal(withPia.surfaceVisible('Vein'), true);
  assert.equal(lesion(without), true, 'without a prepared brain surface the label surfaces are the brain itself');
  display('assisted'); assert.equal(lesion(withPia), true); display('unassisted');
});
