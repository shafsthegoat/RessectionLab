import {sharedPialMoves, type SourcePialBoundaryView, type SourceSurface} from '../operative-source-surfaces.ts';
import {Box3, Sphere, Vector3, BufferAttribute} from 'three';
import {updateIndexedVertexNormals} from './surfaceNormals.ts';

export type EpisodePialPacket = SourcePialBoundaryView & {
  episodeRows?: {data: Uint32Array; sparse: boolean; revision: number; ranges?: Uint32Array; base?: number};
};
export type EpisodePialSource = {positions: Float32Array; normals: Float32Array; triangles: Uint32Array;
  digests: SourceSurface['sourceDigests']};
export type EpisodePialRequest = {type: 'pial-init'; source: EpisodePialSource}
  | {type: 'pial'; seq: number; packet: EpisodePialPacket};
export type EpisodePialResult = ReturnType<typeof prepareEpisodePia>;

/** The full projection and bounds for source-motion work that is too large for an in-frame edit. */
export function prepareEpisodePia(packet: EpisodePialPacket, source: EpisodePialSource) {
  const moves = episodePialMoves(packet, source.positions, source.digests);
  const positions = source.positions.slice(), normals = source.normals.slice();
  if (moves?.indices.length) {
    for (let i = 0; i < moves.indices.length; i++) {
      const to = 3 * moves.indices[i], from = 3 * i;
      positions[to] = moves.positions[from];
      positions[to + 1] = moves.positions[from + 1];
      positions[to + 2] = moves.positions[from + 2];
    }
    updateIndexedVertexNormals(positions, source.triangles, normals);
  }
  const attribute = new BufferAttribute(positions, 3);
  const box = new Box3().setFromBufferAttribute(attribute), sphere = new Sphere();
  const centre = box.getCenter(sphere.center), point = new Vector3();
  let radius2 = 0;
  for (let v = 0; v < attribute.count; v++)
    radius2 = Math.max(radius2, centre.distanceToSquared(point.fromBufferAttribute(attribute, v)));
  return {positions, normals, moved: moves?.indices ?? new Uint32Array(), valid: !!moves,
    min: box.min.toArray(), max: box.max.toArray(), centre: centre.toArray(), radius: Math.sqrt(radius2)};
}

/** Worker preparation is reserved for whole projections, skipped bases and large range edits. */
export function largeEpisodePialEdit(prior: EpisodePialPacket | undefined, next: EpisodePialPacket) {
  const a = prior?.episodeRows, b = next.episodeRows;
  if (!b || b.data.length < 4096 * 4) return false;
  if (!a || !b.ranges || b.base !== a.revision || b.data.length !== a.data.length || a.sparse || b.sparse) return true;
  let changed = 0;
  for (let i = 1; i < b.ranges.length; i += 2) changed += b.ranges[i];
  return changed > 1024;
}

/** Stable episode rows overlay the authenticated opening packet. Other rows of that packet still apply. */
export function episodePialMoves(packet: EpisodePialPacket, rest: Float32Array, digests: SourceSurface['sourceDigests']) {
  const packed = packet.episodeRows;
  if (!packed) return sharedPialMoves(packet, rest, digests);
  if (packet.schema !== 'resectionlab.source-pial-boundary.v1' || !digests ||
    packet.positionsSha256 !== digests.positions || packet.trianglesSha256 !== digests.triangles ||
    packet.ownersSha256 !== digests.ownerCells) return null;
  const start = packed.sparse ? null : sharedPialMoves(packet, rest, digests);
  const {data} = packed, count = data.length / 4;
  const xyz = new Float32Array(data.buffer, data.byteOffset, data.length);
  // The engine starts with ascending IDs, then appends out-of-band vertices. Preserve overlay order on ties.
  let ordered = true;
  for (let i = 4; i < data.length; i += 4) if (data[i - 4] >= data[i]) { ordered = false; break; }
  const order = ordered ? null : Uint32Array.from({length: count}, (_, i) => i * 4).sort((a, b) => data[a] - data[b]);
  const indices = new Uint32Array(count + (start?.indices.length ?? 0));
  const positions = new Float32Array(indices.length * 3);
  let i = 0, j = 0, out = 0;
  while (i < count || (start && j < start.indices.length)) {
    let row = order ? order[i] : 4 * i;
    const liveId = i < count ? data[row] : Infinity;
    const baseId = start && j < start.indices.length ? start.indices[j] : Infinity;
    let x: number, y: number, z: number;
    if (liveId <= baseId) {
      if (liveId === baseId) j++;
      while (++i < count && data[order ? order[i] : 4 * i] === liveId) row = order ? order[i] : 4 * i;
      x = xyz[row + 1]; y = xyz[row + 2]; z = xyz[row + 3];
      if (3 * liveId >= rest.length || !Number.isFinite(x) || !Number.isFinite(y) || !Number.isFinite(z)) return null;
    } else {
      x = start!.positions[3 * j]; y = start!.positions[3 * j + 1]; z = start!.positions[3 * j + 2];
      j++;
    }
    indices[out] = Math.min(liveId, baseId);
    positions[3 * out] = x; positions[3 * out + 1] = y; positions[3 * out + 2] = z;
    out++;
  }
  return {indices: indices.subarray(0, out), positions: positions.subarray(0, 3 * out)};
}

/** A range edit can go straight into the resident target when its exact base and vertex layout are drawn. */
export function updateEpisodePialRanges(target: Float32Array, prior: EpisodePialPacket, next: EpisodePialPacket) {
  const a = prior.episodeRows, b = next.episodeRows;
  if (!a || !b?.ranges || b.base !== a.revision || a.sparse || b.sparse || a.data.length !== b.data.length ||
    prior.positionsSha256 !== next.positionsSha256 || prior.trianglesSha256 !== next.trianglesSha256 ||
    prior.ownersSha256 !== next.ownersSha256 || prior.positionsByVertexLE !== next.positionsByVertexLE) return null;
  const {data, ranges} = b, xyz = new Float32Array(data.buffer, data.byteOffset, data.length);
  const changed: number[] = [];
  for (let i = 0; i < ranges.length; i += 2) {
    for (let row = ranges[i] * 4, end = row + ranges[i + 1] * 4; row < end; row += 4) {
      const vertex = data[row];
      if (vertex !== a.data[row] || 3 * vertex >= target.length ||
        !Number.isFinite(xyz[row + 1]) || !Number.isFinite(xyz[row + 2]) || !Number.isFinite(xyz[row + 3])) return null;
    }
  }
  for (let i = 0; i < ranges.length; i += 2) {
    for (let row = ranges[i] * 4, end = row + ranges[i + 1] * 4; row < end; row += 4) {
      const vertex = data[row], pos = 3 * vertex;
      if (target[pos] === xyz[row + 1] && target[pos + 1] === xyz[row + 2] && target[pos + 2] === xyz[row + 3]) continue;
      target[pos] = xyz[row + 1]; target[pos + 1] = xyz[row + 2]; target[pos + 2] = xyz[row + 3];
      changed.push(vertex);
    }
  }
  return changed;
}
