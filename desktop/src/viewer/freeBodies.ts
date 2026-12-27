/** The free bodies of the native world: every piece of tissue, bone or membrane that came away, drawn where the
 * engine has it.
 *
 * A body is the source cells it took with it and the sub-samples each still holds (`bodyCellsV1`), and a rigid pose
 * (`rigidBodies`). Its surface is built from those cells once, at rest in voxel coordinates, and again only when its
 * rows change. A frame changes one matrix per body. The place it left is the engine's own: the same tick publishes
 * those cells as empty (`materialBoundaryV1`).
 *
 * The surface itself is `freeBodySurface.ts`. In a session a worker builds it (`prepare`), and the view that brings the
 * body is held until it is there: body, pose and hole are admitted together, and the page goes on drawing meanwhile. */
import * as THREE from 'three';
import type {NativeRows} from '../surgical-episode';
import {bitsOf, bodyJob, bodySurface, kindOfBody, type BodyKind, type BodySource, type BodySurface} from './freeBodySurface.ts';
import {bodyMatrix, nativeBodyCells, nativeBodyPoses, nativeRestCentre, type BodyCells, type Vec3} from './nativeWorld.ts';

export interface FreeBody extends BodyCells {
  id: number;
  kind: BodyKind;
  /** The labels of its samples, the one most of them carry first. */
  labels: number[];
  /** Rest centre of mass, RAS mm. */
  centre: Vec3;
  /** Where the drawn volume has that centre, voxel at rest: its own centre, moved by what the densities move it. */
  mass: Vec3;
  /** The point of its drawn surface farthest from `mass`: voxel at rest, and its RAS mm from there. */
  end: {at: Vec3; arm: Vec3};
  surface: BodySurface;
  meshes: THREE.Mesh[];
}
const same = (a: ArrayLike<number>, b: ArrayLike<number>) => {
  if (a.length !== b.length) return false;
  for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) return false;
  return true;
};

function farthest({positions}: BodySurface, centroid: Vec3, affine: readonly (readonly number[])[]) {
  const at: Vec3 = [...centroid], arm: Vec3 = [0, 0, 0];
  for (let i = 0, reach = 0; i < positions.length; i += 3) {
    const [x, y, z] = affine.slice(0, 3).map(r => r[0] * (positions[i] - centroid[0]) + r[1] * (positions[i + 1] - centroid[1]) + r[2] * (positions[i + 2] - centroid[2]));
    const d = x * x + y * y + z * z;
    if (d > reach) { reach = d; for (let a = 0; a < 3; a++) at[a] = positions[i + a]; arm[0] = x; arm[1] = y; arm[2] = z; }
  }
  return {at, arm};
}

