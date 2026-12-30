/** Main-thread display of the material-boundary cut (`materialBoundarySurface.ts`).
 *
 * - `materialWallGeometry`: the cut wall with its weld strip. Rest positions plus the cut-wall transport attributes
 *   and the cavity wall's per-vertex inputs. A lattice vertex is carried as the engine carries the material: each of
 *   its (at most four) lattice nodes by the Hex8 element of the node's own cell (`cutBoundaryTransportV1`), the
 *   vertex at the same combination of the nodes' current positions. A weld vertex on the pia is carried by the
 *   registered pia's own displacement at its barycentric point, so the strip meets the patch in every pose.
 * - `poseMaterialWallInPlace`: the same wall re-posed (new transport, shift or pia) by rewriting its motion and
 *   posed-normal attributes where they changed, without a new geometry.
 * - `posePialPatch`: the clipped pial patch, every attribute of the drawn pial mesh interpolated at the patch's
 *   barycentric points (positions from the CURRENT pia, so the patch lies on the drawn pia exactly).
 * - `hidePialTriangles`: the replaced source triangles collapsed in the drawn pial index, by sub-range; the
 *   pristine index stays the one the normals are computed from. */
import * as THREE from 'three';
import {CUT_WALL_MOTION, CUT_WALL_NORMAL, CutBoundaryTransport, latticeOwner, type CutBoundaryTransportPacket} from './cutBoundaryTransport.ts';
import {sampleBrainShiftGrid, type BrainShiftGrid} from './brainShiftField.ts';
import {updateRuns} from './incrementalVertexUpdate.ts';
import type {NativeCorticalMotion} from './nativeCorticalMotion.ts';
import type {MaterialBandResult} from './materialBoundaryCore.ts';
import type {Affine, Shape3} from './coordinates';

export interface PialSource {
  /** The drawn pial geometry (current `position` and `normal`, rest `sourcePialVoxel` where shared). */
  geometry: THREE.BufferGeometry;
  /** Pristine source triangles. */
  triangles: Uint32Array;
}

type RasterMoves=readonly (readonly [number,number])[];
type WallPoseInput = Pick<MaterialBandResult, 'positions'|'normals'|'vertexNodes'|'vertexWeights'|'nodes'|
  'nativeFront'|'pialFace'|'pialBary'|'labelRestPositions'|'labelSamplesPerAxis'>;
type WeldSource = {rest:Float32Array; current:Float32Array; normals:Float32Array; triangles:Uint32Array};
export type EpisodeWallPoseRequest = {type:'band-pose';seq:number;input:WallPoseInput;weld?:WeldSource;
  packet?:CutBoundaryTransportPacket;sceneId:string;shape:Shape3;affine:Affine;
  grid:BrainShiftGrid|null|undefined;moved?:RasterMoves};
export type MaterialWallPose = ReturnType<typeof materialWallPose>;
const voxelOf=(cell:number,[,ny,nz]:readonly number[])=>[Math.floor(cell/(ny*nz)),Math.floor(cell/nz)%ny,cell%nz] as [number,number,number];
const cellOf=([x,y,z]:readonly number[],[,ny,nz]:readonly number[])=>(x*ny+y)*nz+z;

