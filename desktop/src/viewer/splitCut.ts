/** A cut without a width, drawn: the surface a sharp edge passed through the scalp along, as the engine recorded it.
 *
 * Where a blade parts tissue nothing is removed. The world cuts the links between its quarter-millimetre samples and says, for each,
 * where between the two samples the edge went through and how it stood (`cutLinksV1`, `physics/cutting.hpp` section 1b). Those places lie on the
 * blade's own path, so the sheet through them is the cut itself, smooth at any size, and no face of the sample grid is ever drawn:
 * one point in each cube of eight samples that holds a cut link, one four-sided patch across each link. The sheet is drawn twice, once for
 * each lip, and carried up to the skin, whose own triangles are split along the line where it arrives. At rest the two lips are the same
 * places; each then goes with its own piece of tissue (`softField.ts`), and the cut stands open as far as the world finds it. */
import type {NativeRows} from '../surgical-episode.ts';
import {strataDepth, type HeadCut} from './nativeHeadBand.ts';
import type {SoftBind, SoftField} from './softField.ts';

type V3 = [number, number, number];
/** One cut link: its lower sample (quarter cells), axis, where it was crossed and the cut's normal there, towards the upper sample (cells).
 * `id` orders the links by sample and axis, and tells two crossings of one link apart. */
export interface CutLink {sample: V3; axis: number; at: V3; normal: V3; id: number}
/** A triangulated sheet at rest, in cells, its normals out of the head. */
export interface SplitSkin {positions: ArrayLike<number>; normals: ArrayLike<number>; triangles: ArrayLike<number>}
export interface SplitSource {
  field: SoftField; region: number; skin: SplitSkin; mm: number;
  /** The scalp's layer at a cell place: 0 skin, 1 fat, 2 the loose tissue under it, 3 scalp of no named layer, -1 not scalp. */
  layer: (x: number, y: number, z: number) => number;
}

const N = 4, STEP = 1 / N;
const OFF_SKIN = 3;         // cells the drawn skin can stand off the tissue
const RISER = 2;            // cells of skin a step in the tissue's top can take up
const LEDGE = 6;            // the same where the blade ran along such a step, with tissue on one side of it only
const UNDER = .05;          // cells under the skin's line at which such a step is cut off
const SIDE = .3;            // cells from the cut at which a drawn point's own lip is looked for
const SAME = .8;            // two sheets that meet go on as one where they are this much in line
const SMOOTH = 12, HOLD = .5 * STEP;   // rounds, and how far they may take a point from where the blade passed
const FAR = 40;             // mm
const THICK = 25;           // cells: no scalp is thicker

const dot = (a: ArrayLike<number>, b: ArrayLike<number>) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const sub = (a: ArrayLike<number>, b: ArrayLike<number>): V3 => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const along = (a: ArrayLike<number>, d: ArrayLike<number>, t: number): V3 => [a[0] + t * d[0], a[1] + t * d[1], a[2] + t * d[2]];
const mix = (a: ArrayLike<number>, b: ArrayLike<number>, t: number): V3 => [a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]), a[2] + t * (b[2] - a[2])];
const cross = (a: ArrayLike<number>, b: ArrayLike<number>): V3 => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const size = (a: ArrayLike<number>) => Math.hypot(a[0], a[1], a[2]);
const unit = (a: ArrayLike<number>): V3 => { const l = size(a) || 1; return [a[0] / l, a[1] / l, a[2] / l]; };

/** The links of one tissue. `affine`: cells to millimetres, by rows. */
export function readCutLinks(rows: NativeRows | undefined, shape: readonly number[], affine: readonly (readonly number[])[], mine: (cell: number) => boolean): CutLink[] {
  const out: CutLink[] = [], data = rows?.rows;
  if (!data) return out;
  const byte = (w: number, k: number) => (w >>> 8 * k << 24) >> 24;
  for (let i = 0; i < data.length; i += 3) {
    const cell = data[i], word = data[i + 1], turn = data[i + 2];
    if (!mine(cell)) continue;
    const s = word & 63, axis = word >>> 6 & 3, n = [byte(turn, 0), byte(turn, 1), byte(turn, 2)];
    const yz = shape[1] * shape[2], x = Math.floor(cell / yz), y = Math.floor(cell % yz / shape[2]), z = cell % shape[2];
    const sample: V3 = [4 * x + (s >> 4), 4 * y + (s >> 2 & 3), 4 * z + (s & 3)];
    const at = sample.map(v => (v + .5) * STEP - .5) as V3;
    at[axis] += (word >>> 8 & 255) / 255 * STEP;
    out.push({sample, axis, at, id: (((sample[0] * 4096 + sample[1]) * 4096 + sample[2]) * 4 + axis) * 256 + (word >>> 8 & 255), normal: unit([0, 1, 2].map(a => affine[0][a] * n[0] + affine[1][a] * n[1] + affine[2][a] * n[2]))});
  }
  return out;
}

/** A piece of the cut that is one sheet: points, normals, four-sided patches and its border, in the order it runs. */
interface Sheet {at: V3[]; normal: V3[]; cube: number[]; quads: [number, number, number, number][]; borders: number[][]; links: CutLink[]}

/** The cubes of eight samples round a link, by number. */
const RING = [[0, 0], [1, 0], [1, 1], [0, 1]];
const cubeOf = ({sample, axis}: CutLink, [b, c]: readonly number[]) => {
  const q = [sample[0] + 1, sample[1] + 1, sample[2] + 1];
  q[(axis + 1) % 3] -= b; q[(axis + 2) % 3] -= c;
  return (q[0] * 8192 + q[1]) * 8192 + q[2];
};

