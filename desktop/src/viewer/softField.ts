/** The soft tissue's own field, as the native world solves it: material pieces two cells wide, each with eight nodes, and the
 * displacement of every node (`softPiecesV1`, `softNodesV1`; `physics/soft_publish.hpp`).
 *
 * A drawn point follows the piece of tissue it belongs to: the one that holds the retained sample nearest to its rest place.
 * Two lips of a cut are different pieces, so each moves as its own tissue does and the cut stands open exactly as wide as the
 * contact families find it. One displacement per millimetre cell (`deformation`), averaged between cells, joined the lips. */
import type {NativeRows} from '../surgical-episode.ts';
import {Sphere, Vector3, type BufferAttribute, type BufferGeometry} from 'three';
import {useReference} from './referencePaths.ts';
import {markProbeTriangles, probeState} from './sourcePickingBvh.ts';
import {REST_NORMAL, REST_POSITION, forgetNativePose, markWritten} from './nativeWorld.ts';

/** Index of each drawn tissue's region in the world (bits above 24 of every key). */
export const SOFT_REGION: Readonly<Record<string, number>> = {scalp: 1, dura: 2};
const WORDS = 25, SPAN = 2, SAMPLES = 8;      // u32 words a piece; cells and quarter-millimetre samples along its edge
const REACH = 8;                              // samples: a drawn surface is a smoothed one and can stand off the tissue
const PLACES = 2 ** 30;
const INSIDE = .5;                            // cells behind a drawn surface, where its own tissue is looked for
const BELOW = 2.5;                            // cells below the drawn skin, which is smooth, down to its tissue, which is not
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

/** Where the steps of a squared length or more begin. */
const firstAt = (() => {
  const out = new Int32Array(REACH * REACH + 1);
  for (let q = 0, o = 0; q <= REACH * REACH; q++) {
    while (o < offsets.length && Math.round(offsets[o] ** 2) < q) o += 4;
    out[q] = o;
  }
  return out;
})();
interface Holders {slots: Int32Array; box: number[]}