/** Geometric nearest-sample owner for the label law. The triangle's material carrier has no role in this map. */
export function labelWallOffset(point:[number,number,number],n:number,shape:readonly number[],
  moved:ReadonlyMap<number,number>,transport:CutBoundaryTransport|undefined,offset:THREE.Vector3,gradient:THREE.Matrix3){
  if(transport?.background)return transport.latticeOffset(point,offset,gradient);
  const owner=latticeOwner(point,n,shape),ijk=voxelOf(owner,shape);
  const destination=voxelOf(moved.get(owner)??owner,shape);
  offset.set(destination[0]-ijk[0],destination[1]-ijk[1],destination[2]-ijk[2]);
  gradient.identity();
  if(!transport)return offset.lengthSq()>0;
  if(transport.owns(owner)){
    const own=new THREE.Vector3();
    if(transport.ownerOffset(owner,point,own,gradient)){offset.copy(own);return true;}
    return offset.lengthSq()>0;
  }
  let closest=-1,distance=Infinity,inBox:[number,number,number]=[0,0,0];
  for(let dx=-1;dx<=1;dx++)for(let dy=-1;dy<=1;dy++)for(let dz=-1;dz<=1;dz++){
    const near=[ijk[0]+dx,ijk[1]+dy,ijk[2]+dz];
    if(near.some((x,a)=>x<0||x>=shape[a]))continue;
    const id=cellOf(near,shape);
    if(!transport.owns(id))continue;
    const clamped=point.map((x,a)=>Math.min(near[a]+.5,Math.max(near[a]-.5,x))) as typeof inBox;
    const gap=clamped.reduce((sum,x,a)=>sum+(point[a]-x)**2,0);
    if(gap<distance||gap===distance&&id<closest){closest=id;distance=gap;inBox=clamped;}
  }
  const shift=new THREE.Vector3();
  if(closest>=0&&transport.ownerOffset(closest,inBox,shift,gradient)){offset.add(shift);return true;}
  return offset.lengthSq()>0;
}

const restPositions = (pial: PialSource) =>
  ((pial.geometry.getAttribute('sourcePialVoxel') ?? pial.geometry.getAttribute('position')) as THREE.BufferAttribute).array as ArrayLike<number>;

/** Copy only the pial triangles referenced by the wall's weld. Other wall arrays stay available to the renderer. */
export function wallPoseInput(result:WallPoseInput, pial?:PialSource) {
  const {positions,normals,vertexNodes,vertexWeights,nodes,pialFace,pialBary,labelRestPositions,labelSamplesPerAxis} = result;
  const input:WallPoseInput = {nativeFront:result.nativeFront,positions,normals,vertexNodes,vertexWeights,nodes,pialFace,pialBary,labelRestPositions,labelSamplesPerAxis};
  if(!pial)return {input,transfer:[] as ArrayBuffer[]};
  const faces = new Map<number,number>();
  input.pialFace = pialFace.map(face=>{
    if(face<0)return face;
    const held=faces.get(face);
    if(held!==undefined)return held;
    const index=faces.size;
    faces.set(face,index);
    return index;
  });
  const triangles = new Uint32Array(3*faces.size);
  const weld:WeldSource = {triangles,rest:new Float32Array(3*triangles.length),current:new Float32Array(3*triangles.length),
    normals:new Float32Array(3*triangles.length)};
  const rest = restPositions(pial), current = pial.geometry.getAttribute('position').array, normal = pial.geometry.getAttribute('normal').array;
  for(const [face, index] of faces)for(let k=0;k<3;k++){
    const from=3*pial.triangles[3*face+k], vertex=3*index+k, to=3*vertex;
    triangles[vertex]=vertex;
    for(let axis=0;axis<3;axis++){
      weld.rest[to+axis]=rest[from+axis]; weld.current[to+axis]=current[from+axis]; weld.normals[to+axis]=normal[from+axis];
    }
  }
  return {input,weld,transfer:[input.pialFace.buffer,triangles.buffer,weld.rest.buffer,weld.current.buffer,weld.normals.buffer] as ArrayBuffer[]};
}

export function prepareEpisodeWallPose(request:EpisodeWallPoseRequest) {
  const {input,weld,packet,sceneId,shape,affine,grid,moved}=request;
  let pial:PialSource|undefined;
  if(weld){
    const geometry=new THREE.BufferGeometry();
    geometry.setAttribute('sourcePialVoxel',new THREE.BufferAttribute(weld.rest,3));
    geometry.setAttribute('position',new THREE.BufferAttribute(weld.current,3));
    geometry.setAttribute('normal',new THREE.BufferAttribute(weld.normals,3));
    pial={geometry,triangles:weld.triangles};
  }
  return materialWallPose(input,CutBoundaryTransport.decode(packet,sceneId,shape,affine),grid,shape,pial,undefined,undefined,moved);
}