export function cutSheets(links: readonly CutLink[]): Sheet[] {
  const cubes = new Map<number, number>(), names: number[] = [], sums: number[][] = [], rings: number[][] = [];
  for (const link of links) {
    const ring = [], {at} = link;
    for (const corner of RING) {
      const key = cubeOf(link, corner);
      let v = cubes.get(key);
      if (v === undefined) { cubes.set(key, v = sums.length); names.push(key); sums.push([0, 0, 0, 0]); }
      sums[v][0] += at[0]; sums[v][1] += at[1]; sums[v][2] += at[2]; sums[v][3]++;
      ring.push(v);
    }
    rings.push(ring);
  }
  const edges = new Map<number, number[]>(), edge = (a: number, b: number) => Math.min(a, b) * 2 ** 26 + Math.max(a, b);
  rings.forEach((ring, q) => ring.forEach((v, k) => { const e = edge(v, ring[(k + 1) % 4]), list = edges.get(e); if (list) list.push(q); else edges.set(e, [q]); }));
  // Across an edge that more than two patches share, those go on that are most nearly in line.
  const beside: number[][] = rings.map(() => []), joined = new Map<number, number[]>();
  for (const [e, list] of edges) {
    const free = new Set(list), pairs: [number, number, number][] = [];
    for (const p of list) for (const q of list) if (p < q) pairs.push([Math.abs(dot(links[p].normal, links[q].normal)), p, q]);
    pairs.sort((a, b) => b[0] - a[0] || a[1] - b[1]);
    for (const [line, p, q] of pairs) if (free.has(p) && free.has(q) && (list.length === 2 || line > SAME)) {
      free.delete(p); free.delete(q); beside[p].push(q); beside[q].push(p); joined.set(e, [...joined.get(e) ?? [], p, q]);
    }
  }
  const sheets: Sheet[] = [], seen = new Uint8Array(rings.length);
  for (let first = 0; first < rings.length; first++) {
    if (seen[first]) continue;
    const mine = [first], turn = new Map([[first, 1]]), number = new Map<number, number>();
    seen[first] = 1;
    for (let i = 0; i < mine.length; i++) for (const q of beside[mine[i]]) if (!seen[q]) {
      seen[q] = 1; mine.push(q);
      turn.set(q, dot(links[mine[i]].normal, links[q].normal) < 0 ? -turn.get(mine[i])! : turn.get(mine[i])!);
    }
    const sheet: Sheet = {at: [], normal: [], cube: [], quads: [], borders: [], links: mine.map(q => links[q])}, inside = new Set(mine), ends = new Map<number, number[]>();
    const point = (v: number) => {
      let i = number.get(v);
      if (i === undefined) { number.set(v, i = sheet.at.length); const s = sums[v]; sheet.at.push([s[0] / s[3], s[1] / s[3], s[2] / s[3]]); sheet.normal.push([0, 0, 0]); sheet.cube.push(names[v]); }
      return i;
    };
    for (const q of mine) {
      const ring = rings[q].map(point) as [number, number, number, number], n = links[q].normal, t = turn.get(q)!;
      for (const v of ring) for (let a = 0; a < 3; a++) sheet.normal[v][a] += t * n[a];
      sheet.quads.push(ring);
      rings[q].forEach((v, k) => {
        const w = rings[q][(k + 1) % 4], mates = joined.get(edge(v, w)) ?? [], at = mates.indexOf(q);
        if (at >= 0 && inside.has(mates[at ^ 1])) return;
        for (const [a, b] of [[ring[k], ring[(k + 1) % 4]], [ring[(k + 1) % 4], ring[k]]]) { const list = ends.get(a); if (list) list.push(b); else ends.set(a, [b]); }
      });
    }
    sheet.normal = sheet.normal.map(unit);
    smooth(sheet, ends);
    while (ends.size) {
      let v = ends.keys().next().value as number;
      const loop = [v];
      for (;;) {
        const list = ends.get(v), w = list?.pop();
        if (!list?.length) ends.delete(v);
        if (w === undefined) break;
        const back = ends.get(w);
        if (back) { back.splice(back.indexOf(v), 1); if (!back.length) ends.delete(w); }
        if (w === loop[0]) break;
        loop.push(v = w);
      }
      if (loop.length > 2) sheet.borders.push(loop);
    }
    sheets.push(sheet);
  }
  return sheets;
}

/** The hand trembles by less than a sample from one step of the world to the next: let the sheet run through the middle of that, along its normal only. */
function smooth(sheet: Sheet, ends: ReadonlyMap<number, number[]>) {
  const {at, normal, quads} = sheet, beside = at.map(() => new Set<number>());
  for (const q of quads) q.forEach((v, k) => { beside[v].add(q[(k + 1) % 4]); beside[v].add(q[(k + 3) % 4]); });
  const near = beside.map((set, v) => ends.get(v) ?? [...set]), off = new Float64Array(at.length);
  for (let round = 0; round < SMOOTH; round++) {
    const next = off.map((was, v) => {
      let sum = 0;
      for (const w of near[v]) sum += dot(sub(at[w], at[v]), normal[v]) + off[w] * dot(normal[w], normal[v]);
      return Math.max(-HOLD, Math.min(HOLD, was + .5 * ((near[v].length ? sum / near[v].length : was) - was)));
    });
    off.set(next);
  }
  at.forEach((p, v) => { at[v] = along(p, normal[v], off[v]); });
  const turned = normal.map((n, v) => { const sum = [...n]; for (const w of beside[v]) for (let a = 0; a < 3; a++) sum[a] += normal[w][a]; return unit(sum); });
  sheet.normal = turned;
}

/** Where a sheet reaches the skin: a line on it, with the cut's normal and the way down the sheet, and the length to each of its points. */
interface Line {at: V3[]; normal: V3[]; up: V3[]; s: number[]; length: number; skin: number[]; fat: number[]; total: number[]; lower: {v: number; s: number}[]; reach: number; run: Step[]}
interface Place {phi: number; s: number; off: number; i: number; t: number}
/** From a point of a sheet's border straight out along the sheet: where it meets the drawn skin. */
interface Way {at: V3; up: V3; reach: number}
interface Out extends Way {v: number; normal: V3}
/** The points of a border in order, those with `out` at the skin. */
interface Step {v: number; out?: Out}
/** Where the world solves the tissue it says what is there; elsewhere it is as the anatomy has it. */
const tissue = ([x, y, z]: V3, {field, region, layer}: SplitSource) => field.says(region, x, y, z) ? field.holder(region, x, y, z) >= 0 : layer(x, y, z) >= 0;
/** Whether nothing joins the two sides between two places where the cut comes out: going down from the skin, tissue on both sides is met only at the cut. */
function open(sheet: Pick<Sheet, 'at'>, a: Out, b: Out, source: SplitSource) {
  const gap = size(sub(b.at, a.at)), steps = Math.ceil(gap / STEP);
  if (gap > LEDGE) return false;
  const near = sheet.at.filter(x => size(sub(x, a.at)) < THICK);
  for (let i = 1; i < steps; i++) {
    const top = mix(a.at, b.at, i / steps), up = unit(mix(a.up, b.up, i / steps)), m = unit(mix(a.normal, b.normal, i / steps));
    for (let h = -1; h < THICK; h += STEP) {
      const q = along(top, up, -h);
      if (near.some(x => { const d = sub(x, q), off = dot(d, m); return Math.abs(off) < 2 * STEP && size(along(d, m, -off)) < 2 * STEP; })) break;
      if (tissue(along(q, m, -2 * STEP), source) && tissue(along(q, m, 2 * STEP), source)) return false;
    }
  }
  return true;
}
/** Two sheets as one, the second one's normals turned to the first's. */
function both(a: Sheet, b: Sheet, turn: number): Sheet {
  const n = a.at.length;
  return {at: [...a.at, ...b.at], normal: [...a.normal, ...b.normal.map((m): V3 => [turn * m[0], turn * m[1], turn * m[2]])], cube: [...a.cube, ...b.cube],
    quads: [...a.quads, ...b.quads.map(q => q.map(v => v + n) as Sheet['quads'][number])], borders: [...a.borders, ...b.borders.map(l => l.map(v => v + n))], links: [...a.links, ...b.links]};
}

