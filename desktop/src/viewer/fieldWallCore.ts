/** The removal-field wall's resident state and per-chunk work, for a worker (display only).
 *
 * Owns, in typed arrays and sets: the removed cells, the partly taken cells' mask words, the cells the field
 * emptied and the open space over the cut (kept incrementally per source cell). An update carries only what
 * changed; the core re-extracts only the chunks those changes can reach and returns, per chunk, everything the
 * main thread uploads: positions, lighting and owner normals, the under-pia keep, the tissue tint of the
 * retained cells behind the wall (per vertex, so chunk seams never show), its facing to the mouth, the films
 * of the last ooze sites and the chunk's clip-field values. The main thread only writes GPU sub-ranges. */
import {OPENING_CELLS, OPENING_PIA_DEPTH, SDF_CLAMP, RemovalFieldWall, type ChunkMesh, type FieldCells} from './removalFieldWall.ts';
import {bleedingFilms, type OozeSite} from './cavityWallFinish.ts';
import {TissueClassField, wallTissueAttributes} from './cavityTissue.ts';
import {halfClipValues} from './fieldWallGeometry.ts';
import {previousWallVertex} from './fieldWallVertexLookup.ts';
import {PialDepthIndex} from './pialDepthIndex.ts';
import type {Shape3} from './coordinates';

export interface FieldCoreInit {
  shape: Shape3;
  n: number;
  chunkCells?: number;
  owner: Uint16Array;
  brainIds: number[];
  vesselIds: number[];
  /** The engine's regions: the wall's tissue identity is read from their labels (`cavityTissue.ts`). */
  regions: Array<{id: number; name: string; material: string}>;
  pial: {positions: Float32Array; normals: Float32Array; triangles?: Uint32Array} | null;
  outward: [number, number, number];
  /** Grid spacing (mm). */
  spacing: number;
}
export interface FieldCoreUpdate {
  removedAdded: number[];
  removedDropped: number[];
  /** Source cell → mask words, or null when the cell left the partly taken rows. */
  partial: Array<[number, number[] | null]>;
  emptiedAdded: number[];
  emptiedDropped: number[];
  /** New ooze sites for the films (all chunks' films are recomputed), when they changed. */
  films?: {sites: OozeSite[]; down: number[]};
}
export interface CoreChunk {
  key: number;
  positions: Float32Array; normals: Float32Array; ownerNormal: Float32Array; indices: Uint32Array;
  keep: Float32Array; tint: Float32Array; tissue: Float32Array; open: Float32Array; blood: Float32Array; clot: Float32Array;
  /** Highest drawn vertex along the exterior direction (voxel units), −∞ when none is drawn. */
  top: number;
  values: Float32Array; half: Uint16Array; low: [number, number, number]; size: [number, number, number];
}
export interface CoreResult {
  changed: CoreChunk[];
  removed: number[];
  /** Films only (sites changed, wall unchanged): per live chunk. */
  films?: Array<{key: number; blood: Float32Array; clot: Float32Array}>;
  timings: {cellsChanged: number; chunks: number; extractMs: number; attributesMs: number; filmsMs: number; totalMs: number};
}

type RestPialDepths = {positions: Float32Array; signed: Float64Array; known: Uint8Array};

