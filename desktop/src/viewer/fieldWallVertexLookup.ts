/** A remesh may reorder vertices. Match all three Float32 words, including
 * after a hash collision, before reusing any value from the previous chunk. */
export function previousWallVertex(positions: Float32Array, previous: Float32Array) {
  const words = (p: Float32Array) => new Uint32Array(p.buffer, p.byteOffset, p.length);
  const old = words(previous), current = words(positions);
  const head = new Map<number, number>(), next = new Int32Array(previous.length / 3);
  const key = (p: Uint32Array, i: number) =>
    Math.imul(p[i], 73856093) ^ Math.imul(p[i + 1], 19349663) ^ Math.imul(p[i + 2], 83492791);
  for (let i = 0; i < next.length; i++) {
    const hash = key(old, 3 * i);
    next[i] = head.get(hash) ?? -1;
    head.set(hash, i);
  }
  return (v: number) => {
    const i = 3 * v;
    for (let j = head.get(key(current, i)) ?? -1; j >= 0; j = next[j]) {
      const k = 3 * j;
      if (old[k] === current[i] && old[k + 1] === current[i + 1] && old[k + 2] === current[i + 2]) return j;
    }
    return -1;
  };
}