function pialWeldVertex(result:WallPoseInput, v:number, triangles:Uint32Array, rest:ArrayLike<number>,
  current:ArrayLike<number>, normals:ArrayLike<number>, offset:THREE.Vector3, normal:THREE.Vector3, posed:THREE.Vector3){
  posed.set(0,0,0);
  const face=result.pialFace[v];
  for(let k=0;k<3;k++){
    const w=result.pialBary[3*v+k],i=3*triangles[3*face+k];
    offset.x+=w*(current[i]-rest[i]);offset.y+=w*(current[i+1]-rest[i+1]);offset.z+=w*(current[i+2]-rest[i+2]);
    posed.x+=w*normals[i];posed.y+=w*normals[i+1];posed.z+=w*normals[i+2];
  }
  if(!result.nativeFront&&posed.lengthSq()>0)normal.copy(posed).normalize();
  return offset.lengthSq()>0;
}

const weldVertices=new WeakMap<Int32Array,number[]>();
/** Keep the installed weld on the current pia while the separate wall transport is being prepared. */
export function posePialWeldInPlace(wall:THREE.BufferGeometry,result:MaterialBandResult,pial:PialSource){
  let vertices=weldVertices.get(result.pialFace);
  if(!vertices){
    vertices=[];
    result.pialFace.forEach((face,i)=>{if(face>=0)vertices!.push(i);});
    weldVertices.set(result.pialFace,vertices);
  }
  if(!vertices.length)return;
  const rest=restPositions(pial),current=pial.geometry.getAttribute('position').array,normals=pial.geometry.getAttribute('normal').array;
  const motion=wall.getAttribute(CUT_WALL_MOTION) as THREE.BufferAttribute, normal=wall.getAttribute(CUT_WALL_NORMAL) as THREE.BufferAttribute;
  const offset=new THREE.Vector3(),vector=new THREE.Vector3(),posed=new THREE.Vector3(),changed:number[]=[];
  for(const v of vertices){
    offset.set(0,0,0);
    vector.fromArray(result.normals,3*v);
    const bound=+pialWeldVertex(result,v,pial.triangles,rest,current,normals,offset,vector,posed);
    const [x,y,z]=[Math.fround(offset.x),Math.fround(offset.y),Math.fround(offset.z)];
    const [nx,ny,nz]=[Math.fround(vector.x),Math.fround(vector.y),Math.fround(vector.z)];
    if(Object.is(motion.getX(v),x)&&Object.is(motion.getY(v),y)&&Object.is(motion.getZ(v),z)&&motion.getW(v)===bound&&
      Object.is(normal.getX(v),nx)&&Object.is(normal.getY(v),ny)&&Object.is(normal.getZ(v),nz))continue;
    motion.setXYZW(v,x,y,z,bound);
    normal.setXYZ(v,nx,ny,nz);
    changed.push(v);
  }
  if(!changed.length)return;
  for(const attribute of [motion,normal]){
    for(const [start,end] of updateRuns(changed))attribute.addUpdateRange(start*attribute.itemSize,(end-start)*attribute.itemSize);
    attribute.needsUpdate=true;
  }
}

