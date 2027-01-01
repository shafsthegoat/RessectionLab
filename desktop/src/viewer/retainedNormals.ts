/** A soft light response on a hard coverage boundary. Accumulate the
 * oriented area of the exposed faces on a coarse lattice, convolve with
 * a separable binomial kernel, then interpolate at the exact corners.
 * Opposing faces of overlapping translated cells largely cancel. Lighting
 * cannot fill an absent sample, change depth or move a contact. */
import type {HeadGeometry} from './retainedHead.ts';

export function smoothRetainedNormals(part: HeadGeometry, spacing = 1.5) {
  const {positions: p, normals: n, indices: t} = part;
  if (!t.length) return;
  const lo = [Infinity, Infinity, Infinity], hi = [-Infinity, -Infinity, -Infinity];
  for (let i = 0; i < p.length; i += 3) for (let j = 0; j < 3; j++) {
    lo[j] = Math.min(lo[j], p[i+j]);
    hi[j] = Math.max(hi[j], p[i+j]);
  }
  const [nx, ny, nz] = hi.map((v,i) => Math.ceil((v-lo[i])/spacing)+8);
  const sx = 3*ny*nz, sy = 3*nz, sz = 3;
  // The held material can be outside the grid. Keep the lighting field
  // bounded even for widely separated, released parts.
  if (nx * ny * nz > 8_000_000) return;
  let volume = new Float32Array(nx*sx), scratch = new Float32Array(volume.length);
  const stencil = [0, sz, sy, sy+sz, sx, sx+sz, sx+sy, sx+sy+sz];
  const weights = new Float64Array(8);
  function at(x: number, y: number, z: number) {
    x = (x-lo[0])/spacing+3; y = (y-lo[1])/spacing+3; z = (z-lo[2])/spacing+3;
    const a = Math.floor(x), b = Math.floor(y), c = Math.floor(z);
    x -= a; y -= b; z -= c;
    const ab = (1-x)*(1-y), ay = (1-x)*y, xb = x*(1-y), xy = x*y;
    weights[0] = ab*(1-z); weights[1] = ab*z;
    weights[2] = ay*(1-z); weights[3] = ay*z;
    weights[4] = xb*(1-z); weights[5] = xb*z;
    weights[6] = xy*(1-z); weights[7] = xy*z;
    return a*sx+b*sy+c*sz;
  }
  // Each pair of triangles is one axis-aligned quad. Deposit its area at
  // the face centre, including the small faces of partially removed cells.
  for (let i = 0; i < t.length; i += 6) {
    const a = 3*t[i], b = 3*t[i+1], c = 3*t[i+2];
    const bx=p[b]-p[a], by=p[b+1]-p[a+1], bz=p[b+2]-p[a+2];
    const cx=p[c]-p[a], cy=p[c+1]-p[a+1], cz=p[c+2]-p[a+2];
    const x = by*cz-bz*cy, y = bz*cx-bx*cz, z = bx*cy-by*cx;
    const offset = at((p[a]+p[c])/2, (p[a+1]+p[c+1])/2, (p[a+2]+p[c+2])/2);
    for (let k = 0; k < 8; k++) {
      const o = offset+stencil[k], w = weights[k];
      volume[o] += x*w; volume[o+1] += y*w; volume[o+2] += z*w;
    }
  }
  // Padding means no nonzero input reaches the next row along an axis.
  for (const step of [sz, sy, sx]) {
    for (let i = 2*step; i < volume.length-2*step; i++)
      scratch[i] = (6*volume[i]+4*(volume[i-step]+volume[i+step])+volume[i-2*step]+volume[i+2*step])/16;
    [volume, scratch] = [scratch, volume];
  }
  for (let i = 0; i < p.length; i += 3) {
    const offset = at(p[i],p[i+1],p[i+2]);
    let x = 0, y = 0, z = 0;
    for (let k = 0; k < 8; k++) {
      const o = offset+stencil[k], w = weights[k];
      x += w*volume[o]; y += w*volume[o+1]; z += w*volume[o+2];
    }
    const length = Math.sqrt(x*x+y*y+z*z);
    if (length > 1e-6) {
      n[i] = x/length; n[i+1] = y/length; n[i+2] = z/length;
    }
  }
}

/** After smoothing, borrow the lighting normal where the reference and
 * the stationary membrane share a cell. Attenuate this correction at
 * the edge and reverse it for the underside. Coverage stays exact. */
export function sheetLighting(part: HeadGeometry, cells: Int32Array, reference: Float32Array) {
  const guide = new Map<number, number>();
  for (let i = 0; i < cells.length && 3*i+2 < reference.length; i++) {
    if (cells[i] >= 0) guide.set(cells[i], 3*i);
  }
  const n = part.normals;
  for (let i = 0; i < part.cells.length; i++) {
    const j = guide.get(part.cells[i]);
    if (j === undefined) continue;
    const k = 3*i, x = reference[j], y = reference[j+1], z = reference[j+2];
    const dot = n[k]*x + n[k+1]*y + n[k+2]*z;
    if (!Number.isFinite(dot) || !dot) continue;
    const w = 3*dot**3;
    const a = n[k]+w*x, b = n[k+1]+w*y, c = n[k+2]+w*z;
    const length = Math.hypot(a,b,c);
    n[k] = a/length; n[k+1] = b/length; n[k+2] = c/length;
  }
}

export function guideSheet(part: HeadGeometry, guide: {positions: Float32Array, normals: Float32Array}) {
  const bins = new Map<number, number[]>();
  const point = (v: number) => Math.floor(v/3);
  const key = (x: number, y: number, z: number) => x*1048576+y*1024+z;
  const {positions: p, normals: n} = guide;
  for (let i = 0; i<p.length; i+=3) {
    const k = key(point(p[i]),point(p[i+1]),point(p[i+2]));
    let a = bins.get(k);
    if (!a) bins.set(k, a=[0,0,0]);
    a[0]+=n[i];a[1]+=n[i+1];a[2]+=n[i+2];
  }
  const q = part.positions;
  for (let i=0; i<q.length; i+=3) {
    const kx=point(q[i]), ky=point(q[i+1]), kz=point(q[i+2]);
    let x=0, y=0, z=0;
    for (let u=kx-1; u<=kx+1; u++) for (let v=ky-1; v<=ky+1; v++) for (let w=kz-1; w<=kz+1; w++) {
      const a=bins.get(key(u,v,w));
      if (!a) continue;
      const weight = 1/(1+(u+.5-q[i]/3)**2+(v+.5-q[i+1]/3)**2+(w+.5-q[i+2]/3)**2);
      x+=a[0]*weight;y+=a[1]*weight;z+=a[2]*weight;
    }
    const norm=Math.hypot(x,y,z);
    if (norm>.001) {
      part.normals[i]=x/norm;part.normals[i+1]=y/norm;part.normals[i+2]=z/norm;
    }
  }
}
