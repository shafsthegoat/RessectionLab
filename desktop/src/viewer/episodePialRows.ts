import {sharedPialMoves, type SourcePialBoundaryView, type SourceSurface} from '../operative-source-surfaces.ts';

export type EpisodePialPacket = SourcePialBoundaryView & {
  episodeRows?: {data: Uint32Array; sparse: boolean; revision: number; ranges?: Uint32Array; base?: number};
};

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
