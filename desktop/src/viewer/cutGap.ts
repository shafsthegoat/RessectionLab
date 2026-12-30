/** How far a cut stands open at each point of its wall: the distance to the facing point of the opposite lip.
 * The partners are found once on the wall at rest; the distance follows the wall as tissue is drawn apart. */
import {useReference} from './referencePaths.ts';

const CELL_MM = 1, REACH_MM = 3;

/** Per vertex of a piece of wall the vertex it faces (-1: none within reach) and, where the wall is in several pieces, which of `keys` holds it. */
export interface Facing {vertex: Int32Array; piece?: Uint16Array; keys?: string[]}
interface Wall {key: string; at: ArrayLike<number>; to: ArrayLike<number>; mate: Int32Array; of: (Wall | null)[]; far: Float32Array; reverse: Float64Array; lo: number[]; hi: number[]; cells: number[]}
interface Run {wall: Wall; vertices: number[]; box: number[]; facing: number[]; radius: number; i: number; j: number; k: number}
interface Box {lo: number[]; hi: number[]}

/** The vertices of a wall by place and normal; of two that are the same the last. */
class Places {
  private readonly slots: Int32Array;
  private readonly wall: Wall;
  constructor(wall: Wall) {
    const count = wall.mate.length;
    this.wall = wall;
    this.slots = new Int32Array(1 << Math.ceil(Math.log2(2 * count + 2))).fill(-1);
    for (let v = 0; v < count; v++) this.slots[this.slot(wall, v)] = v;
  }
  private slot(w: Wall, v: number) {
    const {at, to} = this.wall, {slots} = this, mask = slots.length - 1;
    let h = 17;
    for (let a = 0; a < 6; a++) {
      word[0] = (a < 3 ? w.at[3 * v + a] : w.to[3 * v + a - 3]) + 0;   // one zero
      h = Math.imul(h ^ words[0], 0x9e3779b1); h = Math.imul(h ^ (h >>> 15) ^ words[1], 0x85ebca6b);
    }
    for (let i = (h ^ (h >>> 13)) & mask;; i = (i + 1) & mask) {
      const q = slots[i];
      if (q < 0 || at[3 * q] === w.at[3 * v] && at[3 * q + 1] === w.at[3 * v + 1] && at[3 * q + 2] === w.at[3 * v + 2] &&
        to[3 * q] === w.to[3 * v] && to[3 * q + 1] === w.to[3 * v + 1] && to[3 * q + 2] === w.to[3 * v + 2]) return i;
    }
  }
  /** The vertex that is the same as v of `wall` (-1: none). */
  find(wall: Wall, v: number) { return this.slots[this.slot(wall, v)]; }
}
const word = new Float64Array(1), words = new Int32Array(word.buffer);

/** The walls of the cuts of one tissue in pieces, with what every vertex faces. A piece that changes costs the vertices near what changed in it.
 * Normals point out of the tissue; `mm` is the length of one position unit. */
