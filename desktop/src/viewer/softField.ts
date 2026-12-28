/** The soft tissue's own field, as the native world solves it: material pieces two cells wide, each with eight nodes, and the
 * displacement of every node (`softPiecesV1`, `softNodesV1`; `physics/soft_publish.hpp`).
 *
 * A drawn point follows the piece of tissue it belongs to: the one that holds the retained sample nearest to its rest place.
 * Two lips of a cut are different pieces, so each moves as its own tissue does and the cut stands open exactly as wide as the
 * contact families find it. One displacement per millimetre cell (`deformation`), averaged between cells, joined the lips. */
import type {NativeRows} from '../surgical-episode.ts';
import type {BufferAttribute, BufferGeometry} from 'three';
import {REST_NORMAL, REST_POSITION, forgetNativePose, markWritten} from './nativeWorld.ts';

/** Index of each drawn tissue's region in the world (bits above 24 of every key). */
export const SOFT_REGION: Readonly<Record<string, number>> = {scalp: 1, dura: 2};
const WORDS = 25, SPAN = 2, SAMPLES = 8;      // u32 words a piece; cells and quarter-millimetre samples along its edge
const REACH = 8;                              // samples: a drawn surface is a smoothed one and can stand off the tissue
const PLACES = 2 ** 30;
const SLOT = (1 << 24) - 1;

/** Sample steps, nearest first. */
const offsets = (() => {
  const all: [number, number, number, number][] = [];
  for (let x = -REACH; x <= REACH; x++) for (let y = -REACH; y <= REACH; y++) for (let z = -REACH; z <= REACH; z++) {
    const d = Math.hypot(x, y, z);
    if (d <= REACH) all.push([d, x, y, z]);
  }
  all.sort((a, b) => a[0] - b[0]);
  return Float64Array.from(all.flat());
})();

export class SoftField {
  /** Counts changes of the pieces, for the bindings of a geometry. */
  version = 0;
  /** Counts every change, of the pieces or of where they are. */
  stamp = 0;
  /** The elements a moving piece can carry a drawn point of: its own and those beside it. */
  private readonly live = new Set<number>();
  /** Whether a drawn point whose rest place is in this element can have moved. */
  moves(place: number) { return this.live.has(place); }
  /** Elements whose pieces changed at each version (null: every one). */
  private readonly changes = new Map<number, Set<number> | null>();
  private pieces?: NativeRows;
  private nodes?: NativeRows;
  private elements = new Map<number, number[]>();
  private readonly pieceBase = [0, 0, 0, 0, 0];
  private readonly nodeBase = [0, 0, 0, 0, 0];
  private rowOf = new Int32Array(0);
  /** Per piece row, its nodes in the arrays below. */
  private corner = new Int32Array(0);
  private moving = new Uint8Array(0);
  private u = new Float64Array(0);
  private grad = new Float64Array(0);
  private share = new Float64Array(0);