/** The place on a line nearest to a point, along the skin. The line goes straight on beyond its ends. */
function nearestOn(line: Line, x: ArrayLike<number>): Place | undefined {
  const {at, up, normal} = line, last = at.length - 2, X = x[0], Y = x[1], Z = x[2];
  let off = Infinity, phi = 0, s = 0, found = -1, where = 0;
  for (let i = 0; i <= last; i++) {
    const p = at[i], q = at[i + 1], ex = q[0] - p[0], ey = q[1] - p[1], ez = q[2] - p[2], ll = ex * ex + ey * ey + ez * ez, rx = X - p[0], ry = Y - p[1], rz = Z - p[2];
    let t = (rx * ex + ry * ey + rz * ez) / ll;
    if (i > 0 && t < 0) t = 0;
    if (i < last && t > 1) t = 1;
    const dx = rx - t * ex, dy = ry - t * ey, dz = rz - t * ez, dd = dx * dx + dy * dy + dz * dz;
    if (dd - (OFF_SKIN + 1) ** 2 >= off * off) continue;      // nothing of `h` can bring it nearer
    const k = t < 0 ? 0 : t > 1 ? 1 : t, a = up[i], b = up[i + 1];
    let ux = a[0] + k * (b[0] - a[0]), uy = a[1] + k * (b[1] - a[1]), uz = a[2] + k * (b[2] - a[2]);
    const ul = Math.sqrt(ux * ux + uy * uy + uz * uz) || 1;
    ux /= ul; uy /= ul; uz /= ul;
    const h = dx * ux + dy * uy + dz * uz;
    if (Math.abs(h) > OFF_SKIN + 1) continue;
    const fx = dx - h * ux, fy = dy - h * uy, fz = dz - h * uz, flat = Math.sqrt(fx * fx + fy * fy + fz * fz), l = Math.sqrt(ll), far = flat + Math.max(0, -t, t - 1) * l * .5;
    if (far >= off) continue;
    const nx = uy * ez - uz * ey, ny = uz * ex - ux * ez, nz = ux * ey - uy * ex, m = normal[i], turn = nx * m[0] + ny * m[1] + nz * m[2] < 0 ? -1 : 1;
    off = far; phi = turn * (fx * nx + fy * ny + fz * nz) < 0 ? -flat : flat; s = line.s[i] + t * l; found = i; where = k;
  }
  return found < 0 ? undefined : {phi, s, off, i: found, t: where};
}

/** How a line goes on in another: whether each has to be turned for it, and whether their normals look apart. */
interface Ends {from: boolean; to: boolean; turn: number}
function ends(a: Line, b: Line): Ends | undefined {
  for (const from of [false, true]) for (const to of [false, true]) {
    const p = from ? [...a.at].reverse() : a.at, q = to ? [...b.at].reverse() : b.at, last = p[p.length - 1], step = sub(q[0], last), gap = size(step);
    if (gap > LEDGE) continue;
    // From a little back on each: in line with both, or beside them.
    const back = [...p].reverse().find(x => size(sub(x, last)) > 1) ?? p[0], on = q.find(x => size(sub(x, q[0])) > 1) ?? q[q.length - 1], u = unit(sub(last, back)), w = unit(sub(on, q[0]));
    if (dot(u, w) < SAME || dot(unit(sub(on, back)), u) < .95 || dot(step, u) < -.5) continue;
    const m = a.normal[from ? 0 : a.at.length - 1], o = b.normal[to ? b.at.length - 1 : 0];
    if (Math.abs(dot(m, o)) < SAME) continue;
    return {from, to, turn: dot(m, o) < 0 ? -1 : 1};
  }
}

