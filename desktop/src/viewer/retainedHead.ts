/** Ownership of the fixed and reflected material. The diagnostic build
 * exposes literal sample faces. The working display reconstructs the
 * surface on the same connected components before posing each flap. */
import {posedLeaf, SheetPieces, stationaryDura} from './retainedLeaf.ts';
import {openingRim, formRetainedSurface, type BodyMotion} from './retainedSurface.ts';
import {inverseAffine, transformPoint, type Affine, type Point3, type Shape3} from './coordinates.ts';
import {sourceVoxel} from './exposureAnatomy.ts';
import {decodeBase64, nativeBandEdits, type MaterialBoundaryView, type MaterialBoundaryRow} from './materialBoundarySurface.ts';
import type {OperativeExposureBody} from '../operative-exposure-types';

interface DisplayOptions {
  layer?: 'scalp' | 'dura' | 'bone';
  /** The prepared approach uses columns only when its axis is the third grid axis. */
  columnar?: boolean;
  motion?: BodyMotion;
  /** Finish the lighting of each newly fitted piece of the stationary membrane. Keep one function for as long
   * as its inputs last: a new one fits every piece again. */
  finishSheet?: (part: HeadGeometry) => void;
  /** Fit every piece again on each change, for comparison. */
  whole?: boolean;
  /** The stationary membrane as its worker fitted it (`membraneFit.ts`). */
  fitted?: HeadGeometry;
}

export interface HeadGeometry {
  positions: Float32Array;
  normals: Float32Array;
  indices: Uint32Array;
  cells: Int32Array;
  faceCells: Int32Array;
  conforming?: boolean;
  /** `finishSheet` has already lit every piece of this membrane. */
  finished?: boolean;
}

/** A sparse cache of actual loss. Native wall rows also include negative-key
 * extensions and signed-distance stencils, neither of which owns material. */
export class RetainedHead {
  private owner?: Uint16Array;
  private labels = new Set<number>();
  private keys: number[] = [];
  private absent = new Set<number>();
  private masks = new Map<number, number[]>();
  private band?: MaterialBoundaryView | null;
  private removed?: ReadonlySet<number>;
  private body?: OperativeExposureBody;
  private n = 4;
  private sheet = new SheetPieces();
  /** The last fitted flap. Losing a cell of the bed does not move it. */
  private leaf?: {members: number[]; part: HeadGeometry};
  /** What the last accepted change was, for the hidden timing record. */
  reason = '';

  /** Pial cells with less than 64 samples in the uncut grid. The native
   * cut wall only transmits the rows near actual edits. */
  static rest(owner: Uint16Array, labels: Set<number>, encoded: string) {
    const bytes = decodeBase64(encoded);
    if (bytes.byteLength % 12) throw Error('Partial native rest mask');
    const sheet = new RetainedHead();
    sheet.update(owner, labels, new Set(), undefined, null);
    const data = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    for (let i = 0; i < bytes.byteLength; i += 12) {
      const cell = data.getUint32(i, true);
      if (cell >= owner.length) throw Error('Native rest mask outside grid');
      if (labels.has(owner[cell])) sheet.masks.set(cell, [data.getUint32(i+4, true), data.getUint32(i+8, true)]);
    }
    return sheet;
  }