export class FieldWallCore {
  private readonly init: FieldCoreInit;
  private readonly wall: RemovalFieldWall;
  private readonly brain = new Set<number>();
  private readonly tissue = new Set<number>();
  private readonly tissueField: TissueClassField;
  private readonly removed = new Set<number>();
  private readonly cavity = new Set<number>();
  private readonly partial = new Map<number, number[]>();
  private readonly emptied = new Set<number>();
  /** Opening cells contributed by each source (removed or partly taken brain cell), and their counts. */
  private readonly openingBy = new Map<number, number[]>();
  private readonly openingCount = new Map<number, number>();
  private readonly opening = new Set<number>();
  private readonly pialIndex: PointIndex | null;
  private pialDepth?: PialDepthIndex;
  private readonly restPialDepths?: Map<number, RestPialDepths>;
  private sites: OozeSite[] = [];
  private down: number[] = [0, 0, -1];
  constructor(init: FieldCoreInit, {reuseRestPialDepth = false} = {}) {
    this.init = init;
    this.wall = new RemovalFieldWall(init.shape, init.n, init.chunkCells ?? 8);
    for (const id of init.brainIds) { this.brain.add(id); this.tissue.add(id); }
    for (const id of init.vesselIds) this.tissue.add(id);
    this.tissueField = new TissueClassField(init.owner, init.shape, init.regions);
    this.pialIndex = init.pial ? new PointIndex(init.pial.positions, 1.5) : null;
    if (reuseRestPialDepth && init.pial?.triangles?.length) this.restPialDepths = new Map();
  }
  private include(cell: number) { return this.tissue.has(this.init.owner[cell]); }

  /** Cells of open space straight over a removed or partly taken brain cell (as `cavityOpening`). */
  private openingOf(cell: number) {
    const {shape: [nx, ny, nz], owner, outward: o, pial} = this.init, out: number[] = [];
    const x0 = Math.floor(cell / (ny * nz)), y0 = Math.floor(cell / nz) % ny, z0 = cell % nz;
    for (let t = 1; t <= OPENING_CELLS; t += .5) {
      const x = Math.round(x0 + t * o[0]), y = Math.round(y0 + t * o[1]), z = Math.round(z0 + t * o[2]);
      if (x < 0 || y < 0 || z < 0 || x >= nx || y >= ny || z >= nz) break;
      const c = (x * ny + y) * nz + z;
      if (!this.removed.has(c) && this.tissue.has(owner[c])) break;
      if (this.pialIndex && pial) {
        const i = this.pialIndex.nearest(x, y, z, 3);
        if (i < 0) break;
        const depth = (pial.positions[3 * i] - x) * pial.normals[3 * i] + (pial.positions[3 * i + 1] - y) * pial.normals[3 * i + 1] +
          (pial.positions[3 * i + 2] - z) * pial.normals[3 * i + 2];
        const len = Math.hypot(pial.normals[3 * i], pial.normals[3 * i + 1], pial.normals[3 * i + 2]) || 1;
        if (depth / len > OPENING_PIA_DEPTH) break;
      }
      out.push(c);
    }
    return out;
  }
  private setOpening(source: number, cells: number[] | null) {
    for (const c of this.openingBy.get(source) ?? []) {
      const k = (this.openingCount.get(c) ?? 1) - 1;
      if (k <= 0) { this.openingCount.delete(c); this.opening.delete(c); } else this.openingCount.set(c, k);
    }
    if (!cells?.length) { this.openingBy.delete(source); return; }
    this.openingBy.set(source, cells);
    for (const c of cells) { this.openingCount.set(c, (this.openingCount.get(c) ?? 0) + 1); this.opening.add(c); }
  }

