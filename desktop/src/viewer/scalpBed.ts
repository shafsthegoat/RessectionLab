/** What a scalp flap shows when it is turned back: its underside, and the pericranium that stays on the bone.
 *
 * The scalp comes off along the loose areolar tissue, a plane inside the material where nothing is removed, so the band of removed samples
 * (`nativeHeadBand.ts`) has no surface there. Both sheets are the skull's own outer sheet carried out to the border between the
 * scalp the world solves and what stays (the pericranium's cells, or the bone where a head has none). The underside follows the solved pieces
 * (`softField.ts`), the bed stays. Their shape is worked out once for the whole head, before the first cut; what grows with the solved tissue,
 * and is taken off the bed with the membrane, is only the list of triangles that are drawn. */
import * as THREE from 'three';
import {REST_NORMAL, REST_POSITION} from './nativeWorld.ts';
import {poseSoftGeometry, replaceSoftTriangles, type SoftField} from './softField.ts';

const SPAN = 2, PLACES = 2 ** 30;
const REACH_MM = 6, STEP_MM = .125;      // how far out from the bone the border is looked for
const APART_MM = .06;                    // between the two sheets, so that neither shows through the other
const MARGIN = 3;                        // elements around the solved tissue that are shown at once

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
  private made = new Set<number>();
  private seen = new Set<number>();
  private key: unknown;
  private version = -1;

  constructor() {
    this.under.name = 'source-scalp-underside';
    this.bed.name = 'source-scalp-bed';
    for (const mesh of [this.under, this.bed]) { mesh.castShadow = false; mesh.receiveShadow = true; mesh.visible = false; mesh.frustumCulled = false; }
  }
  /** Bring both sheets to what the world has; `mm` is the length of a cell. */
  update(source: ScalpBedSource, field: SoftField, region: number) {
    this.prepare(source, field, region);
    const added: number[] = [];
    if (this.version !== field.version) {
      const changed = this.version < 0 ? null : field.changedSince(this.version);
      this.version = field.version;
      for (const place of changed ?? field.places()) if (!this.seen.has(place) && this.home.has(place) && field.holds(place)) { this.seen.add(place); this.around(place, added); }
    }
    const gone = this.key !== source.key;
    this.key = source.key;
    if (gone || added.length) {
      for (const place of gone ? this.made : added) for (const v of this.home.get(place)!) this.lost[v] = this.bare(v, source) ? 1 : 0;
      this.show(added.length > 0);
    }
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
    for (const mesh of [this.under, this.bed]) { if (mesh.geometry.index?.count) triangles(mesh.geometry, []); mesh.visible = false; }
  }
  dispose() { this.drop(); this.under.material.dispose(); this.bed.material.dispose(); }

  private drop() {
    this.clear();
    this.skull = undefined;
    for (const mesh of [this.under, this.bed]) { mesh.geometry.dispose(); mesh.geometry = new THREE.BufferGeometry(); }
  }
  private pose(field: SoftField, region: number) {
    poseSoftGeometry(this.under.geometry, field, region, array => new THREE.BufferAttribute(array, 3), {parts: true});
  }
  private around(place: number, added: number[]) {
    const at = place % PLACES, x = at & 1023, y = (at >>> 10) & 1023, z = at >>> 20;
    for (let i = Math.max(0, x - MARGIN); i <= x + MARGIN; i++) for (let j = Math.max(0, y - MARGIN); j <= y + MARGIN; j++)
      for (let k = Math.max(0, z - MARGIN); k <= z + MARGIN; k++) {
        const near = this.region * PLACES + i + 1024 * j + 1048576 * k, list = this.made.has(near) ? undefined : this.home.get(near);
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
  private show(grown: boolean) {
    const {faces, shown, lost} = this, under = grown ? [] as number[] : undefined, bed: number[] = [];
    for (let t = 0; t < faces.length; t += 3) {
      const a = faces[t], b = faces[t + 1], c = faces[t + 2];
      if (!(shown[a] && shown[b] && shown[c])) continue;
      under?.push(a, c, b);    // the underside faces the skull
      if (lost[a] + lost[b] + lost[c] < 2) bed.push(a, b, c);
    }
    if (under) triangles(this.under.geometry, under);
    triangles(this.bed.geometry, bed);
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
    let heights = borderHeights(R, N, source);
    const kept: number[] = [];
    for (let t = 0; t < triangles.length; t += 3)
      if (heights[triangles[t]] + heights[triangles[t + 1]] + heights[triangles[t + 2]] >= 0) kept.push(triangles[t], triangles[t + 1], triangles[t + 2]);
    const faces = this.faces = Uint32Array.from(kept);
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
