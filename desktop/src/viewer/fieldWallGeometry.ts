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
  get liveChunks() { return this.chunks; }
}
