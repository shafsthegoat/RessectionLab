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
/** One cut link: its lower sample (quarter cells), axis, where it was crossed and the cut's normal there, towards the upper sample (cells). */
export interface CutLink {sample: V3; axis: number; at: V3; normal: V3; word: number}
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
    out.push({sample, axis, at, word, normal: unit([0, 1, 2].map(a => affine[0][a] * n[0] + affine[1][a] * n[1] + affine[2][a] * n[2]))});
  }
  return out;
}

/** A piece of the cut that is one sheet: points, normals, four-sided patches and its border, in the order it runs. */
interface Sheet {at: V3[]; normal: V3[]; quads: [number, number, number, number][]; borders: number[][]; links: CutLink[]}

export function cutSheets(links: readonly CutLink[]): Sheet[] {
  const cubes = new Map<string, number>(), sums: number[][] = [], rings: number[][] = [];
  for (const {sample, axis, at} of links) {
    const ring = [];
    for (const [b, c] of [[0, 0], [1, 0], [1, 1], [0, 1]]) {
      const q = [...sample];
      q[(axis + 1) % 3] -= b; q[(axis + 2) % 3] -= c;
      const key = q.join();
      let v = cubes.get(key);
      if (v === undefined) { cubes.set(key, v = sums.length); sums.push([0, 0, 0, 0]); }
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
    const sheet: Sheet = {at: [], normal: [], quads: [], borders: [], links: mine.map(q => links[q])}, inside = new Set(mine), ends = new Map<number, number[]>();
    const point = (v: number) => {
      let i = number.get(v);
      if (i === undefined) { number.set(v, i = sheet.at.length); const s = sums[v]; sheet.at.push([s[0] / s[3], s[1] / s[3], s[2] / s[3]]); sheet.normal.push([0, 0, 0]); }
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
interface Line {at: V3[]; normal: V3[]; up: V3[]; s: number[]; length: number; skin: number[]; fat: number[]; total: number[]; lower: {v: number; s: number}[]; reach: number}
interface Place {phi: number; s: number; off: number; i: number; t: number}

function nearestOn(line: Line, x: ArrayLike<number>): Place | undefined {
  let best: Place | undefined;
  for (let i = 0; i + 1 < line.at.length; i++) {
    const p = line.at[i], e = sub(line.at[i + 1], p), l = size(e), r = sub(x, p);
    let t = dot(r, e) / (l * l);
    if (i > 0) t = Math.max(0, t);
    if (i + 2 < line.at.length) t = Math.min(1, t);
    const k = Math.max(0, Math.min(1, t)), up = unit(mix(line.up[i], line.up[i + 1], k)), d = sub(r, [t * e[0], t * e[1], t * e[2]]), h = dot(d, up);
    if (Math.abs(h) > OFF_SKIN + 1) continue;
    const flat = along(d, up, -h), off = size(flat) + Math.max(0, -t, t - 1) * l * .5;
    if (best && off >= best.off) continue;
    let n = unit(cross(up, e));
    if (dot(n, line.normal[i]) < 0) n = [-n[0], -n[1], -n[2]];
    const side = dot(flat, n);
    best = {phi: side < 0 ? -size(flat) : size(flat), s: line.s[i] + t * l, off, i, t: k};
  }
  return best;
}

/** The triangles of a sheet by where they lie, for the neighbourhood of the cuts only: the whole sheet is gone through when a cut leaves it. */
class Near {
  private box?: number[];
  private bins = new Map<number, number[]>();
  private of?: ArrayLike<number>;
  private static readonly PAD = 20;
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
  faces(x: ArrayLike<number>, reach: number) {
    const out = new Set<number>();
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

export class SplitCuts {
  private readonly near = new Near();
  private drawn = new Map<string, {name: string; faces: Set<number>}>();
  private skin?: ArrayLike<number>;
  /** The cuts that are new, changed or (null) gone, by key. */
  update(given: readonly CutLink[], source: SplitSource): Map<string, HeadCut | null> {
    // The world sends what is new after what was there: the drawing must not hang on that order.
    const place = ({sample: [x, y, z], axis}: CutLink) => ((x * 4096 + y) * 4096 + z) * 4 + axis, links = [...given].sort((a, b) => place(a) - place(b));
    const delta = new Map<string, HeadCut | null>();
    if (this.skin !== source.skin.positions) { for (const key of this.drawn.keys()) delta.set(key, null); this.drawn.clear(); this.skin = source.skin.positions; }
    if (links.length) {
      const lo = [0, 1, 2].map(a => links.reduce((m, l) => Math.min(m, l.at[a]), Infinity) - 6), hi = [0, 1, 2].map(a => links.reduce((m, l) => Math.max(m, l.at[a]), -Infinity) + 6);
      this.near.cover(source.skin, lo, hi);
    }
    // Cuts that split the same triangles of the skin are drawn together.
    const cuts = cutSheets(links).map(sheet => { const line = this.line(sheet, source); return {sheet, line, faces: line ? this.touched(line, source.skin) : new Set<number>()}; });
    const groups: (typeof cuts)[] = [], of = new Map<number, number>();
    for (const cut of cuts) {
      const meet = new Set<number>();
      for (const f of cut.faces) { const g = of.get(f); if (g !== undefined) meet.add(g); }
      const at = groups.length, group = [cut];
      for (const g of meet) { group.push(...groups[g]); groups[g] = []; }
      groups.push(group);
      for (const c of group) for (const f of c.faces) of.set(f, at);
    }
    const now = new Map<string, {name: string; faces: Set<number>}>();
    for (const group of groups) if (group.length) {
      const all = group.flatMap(c => c.sheet.links).map(l => `${l.sample}/${l.word & 0xffc0}`).sort(), name = all.join(), key = 'scalp:split:' + all[0];
      const faces = new Set(group.flatMap(c => [...c.faces]));
      now.set(key, {name, faces});
      if (this.drawn.get(key)?.name !== name) delta.set(key, this.draw(group, faces, source));
    }
    for (const key of this.drawn.keys()) if (!now.has(key)) delta.set(key, null);
    this.drawn = now;
    return delta;
  }
  /** Carry a sheet's upper border out to the skin. */
  private line(sheet: Sheet, {field, region, skin, layer}: SplitSource): Line | undefined {
    const {positions: p, normals: n, triangles: t} = skin, corner = (v: number): V3 => [p[3 * v], p[3 * v + 1], p[3 * v + 2]];
    interface Out {v: number; at: V3; up: V3; normal: V3; reach: number}
    // Which way the sheet goes on from each point of its border.
    const inward = new Map<number, V3>(sheet.borders.flat().map(v => [v, [0, 0, 0]]));
    for (const q of sheet.quads) for (const v of q) { const sum = inward.get(v); if (sum) for (const w of q) for (let a = 0; a < 3; a++) sum[a] += sheet.at[w][a] - sheet.at[v][a]; }
    const out = (v: number): Out | undefined => {
      const x = sheet.at[v], m = sheet.normal[v], sum = [0, 0, 0], faces = this.near.faces(x, OFF_SKIN);
      for (const f of faces) for (let k = 0; k < 3; k++) for (let a = 0; a < 3; a++) sum[a] += n[3 * t[3 * f + k] + a];
      if (!size(sum)) return;
      const out = unit(sum), across = dot(out, m), up = along(out, m, -across), lean = size(up);
      if (lean < .3) return;
      const d = unit(up), rest = inward.get(v)!;
      // Not the sheet's lower edge, where it runs out of the tissue again.
      if (dot(rest, d) > .25 * size(rest)) return;
      for (let h = STEP; h <= OFF_SKIN; h += STEP) for (const side of [-.15, .15]) {
        const q = along(along(x, d, h), m, side);
        if (field.holder(region, q[0], q[1], q[2]) >= 0) return;
      }
      let best = Infinity;
      for (const f of this.near.faces(along(x, d, OFF_SKIN / 2), OFF_SKIN / 2 + .5)) {
        const h = meets(x, d, corner(t[3 * f]), corner(t[3 * f + 1]), corner(t[3 * f + 2]));
        if (h > -OFF_SKIN / 2 && h < OFF_SKIN && Math.abs(h) < Math.abs(best)) best = h;
      }
      return Number.isFinite(best) ? {v, at: along(x, d, best), up: d, normal: m, reach: Math.abs(across) / lean} : undefined;
    };
    let longest: {v: number; out?: Out}[] = [], most = 0;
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
        if (r.out && run.length && size(sub(r.out.at, run[last].out!.at)) > RISER) close();
        if (r.out) last = run.length;
        if (run.length || r.out) run.push(r);
      }
      close();
    }
    const tops = longest.flatMap(r => r.out ? [r.out] : []);
    if (tops.length < 3) return;
    const kept = [tops[0]];
    for (const q of tops.slice(1)) {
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
    const line: Line = {at: even(kept.map(k => k.at), 6), normal: even(kept.map(k => k.normal), 6).map(unit), up: even(kept.map(k => k.up), 6).map(unit), s: [0], length: 0, skin: [], fat: [], total: [], lower: [],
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
    for (const x of line.at) for (const f of this.near.faces(x, OFF_SKIN)) local.add(f);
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
  private draw(group: {sheet: Sheet; line?: Line}[], faces: ReadonlySet<number>, {skin, mm}: SplitSource): HeadCut {
    const {positions: p, triangles: t} = skin;
    // The skin: its triangles, split along one line after the other. A point has a number; the corners of a triangle hold their places in the source face.
    interface Part {face: number; v: number[]; b: V3[]}
    const at: V3[] = [], bind: ({at: V3; down: V3; off: number} | undefined)[] = [], number = new Map<number, number>();
    const add = (x: V3, lip?: {at: V3; down: V3; off: number}) => { at.push(x); bind.push(lip); return at.length - 1; };
    const hidden = Uint32Array.from(faces).sort();
    let parts: Part[] = Array.from(hidden, face => ({face, b: [[1, 0, 0], [0, 1, 0], [0, 0, 1]], v: [0, 1, 2].map(k => {
      const v = t[3 * face + k];
      let i = number.get(v);
      if (i === undefined) number.set(v, i = add([p[3 * v], p[3 * v + 1], p[3 * v + 2]]));
      return i;
    })}));
    const wallAt: number[] = [], wallN: number[] = [], index: number[] = [], lips: {at: V3; down: V3}[] = [], depth: number[] = [], total: number[] = [], mate: number[] = [];
    for (const {sheet, line} of group) {
      const top: {s: number; lip: [number, number]}[] = [];
      if (line) {
        const places = at.map(x => nearestOn(line, x)), count = at.length;
        const lipAt = (x: V3, q: Place, side: number) => {
          const up = unit(mix(line.up[q.i], line.up[q.i + 1], q.t)), e = sub(line.at[q.i + 1], line.at[q.i]);
          let m = unit(cross(up, e));
          if (dot(m, line.normal[q.i]) < 0) m = [-m[0], -m[1], -m[2]];
          return {at: along(x, m, side * Math.max(0, SIDE - Math.abs(q.phi))), down: [-up[0], -up[1], -up[2]] as V3, off: Math.abs(q.phi)};
        };
        for (let v = 0; v < count; v++) {
          const q = places[v];
          if (!q || Math.abs(q.phi) > line.reach || q.s < 0 || q.s > line.length || bind[v] && bind[v]!.off <= Math.abs(q.phi)) continue;
          bind[v] = lipAt(at[v], q, q.phi < 0 ? -1 : 1);
        }
        const crossings = new Map<number, {s: number; lip: [number, number]; x: V3} | {s: number; lip?: undefined; x: V3}>();
        const crossed = (a: number, b: number) => {
          const [i, j] = a < b ? [a, b] : [b, a], key = i * 2 ** 26 + j;
          let c = crossings.get(key);
          if (!c) {
            const f = places[i]!, g = places[j]!, k = f.phi / (f.phi - g.phi), x = mix(at[i], at[j], k), q = nearestOn(line, x), s = q?.s ?? -1;
            if (q && s > 0 && s < line.length) {
              const lip = [-1, 1].map(side => add(x, lipAt(x, {...q, phi: 0}, side))) as [number, number];
              top.push({s, lip}); c = {s, lip, x};
            } else c = {s, x};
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
      }
      top.sort((a, b) => a.s - b.s);
      // The two lips below it: the same places, each facing the other.
      const from = wallAt.length / 3, count = sheet.at.length + top.length;
      for (const side of [-1, 1]) for (let i = 0; i < count; i++) {
        const own = i < sheet.at.length, edge = own ? undefined : top[i - sheet.at.length], drawn = own ? sheet.at[i] : at[edge!.lip[side < 0 ? 0 : 1]], q = line && nearestOn(line, drawn);
        // A step of the tissue's top can stand out of the drawn skin, which is smooth: the face ends there.
        const up = q && unit(mix(line!.up[q.i], line!.up[q.i + 1], q.t)), over = own && q ? dot(sub(drawn, mix(line!.at[q.i], line!.at[q.i + 1], q.t)), up!) + UNDER : 0, x = over > 0 ? along(drawn, up!, -over) : drawn;
        const n = own ? sheet.normal[i] : q ? unit(mix(line!.normal[q.i], line!.normal[q.i + 1], q.t)) : [0, 0, 1];
        const held = own ? undefined : bind[edge!.lip[side < 0 ? 0 : 1]], down = held?.down ?? (up ? up.map(a => -a) as V3 : [0, 0, 0] as V3);
        wallAt.push(...x); wallN.push(-side * n[0], -side * n[1], -side * n[2]);
        lips.push(held ?? {at: along(x, n, side * SIDE), down});
        mate.push(from + (side < 0 ? count : 0) + i);
        if (q) {
          const of = (list: number[]) => (list[q.i] + q.t * (list[q.i + 1] - list[q.i])) * mm, deep = own ? Math.max(0, dot(sub(x, mix(line!.at[q.i], line!.at[q.i + 1], q.t)), down)) * mm : 0;
          const all = Math.max(of(line!.total), deep, .5);
          depth.push(strataDepth(deep, all, of(line!.skin), of(line!.fat))); total.push(all);
        } else { depth.push(4); total.push(8); }
      }
      const face = (a: number, b: number, c: number) => {
        const x = (i: number): V3 => [wallAt[3 * (from + i)], wallAt[3 * (from + i) + 1], wallAt[3 * (from + i) + 2]], g = cross(sub(x(b), x(a)), sub(x(c), x(a)));
        if (size(g) < 1e-12) return;
        const out = dot(g, [wallN[3 * (from + a)] + wallN[3 * (from + b)], wallN[3 * (from + a) + 1] + wallN[3 * (from + b) + 1], wallN[3 * (from + a) + 2] + wallN[3 * (from + b) + 2]]) > 0;
        const [q, r] = out ? [b, c] : [c, b];
        index.push(from + a, from + q, from + r, from + count + a, from + count + r, from + count + q);
      };
      for (const [a, b, c, d] of sheet.quads) {
        if (size(sub(sheet.at[a], sheet.at[c])) <= size(sub(sheet.at[b], sheet.at[d]))) { face(a, b, c); face(a, c, d); } else { face(a, b, d); face(b, c, d); }
      }
      // Between the border of the sheet and the line on the skin, both in the order of the line.
      const low = line?.lower ?? [];
      if (top.length > 1 && low.length > 1) for (let i = 0, j = 0; i + 1 < low.length || j + 1 < top.length;) {
        const on = j + 1 >= top.length || i + 1 < low.length && low[i + 1].s <= top[j + 1].s;
        if (on) { face(low[i].v, low[i + 1].v, sheet.at.length + j); i++; } else { face(low[i].v, sheet.at.length + j, sheet.at.length + j + 1); j++; }
      }
    }
    const corners = parts.flatMap(({face, v, b}) => v.map((i, k) => ({face, i, b: b[k]}))), triangles = new Uint32Array(corners.length), slot = new Map<string, number>(), used: typeof corners = [];
    corners.forEach((c, k) => {
      const key = c.i + '/' + c.face;
      let v = slot.get(key);
      if (v === undefined) { slot.set(key, v = used.length); used.push(c); }
      triangles[k] = v;
    });
    // How far each point of the skin is from the cut: zero on a lip.
    const edge = Float32Array.from(used, ({i}) => {
      if (i >= number.size) return 0;
      let least = FAR;
      for (const {line} of group) {
        const q = line && nearestOn(line, at[i]);
        if (q) least = Math.min(least, mm * Math.hypot(q.phi, Math.max(0, -q.s, q.s - line!.length)));
      }
      return least;
    });
    const binding = (list: ({at: V3; down: V3} | undefined)[]): SoftBind => ({at: Float32Array.from(list.flatMap(l => l?.at ?? [NaN, NaN, NaN])), down: Float32Array.from(list.flatMap(l => l?.down ?? [0, 0, 0]))});
    const sides = wallAt.length / 3;
    return {kind: 'scalp', rims: 0, welded: 0, rimVertices: 0, rimFallbacks: 0, opening: {axis: 2, from: [0, 0], size: [0, 0], n: N, removed: new Uint8Array(0)},
      wall: {positions: Float32Array.from(wallAt), normals: Float32Array.from(wallN), wall: Uint32Array.from(index), owners: new Int32Array(wallAt.length / 3).fill(-1)},
      depth: Float32Array.from(depth), total: Float32Array.from(total), facing: {vertex: Int32Array.from({length: sides}, (_, i) => mate[i])},
      patches: [{sheet: 'skin', hidden, patch: {triangles, face: Int32Array.from(used, c => c.face), bary: Float32Array.from(used.flatMap(c => c.b)), edge, sourceFaces: Uint32Array.from(parts, q => q.face)}}],
      bind: {wall: binding(lips), patch: binding(used.map(c => bind[c.i]))}};
  }
}