  /** Take the newest snapshots; `inverse` maps a displacement in millimetres to cells. False when nothing changed. */
  update(pieces: NativeRows, nodes: NativeRows | undefined, inverse: readonly number[]) {
    if (pieces === this.pieces && nodes === this.nodes) return false;
    if (pieces !== this.pieces) this.topology(pieces);
    this.nodes = nodes;
    this.motion(nodes, inverse);
    this.stamp++;
    return true;
  }
  private topology(next: NativeRows) {
    const last = this.pieces, changed = new Set<number>(), count = next.keys.length;
    const name = (rows: NativeRows, i: number) => (rows.keys[i] >>> 24) * PLACES + (rows.rows[WORDS * i] as number);
    let i = 0, j = 0;
    const held = last?.keys.length ?? 0;
    while (last && (i < held || j < count)) {
      const a = i < held ? last.keys[i] : Infinity, b = j < count ? next.keys[j] : Infinity;
      if (a === b) {
        for (let k = 0; k < WORDS; k++) if (last.rows[WORDS * i + k] !== next.rows[WORDS * j + k]) {
          changed.add(name(last, i)).add(name(next, j));
          break;
        }
        i++; j++;
      } else if (a < b) changed.add(name(last, i++));
      else changed.add(name(next, j++));
    }
    this.pieces = next;
    this.version++;
    this.changes.set(this.version, last ? changed : null);
    this.changes.delete(this.version - 64);
    this.elements = new Map();
    const slots = [0, 0, 0, 0], ends = [0, 0, 0, 0];
    for (let r = 0; r < count; r++) {
      const region = next.keys[r] >>> 24, place = name(next, r), list = this.elements.get(place);
      if (list) list.push(r); else this.elements.set(place, [r]);
      slots[region] = Math.max(slots[region], (next.keys[r] & SLOT) + 1);
      for (let c = 1; c <= 8; c++) ends[region] = Math.max(ends[region], (next.rows[WORDS * r + c] & SLOT) + 1);
    }
    for (let r = 0; r < 4; r++) {
      this.pieceBase[r + 1] = this.pieceBase[r] + slots[r];
      this.nodeBase[r + 1] = this.nodeBase[r] + ends[r];
    }
    this.rowOf = new Int32Array(this.pieceBase[4]).fill(-1);
    this.corner = new Int32Array(8 * count);
    this.moving = new Uint8Array(count);
    const n = this.nodeBase[4];
    this.u = new Float64Array(3 * n); this.grad = new Float64Array(9 * n); this.share = new Float64Array(n);
    for (let r = 0; r < count; r++) {
      const region = next.keys[r] >>> 24;
      this.rowOf[this.pieceBase[region] + (next.keys[r] & SLOT)] = r;
      for (let c = 0; c < 8; c++) {
        const node = this.nodeBase[region] + (next.rows[WORDS * r + 1 + c] & SLOT);
        this.corner[8 * r + c] = node;
        this.share[node]++;
      }
    }
  }
  private motion(nodes: NativeRows | undefined, li: readonly number[]) {
    const {u, grad, corner, moving, share} = this;
    u.fill(0); grad.fill(0);
    this.live.clear();
    const moved = new Set<number>();
    if (nodes) {
      const d = new Float32Array(nodes.rows.buffer as ArrayBuffer, nodes.rows.byteOffset, nodes.rows.length);
      for (let i = 0; i < nodes.keys.length; i++) {
        const region = nodes.keys[i] >>> 24, n = this.nodeBase[region] + (nodes.keys[i] & SLOT);
        if (n >= this.nodeBase[region + 1]) continue;
        for (let r = 0; r < 3; r++) u[3 * n + r] = li[3 * r] * d[3 * i] + li[3 * r + 1] * d[3 * i + 1] + li[3 * r + 2] * d[3 * i + 2];
      }
    }
    // The gradient at a node is the mean of its pieces', so that the light turns smoothly over a bent flap.
    for (let p = 0; p < moving.length; p++) {
      let any = false;
      for (let c = 0; c < 8 && !any; c++) {
        const n = 3 * corner[8 * p + c];
        any = u[n] !== 0 || u[n + 1] !== 0 || u[n + 2] !== 0;
      }
      moving[p] = any ? 1 : 0;
      if (!any) continue;
      moved.add((this.pieces!.keys[p] >>> 24) * PLACES + (this.pieces!.rows[WORDS * p] as number));
      for (let c = 0; c < 8; c++) {
        const n = corner[8 * p + c], w = 1 / (SPAN * share[n]);
        for (let a = 0; a < 3; a++) {
          const bit = 4 >> a, hi = 3 * corner[8 * p + (c | bit)], lo = 3 * corner[8 * p + (c & ~bit)];
          for (let r = 0; r < 3; r++) grad[9 * n + 3 * r + a] += w * (u[hi + r] - u[lo + r]);
        }
      }
    }
    for (const place of moved) around(place, p => { this.live.add(p); });
  }
  /** Every element that holds a piece, as `region * 2^30 + place`. */
  places() { return this.elements.keys(); }
  /** The elements changed since `version`, or null when all must be looked at. */
  changedSince(version: number) {
    const all = new Set<number>();
    for (let v = version + 1; v <= this.version; v++) {
      const some = this.changes.get(v);
      if (!some) return null;
      for (const place of some) all.add(place);
    }
    return all;
  }
  /** The stable slot of the piece whose retained sample is nearest to the rest point (cells), or -1. */
  bind(region: number, x: number, y: number, z: number) {
    const sx = (x + .5) * 4, sy = (y + .5) * 4, sz = (z + .5) * 4, bx = Math.floor(sx), by = Math.floor(sy), bz = Math.floor(sz);
    const rows = this.pieces!.rows;
    let best = Infinity, found = -1, heldPlace = -1, held: number[] | undefined;
    for (let o = 0; o < offsets.length; o += 4) {
      if (offsets[o] - .87 > best) break;
      const i = bx + offsets[o + 1], j = by + offsets[o + 2], k = bz + offsets[o + 3];
      if (i < 0 || j < 0 || k < 0) continue;
      const d = Math.hypot(i + .5 - sx, j + .5 - sy, k + .5 - sz);
      if (d >= best) continue;
      const place = region * PLACES + ((i >> 3) + (j >> 3) * 1024 + (k >> 3) * 1048576);
      if (place !== heldPlace) { heldPlace = place; held = this.elements.get(place); }
      if (!held) continue;
      const at = ((i & 7) * SAMPLES + (j & 7)) * SAMPLES + (k & 7);
      for (const row of held) if ((rows[WORDS * row + 9 + (at >> 5)] >>> (at & 31)) & 1) { best = d; found = row; break; }
    }
    return found < 0 ? -1 : this.pieces!.keys[found] & SLOT;
  }
  /** Move a rest point and its normal (cells) with the piece; false when the piece is in its place. */
  pose(region: number, slot: number, x: ArrayLike<number>, n: ArrayLike<number>, i: number, out: number[], outN: number[]) {
    const p = this.rowOf[this.pieceBase[region] + slot];
    if (p === undefined || p < 0 || !this.moving[p]) return false;
    const place = this.pieces!.rows[WORDS * p] as number, {u, grad, corner} = this;
    const tx = (x[i] + .5) / SPAN - (place & 1023), ty = (x[i + 1] + .5) / SPAN - ((place >>> 10) & 1023), tz = (x[i + 2] + .5) / SPAN - (place >>> 20);
    let dx = 0, dy = 0, dz = 0, a = 1, b = 0, c = 0, d = 0, e = 1, f = 0, g = 0, h = 0, k = 1;
    for (let q = 0; q < 8; q++) {
      const w = (q & 4 ? tx : 1 - tx) * (q & 2 ? ty : 1 - ty) * (q & 1 ? tz : 1 - tz), node = corner[8 * p + q], m = 3 * node, j = 9 * node;
      dx += w * u[m]; dy += w * u[m + 1]; dz += w * u[m + 2];
      a += w * grad[j]; b += w * grad[j + 1]; c += w * grad[j + 2];
      d += w * grad[j + 3]; e += w * grad[j + 4]; f += w * grad[j + 5];
      g += w * grad[j + 6]; h += w * grad[j + 7]; k += w * grad[j + 8];
    }
    out[0] = x[i] + dx; out[1] = x[i + 1] + dy; out[2] = x[i + 2] + dz;
    // A patch of surface turns by the cofactor of the gradient: it needs no inverse and keeps its side when tissue folds.
    const nx = n[i], ny = n[i + 1], nz = n[i + 2];
    outN[0] = (e * k - f * h) * nx + (f * g - d * k) * ny + (d * h - e * g) * nz;
    outN[1] = (c * h - b * k) * nx + (a * k - c * g) * ny + (b * g - a * h) * nz;
    outN[2] = (b * f - c * e) * nx + (c * d - a * f) * ny + (a * e - b * d) * nz;
    const l = Math.sqrt(outN[0] ** 2 + outN[1] ** 2 + outN[2] ** 2);
    if (l > 1e-9) { outN[0] /= l; outN[1] /= l; outN[2] /= l; } else { outN[0] = nx; outN[1] = ny; outN[2] = nz; }
    return true;
  }
}

