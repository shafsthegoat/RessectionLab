import * as THREE from 'three';
import type {BoneCover} from './boneCover.ts';
import type {NativeDrawRanges} from './nativeDrawRanges.ts';
import type {NativeDisplacement} from './nativeDisplacement.ts';
import {sameView} from './microscopeOptics.ts';
import {useReference} from './referencePaths.ts';

/** A live episode outside the microscope, drawn straight into its pane of the canvas: Hands opens
 * here and enters the microscope when the camera is first turned. It leaves out the same hidden
 * blocks. While nothing drawn has changed, the finished pane is put back from an exact 8-bit copy. */
export class NativeExteriorPass {
  private readonly ranges: NativeDrawRanges;
  private readonly cover: BoneCover;
  private copy?: THREE.FramebufferTexture;
  private held?: number;
  private readonly view = new THREE.Matrix4();
  private readonly projection = new THREE.Matrix4();
  private readonly pane = new THREE.Vector4();
  private readonly at = new THREE.Vector4();
  private readonly geometry = new THREE.PlaneGeometry(2, 2);
  private readonly material = new THREE.RawShaderMaterial({
    glslVersion: THREE.GLSL3, depthTest: false, depthWrite: false, blending: THREE.NoBlending,
    uniforms: {image: {value: null}, origin: {value: new THREE.Vector2()}},
    vertexShader: 'in vec3 position; void main(){gl_Position=vec4(position.xy,0.,1.);}',
    fragmentShader: 'precision highp float; uniform sampler2D image; uniform vec2 origin; out vec4 color; void main(){color=texelFetch(image,ivec2(gl_FragCoord.xy-origin),0);}',
  });
  private readonly quad = new THREE.Mesh(this.geometry, this.material);
  private readonly flat = new THREE.Camera();
  constructor(ranges: NativeDrawRanges, cover: BoneCover) {
    this.ranges = ranges;
    this.cover = cover;
    this.quad.frustumCulled = false;
  }
  get estimatedTargetBytes() { return this.copy ? 4 * this.copy.image.width! * this.copy.image.height! : 0; }

  /** `revision` names what is drawn, or is undefined while something moves on its own. */
  render(renderer: THREE.WebGLRenderer, scene: THREE.Scene, camera: THREE.Camera, width: number, height: number, restore: () => void,
    atlas: NativeDisplacement | undefined, revision: number | undefined, redraw: () => void) {
    const ratio = renderer.getPixelRatio(), w = Math.round(width * ratio), h = Math.round(height * ratio);
    renderer.getCurrentViewport(this.at);
    camera.updateWorldMatrix(true, false);
    const still = this.pane.equals(this.at) && sameView(this.view, camera.matrixWorld) && sameView(this.projection, camera.projectionMatrix);
    if (still && revision !== undefined && revision === this.held) renderer.render(this.quad, this.flat);
    else {
      this.held = undefined;
      this.ranges.render(scene, camera, atlas, () => renderer.render(scene, camera),
        useReference('native-draw-hidden') ? undefined : this.cover, [w, h], () => {
          try { this.cover.read(renderer, scene, camera, w, h, redraw); }
          finally { renderer.setRenderTarget(null); renderer.setScissorTest(true); restore(); }
        });
      // Not while the camera moves: no picture of it is shown twice.
      if (still && revision !== undefined) this.keep(renderer, revision);
      if (!still) {
        this.pane.copy(this.at);
        this.view.copy(camera.matrixWorld);
        this.projection.copy(camera.projectionMatrix);
      }
    }
    return {adaptive: false, width: w, height: h};
  }
  private keep(renderer: THREE.WebGLRenderer, revision: number) {
    const {x, y, z: w, w: h} = this.at;
    if (this.copy?.image.width !== w || this.copy.image.height !== h) {
      this.copy?.dispose();
      this.copy = new THREE.FramebufferTexture(w, h);
      this.material.uniforms.image.value = this.copy;
    }
    renderer.copyFramebufferToTexture(this.copy, new THREE.Vector2(x, y));
    this.material.uniforms.origin.value.set(x, y);
    this.held = revision;
  }
  dispose() {
    this.held = undefined;
    this.copy?.dispose();
    this.material.dispose();
    this.geometry.dispose();
  }
}
