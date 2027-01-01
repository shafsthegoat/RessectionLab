/** The scalp and the dura as the engine has moved them, posed where they are drawn.
 *
 * `deformation` gives each moved cell a displacement. The vertex stage reads it from a texture of 4-cell bricks, through
 * a table that says which brick of the grid lies where, with the arithmetic of `poseVertex` (nativeWorld.ts): three
 * lattice cells an axis around the vertex, those of its own tissue only. A sheet's geometry stays at rest, so a unit
 * costs the page the cells that changed and no vertex. What the page itself has to know of a moved sheet it asks for
 * where it needs it: a depth ray poses the runs of triangles it can meet (`castPosedRuns`), by `poseVertex` itself. */
import * as THREE from 'three';
import {castPosedRuns, type PosedCast} from './posedRuns.ts';
import {poseVertex, type NativePose} from './nativeWorld.ts';

const BRICK = 4, CELLS = BRICK ** 3, WIDTH = 1024, REACH = 3;
/** What a texel's fourth number says of its cell; a cell of no such tissue, or one that is gone, holds 0. */
export const HEAD_TISSUE: Readonly<Record<string, number>> = {scalp: 1, dura: 2};

const shader = `
uniform highp sampler2D headCells;
uniform highp sampler2D headBricks;
uniform ivec3 headShape;
uniform ivec3 headGrid;
uniform float headTissue;
uniform vec3 headFrom;
uniform vec3 headTo;
vec3 headPoint;
vec3 headNormal;
int headBrick(ivec3 b){
  int i=(b.x*headGrid.y+b.y)*headGrid.z+b.z,t=i>>2;
  return int(texelFetch(headBricks,ivec2(t%${WIDTH},t/${WIDTH}),0)[i&3]);
}
void headPose(vec3 p,vec3 n){
  headPoint=p;headNormal=n;
  if(any(lessThan(p,headFrom))||any(greaterThan(p,headTo)))return;
  // Every cell within three of a moved one is in a brick. Without a brick here nothing that moves is in reach.
  ivec3 held=clamp(ivec3(floor(p+.5)),ivec3(0),headShape-1)>>2;
  int base=headBrick(held);
  if(base==0)return;
  ivec3 low=ivec3(floor(p-.5));
  vec3 r=p-vec3(low);
  // Trilinear weights of the block's cells for the vertex itself and half a cell to each side of it.
  mat3 at,up,down;
  for(int k=0;k<3;k++){
    vec3 d=r-float(k);
    at[k]=max(vec3(0.),1.-abs(d));up[k]=max(vec3(0.),1.-abs(d+.5));down[k]=max(vec3(0.),1.-abs(d-.5));
  }
  vec4 s=vec4(0.),xu=vec4(0.),xd=vec4(0.),yu=vec4(0.),yd=vec4(0.),zu=vec4(0.),zd=vec4(0.);
  for(int i=0;i<3;i++)for(int j=0;j<3;j++)for(int k=0;k<3;k++){
    ivec3 cell=low+ivec3(i,j,k);
    if(any(lessThan(cell,ivec3(0)))||any(greaterThanEqual(cell,headShape)))continue;
    ivec3 b=cell>>2;
    if(b!=held){held=b;base=headBrick(b);}
    if(base==0)return;
    int t=base+((cell.x&3)*4+(cell.y&3))*4+(cell.z&3);
    vec4 c=texelFetch(headCells,ivec2(t%${WIDTH},t/${WIDTH}),0);
    if(c.w!=headTissue)continue;
    c.w=1.;
    float x=at[i].x,y=at[j].y,z=at[k].z;
    s+=c*(x*y*z);
    xu+=c*(up[i].x*y*z);xd+=c*(down[i].x*y*z);
    yu+=c*(x*up[j].y*z);yd+=c*(x*down[j].y*z);
    zu+=c*(x*y*up[k].z);zd+=c*(x*y*down[k].z);
  }
  if(s.xyz==vec3(0.))return;
  #define HEAD_MEAN(v) ((v).w>0.?(v).xyz/(v).w:vec3(0.))
  headPoint=p+HEAD_MEAN(s);
  mat3 J=mat3(1.);
  J[0]+=HEAD_MEAN(xu)-HEAD_MEAN(xd);
  J[1]+=HEAD_MEAN(yu)-HEAD_MEAN(yd);
  J[2]+=HEAD_MEAN(zu)-HEAD_MEAN(zd);
  headNormal=normalize(transpose(inverse(J))*n);
}
`;

