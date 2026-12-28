import * as THREE from 'three';
// Liquid optics shared by the legacy liquid bodies (`surgicalFieldOptics.ts`) and the level surfaces (`liquidLevel.ts`).
/** Absorption (1/mm) of whole blood in the display's red, green and blue: weak in red, strong in green
 * and blue (haemoglobin); illustrative round figures. */
export const WHOLE_BLOOD_ABSORPTION_PER_MM=[.35,26,30] as const;
/** Reduced scattering coefficient of whole blood (1/mm) in the display's red, green and blue; illustrative
 * round figures with the absorption above (red cells scatter strongly and nearly evenly). */
export const WHOLE_BLOOD_SCATTERING_PER_MM=1.5;
/** Diffuse reflectance of an optically thick layer of whole blood (display red, green, blue). */
export const WHOLE_BLOOD_REFLECTANCE=[.3,.015,.015] as const;
/** Free-surface roughness (GGX, perceptual) of a liquid in an open field (capillary ripples from irrigation,
 * suction and pulsation; assumed research parameter) and the lamp's radius (mm: the illumination aperture of the
 * objective, assumed). */
export const POOL_ROUGHNESS=.05,POOL_LAMP_RADIUS_MM=1.5;
/** Angle (degrees) between the microscope's illumination and observation axes: a stereo operating microscope
 * lights through the objective a few degrees off each observation path (assumed research optical parameter).
 * The pool's lamp reflection uses it; the scene lamp is unchanged. */
export const POOL_LAMP_OFF_AXIS_DEG=4;
/** Bounded peak (linear radiance, before tone mapping, at a lamp irradiance of 2.1) of the lamp's image in the
 * pool: the camera's highlight compression, so the reflection never clips to white over the field. */
export const POOL_HIGHLIGHT_PEAK=.45;
/** Radiance (linear) of what a pool surface mirrors besides the lamp: the dim corridor walls and the
 * microscope housing (assumed). Weighted by Fresnel, so it shows only toward grazing views. */
export const POOL_SURROUND_RADIANCE=.12;
/** Lamp direction for the pool (unit, toward the lamp): the viewing axis turned `POOL_LAMP_OFF_AXIS_DEG` toward
 * the side the scene lamp is offset to (the camera's right). */
export function poolLampDirection(cameraPosition:THREE.Vector3,target:THREE.Vector3,cameraUp:THREE.Vector3,out=new THREE.Vector3()){
  const axis=cameraPosition.clone().sub(target).normalize(),right=new THREE.Vector3().crossVectors(cameraUp,axis);
  if(right.lengthSq()<1e-12)right.set(1,0,0).cross(axis);
  right.normalize();
  const t=THREE.MathUtils.degToRad(POOL_LAMP_OFF_AXIS_DEG);
  return out.copy(axis).multiplyScalar(Math.cos(t)).addScaledVector(right,Math.sin(t)).normalize();
}

/** Existing clear layer tints, shared with the native level reflection. */
export const CLEAR_FLUID='#eef3f2', CLEAR_POOL='#a8bdc1';
