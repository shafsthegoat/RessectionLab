import * as THREE from 'three';
import type {Point3} from './coordinates.ts';

/** The most recent cut as the viewer draws it (world mm): the opening's rim, samples of its floor and a ray test against the
 * drawn surfaces around it. Everything is read from the displayed wall, pial patch and pial mesh; nothing is invented. */
export interface CutSite {
  mouth: Point3; floor: Point3[]; axis: Point3; depthMm: number; radiusMm: number;
  /** Whether a drawn surface (wall, patch, pia) lies along the ray from `from` (world mm) in the unit direction `dir`,
   * within `within` mm (default: without limit). */
  boundedSearch?: boolean;
  blocked(from: Point3, dir: Point3, within?: number): boolean;
}
export interface DrawnSurface {positions: ArrayLike<number>; index: ArrayLike<number> | null; normals?: ArrayLike<number> | null}

const FLOOR_NORMAL = .6, NEAR_MM = 9, SAMPLES = 12;

/** `wall`: the drawn cut wall, positions and normals posed in world mm; `others`: the drawn pial patch and pial mesh;
 * `near`: where the working end was last (the nearest wall point picks the site; null: the wall's centroid); */
export function cutSiteOf(wall: DrawnSurface, others: DrawnSurface[], outward: Point3, near: Point3 | null, boundedSearch = false): CutSite | null {
  const P = wall.positions, N = wall.normals, count = P.length / 3;
  if (!count || !wall.index || !N) return null;
  const up = new THREE.Vector3(...outward).normalize();
  const centroid = new THREE.Vector3(), point = new THREE.Vector3();
  if (!near) for (let v = 0; v < count; v++) centroid.add(point.fromArray(P,3*v).divideScalar(count));
  const from = near ? new THREE.Vector3(...near) : centroid;
  let seed = -1, best = Infinity;
  for (let v = 0; v < count; v++) { const d = (P[3 * v] - from.x) ** 2 + (P[3 * v + 1] - from.y) ** 2 + (P[3 * v + 2] - from.z) ** 2; if (d < best) { best = d; seed = v; } }
  if (seed < 0) return null;
  // Wall vertices of the site: the connected part near the seed (by distance; one cavity is far smaller than NEAR_MM).
  const around = new THREE.Vector3(P[3 * seed], P[3 * seed + 1], P[3 * seed + 2]), members: number[] = [];
  // Near the seed across the exterior direction, at any depth along it (a cavity is narrow and deep).
  const lateral = (x: number, y: number, z: number) => {
    const dx = x - around.x, dy = y - around.y, dz = z - around.z, along = dx * up.x + dy * up.y + dz * up.z;
    return Math.hypot(dx - along * up.x, dy - along * up.y, dz - along * up.z);
  };
  for (let v = 0; v < count; v++) if (lateral(P[3 * v], P[3 * v + 1], P[3 * v + 2]) <= NEAR_MM) members.push(v);
  const height = (v: number) => P[3 * v] * up.x + P[3 * v + 1] * up.y + P[3 * v + 2] * up.z;
  let lo = Infinity, hi = -Infinity; for (const v of members) { lo = Math.min(lo, height(v)); hi = Math.max(hi, height(v)); }
  const facing = members.filter(v => N[3 * v] * up.x + N[3 * v + 1] * up.y + N[3 * v + 2] * up.z >= FLOOR_NORMAL);
  const pool = (facing.length >= 3 ? facing : members).sort((a, b) => height(a) - height(b));
  const lowest = pool.slice(0, Math.max(3, Math.ceil(pool.length * .4)));
  const floor: Point3[] = [], stride = Math.max(1, Math.floor(lowest.length / SAMPLES)), middle = new THREE.Vector3();
  for (const v of lowest) middle.add(point.fromArray(P,3*v).divideScalar(lowest.length));
  for (let i = 0; i < lowest.length && floor.length < SAMPLES; i += stride) {
    const v = lowest[i];
    // A sample sits a quarter of the way from the floor's edge to its middle and a little off the wall along its normal, so a ray
    // neither grazes the side wall nor hits the triangle it starts on.
    const at = [0, 1, 2].map(a => P[3 * v + a] + .25 * (middle.getComponent(a) - P[3 * v + a]) + .08 * N[3 * v + a]);
    floor.push(at as Point3);
  }
  const rim = members.filter(v => height(v) >= hi - .25 * Math.max(.5, hi - lo));
  const mouth = new THREE.Vector3(); for (const v of rim) mouth.add(point.fromArray(P,3*v).divideScalar(rim.length));
  let radius = 0; for (const v of rim) radius = Math.max(radius, Math.hypot(P[3 * v] - mouth.x, P[3 * v + 1] - mouth.y, P[3 * v + 2] - mouth.z));
  // Occluders: triangles of the wall and the other drawn surfaces whose vertices lie near the site.
  const tris: number[] = [], reach = NEAR_MM + 4;
  const addSurface = (s: DrawnSurface) => {
    const index = s.index, positions = s.positions, n = index ? index.length / 3 : positions.length / 9;
    const outside = (v: number) => lateral(positions[3 * v], positions[3 * v + 1], positions[3 * v + 2]) > reach;
    const append = (v: number) => tris.push(positions[3 * v], positions[3 * v + 1], positions[3 * v + 2]);
    for (let t = 0; t < n; t++) {
      const a = index ? index[3 * t] : 3 * t, b = index ? index[3 * t + 1] : 3 * t + 1, c = index ? index[3 * t + 2] : 3 * t + 2;
      if (outside(a) && outside(b) && outside(c)) continue;
      append(a); append(b); append(c);
    }
  };
  addSurface(wall); for (const s of others) addSurface(s);
  // A head wall can contain tens of thousands of local triangles. Reject
  // whole runs outside the ray before doing the same triangle tests.
  const blockWidth=32*9, boxes:THREE.Box3[]=[];
  if(boundedSearch)for(let i=0;i<tris.length;i+=blockWidth){
    const box=new THREE.Box3();
    for(let j=i;j<Math.min(i+blockWidth,tris.length);j+=3)box.expandByPoint(point.fromArray(tris,j));
    boxes.push(box.expandByScalar(1e-6));
  }
  const ray=new THREE.Ray();
  const blocked = (origin: Point3, dir: Point3, within = Infinity) => {
    if(!boxes.length)return hits(0,tris.length,origin,dir,within);
    ray.origin.fromArray(origin);ray.direction.fromArray(dir);
    for(let b=0;b<boxes.length;b++)if(ray.intersectsBox(boxes[b])&&
      hits(b*blockWidth,Math.min((b+1)*blockWidth,tris.length),origin,dir,within))return true;
    return false;
  };
  const hits = (start: number, end: number, origin: Point3, dir: Point3, within: number) => {
    const [ox, oy, oz] = origin, [dx, dy, dz] = dir;
    for (let i = start; i < end; i += 9) {
      const e1x = tris[i + 3] - tris[i], e1y = tris[i + 4] - tris[i + 1], e1z = tris[i + 5] - tris[i + 2], e2x = tris[i + 6] - tris[i], e2y = tris[i + 7] - tris[i + 1], e2z = tris[i + 8] - tris[i + 2];
      const px = dy * e2z - dz * e2y, py = dz * e2x - dx * e2z, pz = dx * e2y - dy * e2x, det = e1x * px + e1y * py + e1z * pz;
      if (Math.abs(det) < 1e-12) continue;
      const inv = 1 / det, tx = ox - tris[i], ty = oy - tris[i + 1], tz = oz - tris[i + 2], u = (tx * px + ty * py + tz * pz) * inv;
      if (u < 0 || u > 1) continue;
      const qx = ty * e1z - tz * e1y, qy = tz * e1x - tx * e1z, qz = tx * e1y - ty * e1x, v = (dx * qx + dy * qy + dz * qz) * inv;
      if (v < 0 || u + v > 1) continue;
      const t = (e2x * qx + e2y * qy + e2z * qz) * inv;
      if (t > 1e-4 && t < within) return true;
    }
    return false;
  };
  return {mouth: mouth.toArray() as Point3, floor, axis: up.toArray() as Point3, depthMm: Math.max(0, hi - lo), radiusMm: radius, blocked, boundedSearch};
}

