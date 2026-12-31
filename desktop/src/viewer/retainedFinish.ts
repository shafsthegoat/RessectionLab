import * as THREE from 'three';
import type {HeadGeometry} from './retainedHead.ts';

/** The native microscope computes local contact shadows at 0.24 mm.
 * A retained surface has real one-cell steps. Mark its opaque pixels in
 * the intermediate RGBA16F target only, so a step within the same sheet
 * is not lit as an incision. Depth tests, tools and final alpha stay real. */
export function retainedFinish(material: THREE.MeshStandardMaterial) {
  const write = {value: false};
  const program = material.onBeforeCompile, previous = material.onBeforeRender;
  const key = material.customProgramCacheKey();
  material.onBeforeRender = function (renderer, ...args) {
    previous.call(this, renderer, ...args);
    write.value = !this.transparent && this.opacity === 1 &&
      renderer.getRenderTarget()?.texture.userData.retainedCoverage === true;
  };
  material.onBeforeCompile = function (shader, renderer) {
    program.call(this, shader, renderer);
    shader.uniforms.uRetainedCoverage = write;
    shader.fragmentShader = 'uniform bool uRetainedCoverage;\n' + shader.fragmentShader
      .replace('#include <dithering_fragment>', '#include <dithering_fragment>\nif(uRetainedCoverage) gl_FragColor.a=2.;');
  };
  material.customProgramCacheKey = () => key + '/retained-coverage-1';
  material.needsUpdate = true;
}

/** Relative tint of the subcutaneous and cancellous layers exposed in a cut.
 * Use the owning material label, including when a flap moves off its bed. */
export function retainedTint(part: HeadGeometry, owner: Uint16Array, colours: Map<number,THREE.Color>) {
  const colour = new Float32Array(part.cells.length*3).fill(1);
  for (let i = 0; i < part.cells.length; i++) {
    const tint = colours.get(owner[part.cells[i]]);
    if (tint) tint.toArray(colour, i*3);
  }
  return new THREE.BufferAttribute(colour, 3);
}
