/** Drawn surface versus engine material along rays (display audit; never an engine input).
 *
 * For each ray it finds the first surface the operative source scene DRAWS (with the GPU's
 * fragment discards reproduced on the CPU: the cavity clip on rest positions, the bone clip on
 * bound bone coordinates, the vacancy draw range, flap transforms and the brain-shift display
 * displacement) and the first cell of the same tissue group the engine's CURRENT occupancy holds.
 * Depths are measured along the ray in millimetres. Rows are summarised per drawn tissue. */
import * as THREE from 'three';
import {MeshBVH, acceleratedRaycast} from 'three-mesh-bvh';
import type {Affine, Shape3} from './coordinates';
import {sampleBrainShiftGrid, type BrainShiftGrid} from './brainShiftField.ts';
import {posedCutWallGeometry} from './cutBoundaryTransport.ts';
import {outsideVault, vacancyProbe, type CavityClip, type VacancyClip} from './operativeSourceScene.ts';

export type EngineGroup = 'scalp' | 'bone' | 'dura' | 'brain' | 'vessel';
export type DrawnTissue = 'scalp' | 'bone' | 'dura' | 'cortex' | 'cavity wall' | 'vessel';
export const DRAWN_GROUP: Record<DrawnTissue, EngineGroup> = {scalp: 'scalp', bone: 'bone', dura: 'dura', cortex: 'brain', 'cavity wall': 'brain', vessel: 'vessel'};
/** Agreement limits (mm) of the drawn-equals-engine gate. */
export const AUDIT_LIMIT_MM = {p95: 1, max: 1.5, behind: 1.5, front: 1.5};

/** Engine tissue group of a region (null: drawn by no source surface). */
export function engineGroup(region: {name: string; material: string}): EngineGroup | null {
  const name = region.name.toLowerCase();
  if (region.material === 'bone') return 'bone';
  if (region.material === 'membrane' || /dura/.test(name)) return 'dura';
  if (region.material === 'vessel') return 'vessel';
  if (/scalp|galea|subcutaneous|head tissue|skin/.test(name)) return 'scalp';
  if (['soft_tissue', 'tumor', 'functional_region'].includes(region.material)) return 'brain';
  return null;
}

/** The drawn tissue of a source-scene mesh, from its name and kind. */
export function drawnTissue(mesh: THREE.Object3D): DrawnTissue | null {
  const name = mesh.name, kind = String(mesh.userData.compartment ?? '');
  if (name === 'source-cavity-wall') return 'cavity wall';
  if (/vessel|lumen/.test(name)) return 'vessel';
  if (/skin|scalp/.test(name)) return 'scalp';
  if (/skull|:bone|drilled-wall/.test(name)) return 'bone';
  if (/dura/.test(name)) return 'dura';
  if (/pial|white|tumour|arachnoid/.test(name)) return 'cortex';
  return /diplo|bone/i.test(kind) ? 'bone' : null;
}

export interface AuditInputs {
  /** Pickable drawn meshes (visible, with their current geometry and draw range). */
  meshes: THREE.Mesh[];
  shape: Shape3; affine: Affine;
  /** Engine group by region id; rest labels and current occupancy (source cell + 1, 0 empty). */
  groups: ReadonlyMap<number, EngineGroup>; labels: ArrayLike<number>; occupancy: ArrayLike<number>;
  /** Meshes the brain-shift display moves, and its lattice. */
  shifted?: ReadonlySet<THREE.Mesh>; shift?: BrainShiftGrid | null;
}

export type Ray = {origin: THREE.Vector3; direction: THREE.Vector3; label?: string};
export type AuditRow = {label?: string; drawn: DrawnTissue | null; drawnMm: number | null; mesh: string | null;
  engineMm: number | null; offsetMm: number | null; firstEngineMm: number | null; firstEngineGroup: EngineGroup | null;
  materialBehind: boolean; lateralOnly: boolean; engineInFront: boolean};

const trees = new WeakMap<THREE.BufferGeometry, {tree: MeshBVH; index: unknown; indexVersion: number;
  position: unknown; positionVersion: number; count: number}>();