export class FacingWalls {
  private readonly walls = new Map<string, Wall>();
  private readonly cells = new Map<number, Run[]>();
  private readonly mm: number;
  private readonly reference = useReference('head-wall-search');
  constructor(mm = 1) { this.mm = mm; }
  private cell(x: number, y: number, z: number) {
    const s = this.mm / CELL_MM;
    return ((Math.floor(x * s) + 1024) * 65536 + Math.floor(y * s) + 1024) * 65536 + Math.floor(z * s) + 1024;
  }
  /** Replace (or with null drop) pieces. Answers with the pieces whose vertices face something else than before. */
  set(delta: ReadonlyMap<string, {positions: ArrayLike<number>; normals: ArrayLike<number>} | null>): Map<string, Facing> {
    const touched = new Set<Wall>(), renumbered = new Map<Wall, {wall: Wall | null; to: Int32Array}>(), changed: (Box & {parts: Box[]})[] = [];
    const fresh: Wall[] = [], search = new Map<Wall, number[]>();
    for (const [key, part] of delta) {
      const old = this.walls.get(key), box = {lo: [Infinity, Infinity, Infinity], hi: [-Infinity, -Infinity, -Infinity]}, boxes = new Map<number, Box>();
      const grow = (b: Box, p: ArrayLike<number>, v: number) => {
        for (let a = 0; a < 3; a++) { b.lo[a] = Math.min(b.lo[a], p[3 * v + a]); b.hi[a] = Math.max(b.hi[a], p[3 * v + a]); }
      };
      // What changed, as one box and in cells: only the vertices near a changed cell look again.
      const change = (p: ArrayLike<number>, v: number) => {
        const c = this.cell(p[3 * v], p[3 * v + 1], p[3 * v + 2]);
        let part = boxes.get(c);
        if (!part) boxes.set(c, part = {lo: [Infinity, Infinity, Infinity], hi: [-Infinity, -Infinity, -Infinity]});
        grow(part, p, v); grow(box, p, v);
      };
      if (old) {
        this.walls.delete(key);
        for (const c of old.cells) {
          const left = this.cells.get(c)!.filter(run => run.wall !== old);
          if (left.length) this.cells.set(c, left); else this.cells.delete(c);
        }
      }
      let wall: Wall | null = null;
      if (part) {
        const {positions: at, normals: to} = part, count = at.length / 3;
        wall = {key, at, to, mate: new Int32Array(count).fill(-1), of: Array(count).fill(null), far: new Float32Array(count).fill(REACH_MM), reverse: new Float64Array(count),
          lo: [Infinity, Infinity, Infinity], hi: [-Infinity, -Infinity, -Infinity], cells: []};
        this.walls.set(key, wall); fresh.push(wall);
        const runs = new Map<number, Run>();
        for (let v = 0; v < count; v++) {
          grow(wall, at, v);
          const c = this.cell(at[3 * v], at[3 * v + 1], at[3 * v + 2]);
          let run = runs.get(c);
          if (!run) {
            const s = this.mm / CELL_MM;
            runs.set(c, run = {wall, vertices: [], box: [Infinity, Infinity, Infinity, -Infinity, -Infinity, -Infinity],
              facing: [Infinity, Infinity, Infinity, -Infinity, -Infinity, -Infinity, -Infinity], radius: 0,
              i: Math.floor(at[3 * v] * s), j: Math.floor(at[3 * v + 1] * s), k: Math.floor(at[3 * v + 2] * s)});
          }
          run.vertices.push(v);
          const threshold = wall.reverse[v] = -.3 * Math.hypot(to[3 * v], to[3 * v + 1], to[3 * v + 2]);
          run.facing[6] = Math.max(run.facing[6], threshold);
          for (let a = 0; a < 3; a++) {
            run.facing[a] = Math.min(run.facing[a], to[3 * v + a]);
            run.facing[a + 3] = Math.max(run.facing[a + 3], to[3 * v + a]);
          }
          for (let a = 0; a < 3; a++) { run.box[a] = Math.min(run.box[a], at[3 * v + a]); run.box[a + 3] = Math.max(run.box[a + 3], at[3 * v + a]); }
        }
        for (const [c, run] of runs) {
          run.vertices.reverse();
          const b = run.box;
          run.radius = Math.sqrt((b[3] - b[0]) ** 2 + (b[4] - b[1]) ** 2 + (b[5] - b[2]) ** 2) * this.mm / 2;
          const held = this.cells.get(c) ?? [];
          held.push(run); held.sort((a, b) => a.wall.key < b.wall.key ? -1 : 1);
          this.cells.set(c, held); wall.cells.push(c);
        }
      }
      // The vertices that are the same in both keep what they face; only round the others anything can face otherwise.
      if (old) {
        const to = new Int32Array(old.mate.length).fill(-1), named = new Places(old), ask: number[] = [];
        if (wall) for (let v = 0; v < wall.mate.length; v++) {
          const was = named.find(wall, v);
          if (was < 0) { change(wall.at, v); ask.push(v); continue; }
          if (to[was] < 0) to[was] = v;
          wall.mate[v] = old.mate[was]; wall.of[v] = old.of[was]; wall.far[v] = old.far[was];
        }
        // A second vertex of the same place stands for the first.
        for (let v = 0; v < to.length; v++) if (to[v] < 0) {
          const first = to[named.find(old, v)];
          if (first >= 0) to[v] = first; else change(old.at, v);
        }
        renumbered.set(old, {wall, to});
        if (wall) search.set(wall, ask);
      } else if (wall) {
        for (let v = 0; v < wall.mate.length; v++) change(wall.at, v);
        search.set(wall, Array.from(wall.mate, (_, v) => v));
      }
      if (box.lo[0] <= box.hi[0]) changed.push({...box, parts: [...boxes.values()]});
    }
    // Runs do not change while resolving this delta. Discard the neighbourhoods
    // at its end, including those visited only by the last ray of a retired piece.
    const neighbours = new Map<number, Run[]>();
    const apart = (p: number, lo: number, hi: number) => p < lo ? lo - p : p > hi ? p - hi : 0, reach = REACH_MM / this.mm;
    for (const wall of this.walls.values()) {
      const near = changed.filter(b => b.lo.every((x, a) => x - reach <= wall.hi[a] && b.hi[a] + reach >= wall.lo[a]));
      const refers = [...renumbered.values()].some(r => r.wall === wall);
      if (!near.length && !refers && ![...renumbered.keys()].some(old => wall.lo.every((x, a) => x - reach <= old.hi[a] && wall.hi[a] + reach >= old.lo[a]))) continue;
      const ask = new Set(search.get(wall));
      for (let v = 0; v < wall.mate.length; v++) {
        if (ask.has(v)) continue;
        const moved = wall.of[v] && renumbered.get(wall.of[v]!);
        if (moved) {
          touched.add(wall);
          const w = moved.wall ? moved.to[wall.mate[v]] : -1;
          if (w < 0) { ask.add(v); continue; }
          wall.mate[v] = w; wall.of[v] = moved.wall;
        }
        const d2 = (wall.far[v] / this.mm) ** 2 * (1 + 1e-6);
        const within = (b: Box) => {
          const x = apart(wall.at[3 * v], b.lo[0], b.hi[0]), y = apart(wall.at[3 * v + 1], b.lo[1], b.hi[1]), z = apart(wall.at[3 * v + 2], b.lo[2], b.hi[2]);
          return x * x + y * y + z * z <= d2;
        };
        for (const b of near) if (within(b) && b.parts.some(within)) { ask.add(v); break; }
      }
      if (ask.size) this.search(wall, ask, touched, neighbours);
    }
    for (const wall of fresh) touched.add(wall);
    const out = new Map<string, Facing>();
    for (const wall of touched) {
      const keys: string[] = [], at = new Map<Wall, number>(), piece = new Uint16Array(wall.mate.length);
      for (let v = 0; v < piece.length; v++) {
        const of = wall.of[v];
        if (!of) continue;
        if (!at.has(of)) { at.set(of, keys.length); keys.push(of.key); }
        piece[v] = at.get(of)!;
      }
      out.set(wall.key, {vertex: wall.mate.slice(), piece, keys});
    }
    return out;
  }
  /** Outward along the normal of each vertex, a cell at a time, until nothing nearer can follow. */
  private search(wall: Wall, vertices: Iterable<number>, touched: Set<Wall>, neighbours: Map<number, Run[]>) {
    const {at, to} = wall, mm = this.mm, scale = mm / CELL_MM;
    const apart = (p: number, lo: number, hi: number) => p < lo ? lo - p : p > hi ? p - hi : 0;
    let last: Wall | null = null, lastV = -1;
    for (const v of vertices) {
      const length = Math.hypot(to[3 * v], to[3 * v + 1], to[3 * v + 2]);
      let best = REACH_MM, mate = -1, of: Wall | null = null;
      if (length > 0) {
        const px = at[3 * v], py = at[3 * v + 1], pz = at[3 * v + 2], nx = to[3 * v] / length, ny = to[3 * v + 1] / length, nz = to[3 * v + 2] / length;
        let bound = REACH_MM, a0 = -9e9, b0 = 0, c0 = 0;
        // What the vertex before faces is mostly near what this one faces, and nothing farther than it needs looking at.
        if (last) {
          const x = (last.at[3 * lastV] - px) * mm, y = (last.at[3 * lastV + 1] - py) * mm, z = (last.at[3 * lastV + 2] - pz) * mm;
          const d = Math.hypot(x, y, z), tx = last.to[3 * lastV], ty = last.to[3 * lastV + 1], tz = last.to[3 * lastV + 2];
          if (d > 0 && d < bound && !(x * nx + y * ny + z * nz < .7 * d) && !(tx * nx + ty * ny + tz * nz > last.reverse[lastV])) bound = d;
        }
        let limit = bound * bound * (1 + 1e-9);
        for (let step = 0; step * CELL_MM - CELL_MM < best; step++) {
          const s = step * CELL_MM / mm, a = Math.floor((px + s * nx) * scale), b = Math.floor((py + s * ny) * scale), c = Math.floor((pz + s * nz) * scale);
          const key = ((a + 1024) * 65536 + b + 1024) * 65536 + c + 1024;
          let runs = this.reference ? undefined : neighbours.get(key);
          if (!runs) {
            if (neighbours.size >= 2048) neighbours.clear();
            runs = [];
            if (!this.reference) neighbours.set(key, runs);
            for (let i = a - 1; i <= a + 1; i++) for (let j = b - 1; j <= b + 1; j++) for (let k = c - 1; k <= c + 1; k++) {
              const held = this.cells.get(((i + 1024) * 65536 + j + 1024) * 65536 + k + 1024);
              if (held) for (const run of held) runs.push(run);
            }
          }
          for (const run of runs) {
            const {i, j, k} = run;
            if (i <= a0 + 1 && i >= a0 - 1 && j <= b0 + 1 && j >= b0 - 1 && k <= c0 + 1 && k >= c0 - 1) continue;
            // The smallest possible dot product over the component bounds
            // cannot beat any vertex's threshold. Preserve candidate order.
            const f = run.facing;
            if (!this.reference && f[nx < 0 ? 3 : 0] * nx + f[ny < 0 ? 4 : 1] * ny + f[nz < 0 ? 5 : 2] * nz > f[6]) continue;
            const {wall: other, vertices: list, box, radius} = run;
            const x0 = box[0], y0 = box[1], z0 = box[2], x1 = box[3], y1 = box[4], z1 = box[5];
            // A bucket wholly farther than the nearest so far, or wholly beside the way out, is passed over.
            const ex = apart(px, x0, x1) * mm, ey = apart(py, y0, y1) * mm, ez = apart(pz, z0, z1) * mm;
            if (ex * ex + ey * ey + ez * ez > limit) continue;
            const cx = ((x0 + x1) / 2 - px) * mm, cy = ((y0 + y1) / 2 - py) * mm, cz = ((z0 + z1) / 2 - pz) * mm;
            if (cx * nx + cy * ny + cz * nz - .7 * Math.sqrt(cx * cx + cy * cy + cz * cz) + 1.7 * radius < -1e-9) continue;
            const p = other.at, n = other.to;
            for (let q = 0; q < list.length; q++) {
              const w = list[q], x = (p[3 * w] - px) * mm, y = (p[3 * w + 1] - py) * mm, z = (p[3 * w + 2] - pz) * mm;
              const along = x * nx + y * ny + z * nz, d2 = x * x + y * y + z * z;
              if (!(along > 0) || d2 > limit || along * along < .49 * d2 * (1 - 1e-9)) continue;
              const reverse = n[3 * w] * nx + n[3 * w + 1] * ny + n[3 * w + 2] * nz;
              if (!this.reference && reverse > other.reverse[w]) continue;
              const d = Math.hypot(x, y, z);
              if (!(d > 0 && d < best) || along < .7 * d) continue;
              if (this.reference && reverse > -.3 * Math.hypot(n[3 * w], n[3 * w + 1], n[3 * w + 2])) continue;
              best = d; mate = w; of = other; limit = d * d * (1 + 1e-9);
            }
          }
          a0 = a; b0 = b; c0 = c;
        }
      }
      if (of) { last = of; lastV = mate; }
      if (wall.mate[v] !== mate || wall.of[v] !== of) touched.add(wall);
      wall.mate[v] = mate; wall.of[v] = of; wall.far[v] = best;
    }
  }
}

/** Per vertex the facing vertex of the opposite wall (-1: none within reach), the wall in one piece. */
export function facingVertices(positions: ArrayLike<number>, normals: ArrayLike<number>, mm = 1): Int32Array {
  return new FacingWalls(mm).set(new Map([['', {positions, normals}]])).get('')?.vertex ?? new Int32Array(0);
}

/** Write the present distances (mm) into `gap`; a vertex facing nothing stands wide open. `pieces`: the positions of the pieces a facing names. */
export function gapsOf(positions: ArrayLike<number>, facing: Int32Array | Facing, gap: Float32Array, mm = 1, pieces?: (ArrayLike<number> | undefined)[]): Float32Array {
  const vertex = 'vertex' in facing ? facing.vertex : facing, piece = 'vertex' in facing ? facing.piece : undefined;
  for (let v = 0; v < vertex.length; v++) {
    const w = vertex[v], at = piece && pieces ? pieces[piece[v]] : positions;
    gap[v] = w < 0 || !at ? 100 : mm * Math.sqrt((at[3 * w] - positions[3 * v]) ** 2 + (at[3 * w + 1] - positions[3 * v + 1]) ** 2 +
      (at[3 * w + 2] - positions[3 * v + 2]) ** 2);
  }
  return gap;
}
