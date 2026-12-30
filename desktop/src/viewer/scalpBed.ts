/** What a scalp flap shows when it is turned back: its underside, and the pericranium that stays on the bone.
 *
 * The scalp comes off along the loose areolar tissue, a plane inside the material where nothing is removed, so the band of removed samples
 * (`nativeHeadBand.ts`) has no surface there. Both sheets are the skull's own outer sheet carried out to the border between the
 * scalp the world solves and what stays (the pericranium's cells, or the bone where a head has none). The underside follows the solved pieces
 * (`softField.ts`), the bed stays. Their shape is worked out once for the whole head, before the first cut; what grows with the solved tissue,
 * and is taken off the bed with the membrane, is only the list of triangles that are drawn. A blade takes less than a cell: where it has
 * gone through the membrane the bed ends at the edge of the cut (`CutSamples`), and the bone lies open between the edges. */
import * as THREE from 'three';
import {decodeBase64, labelBoundaryRow, nativeBandEdits, type MaterialBoundaryRow, type MaterialBoundaryView} from './materialBoundarySurface.ts';
import {REST_NORMAL, REST_POSITION} from './nativeWorld.ts';
import {poseSoftGeometry, replaceSoftTriangles, type SoftField} from './softField.ts';

const SPAN = 2, PLACES = 2 ** 30;
const REACH_MM = 6, STEP_MM = .125;      // how far out from the bone the border is looked for
const APART_MM = .06;                    // between the two sheets, so that neither shows through the other
const MARGIN = 3;                        // elements around the solved tissue that are shown at once
const PARTS = 4, BELOW_MM = .3;          // a cut triangle is drawn in PARTS x PARTS; the membrane is looked for this far below its surface
const RETAINED = 32;                     // half a sub-sample, in steps of the recorded front (0.5 mm is 127)

/** How far each sub-sample lies from what has been cut away (below 0: gone), by cell, from the rows of the band that the walls are drawn from. */
export class CutSamples {
  private readonly cells = new Map<number, Int8Array>();
  private digest: string | undefined;
  /** Follow the band: the cells whose samples changed, or null when all have to be looked at again. */
  update(field: MaterialBoundaryView | null | undefined, mine: (label: number) => boolean): number[] | null {
    if (field?.bandDigest === this.digest) return [];
    const edit = field && nativeBandEdits.get(field), follows = !!edit && edit.base === this.digest, changed: number[] = [];
    this.digest = field?.bandDigest;
    if (!follows) this.cells.clear();
    for (const cell of follows ? edit.drop : []) if (this.cells.delete(cell)) changed.push(cell);
    for (const row of follows ? edit.set : field?.rows ?? []) if (this.take(row, mine)) changed.push(row[0]);
    return follows ? changed : null;
  }
  private take(row: MaterialBoundaryRow, mine: (label: number) => boolean) {
    if (row[0] < 0 || labelBoundaryRow(row) || !mine(row[1])) return false;
    const front = row[4], mask = row[2];
    if (front) this.cells.set(row[0], decodeBase64(front));
    else if (Array.isArray(mask)) this.cells.set(row[0], Int8Array.from({length: 64}, (_, s) => mask[s >>> 5] & 1 << (s & 31) ? RETAINED : -RETAINED));
    else return this.cells.delete(row[0]);
    return true;
  }
  get empty() { return !this.cells.size; }
  /** Between the eight samples round a place (cells), of the tissue `of` names; a cell that is `absent` need not have a row. */
  at(x: number, y: number, z: number, shape: readonly number[], of: (cell: number) => boolean, absent: (cell: number) => boolean) {
    const gx = 4 * x + 1.5, gy = 4 * y + 1.5, gz = 4 * z + 1.5, i = Math.floor(gx), j = Math.floor(gy), k = Math.floor(gz);
    let sum = 0, weight = 0;
    for (let c = 0; c < 8; c++) {
      const a = i + (c >> 2), b = j + (c >> 1 & 1), d = k + (c & 1);
      const w = (1 - Math.abs(gx - a)) * (1 - Math.abs(gy - b)) * (1 - Math.abs(gz - d)), cell = ((a >> 2) * shape[1] + (b >> 2)) * shape[2] + (d >> 2);
      if (w <= 0 || !of(cell)) continue;
      sum += w * (this.cells.get(cell)?.[(a & 3) * 16 + (b & 3) * 4 + (d & 3)] ?? (absent(cell) ? -RETAINED : RETAINED)); weight += w;
    }
    return weight ? sum / weight : RETAINED;
  }
}

