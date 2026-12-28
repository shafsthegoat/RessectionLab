/** How cut brain is coloured without its labels (the unassisted display): one continuous rule from the registered scan's brightness at the cut.
 *
 * Evidence. `level` is the source scan's own intensity, windowed over the whole brain and interpolated at the undeformed place of the tissue, so it
 * moves with the tissue. That the bright end is drawn cream and the middle pinkish grey is a declared material prior: on a T1 image white matter is
 * bright and cortex darker, and that is how they look when cut. Tissue darker than cortex on the scan is drawn greyer, wetter and softer: also a prior.
 * No label, boundary or class enters. An abnormal area shows only as far as the scan shows it, and tissue of equal brightness looks the same.
 * Where nothing was acquired the level is `UNSCANNED`, between grey and white: unknown, not normal. */
import {WALL_TISSUE_SRGB} from './cavityTissue.ts';

const linear = (hex: string) => [1, 3, 5].map(i => { const c = parseInt(hex.slice(i, i + 2), 16) / 255; return c <= .04045 ? c / 12.92 : ((c + .055) / 1.055) ** 2.4; });
/** T1-dark tissue at the cut (oedema, tumour, gliosis and partly CSF look alike here): grey, a little yellow, translucent. */
export const SCAN_DARK_SRGB = '#a98f86';
export const UNSCANNED = .45;
/** Surfaces that exist only because a label does: in the unassisted display they take the scan's colour too. */
export const LABEL_ONLY_KINDS = new Set(['whiteMatter', 'tract', 'tumor']);
/** Levels between which the look goes from T1-dark to cortex, and from cortex to white matter. */
export const SCAN_DARK_EDGE = [0, .24] as const, SCAN_WHITE_EDGE = [.3, .66] as const;
/** What remains of the scan's own brightness in the drawn albedo, in stops over the whole window at contrast 1. */
export const SCAN_SHADE_STOPS = .5;
const smooth = (a: number, b: number, x: number) => { const t = Math.max(0, Math.min(1, (x - a) / (b - a))); return t * t * (3 - 2 * t); };

/** Weights of the three looks at a scan level: white-matter-like, cortex-like, T1-dark. */
export function scanTissueWeights(level: number): [white: number, grey: number, dark: number] {
  const white = smooth(...SCAN_WHITE_EDGE, level), dark = 1 - smooth(...SCAN_DARK_EDGE, level);
  return [white, 1 - white - dark, dark];
}
/** Linear albedo at a scan level (the shader's twin, for tests). */
export function scanTissueAlbedo(level: number, contrast = .9) {
  const w = scanTissueWeights(level), looks = [WALL_TISSUE_SRGB.white, WALL_TISSUE_SRGB.grey, SCAN_DARK_SRGB].map(linear);
  const gain = 2 ** (SCAN_SHADE_STOPS * (level - UNSCANNED) * contrast);
  return [0, 1, 2].map(c => gain * w.reduce((sum, x, i) => sum + x * looks[i][c], 0));
}

const f = (v: number) => v.toFixed(4), v3 = (hex: string) => `vec3(${linear(hex).map(f).join(',')})`;
/** `scanTissue(level, contrast, weights)`: linear albedo; `weights` in the wall's class order (white, grey, unused, T1-dark). */
export const SCAN_TISSUE_GLSL = `
#ifndef SCAN_TISSUE
#define SCAN_TISSUE
uniform bool uUnassisted;
vec3 scanTissue(float level,float contrast,out vec4 weights){
  float white=smoothstep(${f(SCAN_WHITE_EDGE[0])},${f(SCAN_WHITE_EDGE[1])},level),dark=1.-smoothstep(${f(SCAN_DARK_EDGE[0])},${f(SCAN_DARK_EDGE[1])},level);
  weights=vec4(white,1.-white-dark,0.,dark);
  return (white*${v3(WALL_TISSUE_SRGB.white)}+weights.y*${v3(WALL_TISSUE_SRGB.grey)}+dark*${v3(SCAN_DARK_SRGB)})*exp2(${f(SCAN_SHADE_STOPS)}*(level-${f(UNSCANNED)})*contrast);
}
#endif
`;
export const VESSEL_CUT_GLSL = v3(WALL_TISSUE_SRGB.vessel);