/** The pose of a result's wall vertices: per vertex the transport offset (x y z, bound flag) and the posed normal. */
export function materialWallPose(result: WallPoseInput, transport: CutBoundaryTransport | undefined,
  grid: BrainShiftGrid | null | undefined, shape: readonly number[], pial?: PialSource,
  motion = new Float32Array(4 * (result.positions.length / 3)), posedNormal = new Float32Array(result.positions.length),
  movedCells:RasterMoves=[]) {
  const {positions: rest, normals, vertexNodes, vertexWeights} = result, count = rest.length / 3;
  const labelPositions=result.labelRestPositions,labelN=result.labelSamplesPerAxis;
  const latticeN=transport?.background?.subSamplesPerAxis??labelN;
  const locations=latticeN?new Map(movedCells):null;
  // Lattice nodes: offset (voxel units) and the deformation gradient of each, by its own cell's element.
  const nodeCount = result.nodes.owners.length;
  const nodeOffset = new Float32Array(3 * nodeCount), nodeGradient = new Float32Array(9 * nodeCount), nodeBound = new Uint8Array(nodeCount);
  const offset = new THREE.Vector3(), gradient = new THREE.Matrix3(), point: [number, number, number] = [0, 0, 0];
  let boundNodes = 0;
  if(!locations)for (let i = 0; i < nodeCount; i++) {
    point[0] = result.nodes.positions[3 * i]; point[1] = result.nodes.positions[3 * i + 1]; point[2] = result.nodes.positions[3 * i + 2];
    gradient.identity();
    if (transport && (transport.ownerOffset(result.nodes.owners[i], point, offset, gradient) || transport.boundOffset(point, shape, offset, gradient))) {
      nodeBound[i] = 1; boundNodes++;
    } else if (grid) sampleBrainShiftGrid(grid, new THREE.Vector3(...point), offset);
    else offset.set(0, 0, 0);
    offset.toArray(nodeOffset, 3 * i);
    nodeGradient.set(gradient.elements, 9 * i);
  }
  const current = new Float32Array(rest.length);
  const vector = new THREE.Vector3(), matrix = new THREE.Matrix3(), posed = new THREE.Vector3();
  const pialRest = pial ? restPositions(pial) : null;
  const pialCurrent = pial ? (pial.geometry.getAttribute('position') as THREE.BufferAttribute).array as ArrayLike<number> : null;
  const pialNormal = pial ? (pial.geometry.getAttribute('normal') as THREE.BufferAttribute).array as ArrayLike<number> : null;
  let bound = 0;
  for (let v = 0; v < count; v++) {
    offset.set(0, 0, 0);
    vector.fromArray(normals, 3 * v);
    const face = result.pialFace[v];
    let moved = false;
    if (face >= 0 && pial && pialRest && pialCurrent && pialNormal) {
      moved = pialWeldVertex(result,v,pial.triangles,pialRest,pialCurrent,pialNormal,offset,vector,posed);
    } else if(locations&&latticeN&&(labelPositions||transport?.background)){
      const positions=labelPositions??rest;
      point[0]=positions[3*v];point[1]=positions[3*v+1];point[2]=positions[3*v+2];
      moved=labelWallOffset(point,latticeN,shape,locations,transport,offset,gradient);
      if(moved&&gradient.determinant()>1e-8)vector.applyMatrix3(gradient.invert().transpose()).normalize();
      // Keep the nearest-sample computation in float64 even though the GPU buffers are float32.
      if(moved)offset.add(new THREE.Vector3(point[0]-rest[3*v],point[1]-rest[3*v+1],point[2]-rest[3*v+2]));
    } else {
      let first = -1;
      for (let k = 0; k < 4; k++) {
        const node = vertexNodes[4 * v + k], w = vertexWeights[4 * v + k];
        if (node < 0 || !w) continue;
        if (first < 0) first = node;
        offset.x += w * nodeOffset[3 * node]; offset.y += w * nodeOffset[3 * node + 1]; offset.z += w * nodeOffset[3 * node + 2];
        if (nodeBound[node]) moved = true;
      }
      if (first >= 0 && nodeBound[first]) {
        matrix.fromArray(nodeGradient, 9 * first);
        if (matrix.determinant() > 1e-8) vector.applyMatrix3(matrix.invert().transpose()).normalize();
      }
    }
    motion[4 * v + 3] = moved ? 1 : 0;
    if (moved) bound++;
    motion[4 * v] = offset.x; motion[4 * v + 1] = offset.y; motion[4 * v + 2] = offset.z;
    current[3 * v] = rest[3 * v] + offset.x; current[3 * v + 1] = rest[3 * v + 1] + offset.y; current[3 * v + 2] = rest[3 * v + 2] + offset.z;
    vector.toArray(posedNormal, 3 * v);
  }
  return {motion, posedNormal, current, bound, boundNodes};
}

