/** GPU buffers of the chunked removal-field wall with LOCAL updates (display only).
 *
 * All chunks share one indexed BufferGeometry. Each chunk owns a slot (a vertex range and an index range);
 * a re-extracted chunk is written into its slot when it fits, else into a new slot at the end, and only the
 * written ranges are uploaded (`addUpdateRange`). A vacated slot keeps degenerate triangles. When the
 * buffers are full they are rebuilt compactly with headroom (a full upload, counted in `stats`). */
import * as THREE from 'three';

/** Per-vertex attributes besides position and normal: name → item size. */
export type ExtraAttributes = Record<string, number>;
export interface ChunkVertices {key: number; positions: Float32Array; normals: Float32Array; indices: Uint32Array; extra: Record<string, Float32Array>}
interface Slot {vertex: number; vertexCapacity: number; vertexCount: number; index: number; indexCapacity: number; indexCount: number; low: THREE.Vector3; high: THREE.Vector3}

const HEADROOM = 1.3;
/** Index capacity with headroom, a whole number of triangles (slots must start on a triangle boundary). */
const triangles = (indices: number) => 3 * Math.ceil(indices * HEADROOM / 3);

export class FieldWallGeometry {
  geometry: THREE.BufferGeometry;
  private slots = new Map<number, Slot>();
  private chunks = new Map<number, ChunkVertices>();
  private vertexEnd = 0;
  private indexEnd = 0;
  readonly extra: ExtraAttributes;
  stats = {fullUploads: 0, partialUploads: 0, bytes: 0, vertices: 0, triangles: 0};
  constructor(extra: ExtraAttributes) {
    this.extra = extra;
    this.geometry = this.allocate(4096, 8192);
  }
  private allocate(vertices: number, indices: number) {
    const geometry = new THREE.BufferGeometry();
    const attribute = (size: number) => new THREE.BufferAttribute(new Float32Array(vertices * size), size).setUsage(THREE.DynamicDrawUsage);
    geometry.setAttribute('position', attribute(3));
    geometry.setAttribute('normal', attribute(3));
    for (const [name, size] of Object.entries(this.extra)) geometry.setAttribute(name, attribute(size));
    geometry.setIndex(new THREE.BufferAttribute(new Uint32Array(indices), 1).setUsage(THREE.DynamicDrawUsage));
    geometry.setDrawRange(0, 0);
    return geometry;
  }
  private attributeNames() { return ['position', 'normal', ...Object.keys(this.extra)]; }

