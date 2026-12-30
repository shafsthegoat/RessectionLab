/** Incremental admission of moved vertices into an indexed, resident surface (display only).
 *
 * `updateIndexedVertexNormals` (surfaceNormals.ts) recomputes every vertex normal and the caller re-uploads both
 * whole attributes. For a state that moves a few thousand vertices of a 230 000-vertex cortex this is the bulk of
 * the admission. Here only the changed vertex rows are written, only the normals of vertices on faces touching
 * them are recomputed, and both attributes are uploaded by sub-range (`addUpdateRange` -> `bufferSubData`).
 * The normals are bit-identical to the full recompute: each affected vertex sums its faces' unnormalised normals
 * in ascending face order with the same float32 rounding per addition, then normalises the same way. */
import * as THREE from 'three';
import {useReference} from './referencePaths.ts';

export interface VertexAdjacency {offsets: Uint32Array; faces: Uint32Array}

/** Faces of each vertex in ascending face order (a face listed once per distinct vertex). */
export function vertexFaceAdjacency(indices: Uint32Array, vertexCount: number): VertexAdjacency {
  const counts = new Uint32Array(vertexCount + 1);
  for (let f = 0; f < indices.length; f += 3) {
    const a = indices[f], b = indices[f + 1], c = indices[f + 2];
    counts[a + 1]++;
    if (b !== a) counts[b + 1]++;
    if (c !== a && c !== b) counts[c + 1]++;
  }
  for (let v = 0; v < vertexCount; v++) counts[v + 1] += counts[v];
  const offsets = counts.slice(), cursor = counts.slice(0, vertexCount), faces = new Uint32Array(offsets[vertexCount]);
  for (let f = 0; f < indices.length; f += 3) {
    const a = indices[f], b = indices[f + 1], c = indices[f + 2], face = f / 3;
    faces[cursor[a]++] = face;
    if (b !== a) faces[cursor[b]++] = face;
    if (c !== a && c !== b) faces[cursor[c]++] = face;
  }
  return {offsets, faces};
}

/** Contiguous runs of sorted element indices, merged across gaps shorter than `gap`, at most `limit` runs. */
export function updateRuns(sorted: ArrayLike<number>, gap = 32, limit = 256): Array<[number, number]> {
  const runs: Array<[number, number]> = [];
  for (let i = 0; i < sorted.length; i++) {
    const v = sorted[i], last = runs.at(-1);
    if (last && v - last[1] <= gap) last[1] = Math.max(last[1], v + 1);
    else runs.push([v, v + 1]);
  }
  if (runs.length > limit) return [[runs[0][0], runs.at(-1)![1]]];
  return runs;
}

/** Add upload ranges to those not yet uploaded (Three clears them after each upload); many pending ranges collapse
 * into one whole-attribute range so a backlog of states never costs more than one full upload. */
function addRuns(attribute: THREE.BufferAttribute, runs: Array<[number, number]>) {
  for (const [start, end] of runs) attribute.addUpdateRange(start * attribute.itemSize, (end - start) * attribute.itemSize);
  if (attribute.updateRanges.length > 512) { attribute.clearUpdateRanges(); attribute.addUpdateRange(0, attribute.array.length); }
  attribute.needsUpdate = true;
}

// Native sheet rows go straight to the displacement texture. The upload
// consumes vertex ids in any order, unlike sorted GL attribute ranges.
const normalFlags=new WeakMap<VertexAdjacency,Uint8Array>();

// Cache one unrounded cross for each face reached by this admission.
// A direct-mapped collision just recomputes a cross. A new stamp makes
// previous poses inaccessible, even if the geometry was edited in place.
class FaceSums {
  private stamp=0;
  private tags=new Uint32Array(16384);
  private faces=new Uint32Array(16384);
  private normals=new Float64Array(3*16384);
  update(vertices:ArrayLike<number>,flags:Uint8Array,{offsets,faces}:VertexAdjacency,
    indices:Uint32Array,p:Float32Array,out:Float32Array){
    if(++this.stamp===0xffffffff){this.stamp=1;this.tags.fill(0);}
    const {stamp,tags,normals:n}=this;
    for(let r=0;r<vertices.length;r++){
      const id=vertices[r];
      flags[id]=0;
      let sx=0,sy=0,sz=0;
      for(let j=offsets[id];j<offsets[id+1];j++){
        const face=faces[j],slot=face&16383,k=3*slot;
        if(tags[slot]!==stamp||this.faces[slot]!==face){
          tags[slot]=stamp;
          this.faces[slot]=face;
          const i=3*face,a=3*indices[i],b=3*indices[i+1],c=3*indices[i+2];
          const x=p[c]-p[b],y=p[c+1]-p[b+1],z=p[c+2]-p[b+2];
          const u=p[a]-p[b],v=p[a+1]-p[b+1],w=p[a+2]-p[b+2];
          n[k]=y*w-z*v;n[k+1]=z*u-x*w;n[k+2]=x*v-y*u;
        }
        // The full recompute writes the sum to a Float32Array after each face.
        sx=Math.fround(sx+n[k]);sy=Math.fround(sy+n[k+1]);sz=Math.fround(sz+n[k+2]);
      }
      const inv=1/(Math.sqrt(sx*sx+sy*sy+sz*sz)||1),i=3*id;
      out[i]=sx*inv;out[i+1]=sy*inv;out[i+2]=sz*inv;
    }
  }
}
let scratch:FaceSums|undefined;
let movedScratch=new Int32Array(0),normalScratch=new Int32Array(0);

