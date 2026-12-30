/** Tissue identity of the resection cavity wall (display only).
 *
 * The cut wall is coloured by the engine label of the tissue at the cut, not by a blend of everything within
 * a few cells behind it. The labels are 1 mm cells, so their boundaries are staircases; drawn as they are,
 * the cortical ribbon and the tumour margin would show 1 mm steps on the wall. Each tissue class is
 * therefore a smoothed indicator (Gaussian, σ `TISSUE_SIGMA_CELLS`, which leaves a 1 mm staircase's ripple
 * below 10⁻⁴ of a cell), sampled trilinearly just inside the wall (`TISSUE_PROBE_CELLS` along the wall's
 * tissue-side normal) and sharpened about its half level (`TISSUE_EDGE`), so the drawn boundary lies where
 * the smoothed label boundary lies and the transition between two tissues is about 0.4 mm wide.
 * Native distance fronts keep the unsharpened transition at label resolution.
 * Labels never change, so the smoothed indicators are computed once per 8³-cell block, on demand.
 *
 * Classes: white matter (and tracts, brainstem), grey matter (cortex, deep grey, cerebellum), tumour rim
 * (infiltrating margin), tumour core, vessel. Other labels (CSF, scalp, bone, dura) carry no weight. */

/** Order of the class weights. */
export const TISSUE_CLASSES = ['white', 'grey', 'rim', 'core', 'vessel'] as const;
export type WallTissue = typeof TISSUE_CLASSES[number];
export const TISSUE_SIGMA_CELLS = .8;
/** Depth (cells) inside the wall, along its tissue-side normal, at which the tissue is read. */
export const TISSUE_PROBE_CELLS = .35;
/** Sharpening of a class weight about its half level (smoothstep edges). */
export const TISSUE_EDGE = [.32, .68] as const;

/** Albedo (sRGB) of each class as cut tissue appears under the operating microscope's white light:
 * white matter ivory to cream, faintly yellow; the cortical ribbon pinkish grey-tan, clearly darker; a cut
 * vessel dark red. The tumour label is told apart by hue, not by a claim about its look: a muted moss green,
 * the core a little deeper, which nothing else in the field has. Red reads as blood or a vessel, a grey blue
 * as an instrument left in the cavity, and pink, lavender and ivory are cortex, dura and white matter. */
export const WALL_TISSUE_SRGB: Record<WallTissue, string> = {
  white: '#ebdcc6', grey: '#c89b91', rim: '#a0a76f', core: '#929a60', vessel: '#6e1c22',
};

/** Class of a region (by name and material), or null for labels that carry no wall tissue. */
export function wallTissueOf(name: string, material: string): WallTissue | null {
  if (material === 'vessel') return 'vessel';
  if (material === 'tumor') return /core/i.test(name) ? 'core' : 'rim';
  if (!(material === 'soft_tissue' || material === 'functional_region')) return null;
  if (/scalp|galea|subcutaneous|head tissue|skin|csf|ventric|fluid/i.test(name)) return null;
  return /white|tract|brainstem|callos|capsule/i.test(name) ? 'white' : 'grey';
}

const BLOCK = 8;
const K = TISSUE_CLASSES.length;