  update(owner: Uint16Array, labels: Set<number>, removed: ReadonlySet<number>,
         body: OperativeExposureBody | undefined, band: MaterialBoundaryView | null) {
    const reset = owner !== this.owner || this.labels.size !== labels.size || [...labels].some(k => !this.labels.has(k));
    let changed = reset;
    if (reset) this.sheet = new SheetPieces();
    const why = reset ? ['owner'] : [];
    const note = (name: string, before: boolean) => { if (changed && !before) why.push(name); };
    if (this.body !== body) {
      const old = this.body;
      const gone = old?.removedCells ?? [], missing = body?.removedCells ?? [];
      const moved = !body || !old || old.cells.length !== body.cells.length ||
        gone.length !== missing.length || gone.some((k, i) => k !== missing[i]) ||
        body.cells.some((k, i) => k !== old.cells[i] ||
          body.centersMm[i].some((x, d) => old.centersMm[i][d] !== x));
      changed ||= moved;
      if (moved) this.leaf = undefined;
      note('pose', reset);
    }
    if (reset) {
      this.owner = owner;
      this.labels = new Set(labels);
      this.keys = [];
      for (let i = 0; i < owner.length; i++) if (labels.has(owner[i])) this.keys.push(i);
    }
    this.body = body;
    if (reset || removed !== this.removed) {
      const missing = new Set<number>();
      for (const key of removed) if (labels.has(owner[key])) missing.add(key);
      const before = changed;
      changed ||= missing.size !== this.absent.size || [...missing].some(k => !this.absent.has(k));
      note('cells', before);
      this.absent = missing;
      this.removed = removed;
    }
    if (reset || band !== this.band) {
      const edit = band && nativeBandEdits.get(band);
      const n = band?.subSamplesPerAxis ?? 4;
      const before = changed;
      const incremental = !reset && edit && this.band?.bandDigest === edit.base && this.n === n;
      const seen = !incremental && this.masks.size ? new Set<number>() : undefined;
      const read = (row: MaterialBoundaryRow) => {
        const [key, , words] = row;
        if (key < 0 || !labels.has(owner[key])) return;
        const next = Array.isArray(words) && words.some(w => (w >>> 0) !== 0xffffffff) ? words : undefined;
        if (next) seen?.add(key);
        const last = this.masks.get(key);
        if (next === last || (next && last && next.length === last.length && next.every((v, i) => v === last[i]))) return;
        if (next) this.masks.set(key, next);
        else this.masks.delete(key);
        changed = true;
      };
      if (incremental) {
        for (const key of edit.drop) if (this.masks.delete(key)) changed = true;
        for (const row of edit.set) read(row);
      } else {
        changed ||= this.n !== n;
        for (const row of band?.rows ?? []) read(row);
        if (seen) for (const key of this.masks.keys()) if (!seen.has(key)) {
          this.masks.delete(key);
          changed = true;
        }
      }
      this.n = n;
      this.band = band;
      note('samples', before);
    }
    this.reason = why.join('+');
    return changed;
  }

  get cellKeys(): readonly number[] { return this.keys; }
  /** For each of `cellKeys`, whether the whole cell is there and in its place. Undefined where part of one is: that surface is not
   * the fitted membrane. */
  wholeCells(): Uint8Array | undefined {
    const moved = new Set(this.body?.cells), gone = new Set(this.body?.removedCells), out = new Uint8Array(this.keys.length);
    for (let i = 0; i < out.length; i++) {
      const key = this.keys[i];
      if (this.absent.has(key) || gone.has(key) || moved.has(key)) continue;
      const bits = this.masks.get(key);
      if (bits?.some(Boolean)) return;
      if (!bits) out[i] = 1;
    }
    return out;
  }

  surface(shape: Shape3, affine: Affine, options: DisplayOptions = {}) {
    return this.boundary(shape, affine, options);
  }

  /** Literal faces are for the hidden comparison and cell-level tests. */
  build(shape: Shape3, affine: Affine) {
    return this.boundary(shape, affine);
  }