export interface ScalpBedSource {
  /** The skull's outer sheet, its normals pointing out of the head (cells). */
  skull: THREE.BufferGeometry;
  /** True for a cell of the scalp that the world solves; true for one of what stays under it. */
  scalp: (cell: number) => boolean;
  bed: (cell: number) => boolean;
  /** Cells whose material is gone. */
  absent: (cell: number) => boolean;
  shape: readonly number[];
  mm: number;
  /** Changes when `absent` does. */
  key: unknown;
  /** What a blade took of cells that are still there, and the cells where that changed (null: look at all). */
  cut?: {samples: CutSamples; changed: readonly number[] | null};
  /** Changes when any other rule above does. */
  rules?: unknown;
}

const cellAt = (shape: readonly number[], x: number, y: number, z: number) => {
  const i = Math.round(x), j = Math.round(y), k = Math.round(z);
  return i < 0 || j < 0 || k < 0 || i >= shape[0] || j >= shape[1] || k >= shape[2] ? -1 : (i * shape[1] + j) * shape[2] + k;
};

/** Out from each skull vertex to the last cell of the bed below the scalp (cells along the normal; NaN where no scalp lies over it). */
export function borderHeights(R: ArrayLike<number>, N: ArrayLike<number>, {scalp, bed, shape, mm}: ScalpBedSource) {
  const out = new Float32Array(R.length / 3).fill(NaN), step = STEP_MM / mm;
  for (let v = 0; v < out.length; v++) {
    let last = 0, before = -1, on = false;
    for (let t = 0; t <= REACH_MM / mm; t += step) {
      const cell = cellAt(shape, R[3 * v] + t * N[3 * v], R[3 * v + 1] + t * N[3 * v + 1], R[3 * v + 2] + t * N[3 * v + 2]);
      if (cell < 0) break;
      if (cell !== before) {
        before = cell; on = bed(cell);
        if (!on && scalp(cell)) { out[v] = last ? last + step / 2 : t; break; }
      }
      if (on) last = t;
    }
  }
  return out;
}

const triangles = (geometry: THREE.BufferGeometry, list: number[]) => replaceSoftTriangles(geometry, new THREE.BufferAttribute(Uint32Array.from(list), 1));