/** The triangles of a sheet by where they lie, for the neighbourhood of the cuts only: the whole sheet is gone through when a cut leaves it. */
class Near {
  private box?: number[];
  private bins = new Map<number, number[]>();
  private of?: ArrayLike<number>;
  private static readonly PAD = 40;
  private key(x: number, y: number, z: number) { return (Math.floor(x / 2) * 2048 + Math.floor(y / 2)) * 2048 + Math.floor(z / 2); }
  cover({positions: p, triangles: t}: SplitSkin, lo: readonly number[], hi: readonly number[]) {
    const held = this.box;
    if (held && this.of === p && lo.every((v, a) => v >= held[a]) && hi.every((v, a) => v <= held[a + 3])) return;
    const box = this.box = [...lo.map(v => v - Near.PAD), ...hi.map(v => v + Near.PAD)];
    this.of = p; this.bins = new Map();
    for (let f = 0; f < t.length; f += 3) {
      const a = 3 * t[f], b = 3 * t[f + 1], c = 3 * t[f + 2];
      if (p[a] < box[0] || p[a] > box[3] || p[a + 1] < box[1] || p[a + 1] > box[4] || p[a + 2] < box[2] || p[a + 2] > box[5]) continue;
      const from = [0, 1, 2].map(k => Math.floor(Math.min(p[a + k], p[b + k], p[c + k]) / 2)), to = [0, 1, 2].map(k => Math.floor(Math.max(p[a + k], p[b + k], p[c + k]) / 2));
      for (let x = from[0]; x <= to[0]; x++) for (let y = from[1]; y <= to[1]; y++) for (let z = from[2]; z <= to[2]; z++) {
        const k = this.key(2 * x, 2 * y, 2 * z), list = this.bins.get(k);
        if (list) list.push(f / 3); else this.bins.set(k, [f / 3]);
      }
    }
  }
  faces(x: ArrayLike<number>, reach: number, out = new Set<number>()) {
    for (let i = Math.floor((x[0] - reach) / 2); i <= Math.floor((x[0] + reach) / 2); i++) for (let j = Math.floor((x[1] - reach) / 2); j <= Math.floor((x[1] + reach) / 2); j++)
      for (let k = Math.floor((x[2] - reach) / 2); k <= Math.floor((x[2] + reach) / 2); k++) for (const f of this.bins.get(this.key(2 * i, 2 * j, 2 * k)) ?? []) out.add(f);
    return out;
  }
}
/** How far along `d` a ray meets a triangle, or NaN. */
function meets(x: V3, d: V3, a: V3, b: V3, c: V3) {
  const e = sub(b, a), f = sub(c, a), h = cross(d, f), det = dot(e, h);
  if (Math.abs(det) < 1e-12) return NaN;
  const s = sub(x, a), u = dot(s, h) / det, q = cross(s, e), v = dot(d, q) / det;
  return u < -1e-6 || v < -1e-6 || u + v > 1 + 1e-6 ? NaN : dot(f, q) / det;
}

/** One sheet of the cut with its line on the skin. It is worked out once, and again only when its links change. */
interface Cut {key: string; ids: number[]; sheet: Sheet; line?: Line; faces: Set<number>}
/** What a cut's line crosses of the skin: how far along, the place, and where each lip has its tissue. */
interface Top {s: number; x: V3; lip: [Lip | undefined, Lip | undefined]}
interface Lip {at: V3; down: V3; off: number}
/** Triangles of the skin that the same cuts split, drawn as one patch. */
interface Cell {cuts: Cut[]; hidden: Uint32Array; patch: HeadCut['patches'][number]['patch']; bind: SoftBind; tops: Map<Cut, Top[]>}
type Wall = Pick<HeadCut, 'wall' | 'depth' | 'total' | 'facing'> & {bind: SoftBind; tops: Top[]};
const same = (a: ArrayLike<number>, b: ArrayLike<number>) => { if (a.length !== b.length) return false; for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) return false; return true; };
const binding = (list: (Lip | {at: V3; down: V3} | undefined)[]): SoftBind => {
  const at = new Float32Array(3 * list.length).fill(NaN), down = new Float32Array(3 * list.length);
  list.forEach((l, i) => { if (l) { at.set(l.at, 3 * i); down.set(l.down, 3 * i); } });
  return {at, down};
};
const NOTHING: HeadCut['wall'] = {positions: new Float32Array(0), normals: new Float32Array(0), wall: new Uint32Array(0), owners: new Int32Array(0)};

export class SplitCuts {
  private readonly near = new Near();
  private skin?: ArrayLike<number>;
  private ids: number[] = [];
  private clusters = new Map<number, {ids: number[]; cuts: Cut[]}>();   // by their first link
  private keys = new Map<number, string>();                             // of each link, the cut it lay in last
  private cells = new Map<string, Cell>();
  private walls = new Map<Cut, Wall>();
  private drawn = new Set<string>();
  private count = 0;
  /** What the border of a sheet found on its way to the skin, by cube: the same point is not looked at twice. */
  private ways = new Map<number, {at: V3; normal: V3; rest: V3; way?: Way}>();