/** One drawn body per free body of the installed state. Poses are the state's own: nothing is extrapolated. */
export class FreeBodies {
  readonly drawn = new Map<number, FreeBody>();
  private rows?: NativeRows;
  private poses?: NativeRows;
  /** Of the last change of the bodies' cells: bodies built, the time that took on the page, and how long the view waited
   * for the worker. */
  stats = {built: 0, buildMs: 0, waitMs: 0};
  /** The worker (null: none to be had), and the surfaces asked of it for one view's rows. */
  private worker?: Worker | null;
  private ahead?: {request: number; rows: NativeRows; left: number; surfaces: Map<number, BodySurface>; asked: number; waitMs: number};
  private requests = 0;
  /** Ask for the surfaces that `rows` need. False until all are there: `done` is called then. Without a worker `update`
   * builds them itself. */
  prepare(rows: NativeRows | undefined, source: () => BodySource, done: () => void): boolean {
    if (this.ahead?.rows !== rows) this.ahead = undefined;
    if (!rows?.keys.length || rows === this.rows) return true;
    const worker = this.start(done);
    if (!worker) return true;
    if (!this.ahead) {
      const request = ++this.requests, ahead = this.ahead = {request, rows, left: 0, surfaces: new Map<number, BodySurface>(), asked: performance.now(), waitMs: 0};
      let from: BodySource | undefined;
      for (const [id, body] of nativeBodyCells(rows)) if (!this.holds(id, body)) {
        const job = bodyJob(body, from ??= source());
        worker.postMessage({request, id, job}, [job.tissue.buffer, job.at.buffer, job.masks.buffer, job.classes.buffer] as ArrayBuffer[]);
        ahead.left++;
      }
    }
    return !this.ahead.left;
  }
  /** The worker, started with the first body. */
  private start(done: () => void) {
    if (this.worker !== undefined) return this.worker;
    if (typeof Worker === 'undefined') return this.worker = null;
    try {
      const worker = this.worker = new Worker(new URL('./freeBodies.worker.ts', import.meta.url), {type: 'module'});
      worker.onmessage = ({data: {request, id, surface}}: MessageEvent<{request: number; id: number; surface: BodySurface}>) => {
        const ahead = this.ahead;
        if (this.worker !== worker || ahead?.request !== request) return;
        ahead.surfaces.set(id, surface);
        if (--ahead.left) return;
        ahead.waitMs = performance.now() - ahead.asked;
        done();
      };
      worker.onerror = worker.onmessageerror = () => {
        if (this.worker !== worker) return;
        const waiting = !!this.ahead?.left;
        this.dispose();
        if (waiting) done();
      };
      return worker;
    } catch { return this.worker = null; }
  }
  /** Ends the worker. The drawn meshes are the scene's. */
  dispose() { this.worker?.terminate(); this.worker = null; this.ahead = undefined; }
  private holds(id: number, {cells, masks}: BodyCells) {
    const drawn = this.drawn.get(id);
    return !!drawn && same(drawn.cells, cells) && same(drawn.masks, masks);
  }
  /** Where each body is drawn (RAS mm, through its mesh's own matrix) beside the engine's row it is drawn from (`pose`:
   * position and quaternion): `at` the drawn volume's centre of mass, `end` its farthest drawn point, which lay `arm` from
   * that centre at rest. Nothing is rounded. */
  placed() {
    const poses = nativeBodyPoses(this.poses);
    return [...this.drawn.values()].map(({id, kind, cells, surface, mass, end, meshes}) => {
      const now = (v: Vec3) => new THREE.Vector3(...v).applyMatrix4(meshes[0].matrix).toArray(), {position, quaternion} = poses.get(id)!;
      return {id, kind, cells: cells.length, samples: surface.samples, drawn: surface.volume, at: now(mass), end: now(end.at), arm: end.arm, pose: [...position, ...quaternion]};
    });
  }
  /** `source` is asked for only when a body has to be built. `make` returns its meshes in rest voxel coordinates,
   * placed in the frame that `source.affine` gives. */
  update(view: {bodyCellsV1?: NativeRows; rigidBodies?: NativeRows}, affine: readonly (readonly number[])[], source: () => BodySource,
    make: (body: Omit<FreeBody, 'meshes'>) => THREE.Mesh[], drop: (body: FreeBody) => void) {
    const rows = view.bodyCellsV1?.keys.length ? view.bodyCellsV1 : undefined;
    if (rows === this.rows && (view.rigidBodies === this.poses || !rows)) return;
    const poses = nativeBodyPoses(view.rigidBodies);
    if (rows) for (let i = 0; i < rows.keys.length; i++) if (!poses.has(rows.rows[3 * i])) throw Error(`free body ${rows.rows[3 * i]} came without its pose`);
    if (rows !== this.rows) {
      const started = performance.now(), bodies = nativeBodyCells(rows), ahead = this.ahead?.rows === rows ? this.ahead : undefined;
      for (const [id, body] of this.drawn) if (!bodies.has(id)) { this.drawn.delete(id); drop(body); }
      let from: BodySource | undefined, built = 0;
      for (const [id, body] of bodies) {
        if (this.holds(id, body)) continue;
        from ??= source();
        const held = new Map<number, number>(), kinds = new Map<BodyKind | undefined, number>(), {owner, shape} = from;
        body.cells.forEach((c, i) => held.set(owner[c], (held.get(owner[c]) ?? 0) + bitsOf(body.masks, i)));
        for (const [label, count] of held) kinds.set(from.kindOf(label), (kinds.get(from.kindOf(label)) ?? 0) + count);
        const surface = ahead?.surfaces.get(id) ?? bodySurface(body, from), densityOf = from.densityOf;
        const mean = nativeRestCentre(body, shape), balance = densityOf ? nativeRestCentre(body, shape, c => densityOf(owner[c])) : mean;
        const mass = surface.centroid.map((v, a) => v + balance[a] - mean[a]) as Vec3;
        const next = {...body, id, kind: kindOfBody(kinds), labels: [...held].sort((a, b) => b[1] - a[1]).map(([label]) => label),
          centre: affine.slice(0, 3).map(r => r[0] * balance[0] + r[1] * balance[1] + r[2] * balance[2] + r[3]) as Vec3, mass, surface, end: farthest(surface, mass, affine)};
        const old = this.drawn.get(id);
        if (old) drop(old);
        this.drawn.set(id, {...next, meshes: make(next)});
        built++;
      }
      this.stats = {built, buildMs: performance.now() - started, waitMs: ahead?.waitMs ?? 0};
      this.ahead = undefined;
    }
    this.rows = rows; this.poses = view.rigidBodies;
    const frame = new THREE.Matrix4().set(...affine.flat() as Parameters<THREE.Matrix4['set']>);
    for (const body of this.drawn.values()) {
      const pose = poses.get(body.id)!;
      for (const mesh of body.meshes) {
        mesh.matrix.fromArray(bodyMatrix(pose, body.centre)).multiply(frame);
        mesh.matrixWorldNeedsUpdate = true;
      }
    }
  }
}
