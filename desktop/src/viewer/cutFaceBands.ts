/** Where the layers of a cut face lie. Without three.js, for the worker that builds the cut faces (`nativeHeadBand.ts`) as well as for
 * the materials that draw them (`sourceCutFace.ts`). */
export type CutFaceKind = 'bone' | 'scalp' | 'dura';

/** Band edges (mm from the top of the face) for a face `total` mm deep. */
export function cutFaceBands(kind: CutFaceKind, total: number) {
  const d = Math.max(0, total);
  if (kind === 'bone') {
    // Outer table about a third, inner table about a fifth of the vault, within adult ranges.
    let outer = Math.min(2.2, Math.max(0.8, 0.32 * d)), inner = Math.min(1.5, Math.max(0.6, 0.2 * d));
    if (outer + inner > 0.85 * d) { const s = (0.85 * d) / (outer + inner); outer *= s; inner *= s; }
    return {outer, inner: d - inner};
  }
  if (kind === 'scalp') {
    // Skin (epidermis and dermis), subcutaneous fat, galea, loose areolar tissue and pericranium.
    const dermis = Math.min(2.2, Math.max(0.6, 0.3 * d));
    const deep = Math.min(1.6, Math.max(0.5, 0.22 * d));
    return {outer: Math.min(dermis, 0.5 * d), inner: Math.max(d - deep, 0.6 * d)};
  }
  return {outer: d, inner: d};
}