/** Smoothed class indicators on the cell grid, by 8³ blocks computed on demand. */
export class TissueClassField {
  private readonly owner: Uint16Array;
  private readonly shape: readonly [number, number, number];
  private readonly classOf: Int8Array;
  private readonly blocks = new Map<number, Float32Array>();
  private lastKey = -1;
  private lastBlock?: Float32Array;
  private readonly kernel: Float32Array;
  private readonly mass: number;
  private readonly deeper = new Float32Array(K);
  private readonly radius: number;
  constructor(owner: Uint16Array, shape: readonly [number, number, number], regions: ReadonlyArray<{id: number; name: string; material: string}>) {
    this.owner = owner; this.shape = shape;
    let maxId = 0;
    for (const r of regions) maxId = Math.max(maxId, r.id);
    this.classOf = new Int8Array(Math.max(maxId + 1, 65536)).fill(-1);
    for (const r of regions) { const c = wallTissueOf(r.name, r.material); if (c) this.classOf[r.id] = TISSUE_CLASSES.indexOf(c); }
    this.radius = Math.ceil(3 * TISSUE_SIGMA_CELLS);
    this.kernel = new Float32Array(2 * this.radius + 1);
    for (let i = -this.radius; i <= this.radius; i++) this.kernel[i + this.radius] = Math.exp(-(i * i) / (2 * TISSUE_SIGMA_CELLS ** 2));
    // The three separable passes use an unnormalised kernel.
    this.mass = this.kernel.reduce((a, b) => a + b, 0) ** 3;
  }
  private block(bx: number, by: number, bz: number) {
    const key = (bx * 4096 + by) * 4096 + bz;
    if (key === this.lastKey) return this.lastBlock!;
    let rows = this.blocks.get(key);
    if (!rows) this.blocks.set(key, rows = this.blur(bx, by, bz));
    this.lastKey = key;
    this.lastBlock = rows;
    return rows;
  }
  /** Smoothed indicators of one block (K values per cell, cell-major). */
  private blur(bx: number, by: number, bz: number) {
    const [nx, ny, nz] = this.shape;
    const r = this.radius, s = BLOCK + 2 * r, x0 = bx * BLOCK - r, y0 = by * BLOCK - r, z0 = bz * BLOCK - r;
    // Indicators on the padded block, then separable blur (z, y, x), keeping only the block's own cells.
    let a = new Float32Array(s * s * s * K);
    for (let x = 0; x < s; x++) for (let y = 0; y < s; y++) for (let z = 0; z < s; z++) {
      const X = x0 + x, Y = y0 + y, Z = z0 + z;
      if (X < 0 || Y < 0 || Z < 0 || X >= nx || Y >= ny || Z >= nz) continue;
      const c = this.classOf[this.owner[(X * ny + Y) * nz + Z]];
      if (c >= 0) a[((x * s + y) * s + z) * K + c] = 1;
    }
    // Each pass removes its two halos. The already filtered axes form
    // contiguous rows of K, BLOCK*K, then BLOCK*BLOCK*K values. Keep the
    // original z, y, x order and round to float32 after each pass.
    const k = this.kernel;
    for (let stride = K, axis = 2; axis >= 0; axis--, stride *= BLOCK) {
      const b = new Float32Array(a.length / s * BLOCK);
      let at = 0;
      for (let row = 0; row < a.length; row += s * stride) {
        for (let j = row, end = row + BLOCK * stride; j < end; j++) {
          let acc = 0;
          for (let i = 0; i < k.length; i++) acc += k[i] * a[j + i * stride];
          b[at++] = acc;
        }
      }
      a = b;
    }
    return a;
  }
  private cell(x: number, y: number, z: number, c: number) {
    const [nx, ny, nz] = this.shape;
    if (x < 0 || y < 0 || z < 0 || x >= nx || y >= ny || z >= nz) return 0;
    const b = this.block(Math.floor(x / BLOCK), Math.floor(y / BLOCK), Math.floor(z / BLOCK));
    return b[(((x % BLOCK) * BLOCK + (y % BLOCK)) * BLOCK + (z % BLOCK)) * K + c];
  }
  /** Trilinear smoothed indicators at a voxel point (cell centres at integers) into `out` (K values, raw). */
  sample(px: number, py: number, pz: number, out: Float32Array, nativeFront = false) {
    const x = Math.floor(px), y = Math.floor(py), z = Math.floor(pz), fx = px - x, fy = py - y, fz = pz - z;
    out.fill(0);
    // Within a block all eight rows share one buffer with fixed
    // strides. Boundary and out-of-grid probes use the general lookup below.
    if (nativeFront && x >= 0 && y >= 0 && z >= 0 &&
        x + 1 < this.shape[0] && y + 1 < this.shape[1] && z + 1 < this.shape[2] &&
        x % BLOCK < BLOCK - 1 && y % BLOCK < BLOCK - 1 && z % BLOCK < BLOCK - 1) {
      const rows = this.block(Math.floor(x / BLOCK), Math.floor(y / BLOCK), Math.floor(z / BLOCK));
      const at = ((x % BLOCK * BLOCK + y % BLOCK) * BLOCK + z % BLOCK) * K;
      for (let dx = 0; dx < 2; dx++) for (let dy = 0; dy < 2; dy++) {
        const xy = (dx ? fx : 1 - fx) * (dy ? fy : 1 - fy);
        const from = at + (dx * BLOCK + dy) * BLOCK * K;
        for (let dz = 0; dz < 2; dz++) {
          const w = xy * (dz ? fz : 1 - fz);
          for (let c = 0; c < K; c++) out[c] += w * rows[from + dz * K + c];
        }
      }
      return out;
    }
    for (let dx = 0; dx < 2; dx++) for (let dy = 0; dy < 2; dy++) for (let dz = 0; dz < 2; dz++) {
      const w = (dx ? fx : 1 - fx) * (dy ? fy : 1 - fy) * (dz ? fz : 1 - fz);
      if (w === 0) continue;
      if(nativeFront){
        // All classes of this corner are adjacent in one immutable block.
        // Keep the same order of Float32 additions at block boundaries.
        const i=x+dx,j=y+dy,k=z+dz;
        if(i<0||j<0||k<0||i>=this.shape[0]||j>=this.shape[1]||k>=this.shape[2])continue;
        const rows=this.block(Math.floor(i/BLOCK),Math.floor(j/BLOCK),Math.floor(k/BLOCK));
        const at=(((i%BLOCK)*BLOCK+j%BLOCK)*BLOCK+k%BLOCK)*K;
        for(let c=0;c<K;c++)out[c]+=w*rows[at+c];
      }else for (let c = 0; c < K; c++) out[c] += w * this.cell(x + dx, y + dy, z + dz, c);
    }
    return out;
  }
  /** Finish a supported, full-resolution surface sample with the usual
   * coverage-weighted probe one cell into the material. */
  finishNative(x:number,y:number,z:number,out:Float32Array,sum:number){
    const deeper=this.sample(x,y,z,this.deeper,true);
    const gain=1-sum/this.mass;
    for(let c=0;c<K;c++){out[c]+=gain*deeper[c];sum+=gain*deeper[c];}
    const grey=Math.max(0,.05*this.mass-sum);
    out[TISSUE_CLASSES.indexOf('grey')]+=grey;
    return sum+grey;
  }
  /** Sharpened, normalised class weights at the wall point `p` with tissue-side unit normal `q` (voxel units);
   * false where no tissue label is near (the caller keeps its fallback). */
  weights(px: number, py: number, pz: number, qx: number, qy: number, qz: number, out: Float32Array, nativeFront = false, pending?:DeepProbes) {
    if (nativeFront) {
      // Keep the label field continuous even where the retained side has little support.
      // A second, deeper probe fades in as the first loses coverage.
      this.sample(px + TISSUE_PROBE_CELLS*qx, py + TISSUE_PROBE_CELLS*qy, pz + TISSUE_PROBE_CELLS*qz, out, true);
      let sum = 0;
      for (let c = 0; c < K; c++) sum += out[c];
      if (sum < this.mass) {
        // Only a small illumination correction may lag. At gaps or
        // weak label support always do both probes on the first frame.
        if(pending&&sum>=.99*this.mass&&out[4]===0)pending.add(px+qx,py+qy,pz+qz,out);
        else sum=this.finishNative(px+qx,py+qy,pz+qz,out,sum);
      }
      for (let c = 0; c < K; c++) out[c] /= sum;
      return true;
    }
    for (const t of [TISSUE_PROBE_CELLS, 1, 1.8]) {
      this.sample(px + t * qx, py + t * qy, pz + t * qz, out);
      let sum = 0;
      for (let c = 0; c < K; c++) sum += out[c];
      if (sum < .05) continue;
      let total = 0;
      for (let c = 0; c < K; c++) { out[c] = sharpen(out[c] / sum); total += out[c]; }
      for (let c = 0; c < K; c++) out[c] /= total || 1;
      return true;
    }
    return false;
  }
}
const sharpen = (w: number) => { const t = Math.max(0, Math.min(1, (w - TISSUE_EDGE[0]) / (TISSUE_EDGE[1] - TISSUE_EDGE[0]))); return t * t * (3 - 2 * t) + 1e-4 * w; };