/** Write `next` into the resident position attribute at `candidates` (vertex indices that may have moved) and
 * update the normals of the affected faces. Returns the changed and renormalised vertex counts, or null when the
 * inputs do not match (the caller then does the full update). */
export function applyMovedVertices(geometry: THREE.BufferGeometry, next: Float32Array, candidates: Iterable<number> | null,
  adjacency: VertexAdjacency, triangles?: Uint32Array) {
  const position = geometry.getAttribute('position') as THREE.BufferAttribute, normal = geometry.getAttribute('normal') as THREE.BufferAttribute;
  // `triangles`: the faces the normals come from when the drawn index differs (hidden faces collapsed).
  const indices = triangles ?? geometry.index?.array;
  if (!(position.array instanceof Float32Array) || !(normal.array instanceof Float32Array) || !(indices instanceof Uint32Array) ||
    position.array.length !== next.length || normal.array.length !== next.length) return null;
  const native=geometry.hasAttribute('nativeLookup');
  // R1: the native sheet's lists live in reused scratch and are returned as views. Callers read them
  // before the next call. Same values and ascending order (`native-temporary-buffers`: arrays).
  const reuse=native&&!useReference('native-temporary-buffers');
  const points = position.array, normals = normal.array, list: number[] = [];
  let count=0,ordered=true;
  if(reuse&&movedScratch.length<position.count)movedScratch=new Int32Array(position.count);
  const visit = (v: number) => {
    const i = 3 * v;
    if (points[i] !== next[i] || points[i + 1] !== next[i + 1] || points[i + 2] !== next[i + 2]) {
      points[i] = next[i]; points[i + 1] = next[i + 1]; points[i + 2] = next[i + 2];
      if(reuse){
        if(count&&movedScratch[count-1]>v)ordered=false;
        movedScratch[count++]=v;
      }else list.push(v);
    }
  };
  if (candidates) for (const v of candidates) visit(v);
  else for (let v = 0, n = next.length / 3; v < n; v++) visit(v);
  // The sparse pial merge already emits ascending ids. Other callers can
  // provide arbitrary candidates and must keep the numeric order.
  const changed=reuse?movedScratch.subarray(0,count):list;
  if(changed instanceof Int32Array){if(!ordered)changed.sort();}
  else changed.sort((a,b)=>a-b);
  if (!changed.length) return {changed: 0, renormalised: 0, changedVertices: changed};
  let flags=native?normalFlags.get(adjacency):undefined;
  if(native&&!flags)normalFlags.set(adjacency,flags=new Uint8Array(position.count));
  const affected=native?undefined:new Set<number>();
  const pushed:number[]=[];
  let normalCount=0;
  if(reuse&&normalScratch.length<position.count)normalScratch=new Int32Array(position.count);
  if(reuse){
    const {offsets,faces}=adjacency,seen=flags!;
    for(let i=0;i<count;i++){
      const v=movedScratch[i];
      for(let k=offsets[v];k<offsets[v+1];k++){
        const f=3*faces[k],a=indices[f],b=indices[f+1],c=indices[f+2];
        if(!seen[a]){normalScratch[normalCount++]=a;seen[a]=1;}
        if(!seen[b]){normalScratch[normalCount++]=b;seen[b]=1;}
        if(!seen[c]){normalScratch[normalCount++]=c;seen[c]=1;}
      }
    }
  }else for(const v of changed)for(let k=adjacency.offsets[v];k<adjacency.offsets[v+1];k++){
    const f=3*adjacency.faces[k];
    for(let j=f;j<f+3;j++){
      const id=indices[j];
      if(!flags)affected!.add(id);
      else if(!flags[id]){pushed.push(id);flags[id]=1;}
    }
  }
  if(affected){for(const v of affected)pushed.push(v);pushed.sort((a,b)=>a-b);}
  const vertices:ArrayLike<number>&Iterable<number>=reuse?normalScratch.subarray(0,normalCount):pushed;
  const faces=native&&!useReference('native-full-reductions')?(scratch??=new FaceSums()):undefined;
  if(faces)faces.update(vertices,flags!,adjacency,indices,points,normals);
  else {
    const sum=new Float32Array(3);
    for (const v of vertices) {
      if(flags)flags[v]=0;
      sum[0] = sum[1] = sum[2] = 0;
      for (let k = adjacency.offsets[v]; k < adjacency.offsets[v + 1]; k++) {
        const f = 3 * adjacency.faces[k];
        const a = 3 * indices[f], b = 3 * indices[f + 1], c = 3 * indices[f + 2];
        const cbX = points[c] - points[b], cbY = points[c + 1] - points[b + 1], cbZ = points[c + 2] - points[b + 2];
        const abX = points[a] - points[b], abY = points[a + 1] - points[b + 1], abZ = points[a + 2] - points[b + 2];
        sum[0] += cbY * abZ - cbZ * abY; sum[1] += cbZ * abX - cbX * abZ; sum[2] += cbX * abY - cbY * abX;
      }
      const x = sum[0], y = sum[1], z = sum[2], inverseLength = 1 / (Math.sqrt(x * x + y * y + z * z) || 1), i = 3 * v;
      normals[i] = x * inverseLength; normals[i + 1] = y * inverseLength; normals[i + 2] = z * inverseLength;
    }
  }
  if(native){
    geometry.userData.nativePoseVersion=(geometry.userData.nativePoseVersion??0)+1;
  }else{
    addRuns(position, updateRuns(changed));
    addRuns(normal, updateRuns(vertices));
  }
  return {changed: changed.length, renormalised: vertices.length, changedVertices: changed, normalVertices:vertices};
}

