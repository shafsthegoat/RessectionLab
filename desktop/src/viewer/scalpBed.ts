/** What a scalp flap shows when it is turned back: its underside, and the pericranium that stays on the bone.
 *
 * The scalp comes off along the loose areolar tissue, a plane inside the material where nothing is removed, so the band of removed samples
 * (`nativeHeadBand.ts`) has no surface there. Both sheets are the skull's own outer sheet carried out to the border between the
 * scalp the world solves and what stays (the pericranium's cells, or the bone where a head has none). The underside follows the solved pieces
 * (`softField.ts`), the bed stays. They are made only around tissue that the world solves, once the scalp is cut. */
import * as THREE from 'three';
import {REST_NORMAL, REST_POSITION} from './nativeWorld.ts';
import {poseSoftGeometry, type SoftField} from './softField.ts';

const SPAN = 2, PLACES = 2 ** 30;
const REACH_MM = 6, STEP_MM = .125;      // how far out from the bone the border is looked for
const APART_MM = .06;                    // between the two sheets, so that neither shows through the other
const MARGIN = 3;                        // elements around the solved tissue that are made at once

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
  /** Changes when any of the rules above does. */
  key: unknown;
}

const cellAt = (shape: readonly number[], x: number, y: number, z: number) => {
  const i = Math.round(x), j = Math.round(y), k = Math.round(z);
  return i < 0 || j < 0 || k < 0 || i >= shape[0] || j >= shape[1] || k >= shape[2] ? -1 : (i * shape[1] + j) * shape[2] + k;
};

/** Out from each skull vertex to the last cell of the bed below the scalp (cells along the normal; NaN where no scalp lies over it). */
export function borderHeights(R: ArrayLike<number>, N: ArrayLike<number>, vertices: readonly number[], {scalp, bed, shape, mm}: ScalpBedSource) {
  const out = new Float32Array(vertices.length).fill(NaN), step = STEP_MM / mm;
  vertices.forEach((v, i) => {
    let last = 0;
    for (let t = 0; t <= REACH_MM / mm; t += step) {
      const cell = cellAt(shape, R[3 * v] + t * N[3 * v], R[3 * v + 1] + t * N[3 * v + 1], R[3 * v + 2] + t * N[3 * v + 2]);
      if (cell < 0) return;
      if (bed(cell)) last = t;
      else if (scalp(cell)) { out[i] = last ? last + step / 2 : t; return; }
    }
  });
  return out;
}

export class ScalpBed {
  readonly under = new THREE.Mesh(new THREE.BufferGeometry(), new THREE.MeshStandardMaterial({color: '#d9a795', roughness: .42, vertexColors: true, side: THREE.DoubleSide}));
  readonly bed = new THREE.Mesh(new THREE.BufferGeometry(), new THREE.MeshStandardMaterial({color: '#cf9180', roughness: .34, vertexColors: true}));
  private skull?: THREE.BufferGeometry;
  private home = new Map<number, number[]>();
  private made = new Set<number>();
  private key: unknown;
  private version = -1;
  private region = -1;

  constructor() {
    this.under.name = 'source-scalp-underside';
    this.bed.name = 'source-scalp-bed';
    for (const mesh of [this.under, this.bed]) { mesh.castShadow = false; mesh.receiveShadow = true; mesh.visible = false; mesh.frustumCulled = false; }
  }
  /** Bring both sheets to what the world has; `mm` is the length of a cell. */
  update(source: ScalpBedSource, field: SoftField, region: number) {
    if (this.skull !== source.skull || this.region !== region) this.index(source.skull, region);
    let wanted = this.key !== source.key;
    if (this.version !== field.version) {
      this.version = field.version;
      for (const place of field.places()) if (this.home.has(place) && !this.made.has(place)) { wanted = true; break; }
      if (wanted) for (const place of field.places()) this.around(place);
    }
    if (wanted) this.build(source);
    this.key = source.key;
    if (this.under.geometry.index?.count) poseSoftGeometry(this.under.geometry, field, region, array => new THREE.BufferAttribute(array, 3), {parts: true});
  }
  clear() {
    this.made.clear();
    this.version = -1;
    this.key = undefined;
    for (const mesh of [this.under, this.bed]) { mesh.geometry.dispose(); mesh.geometry = new THREE.BufferGeometry(); mesh.visible = false; }
  }
  dispose() { this.clear(); this.under.material.dispose(); this.bed.material.dispose(); }