/** Raycast through a bounding volume hierarchy of the geometry as drawn (its index and draw range). */
function raycastAccelerated(mesh: THREE.Mesh, caster: THREE.Raycaster, hits: THREE.Intersection[]) {
  const geometry = mesh.geometry as THREE.BufferGeometry & {boundsTree?: MeshBVH};
  const index = geometry.getIndex(), position = geometry.getAttribute('position') as THREE.BufferAttribute, cached = trees.get(geometry);
  if (!cached || cached.index !== index || cached.indexVersion !== (index?.version ?? 0) || cached.count !== geometry.drawRange.count ||
      cached.position !== position || cached.positionVersion !== position.version) {
    const tree = new MeshBVH(geometry, {indirect: true});
    trees.set(geometry, {tree, index, indexVersion: index?.version ?? 0, position, positionVersion: position.version, count: geometry.drawRange.count});
  }
  const previousTree = geometry.boundsTree;
  geometry.boundsTree = trees.get(geometry)!.tree;
  try { acceleratedRaycast.call(mesh, caster, hits); } finally {
    if (previousTree) geometry.boundsTree = previousTree;
    else delete geometry.boundsTree;
  }
}

const displaced = new WeakMap<THREE.Mesh, {grid: BrainShiftGrid; geometry: THREE.BufferGeometry; source: THREE.BufferGeometry}>();

function shiftedGeometry(mesh: THREE.Mesh, grid: BrainShiftGrid) {
  const cached = displaced.get(mesh);
  if (cached && cached.grid === grid && cached.source === mesh.geometry) return cached.geometry;
  const source = mesh.geometry, from = source.getAttribute('position');
  const geometry = new THREE.BufferGeometry();
  geometry.setIndex(source.getIndex());
  geometry.setDrawRange(source.drawRange.start, source.drawRange.count);
  const to = new Float32Array(from.count * 3), p = new THREE.Vector3(), d = new THREE.Vector3();
  for (let i = 0; i < from.count; i++) {
    p.fromBufferAttribute(from, i);
    p.add(sampleBrainShiftGrid(grid, p, d));
    to[3 * i] = p.x; to[3 * i + 1] = p.y; to[3 * i + 2] = p.z;
  }
  geometry.setAttribute('position', new THREE.BufferAttribute(to, 3));
  geometry.computeBoundingSphere();
  geometry.computeBoundingBox();
  displaced.set(mesh, {grid, geometry, source});
  return geometry;
}

/** Whether the GPU discards the fragment of this hit: the cavity or bone clip (rest or bound
 * position) or the vacancy clip (displayed position, gated by removed owners). */
function discarded(mesh: THREE.Mesh, hit: THREE.Intersection) {
  if (!hit.face || !hit.barycoord) return false;
  const {a, b, c} = hit.face, bary = hit.barycoord;
  // The cavity wall is drawn only under the pia (its per-fragment keep value).
  const keep = mesh.geometry.getAttribute('cavityKeep') as THREE.BufferAttribute | undefined;
  if (keep && keep.getX(a) * bary.x + keep.getX(b) * bary.y + keep.getX(c) * bary.z < 0) return true;
  if (outsideVault(mesh, hit)) return true;
  const clip = mesh.userData.removalClip as CavityClip | undefined;
  if (clip?.field) {
    const source = mesh.geometry.getAttribute('sourceBoneVoxel') ?? mesh.geometry.getAttribute('sourcePialVoxel') ?? mesh.geometry.getAttribute('position');
    const rest = THREE.Triangle.getInterpolatedAttribute(source as THREE.BufferAttribute, a, b, c, bary, new THREE.Vector3());
    const normal = mesh.userData.cavityProbe ? THREE.Triangle.getInterpolatedAttribute(mesh.geometry.getAttribute('normal') as THREE.BufferAttribute, a, b, c, bary, new THREE.Vector3()).normalize().toArray() : undefined;
    if (clip.removed(rest.toArray(), normal, mesh.userData.cavityLevelScale ?? 1)) return true;
  }
  const vacancy = mesh.userData.vacancyClip as VacancyClip | undefined;
  if (vacancy && mesh.userData.underPia) {
    const rest = THREE.Triangle.getInterpolatedAttribute(mesh.geometry.getAttribute('position') as THREE.BufferAttribute, a, b, c, bary, new THREE.Vector3());
    if (vacancy.hiddenUnderPia(rest.toArray())) return true;
  }
  if (vacancy?.field && mesh.userData.vacancyDiscard !== false) {
    const shown = mesh.worldToLocal(hit.point.clone());
    const rest = THREE.Triangle.getInterpolatedAttribute(mesh.geometry.getAttribute('position') as THREE.BufferAttribute, a, b, c, bary, new THREE.Vector3());
    if (vacancy.removed(rest.toArray(), vacancyProbe(shown, mesh.geometry, hit.face, bary))) return true;
  }
  return false;
}