  private boundary(shape: Shape3, affine: Affine, display?: DisplayOptions) {
    const {motion, layer, columnar, finishSheet, whole, fitted} = display ?? {};
    if (whole) {
      this.sheet = new SheetPieces();
      this.leaf = undefined;
    }
    const missing = new Set(this.absent);
    const centres = new Map<number, Point3>();
    const inverse = inverseAffine(affine);
    if (this.body) {
      for (const key of this.body.removedCells ?? []) missing.add(key);
      this.body.cells.forEach((key, i) => centres.set(key, transformPoint(inverse, this.body!.centersMm[i])));
    }
    const full = new Uint8Array(shape[0] * shape[1] * shape[2]);
    const fixed = new Faces(shape, this.n), posed = new Faces(shape, this.n);
    const strides = [shape[1] * shape[2], shape[2], 1];
    for (const key of this.keys) {
      if (missing.has(key) || centres.has(key)) continue;
      const bits = this.masks.get(key);
      full[key] = !bits ? 1 : bits.some(Boolean) ? 2 : 0;
    }
    const masks = this.masks, n = this.n, step = [n*n, n, 1];
    function box(faces: Faces, key: number, start: Point3, mask: number[] | undefined, free: boolean) {
      const cell = sourceVoxel(key, shape);
      const kept = (words: number[], b: number) => !!(words[b >>> 5] & (1 << (b & 31)));
      for (let d = 0; d < 3; d++) for (const sign of [-1, 1]) {
        const u = (d + 1) % 3, v = (d + 2) % 3;
        const other = key + sign * strides[d];
        const neighbour = free || cell[d] + sign < 0 || cell[d] + sign >= shape[d] ? 0 : full[other];
        if (!mask && neighbour !== 2) {
          if (!neighbour) faces.quad(key, start, n, d, sign);
          continue;
        }
        // Only subdivide partial cells and the adjacent faces of their neighbours.
        const last = sign > 0 ? n - 1 : 0;
        // Tile a plane without joining across cell, material, or depth.
        // A mostly intact quarter-cell face costs one quad, not sixteen.
        for (let c = mask ? 0 : last; c <= (mask ? n - 1 : last); c++) {
          const plane = new Uint8Array(n*n);
          let any = false;
          for (let a = 0; a < n; a++) for (let b = 0; b < n; b++) {
            const offset = a * step[u] + b * step[v], bit = offset + c * step[d];
            if (mask && !kept(mask, bit)) continue;
            if (c !== last ? kept(mask!, bit + sign * step[d]) :
              neighbour === 1 || (neighbour === 2 && kept(masks.get(other)!, offset + (n - 1 - last) * step[d]))) continue;
            plane[a*n+b] = 1;
            any = true;
          }
          if (!any) continue;
          for (let a = 0; a < n; a++) for (let b = 0; b < n; b++) if (plane[a*n+b]) {
            let end = b+1, stop = a+1;
            while (end < n && plane[a*n+end]) end++;
            rows: while (stop < n) {
              for (let k = b; k < end; k++) if (!plane[stop*n+k]) break rows;
              stop++;
            }
            for (let k = a; k < stop; k++) plane.fill(0, k*n+b, k*n+end);
            const p: Point3 = [...start];
            p[u] += a; p[v] += b; p[d] += c;
            faces.quad(key, p, 1, d, sign, stop-a, end-b);
          }
        }
      }
    }
    const smooth = fitted ? fitted : layer === 'dura' && this.body ? stationaryDura(this.keys, full, shape, affine, this.sheet, finishSheet) : undefined;
    if (!smooth) for (const key of this.keys) {
      if (full[key]) {
        const p = sourceVoxel(key, shape);
        box(fixed, key, [p[0]*n, p[1]*n, p[2]*n], this.masks.get(key), false);
      } else if (!display && centres.has(key) && !missing.has(key)) {
        // Contact moves each cell as a translated grid-aligned box. Adjacent
        // boxes in material coordinates may no longer touch after reflection.
        posed.nextCell();
        const p = centres.get(key)!;
        box(posed, key, [p[0]*n, p[1]*n, p[2]*n], this.masks.get(key), true);
      }
    }
    const base = smooth ?? fixed.finish();
    if (display && !smooth) {
      const bone = layer === 'bone';
      let rim;
      if (columnar && layer) {
        const open = new Set<number>();
        for (const key of this.keys) if (!full[key]) open.add(key);
        if (open.size) rim = openingRim(shape, this.keys, open, bone);
      }
      const detail = layer === 'dura' && [...this.masks.values()].some(m => m.some(Boolean)) ? this.n : undefined;
      formRetainedSurface(base, affine, {bone, rim, detail});
      // The skin, its underside and its layered incision lip move on
      // their own source bindings. Only the bed comes from this mesh.
      if (layer === 'scalp') return {fixed: base, posed: posed.finish()};
    }
    if (display && centres.size && !motion) throw Error('A reflected surface requires a measured pose');
    if (motion && centres.size) {
      // Separate cut pieces before sharing vertices. A distant fragment
      // must never pull a vertex over a gap to its former neighbour.
      for (const key of this.keys) full[key] = 0;
      const waiting = new Set([...centres.keys()].filter(k => !missing.has(k) &&
        this.labels.has(this.owner![k]) && (!masks.has(k) || masks.get(k)!.some(Boolean))));
      const intact = waiting.size;
      for (const seed of waiting) {
        waiting.delete(seed);
        const members = [seed];
        for (const key of members) {
          const p = sourceVoxel(key, shape), a = centres.get(key)!;
          full[key] = masks.has(key) ? 2 : 1;
          for (let axis = 0; axis < 3; axis++) for (const sign of [-1, 1]) {
            const next = key + strides[axis]*sign;
            if (p[axis]+sign < 0 || p[axis]+sign >= shape[axis] || !waiting.has(next)) continue;
            const b = centres.get(next)!;
            if (a.some((x, i) => Math.abs(x-b[i]) > 1+1e-6)) continue;
            members.push(next);
            waiting.delete(next);
          }
        }
        const origin = sourceVoxel(seed, shape), point = centres.get(seed)!;
        // A lifted bone flap still has a curved table even under pure
        // translation. A translated thin sheet keeps its measured thickness.
        const translatedSheet = layer === 'dura' && members.every(k => sourceVoxel(k,shape).every((x,i) =>
          Math.abs(x-origin[i]-(centres.get(k)![i]-point[i])) < 1e-6));
        if (!translatedSheet && (layer === 'bone' || layer === 'dura') && members.length === intact && members.every(k => !masks.has(k))) {
          const held = this.leaf?.members;
          if (held?.length === members.length && members.every((k, i) => k === held[i])) return {fixed: base, posed: this.leaf!.part};
          const leaf = posedLeaf(members, centres, affine, layer);
          if (leaf) {
            this.leaf = {members, part: leaf};
            return {fixed: base, posed: leaf};
          }
        }
        posed.nextCell();
        for (const key of members) {
          const p = sourceVoxel(key, shape);
          box(posed, key, [p[0]*n, p[1]*n, p[2]*n], masks.get(key), false);
        }
        for (const key of members) full[key] = 0;
      }
    }
    const moved = posed.finish();
    if (motion) formRetainedSurface(moved, affine, {motion});
    return {fixed: base, posed: moved};
  }
}