  private index(skull: THREE.BufferGeometry, region: number) {
    this.clear();
    this.skull = skull;
    this.region = region;
    this.home = new Map();
    const R = (skull.getAttribute(REST_POSITION) ?? skull.getAttribute('position')).array;
    for (let v = 0; v < R.length / 3; v++) {
      const x = Math.floor((R[3 * v] + .5) / SPAN), y = Math.floor((R[3 * v + 1] + .5) / SPAN), z = Math.floor((R[3 * v + 2] + .5) / SPAN);
      if (x < 0 || y < 0 || z < 0) continue;
      const place = region * PLACES + x + 1024 * y + 1048576 * z, list = this.home.get(place);
      if (list) list.push(v); else this.home.set(place, [v]);
    }
  }
  private around(place: number) {
    const at = place % PLACES, x = at & 1023, y = (at >>> 10) & 1023, z = at >>> 20;
    if (!this.home.has(place)) return;
    for (let i = Math.max(0, x - MARGIN); i <= x + MARGIN; i++) for (let j = Math.max(0, y - MARGIN); j <= y + MARGIN; j++)
      for (let k = Math.max(0, z - MARGIN); k <= z + MARGIN; k++) {
        const near = this.region * PLACES + i + 1024 * j + 1048576 * k;
        if (this.home.has(near)) this.made.add(near);
      }
  }
  private build(source: ScalpBedSource) {
    const {skull, absent, bed: stays, shape, mm} = source, triangles = this.sourceTriangles(skull);
    const R = (skull.getAttribute(REST_POSITION) ?? skull.getAttribute('position')).array, N = (skull.getAttribute(REST_NORMAL) ?? skull.getAttribute('normal')).array;
    const vertices: number[] = [], place = new Map<number, number>();
    for (const at of this.made) for (const v of this.home.get(at)!) { place.set(v, vertices.length); vertices.push(v); }
    let heights = borderHeights(R, N, vertices, source);
    const faces: number[] = [];
    for (let t = 0; t < triangles.length; t += 3) {
      const a = place.get(triangles[t]), b = place.get(triangles[t + 1]), c = place.get(triangles[t + 2]);
      if (a !== undefined && b !== undefined && c !== undefined && heights[a] + heights[b] + heights[c] >= 0) faces.push(a, b, c);
    }
    // The border is known to a cell; the sheet between two smooth ones is smooth.
    for (let pass = 0; pass < 12; pass++) {
      const sum = new Float64Array(heights.length), n = new Uint16Array(heights.length);
      for (let t = 0; t < faces.length; t += 3) for (let k = 0; k < 3; k++) {
        const a = faces[t + k], b = faces[t + (k + 1) % 3];
        sum[a] += heights[b]; sum[b] += heights[a]; n[a]++; n[b]++;
      }
      heights = heights.map((h, i) => n[i] ? .4 * h + .6 * sum[i] / n[i] : h);
    }
    const count = vertices.length, upper = new Float32Array(3 * count), lower = new Float32Array(3 * count), down = new Float32Array(3 * count), up = new Float32Array(3 * count),
      tone = new Float32Array(3 * count), kept: number[] = [];
    vertices.forEach((v, i) => {
      const h = Number.isNaN(heights[i]) ? 0 : heights[i];
      for (let r = 0; r < 3; r++) {
        upper[3 * i + r] = R[3 * v + r] + (h + APART_MM / mm) * N[3 * v + r];
        lower[3 * i + r] = R[3 * v + r] + h * N[3 * v + r];
        up[3 * i + r] = N[3 * v + r]; down[3 * i + r] = -N[3 * v + r];
      }
      // Fine vessels and thicker places, by the rest place.
      const mottle = Math.sin(1.7 * lower[3 * i] + 2.1 * Math.sin(.9 * lower[3 * i + 1])) * Math.sin(1.3 * lower[3 * i + 2] + 1.6 * Math.sin(1.1 * lower[3 * i]));
      tone[3 * i] = 1 + .04 * mottle; tone[3 * i + 1] = 1 - .07 * mottle; tone[3 * i + 2] = 1 - .08 * mottle;
    });
    const gone = (i: number) => {
      const v = vertices[i];
      for (const down of [.2, .5, .9]) {
        const h = Math.max(0, heights[i] - down), cell = cellAt(shape, R[3 * v] + h * N[3 * v], R[3 * v + 1] + h * N[3 * v + 1], R[3 * v + 2] + h * N[3 * v + 2]);
        if (cell >= 0 && stays(cell) && !absent(cell)) return false;
      }
      return true;
    };
    const lost = Uint8Array.from(vertices, (_, i) => gone(i) ? 1 : 0);
    for (let t = 0; t < faces.length; t += 3) if (lost[faces[t]] + lost[faces[t + 1]] + lost[faces[t + 2]] < 2) kept.push(faces[t], faces[t + 1], faces[t + 2]);
    const geometry = (positions: Float32Array, normals: Float32Array, index: ArrayLike<number>) => {
      const g = new THREE.BufferGeometry();
      g.setAttribute('position', new THREE.BufferAttribute(positions, 3).setUsage(THREE.DynamicDrawUsage));
      g.setAttribute('normal', new THREE.BufferAttribute(normals, 3).setUsage(THREE.DynamicDrawUsage));
      g.setAttribute('color', new THREE.BufferAttribute(tone, 3));
      g.setIndex(new THREE.BufferAttribute(Uint32Array.from(index), 1));
      return g;
    };
    this.under.geometry.dispose(); this.bed.geometry.dispose();
    // The underside faces the skull.
    const flipped = faces.slice();
    for (let t = 0; t < flipped.length; t += 3) [flipped[t + 1], flipped[t + 2]] = [flipped[t + 2], flipped[t + 1]];
    this.under.geometry = geometry(upper, down, flipped);
    this.bed.geometry = geometry(lower, up, kept);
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
