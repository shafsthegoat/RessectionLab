/** Appearance of the resection cavity wall seen down the microscope (display only).
 *
 * - Depth: the rim shadows the floor and the coaxial lamp falls off, so the wall darkens with depth
 *   below the cavity mouth (`cavityDepth`, mm along the exterior normal).
 * - Wet, slightly irregular parenchyma: a fine normal perturbation in rest coordinates breaks up flat
 *   facets and the specular highlight of the microscope lamp.
 * - Bleeding from the engine's ooze cells: an active site is a small glistening red spot feeding a thin
 *   streak down the wall along gravity (`bloodFilm`); a stopped (coagulated) site is a small dull
 *   dark-brown patch (`clotFilm`). Nothing is drawn where the engine reports no site. */
import * as THREE from 'three';

export type OozeSite = {point: readonly number[]; active: boolean; rate: number};

/** Darkening at depth: fraction of the rim brightness kept at and beyond `CAVITY_DEPTH_FALLOFF_MM`. */
export const CAVITY_FLOOR_BRIGHTNESS = .42;
export const CAVITY_DEPTH_FALLOFF_MM = 7;
/** Streak geometry (mm): spot radius, streak half-width and the length over which a streak thins out. */
export const OOZE_SPOT_MM = .45, OOZE_STREAK_HALF_WIDTH_MM = .28, OOZE_STREAK_LENGTH_MM = 4.5, CLOT_PATCH_MM = .6;

/** Depth of each vertex below the highest wall vertex along `outward` (voxel units, spacing `mm`). */
export function cavityDepths(positions: Float32Array, outward: readonly number[], mm = 1) {
  const count = positions.length / 3, h = new Float32Array(count);
  let top = -Infinity;
  for (let v = 0; v < count; v++) { h[v] = positions[3 * v] * outward[0] + positions[3 * v + 1] * outward[1] + positions[3 * v + 2] * outward[2]; top = Math.max(top, h[v]); }
  for (let v = 0; v < count; v++) h[v] = (top - h[v]) * mm;
  return h;
}

/** Blood and clot films on wall vertices from ooze sites (voxel units; `down` is gravity in voxel space). */
export function bleedingFilms(positions: Float32Array, sites: readonly OozeSite[], down: readonly number[], mm = 1) {
  const count = positions.length / 3, blood = new Float32Array(count), clot = new Float32Array(count);
  if (!sites.length) return {blood, clot};
  const g = new THREE.Vector3(...down).normalize();
  const reach = (OOZE_STREAK_LENGTH_MM * 2 + 1) / mm, cell = Math.max(reach, 2);
  const buckets = new Map<string, number[]>();
  const key = (p: readonly number[]) => p.map(v => Math.floor(v / cell)).join(',');
  sites.forEach((s, i) => { const k = key(s.point); (buckets.get(k) ?? buckets.set(k, []).get(k)!).push(i); });
  const d = new THREE.Vector3();
  for (let v = 0; v < count; v++) {
    const p = [positions[3 * v], positions[3 * v + 1], positions[3 * v + 2]], b = p.map(x => Math.floor(x / cell));
    let film = 0, dry = 0;
    for (let dx = -1; dx <= 1; dx++) for (let dy = -1; dy <= 1; dy++) for (let dz = -1; dz <= 1; dz++)
      for (const i of buckets.get(`${b[0] + dx},${b[1] + dy},${b[2] + dz}`) ?? []) {
        const s = sites[i];
        d.set(p[0] - s.point[0], p[1] - s.point[1], p[2] - s.point[2]).multiplyScalar(mm);
        const along = d.dot(g), across = Math.sqrt(Math.max(0, d.lengthSq() - along * along)), dist = d.length();
        if (!s.active) { dry = Math.max(dry, Math.exp(-(dist * dist) / (CLOT_PATCH_MM * CLOT_PATCH_MM))); continue; }
        const strength = Math.min(1, .55 + .15 * Math.log1p(Math.max(0, s.rate)));
        const spot = Math.exp(-(dist * dist) / (OOZE_SPOT_MM * OOZE_SPOT_MM));
        // Downhill only (along gravity), thinning and fading with run length.
        const streak = along > 0 ? Math.exp(-(across * across) / (OOZE_STREAK_HALF_WIDTH_MM * OOZE_STREAK_HALF_WIDTH_MM)) * Math.exp(-along / OOZE_STREAK_LENGTH_MM) : 0;
        film = Math.max(film, strength * Math.max(spot, .8 * streak));
      }
    blood[v] = film; clot[v] = dry;
  }
  return {blood, clot};
}

