/** A positive distance in the next tissue says that the cutter stopped there.
 * It cannot cap an opening in a layer whose last physical sample is gone.
 * Continue only on the inner side, as far as the registered sheet and its
 * interpolation stencil. Never cross a retained sample or change the roof. */
export function terminateThroughColumn(uncut: Float32Array, height: Float32Array,
    start: number, stride: number, inner: number, sign: number, floor: number, n: number, spacingMm: number, half: number) {
  const end = uncut[start + inner * stride];
  if (end >= 0) return;
  for (let k=inner-sign; k>=0 && k<height.length && height[k]>=floor-1.5/n; k-=sign) {
    const q = start + k * stride;
    // Cap distance at the field radius. Keep measured negative distances,
    // including the signed shape of an oblique tool crossing both tables.
    const toFace = (height[k]-height[inner]+.5/n)*spacingMm;
    if (uncut[q] >= 0) uncut[q] = Math.max(-half, Math.min(end, toFace));
  }
}
