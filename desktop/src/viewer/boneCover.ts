import * as THREE from 'three';
import type {CavityClip} from './cavityClip.ts';

/** What the rigid bone hides from the eye and from the lamp.
 *
 * Most of an intact head lies under its skull: brain, vessels and dura are drawn each frame, and each loses every depth
 * test. This draws the bone alone through the ordinary passes (the same materials, clips, sides and lamp), keeps for each
 * tile of four pixels the FARTHEST depth in it and one pixel around it, and reads the tiles back without waiting. A tile
 * the bone does not fill holds 1, and hides nothing. A box is hidden only if it lies behind every tile it touches, and one
 * more on each side. A hidden triangle fails the depth test at every sample, so leaving it out changes no pixel.
 *
 * Bone does not deform. Whatever else could open it is in `inputs`; on any change nothing is hidden, until a new reading. */
const TILE = 4, EPSILON = 4 * 2 ** -23, STILL_MS = 250;
const BONE = /^source-(?:surface|fixed|retained|retained-flap):(?:skullOuter|skullInner)$/;

/** `across` and `up`: how many tiles the picture spans; the last of `width` and `height` may be a part of one. */
export interface View {matrix: THREE.Matrix4; width: number; height: number; across: number; up: number; tiles: Float32Array}

export function isBoneCover(mesh: THREE.Mesh) {
  const material = mesh.material as THREE.Material;
  return BONE.test(mesh.name) && !Array.isArray(material) && material.visible && !material.transparent && material.opacity === 1 &&
    material.depthTest && material.depthWrite && material.colorWrite && !material.alphaTest && !material.clippingPlanes?.length &&
    !mesh.userData.nativeFollow && !!mesh.geometry.index;
}

const corner = new THREE.Vector4();
/** `box`: six numbers from `at`, moved by at most `margin` along any axis. */
export function hiddenIn(view: View, matrix: THREE.Matrix4, box: ArrayLike<number>, at: number, margin: number) {
  let left = Infinity, right = -Infinity, low = Infinity, high = -Infinity, near = Infinity;
  for (let i = 0; i < 8; i++) {
    corner.set(i & 1 ? box[at + 3] + margin : box[at] - margin, i & 2 ? box[at + 4] + margin : box[at + 1] - margin,
      i & 4 ? box[at + 5] + margin : box[at + 2] - margin, 1).applyMatrix4(matrix);
    if (!(corner.w > 1e-6)) return false;
    const x = corner.x / corner.w, y = corner.y / corner.w, z = corner.z / corner.w;
    if (x < left) left = x; if (x > right) right = x;
    if (y < low) low = y; if (y > high) high = y;
    if (z < near) near = z;
  }
  const depth = near * .5 + .5 - EPSILON, {width, height, across, up, tiles} = view;
  if (!(depth > 0)) return false;
  const x0 = Math.max(0, Math.floor((left * .5 + .5) * across) - 1), x1 = Math.min(width - 1, Math.floor((right * .5 + .5) * across) + 1);
  const y0 = Math.max(0, Math.floor((low * .5 + .5) * up) - 1), y1 = Math.min(height - 1, Math.floor((high * .5 + .5) * up) + 1);
  for (let y = y0; y <= y1; y++) for (let x = x0, i = y * width + x0; x <= x1; x++, i++) if (!(tiles[i] < depth)) return false;
  return true;
}

const same = (a: readonly unknown[], b: readonly unknown[]) => a.length === b.length && a.every((v, i) => v === b[i]);
// Orbit controls change the last bits of a camera at rest.
const close = (a: THREE.Matrix4, b: THREE.Matrix4) => a.elements.every((v, i) => Math.abs(v - b.elements[i]) <= 1e-7 * (1 + Math.abs(v)));

