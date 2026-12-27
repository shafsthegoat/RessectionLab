// The hidden Sandbox drivers may choose only a place a user could see, and the surface pick (so the F key too) does not see instruments. This answers
// what is drawn over the picked surface at a pixel, from the scene objects the frame is drawn from. It reads only: no engine query, nothing redrawn.
import * as THREE from 'three';

/** The name of what covers the surface at `point` on `ray`: an instrument (`instrument:<id>`) nearer at all; anything else under `roots` nearer by
 * more than half a millimetre (a drawn wall and the mesh it is picked on differ by less). Null when the surface itself is what is seen. */
export function drawnCover(ray: THREE.Raycaster, roots: readonly (THREE.Object3D | null | undefined)[], point: readonly number[] | null): string | null {
  const meshes: THREE.Object3D[] = [];
  for (const root of roots) root?.traverseVisible(object => {
    const mesh = object as THREE.Mesh;
    if (mesh.isMesh && [mesh.material].flat().some(material => material.visible && material.opacity > 0)) meshes.push(mesh);
  });
  const surface = point ? ray.ray.origin.distanceTo(new THREE.Vector3(...point as [number, number, number])) : Infinity;
  for (const hit of ray.intersectObjects(meshes, false)) {
    let instrument: string | null = null;
    for (let object: THREE.Object3D | null = hit.object; object; object = object.parent) if (object.name.startsWith('instrument:')) instrument = object.name;
    if (hit.distance < surface - (instrument ? 1e-6 : .5)) return instrument ?? (hit.object.name || 'something drawn');
  }
  return null;
}