interface Bindings {
  field: SoftField;
  rest: Float32Array;
  version: number;
  stamp: number;
  count: number;
  /** The elements of `home` that held a moved vertex. */
  live: Set<number>;
  /** Vertices (as offsets into the position array) by the element their rest place is in. */
  home: Map<number, number[]>;
  slot: Int32Array;
  moved: Uint8Array;
  /** With `parts`: the whole index, and the triangles whose corners are on different pieces. */
  whole?: Uint32Array | Uint16Array;
  between: number[];
}
export interface SoftPoseOptions {
  /** A rest point (cells) that belongs to what the layer lies on: it stays. */
  held?: (x: number, y: number, z: number) => boolean;
  /** Leave out a triangle whose corners have come apart: tissue parts there, it does not stretch into a curtain. */
  parts?: boolean;
}
/** An edge (cells) that has grown by more than this is between two pieces that have parted (scalp tears at 0.26 strain). */
const parted = (now: number, rest: number) => now > 1.6 * rest + .4;
const bindings = new WeakMap<BufferGeometry, Bindings>();
function around(place: number, visit: (place: number) => void) {
  const region = Math.floor(place / PLACES), at = place % PLACES, x = at & 1023, y = (at >>> 10) & 1023, z = at >>> 20;
  for (let i = Math.max(0, x - 1); i <= x + 1; i++) for (let j = Math.max(0, y - 1); j <= y + 1; j++)
    for (let k = Math.max(0, z - 1); k <= z + 1; k++) visit(region * PLACES + i + 1024 * j + 1048576 * k);
}