  update(change: FieldCoreUpdate, force = false): CoreResult {
    const t0 = performance.now();
    const sources = new Set<number>();
    for (const c of change.removedDropped) { this.removed.delete(c); this.cavity.delete(c); sources.add(c); }
    for (const c of change.removedAdded) { this.removed.add(c); if (this.include(c)) this.cavity.add(c); sources.add(c); }
    for (const c of change.emptiedDropped) this.emptied.delete(c);
    for (const c of change.emptiedAdded) this.emptied.add(c);
    for (const [c, words] of change.partial) { if (words && this.include(c)) this.partial.set(c, words); else this.partial.delete(c); sources.add(c); }
    // Opening of each changed source, and of sources whose column a change may open or close (the cells below).
    const reopen = new Set<number>();
    const [, ny, nz] = this.init.shape;
    for (const c of sources) {
      reopen.add(c);
      const x = Math.floor(c / (ny * nz)), y = Math.floor(c / nz) % ny, z = c % nz, o = this.init.outward;
      for (let t = 1; t <= OPENING_CELLS + .5; t += .5) {
        const b = (Math.round(x - t * o[0]) * ny + Math.round(y - t * o[1])) * nz + Math.round(z - t * o[2]);
        if (this.openingBy.has(b) || this.cavity.has(b) || this.partial.has(b)) reopen.add(b);
      }
    }
    for (const c of reopen) {
      const brainSource = this.brain.has(this.init.owner[c]) && (this.cavity.has(c) || this.partial.has(c));
      this.setOpening(c, brainSource ? this.openingOf(c) : null);
    }
    const cells: FieldCells = {n: this.init.n, cavity: this.cavity, partial: this.partial, emptied: this.emptied,
      opening: this.opening, outward: this.init.outward, brain: (cell: number) => this.include(cell)};
    const u = this.wall.update(cells, force);
    const t1 = performance.now();
    for (const key of u.removed) this.restPialDepths?.delete(key);
    let filmsMs = 0;
    const sitesChanged = !!change.films;
    if (change.films) { this.sites = change.films.sites; this.down = change.films.down; }
    const changed = u.changed.map(chunk => {
      const out = this.attributes(chunk);
      const f0 = performance.now();
      const films = bleedingFilms(chunk.positions, this.sites, this.down, this.init.spacing, chunk.key);
      filmsMs += performance.now() - f0;
      return {...out, blood: films.blood, clot: films.clot};
    });
    let films: CoreResult['films'];
    if (sitesChanged) {
      const f0 = performance.now(), done = new Set(changed.map(c => c.key));
      films = [];
      for (const [key, chunk] of this.wall.chunks) if (!done.has(key)) {
        films.push({key, ...bleedingFilms(chunk.positions, this.sites, this.down, this.init.spacing, key)});
      }
      filmsMs += performance.now() - f0;
    }
    const t2 = performance.now();
    return {changed, removed: u.removed, films,
      timings: {cellsChanged: u.timings.cellsChanged, chunks: u.changed.length + u.removed.length, extractMs: t1 - t0, attributesMs: t2 - t1 - filmsMs, filmsMs, totalMs: t2 - t0}};
  }

  /** Depth from immutable registered pia, including the existing vertex fallback.
   * A missing near-pia probe stays separate from any wall-cap decision. */
  private restPialDepth(px: number, py: number, pz: number): number | null {
    const {pial} = this.init;
    if (!this.pialIndex || !pial) return null;
    const i = this.pialIndex.nearest(px, py, pz, 2.5);
    if (i < 0) return null;
    if (!this.pialDepth && pial.triangles?.length) {
      this.pialDepth = new PialDepthIndex(pial.positions, pial.normals, pial.triangles);
    }
    const nx = pial.normals[3 * i], ny = pial.normals[3 * i + 1], nz = pial.normals[3 * i + 2];
    const len = Math.hypot(nx, ny, nz) || 1;
    return this.pialDepth?.depth(px, py, pz, 2.5) ??
      ((pial.positions[3 * i] - px) * nx + (pial.positions[3 * i + 1] - py) * ny + (pial.positions[3 * i + 2] - pz) * nz) / len;
  }