/** A float texture of four numbers a texel, of which only the rows written since the last draw are sent again. */
class Texels {
  data: Float32Array;
  readonly uniform: {value: THREE.DataTexture};
  private first = true;
  private readonly dirty = new Map<number, [number, number]>();
  constructor(texels: number) {
    this.data = new Float32Array(4 * WIDTH * Math.max(1, Math.ceil(texels / WIDTH)));
    this.uniform = {value: this.texture()};
  }
  private texture() {
    this.first = true;
    const t = new THREE.DataTexture(this.data, WIDTH, this.data.length / (4 * WIDTH), THREE.RGBAFormat, THREE.FloatType);
    // Several units may come before the first draw: the whole texture is sent until one has been.
    t.onUpdate = () => { this.first = false; };
    t.needsUpdate = true;
    return t;
  }
  reserve(texels: number) {
    if (4 * texels <= this.data.length) return;
    let length = this.data.length;
    while (length < 4 * texels) length *= 2;
    const grown = new Float32Array(length);
    grown.set(this.data);
    this.data = grown;
    this.uniform.value.dispose();
    this.uniform.value = this.texture();
    this.dirty.clear();
  }
  mark(texel: number) {
    if (this.first) return;
    const row = Math.floor(texel / WIDTH), span = this.dirty.get(row);
    if (!span) this.dirty.set(row, [texel, texel]);
    else if (texel < span[0]) span[0] = texel;
    else if (texel > span[1]) span[1] = texel;
  }
  /** Returns the bytes this unit changed. */
  flush() {
    const t = this.uniform.value;
    if (this.first) return this.data.byteLength;
    if (!this.dirty.size) return 0;
    let bytes = 0;
    for (const [a, b] of this.dirty.values()) bytes += 16 * (b - a + 1);
    for (const r of t.updateRanges) { this.mark(r.start / 4); this.mark((r.start + r.count) / 4 - 1); }
    t.clearUpdateRanges();
    for (const [a, b] of this.dirty.values()) t.addUpdateRange(4 * a, 4 * (b - a + 1));
    t.needsUpdate = true;
    this.dirty.clear();
    return bytes;
  }
  clear() { this.data.fill(0); this.dirty.clear(); this.first = true; this.uniform.value.clearUpdateRanges(); this.uniform.value.needsUpdate = true; }
  dispose() { this.uniform.value.dispose(); }
}

/** Beside each vertex of a cut wall, where the one it faces lies at rest (`cutGap.ts`), and 1, or 0 where it faces nothing. */
export const HEAD_ACROSS = 'headAcross';

interface Sheet {
  mesh: THREE.Mesh;
  tissue: number;
  cast: PosedCast;
  raycast: THREE.Mesh['raycast'];
  own: THREE.Mesh['raycast'];
}