class Faces {
  private positions: number[] = [];
  private normals: number[] = [];
  private cells: number[] = [];
  private triangles: number[] = [];
  private faceCells: number[] = [];
  private ids = new Map<number, number>();
  private n: number;
  private stride: number[];

  constructor(shape: Shape3, n: number) {
    this.stride = [(shape[1] * n + 1) * (shape[2] * n + 1), shape[2] * n + 1, 1];
    this.n = n;
  }

  nextCell() { this.ids.clear(); }

  quad(key: number, low: Point3, size: number, d: number, sign: number, width = size, height = size) {
    const p: Point3 = [...low];
    const u = (d + 1) % 3, v = (d + 2) % 3;
    if (sign > 0) p[d] += size;
    const vertex = () => {
      const k = p[0]*this.stride[0] + p[1]*this.stride[1] + p[2];
      let id = this.ids.get(k);
      if (id === undefined) {
        id = this.cells.length;
        this.ids.set(k, id);
        this.positions.push(p[0]/this.n - .5, p[1]/this.n - .5, p[2]/this.n - .5);
        this.normals.push(0, 0, 0);
        this.cells.push(key);
      }
      this.normals[id*3+d] += sign * size;
      return id;
    };
    const a = vertex();
    p[u] += width;
    const b = vertex();
    p[v] += height;
    const c = vertex();
    p[u] -= width;
    const e = vertex();
    this.faceCells.push(key, key);
    if (sign > 0) this.triangles.push(a,b,c, a,c,e);
    else this.triangles.push(a,e,c, a,c,b);
  }

  finish(): HeadGeometry {
    const normals = new Float32Array(this.normals.length);
    for (let i = 0; i < this.cells.length; i++) {
      const offset = 3*i;
      const x = this.normals[offset], y = this.normals[offset+1], z = this.normals[offset+2];
      const length = Math.hypot(x,y,z);
      if (!length) normals[offset+2] = 1;
      else {
        normals[offset] = x/length;
        normals[offset+1] = y/length;
        normals[offset+2] = z/length;
      }
    }
    return {positions: Float32Array.from(this.positions), normals, indices: Uint32Array.from(this.triangles),
      cells: Int32Array.from(this.cells), faceCells: Int32Array.from(this.faceCells)};
  }
}