  /** Per-vertex keep, tint and facing of one chunk (the laws of the legacy wall, per vertex). */
  private attributes(chunk: ChunkMesh): Omit<CoreChunk, 'blood' | 'clot'> {
    const {positions, normals} = chunk, count = positions.length / 3, {shape: [nx, ny, nz], owner, outward: o} = this.init;
    const keep = new Float32Array(count).fill(4), tint = new Float32Array(3 * count), open = new Float32Array(count), lighting = new Float32Array(3 * count);
    // Initial and new chunks have no prior positions to index. Each live chunk keeps one generation.
    const previous = this.restPialDepths?.get(chunk.key);
    const previousVertex = previous && previousWallVertex(positions, previous.positions);
    const rest = this.restPialDepths && {positions, signed: new Float64Array(count), known: new Uint8Array(count)};
    const ol = Math.hypot(o[0], o[1], o[2]) || 1;
    let top = -Infinity;
    for (let v = 0; v < count; v++) {
      const px = positions[3 * v], py = positions[3 * v + 1], pz = positions[3 * v + 2];
      const qx = normals[3 * v], qy = normals[3 * v + 1], qz = normals[3 * v + 2];
      lighting[3 * v] = -qx; lighting[3 * v + 1] = -qy; lighting[3 * v + 2] = -qz;
      const old = previousVertex?.(v) ?? -1;
      const depth = previous && old >= 0
        ? (previous.known[old] ? previous.signed[old] : null) : this.restPialDepth(px, py, pz);
      if (depth !== null) {
        keep[v] = depth;
        if (rest) {
          rest.known[v] = 1;
          rest.signed[v] = depth;
        }
      }
      if (keep[v] >= 4) {
        // No pia near: a face whose far side is not retained brain is the field's open top.
        const x = Math.round(px + .75 * qx), y = Math.round(py + .75 * qy), z = Math.round(pz + .75 * qz);
        const cell = x < 0 || y < 0 || z < 0 || x >= nx || y >= ny || z >= nz ? -1 : (x * ny + y) * nz + z;
        if (cell < 0 || this.removed.has(cell) || !this.tissue.has(owner[cell])) keep[v] = -1;
      }
      open[v] = (lighting[3 * v] * o[0] + lighting[3 * v + 1] * o[1] + lighting[3 * v + 2] * o[2]) / ol;
      if (keep[v] >= 0) top = Math.max(top, px * o[0] + py * o[1] + pz * o[2]);
    }
    if (rest) this.restPialDepths?.set(chunk.key, rest);
    // Tissue at the cut: the engine label just inside the wall, smoothed and sharpened (`cavityTissue.ts`).
    const {tissue} = wallTissueAttributes(this.tissueField, positions, normals, tint);
    return {key: chunk.key, positions, normals: lighting, ownerNormal: normals, indices: chunk.indices, keep, tint, tissue, open, top,
      values: chunk.values, half: halfClipValues(chunk.values, SDF_CLAMP), low: chunk.low, size: chunk.size};
  }
}

/** Nearest-point lookup in a bucket grid (cells of `size` voxels). */
class PointIndex {
  private readonly buckets = new Map<number, Int32Array>();
  private readonly points: Float32Array;
  private readonly size: number;
  constructor(points: Float32Array, size: number) {
    this.points = points; this.size = size;
    const lists = new Map<number, number[]>();
    for (let i = 0; i < points.length / 3; i++) {
      const k = PointIndex.key(Math.floor(points[3 * i] / size), Math.floor(points[3 * i + 1] / size), Math.floor(points[3 * i + 2] / size));
      const list = lists.get(k); if (list) list.push(i); else lists.set(k, [i]);
    }
    for (const [k, list] of lists) this.buckets.set(k, Int32Array.from(list));
  }
  private static key(x: number, y: number, z: number) { return ((x + 512) * 1024 + (y + 512)) * 1024 + (z + 512); }
  nearest(px: number, py: number, pz: number, reach: number) {
    const s = this.size, p = this.points;
    let best = reach * reach, found = -1;
    for (let x = Math.floor((px - reach) / s); x <= Math.floor((px + reach) / s); x++)
      for (let y = Math.floor((py - reach) / s); y <= Math.floor((py + reach) / s); y++)
        for (let z = Math.floor((pz - reach) / s); z <= Math.floor((pz + reach) / s); z++) {
          const list = this.buckets.get(PointIndex.key(x, y, z));
          if (!list) continue;
          for (let n = 0; n < list.length; n++) {
            const i = 3 * list[n], dx = p[i] - px, dy = p[i + 1] - py, dz = p[i + 2] - pz, d = dx * dx + dy * dy + dz * dz;
            if (d < best) { best = d; found = list[n]; }
          }
        }
    return found;
  }
}