/** The triangles of a sheet that a cut goes through, with what is left of each: drawn apart from it. */
class CutEdge {
  readonly mesh: THREE.Mesh;
  /** 1 for a triangle drawn here and not with its sheet. */
  cutFace = new Uint8Array(0);
  /** Place, normal and tone of the corners of the parts, by triangle. */
  readonly parts = new Map<number, number[]>();
  /** The piece each part goes with, once it has been asked for. */
  private readonly pieces = new Map<number, Int32Array>();
  private readonly turned: boolean;
  /** `turned`: the sheet's faces look the other way than the skull's. */
  constructor(name: string, material: THREE.Material, turned = false) { this.turned = turned; this.mesh = new THREE.Mesh(new THREE.BufferGeometry(), material); this.mesh.name = name; }
  reset(faces: number) { this.cutFace = new Uint8Array(faces); this.clear(); }
  clear() { this.cutFace.fill(0); this.parts.clear(); this.pieces.clear(); }
  /** Look again at the triangles `near`; says whether one has become cut, or whole. */
  split(near: Iterable<number>, faces: Uint32Array, sheet: THREE.BufferGeometry, source: ScalpBedSource) {
    let turned = false, redraw = false;
    for (const t of near) {
      const left = this.leftOf(this.turned ? [faces[t], faces[t + 2], faces[t + 1]] : [faces[t], faces[t + 1], faces[t + 2]], sheet, source), was = this.cutFace[t / 3];
      this.cutFace[t / 3] = left ? 1 : 0;
      this.pieces.delete(t);
      if (!left !== !was) turned = true;
      if (left) { this.parts.set(t, left); redraw = true; } else if (this.parts.delete(t)) redraw = true;
    }
    if (redraw) this.draw();
    return turned;
  }
  /** What the cut has left of a triangle, or undefined where it is whole. */
  private leftOf(corners: number[], g: THREE.BufferGeometry, {cut, bed, scalp, absent, shape, mm}: ScalpBedSource) {
    const arrays = [(g.getAttribute(REST_POSITION) ?? g.getAttribute('position')).array, (g.getAttribute(REST_NORMAL) ?? g.getAttribute('normal')).array, g.getAttribute('color').array];
    const down = BELOW_MM / mm, tissue = (cell: number) => bed(cell) || scalp(cell), points: {at: number[]; f: number}[] = [];
    let least = Infinity;
    for (let i = 0; i <= PARTS; i++) for (let j = 0; j <= PARTS - i; j++) {
      const w = [1 - (i + j) / PARTS, i / PARTS, j / PARTS], at: number[] = [];
      for (const a of arrays) for (let r = 0; r < 3; r++) at.push(w[0] * a[3 * corners[0] + r] + w[1] * a[3 * corners[1] + r] + w[2] * a[3 * corners[2] + r]);
      const f = cut!.samples.at(at[0] - down * at[3], at[1] - down * at[4], at[2] - down * at[5], shape, tissue, absent);
      points.push({at, f}); least = Math.min(least, f);
    }
    if (least > 0) return;
    const place = (i: number, j: number) => i * (PARTS + 1) - i * (i - 1) / 2 + j, out: number[] = [];
    const part = (...three: number[]) => {
      const kept: number[][] = [];
      for (let k = 0; k < 3; k++) {
        const p = points[three[k]], q = points[three[(k + 1) % 3]];
        if (p.f > 0) kept.push(p.at);
        if (p.f > 0 !== q.f > 0) { const s = p.f / (p.f - q.f); kept.push(p.at.map((v, r) => v + s * (q.at[r] - v))); }
      }
      for (let k = 2; k < kept.length; k++) out.push(...kept[0], ...kept[k - 1], ...kept[k]);
    };
    for (let i = 0; i < PARTS; i++) for (let j = 0; j < PARTS - i; j++) {
      part(place(i, j), place(i + 1, j), place(i, j + 1));
      if (i + j < PARTS - 1) part(place(i + 1, j), place(i + 1, j + 1), place(i, j + 1));
    }
    return out;
  }
  private draw() {
    const g = this.mesh.geometry;
    let count = 0;
    for (const p of this.parts.values()) count += p.length / 9;
    if ((g.getAttribute('position')?.count ?? 0) < count) {
      g.dispose();
      for (const name of ['position', 'normal', 'color']) g.setAttribute(name, new THREE.BufferAttribute(new Float32Array(3 * Math.ceil(1.5 * count)), 3).setUsage(THREE.DynamicDrawUsage));
    }
    g.setDrawRange(0, count);
    g.boundingSphere = null;   // a previous probe may have bounded the old cut
    if (!count) return;
    let v = 0;
    const [p, n, c] = ['position', 'normal', 'color'].map(name => g.getAttribute(name) as THREE.BufferAttribute);
    for (const part of this.parts.values()) for (let i = 0; i < part.length; i += 9, v += 3) {
      for (let r = 0; r < 3; r++) { p.array[v + r] = part[i + r]; n.array[v + r] = part[i + 3 + r]; c.array[v + r] = part[i + 6 + r]; }
    }
    for (const a of [p, n, c]) { a.clearUpdateRanges(); a.addUpdateRange(0, v); a.needsUpdate = true; }
  }
  /** The pieces of these triangles may be others than before. */
  forget(near: Iterable<number>) { for (const t of near) this.pieces.delete(t); }
  /** Each part goes whole with the piece its middle is bound to: a corner of it can lie on the edge, between two lips. */
  pose(field: SoftField, region: number) {
    if (!this.parts.size) return;
    const g = this.mesh.geometry, position = g.getAttribute('position') as THREE.BufferAttribute, normal = g.getAttribute('normal') as THREE.BufferAttribute;
    const x = [0, 0, 0], n = [0, 0, 0], at = [0, 0, 0], turned = [0, 0, 0];
    let v = 0;
    for (const [t, part] of this.parts) {
      let pieces = this.pieces.get(t);
      if (!pieces) {
        this.pieces.set(t, pieces = new Int32Array(part.length / 27));
        for (let q = 0; q < pieces.length; q++) {
          const mid = [0, 0, 0, 0, 0, 0];
          for (let k = 0; k < 3; k++) for (let r = 0; r < 6; r++) mid[r] += part[27 * q + 9 * k + r] / 3;
          pieces[q] = field.bind(region, mid[0] - field.inside * mid[3], mid[1] - field.inside * mid[4], mid[2] - field.inside * mid[5]);
        }
      }
      for (let i = 0; i < part.length; i += 9, v += 3) {
        for (let r = 0; r < 3; r++) { x[r] = part[i + r]; n[r] = part[i + 3 + r]; }
        const piece = pieces[Math.floor(i / 27)], moved = piece >= 0 && field.pose(piece, x, n, 0, at, turned);
        for (let r = 0; r < 3; r++) { position.array[v + r] = moved ? at[r] : x[r]; normal.array[v + r] = moved ? turned[r] : n[r]; }
      }
    }
    for (const a of [position, normal]) { a.clearUpdateRanges(); a.addUpdateRange(0, v); a.needsUpdate = true; }
    g.boundingSphere = null;   // the next probe must follow the lifted edge
  }
}