/** Re-pose a drawn wall of the same result in place (a new transport, shift or pia; the band unchanged): the motion
 * and posed-normal attributes are rewritten where they changed and uploaded by sub-range, every other attribute and
 * the index stay resident. The values are those `materialWallGeometry` gives for the same inputs. */
export function poseMaterialWallInPlace(wall: THREE.BufferGeometry, result: MaterialBandResult, transport: CutBoundaryTransport | undefined,
  grid: BrainShiftGrid | null | undefined, shape: readonly number[], pial?: PialSource,moved?:RasterMoves,prepared?:MaterialWallPose) {
  const motionAttribute = wall.getAttribute(CUT_WALL_MOTION) as THREE.BufferAttribute, normalAttribute = wall.getAttribute(CUT_WALL_NORMAL) as THREE.BufferAttribute;
  const pose = prepared ?? materialWallPose(result, transport, grid, shape, pial,undefined,undefined,moved);
  let changed = 0;
  for (const [attribute, next, size] of [[motionAttribute, pose.motion, 4], [normalAttribute, pose.posedNormal, 3]] as const) {
    const held = attribute.array as Float32Array, moved: number[] = [];
    const heldBits = new Uint32Array(held.buffer, held.byteOffset, held.length);
    const nextBits = new Uint32Array(next.buffer, next.byteOffset, next.length);
    for (let v = 0; v < held.length / size; v++) {
      let same = true;
      for (let c = 0; c < size; c++) if (heldBits[size * v + c] !== nextBits[size * v + c]) { same = false; break; }
      if (same) continue;
      for (let c = 0; c < size; c++) heldBits[size * v + c] = nextBits[size * v + c];
      moved.push(v);
    }
    if (!moved.length) continue;
    changed = Math.max(changed, moved.length);
    for (const [start, end] of updateRuns(moved)) attribute.addUpdateRange(start * size, (end - start) * size);
    if (attribute.updateRanges.length > 512) { attribute.clearUpdateRanges(); attribute.addUpdateRange(0, held.length); }
    attribute.needsUpdate = true;
  }
  return {current: pose.current, bound: pose.bound, boundNodes: pose.boundNodes, changed};
}

/** Native cut geometry already needs its axis-aligned box. Use it for the
 * same sphere center and farthest-vertex radius that Three computes. */
function nativeCutBounds(geometry: THREE.BufferGeometry) {
  const position = geometry.getAttribute('position');
  if (!(position instanceof THREE.BufferAttribute) || !(position.array instanceof Float32Array) ||
      position.itemSize !== 3 || position.normalized || geometry.morphAttributes.position) {
    geometry.computeBoundingBox();
    geometry.computeBoundingSphere();
    return;
  }
  // Wall and patch columns are tightly packed. Follow Box3's min/max
  // order, including vertices that do not belong to a triangle.
  const values = position.array;
  let x0=Infinity,y0=Infinity,z0=Infinity,x1=-Infinity,y1=-Infinity,z1=-Infinity;
  for(let i=0;i<values.length;i+=3){
    const x=values[i],y=values[i+1],z=values[i+2];
    x0=Math.min(x0,x);y0=Math.min(y0,y);z0=Math.min(z0,z);
    x1=Math.max(x1,x);y1=Math.max(y1,y);z1=Math.max(z1,z);
  }
  const box = geometry.boundingBox ??= new THREE.Box3();
  box.min.set(x0,y0,z0);
  box.max.set(x1,y1,z1);
  if(Number.isNaN(x0)||Number.isNaN(y0)||Number.isNaN(z0))geometry.computeBoundingBox();
  const sphere = geometry.boundingSphere ??= new THREE.Sphere();
  const {x, y, z} = box.getCenter(sphere.center);
  let maxRadiusSq = 0;
  for (let i = 0; i < values.length; i += 3) {
    const dx = x - values[i], dy = y - values[i + 1], dz = z - values[i + 2];
    maxRadiusSq = Math.max(maxRadiusSq, dx * dx + dy * dy + dz * dz);
  }
  // Preserve Three's diagnostic for non-finite coordinates.
  if (Number.isNaN(maxRadiusSq)) geometry.computeBoundingSphere();
  else sphere.radius = Math.sqrt(maxRadiusSq);
}