type Attribute = Pick<THREE.BufferAttribute, 'array' | 'itemSize' | 'normalized'>;
export interface InspectionSurface {
  matrix: number[]; index: ArrayLike<number> | null; position: Attribute;
  normal?: Attribute; motion?: Attribute; posedNormal?: Attribute;
}
export interface InspectionGeometry {bone?: boolean; boundedSearch?: boolean; walls: InspectionSurface[]; others: InspectionSurface[]; outward: Point3}

/** Reconstruct the displayed vertices, preserving tile order and the posed normal selection.
 * Native inspection does this and the camera search on a single immutable worker snapshot. */
export function inspectionSite(geometry: InspectionGeometry, near: Point3 | null) {
  const read = (a: Attribute) => new THREE.BufferAttribute(a.array, a.itemSize, a.normalized);
  const world = (s: InspectionSurface): DrawnSurface => {
    const matrix = new THREE.Matrix4().fromArray(s.matrix);
    const pos = read(s.position), motion = s.motion && read(s.motion);
    const normal = s.normal && read(s.normal), posedNormal = s.posedNormal && read(s.posedNormal);
    const out = new Float64Array(3 * pos.count), normals = normal || posedNormal ? new Float64Array(3 * pos.count) : null, p = new THREE.Vector3(), n = new THREE.Vector3(), delta = new THREE.Vector3();
    for (let v = 0; v < pos.count; v++) {
      p.fromBufferAttribute(pos, v);
      if (motion) p.add(delta.fromBufferAttribute(motion,v));
      p.applyMatrix4(matrix).toArray(out, 3 * v);
      if (normals) {
        const use = posedNormal && motion && motion.getW(v) > .5 ? posedNormal : normal;
        if (use) n.fromBufferAttribute(use, v).transformDirection(matrix).toArray(normals, 3 * v);
      }
    }
    return {positions: out, index: s.index, normals};
  };
  const parts = geometry.walls.map(world);
  let surface = parts[0];
  if (parts.length > 1) {
    const positions=new Float64Array(parts.reduce((n,p)=>n+p.positions.length,0)),normals=new Float64Array(positions.length);
    const index=new Uint32Array(parts.reduce((n,p)=>n+(p.index?.length??0),0));
    let v=0,k=0;
    for(const p of parts){
      positions.set(p.positions,v);
      if(p.normals)normals.set(p.normals,v);
      if(p.index)for(let j=0;j<p.index.length;j++)index[k++]=v/3+p.index[j];
      v+=p.positions.length;
    }
    surface={positions,normals,index};
  }
  return cutSiteOf(surface, geometry.others.map(world), geometry.outward, near, geometry.boundedSearch);
}