export class HeadDisplacement {
  readonly shape: readonly number[];
  /** Counts the units; a run of triangles posed in this one is not posed again. */
  revision = 0;
  /** No drawn point is farther from its place than this, along any axis (cells). */
  margin = 0;
  private readonly grid: number[];
  private readonly cells = new Texels(WIDTH * 256);
  private readonly bricks: Texels;
  private readonly slots: number[] = [0];      // the brick of the grid at each slot; slot 0 stands for none
  private bounds = new Float32Array(0);
  private stale = new Set<number>();
  private moved: ReadonlyMap<number, unknown> = new Map();
  private rules: readonly unknown[] = [];
  private gone: ReadonlySet<number> = new Set();
  private pose: NativePose | null = null;
  private tissueOf: (code: number) => ((cell: number) => boolean) | undefined = () => undefined;
  private readonly sheets = new Map<THREE.Mesh, Sheet>();
  private readonly materials = new Map<THREE.Material, {value: number}>();
  private readonly depth = new Map<number, THREE.MeshDepthMaterial>();
  // Nothing outside this box reads a moved cell.
  private readonly from = {value: new THREE.Vector3()};
  private readonly to = {value: new THREE.Vector3().setScalar(-1)};
  private readonly mm: number;
  constructor(shape: readonly number[], mm = 1) {
    this.shape = shape;
    this.mm = mm;
    this.grid = shape.map(n => Math.ceil(n / BRICK));
    this.bricks = new Texels(Math.ceil(this.grid[0] * this.grid[1] * this.grid[2] / 4));
  }
  get residentCells() { return CELLS * (this.slots.length - 1); }
  private brickOf(x: number, y: number, z: number) { return ((x >> 2) * this.grid[1] + (y >> 2)) * this.grid[2] + (z >> 2); }
  private slotOf(x: number, y: number, z: number) { return this.bricks.data[this.brickOf(x, y, z)] / CELLS; }
  private place(cell: number): [number, number, number] {
    const [, ny, nz] = this.shape;
    return [Math.floor(cell / (ny * nz)), Math.floor(cell / nz) % ny, cell % nz];
  }
  private reset() {
    this.cells.clear(); this.bricks.clear();
    this.slots.length = 1;
    this.stale.clear();
    this.moved = new Map();
    this.gone = new Set();
    this.margin = 0;
    this.from.value.setScalar(0); this.to.value.setScalar(-1);
  }
  /** Hold the cells around a moved one: a vertex it moves reads all of them, those at rest too. */
  private hold(cell: number, code: (cell: number) => number) {
    const at = this.place(cell), [, ny, nz] = this.shape, lo = at.map(v => Math.max(0, v - REACH) >> 2), hi = at.map((v, a) => Math.min(this.shape[a] - 1, v + REACH) >> 2);
    for (let i = lo[0]; i <= hi[0]; i++) for (let j = lo[1]; j <= hi[1]; j++) for (let k = lo[2]; k <= hi[2]; k++) {
      const brick = (i * this.grid[1] + j) * this.grid[2] + k;
      if (this.bricks.data[brick]) continue;
      const slot = this.slots.length, base = CELLS * slot;
      this.slots.push(brick);
      this.cells.reserve(base + CELLS);
      this.bricks.data[brick] = base;
      this.bricks.mark(brick >> 2);
      const a = this.cells.data;
      for (let c = 0; c < CELLS; c++) {
        const x = 4 * i + (c >> 4), y = 4 * j + (c >> 2 & 3), z = 4 * k + (c & 3), t = 4 * (base + c);
        a[t] = a[t + 1] = a[t + 2] = 0;
        a[t + 3] = x < this.shape[0] && y < ny && z < nz ? code((x * ny + y) * nz + z) : 0;
      }
      this.cells.mark(base); this.cells.mark(base + CELLS - 1);
      this.stale.add(slot);
    }
  }
  private write(cell: number, x: number, y: number, z: number, w: number) {
    const [i, j, k] = this.place(cell), slot = this.slotOf(i, j, k);
    if (!slot) return;
    const texel = CELLS * slot + ((i & 3) * 4 + (j & 3)) * 4 + (k & 3), a = this.cells.data, t = 4 * texel;
    x = Math.fround(x); y = Math.fround(y); z = Math.fround(z);
    if (a[t] === x && a[t + 1] === y && a[t + 2] === z && a[t + 3] === w) return;
    a[t] = x; a[t + 1] = y; a[t + 2] = z; a[t + 3] = w;
    this.cells.mark(texel);
    this.stale.add(slot);
  }
  /** Take one unit's displacements. `rules`: what decides a cell's tissue besides `gone`. Returns the bytes that changed. */
  publish(pose: NativePose | null, gone: ReadonlySet<number>, rules: readonly unknown[], code: (cell: number) => number,
    tissueOf: (code: number) => ((cell: number) => boolean) | undefined) {
    const rows = pose?.deformation.cells;
    this.revision++;
    this.pose = pose; this.tissueOf = tissueOf;
    if (!rows?.size) {
      if (this.slots.length > 1) this.reset();
      return this.cells.flush() + this.bricks.flush();
    }
    if (rules.length !== this.rules.length || rules.some((r, i) => r !== this.rules[i])) this.reset();
    this.rules = rules;
    if (gone !== this.gone) {
      // A cell that went or came back no longer counts, or counts again; its displacement follows below.
      for (const cell of gone) if (!this.gone.has(cell)) this.write(cell, 0, 0, 0, 0);
      for (const cell of this.gone) if (!gone.has(cell)) this.write(cell, 0, 0, 0, code(cell));
      this.gone = gone;
    }
    for (const cell of this.moved.keys()) if (!rows.has(cell)) this.write(cell, 0, 0, 0, code(cell));
    const Li = pose!.Linv;
    for (const [cell, d] of rows) {
      if (!this.moved.has(cell)) this.hold(cell, code);
      this.write(cell, Li[0] * d[0] + Li[1] * d[1] + Li[2] * d[2], Li[3] * d[0] + Li[4] * d[1] + Li[5] * d[2], Li[6] * d[0] + Li[7] * d[1] + Li[8] * d[2], code(cell));
    }
    this.moved = rows;
    this.measure();
    this.enclose();
    return this.cells.flush() + this.bricks.flush();
  }
  private enclose() {
    const lo = [Infinity, Infinity, Infinity], hi = [-Infinity, -Infinity, -Infinity], [, ny, nz] = this.shape;
    for (const cell of this.moved.keys()) {
      const x = Math.floor(cell / (ny * nz)), y = Math.floor(cell / nz) % ny, z = cell % nz;
      if (x < lo[0]) lo[0] = x; if (x > hi[0]) hi[0] = x;
      if (y < lo[1]) lo[1] = y; if (y > hi[1]) hi[1] = y;
      if (z < lo[2]) lo[2] = z; if (z > hi[2]) hi[2] = z;
    }
    this.from.value.set(lo[0], lo[1], lo[2]).subScalar(REACH);
    this.to.value.set(hi[0], hi[1], hi[2]).addScalar(REACH);
  }
  /** How far the cells of each brick have moved, as boxes that hold zero. */
  private measure() {
    if (this.bounds.length < 6 * this.slots.length) {
      const grown = new Float32Array(Math.max(6 * 256, 12 * this.slots.length));
      grown.set(this.bounds);
      this.bounds = grown;
    }
    const a = this.cells.data, o = this.bounds;
    for (const slot of this.stale) {
      const b = 6 * slot;
      o.fill(0, b, b + 6);
      for (let t = 4 * CELLS * slot, end = t + 4 * CELLS; t < end; t += 4) for (let c = 0; c < 3; c++) {
        const v = a[t + c];
        if (v < o[b + c]) o[b + c] = v; else if (v > o[b + 3 + c]) o[b + 3 + c] = v;
      }
    }
    this.stale.clear();
    let widest = 0;
    for (let b = 6; b < 6 * this.slots.length; b++) widest = Math.max(widest, Math.abs(o[b]));
    this.margin = widest + 32 * 2 ** -23 * (widest + Math.max(...this.shape) + 1);
  }
  private readonly swept = new Float32Array(6);
  /** The resting box at boxes[b], through everywhere the cells its points read have moved. A mean of displacements (and
   * of none) lies within their box. */
  sweep(boxes: Float32Array, b: number) {
    const {swept: s, bounds: o, shape} = this, lo = [0, 1, 2].map(a => Math.max(0, Math.floor(boxes[b + a] - 1))), hi = [0, 1, 2].map(a => Math.min(shape[a] - 1, Math.ceil(boxes[b + 3 + a] + 1)));
    const d = [0, 0, 0, 0, 0, 0];
    for (let x = lo[0] & ~3; x <= hi[0]; x += BRICK) for (let y = lo[1] & ~3; y <= hi[1]; y += BRICK) for (let z = lo[2] & ~3; z <= hi[2]; z += BRICK) {
      const slot = this.slotOf(x, y, z);
      if (!slot) continue;
      for (let c = 0; c < 3; c++) { d[c] = Math.min(d[c], o[6 * slot + c]); d[3 + c] = Math.max(d[3 + c], o[6 * slot + 3 + c]); }
    }
    for (let c = 0; c < 6; c++) s[c] = boxes[b + c] + d[c];
    return s;
  }

