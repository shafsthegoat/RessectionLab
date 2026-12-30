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
  /** The cut followed along its mouth (`cutLineOf`); then `floor` samples it from end to end. */
  line?: CutLine;
}
/** What a ruler laid along the drawn cut and a probe set down in it read, mm. `through`: the length along which its wall goes down to the far side
 * of its layer (the bone, for the scalp), which only the assisted display says. `along`: the direction of the cut, unit, world. */
export interface CutLine {lengthMm: number; depthMm: [number, number]; throughMm: number; along: Point3;
  /** The length in view: less than the whole of a cut too long for one picture. */ seenMm: number;
  /** Its depth at even steps from end to end, with the place at its mouth (world). */ probes: {at: Point3; depthMm: number}[]}
/** A cut's own measures in words. How much of it reaches the bone is the reconstruction's knowledge: only with the labelled display. */
export function cutLineText({lengthMm, seenMm, depthMm: [least, most], throughMm}: CutLine, labelled: boolean): string {
  const said = `Cut in view: ${Math.round(lengthMm)} mm long${lengthMm - seenMm > 2 ? `, ${Math.round(seenMm)} mm of it in the picture` : ''}, ${least.toFixed(1)} to ${most.toFixed(1)} mm deep.`;
  return labelled ? `${said} It reaches the bone along ${Math.round(throughMm)} mm.` : said;
}
export interface DrawnSurface {positions: ArrayLike<number>; index: ArrayLike<number> | null; normals?: ArrayLike<number> | null;
  /** Per vertex: mm under the layer's outer sheet, and the thickness of the layer there (cut walls of the head). */
  depth?: ArrayLike<number>; total?: ArrayLike<number>}

const FLOOR_NORMAL = .6, NEAR_MM = 9, SAMPLES = 12;

/** The ray test against the triangles of `surfaces` that have a corner nearer than `far` says. */
function occlusion(surfaces: DrawnSurface[], far: (x: number, y: number, z: number) => boolean, boundedSearch: boolean): CutSite['blocked'] {
  const tris: number[] = [], point = new THREE.Vector3();
  const addSurface = (s: DrawnSurface) => {
    const index = s.index, positions = s.positions, n = index ? index.length / 3 : positions.length / 9;
    const outside = (v: number) => far(positions[3 * v], positions[3 * v + 1], positions[3 * v + 2]);
    const append = (v: number) => tris.push(positions[3 * v], positions[3 * v + 1], positions[3 * v + 2]);
    for (let t = 0; t < n; t++) {
      const a = index ? index[3 * t] : 3 * t, b = index ? index[3 * t + 1] : 3 * t + 1, c = index ? index[3 * t + 2] : 3 * t + 2;
      if (outside(a) && outside(b) && outside(c)) continue;
      append(a); append(b); append(c);
    }
  };
  for (const s of surfaces) addSurface(s);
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
  return blocked;
}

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
  const blocked = occlusion([wall, ...others], (x, y, z) => lateral(x, y, z) > NEAR_MM + 4, boundedSearch);
  return {mouth: mouth.toArray() as Point3, floor, axis: up.toArray() as Point3, depthMm: Math.max(0, hi - lo), radiusMm: radius, blocked, boundedSearch};
}

const RIM_MM = .35, LINK_MM = 2.5, SPAN_MM = 52, THROUGH_MM = .25;
/** A narrow cut as a line: the wall's edge at the sheet it was cut through is followed from end to end of the cut nearest `near`, and at each
 * millimetre the deepest wall under the mouth is its floor. The view looks along the cut's own walls. */