export class ScalpBed {
  readonly under = new THREE.Mesh(new THREE.BufferGeometry(), new THREE.MeshStandardMaterial({color: '#d9a795', roughness: .42, vertexColors: true, side: THREE.DoubleSide}));
  readonly bed = new THREE.Mesh(new THREE.BufferGeometry(), new THREE.MeshStandardMaterial({color: '#cf9180', roughness: .34, vertexColors: true}));
  private skull?: THREE.BufferGeometry;
  private rules: unknown;
  private region = -1;
  /** Vertices by the element their place on the bone is in. */
  private home = new Map<number, number[]>();
  /** Triangles of the skull that scalp lies over, and how high its border is at each vertex. */
  private faces = new Uint32Array(0);
  private heights = new Float32Array(0);
  /** Vertices near solved tissue, and those whose membrane is gone. */
  private shown = new Uint8Array(0);
  private lost = new Uint8Array(0);
  /** Triangles by the element of their first corner on the bone, and by that of the same corner on the bed, where a cut reaches them. */
  private facesOf = new Map<number, number[]>();
  private facesAt = new Map<number, number[]>();
  private made = new Set<number>();
  private seen = new Set<number>();
  private key: unknown;
  private version = -1;

  /** The rest of the triangles along a cut, up to its edge: of the bed, which stays, and of the underside, each part of which goes with its own lip. */
  private readonly edge = new CutEdge('source-scalp-bed-edge', this.bed.material);
  private readonly underEdge = new CutEdge('source-scalp-underside-edge', this.under.material, true);