  private install(material: THREE.Material, tissue: number) {
    const held = this.materials.get(material);
    if (held) { held.value = tissue; return; }
    const state = {value: tissue};
    this.materials.set(material, state);
    const prior = material.onBeforeCompile, key = material.customProgramCacheKey;
    material.onBeforeCompile = (program, renderer) => {
      prior.call(material, program, renderer);
      Object.assign(program.uniforms, {headCells: this.cells.uniform, headBricks: this.bricks.uniform, headTissue: state,
        headShape: {value: new THREE.Vector3(...this.shape)}, headGrid: {value: new THREE.Vector3(...this.grid)}, headFrom: this.from, headTo: this.to});
      // How far a cut stands open is the distance between two drawn points.
      const gape = 'attribute float cutGap;', gapes = program.vertexShader.includes(gape);
      // Every later line of the vertex stage, a finish's too, finds the posed point and normal where it reads the attributes.
      program.vertexShader = shader + (gapes ? `attribute vec4 ${HEAD_ACROSS};\nfloat cutGap;\n` : '') + 'void headStart(){\n'
        + (gapes ? `headPose(${HEAD_ACROSS}.xyz,normal);vec3 across=headPoint;\n` : '') + 'headPose(position,normal);\n'
        + (gapes ? `cutGap=${HEAD_ACROSS}.w>0.?${this.mm.toFixed(6)}*distance(headPoint,across):100.;\n` : '') + '}\n#define position headPoint\n#define normal headNormal\n'
        + program.vertexShader.replace(gape, '').replace('void main() {', 'void main() {\nheadStart();');
    };
    material.customProgramCacheKey = () => key.call(material) + '/native-head-v1';
    material.needsUpdate = true;
  }
  /** Draw `mesh` where the engine has moved its tissue. Its geometry stays at rest and rays meet it where it is drawn.
   * `whole`: its triangles before a cut hid any. */
  follow(mesh: THREE.Mesh, tissue: number, whole?: ArrayLike<number>) {
    const material = mesh.material as THREE.Material;
    this.install(material, tissue);
    // Also for a mesh that casts no shadow yet: a wall starts to when its cut opens.
    if (!mesh.customDepthMaterial) {
      let depth = this.depth.get(tissue);
      if (!depth) this.depth.set(tissue, depth = new THREE.MeshDepthMaterial({depthPacking: THREE.RGBADepthPacking}));
      mesh.customDepthMaterial = depth;
    }
    this.install(mesh.customDepthMaterial!, tissue);
    mesh.frustumCulled = false;
    const rest = mesh.geometry.getAttribute('position') as THREE.BufferAttribute, held = this.sheets.get(mesh);
    if (held?.cast.rest === rest && held.tissue === tissue) { held.cast.whole = whole; return; }
    held?.cast.posed?.dispose();
    const P = rest.array, N = mesh.geometry.getAttribute('normal')?.array, x = [0, 0, 0], n = [0, 0, 1], o = [0, 0, 0], on = [0, 0, 1];
    const cast: PosedCast = {mesh, rest, whole, normals: !!N, stamp: 0, revision: -1, place: (i, out, normal) => {
      for (let c = 0; c < 3; c++) { x[c] = P[3 * i + c]; if (N) n[c] = N[3 * i + c]; }
      // The very arithmetic of a sheet posed on the page, so that a reading is the same number.
      const moved = this.pose && poseVertex(this.pose, x, n, o, on, this.tissueOf(tissue));
      out.fromArray(moved ? o : x);
      normal?.fromArray(moved ? on : n);
    }};
    const sheet: Sheet = held ?? {mesh, tissue, cast, raycast: mesh.raycast, own: () => {}};
    sheet.cast = cast; sheet.tissue = tissue;
    if (!held) {
      sheet.own = mesh.raycast = (caster, hits) => castPosedRuns(sheet.cast, this, sheet.raycast, caster, hits, Object.keys(mesh.geometry.attributes));
      mesh.userData.nativeFollow = true;
      mesh.userData.headMargin = () => this.margin;    // how far it may be drawn from its rest, for the draw ranges
      this.sheets.set(mesh, sheet);
    }
  }
  /** Draw `mesh` from its own attributes again: its tissue is moved by another law. */
  unfollow(mesh: THREE.Mesh) {
    for (const material of [mesh.material as THREE.Material, mesh.customDepthMaterial]) {
      const state = material && this.materials.get(material);
      if (state) state.value = -1;    // no cell is of it: every vertex stays where its attributes say
    }
    this.forget(mesh);
  }
  private forget(mesh: THREE.Mesh) {
    const held = this.sheets.get(mesh);
    if (!held) return;
    this.sheets.delete(mesh);
    held.cast.posed?.dispose();
    if (mesh.raycast === held.own) mesh.raycast = held.raycast;
    delete mesh.userData.nativeFollow;
    delete mesh.userData.headMargin;
  }
  /** Forget the surfaces that are no longer drawn. A patch shares its sheet's material, which goes on. */
  keep(meshes: ReadonlySet<THREE.Mesh>) { for (const mesh of [...this.sheets.keys()]) if (!meshes.has(mesh)) this.forget(mesh); }
  follows(mesh: THREE.Mesh) { return this.sheets.has(mesh); }
  /** All of a surface as it is drawn, for a reader that needs every vertex (the inspection of a cut). */
  drawn(mesh: THREE.Mesh) {
    const cast = this.sheets.get(mesh)?.cast;
    if (!cast) return;
    const position = new Float32Array(cast.rest.array.length), normal = new Float32Array(position.length), p = new THREE.Vector3(), n = new THREE.Vector3();
    for (let i = 0; i < cast.rest.count; i++) { cast.place(i, p, n); p.toArray(position, 3 * i); n.toArray(normal, 3 * i); }
    return {position, normal};
  }
  dispose() {
    for (const mesh of [...this.sheets.keys()]) this.forget(mesh);
    for (const depth of this.depth.values()) depth.dispose();
    this.cells.dispose(); this.bricks.dispose();
  }
}