  /** The cuts that are new, changed or (null) gone, by key. */
  update(given: readonly CutLink[], source: SplitSource): Map<string, HeadCut | null> {
    // The world sends what is new after what was there: the drawing must not hang on that order.
    const links = [...given].sort((a, b) => a.id - b.id), ids = links.map(l => l.id), delta = new Map<string, HeadCut | null>();
    if (this.skin !== source.skin.positions) {
      for (const key of this.drawn) delta.set(key, null);
      for (const held of [this.clusters, this.keys, this.cells, this.walls, this.drawn, this.ways, this.joined]) held.clear();
      this.ids = []; this.skin = source.skin.positions;
    }
    if (same(ids, this.ids)) return delta;
    this.ids = ids;
    if (links.length) {
      const lo = [Infinity, Infinity, Infinity], hi = [-Infinity, -Infinity, -Infinity];
      for (const {at} of links) for (let a = 0; a < 3; a++) { lo[a] = Math.min(lo[a], at[a] - 6); hi[a] = Math.max(hi[a], at[a] + 6); }
      this.near.cover(source.skin, lo, hi);
    }
    const cuts = this.cuts(links, source);
    // The triangles of the skin, by the cuts that split them.
    const of = new Map<number, Cut[]>();
    for (const cut of cuts) for (const f of cut.faces) { const list = of.get(f); if (list) list.push(cut); else of.set(f, [cut]); }
    const sorted = new Map<string, {cuts: Cut[]; faces: number[]}>();
    for (const [f, list] of of) { const key = list.length === 1 ? list[0].key : list.map(c => c.key).join('+'), held = sorted.get(key); if (held) held.faces.push(f); else sorted.set(key, {cuts: list, faces: [f]}); }
    const cells = new Map<string, Cell>(), fresh = new Set<string>(), again = new Set<Cell>(), crossed = new Map<Cut, Cell[]>();
    for (const [key, {cuts, faces}] of sorted) {
      const hidden = Uint32Array.from(faces).sort(), held = this.cells.get(key);
      const cell = held && held.cuts.length === cuts.length && held.cuts.every((c, i) => c === cuts[i]) && same(held.hidden, hidden) ? held : this.split(cuts, hidden, source);
      if (cell !== held) { fresh.add(key); again.add(cell); }
      cells.set(key, cell);
      for (const cut of cuts) { const list = crossed.get(cut); if (list) list.push(cell); else crossed.set(cut, [cell]); }
    }
    const walls = new Map<Cut, Wall>();
    for (const cut of cuts) {
      const held = this.walls.get(cut), around = crossed.get(cut) ?? [], tops = held && !around.some(c => again.has(c)) ? held.tops : gather(cut, around);
      const kept = held && tops.length === held.tops.length && tops.every((t, i) => t.s === held.tops[i].s && same(t.x, held.tops[i].x));
      walls.set(cut, kept ? held : this.wall(cut, tops, source));
      if (!kept) fresh.add(cut.key);
    }
    const now = new Set<string>([...cells.keys(), ...cuts.map(c => c.key)]), byKey = new Map(cuts.map(c => [c.key, c]));
    for (const key of now) if (fresh.has(key) || !this.drawn.has(key)) delta.set(key, whole(walls.get(byKey.get(key)!), cells.get(key)));
    for (const key of this.drawn) if (!now.has(key)) delta.set(key, null);
    this.cells = cells; this.walls = walls; this.drawn = now;
    return delta;
  }
  /** The sheets of all links: those in one connected run of cubes are looked at together, and only where links came or went. */
  private cuts(links: readonly CutLink[], source: SplitSource): Cut[] {
    const root = links.map((_, i) => i), find = (i: number) => { while (root[i] !== i) i = root[i] = root[root[i]]; return i; }, held = new Map<number, number>();
    links.forEach((link, i) => { for (const corner of RING) {
      const key = cubeOf(link, corner), other = held.get(key);
      if (other === undefined) { held.set(key, i); continue; }
      const a = find(other), b = find(i);
      if (a < b) root[b] = a; else root[a] = b;
    } });
    const runs = new Map<number, CutLink[]>();
    links.forEach((link, i) => { const r = find(i), list = runs.get(r); if (list) list.push(link); else runs.set(r, [link]); });
    const clusters = new Map<number, {ids: number[]; cuts: Cut[]}>(), taken = new Set<string>(), again: CutLink[][] = [], out: Cut[] = [];
    for (const run of runs.values()) {
      const was = this.clusters.get(run[0].id), ids = run.map(l => l.id);
      if (!was || !same(was.ids, ids)) { again.push(run); continue; }
      clusters.set(ids[0], was);
      for (const cut of was.cuts) { taken.add(cut.key); out.push(cut); }
    }
    for (const run of again) {
      const cuts = cutSheets(run).map((sheet): Cut => {
        const ids = sheet.links.map(l => l.id).sort((a, b) => a - b), line = this.line(this.run(sheet, source), source);
        // A cut that grew keeps its name.
        let key: string | undefined;
        for (const id of ids) { const was = this.keys.get(id); if (was && !taken.has(was)) { key = was; break; } }
        taken.add(key ??= 'scalp:split:' + this.count++);
        return {key, ids, sheet, line, faces: line ? this.touched(line, source.skin) : new Set()};
      });
      clusters.set(run[0].id, {ids: run.map(l => l.id), cuts});
      out.push(...cuts);
    }
    this.clusters = clusters;
    this.keys = new Map(out.flatMap(c => c.ids.map(id => [id, c.key] as const)));
    return this.join(out.sort((a, b) => a.ids[0] - b.ids[0]), source);
  }
  private joined = new Map<string, {of: [Cut, Cut]; cut?: Cut}>();
  /** Along a step of the tissue a blade can have nothing to cut for a millimetre, and its cut is two sheets in line. It is one cut, and drawn as one. */
  private join(cuts: Cut[], source: SplitSource): Cut[] {
    const was = this.joined;
    this.joined = new Map();
    for (let i = 0; i < cuts.length; i++) for (let j = 0; j < cuts.length; j++) {
      const [a, b] = [cuts[i], cuts[j]];
      if (i === j || !a.line || !b.line) continue;
      const found = ends(a.line, b.line);
      if (!found) continue;
      const key = a.key + '+' + b.key, held = was.get(key);
      let cut = held?.of[0] === a && held.of[1] === b ? held.cut : undefined;
      if (!held || held.of[0] !== a || held.of[1] !== b) cut = this.one(a, b, found, source);
      this.joined.set(key, {of: [a, b], cut});
      if (!cut) continue;
      cuts = cuts.filter((_, k) => k !== i && k !== j);
      cuts.push(cut);
      cuts.sort((a, b) => a.ids[0] - b.ids[0]);
      i = -1;
      break;
    }
    return cuts;
  }
  private one(a: Cut, b: Cut, {from, to, turn}: Ends, source: SplitSource): Cut | undefined {
    const sheet = both(a.sheet, b.sheet, turn), n = a.sheet.at.length, side = (v: V3): V3 => [turn * v[0], turn * v[1], turn * v[2]];
    const first = from ? [...a.line!.run].reverse() : a.line!.run, second = (to ? [...b.line!.run].reverse() : b.line!.run).map(({v, out}): Step => ({v: v + n, out: out && {...out, v: v + n, normal: side(out.normal)}}));
    const last = first.filter(r => r.out).at(-1)!.out!, next = second.find(r => r.out)!.out!;
    if (!open(sheet, last, next, source)) return;
    const line = this.line([...first, ...second], source);
    return line && {key: a.ids[0] < b.ids[0] ? a.key : b.key, ids: [...a.ids, ...b.ids].sort((x, y) => x - y), sheet, line, faces: this.touched(line, source.skin)};
  }
  /** Carry a sheet's upper border out to the skin. */
  private run(sheet: Sheet, source: SplitSource): Step[] {
    const {positions: p, normals: n, triangles: t} = source.skin, corner = (v: number): V3 => [p[3 * v], p[3 * v + 1], p[3 * v + 2]];
    // Which way the sheet goes on from each point of its border.
    const inward = new Map<number, V3>(sheet.borders.flat().map(v => [v, [0, 0, 0]]));
    for (const q of sheet.quads) for (const v of q) { const sum = inward.get(v); if (sum) for (const w of q) for (let a = 0; a < 3; a++) sum[a] += sheet.at[w][a] - sheet.at[v][a]; }
    const way = (x: V3, m: V3, rest: V3): Way | undefined => {
      const sum = [0, 0, 0];
      for (const f of this.near.faces(x, OFF_SKIN)) for (let k = 0; k < 3; k++) for (let a = 0; a < 3; a++) sum[a] += n[3 * t[3 * f + k] + a];
      if (!size(sum)) return;
      const out = unit(sum), across = dot(out, m), up = along(out, m, -across), lean = size(up);
      if (lean < .3) return;
      const d = unit(up);
      // Not the sheet's lower edge, where it runs out of the tissue again.
      if (dot(rest, d) > .25 * size(rest)) return;
      let best = Infinity;
      for (const f of this.near.faces(along(x, d, OFF_SKIN / 2), OFF_SKIN / 2 + .5)) {
        const h = meets(x, d, corner(t[3 * f]), corner(t[3 * f + 1]), corner(t[3 * f + 2]));
        if (h > -OFF_SKIN / 2 && h < OFF_SKIN && Math.abs(h) < Math.abs(best)) best = h;
      }
      return Number.isFinite(best) ? {at: along(x, d, best), up: d, reach: Math.abs(across) / lean} : undefined;
    };
    const out = (v: number): Out | undefined => {
      const x = sheet.at[v], m = sheet.normal[v], rest = inward.get(v)!, cube = sheet.cube[v];
      let held = this.ways.get(cube);
      if (!held || !same(held.at, x) || !same(held.normal, m) || !same(held.rest, rest)) this.ways.set(cube, held = {at: x, normal: m, rest, way: way(x, m, rest)});
      const found = held.way;
      if (!found) return;
      // Tissue over it: the cut does not come out here.
      for (let h = STEP; h <= OFF_SKIN; h += STEP) for (const side of [-.15, .15]) {
        const q = along(along(x, found.up, h), m, side);
        if (tissue(q, source)) return;
      }
      return {v, normal: m, ...found};
    };
    let longest: Step[] = [], most = 0;
    for (const border of sheet.borders) {
      const ring = border.map(v => ({v, out: out(v)})), reached = ring.flatMap((r, i) => r.out ? [i] : []);
      if (!reached.length) continue;
      // The border is a ring: the line begins after the widest gap.
      let from = 0, widest = -1;
      reached.forEach((i, k) => { const gap = size(sub(ring[i].out!.at, ring[reached[(k || reached.length) - 1]].out!.at)); if (gap > widest) { widest = gap; from = i; } });
      const turned = [...ring.slice(from), ...ring.slice(0, from)];
      // The tissue's top runs in steps of a cell: between two places that reach the skin a riser may lie, which brings the line no further.
      let run: typeof longest = [], last = 0;
      const close = () => { run.length = run.length && last + 1; const count = run.filter(r => r.out).length; if (count > most) { most = count; longest = run; } run = []; };
      for (const r of turned) {
        if (r.out && run.length && size(sub(r.out.at, run[last].out!.at)) > RISER && !open(sheet, run[last].out!, r.out, source)) close();
        if (r.out) last = run.length;
        if (run.length || r.out) run.push(r);
      }
      close();
    }
    return longest;
  }
  /** The line of a run on the drawn skin. */
  private line(longest: Step[], {layer}: SplitSource): Line | undefined {
    const tops = longest.flatMap(r => r.out ? [r.out] : []);
    if (tops.length < 3) return;
    // The border can come up with a small hook: the line begins at its outermost point.
    const on = tops.findIndex(q => size(sub(q.at, tops[0].at)) > 6 * STEP);
    let first = 0;
    for (let i = 1; i < on; i++) if (size(sub(tops[i].at, tops[on].at)) > size(sub(tops[first].at, tops[on].at))) first = i;
    const kept = [tops[first]];
    for (const q of tops.slice(first + 1)) {
      const last = kept[kept.length - 1], step = sub(q.at, last.at);
      if (size(step) < .2 || kept.length > 1 && dot(step, sub(last.at, kept[kept.length - 2].at)) <= 0) continue;
      kept.push(q);
    }
    if (kept.length < 2) return;
    const even = (list: V3[], rounds: number) => {
      for (let r = 0; r < rounds; r++) list = list.map((x, i) => i && i + 1 < list.length ? [0, 1, 2].map(a => .25 * list[i - 1][a] + .5 * x[a] + .25 * list[i + 1][a]) as V3 : x);
      return list;
    };
    const level = (list: number[], rounds: number) => { for (let r = 0; r < rounds; r++) list = list.map((x, i) => .25 * list[Math.max(0, i - 1)] + .5 * x + .25 * list[Math.min(list.length - 1, i + 1)]); return list; };
    const line: Line = {at: even(kept.map(k => k.at), 6), normal: even(kept.map(k => k.normal), 6).map(unit), up: even(kept.map(k => k.up), 6).map(unit), s: [0], length: 0, skin: [], fat: [], total: [], lower: [], run: longest,
      reach: Math.min(OFF_SKIN, SIDE + .05 + OFF_SKIN * Math.max(...kept.map(k => k.reach)))};
    for (let i = 1; i < line.at.length; i++) line.s.push(line.s[i - 1] + size(sub(line.at[i], line.at[i - 1])));
    line.length = line.s[line.s.length - 1];
    if (line.length < 2 * STEP) return;
    for (let i = 0; i < line.at.length; i++) {
      let skinTo = 0, fatTo = 0, to = 0;
      for (let h = 0; h < THICK; h += STEP) {
        const q = along(line.at[i], line.up[i], -h), is = layer(q[0], q[1], q[2]);
        if (is < 0) { if (to) break; continue; }
        to = h; if (is === 0) skinTo = h; if (is < 2) fatTo = h;
      }
      line.skin.push(skinTo); line.fat.push(Math.max(fatTo, skinTo)); line.total.push(to || 1);
    }
    for (const key of ['skin', 'fat', 'total'] as const) line[key] = level(line[key], 20);
    let s = 0;
    for (const {v, out} of longest) { if (out) s = Math.max(s, Math.min(line.length, nearestOn(line, out.at)?.s ?? s)); line.lower.push({v, s}); }
    return line;
  }
  /** The triangles of the skin a line splits, and all those round a point whose lip it decides. */
  private touched(line: Line, {positions: p, triangles: t}: SplitSkin) {
    const local = new Set<number>(), near = new Set<number>(), out = new Set<number>();
    for (const x of line.at) this.near.faces(x, OFF_SKIN, local);
    const place = new Map<number, Place | undefined>();
    const of = (v: number) => { if (!place.has(v)) place.set(v, nearestOn(line, [p[3 * v], p[3 * v + 1], p[3 * v + 2]])); return place.get(v); };
    for (const f of local) for (let k = 0; k < 3; k++) { const v = t[3 * f + k], q = of(v); if (q && Math.abs(q.phi) <= line.reach && q.s >= -SIDE && q.s <= line.length + SIDE) near.add(v); }
    for (const f of local) {
      const c = [t[3 * f], t[3 * f + 1], t[3 * f + 2]];
      if (c.some(v => near.has(v))) { out.add(f); continue; }
      const q = c.map(of);
      if (q.every(Boolean) && q.some(a => a!.phi >= 0) && q.some(a => a!.phi < 0) && q.every(a => Math.abs(a!.phi) < OFF_SKIN) && q.some(a => a!.s > 0 && a!.s < line.length)) out.add(f);
    }
    return out;
  }
  /** One patch of the skin: its triangles, split along one line after the other. A point has a number; the corners of a triangle hold their places in the source face. */
  private split(cuts: Cut[], hidden: Uint32Array, {skin, mm}: SplitSource): Cell {
    const {positions: p, triangles: t} = skin, tops = new Map<Cut, Top[]>();
    interface Part {face: number; v: number[]; b: V3[]}
    const at: V3[] = [], bind: (Lip | undefined)[] = [], number = new Map<number, number>();
    const add = (x: V3, lip?: Lip) => { at.push(x); bind.push(lip); return at.length - 1; };
    let parts: Part[] = Array.from(hidden, face => ({face, b: [[1, 0, 0], [0, 1, 0], [0, 0, 1]], v: [0, 1, 2].map(k => {
      const v = t[3 * face + k];
      let i = number.get(v);
      if (i === undefined) number.set(v, i = add([p[3 * v], p[3 * v + 1], p[3 * v + 2]]));
      return i;
    })}));
    const before = (a: V3, b: V3) => a[0] - b[0] || a[1] - b[1] || a[2] - b[2], far = new Float64Array(number.size).fill(FAR);
    for (const cut of cuts) {
      const line = cut.line!, top: {s: number; lip: [number, number]}[] = [], places = at.map(x => nearestOn(line, x)), count = at.length;
      const lipAt = (x: V3, q: Place, side: number): Lip => {
        const up = unit(mix(line.up[q.i], line.up[q.i + 1], q.t)), e = sub(line.at[q.i + 1], line.at[q.i]);
        let m = unit(cross(up, e));
        if (dot(m, line.normal[q.i]) < 0) m = [-m[0], -m[1], -m[2]];
        return {at: along(x, m, side * Math.max(0, SIDE - Math.abs(q.phi))), down: [-up[0], -up[1], -up[2]], off: Math.abs(q.phi)};
      };
      for (let v = 0; v < count; v++) {
        const q = places[v];
        // How far each point of the skin is from the cut: zero on a lip.
        if (q && v < far.length) far[v] = Math.min(far[v], mm * Math.hypot(q.phi, Math.max(0, -q.s, q.s - line.length)));
        if (!q || Math.abs(q.phi) > line.reach || q.s < 0 || q.s > line.length || bind[v] && bind[v]!.off <= Math.abs(q.phi)) continue;
        bind[v] = lipAt(at[v], q, q.phi < 0 ? -1 : 1);
      }
      const crossings = new Map<number, {s: number; lip?: [number, number]; x: V3}>();
      const crossed = (a: number, b: number) => {
        const key = Math.min(a, b) * 2 ** 26 + Math.max(a, b);
        let c = crossings.get(key);
        if (!c) {
          // From the same end in every patch, so that the neighbour finds the same place.
          const [i, j] = before(at[a], at[b]) < 0 ? [a, b] : [b, a], f = places[i]!, g = places[j]!, k = f.phi / (f.phi - g.phi), x = mix(at[i], at[j], k), q = nearestOn(line, x), s = q?.s ?? -1;
          c = {s, x};
          if (q && s > 0 && s < line.length) top.push({s, lip: c.lip = [-1, 1].map(side => add(x, lipAt(x, {...q, phi: 0}, side))) as [number, number]});
          crossings.set(key, c);
        }
        return c;
      };
      const next: Part[] = [];
      for (const part of parts) {
        const q = part.v.map(v => places[v]), side = q.map(a => a ? a.phi >= 0 : undefined);
        if (q.some(a => !a || Math.abs(a.phi) >= OFF_SKIN + 1) || side[0] === side[1] && side[1] === side[2]) { next.push(part); continue; }
        const odd = side[1] === side[2] ? 0 : side[0] === side[2] ? 1 : 2, v = [0, 1, 2].map(k => part.v[(odd + k) % 3]), b = [0, 1, 2].map(k => part.b[(odd + k) % 3]);
        const mine = places[v[0]]!.phi >= 0 ? 1 : 0, along = (k: number) => { const f = places[v[0]]!.phi, g = places[v[k]]!.phi; return mix(b[0], b[k], f / (f - g)); };
        const one = crossed(v[0], v[1]), two = crossed(v[0], v[2]), b1 = along(1), b2 = along(2), give = (v: number[], b: V3[]) => next.push({face: part.face, v, b});
        if (one.lip && two.lip) {
          give([v[0], one.lip[mine], two.lip[mine]], [b[0], b1, b2]);
          give([one.lip[1 - mine], v[1], v[2]], [b1, b[1], b[2]]);
          give([one.lip[1 - mine], v[2], two.lip[1 - mine]], [b1, b[2], b2]);
        } else if (one.lip || two.lip) {
          // The cut ends in this triangle.
          const from = one.lip ? one : two, to = one.lip ? two : one, end = to.s <= 0 ? 0 : line.length, k = Math.max(0, Math.min(1, (end - from.s) / (to.s - from.s || 1)));
          const x = mix(from.x, to.x, k), c = one.lip ? mix(b1, b2, k) : mix(b2, b1, k), tip = add(x);
          top.push({s: end, lip: [tip, tip]});
          const ring: [number, V3][] = one.lip ? [[v[0], b[0]], [one.lip[mine], b1], [one.lip[1 - mine], b1], [v[1], b[1]], [v[2], b[2]]]
            : [[v[0], b[0]], [v[1], b[1]], [v[2], b[2]], [two.lip![1 - mine], b2], [two.lip![mine], b2]];
          const gap = one.lip ? 1 : 3;
          ring.forEach(([w, e], i) => { const [u, f] = ring[(i + 1) % 5]; if (i !== gap) give([w, u, tip], [e, f, c]); });
        } else next.push(part);
      }
      parts = next;
      tops.set(cut, top.map(({s, lip}) => ({s, x: at[lip[0]], lip: [bind[lip[0]], bind[lip[1]]]})));
    }
    const triangles = new Uint32Array(3 * parts.length), slot = new Map<number, number>(), used: {face: number; i: number; b: V3}[] = [], size26 = 2 ** 26;
    parts.forEach(({face, v, b}, n) => v.forEach((i, k) => {
      const key = face * size26 + i;
      let at = slot.get(key);
      if (at === undefined) { slot.set(key, at = used.length); used.push({face, i, b: b[k]}); }
      triangles[3 * n + k] = at;
    }));
    const bary = new Float32Array(3 * used.length);
    used.forEach(({b}, v) => bary.set(b, 3 * v));
    return {cuts, hidden, tops, bind: binding(used.map(c => bind[c.i])),
      patch: {triangles, face: Int32Array.from(used, c => c.face), bary, edge: Float32Array.from(used, ({i}) => i < far.length ? far[i] : 0), sourceFaces: Uint32Array.from(parts, q => q.face)}};
  }
  /** The two lips of a cut below the skin: the same places, each facing the other. */
  private wall({sheet, line}: Cut, top: Top[], {mm}: SplitSource): Wall {
    const wallAt: number[] = [], wallN: number[] = [], index: number[] = [], lips: {at: V3; down: V3}[] = [], depth: number[] = [], total: number[] = [], own = sheet.at.length, count = own + top.length;
    const places = line && Array.from({length: count}, (_, i) => nearestOn(line, i < own ? sheet.at[i] : top[i - own].x));
    for (const side of [-1, 1]) for (let i = 0; i < count; i++) {
      const q = places?.[i], drawn = i < own ? sheet.at[i] : top[i - own].x;
      // A step of the tissue's top can stand out of the drawn skin, which is smooth: the face ends there.
      const up = q && unit(mix(line!.up[q.i], line!.up[q.i + 1], q.t)), over = i < own && q ? dot(sub(drawn, mix(line!.at[q.i], line!.at[q.i + 1], q.t)), up!) + UNDER : 0, x = over > 0 ? along(drawn, up!, -over) : drawn;
      const n = i < own ? sheet.normal[i] : q ? unit(mix(line!.normal[q.i], line!.normal[q.i + 1], q.t)) : [0, 0, 1];
      const held = i < own ? undefined : top[i - own].lip[side < 0 ? 0 : 1], down = held?.down ?? (up ? up.map(a => -a) as V3 : [0, 0, 0] as V3);
      wallAt.push(...x); wallN.push(-side * n[0], -side * n[1], -side * n[2]);
      lips.push(held ?? {at: along(x, n, side * SIDE), down});
      if (q) {
        const of = (list: number[]) => (list[q.i] + q.t * (list[q.i + 1] - list[q.i])) * mm, deep = i < own ? Math.max(0, dot(sub(x, mix(line!.at[q.i], line!.at[q.i + 1], q.t)), down)) * mm : 0;
        const all = Math.max(of(line!.total), deep, .5);
        depth.push(strataDepth(deep, all, of(line!.skin), of(line!.fat))); total.push(all);
      } else { depth.push(4); total.push(8); }
    }
    const face = (a: number, b: number, c: number) => {
      const x = (i: number): V3 => [wallAt[3 * i], wallAt[3 * i + 1], wallAt[3 * i + 2]], g = cross(sub(x(b), x(a)), sub(x(c), x(a)));
      if (size(g) < 1e-12) return;
      const out = dot(g, [wallN[3 * a] + wallN[3 * b], wallN[3 * a + 1] + wallN[3 * b + 1], wallN[3 * a + 2] + wallN[3 * b + 2]]) > 0;
      const [q, r] = out ? [b, c] : [c, b];
      index.push(a, q, r, count + a, count + r, count + q);
    };
    for (const [a, b, c, d] of sheet.quads) {
      if (size(sub(sheet.at[a], sheet.at[c])) <= size(sub(sheet.at[b], sheet.at[d]))) { face(a, b, c); face(a, c, d); } else { face(a, b, d); face(b, c, d); }
    }
    // Between the border of the sheet and the line on the skin, both in the order of the line.
    const low = line?.lower ?? [];
    if (top.length > 1 && low.length > 1) for (let i = 0, j = 0; i + 1 < low.length || j + 1 < top.length;) {
      const on = j + 1 >= top.length || i + 1 < low.length && low[i + 1].s <= top[j + 1].s;
      if (on) { face(low[i].v, low[i + 1].v, own + j); i++; } else { face(low[i].v, own + j, own + j + 1); j++; }
    }
    return {tops: top, bind: binding(lips), depth: Float32Array.from(depth), total: Float32Array.from(total), facing: {vertex: Int32Array.from({length: 2 * count}, (_, i) => (i + count) % (2 * count))},
      wall: {positions: Float32Array.from(wallAt), normals: Float32Array.from(wallN), wall: Uint32Array.from(index), owners: new Int32Array(2 * count).fill(-1)}};
  }
}

