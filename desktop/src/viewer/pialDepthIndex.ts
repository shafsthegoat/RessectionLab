import {Box3, BufferAttribute, BufferGeometry, Vector3} from 'three';
import {MeshBVH, type ShapecastCallbacks} from 'three-mesh-bvh';

// Tolerance for equidistant triangles, in squared voxel units. Barycentric weights
// below this tolerance are on an edge or vertex of a source triangle.
const TIE = 1e-8;
type Face = {id: number; distance2: number; side: number; feature: number};

/** Local signed distance to the registered rest-space pia. Returns null where
 * the closest feature cannot establish a side, including open edges and vertices. */
export class PialDepthIndex {
  private readonly tree: MeshBVH;
  private readonly normals: Float32Array;
  private readonly triangles: Uint32Array;
  private readonly point = new Vector3();
  private readonly closest = new Vector3();
  private readonly normal = new Vector3();
  private readonly reference = new Vector3();
  private readonly bary = new Vector3();
  private distance2 = Infinity;
  private readonly faces: Face[] = [];

  constructor(positions: Float32Array, normals: Float32Array, triangles: Uint32Array) {
    this.normals = normals;
    this.triangles = triangles;
    const geometry = new BufferGeometry();
    geometry.setAttribute('position', new BufferAttribute(positions, 3));
    geometry.setIndex(new BufferAttribute(triangles, 1));
    // The index belongs to the source asset. BVH partitioning must leave it intact.
    this.tree = new MeshBVH(geometry, {indirect: true});
  }

  /** Candidate faces for a local rim, in pristine source order. */
  inBox(lo:number[],hi:number[]){
    const box=new Box3(new Vector3(...lo),new Vector3(...hi));
    const faces:number[]=[],vertices=new Set<number>();
    this.tree.shapecast({intersectsBounds:b=>b.intersectsBox(box),intersectsTriangle:(_,id)=>{
      faces.push(id);
      for(let i=0;i<3;i++)vertices.add(this.triangles[id*3+i]);
      return false;
    }});
    return {vertices:Uint32Array.from(vertices).sort(),faces:Uint32Array.from(faces).sort()};
  }

  private readonly search: ShapecastCallbacks = {
    boundsTraverseOrder: box => box.clampPoint(this.point, this.closest).distanceToSquared(this.point),
    intersectsBounds: (_box, _leaf, score) => score === undefined || score <= this.distance2 + TIE,
    intersectsTriangle: (triangle, id) => {
      triangle.closestPointToPoint(this.point, this.closest);
      const distance2 = this.closest.distanceToSquared(this.point);
      if (!Number.isFinite(distance2) || distance2 > this.distance2 + TIE) return false;
      triangle.getNormal(this.normal);
      if (this.normal.lengthSq() < .5 || !triangle.getBarycoord(this.closest, this.bary)) return false;
      if (distance2 < this.distance2 - TIE) this.faces.length = 0;
      this.distance2 = Math.min(this.distance2, distance2);
      // Orient the geometric face by the retained source vertex normals. This
      // works in the same voxel frame even when the affine reverses handedness.
      const {normals, triangles} = this;
      const a = 3 * triangles[3 * id], b = 3 * triangles[3 * id + 1], c = 3 * triangles[3 * id + 2];
      const {x, y, z} = this.bary;
      this.reference.set(x * normals[a] + y * normals[b] + z * normals[c],
        x * normals[a + 1] + y * normals[b + 1] + z * normals[c + 1],
        x * normals[a + 2] + y * normals[b + 2] + z * normals[c + 2]);
      const orientation = this.normal.dot(this.reference);
      const side = Math.abs(orientation) < TIE ? 0 :
        Math.sign(this.closest.sub(this.point).dot(this.normal)) * Math.sign(orientation);
      const feature = (x > TIE ? 1 : 0) | (y > TIE ? 2 : 0) | (z > TIE ? 4 : 0);
      this.faces.push({id, distance2, side, feature});
      return false;
    },
  };