/** The wall of a result, posed through the cut transport (or the scenario shift). */
export function materialWallGeometry(result: MaterialBandResult, transport: CutBoundaryTransport | undefined,
  grid: BrainShiftGrid | null | undefined, outward: readonly number[], spacing: number, shape: readonly number[], pial?: PialSource,
  moved?:RasterMoves,prepared?:MaterialWallPose) {
  const {positions: rest, normals} = result, count = rest.length / 3;
  const {motion, posedNormal, current, bound, boundNodes} = prepared ??
    materialWallPose(result, transport, grid, shape, pial,undefined,undefined,moved);
  let indices=result.wall;
  if(!pial&&result.skin?.length){
    indices=new Uint32Array(result.wall.length+result.skin.length);
    indices.set(result.wall);indices.set(result.skin,result.wall.length);
  }
  // The derived columns retire with this geometry. Give each a separate
  // view on one allocation. No worker or engine buffer is reused here.
  const columns = new Float32Array(7 * count);
  const inward = columns.subarray(0, 3 * count), open = columns.subarray(3 * count, 4 * count);
  const keep = columns.subarray(4 * count, 5 * count).fill(4);
  const blood = columns.subarray(5 * count, 6 * count), clot = columns.subarray(6 * count);
  const ol = Math.hypot(outward[0], outward[1], outward[2]) || 1, o = outward.map(v => v / ol);
  let top = -Infinity;
  for (let i = 0; i < indices.length; i++) {
    const v = indices[i];
    // Only indexed vertices contribute to the mouth. The still-empty
    // opening column doubles as a visited mask until the loop below.
    if (open[v]) continue;
    open[v] = 1;
    top = Math.max(top, rest[3 * v] * o[0] + rest[3 * v + 1] * o[1] + rest[3 * v + 2] * o[2]);
  }
  const depth = result.depthMm ?? new Float32Array(count);
  for (let v = 0; v < count; v++) {
    inward[3*v]=-normals[3*v];inward[3*v+1]=-normals[3*v+1];inward[3*v+2]=-normals[3*v+2];
    if (!result.depthMm) depth[v] = Number.isFinite(top) ? (top - (rest[3 * v] * o[0] + rest[3 * v + 1] * o[1] + rest[3 * v + 2] * o[2])) * spacing : 0;
    open[v] = normals[3 * v] * o[0] + normals[3 * v + 1] * o[1] + normals[3 * v + 2] * o[2];
  }
  const wall = new THREE.BufferGeometry();
  wall.setAttribute('position', new THREE.BufferAttribute(rest, 3));
  wall.setAttribute('normal', new THREE.BufferAttribute(normals, 3));
  wall.setAttribute('ownerNormal', new THREE.BufferAttribute(inward, 3));
  wall.setAttribute('cavityDepth', new THREE.BufferAttribute(depth, 1));
  wall.setAttribute('cavityOpen', new THREE.BufferAttribute(open, 1));
  // No cavity-depth clipping: the wall is the material's own surface and ends on the weld.
  wall.setAttribute('cavityKeep', new THREE.BufferAttribute(keep, 1));
  wall.setAttribute('wallTint', new THREE.BufferAttribute(result.tint, 3));
  wall.setAttribute('wallTissue', new THREE.BufferAttribute(result.tissue, 4));
  wall.setAttribute('bloodFilm', new THREE.BufferAttribute(blood, 1));
  wall.setAttribute('clotFilm', new THREE.BufferAttribute(clot, 1));
  wall.setAttribute(CUT_WALL_MOTION, new THREE.BufferAttribute(motion, 4));
  wall.setAttribute(CUT_WALL_NORMAL, new THREE.BufferAttribute(posedNormal, 3));
  wall.setIndex(new THREE.BufferAttribute(indices, 1));
  if (result.nativeFront) nativeCutBounds(wall);
  else { wall.computeBoundingBox(); wall.computeBoundingSphere(); }
  return {wall, current, top, bound, boundNodes};
}