/** Where a cut's line crosses the skin, in all the patches it runs through. Two patches have the crossings of their common edges. */
function gather(cut: Cut, cells: readonly Cell[]): Top[] {
  const all = cells.flatMap(c => c.tops.get(cut) ?? []).sort((a, b) => a.s - b.s);
  return all.filter((t, i) => { for (let j = i - 1; j >= 0 && all[j].s === t.s; j--) if (same(all[j].x, t.x)) return false; return true; });
}
/** What is drawn under one key. The world poses it in place, so it gets its own copy. */
function whole(wall: Wall | undefined, cell: Cell | undefined): HeadCut {
  const w = wall?.wall ?? NOTHING;
  return {kind: 'scalp', rims: 0, welded: 0, rimVertices: 0, rimFallbacks: 0, opening: {axis: 2, from: [0, 0], size: [0, 0], n: N, removed: new Uint8Array(0)},
    wall: {...w, positions: w.positions.slice(), normals: w.normals.slice()}, depth: wall?.depth ?? new Float32Array(0), total: wall?.total ?? new Float32Array(0), facing: wall?.facing,
    patches: cell ? [{sheet: 'skin', hidden: cell.hidden, patch: cell.patch}] : [], bind: {wall: wall?.bind ?? binding([]), patch: cell?.bind ?? binding([])}};
}