/** sRGB hex to linear RGB. */
export function linearOf(hex: string): [number, number, number] {
  const v = parseInt(hex.slice(1), 16), ch = (s: number) => { const c = s / 255; return c <= .04045 ? c / 12.92 : ((c + .055) / 1.055) ** 2.4; };
  return [ch((v >> 16) & 255), ch((v >> 8) & 255), ch(v & 255)];
}
export const WALL_TISSUE_LINEAR = TISSUE_CLASSES.map(c => linearOf(WALL_TISSUE_SRGB[c]));

/** Per-vertex tint (linear RGB, 3 per vertex) and tissue weights (white, grey, rim, core: 4 per vertex; vessel
 * is the remainder) of wall vertices; `normals` point into the retained tissue. */
export function wallTissueAttributes(field: TissueClassField, positions: Float32Array, normals: Float32Array,
  tint = new Float32Array(positions.length), tissue = new Float32Array(positions.length / 3 * 4), nativeFront = false, pending?:DeepProbes) {
  const w = new Float32Array(K), count = positions.length / 3, fallback = TISSUE_CLASSES.indexOf('grey');
  for (let v = 0; v < count; v++) {
    const qx = normals[3 * v], qy = normals[3 * v + 1], qz = normals[3 * v + 2], l = Math.hypot(qx, qy, qz) || 1;
    if(pending)pending.vertex=v;
    if (!field.weights(positions[3 * v], positions[3 * v + 1], positions[3 * v + 2], qx / l, qy / l, qz / l, w, nativeFront,pending)) { w.fill(0); w[fallback] = 1; }
    writeTissue(w,v,tint,tissue);
  }
  return {tint, tissue};
}