export function cutLineOf(wall: DrawnSurface, others: DrawnSurface[], outward: Point3, near: Point3 | null): CutSite | null {
  const P = wall.positions, depth = wall.depth, total = wall.total;
  if (!depth || !total || !P.length) return null;
  const cells = new Map<string, {at: THREE.Vector3; n: number}>(), point = new THREE.Vector3();
  for (let v = 0; v < depth.length; v++) if (depth[v] <= RIM_MM) {
    point.fromArray(P, 3 * v);
    const key = `${Math.floor(point.x)},${Math.floor(point.y)},${Math.floor(point.z)}`, cell = cells.get(key);
    if (cell) { cell.at.add(point); cell.n++; } else cells.set(key, {at: point.clone(), n: 1});
  }
  const mouth = Array.from(cells.values(), c => c.at.divideScalar(c.n));
  if (mouth.length < 3) return null;
  // Distances along the mouth from one of its cells (the links are at most LINK_MM long).
  const walk = (start: number) => {
    const far = new Float64Array(mouth.length).fill(Infinity), back = new Int32Array(mouth.length).fill(-1), done = new Uint8Array(mouth.length), order: number[] = [];
    far[start] = 0;
    for (;;) {
      let at = -1;
      for (let i = 0; i < mouth.length; i++) if (!done[i] && far[i] < Infinity && (at < 0 || far[i] < far[at])) at = i;
      if (at < 0) return {far, back, last: order[order.length - 1]};
      done[at] = 1; order.push(at);
      for (let i = 0; i < mouth.length; i++) if (!done[i]) {
        const step = mouth[at].distanceTo(mouth[i]);
        if (step <= LINK_MM && far[at] + step < far[i]) { far[i] = far[at] + step; back[i] = at; }
      }
    }
  };
  let first = 0;
  if (near) { const n = new THREE.Vector3(...near); mouth.forEach((p, i) => { if (p.distanceToSquared(n) < mouth[first].distanceToSquared(n)) first = i; }); }
  const start = walk(first).last, {back, last} = walk(start), path: THREE.Vector3[] = [];
  for (let i = last; i >= 0; i = back[i]) path.push(mouth[i]);
  if (path.length < 3) return null;
  const smooth = path.map((p, i) => { const r = Math.min(2, i, path.length - 1 - i), sum = new THREE.Vector3(); for (let k = i - r; k <= i + r; k++) sum.add(path[k]); return sum.divideScalar(2 * r + 1); });
  // One station a millimetre.
  const stations: THREE.Vector3[] = [smooth[0].clone()];
  let lengthMm = 0, due = 1;
  for (let i = 1; i < smooth.length; i++) {
    const step = smooth[i].distanceTo(smooth[i - 1]);
    for (; due <= lengthMm + step; due++) stations.push(smooth[i - 1].clone().lerp(smooth[i], (due - lengthMm) / step));
    lengthMm += step;
  }
  const up = new THREE.Vector3(...outward).normalize(), offset = new THREE.Vector3(), tangent = new THREE.Vector3();
  const along = (i: number) => tangent.subVectors(stations[Math.min(stations.length - 1, i + 2)], stations[Math.max(0, i - 2)]).normalize();
  const found: {mouth: THREE.Vector3; floor: THREE.Vector3; depthMm: number; left: number}[] = [];
  for (let i = 0; i < stations.length; i++) {
    const s = stations[i], t = along(i).clone(), under: [number, number][] = [];
    let deepest = 0, left = Infinity;
    for (let v = 0; v < depth.length; v++) {
      offset.fromArray(P, 3 * v).sub(s);
      if (Math.abs(offset.dot(t)) > .75) continue;
      const down = -offset.dot(up);
      if (down < -.5 || down > 20 || offset.addScaledVector(up, down).length() > .75 + down) continue;
      under.push([v, down]); deepest = Math.max(deepest, down); left = Math.min(left, total[v] - depth[v]);
    }
    if (!under.length) continue;
    const floor = new THREE.Vector3(), low = under.filter(([, down]) => down > deepest - .4);
    for (const [v] of low) floor.add(point.fromArray(P, 3 * v).divideScalar(low.length));
    found.push({mouth: s, floor, depthMm: s.distanceTo(floor), left});
  }
  if (!found.length) return null;
  // The part in view: the whole cut, or as much of a long one as the picture still shows well, around the working end.
  let from = 0, to = found.length;
  if (near && found.length > SPAN_MM) {
    const n = new THREE.Vector3(...near);
    let at = 0; found.forEach((f, i) => { if (f.mouth.distanceToSquared(n) < found[at].mouth.distanceToSquared(n)) at = i; });
    from = Math.max(0, Math.min(at - SPAN_MM / 2, found.length - SPAN_MM)); to = from + SPAN_MM;
  }
  const seen = found.slice(from, to), axis = new THREE.Vector3();
  for (const f of seen) if (f.depthMm > 1) axis.add(f.mouth).sub(f.floor);
  if (axis.lengthSq() < 1e-6) axis.copy(up); axis.normalize();
  const centre = new THREE.Vector3(); for (const f of seen) centre.add(offset.copy(f.mouth).divideScalar(seen.length));
  let radius = 0; for (const f of seen) radius = Math.max(radius, f.mouth.distanceTo(centre));
  const floor: Point3[] = [], stride = Math.max(1, seen.length / 16);
  for (let i = 0; i < seen.length; i += stride) { const f = seen[Math.floor(i)]; floor.push(f.floor.clone().lerp(f.mouth, Math.min(.5, .3 / Math.max(.3, f.depthMm))).toArray() as Point3); }
  const steps = Math.max(2, Math.min(8, Math.round(lengthMm / 7)));
  const probes = Array.from({length: steps + 1}, (_, k) => found[Math.round(k * (found.length - 1) / steps)]).map(f => ({at: f.mouth.toArray() as Point3, depthMm: f.depthMm}));
  const depths = found.map(f => f.depthMm), reach = (radius + 6) ** 2;
  return {mouth: centre.toArray() as Point3, floor, axis: axis.toArray() as Point3, depthMm: Math.max(...depths), radiusMm: radius, boundedSearch: true,
    blocked: occlusion([wall, ...others], (x, y, z) => (x - centre.x) ** 2 + (y - centre.y) ** 2 + (z - centre.z) ** 2 > reach, true),
    line: {lengthMm, seenMm: lengthMm * seen.length / found.length, probes, depthMm: [Math.min(...depths), Math.max(...depths)], throughMm: lengthMm * found.filter(f => f.left <= THROUGH_MM).length / found.length,
      along: seen[seen.length - 1].mouth.clone().sub(seen[0].mouth).normalize().toArray() as Point3}};
}

