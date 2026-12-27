import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {createServer} from 'vite';
import * as THREE from 'three';

/** A plate facing the z axis in a group of the given name. */
function plate(z, name, x = 0, size = 4) {
  const group = new THREE.Group(); group.name = name;
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(size, size), new THREE.MeshBasicMaterial({side: THREE.DoubleSide}));
  mesh.position.set(x, 0, z); group.add(mesh); group.updateMatrixWorld(true);
  return group;
}

test('with a tool drawn over a place the pick reports the tool, not only the tissue behind it', async () => {
  const cache = await fs.mkdtemp(path.join(os.tmpdir(), 'drawn-cover-'));
  const server = await createServer({root: fileURLToPath(new URL('../../', import.meta.url)), cacheDir: cache, logLevel: 'error',
    optimizeDeps: {noDiscovery: true, include: []}, server: {middlewareMode: true, hmr: false, ws: false}, appType: 'custom'});
  try {
    const {VolumeRenderer} = await server.ssrLoadModule('/src/viewer/VolumeRenderer.ts');
    const camera = new THREE.PerspectiveCamera(34, 1, .1, 1000); camera.position.set(0, 0, 50); camera.updateMatrixWorld();
    const tissue = plate(0, 'tissue', 0, 40), tool = plate(.2, 'instrument:cusa'), slots = new THREE.Group();
    slots.add(tool); slots.updateMatrixWorld(true);
    const view = Object.assign(Object.create(VolumeRenderer.prototype), {camera, pickRay: new THREE.Raycaster(), surgicalGroup: slots,
      tools: new THREE.Group(), inspectionTools: new THREE.Group(), recordedTools: new THREE.Group(),
      panes: {anatomy: {getBoundingClientRect: () => ({left: 0, top: 0, width: 100, height: 100})}},
      firstSurfaceHit() { return this.pickRay.intersectObject(tissue, true)[0] ?? null; }});
    // The surface pick alone answers the tissue behind the tool; the cover query names the tool.
    assert.ok(Math.abs(view.surfaceUnder(50, 50)[2]) < 1e-6);
    assert.equal(view.coverUnder(50, 50), 'instrument:cusa');
    tool.position.x = 12; tool.updateMatrixWorld(true);
    assert.equal(view.coverUnder(50, 50), null, 'moved aside, the tissue is seen');
    tool.position.set(0, 0, -5); tool.updateMatrixWorld(true);
    assert.equal(view.coverUnder(50, 50), null, 'behind the surface it covers nothing');
    // Anything else drawn covers when it is clearly in front; a drawn wall a hair off its pick mesh does not.
    slots.add(plate(.3, 'wall-optics')); assert.equal(view.coverUnder(50, 50), null);
    slots.add(plate(3, 'pool')); assert.equal(view.coverUnder(50, 50), 'something drawn');
    slots.visible = false; assert.equal(view.coverUnder(50, 50), null, 'what is not drawn covers nothing');
  } finally { await server.close(); await fs.rm(cache, {recursive: true, force: true}); }
});