export class BoneCover {
  /** Changes with every reading, and is 0 while nothing may be hidden. */
  revision = 0;
  eye?: View;
  lamp?: View;
  private count = 0;
  private held?: {inputs: unknown[]; views: THREE.Matrix4[]; since: number; asked: boolean};
  private pending = false;
  private bones: THREE.Mesh[] = [];
  private lampLight?: THREE.DirectionalLight;
  private disposed = false;
  private probe?: THREE.WebGLRenderTarget;
  private lampDepth?: THREE.WebGLRenderTarget;
  private readonly tiles = [0, 1].map(() => new THREE.WebGLRenderTarget(1, 1, {type: THREE.FloatType, format: THREE.RGBAFormat,
    depthBuffer: false, minFilter: THREE.NearestFilter, magFilter: THREE.NearestFilter}));
  private readonly reduce = new THREE.ShaderMaterial({depthTest: false, depthWrite: false, blending: THREE.NoBlending,
    uniforms: {depth: {value: null}}, vertexShader: 'void main(){gl_Position=vec4(position.xy,0.,1.);}', fragmentShader: `
uniform highp sampler2D depth;
void main(){
  ivec2 size=textureSize(depth,0),from=ivec2(gl_FragCoord.xy)*${TILE}-1;
  float far=0.;
  for(int y=0;y<${TILE + 2};y++)for(int x=0;x<${TILE + 2};x++)far=max(far,texelFetch(depth,clamp(from+ivec2(x,y),ivec2(0),size-1),0).r);
  gl_FragColor=vec4(far);
}`});
  private readonly quad = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), this.reduce);
  private readonly flat = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
  constructor() { this.quad.frustumCulled = false; }

  /** Before each frame: whether the last reading still holds. `views`: the eye's projection, then the lamp's. */
  begin(bones: THREE.Mesh[], views: THREE.Matrix4[], light: THREE.DirectionalLight | undefined, width: number, height: number, now: number) {
    const inputs: unknown[] = [width, height, light, light?.shadow.mapSize.x, light?.shadow.mapSize.y];
    for (const mesh of bones) {
      const {geometry: g, material} = mesh, clip = mesh.userData.removalClip as CavityClip | undefined;
      inputs.push(mesh, g, g.index, g.index!.version, g.drawRange.start, g.drawRange.count, g.getAttribute('position'),
        (g.getAttribute('position') as THREE.BufferAttribute).version, material, (material as THREE.Material).version, (material as THREE.Material).side,
        mesh.castShadow, mesh.layers.mask, clip, clip?.revision, clip?.gated(material as THREE.Material), ...mesh.matrixWorld.elements);
    }
    const held = this.held;
    if (!held || !same(held.inputs, inputs) || held.views.length !== views.length || !views.every((v, i) => close(v, held.views[i]))) {
      this.held = {inputs, views: views.map(v => v.clone()), since: now, asked: false};
      this.revision = 0;
    }
    this.bones = bones;
    this.lampLight = light;
  }
  get due() { return this.bones.length > 0 && !!this.held && !this.held.asked && !this.pending; }
  wants(now: number) { return this.due && now - this.held!.since >= STILL_MS; }

  /** Draw the bone alone and ask for its tiles. The caller's target and viewport are its own to restore. */
  read(renderer: THREE.WebGLRenderer, scene: THREE.Scene, camera: THREE.Camera, width: number, height: number, done: () => void) {
    const held = this.held!, bones = new Set<THREE.Object3D>(this.bones), hidden: THREE.Object3D[] = [], light = this.lampLight;
    held.asked = true;
    if (this.probe?.width !== width || this.probe.height !== height) {
      this.probe?.dispose();
      this.probe = new THREE.WebGLRenderTarget(width, height, {depthTexture: new THREE.DepthTexture(width, height, THREE.UnsignedIntType)});
    }
    // By layers: `visible` would take a bone under a hidden parent along.
    scene.traverseVisible(o => {
      const drawn = o as THREE.Mesh & {isLine?: boolean; isPoints?: boolean; isSprite?: boolean};
      if ((drawn.isMesh || drawn.isLine || drawn.isPoints || drawn.isSprite) && !bones.has(o)) hidden.push(o);
    });
    const masks = hidden.map(o => o.layers.mask);
    const views: View[] = [];
    try {
      for (const o of hidden) o.layers.mask = 0;
      renderer.setRenderTarget(this.probe);
      renderer.setScissorTest(false);
      renderer.clear();
      renderer.render(scene, camera);
      const shadow = light?.shadow.map?.depthTexture;
      if (shadow) {
        const {width: w, height: h} = light.shadow.map!;
        if (this.lampDepth?.width !== w || this.lampDepth.height !== h) {
          this.lampDepth?.dispose();
          this.lampDepth = new THREE.WebGLRenderTarget(w, h, {depthTexture: new THREE.DepthTexture(w, h, THREE.UnsignedIntType)});
          renderer.initRenderTarget(this.lampDepth);
        }
        // The shadow map itself can only be compared with.
        renderer.copyTextureToTexture(shadow, this.lampDepth.depthTexture!);
      }
      const sources = [this.probe.depthTexture!, ...(shadow ? [this.lampDepth!.depthTexture!] : [])];
      for (const [i, source] of sources.entries()) {
        const across = source.image.width! / TILE, up = source.image.height! / TILE, w = Math.ceil(across), h = Math.ceil(up), target = this.tiles[i];
        target.setSize(w, h);
        this.reduce.uniforms.depth.value = source;
        renderer.setRenderTarget(target);
        renderer.render(this.quad, this.flat);
        views.push({matrix: held.views[i].clone(), width: w, height: h, across, up, tiles: new Float32Array(4 * w * h)});
      }
    } finally {
      hidden.forEach((o, i) => { o.layers.mask = masks[i]; });
    }
    this.pending = true;
    void Promise.all(views.map((v, i) => renderer.readRenderTargetPixelsAsync(this.tiles[i], 0, 0, v.width, v.height, v.tiles))).then(() => {
      if (this.disposed || this.held !== held) return;
      for (const v of views) v.tiles = v.tiles.filter((_, i) => !(i & 3));
      [this.eye, this.lamp] = views;
      this.revision = ++this.count;
      done();
    }).catch(() => {}).finally(() => { this.pending = false; });
  }
  dispose() {
    this.disposed = true;
    this.revision = 0;
    this.probe?.dispose(); this.lampDepth?.dispose();
    for (const t of this.tiles) t.dispose();
    this.reduce.dispose(); this.quad.geometry.dispose();
  }
}