/** Hand a same-sized native block's GL storage to its successor. The
 * geometry itself is retired (picking and wet-floor caches key on it).
 * Never mutate the old worker result. Attribute identity owns Three's GL
 * allocation, so detach it before disposing the old geometry. Preserve
 * pending ranges if two installs precede a draw. */
export function reuseNativeWallBuffers(previous:THREE.BufferGeometry,next:THREE.BufferGeometry){
  const adopt=(a:THREE.BufferAttribute,b:THREE.BufferAttribute)=>{
    if(a.itemSize!==b.itemSize||a.normalized!==b.normalized||a.array.constructor!==b.array.constructor||a.array.length!==b.array.length)return false;
    // An aliased column has no new words. Keep any uploads still queued
    // on the previous attribute as it moves to the successor geometry.
    if(a.array===b.array)return true;
    const before=new Uint32Array(a.array.buffer,a.array.byteOffset,a.array.length);
    const after=new Uint32Array(b.array.buffer,b.array.byteOffset,b.array.length);
    let lo=0,hi=after.length;
    while(lo<hi&&before[lo]===after[lo])lo++;
    while(hi>lo&&before[hi-1]===after[hi-1])hi--;
    a.array=b.array;
    if(hi>lo){
      a.addUpdateRange(lo,hi-lo);
      a.needsUpdate=true;
    }
    return true;
  };
  for(const name in next.attributes){
    const a=previous.getAttribute(name),b=next.attributes[name];
    if(a instanceof THREE.BufferAttribute&&b instanceof THREE.BufferAttribute&&
        a.array instanceof Float32Array&&adopt(a,b)){
      previous.deleteAttribute(name);
      next.setAttribute(name,a);
    }
  }
  if(previous.index?.array instanceof Uint32Array&&next.index&&adopt(previous.index,next.index)){
    next.setIndex(previous.index);
    previous.setIndex(null);
  }
}