/** Inspect the first drawn surface on the centre ray and a small ring in
 * the same view. A glimpse alongside a sloping wall can show the bed even
 * when the centre still meets bone. Never name tissue behind a cover. */
export function visibleBoneBed(camera:{position:Point3;target:Point3;up:Point3},
  first:(origin:Point3,direction:Point3)=>{distance:number;object:string}|null) {
  const forward=new THREE.Vector3(...camera.target).sub(new THREE.Vector3(...camera.position));
  const distance=forward.length();
  const right=forward.clone().cross(new THREE.Vector3(...camera.up)).normalize();
  const up=right.clone().cross(forward).normalize();
  let bone=false;
  for (const [x,y] of [[0,0],[-.9,0],[.9,0],[0,-.9],[0,.9],[-.65,-.65],[.65,-.65],[-.65,.65],[.65,.65]]) {
    const direction=forward.clone().addScaledVector(right,x).addScaledVector(up,y).normalize();
    const hit=first(camera.position,direction.toArray() as Point3);
    if (!hit || Math.abs(hit.distance-distance)>5) continue;
    if (/^source-(?:surface|fixed|native-patch):dura$/.test(hit.object)) return 'Assumed dura visible';
    if (hit.object==='source-native-wall:bone') bone=true;
  }
  return bone?'Cut bone visible':'Floor unclear';
}