/** Install the cavity wall finish in a material (idempotent). */
export function cavityWallFinish(material: THREE.MeshStandardMaterial) {
  if (material.userData.cavityWallFinish) return;
  material.userData.cavityWallFinish = true;
  const previous = material.onBeforeCompile, key = material.customProgramCacheKey();
  material.onBeforeCompile = (shader, renderer) => {
    previous.call(material, shader, renderer);
    shader.vertexShader = 'attribute float cavityDepth;attribute float bloodFilm;attribute float clotFilm;varying float vCavityDepth;varying float vBlood;varying float vClot;varying vec3 vWallRest;\n' +
      shader.vertexShader.replace('#include <begin_vertex>', '#include <begin_vertex>\nvCavityDepth=cavityDepth;vBlood=bloodFilm;vClot=clotFilm;vWallRest=position;');
    shader.fragmentShader = 'varying float vCavityDepth;varying float vBlood;varying float vClot;varying vec3 vWallRest;\n' +
      'float wallHash(vec3 q){q=fract(q*.1031);q+=dot(q,q.yzx+33.33);return fract((q.x+q.y)*q.z);}\n' +
      'float wallNoise(vec3 p){vec3 c=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(mix(wallHash(c),wallHash(c+vec3(1,0,0)),f.x),mix(wallHash(c+vec3(0,1,0)),wallHash(c+vec3(1,1,0)),f.x),f.y),mix(mix(wallHash(c+vec3(0,0,1)),wallHash(c+vec3(1,0,1)),f.x),mix(wallHash(c+vec3(0,1,1)),wallHash(c+vec3(1,1,1)),f.x),f.y),f.z);}\n' +
      shader.fragmentShader
        .replace('#include <color_fragment>', `#include <color_fragment>
        {
          float shade=mix(1.,${CAVITY_FLOOR_BRIGHTNESS.toFixed(2)},smoothstep(.3,${CAVITY_DEPTH_FALLOFF_MM.toFixed(1)},vCavityDepth));
          diffuseColor.rgb*=shade*(.92+.16*wallNoise(vWallRest*2.3));
          float blood=clamp(vBlood,0.,1.),clot=clamp(vClot,0.,1.);
          diffuseColor.rgb=mix(diffuseColor.rgb,vec3(.36,.02,.02)*(.8+.4*wallNoise(vWallRest*5.)),blood*.9);
          diffuseColor.rgb=mix(diffuseColor.rgb,vec3(.22,.11,.07),clot*.85);
        }`)
        .replace('#include <roughnessmap_fragment>', `#include <roughnessmap_fragment>
        roughnessFactor=mix(roughnessFactor,.12,clamp(vBlood,0.,1.));
        roughnessFactor=mix(roughnessFactor,.85,clamp(vClot,0.,1.));`)
        .replace('#include <normal_fragment_maps>', `#include <normal_fragment_maps>
        {
          vec3 jitter=vec3(wallNoise(vWallRest*1.9),wallNoise(vWallRest*1.9+11.),wallNoise(vWallRest*1.9+23.))-.5;
          normal=normalize(normal+.35*jitter);
        }`)
        // The clearcoat lobe uses the unperturbed geometry normal: jitter it too, or a flat cavity
        // floor reflects the coaxial lamp as a crisp square highlight.
        .replace('#include <clearcoat_normal_fragment_maps>', `#include <clearcoat_normal_fragment_maps>
        #ifdef USE_CLEARCOAT
        clearcoatNormal=normalize(clearcoatNormal+.35*(vec3(wallNoise(vWallRest*1.9),wallNoise(vWallRest*1.9+11.),wallNoise(vWallRest*1.9+23.))-.5));
        #endif`);
  };
  material.customProgramCacheKey = () => key + '/cavity-wall-finish-v2';
  material.needsUpdate = true;
}