export class SoftField {
  /** Counts changes of the pieces, for the bindings of a geometry. */
  version = 0;
  /** Counts every change, of the pieces or of where they are. */
  stamp = 0;
  /** The elements a moving piece can carry a drawn point of: its own and those beside it. */
  private readonly live = new Set<number>();
  /** Whether a drawn point whose rest place is in this element can have moved, and every such element. */
  moves(place: number) { return this.live.has(place); }
  moving(): ReadonlySet<number> { return this.live; }
  /** Elements whose pieces changed at each version (null: every one). */
  private readonly changes = new Map<number, Set<number> | null>();
  private pieces?: NativeRows;
  private nodes?: NativeRows;
  private elements = new Map<number, number[]>();
  /** Per piece row, the number it keeps for as long as it has the same samples; `rowOf` goes back. */
  private ids = new Int32Array(0);
  private nextId = 0;
  private readonly nodeBase = [0, 0, 0, 0, 0];
  private rowOf = new Int32Array(0);
  /** Per piece row, its nodes in the arrays below. */
  private corner = new Int32Array(0);
  private displaced = new Uint8Array(0);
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
    const last = this.pieces, lastElements = this.elements, lastIds = this.ids, changed = new Set<number>(), count = next.keys.length;
    const name = (rows: NativeRows, i: number) => (rows.keys[i] >>> 24) * PLACES + (rows.rows[WORDS * i] as number);
    this.pieces = next;
    this.elements = new Map();
    this.ids = new Int32Array(count);
    for (let r = 0; r < count; r++) {
      const place = name(next, r), list = this.elements.get(place);
      if (list) list.push(r); else this.elements.set(place, [r]);
    }
    // A piece is known by its place and its samples: the world may number it anew whenever tissue beside it is taken in.
    const alike = (p: number, q: number) => {
      for (let k = 9; k < WORDS; k++) if (last!.rows[WORDS * p + k] !== next.rows[WORDS * q + k]) return false;
      return true;
    };
    for (const [place, list] of this.elements) {
      const before = lastElements.get(place) ?? [], same = before.length === list.length && list.every((q, i) => alike(before[i], q)), free = new Set(before);
      list.forEach((q, i) => {
        const p = same ? before[i] : before.find(p => free.has(p) && alike(p, q));
        if (p !== undefined) free.delete(p);
        this.ids[q] = p === undefined ? this.nextId++ : lastIds[p];
      });
      if (!same) changed.add(place);
    }
    for (const place of lastElements.keys()) if (!this.elements.has(place)) changed.add(place);
    this.version++;
    this.changes.set(this.version, last ? changed : null);
    this.changes.delete(this.version - 64);
    if (last) for (const place of changed) this.holders.delete(place); else this.holders.clear();
    const ends = [0, 0, 0, 0];
    for (let r = 0; r < count; r++) {
      const region = next.keys[r] >>> 24;
      for (let c = 1; c <= 8; c++) ends[region] = Math.max(ends[region], (next.rows[WORDS * r + c] & SLOT) + 1);
    }
    for (let r = 0; r < 4; r++) this.nodeBase[r + 1] = this.nodeBase[r] + ends[r];
    this.rowOf = new Int32Array(this.nextId).fill(-1);
    this.corner = new Int32Array(8 * count);
    this.displaced = new Uint8Array(count);
    const n = this.nodeBase[4];
    this.u = new Float64Array(3 * n); this.grad = new Float64Array(9 * n); this.share = new Float64Array(n);
    for (let r = 0; r < count; r++) {
      const region = next.keys[r] >>> 24;
      this.rowOf[this.ids[r]] = r;
      for (let c = 0; c < 8; c++) {
        const node = this.nodeBase[region] + (next.rows[WORDS * r + 1 + c] & SLOT);
        this.corner[8 * r + c] = node;
        this.share[node]++;
      }
    }
  }
  private motion(nodes: NativeRows | undefined, li: readonly number[]) {
    const {u, grad, corner, displaced, share} = this;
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
    for (let p = 0; p < displaced.length; p++) {
      let any = false;
      for (let c = 0; c < 8 && !any; c++) {
        const n = 3 * corner[8 * p + c];
        any = u[n] !== 0 || u[n + 1] !== 0 || u[n + 2] !== 0;
      }
      displaced[p] = any ? 1 : 0;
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
  holds(place: number) { return this.elements.has(place); }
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
  private readonly bySample = useReference('native-soft-bind');
  /** Go through every point of a surface for its bounds after each pose (`native-soft-bounds`). */
  readonly wholeBounds = useReference('native-soft-bounds');
  /** How far behind a drawn point its tissue is looked for (cells). */
  readonly inside = useReference('native-soft-nearest') ? 0 : INSIDE;
  /** The piece (its number + 1, or 0) that holds each sample of an element, and the box of the samples held, for the elements asked about since they last changed. */
  private readonly holders = new Map<number, Holders | null>();
  /** The holders of an element and those beside it: the points of one element are looked up together. */
  private readonly beside: (Holders | null)[] = new Array(27).fill(null);
  private besideOf = '';
  private besideAny = false;
  private holdersOf(place: number) {
    const was = this.holders.get(place);
    if (was !== undefined) return was;
    const list = this.elements.get(place), {rows} = this.pieces!, slots = new Int32Array(SAMPLES ** 3), box = [SAMPLES, SAMPLES, SAMPLES, -1, -1, -1];
    for (const row of list ?? []) for (let at = 0; at < slots.length; at++) if (!slots[at] && ((rows[WORDS * row + 9 + (at >> 5)] >>> (at & 31)) & 1)) {
      slots[at] = this.ids[row] + 1;
      [at >> 6, at >> 3 & 7, at & 7].forEach((p, r) => { box[r] = Math.min(box[r], p); box[r + 3] = Math.max(box[r + 3], p); });
    }
    const held = box[3] < 0 ? null : {slots, box};
    this.holders.set(place, held);
    return held;
  }
  private gather(region: number, x: number, y: number, z: number) {
    const name = `${this.version},${region},${x},${y},${z}`;
    if (name === this.besideOf) return;
    this.besideOf = name; this.besideAny = false;
    for (let q = 0; q < 27; q++) {
      const i = x - 1 + (q / 9 | 0), j = y - 1 + (q / 3 | 0) % 3, k = z - 1 + q % 3;
      const held = this.beside[q] = i < 0 || j < 0 || k < 0 ? null : this.holdersOf(region * PLACES + i + 1024 * j + 1048576 * k);
      if (held) this.besideAny = true;
    }
  }
  /** How many steps the nearest held sample is away at least. */
  private apart(x: number, y: number, z: number) {
    let least = Infinity;
    for (let q = 0; q < 27; q++) {
      const box = this.beside[q]?.box;
      if (!box) continue;
      const i = 8 * ((q / 9 | 0) - 1), j = 8 * ((q / 3 | 0) % 3 - 1), k = 8 * (q % 3 - 1);
      const u = Math.max(0, i + box[0] - x, x - i - box[3]), v = Math.max(0, j + box[1] - y, y - j - box[4]), w = Math.max(0, k + box[2] - z, z - k - box[5]);
      least = Math.min(least, u * u + v * v + w * w);
    }
    return least;
  }
  /** The number (`ids`) of the piece whose retained sample is nearest to the rest point (cells), or -1. */
  bind(region: number, x: number, y: number, z: number) {
    if (this.bySample) return this.bindBySample(region, x, y, z);
    const sx = (x + .5) * 4, sy = (y + .5) * 4, sz = (z + .5) * 4, bx = Math.floor(sx), by = Math.floor(sy), bz = Math.floor(sz);
    const ex = bx >> 3, ey = by >> 3, ez = bz >> 3, {beside} = this;
    this.gather(region, ex, ey, ez);
    if (!this.besideAny) return -1;
    const least = this.apart(bx & 7, by & 7, bz & 7);
    if (least > REACH * REACH) return -1;
    let best = Infinity, near = Infinity, found = 0;   // the least distance squared, and itself
    for (let o = firstAt[least]; o < offsets.length; o += 4) {
      if (offsets[o] - .87 > near) break;
      const i = bx + offsets[o + 1], j = by + offsets[o + 2], k = bz + offsets[o + 3];
      const held = beside[9 * ((i >> 3) - ex + 1) + 3 * ((j >> 3) - ey + 1) + (k >> 3) - ez + 1];
      if (!held) continue;
      const holder = held.slots[((i & 7) * SAMPLES + (j & 7)) * SAMPLES + (k & 7)];
      if (!holder) continue;
      const d = (i + .5 - sx) ** 2 + (j + .5 - sy) ** 2 + (k + .5 - sz) ** 2;
      if (d < best) { best = d; near = Math.sqrt(d); found = holder; }
    }
    return found - 1;
  }
  /** The piece that holds the sample at a rest point (cells), or -1. */
  private at(region: number, x: number, y: number, z: number) {
    const i = Math.floor((x + .5) * 4), j = Math.floor((y + .5) * 4), k = Math.floor((z + .5) * 4);
    if (i < 0 || j < 0 || k < 0) return -1;
    const held = this.holdersOf(region * PLACES + (i >> 3) + 1024 * (j >> 3) + 1048576 * (k >> 3));
    return held ? held.slots[((i & 7) * SAMPLES + (j & 7)) * SAMPLES + (k & 7)] - 1 : -1;
  }
  /** The same for anyone who asks where tissue is. */
  holder(region: number, x: number, y: number, z: number) { return this.pieces ? this.at(region, x, y, z) : -1; }
  /** Whether the world says anything of the tissue at a place: it sends the pieces of the elements it solves. */
  says(region: number, x: number, y: number, z: number) {
    return this.elements.has(region * PLACES + Math.floor((x + .5) / SPAN) + 1024 * Math.floor((y + .5) / SPAN) + 1048576 * Math.floor((z + .5) / SPAN));
  }
  /** The piece of a point that says itself where its tissue is: the first one from there on along `down`. */
  bindFrom(region: number, {at, down}: SoftBind, i: number) {
    for (let d = 0; d <= BELOW + .5; d += .25) {
      const found = this.at(region, at[i] + d * down[i], at[i + 1] + d * down[i + 1], at[i + 2] + d * down[i + 2]);
      if (found >= 0) return found;
    }
    return this.bind(region, at[i], at[i + 1], at[i + 2]);
  }
  /** The piece of a point of the drawn skin: that of the first tissue under it. The skin stands up to 2 mm off the samples, and beside a slit the
   * nearest of them can be the other lip's. */
  bindUnder(region: number, x: ArrayLike<number>, n: ArrayLike<number>, i: number) {
    const l = Math.hypot(n[i], n[i + 1], n[i + 2]) || Infinity;
    for (let d = this.inside; d <= BELOW; d += .25) {
      const found = this.at(region, x[i] - d * n[i] / l, x[i + 1] - d * n[i + 1] / l, x[i + 2] - d * n[i + 2] / l);
      if (found >= 0) return found;
    }
    return -1;
  }
  /** The same, asking every piece of an element for every sample (`native-soft-bind`). */
  private bindBySample(region: number, x: number, y: number, z: number) {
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
    return found < 0 ? -1 : this.ids[found];
  }
  /** Move a rest point and its normal (cells) with the piece; false when the piece is in its place. */
  pose(slot: number, x: ArrayLike<number>, n: ArrayLike<number>, i: number, out: number[], outN: number[]) {
    const p = this.rowOf[slot];
    if (p === undefined || p < 0 || !this.displaced[p]) return false;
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

/** Where to look for the tissue of each vertex (cells; not a number: as for any other), and which way on from there. Beside a cut without a
 * width the tissue nearest to a drawn point can be the other lip's. In `geometry.userData.softBind`. */
export interface SoftBind {at: Float32Array; down: Float32Array}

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
  /** With `parts`: the whole index, the triangles (their first places in it) whose corners are on different pieces, those of each vertex of a
   * large sheet, and the `cut` they were last drawn for. */
  whole?: Uint32Array | Uint16Array;
  between: Set<number>;
  beside?: {from: Uint32Array; triangles: Uint32Array};
  cut?: number;
  /** A sphere around all rest points. */
  around?: Sphere;
  /** Triangles whose drawing changed since the last pose. */
  redrawn?: number[];
  /** Those left out because their corners have come apart, and a number that changes whenever something was posed. */
  open: Set<number>;
  posed: number;
}
export interface SoftPoseOptions {
  /** A rest point (cells) that belongs to what the layer lies on: it stays. */
  held?: (x: number, y: number, z: number) => boolean;
  /** Leave out a triangle whose corners have come apart: tissue parts there, it does not stretch into a curtain. */
  parts?: boolean;
  /** The body's outer sheet, or a piece of it: a point goes with the tissue under it (`bindUnder`). */
  skin?: boolean;
  /** For a sheet whose index another owner writes: the whole one, the triangles a cut hides, and a number that changes with them. */
  sheet?: {whole: Uint32Array; hidden: ReadonlySet<number>; cut: number};
}
/** Sheets of more triangles than this look only at those of the vertices bound anew. */
const LARGE = 60000;
/** An edge (cells) that has grown by more than this is between two pieces that have parted (scalp tears at 0.26 strain). */
const parted = (now: number, rest: number) => now > 1.6 * rest + .4;
const bindings = new WeakMap<BufferGeometry, Bindings>();
function around(place: number, visit: (place: number) => void) {
  const region = Math.floor(place / PLACES), at = place % PLACES, x = at & 1023, y = (at >>> 10) & 1023, z = at >>> 20;
  for (let i = Math.max(0, x - 1); i <= x + 1; i++) for (let j = Math.max(0, y - 1); j <= y + 1; j++)
    for (let k = Math.max(0, z - 1); k <= z + 1; k++) visit(region * PLACES + i + 1024 * j + 1048576 * k);
}

function restSphere(R: Float32Array) {
  let lx = Infinity, ly = Infinity, lz = Infinity, hx = -Infinity, hy = -Infinity, hz = -Infinity, far = 0;
  for (let i = 0; i < R.length; i += 3) {
    lx = Math.min(lx, R[i]); hx = Math.max(hx, R[i]); ly = Math.min(ly, R[i + 1]); hy = Math.max(hy, R[i + 1]); lz = Math.min(lz, R[i + 2]); hz = Math.max(hz, R[i + 2]);
  }
  const x = (lx + hx) / 2, y = (ly + hy) / 2, z = (lz + hz) / 2;
  for (let i = 0; i < R.length; i += 3) far = Math.max(far, (R[i] - x) ** 2 + (R[i + 1] - y) ** 2 + (R[i + 2] - z) ** 2);
  return new Sphere(new Vector3(x, y, z), Math.sqrt(far));
}
/** The rest point a drawn point is bound by: its own tissue lies behind its normal, where across a slit narrower than a millimetre the
 * samples nearest to the point itself can be the other lip's. */
function behind(x: ArrayLike<number>, n: ArrayLike<number>, i: number, depth: number, out: number[]) {
  const l = depth / (Math.hypot(n[i], n[i + 1], n[i + 2]) || Infinity);
  for (let k = 0; k < 3; k++) out[k] = x[i + k] - l * n[i + k];
  return out;
}

/** Pose a sheet, a clipped edge or a cut wall in place from its rest attributes, each vertex with its own piece. */
export function poseSoftGeometry(geometry: BufferGeometry, field: SoftField, region: number, make: (array: Float32Array) => BufferAttribute,
  {held: stays, parts = false, skin = false, sheet}: SoftPoseOptions = {}) {
  const position = geometry.getAttribute('position') as BufferAttribute, normal = geometry.getAttribute('normal') as BufferAttribute;
  if (!position || !normal) return 0;
  let rest = geometry.getAttribute(REST_POSITION), restN = geometry.getAttribute(REST_NORMAL);
  if (!rest || !restN) {
    rest = make(Float32Array.from(position.array as Float32Array)); restN = make(Float32Array.from(normal.array as Float32Array));
    geometry.setAttribute(REST_POSITION, rest); geometry.setAttribute(REST_NORMAL, restN);
  }
  const R = rest.array as Float32Array, RN = restN.array as Float32Array, P = position.array as Float32Array, N = normal.array as Float32Array;
  const from = geometry.userData.softBind as SoftBind | undefined;
  let held = bindings.get(geometry);
  const fresh = !held || held.field !== field || held.rest !== R, own = [0, 0, 0];
  if (!held || fresh) {
    const home = new Map<number, number[]>();
    for (let i = 0; i < R.length; i += 3) {
      if (from && from.at[i] === from.at[i]) for (let a = 0; a < 3; a++) own[a] = from.at[i + a]; else behind(R, RN, i, field.inside, own);
      const x = Math.floor((own[0] + .5) / SPAN), y = Math.floor((own[1] + .5) / SPAN), z = Math.floor((own[2] + .5) / SPAN);
      if (x < 0 || y < 0 || z < 0) continue;
      const place = region * PLACES + x + 1024 * y + 1048576 * z, list = home.get(place);
      if (list) list.push(i); else home.set(place, [i]);
    }
    // A new patch inherits posed coordinates with its rest attributes: every vertex is looked at once.
    held = {field, rest: R, version: -1, stamp: -1, count: 0, live: new Set(home.keys()), home, slot: new Int32Array(R.length / 3).fill(-1), moved: new Uint8Array(R.length / 3).fill(1),
      whole: sheet?.whole ?? (parts && geometry.index ? geometry.index.array.slice() as Uint32Array : undefined), between: new Set(), open: new Set(), posed: 0};
    bindings.set(geometry, held);
    forgetNativePose(geometry);
  }
  // Nothing has moved or parted since this piece was posed: it stands as it is.
  if (held.version === field.version && held.stamp === field.stamp) {
    if (sheet && held.cut !== sheet.cut) partTriangles(geometry, held, P, sheet);
    return held.count;
  }
  const {home, slot, moved} = held;
  // What does not move is not gone through: the sphere holds every rest point and the moved ones, and of a large sheet the depth ray boxes only
  // the triangles that were written.
  const quick = !field.wholeBounds, local = !!sheet && quick && P.length / 3 > LARGE / 2, was = local ? probeState(geometry) : undefined, written: number[] = [];
  held.redrawn = local ? [] : undefined;
  if (held.version !== field.version) {
    const changed = held.version < 0 ? null : field.changedSince(held.version), places = new Set<number>();
    for (const place of changed ?? field.places()) if (Math.floor(place / PLACES) === region) around(place, p => { if (home.has(p)) places.add(p); });
    if (!changed) slot.fill(-1);
    for (const place of places) for (const i of home.get(place)!) {
      if (from && from.at[i] === from.at[i]) {
        slot[i / 3] = stays?.(R[i], R[i + 1], R[i + 2]) ? -1 : field.bindFrom(region, from, i);
        continue;
      }
      behind(R, RN, i, field.inside, own);
      const under = skin && field.inside ? field.bindUnder(region, R, RN, i) : -1;
      slot[i / 3] = stays?.(R[i], R[i + 1], R[i + 2]) ? -1 : under >= 0 ? under : field.bind(region, own[0], own[1], own[2]);
    }
    held.version = field.version;
    if (held.whole && (places.size || !changed)) sortTriangles(geometry, held, changed ? [...places].flatMap(place => home.get(place)!) : undefined, sheet);
  }
  if (quick && !held.around) held.around = restSphere(R);
  const c = held.around?.center;
  let far = held.around ? held.around.radius ** 2 : 0;
  const out = [0, 0, 0], outN = [0, 0, 0];
  let count = 0, lo = P.length, hi = 0;
  const live = new Set<number>();
  const visit = (place: number, list: readonly number[]) => { for (const i of list) {
    const v = i / 3;
    const m = slot[v] >= 0 && field.pose(slot[v], R, RN, i, out, outN);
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
    if (c) far = Math.max(far, (P[i] - c.x) ** 2 + (P[i + 1] - c.y) ** 2 + (P[i + 2] - c.z) ** 2);
    if (local) written.push(v);
  } };
  const now = field.moving(), before = held.live;
  if (now.size + before.size < home.size) {
    for (const place of now) { const list = home.get(place); if (list) visit(place, list); }
    for (const place of before) if (!now.has(place)) visit(place, home.get(place)!);
  } else for (const [place, list] of home) if (now.has(place) || before.has(place)) visit(place, list);
  held.live = live; held.stamp = field.stamp; held.count = count;
  if (hi > lo) {
    markWritten(geometry, [position, normal], lo, hi, !quick);
    if (c) (geometry.boundingSphere ??= new Sphere()).set(c, Math.sqrt(far) + 1e-3);
  }
  if (held.whole && (hi > lo || sheet && held.cut !== sheet.cut)) partTriangles(geometry, held, P, sheet);
  held.posed++;
  if (local && hi > lo) {
    const {from, triangles} = held.beside ??= besides(held.whole!, slot.length);
    markProbeTriangles(geometry, was!, mark => {
      for (const v of written) for (let k = from[v]; k < from[v + 1]; k++) mark(triangles[k]);
      for (const t of held!.redrawn!) mark(t);
    });
  }
  return count;
}
/** The triangles of a posed geometry whose corners have come apart, with the piece (`SoftField.pose`) each vertex goes with. */
export function openTriangles(geometry: BufferGeometry) {
  const held = bindings.get(geometry);
  return held?.whole ? {open: held.open, whole: held.whole, slot: held.slot, posed: held.posed} : undefined;
}
/** Give a posed geometry other triangles of the vertices it has. */
export function replaceSoftTriangles(geometry: BufferGeometry, index: BufferAttribute) {
  const held = bindings.get(geometry), triangles = index.array as Uint32Array;
  geometry.setIndex(index);
  if (!held?.whole) return;
  held.whole = triangles.slice();
  held.between.clear(); held.open.clear();
  held.beside = undefined;
  sortTriangles(geometry, held);
  if (held.count) partTriangles(geometry, held, geometry.getAttribute('position').array as Float32Array);
}
/** Draw a triangle whole, or as one point. */
function drawTriangle(index: BufferAttribute, whole: ArrayLike<number>, t: number, shown: boolean, touched: number[]) {
  const array = index.array as Uint32Array, a = whole[t], b = shown ? whole[t + 1] : a, c = shown ? whole[t + 2] : a;
  if (array[t] === a && array[t + 1] === b && array[t + 2] === c) return;
  array[t] = a; array[t + 1] = b; array[t + 2] = c;
  touched.push(t);
}
function upload(index: BufferAttribute, touched: number[]) {
  if (!touched.length) return;
  touched.sort((a, b) => a - b);
  for (let i = 0; i < touched.length;) {
    let j = i + 1;
    while (j < touched.length && touched[j] - touched[j - 1] <= 96) j++;
    index.addUpdateRange(touched[i], touched[j - 1] + 3 - touched[i]);
    i = j;
  }
  if (index.updateRanges.length > 512) { index.clearUpdateRanges(); index.addUpdateRange(0, index.array.length); }
  index.needsUpdate = true;
}
/** The index to write: never the whole one of a sheet. */
function working(geometry: BufferGeometry, whole: ArrayLike<number>) {
  if (geometry.index!.array === whole) {
    const own = geometry.index!.clone() as BufferAttribute;
    own.needsUpdate = true;
    geometry.setIndex(own);
  }
  return geometry.index!;
}
/** Which triangles have corners on different pieces: those of some vertices (offsets into the positions), or all. */
function sortTriangles(geometry: BufferGeometry, held: Bindings, offsets?: number[], sheet?: SoftPoseOptions['sheet']) {
  const {slot, between} = held, whole = held.whole!, touched: number[] = [];
  const look = (t: number) => {
    const a = slot[whole[t]];
    if (a !== slot[whole[t + 1]] || a !== slot[whole[t + 2]]) between.add(t);
    else if (held.open.delete(t), between.delete(t)) drawTriangle(working(geometry, whole), whole, t, !sheet?.hidden.has(t / 3), touched);
  };
  if (offsets && whole.length > 3 * LARGE) {
    const {from, triangles} = held.beside ??= besides(whole, slot.length), seen = new Set<number>();
    for (const i of offsets) for (let k = from[i / 3]; k < from[i / 3 + 1]; k++) if (!seen.has(triangles[k])) { seen.add(triangles[k]); look(triangles[k]); }
  } else for (let t = 0; t < whole.length; t += 3) look(t);
  if (touched.length) { upload(geometry.index!, touched); if (held.redrawn) for (const t of touched) held.redrawn.push(t); }
}
function besides(whole: ArrayLike<number>, vertices: number) {
  const from = new Uint32Array(vertices + 1), triangles = new Uint32Array(whole.length);
  for (let i = 0; i < whole.length; i++) from[whole[i] + 1]++;
  for (let v = 0; v < vertices; v++) from[v + 1] += from[v];
  const next = from.slice();
  for (let i = 0; i < whole.length; i++) triangles[next[whole[i]]++] = i - i % 3;
  return {from, triangles};
}
function partTriangles(geometry: BufferGeometry, held: Bindings, P: Float32Array, sheet?: SoftPoseOptions['sheet']) {
  const {between, rest} = held, whole = held.whole!, touched: number[] = [];
  held.cut = sheet?.cut;
  const edge = (X: Float32Array, a: number, b: number) => Math.sqrt((X[3 * a] - X[3 * b]) ** 2 + (X[3 * a + 1] - X[3 * b + 1]) ** 2 + (X[3 * a + 2] - X[3 * b + 2]) ** 2);
  for (const t of between) {
    const a = whole[t], b = whole[t + 1], c = whole[t + 2];
    // Tissue that is all at its place has not parted.
    const still = !held.moved[a] && !held.moved[b] && !held.moved[c];
    const open = !still && (parted(edge(P, a, b), edge(rest, a, b)) || parted(edge(P, b, c), edge(rest, b, c)) || parted(edge(P, c, a), edge(rest, c, a)));
    const hidden = !!sheet?.hidden.has(t / 3), shown = !open && !hidden;
    if (open && !hidden) held.open.add(t); else held.open.delete(t);
    if (shown || geometry.index!.array !== whole) drawTriangle(geometry.index!, whole, t, shown, touched);
    else drawTriangle(working(geometry, whole), whole, t, shown, touched);
  }
  if (touched.length) { upload(geometry.index!, touched); if (held.redrawn) for (const t of touched) held.redrawn.push(t); }
}