  /** Apply re-extracted and removed chunks. Returns whether the geometry object was replaced (grown). */
  apply(changed: ChunkVertices[], removed: number[]) {
    for (const key of removed) { this.clear(key); this.slots.delete(key); this.chunks.delete(key); }
    for (const chunk of changed) this.chunks.set(chunk.key, chunk);
    const position = this.geometry.getAttribute('position') as THREE.BufferAttribute;
    const index = this.geometry.getIndex()!;
    // Fits without growing?
    let needVertices = this.vertexEnd, needIndices = this.indexEnd;
    for (const chunk of changed) {
      const slot = this.slots.get(chunk.key), v = chunk.positions.length / 3, i = chunk.indices.length;
      if (!slot || slot.vertexCapacity < v || slot.indexCapacity < i) { needVertices += Math.ceil(v * HEADROOM); needIndices += triangles(i); }
    }
    if (needVertices > position.count || needIndices > index.count) {
      this.rebuild();
      return true;
    }
    for (const chunk of changed) {
      const v = chunk.positions.length / 3, i = chunk.indices.length;
      let slot = this.slots.get(chunk.key);
      if (slot && (slot.vertexCapacity < v || slot.indexCapacity < i)) { this.clear(chunk.key); slot = undefined; }
      if (!slot) {
        slot = {vertex: this.vertexEnd, vertexCapacity: Math.ceil(v * HEADROOM), vertexCount: 0, index: this.indexEnd, indexCapacity: triangles(i), indexCount: 0,
          low: new THREE.Vector3(), high: new THREE.Vector3()};
        this.vertexEnd += slot.vertexCapacity; this.indexEnd += slot.indexCapacity;
        this.slots.set(chunk.key, slot);
      }
      this.write(slot, chunk, true);
    }
    this.geometry.setDrawRange(0, this.indexEnd);
    this.bounds();
    this.stats.partialUploads++;
    return false;
  }
  /** Rebuild compactly with headroom (a full upload). */
  private rebuild() {
    let v = 0, i = 0;
    for (const chunk of this.chunks.values()) { v += Math.ceil(chunk.positions.length / 3 * HEADROOM); i += triangles(chunk.indices.length); }
    const old = this.geometry;
    this.geometry = this.allocate(Math.max(4096, Math.ceil(v * 1.5)), 3 * Math.ceil(Math.max(8192, i * 1.5) / 3));
    old.dispose();
    this.slots.clear(); this.vertexEnd = 0; this.indexEnd = 0;
    for (const chunk of this.chunks.values()) {
      const slot: Slot = {vertex: this.vertexEnd, vertexCapacity: Math.ceil(chunk.positions.length / 3 * HEADROOM), vertexCount: 0, index: this.indexEnd,
        indexCapacity: triangles(chunk.indices.length), indexCount: 0, low: new THREE.Vector3(), high: new THREE.Vector3()};
      this.vertexEnd += slot.vertexCapacity; this.indexEnd += slot.indexCapacity;
      this.slots.set(chunk.key, slot);
      this.write(slot, chunk, false);
    }
    for (const name of this.attributeNames()) this.geometry.getAttribute(name).needsUpdate = true;
    this.geometry.getIndex()!.needsUpdate = true;
    let bytes = this.geometry.getIndex()!.array.byteLength;
    for (const name of this.attributeNames()) bytes += (this.geometry.getAttribute(name).array as Float32Array).byteLength;
    this.stats.bytes += bytes; this.stats.fullUploads++;
    this.geometry.setDrawRange(0, this.indexEnd);
    this.bounds();
  }
  private write(slot: Slot, chunk: ChunkVertices, ranged: boolean) {
    const v = chunk.positions.length / 3, i = chunk.indices.length;
    const put = (name: string, size: number, data: Float32Array) => {
      const attribute = this.geometry.getAttribute(name) as THREE.BufferAttribute;
      (attribute.array as Float32Array).set(data, slot.vertex * size);
      if (ranged) { attribute.addUpdateRange(slot.vertex * size, v * size); attribute.needsUpdate = true; this.stats.bytes += 4 * v * size; }
    };
    put('position', 3, chunk.positions); put('normal', 3, chunk.normals);
    for (const [name, size] of Object.entries(this.extra)) put(name, size, chunk.extra[name]);
    const index = this.geometry.getIndex()!, array = index.array as Uint32Array;
    for (let k = 0; k < i; k++) array[slot.index + k] = slot.vertex + chunk.indices[k];
    array.fill(slot.vertex, slot.index + i, slot.index + slot.indexCapacity);
    if (ranged) { index.addUpdateRange(slot.index, slot.indexCapacity); index.needsUpdate = true; this.stats.bytes += 4 * slot.indexCapacity; }
    slot.vertexCount = v; slot.indexCount = i;
    const lo = [Infinity, Infinity, Infinity], hi = [-Infinity, -Infinity, -Infinity], p = chunk.positions;
    for (let k = 0; k < 3 * v; k++) { const a = k % 3; if (p[k] < lo[a]) lo[a] = p[k]; if (p[k] > hi[a]) hi[a] = p[k]; }
    slot.low.fromArray(lo); slot.high.fromArray(hi);
  }
  /** Degenerate the triangles of a slot (its vertices stay until reused). */
  private clear(key: number) {
    const slot = this.slots.get(key);
    if (!slot) return;
    const index = this.geometry.getIndex()!;
    (index.array as Uint32Array).fill(slot.vertex, slot.index, slot.index + slot.indexCapacity);
    index.addUpdateRange(slot.index, slot.indexCapacity); index.needsUpdate = true;
    this.stats.bytes += 4 * slot.indexCapacity;
    slot.indexCount = 0; slot.vertexCount = 0;
    this.slots.delete(key);
  }
  private bounds() {
    const box = new THREE.Box3();
    let vertices = 0, triangles = 0;
    for (const slot of this.slots.values()) if (slot.indexCount) { box.expandByPoint(slot.low); box.expandByPoint(slot.high); vertices += slot.vertexCount; triangles += slot.indexCount / 3; }
    this.geometry.boundingBox = box.isEmpty() ? null : box;
    this.geometry.boundingSphere = box.isEmpty() ? new THREE.Sphere() : box.getBoundingSphere(new THREE.Sphere());
    this.stats.vertices = vertices; this.stats.triangles = triangles;
  }
  /** Rewrite one per-vertex attribute over every live chunk (e.g. depth below a moved cavity mouth). */
  rewrite(name: string, compute: (chunk: ChunkVertices) => Float32Array) {
    const attribute = this.geometry.getAttribute(name) as THREE.BufferAttribute, size = attribute.itemSize;
    for (const [key, chunk] of this.chunks) {
      const slot = this.slots.get(key);
      if (!slot) continue;
      const data = compute(chunk);
      chunk.extra[name] = data;
      (attribute.array as Float32Array).set(data, slot.vertex * size);
    }
    attribute.clearUpdateRanges(); attribute.needsUpdate = true;
    this.stats.bytes += (attribute.array as Float32Array).byteLength;
  }
  /** Replace one attribute of one live chunk in place (a sub-range upload). */
  writeChunk(key: number, name: string, data: Float32Array) {
    const slot = this.slots.get(key), chunk = this.chunks.get(key);
    if (!slot || !chunk) return;
    const attribute = this.geometry.getAttribute(name) as THREE.BufferAttribute, size = attribute.itemSize;
    chunk.extra[name] = data;
    (attribute.array as Float32Array).set(data, slot.vertex * size);
    attribute.addUpdateRange(slot.vertex * size, data.length); attribute.needsUpdate = true;
    this.stats.bytes += 4 * data.length;
  }
  get liveChunks() { return this.chunks; }
}