  constructor() {
    this.under.name = 'source-scalp-underside';
    this.bed.name = 'source-scalp-bed';
    for (const mesh of this.meshes) { mesh.castShadow = false; mesh.receiveShadow = true; mesh.visible = false; mesh.frustumCulled = false; }
  }
  get meshes() { return [this.under, this.bed, this.edge.mesh, this.underEdge.mesh]; }
  /** Bring both sheets to what the world has; `mm` is the length of a cell. */
  update(source: ScalpBedSource, field: SoftField, region: number) {
    this.prepare(source, field, region);
    const added: number[] = [];
    if (this.version !== field.version) {
      const changed = this.version < 0 ? null : field.changedSince(this.version);
      this.version = field.version;
      if (!changed) this.underEdge.forget([...this.underEdge.parts.keys()]);
      else if (this.underEdge.parts.size) for (const place of changed) this.around(place, null);
      for (const place of changed ?? field.places()) if (!this.seen.has(place) && this.home.has(place) && field.holds(place)) { this.seen.add(place); this.around(place, added); }
    }
    const gone = this.key !== source.key;
    this.key = source.key;
    if (gone || added.length) for (const place of gone ? this.made : added) for (const v of this.home.get(place)!) this.lost[v] = this.bare(v, source) ? 1 : 0;
    const split = this.split(source, added);
    if (gone || added.length || split.bed) this.show();
    if (added.length || split.under) this.showUnder();
    if (this.under.geometry.index?.count) this.pose(field, region);
  }
  /** Work the two sheets out for the whole head: nothing is shown yet. Once for a skull and its tissue. */
  prepare(source: ScalpBedSource, field: SoftField, region: number) {
    if (this.skull === source.skull && this.region === region && this.rules === source.rules) return;
    this.drop();
    this.skull = source.skull; this.region = region; this.rules = source.rules;
    this.build(source);
    this.pose(field, region);
  }
  /** Show nothing; what was worked out stays. */
  clear() {
    if (this.version < 0 && !this.made.size && !this.under.visible) return;
    this.made.clear(); this.seen.clear();
    this.shown.fill(0); this.lost.fill(0);
    this.version = -1;
    this.key = undefined;
    this.edge.clear(); this.underEdge.clear();
    for (const mesh of this.meshes) { if (mesh.geometry.index?.count) triangles(mesh.geometry, []); mesh.visible = false; }
  }
  dispose() { this.drop(); this.under.material.dispose(); this.bed.material.dispose(); }

