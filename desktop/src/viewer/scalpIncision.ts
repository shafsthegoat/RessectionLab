import type {OperativeExposureBody} from '../operative-exposure-types';
import type {Shape3} from './coordinates';
import {PlanarLoop} from './sourceSurfaceGeometry.ts';

type Column = {inside: number; outside: number; top: number; depth: number};
const neighbours = [[-1,0],[1,0],[0,-1],[0,1]] as const;

/** The host asset is authored in site-up working-grid columns. Match each source outline sample to
 * its nearest mobile/fixed column pair, including pairs that have no accepted cuts. */
export class ScalpIncision {
  readonly outer: PlanarLoop;
  readonly thickness: Float32Array;
  private readonly columns = new Map<number, Column>();
  private readonly samples: Array<Column | undefined>;
  private readonly nz: number;

  constructor(points: Float32Array, inner: Float32Array, hinge: Uint8Array, cells: readonly number[], shape: Shape3,
    owner?: Uint16Array) {
    this.nz = shape[2];
    this.outer = new PlanarLoop(points, [0,0,1]);
    const base = new PlanarLoop(inner, [0,0,1]);
    const tops = new Map<number,number>();
    const scalpRegions = new Set<number>();
    const mobile = new Set(cells);
    for (const id of cells) {
      const column = Math.floor(id / this.nz);
      tops.set(column, Math.max(tops.get(column) ?? -1, id % this.nz));
      if (owner?.[id]) scalpRegions.add(owner[id]);
    }
    const ny = shape[1];
    for (const [inside,top] of tops) {
      const x = Math.floor(inside / ny), y = inside % ny;
      neighbours.forEach(([dx,dy], side) => {
        if (x+dx < 0 || x+dx >= shape[0] || y+dy < 0 || y+dy >= ny) return;
        const outside = (x+dx)*ny+y+dy;
        // A sloping skin can end one or more cells lower on the fixed side. Air above its
        // highest shared attachment contributes no covering tissue. Other material does.
        let shared = top;
        if (owner) {
          while (shared >= 0 && !owner[outside*this.nz+shared]) shared--;
          if (shared < 0 || !mobile.has(inside*this.nz+shared) || !scalpRegions.has(owner[outside*this.nz+shared])) return;
        }
        if ((tops.get(outside) ?? -1) >= shared) return;
        this.columns.set(inside*4+side, {inside,outside,top:shared,depth:0});
      });
    }
    this.thickness = new Float32Array(hinge.length);
    this.samples = Array.from(hinge, (held, i) => {
      if (held) return;
      const point = points.subarray(3*i, 3*i+3);
      this.thickness[i] = Math.max(0, point[2]-base.query(point).outward);
      let best = 1.5**2, matched: Column | undefined;
      for (let x=Math.max(0,Math.floor(point[0])-2); x<=Math.min(shape[0]-1,Math.ceil(point[0])+2); x++) {
        for (let y=Math.max(0,Math.floor(point[1])-2); y<=Math.min(ny-1,Math.ceil(point[1])+2); y++) {
          neighbours.forEach(([dx,dy], side) => {
            const column = this.columns.get((x*ny+y)*4+side);
            const distance = (x+dx*.5-point[0])**2+(y+dy*.5-point[1])**2;
            if (column && distance < best) { matched=column; best=distance; }
          });
        }
      }
      return matched;
    });
  }

  update(body: OperativeExposureBody, sutured: ReadonlySet<number>) {
    const cuts = new Map<number,Set<number>>();
    for (const [a,b] of body.seamEdges) {
      if (a % this.nz !== b % this.nz) continue;
      const inside = Math.floor(a/this.nz), outside = Math.floor(b/this.nz);
      for (let side=0; side<4; side++) {
        const key = inside*4+side;
        if (this.columns.get(key)?.outside !== outside) continue;
        let levels = cuts.get(key);
        if (!levels) cuts.set(key, levels=new Set());
        levels.add(a % this.nz);
        break;
      }
    }
    for (const [key,column] of this.columns) {
      const levels = cuts.get(key);
      let below = column.top;
      while (levels?.has(below)) below--;
      column.depth = sutured.has(column.inside) ? 0 : column.top-below;
    }
  }

  depth(sample: number) { return Math.min(this.thickness[sample], this.samples[sample]?.depth ?? 0); }

  cell(sample: number, depth: number, mobile: boolean) {
    const column = this.samples[sample]!;
    const level = column.top - Math.min(column.depth-1, Math.floor(depth));
    return (mobile ? column.inside : column.outside)*this.nz+level;
  }
}