export function writeTissue(w:Float32Array,v:number,tint:Float32Array,tissue:Float32Array){
    let r = 0, g = 0, b = 0;
    for (let c = 0; c < K; c++) { const col = WALL_TISSUE_LINEAR[c]; r += w[c] * col[0]; g += w[c] * col[1]; b += w[c] * col[2]; }
    tint[3 * v] = r; tint[3 * v + 1] = g; tint[3 * v + 2] = b;
    for (let c = 0; c < 4; c++) tissue[4 * v + c] = w[c];
}

/** The only deferred part of the native first surface. The worker sees
 * rest-space lighting probes. It cannot change any physical attribute. */
export class DeepProbes {
  vertex=0;
  count=0;
  indices:Uint32Array;
  samples:Float64Array;
  constructor(size:number,sparse=false){
    const capacity=sparse?0:size;
    this.indices=new Uint32Array(capacity);
    this.samples=new Float64Array(8*capacity);
  }
  add(x:number,y:number,z:number,w:Float32Array){
    if(this.count===this.indices.length){
      const n=Math.max(16,2*this.count);
      const ids=new Uint32Array(n),values=new Float64Array(8*n);
      ids.set(this.indices);values.set(this.samples);
      this.indices=ids;this.samples=values;
    }
    const i=this.count++,at=8*i;
    this.indices[i]=this.vertex;
    this.samples[at]=x;this.samples[at+1]=y;this.samples[at+2]=z;
    this.samples.set(w,at+3);
  }
}