  /** The registered triangle nearest to a point within `reach` (its id and the barycentric weights of the closest
   * point), or null. The material band carries its pial part by these weights (`materialBoundaryDisplay.ts`). */
  nearestFace(x: number, y: number, z: number, reach: number): {face: number; bary: [number, number, number]} | null {
    this.point.set(x, y, z);
    const hit = this.tree.closestPointToPoint(this.point, {point: new Vector3(), distance: 0, faceIndex: -1}, 0, reach);
    if (!hit) return null;
    const t = this.triangles, f = hit.faceIndex, geometry = this.tree.geometry.getAttribute('position');
    const a = new Vector3().fromBufferAttribute(geometry, t[3 * f]), b = new Vector3().fromBufferAttribute(geometry, t[3 * f + 1]),
      c = new Vector3().fromBufferAttribute(geometry, t[3 * f + 2]);
    const v0 = b.sub(a), v1 = c.sub(a), v2 = hit.point.clone().sub(a);
    const d00 = v0.dot(v0), d01 = v0.dot(v1), d11 = v1.dot(v1), d20 = v2.dot(v0), d21 = v2.dot(v1), den = d00 * d11 - d01 * d01;
    if (Math.abs(den) < 1e-20) return {face: f, bary: [1, 0, 0]};
    const v = (d11 * d20 - d01 * d21) / den, w = (d00 * d21 - d01 * d20) / den;
    return {face: f, bary: [1 - v - w, v, w]};
  }

  depth(x: number, y: number, z: number, reach: number): number | null {
    const reach2 = reach * reach;
    this.point.set(x, y, z);
    this.distance2 = reach2;
    this.faces.length = 0;
    this.tree.shapecast(this.search);
    const faces = this.faces.filter(face => face.distance2 <= Math.min(this.distance2 + TIE, reach2));
    if (!faces.length) return null;
    if (this.distance2 < TIE * TIE) return 0;
    // A consistent side with a stable source-id tie break. Opposing sheets
    // at the same distance do not supply a signed measurement.
    const first = faces.reduce((a, b) => a.id < b.id ? a : b);
    if (!first.side || faces.some(face => face.side !== first.side)) return null;
    if (first.feature !== 7 && !this.closedFeature(first, faces)) return null;
    return first.side * Math.sqrt(this.distance2);
  }

  /** All incident nondegenerate faces tie at the closest edge or vertex. An
   * open or non-manifold feature leaves the existing vertex probe in charge. */
  private closedFeature(first: Face, faces: Face[]) {
    const ids = (face: Face) => this.triangles.subarray(3 * face.id, 3 * face.id + 3);
    const feature = ids(first).filter((_id, k) => first.feature & (1 << k));
    if (feature.length === 2) {
      const paired = faces.filter(face => feature.every(id => ids(face).includes(id)));
      return paired.length === 2 && ids(paired[0]).some(id => !ids(paired[1]).includes(id));
    }
    if (feature.length !== 1) return false;
    const links = new Map<number, number[]>();
    const connect = (from: number, to: number) => {
      const adjacent = links.get(from);
      if (adjacent) adjacent.push(to); else links.set(from, [to]);
    };
    for (const face of faces) {
      const attached = ids(face);
      if (!attached.includes(feature[0])) continue;
      const [a, b] = attached.filter(id => id !== feature[0]);
      connect(a, b);
      connect(b, a);
    }
    if (links.size < 3 || [...links.values()].some(adjoining => adjoining.length !== 2 || adjoining[0] === adjoining[1])) return false;
    const start = links.keys().next().value!;
    let from = start, at = links.get(start)![0], count = 1;
    while (at !== start && count < links.size) {
      const [a, b] = links.get(at)!;
      const next = a === from ? b : a;
      from = at;
      at = next;
      count++;
    }
    return at === start && count === links.size;
  }
}