/** First drawn surface along the ray, after every display discard. */
export function firstDrawn(inputs: AuditInputs, ray: Ray, far = 200) {
  const caster = new THREE.Raycaster(ray.origin, ray.direction, 0, far);
  const hits: THREE.Intersection[] = [];
  for (const mesh of inputs.meshes) {
    const tissue = drawnTissue(mesh);
    if (!tissue) continue;
    const material = mesh.material as THREE.Material;
    const side = material.side;
    material.side = THREE.DoubleSide;
    const grid = inputs.shift && inputs.shifted?.has(mesh) && !mesh.userData.sharedPialBoundary ? inputs.shift : null;
    const original = mesh.geometry;
    mesh.geometry = posedCutWallGeometry(original) ?? (grid ? shiftedGeometry(mesh, grid) : original);
    try { raycastAccelerated(mesh, caster, hits); } finally { mesh.geometry = original; material.side = side; }
  }
  hits.sort((p, q) => p.distance - q.distance);
  for (const hit of hits) {
    const mesh = hit.object as THREE.Mesh;
    if (discarded(mesh, hit)) continue;
    return {distance: hit.distance, tissue: drawnTissue(mesh)!, mesh: mesh.name};
  }
  return null;
}

/** Depth of the first engine-occupied cell of each group along the ray (march at `step` mm). */
export function firstEngine(inputs: AuditInputs, ray: Ray, far = 200, step = 0.05) {
  const inverse = new THREE.Matrix4().set(...(inputs.affine.flat() as Parameters<THREE.Matrix4['set']>)).invert();
  const [nx, ny, nz] = inputs.shape;
  const out = new Map<EngineGroup, number>();
  let first: {mm: number; group: EngineGroup} | null = null;
  const p = new THREE.Vector3();
  for (let t = 0; t <= far; t += step) {
    p.copy(ray.direction).multiplyScalar(t).add(ray.origin).applyMatrix4(inverse);
    const x = Math.round(p.x), y = Math.round(p.y), z = Math.round(p.z);
    if (x < 0 || y < 0 || z < 0 || x >= nx || y >= ny || z >= nz) continue;
    const occupant = inputs.occupancy[(x * ny + y) * nz + z];
    if (!occupant) continue;
    const group = inputs.groups.get(inputs.labels[occupant - 1]);
    if (!group) continue;
    if (!first) first = {mm: t, group};
    if (!out.has(group)) out.set(group, t);
    if (out.size === 5) break;
  }
  return {byGroup: out, first};
}

/** Engine material of a group between two depths along the ray. */
function engineBetween(inputs: AuditInputs, ray: Ray, group: EngineGroup, from: number, to: number, step = 0.05) {
  const inverse = new THREE.Matrix4().set(...(inputs.affine.flat() as Parameters<THREE.Matrix4['set']>)).invert();
  const [nx, ny, nz] = inputs.shape, p = new THREE.Vector3();
  for (let t = Math.max(0, from); t <= to; t += step) {
    p.copy(ray.direction).multiplyScalar(t).add(ray.origin).applyMatrix4(inverse);
    const x = Math.round(p.x), y = Math.round(p.y), z = Math.round(p.z);
    if (x < 0 || y < 0 || z < 0 || x >= nx || y >= ny || z >= nz) continue;
    const occupant = inputs.occupancy[(x * ny + y) * nz + z];
    if (occupant && inputs.groups.get(inputs.labels[occupant - 1]) === group) return true;
  }
  return false;
}

/** Engine material of a group in a cell whose cube lies within `reach` mm of a RAS point. */
function engineNear(inputs: AuditInputs, point: THREE.Vector3, group: EngineGroup, reach: number) {
  const inverse = new THREE.Matrix4().set(...(inputs.affine.flat() as Parameters<THREE.Matrix4['set']>)).invert();
  const p = point.clone().applyMatrix4(inverse), [nx, ny, nz] = inputs.shape;
  for (let dx = -1; dx <= 1; dx++) for (let dy = -1; dy <= 1; dy++) for (let dz = -1; dz <= 1; dz++) {
    const x = Math.round(p.x) + dx, y = Math.round(p.y) + dy, z = Math.round(p.z) + dz;
    if (x < 0 || y < 0 || z < 0 || x >= nx || y >= ny || z >= nz) continue;
    const gap = Math.hypot(Math.max(0, Math.abs(p.x - x) - .5), Math.max(0, Math.abs(p.y - y) - .5), Math.max(0, Math.abs(p.z - z) - .5));
    const occupant = inputs.occupancy[(x * ny + y) * nz + z];
    if (gap <= reach && occupant && inputs.groups.get(inputs.labels[occupant - 1]) === group) return true;
  }
  return false;
}