export function finishProbes(field:TissueClassField,samples:Float64Array,count:number,shared=false){
  const tint=shared?new Float32Array(samples.buffer,64*count,3*count):new Float32Array(3*count);
  const tissue=shared?new Float32Array(samples.buffer,76*count,4*count):new Float32Array(4*count);
  const w=new Float32Array(K);
  for(let i=0;i<count;i++){
    const k=8*i;
    let sum=0;
    for(let j=0;j<K;j++){w[j]=samples[k+3+j];sum+=w[j];}
    sum=field.finishNative(samples[k],samples[k+1],samples[k+2],w,sum);
    for(let j=0;j<K;j++)w[j]/=sum;
    writeTissue(w,i,tint,tissue);
  }
  return {tint,tissue};
}

/** Resident per-block cache, independent of transferred mesh buffers.
 * Integer views compare all six float bit patterns. The hash is only a
 * starting slot. Probe the old table before writing any new address. */
export class NativeTissueTable {
  private slots=new Uint32Array(0);
  private keys=new Int32Array(0);
  private values=new Float32Array(0);
  private w=new Float32Array(K);
  get bytes(){return this.keys.byteLength+this.values.byteLength+this.slots.byteLength+this.w.byteLength;}
  update(field:TissueClassField,positions:Float32Array,normals:Float32Array,refine:boolean){
    const count=positions.length/3,tint=new Float32Array(3*count),tissue=new Float32Array(4*count);
    const P=new Int32Array(positions.buffer,positions.byteOffset,positions.length);
    const N=new Int32Array(normals.buffer,normals.byteOffset,normals.length);
    const pending=refine?new DeepProbes(count,true):undefined;
    const hash=(i:number)=>{
      let h=0;
      for(let k=0;k<3;k++){h=Math.imul(h^P[i+k],0x9e3779b1);h=Math.imul(h^N[i+k],0x85ebca6b);}
      return (h^(h>>>16))&(this.slots.length-1);
    };
    let hits=0;
    for(let v=0;v<count;v++){
      const i=3*v;
      let found=-1;
      if(this.slots.length){
        for(let j=hash(i);this.slots[j];j=(j+1)&(this.slots.length-1)){
          const row=this.slots[j]-1;
          let k=0;
          while(k<3&&this.keys[6*row+k]===P[i+k]&&this.keys[6*row+3+k]===N[i+k])k++;
          if(k===3){found=7*row;break;}
        }
      }
      if(found>=0){
        hits++;
        for(let k=0;k<3;k++)tint[i+k]=this.values[found+k];
        for(let k=0;k<4;k++)tissue[4*v+k]=this.values[found+3+k];
      }else{
        if(pending)pending.vertex=v;
        const x=-normals[i],y=-normals[i+1],z=-normals[i+2],l=Math.hypot(x,y,z)||1;
        field.weights(positions[i],positions[i+1],positions[i+2],x/l,y/l,z/l,this.w,true,pending);
        writeTissue(this.w,v,tint,tissue);
      }
    }
    const capacity=2**Math.ceil(Math.log2(Math.max(count,8)));
    if(this.slots.length<2*count||this.slots.length>4*capacity){
      this.slots=new Uint32Array(2*capacity);
      this.keys=new Int32Array(6*capacity);
      this.values=new Float32Array(7*capacity);
    }else this.slots.fill(0);
    let next=0;
    for(let v=0;v<count;v++){
      if(pending&&next<pending.count&&pending.indices[next]===v){next++;continue;}
      const i=v*3;
      let j=hash(i);
      while(this.slots[j])j=(j+1)&(this.slots.length-1);
      this.slots[j]=v+1;
      for(let k=0;k<3;k++){
        this.keys[6*v+k]=P[i+k];this.keys[6*v+3+k]=N[i+k];
        this.values[7*v+k]=tint[i+k];
      }
      for(let k=0;k<4;k++)this.values[7*v+3+k]=tissue[4*v+k];
    }
    return {tint,tissue,hits,...(pending?.count?{probes:pending}:{})};
  }
}