/** Write (or create) the patch geometry: each attribute of the drawn pia at the patch's barycentric points. */
export function posePialPatch(result: Pick<MaterialBandResult, 'patch' | 'nativeFront'>, pial: PialSource, into?: THREE.BufferGeometry, wallCurrent?:Float32Array, field?:NativeCorticalMotion) {
  const {face, bary, triangles} = result.patch, count = face.length;
  const geometry = into ?? new THREE.BufferGeometry();
  const resident=geometry.hasAttribute('nativeLookup');
  for (const [name, source] of Object.entries(pial.geometry.attributes)) {
    if(name==='nativeLookup'||name==='nativeSpareLookup'||name==='nativeBase'||(resident&&name!=='position'&&name!=='normal'))continue;
    const attribute = source as THREE.BufferAttribute, size = attribute.itemSize, from = attribute.array as ArrayLike<number>;
    let target = geometry.getAttribute(name) as THREE.BufferAttribute | undefined;
    if (!target || target.count !== count || target.itemSize !== size) {
      target = new THREE.BufferAttribute(new Float32Array(count * size), size, attribute.normalized);
      geometry.setAttribute(name, target);
    }
    const out = target.array as Float32Array;
    for (let v = 0; v < count; v++) {
      const f = face[v];
      const wallVertex = result.patch.wallVertex?.[v] ?? -1;
      if (name === 'position' && wallCurrent && wallVertex >= 0) {
        for (let c=0;c<3;c++) out[3*v+c]=wallCurrent[3*wallVertex+c];
        continue;
      }
      if(size===3){
        // A position, normal or voxel triple shares one triangle. Keep
        // the three additions in source order, including the initial +0.
        const i=3*v,j=3*f,tri=pial.triangles;
        const a=3*tri[j],b=3*tri[j+1],c=3*tri[j+2];
        const x=bary[i],y=bary[i+1],z=bary[i+2];
        out[i]=0+x*from[a]+y*from[b]+z*from[c];
        out[i+1]=0+x*from[a+1]+y*from[b+1]+z*from[c+1];
        out[i+2]=0+x*from[a+2]+y*from[b+2]+z*from[c+2];
      }else for (let c = 0; c < size; c++) {
        let value = 0;
        for (let k = 0; k < 3; k++) value += bary[3 * v + k] * from[size * pial.triangles[3 * f + k] + c];
        out[size * v + c] = value;
      }
      if (name === 'normal') {
        const l = Math.hypot(out[3 * v], out[3 * v + 1], out[3 * v + 2]) || 1;
        out[3 * v] /= l; out[3 * v + 1] /= l; out[3 * v + 2] /= l;
      }
    }
    if(name==='position')field?.patch(result.patch,out);
    if(!resident)target.needsUpdate = true;
  }
  if(resident)geometry.userData.nativePoseVersion=(geometry.userData.nativePoseVersion??0)+1;
  if (!into) geometry.setIndex(new THREE.BufferAttribute(triangles, 1));
  if (result.nativeFront) nativeCutBounds(geometry);
  else { geometry.computeBoundingBox(); geometry.computeBoundingSphere(); }
  return geometry;
}

/** Collapse `next` (source triangle ids) in the drawn index and restore `previous` from the pristine triangles;
 * upload only the touched runs. Returns the triangles touched. */
export function hidePialTriangles(index: THREE.BufferAttribute, pristine: Uint32Array, previous: Uint32Array | undefined, next: Uint32Array) {
  const array = index.array as Uint32Array, touched: number[] = [];
  const sorted = (list:Uint32Array) => {
    for(let i=1;i<list.length;i++)if(list[i]<=list[i-1])return false;
    return true;
  };
  const hide = (t:number) => {
    const from=3*t;
    array[from]=array[from+1]=array[from+2]=pristine[from];
    touched.push(t);
  };
  const restore = (t:number) => {
    const from=3*t;
    array[from]=pristine[from];array[from+1]=pristine[from+1];array[from+2]=pristine[from+2];
    touched.push(t);
  };
  if(previous && sorted(previous) && sorted(next)){
    // A single opening lists hidden faces in source order. Merge it
    // directly with the last list, producing ordered upload ranges.
    let i=0,j=0;
    while(i<previous.length&&j<next.length){
      if(previous[i]<next[j])restore(previous[i++]);
      else if(previous[i]>next[j])hide(next[j++]);
      else{i++;j++;}
    }
    while(i<previous.length)restore(previous[i++]);
    while(j<next.length)hide(next[j++]);
  }else{
    // Separate rim pieces may concatenate disjoint runs in any order.
    const old=new Set(previous);
    for(const t of next)if(!old.delete(t))hide(t);
    for(const t of old)restore(t);
    touched.sort((a,b)=>a-b);
  }
  if (!touched.length) return 0;
  // Ranges not yet uploaded are kept (Three clears them after each upload).
  for (const [start, end] of updateRuns(touched)) index.addUpdateRange(3 * start, 3 * (end - start));
  if (index.updateRanges.length > 512) { index.clearUpdateRanges(); index.addUpdateRange(0, array.length); }
  index.needsUpdate = true;
  return touched.length;
}