/** Move a resident target (rest plus the moved rows of a packet) from the previous packet's moved vertices
 * (`previous`, ascending) to the current one's (`indices`, ascending, rows in `positions`), in one merge of the two
 * lists. Returns the vertices whose target position changed, ascending: the candidates for `applyMovedVertices`. */
export function updatePialTarget(target: Float32Array, rest: Float32Array, previous: Uint32Array, indices: Uint32Array,
  positions: Float32Array): Uint32Array {
  const changed = new Uint32Array(previous.length + indices.length);
  let n = 0, i = 0, j = 0;
  while (i < previous.length || j < indices.length) {
    const a = i < previous.length ? previous[i] : 0xffffffff, b = j < indices.length ? indices[j] : 0xffffffff;
    const k = 3 * Math.min(a, b);
    let x: number, y: number, z: number;
    if (a < b) { x = rest[k]; y = rest[k + 1]; z = rest[k + 2]; i++; }
    else { x = positions[3 * j]; y = positions[3 * j + 1]; z = positions[3 * j + 2]; if (a === b) i++; j++; }
    if (target[k] !== x || target[k + 1] !== y || target[k + 2] !== z) { target[k] = x; target[k + 1] = y; target[k + 2] = z; changed[n++] = k / 3; }
  }
  return changed.subarray(0, n);
}

/** Keep a bounding box and sphere that contain the moved vertices (conservative; culling and pick early-outs only). */
export function containMovedVertices(geometry: THREE.BufferGeometry, points: Float32Array, vertices: ArrayLike<number>) {
  if (!geometry.boundingBox || !geometry.boundingSphere) { geometry.computeBoundingBox(); geometry.computeBoundingSphere(); return; }
  // `Box3.expandByPoint` and `Sphere.containsPoint` in locals, the same comparisons; the box is stored once (A12).
  const box = geometry.boundingBox, sphere = geometry.boundingSphere, c = sphere.center, r2 = sphere.radius * sphere.radius;
  let minX = box.min.x, minY = box.min.y, minZ = box.min.z, maxX = box.max.x, maxY = box.max.y, maxZ = box.max.z;
  let outside = false;
  for (let k = 0; k < vertices.length; k++) {
    const i = 3 * vertices[k], x = points[i], y = points[i + 1], z = points[i + 2];
    minX = Math.min(minX, x); minY = Math.min(minY, y); minZ = Math.min(minZ, z);
    maxX = Math.max(maxX, x); maxY = Math.max(maxY, y); maxZ = Math.max(maxZ, z);
    const dx = x - c.x, dy = y - c.y, dz = z - c.z;
    if (!(dx * dx + dy * dy + dz * dz <= r2)) outside = true;
  }
  box.min.set(minX, minY, minZ); box.max.set(maxX, maxY, maxZ);
  if (outside) geometry.computeBoundingSphere();
}