/** Pose a sheet, a clipped edge or a cut wall in place from its rest attributes, each vertex with its own piece. */
export function poseSoftGeometry(geometry: BufferGeometry, field: SoftField, region: number, make: (array: Float32Array) => BufferAttribute,
  {held: stays, parts = false}: SoftPoseOptions = {}) {
  const position = geometry.getAttribute('position') as BufferAttribute, normal = geometry.getAttribute('normal') as BufferAttribute;
  if (!position || !normal) return 0;
  let rest = geometry.getAttribute(REST_POSITION), restN = geometry.getAttribute(REST_NORMAL);
  if (!rest || !restN) {
    rest = make(Float32Array.from(position.array as Float32Array)); restN = make(Float32Array.from(normal.array as Float32Array));
    geometry.setAttribute(REST_POSITION, rest); geometry.setAttribute(REST_NORMAL, restN);
  }
  const R = rest.array as Float32Array, RN = restN.array as Float32Array, P = position.array as Float32Array, N = normal.array as Float32Array;
  let held = bindings.get(geometry);
  const fresh = !held || held.field !== field || held.rest !== R;
  if (!held || fresh) {
    const home = new Map<number, number[]>();
    for (let i = 0; i < R.length; i += 3) {
      const x = Math.floor((R[i] + .5) / SPAN), y = Math.floor((R[i + 1] + .5) / SPAN), z = Math.floor((R[i + 2] + .5) / SPAN);
      if (x < 0 || y < 0 || z < 0) continue;
      const place = region * PLACES + x + 1024 * y + 1048576 * z, list = home.get(place);
      if (list) list.push(i); else home.set(place, [i]);
    }
    // A new patch inherits posed coordinates with its rest attributes: every vertex is looked at once.
    held = {field, rest: R, version: -1, stamp: -1, count: 0, live: new Set(home.keys()), home, slot: new Int32Array(R.length / 3).fill(-1), moved: new Uint8Array(R.length / 3).fill(1),
      whole: parts && geometry.index ? geometry.index.array.slice() as Uint32Array : undefined, between: []};
    bindings.set(geometry, held);
    forgetNativePose(geometry);
  }
  // Nothing has moved or parted since this piece was posed: it stands as it is.
  if (held.version === field.version && held.stamp === field.stamp) return held.count;
  const {home, slot, moved} = held;
  if (held.version !== field.version) {
    const changed = held.version < 0 ? null : field.changedSince(held.version), places = new Set<number>();
    for (const place of changed ?? field.places()) if (Math.floor(place / PLACES) === region) around(place, p => { if (home.has(p)) places.add(p); });
    if (!changed) slot.fill(-1);
    for (const place of places) for (const i of home.get(place)!) slot[i / 3] = stays?.(R[i], R[i + 1], R[i + 2]) ? -1 : field.bind(region, R[i], R[i + 1], R[i + 2]);
    held.version = field.version;
    const whole = held.whole;
    if (whole && (places.size || !changed)) {
      const between: number[] = [];
      for (let t = 0; t < whole.length; t += 3) {
        const a = slot[whole[t]];
        if (a !== slot[whole[t + 1]] || a !== slot[whole[t + 2]]) between.push(t);
      }
      restoreTriangles(geometry, held);
      held.between = between;
    }
  }
  const out = [0, 0, 0], outN = [0, 0, 0];
  let count = 0, lo = P.length, hi = 0;
  const live = new Set<number>();
  for (const [place, list] of home) if (field.moves(place) || held.live.has(place)) for (const i of list) {
    const v = i / 3;
    const m = slot[v] >= 0 && field.pose(region, slot[v], R, RN, i, out, outN);
    if (!m && !moved[v]) continue;
    moved[v] = m ? 1 : 0;
    if (m) { count++; live.add(place); }
    for (let j = 0; j < 3; j++) {
      const p = Math.fround(m ? out[j] : R[i + j]), q = Math.fround(m ? outN[j] : RN[i + j]);
      if (P[i + j] === p && N[i + j] === q) continue;
      P[i + j] = p; N[i + j] = q;
      if (i < lo) lo = i;
      if (i + 3 > hi) hi = i + 3;
    }
  }
  held.live = live; held.stamp = field.stamp; held.count = count;
  if (hi > lo) {
    markWritten(geometry, [position, normal], lo, hi);
    if (held.whole) partTriangles(geometry, held, P);
  }
  return count;
}
function restoreTriangles(geometry: BufferGeometry, {whole, between}: Bindings) {
  const index = geometry.index!.array as Uint32Array;
  for (const t of between) for (let k = 0; k < 3; k++) index[t + k] = whole![t + k];
}
function partTriangles(geometry: BufferGeometry, {whole, between, rest}: Bindings, P: Float32Array) {
  const index = geometry.index!.array as Uint32Array;
  const edge = (X: Float32Array, a: number, b: number) => Math.hypot(X[3 * a] - X[3 * b], X[3 * a + 1] - X[3 * b + 1], X[3 * a + 2] - X[3 * b + 2]);
  let changed = false;
  for (const t of between) {
    const a = whole![t], b = whole![t + 1], c = whole![t + 2];
    const open = parted(edge(P, a, b), edge(rest, a, b)) || parted(edge(P, b, c), edge(rest, b, c)) || parted(edge(P, c, a), edge(rest, c, a));
    const second = open ? a : b, third = open ? a : c;
    if (index[t] === a && index[t + 1] === second && index[t + 2] === third) continue;
    index[t] = a; index[t + 1] = second; index[t + 2] = third;
    changed = true;
  }
  if (changed) geometry.index!.needsUpdate = true;
}