type ClipBlock = {low: [number, number, number]; size: [number, number, number]; values: Float32Array; half?: Uint16Array};
type ClipRenderer = Pick<THREE.WebGLRenderer, 'copyTextureToTexture' | 'getContext'>;

/** Resident half-float clip field (0.5 + φ/12). Once the texture is sampled, local updates upload only
 * the affected blocks. The box grows with one chunk of margin when the cavity leaves it. */
export class FieldClipVolume {
  values: Float32Array = new Float32Array(0);
  half: Uint16Array = new Uint16Array(0);
  low: [number, number, number] = [0, 0, 0];
  size: [number, number, number] = [0, 0, 0];
  texture: THREE.Data3DTexture | null = null;
  private readonly blocks = new Map<number, ClipBlock>();
  // CPU-only source for copyTextureToTexture. Never bound as a sampled texture.
  private readonly uploadSource = new THREE.Data3DTexture();
  private readonly renderer?: ClipRenderer;
  private uploaded = false;
  readonly n: number;
  readonly margin: number;
  constructor(n: number, margin: number, renderer?: ClipRenderer) {
    this.n = n; this.margin = margin; this.renderer = renderer;
  }
  get field() { return {values: this.values, size: this.size, origin: this.low.map(l => (l + .5) / this.n - .5) as [number, number, number], step: 1 / this.n}; }
  /** Apply chunk blocks; returns true when the box was reallocated (a new texture). */
  apply(changed: Array<ClipBlock & {key: number}>, removed: number[], clamp: number) {
    const cleared: ClipBlock[] = [];
    for (const key of removed) {
      const b = this.blocks.get(key);
      if (!b) continue;
      this.write(b, null, clamp);
      this.blocks.delete(key);
      cleared.push(b);
    }
    // Changed blocks: the texture is updated in sub-ranges below unless the box grows.
    let grow = false;
    for (const c of changed) for (let a = 0; a < 3; a++) if (c.low[a] < this.low[a] || c.low[a] + c.size[a] > this.low[a] + this.size[a]) grow = true;
    for (const c of changed) this.blocks.set(c.key, {low: c.low, size: c.size, values: c.values, half: c.half});
    if (grow || !this.texture) {
      const lo = [Infinity, Infinity, Infinity], hi = [-Infinity, -Infinity, -Infinity];
      for (const b of this.blocks.values()) for (let a = 0; a < 3; a++) { lo[a] = Math.min(lo[a], b.low[a]); hi[a] = Math.max(hi[a], b.low[a] + b.size[a]); }
      if (!this.blocks.size) return false;
      this.low = lo.map(v => v - this.margin) as [number, number, number];
      this.size = hi.map((v, a) => v + this.margin - this.low[a]) as [number, number, number];
      this.values = new Float32Array(this.size[0] * this.size[1] * this.size[2]);
      this.half = new Uint16Array(this.values.length);
      const zero = THREE.DataUtils.toHalfFloat(0);
      if (zero) this.half.fill(zero);
      for (const b of this.blocks.values()) this.write(b, b.values, clamp, b.half);
      this.texture?.dispose();
      const texture = new THREE.Data3DTexture(this.half, this.size[2], this.size[1], this.size[0]);
      texture.format = THREE.RedFormat; texture.type = THREE.HalfFloatType; texture.unpackAlignment = 1;
      texture.minFilter = texture.magFilter = THREE.LinearFilter; texture.needsUpdate = true;
      this.uploaded = false;
      texture.onUpdate = () => { this.uploaded = true; };
      this.texture = texture;
      return true;
    }
    for (const c of changed) this.write(this.blocks.get(c.key)!, c.values, clamp, c.half);
    if (!this.renderer) {
      this.texture.needsUpdate = true;
    } else if (!changed.length && !cleared.length) {
      return false;
    } else if (this.renderer.getContext().isContextLost()) {
      this.uploaded = false;
      this.texture.needsUpdate = true;
    } else if (this.uploaded) {
      // Before allocation Three will upload the latest complete CPU field itself. Once resident,
      // refresh only these exact boxes, including zeros in cells whose chunk disappeared.
      for (const b of cleared) this.uploadBlock(b, new Uint16Array(b.values.length));
      for (const b of changed) this.uploadBlock(b, b.half ?? this.copyHalfBlock(b));
    }
    return false;
  }
  private uploadBlock(b: ClipBlock, data: Uint16Array) {
    const [depth, height, width] = b.size;
    this.uploadSource.image = {data, width, height, depth};
    const offset = new THREE.Vector3(b.low[2] - this.low[2], b.low[1] - this.low[1], b.low[0] - this.low[0]);
    this.renderer!.copyTextureToTexture(this.uploadSource, this.texture!, null, offset);
  }
  private copyHalfBlock(b: ClipBlock) {
    const [dx, dy, dz] = b.size, [, sy, sz] = this.size;
    const x0 = b.low[0] - this.low[0], y0 = b.low[1] - this.low[1], z0 = b.low[2] - this.low[2];
    const data = new Uint16Array(b.values.length);
    for (let x = 0; x < dx; x++) for (let y = 0; y < dy; y++) {
      const src = ((x + x0) * sy + y + y0) * sz + z0;
      data.set(this.half.subarray(src, src + dz), (x * dy + y) * dz);
    }
    return data;
  }
  /** Write a block (`half`: its values already as half floats, from the worker; else converted here). */
  private write(b: {low: [number, number, number]; size: [number, number, number]}, values: Float32Array | null, clamp: number, half?: Uint16Array) {
    const [sx, sy, sz] = this.size, o = [0, 1, 2].map(a => b.low[a] - this.low[a]);
    const zero = THREE.DataUtils.toHalfFloat(0);
    for (let x = 0; x < b.size[0]; x++) for (let y = 0; y < b.size[1]; y++) {
      const dst = ((x + o[0]) * sy + y + o[1]) * sz + o[2], src = (x * b.size[1] + y) * b.size[2];
      if (x + o[0] < 0 || x + o[0] >= sx) continue;
      if (values && half) {
        for (let z = 0; z < b.size[2]; z++) this.values[dst + z] = .5 + values[src + z] / (4 * clamp);
        this.half.set(half.subarray(src, src + b.size[2]), dst);
        continue;
      }
      for (let z = 0; z < b.size[2]; z++) {
        const v = values ? .5 + values[src + z] / (4 * clamp) : 0;
        this.values[dst + z] = v; this.half[dst + z] = values ? THREE.DataUtils.toHalfFloat(Math.max(0, Math.min(1, v))) : zero;
      }
    }
  }
  dispose() { this.texture?.dispose(); this.texture = null; this.uploaded = false; }
}

/** Half-float clip values of a chunk (0.5 + φ / (4·clamp), clamped to [0, 1]), computed off the main thread. */
export function halfClipValues(values: Float32Array, clamp: number) {
  const out = new Uint16Array(values.length);
  for (let i = 0; i < values.length; i++) out[i] = THREE.DataUtils.toHalfFloat(Math.max(0, Math.min(1, .5 + values[i] / (4 * clamp))));
  return out;
}