export function auditRay(inputs: AuditInputs, ray: Ray, far = 200): AuditRow {
  const drawn = firstDrawn(inputs, ray, far);
  const engine = firstEngine(inputs, ray, far);
  const group = drawn ? DRAWN_GROUP[drawn.tissue] : null;
  const engineMm = group ? engine.byGroup.get(group) ?? null : null;
  const offsetMm = drawn && engineMm !== null ? drawn.distance - engineMm : null;
  // Material of the drawn tissue just behind (or at) the drawn surface; the half-cell tolerance
  // covers a surface lying on the far face of its first cell.
  const materialBehind = !!drawn && engineBetween(inputs, ray, group!, drawn.distance - AUDIT_LIMIT_MM.behind, drawn.distance + AUDIT_LIMIT_MM.behind);
  // A wall grazed by the ray may lie up to half a cell inside the removed cell (the display's
  // half-cell contract): its material is beside the hit, not behind it. Counted separately.
  const lateralOnly = !!drawn && !materialBehind && engineNear(inputs, ray.origin.clone().addScaledVector(ray.direction, drawn.distance), group!, 0.5);
  const engineInFront = !!engine.first && (!drawn || engine.first.mm < drawn.distance - AUDIT_LIMIT_MM.front);
  return {label: ray.label, drawn: drawn?.tissue ?? null, drawnMm: drawn?.distance ?? null, mesh: drawn?.mesh ?? null, engineMm, offsetMm,
    firstEngineMm: engine.first?.mm ?? null, firstEngineGroup: engine.first?.group ?? null, materialBehind: materialBehind || lateralOnly, lateralOnly, engineInFront};
}

const quantile = (sorted: number[], q: number) => sorted.length ? sorted[Math.min(sorted.length - 1, Math.max(0, Math.ceil(q * sorted.length) - 1))] : null;

/** Per drawn tissue: count, signed median offset, |offset| median, p95 and max (grazed walls with
 * material only beside the hit excluded and counted as `lateralOnly`), and gate failures. */
export function summarizeAudit(rows: readonly AuditRow[]) {
  const out: Record<string, {rays: number; signedMedianMm: number | null; medianMm: number | null; p95Mm: number | null; maxMm: number | null;
    noMaterialBehind: number; lateralOnly: number; engineInFront: number; noEngineGroup: number}> = {};
  const tissues = [...new Set(rows.map(r => r.drawn ?? 'nothing drawn'))];
  for (const tissue of tissues) {
    const own = rows.filter(r => (r.drawn ?? 'nothing drawn') === tissue);
    // A grazed wall's offset along the ray measures the grazing angle, not misregistration.
    const offsets = own.filter(r => !r.lateralOnly).map(r => r.offsetMm).filter((v): v is number => v !== null);
    const absolute = offsets.map(Math.abs).sort((a, b) => a - b), signed = [...offsets].sort((a, b) => a - b);
    const round = (v: number | null) => v === null ? null : Math.round(v * 100) / 100;
    out[tissue] = {rays: own.length, signedMedianMm: round(quantile(signed, .5)), medianMm: round(quantile(absolute, .5)),
      p95Mm: round(quantile(absolute, .95)), maxMm: round(absolute.at(-1) ?? null),
      noMaterialBehind: own.filter(r => r.drawn && !r.materialBehind).length, lateralOnly: own.filter(r => r.lateralOnly).length, engineInFront: own.filter(r => r.engineInFront).length,
      noEngineGroup: own.filter(r => r.drawn && r.engineMm === null).length};
  }
  return out;
}

/** A grid of parallel rays (spacing mm) over the points of a disc in the plane normal to `axis`,
 * starting `standoff` mm outside along the axis and travelling inward. `keep` selects plane points. */
export function rayGrid(centre: THREE.Vector3, axis: THREE.Vector3, radius: number, spacing: number, standoff: number,
  keep: (point: THREE.Vector3) => boolean = () => true, direction?: THREE.Vector3): Ray[] {
  const n = axis.clone().normalize();
  const reference = Math.abs(n.z) > .9 ? new THREE.Vector3(1, 0, 0) : new THREE.Vector3(0, 0, 1);
  const u = reference.clone().cross(n).normalize(), v = n.clone().cross(u);
  const travel = (direction ?? n.clone().negate()).clone().normalize();
  const rays: Ray[] = [];
  for (let i = -radius; i <= radius + 1e-9; i += spacing) for (let j = -radius; j <= radius + 1e-9; j += spacing) {
    if (i * i + j * j > radius * radius) continue;
    const point = centre.clone().addScaledVector(u, i).addScaledVector(v, j);
    if (!keep(point)) continue;
    rays.push({origin: point.clone().addScaledVector(travel, -standoff), direction: travel.clone(), label: `${i.toFixed(1)},${j.toFixed(1)}`});
  }
  return rays;
}