type Attribute = Pick<THREE.BufferAttribute, 'array' | 'itemSize' | 'normalized'>;
export interface InspectionSurface {
  matrix: number[]; index: ArrayLike<number> | null; position: Attribute;
  normal?: Attribute; motion?: Attribute; posedNormal?: Attribute; depth?: Attribute; total?: Attribute;
}
/** `line`: the walls are of a cut through a sheet, to be followed along its mouth. */
export interface InspectionGeometry {bone?: boolean; line?: boolean; boundedSearch?: boolean; walls: InspectionSurface[]; others: InspectionSurface[]; outward: Point3}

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
    return {positions: out, index: s.index, normals, depth: s.depth?.array, total: s.total?.array};
  };
  const parts = geometry.walls.map(world);
  let surface = parts[0];
  if (parts.length > 1) {
    const positions=new Float64Array(parts.reduce((n,p)=>n+p.positions.length,0)),normals=new Float64Array(positions.length);
    const index=new Uint32Array(parts.reduce((n,p)=>n+(p.index?.length??0),0));
    const joined=(key:'depth'|'total')=>{
      if(parts.some(p=>!p[key]))return undefined;
      const all=new Float32Array(positions.length/3);let at=0;
      for(const p of parts){all.set(p[key]!,at);at+=p.positions.length/3;}
      return all;
    };
    let v=0,k=0;
    for(const p of parts){
      positions.set(p.positions,v);
      if(p.normals)normals.set(p.normals,v);
      if(p.index)for(let j=0;j<p.index.length;j++)index[k++]=v/3+p.index[j];
      v+=p.positions.length;
    }
    surface={positions,normals,index,depth:joined('depth'),total:joined('total')};
  }
  const others = geometry.others.map(world);
  return geometry.line && cutLineOf(surface, others, geometry.outward, near) || cutSiteOf(surface, others, geometry.outward, near, geometry.boundedSearch);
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