  private drop() {
    this.clear();
    this.skull = undefined;
    for (const mesh of this.meshes) { mesh.geometry.dispose(); mesh.geometry = new THREE.BufferGeometry(); }
  }
  private pose(field: SoftField, region: number) {
    poseSoftGeometry(this.under.geometry, field, region, array => new THREE.BufferAttribute(array, 3), {parts: true});
    this.underEdge.pose(field, region);
  }
  /** Show what lies round an element of the solved tissue; with null only bind it anew. */
  private around(place: number, added: number[] | null) {
    const at = place % PLACES, x = at & 1023, y = (at >>> 10) & 1023, z = at >>> 20;
    for (let i = Math.max(0, x - MARGIN); i <= x + MARGIN; i++) for (let j = Math.max(0, y - MARGIN); j <= y + MARGIN; j++)
      for (let k = Math.max(0, z - MARGIN); k <= z + MARGIN; k++) {
        const near = this.region * PLACES + i + 1024 * j + 1048576 * k;
        if (!added) { this.underEdge.forget(this.facesOf.get(near) ?? []); continue; }
        const list = this.made.has(near) ? undefined : this.home.get(near);
        if (!list) continue;
        this.made.add(near); added.push(near);
        for (const v of list) this.shown[v] = 1;
      }
  }
  /** The membrane is gone at a vertex. */
  private bare(v: number, {skull, absent, bed: stays, shape}: ScalpBedSource) {
    const [R, N] = this.rest(skull);
    for (const down of [.2, .5, .9]) {
      const h = Math.max(0, this.heights[v] - down), cell = cellAt(shape, R[3 * v] + h * N[3 * v], R[3 * v + 1] + h * N[3 * v + 1], R[3 * v + 2] + h * N[3 * v + 2]);
      if (cell >= 0 && stays(cell) && !absent(cell)) return false;
    }
    return true;
  }
  private rest(skull: THREE.BufferGeometry) {
    return [(skull.getAttribute(REST_POSITION) ?? skull.getAttribute('position')).array, (skull.getAttribute(REST_NORMAL) ?? skull.getAttribute('normal')).array];
  }
  private showUnder() {
    const {faces, shown} = this, under: number[] = [];
    for (let t = 0; t < faces.length; t += 3) {
      const a = faces[t], b = faces[t + 1], c = faces[t + 2];
      if (shown[a] && shown[b] && shown[c] && !this.underEdge.cutFace[t / 3]) under.push(a, c, b);    // the underside faces the skull
    }
    triangles(this.under.geometry, under);
  }
  private show() {
    const {faces, shown, lost} = this, bed: number[] = [];
    for (let t = 0; t < faces.length; t += 3) {
      const a = faces[t], b = faces[t + 1], c = faces[t + 2];
      if (!(shown[a] && shown[b] && shown[c])) continue;
      if (lost[a] + lost[b] + lost[c] < 2 && !this.edge.cutFace[t / 3]) bed.push(a, b, c);
    }
    triangles(this.bed.geometry, bed);
  }
  private element(x: number, y: number, z: number) {
    const [i, j, k] = [x, y, z].map(v => Math.max(0, Math.floor((v + .5) / SPAN)));
    return this.region * PLACES + i + 1024 * j + 1048576 * k;
  }
  /** The triangles a cut goes through, cut along its edge. `added`: elements shown for the first time. Says whether a triangle of
   * the bed, or of the underside, has become one of these, or whole again. */
  private split(source: ScalpBedSource, added: readonly number[]) {
    const {cut, shape} = source;
    if (!cut || cut.samples.empty && !this.edge.parts.size && !this.underEdge.parts.size) return {bed: false, under: false};
    const places = new Set<number>(), near = new Set<number>();
    for (const place of cut.changed ? added : this.made) for (const t of this.facesOf.get(place) ?? []) near.add(t);
    for (const cell of cut.changed ?? []) {
      const at = [Math.floor(cell / (shape[1] * shape[2])), Math.floor(cell / shape[2]) % shape[1], cell % shape[2]];
      for (let c = 0; c < 27; c++) places.add(this.element(at[0] + c % 3 * 2 - 2, at[1] + Math.floor(c / 3) % 3 * 2 - 2, at[2] + Math.floor(c / 9) * 2 - 2));
    }
    for (const place of places) for (const t of this.facesAt.get(place) ?? []) if (this.shown[this.faces[t]] && this.shown[this.faces[t + 1]] && this.shown[this.faces[t + 2]]) near.add(t);
    const bed = this.edge.split(near, this.faces, this.bed.geometry, source), under = this.underEdge.split(near, this.faces, this.under.geometry, source);
    this.edge.mesh.visible = this.bed.visible && this.edge.parts.size > 0;
    this.underEdge.mesh.visible = this.under.visible && this.underEdge.parts.size > 0;
    return {bed, under};
  }
  private build(source: ScalpBedSource) {
    const {skull, mm} = source, triangles = this.sourceTriangles(skull), [R, N] = this.rest(skull), count = R.length / 3;
    this.home = new Map();
    for (let v = 0; v < count; v++) {
      const x = Math.floor((R[3 * v] + .5) / SPAN), y = Math.floor((R[3 * v + 1] + .5) / SPAN), z = Math.floor((R[3 * v + 2] + .5) / SPAN);
      if (x < 0 || y < 0 || z < 0) continue;
      const place = this.region * PLACES + x + 1024 * y + 1048576 * z, list = this.home.get(place);
      if (list) list.push(v); else this.home.set(place, [v]);
    }
    const placeOf = new Float64Array(count).fill(-1);
    let heights = borderHeights(R, N, source);
    const kept: number[] = [];
    for (let t = 0; t < triangles.length; t += 3)
      if (heights[triangles[t]] + heights[triangles[t + 1]] + heights[triangles[t + 2]] >= 0) kept.push(triangles[t], triangles[t + 1], triangles[t + 2]);
    const faces = this.faces = Uint32Array.from(kept);
    this.edge.reset(faces.length / 3); this.underEdge.reset(faces.length / 3); this.facesOf = new Map(); this.facesAt = new Map();
    for (const [place, list] of this.home) for (const v of list) placeOf[v] = place;
    for (let t = 0; t < faces.length; t += 3) {
      const list = this.facesOf.get(placeOf[faces[t]]);
      if (list) list.push(t); else this.facesOf.set(placeOf[faces[t]], [t]);
    }
    // The border is known to a cell; the sheet between two smooth ones is smooth.
    for (let pass = 0; pass < 12; pass++) {
      const sum = new Float64Array(count), n = new Uint16Array(count), next = new Float32Array(count);
      for (let t = 0; t < faces.length; t += 3) for (let k = 0; k < 3; k++) {
        const a = faces[t + k], b = faces[t + (k + 1) % 3];
        sum[a] += heights[b]; sum[b] += heights[a]; n[a]++; n[b]++;
      }
      for (let i = 0; i < count; i++) next[i] = n[i] ? .4 * heights[i] + .6 * sum[i] / n[i] : heights[i];
      heights = next;
    }
    this.heights = heights; this.shown = new Uint8Array(count); this.lost = new Uint8Array(count);
    const upper = new Float32Array(3 * count), lower = new Float32Array(3 * count), down = new Float32Array(3 * count), up = new Float32Array(3 * count), tone = new Float32Array(3 * count);
    for (let i = 0; i < count; i++) {
      const h = Number.isNaN(heights[i]) ? 0 : heights[i];
      for (let r = 0; r < 3; r++) {
        upper[3 * i + r] = R[3 * i + r] + (h + APART_MM / mm) * N[3 * i + r];
        lower[3 * i + r] = R[3 * i + r] + h * N[3 * i + r];
        up[3 * i + r] = N[3 * i + r]; down[3 * i + r] = -N[3 * i + r];
      }
      // Fine vessels and thicker places, by the rest place.
      const mottle = Math.sin(1.7 * lower[3 * i] + 2.1 * Math.sin(.9 * lower[3 * i + 1])) * Math.sin(1.3 * lower[3 * i + 2] + 1.6 * Math.sin(1.1 * lower[3 * i]));
      tone[3 * i] = 1 + .04 * mottle; tone[3 * i + 1] = 1 - .07 * mottle; tone[3 * i + 2] = 1 - .08 * mottle;
    }
    const color = new THREE.BufferAttribute(tone, 3), geometry = (positions: Float32Array, normals: Float32Array) => {
      const g = new THREE.BufferGeometry();
      g.setAttribute('position', new THREE.BufferAttribute(positions, 3).setUsage(THREE.DynamicDrawUsage));
      g.setAttribute('normal', new THREE.BufferAttribute(normals, 3).setUsage(THREE.DynamicDrawUsage));
      g.setAttribute('color', color);
      g.setIndex(new THREE.BufferAttribute(new Uint32Array(0), 1));
      return g;
    };
    this.under.geometry.dispose(); this.bed.geometry.dispose();
    for (let t = 0; t < this.faces.length; t += 3) {
      const v = 3 * this.faces[t], place = this.element(lower[v], lower[v + 1], lower[v + 2]), list = this.facesAt.get(place);
      if (list) list.push(t); else this.facesAt.set(place, [t]);
    }
    this.under.geometry = geometry(upper, down);
    this.bed.geometry = geometry(lower, up);
  }
  private sourceTriangles(skull: THREE.BufferGeometry) { return (this.whole.get(skull) ?? this.remember(skull)); }
  /** Openings in the bone replace the sheet's index; the first one seen is whole. */
  private readonly whole = new WeakMap<THREE.BufferGeometry, ArrayLike<number>>();
  private remember(skull: THREE.BufferGeometry) {
    const triangles = Uint32Array.from(skull.index!.array);
    this.whole.set(skull, triangles);
    return triangles;
  }
}
