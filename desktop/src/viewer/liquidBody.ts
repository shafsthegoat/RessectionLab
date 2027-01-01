/** The recorded free liquid as smooth bodies: one closed surface per face-connected set of wet cells (the
 * engine's pools), built from the liquid the engine records in each cell and holding that volume.
 *
 * Each body's cell amounts (fill fraction, overfilled cells included) are laid on a half-cell lattice and
 * low-passed (Gaussian, `LIQUID_BODY_SIGMA_MM`); the body is the region where that field exceeds a level chosen
 * so the enclosed volume equals the body's recorded volume (`LIQUID_BODY_VOLUME_TOLERANCE`). The surface is
 * extracted with surface nets (one vertex per crossing lattice cube, at the mean of its edge crossings) and
 * shaded with the field's gradient, so no cell face, block or stair step is drawn. The free surface of the
 * liquid is the body's upward faces wherever the engine's liquid ends; against the wall the body runs into the
 * drawn tissue along a smooth contact line. Positions are in voxel index space (cell centres at integers).
 *
 * The optics need the liquid's extent along each view ray: `opticalField` is every body's field divided by its
 * own level and halved, so 0.5 is every body's surface, on one lattice over all bodies. */
export const LIQUID_BODY_STEP=.5,LIQUID_BODY_SIGMA_MM=.6,LIQUID_BODY_VOLUME_TOLERANCE=.005;
/** A body holding less than this (mm3) is a numerical trace of the fluid ledger and is not drawn. */
export const LIQUID_BODY_MIN_MM3=1e-3;
const MARGIN=6;

export type LiquidBodyStats={cells:number;topCell:number;recordedMm3:number;drawnMm3:number;level:number;vertices:number;fullCells?:number;fullCellsInside?:number};
export type LiquidBodies={positions:Float32Array;normals:Float32Array;indices:Uint32Array;covered:Set<number>;bodies:LiquidBodyStats[];
  /** Per vertex, the index of its body in `components` (the face-connected wet cells, in `bodies` order). */
  vertexBody:Uint32Array;components:number[][];
  optical:{data:Uint8Array;size:[number,number,number];origin:[number,number,number]}|null};

/** `low` is the first sample of a field that covers only part of its lattice. Positions stay in the whole lattice. */
type Lattice={field:Float32Array;size:[number,number,number];origin:[number,number,number];low?:readonly number[]};

/** Face-connected components of the wet cells (the engine's pool definition). */
export function wetComponents(fluid:Record<string,number>,shape:readonly number[]){
  const [nx,ny,nz]=shape,wet=new Map<number,number>();
  for(const [k,v] of Object.entries(fluid))if(v>0&&Number.isFinite(v)){const id=Number(k);if(Number.isSafeInteger(id)&&id>=0&&id<nx*ny*nz)wet.set(id,v);}
  const seen=new Set<number>(),out:number[][]=[];
  for(const start of [...wet.keys()].sort((a,b)=>a-b)){
    if(seen.has(start))continue;
    const part=[start],queue=[start];seen.add(start);
    while(queue.length){const id=queue.pop()!,x=Math.floor(id/(ny*nz)),y=Math.floor(id/nz)%ny,z=id%nz;
      for(const [a,b,c] of [[1,0,0],[-1,0,0],[0,1,0],[0,-1,0],[0,0,1],[0,0,-1]]){
        const X=x+a,Y=y+b,Z=z+c;if(X<0||Y<0||Z<0||X>=nx||Y>=ny||Z>=nz)continue;
        const n=(X*ny+Y)*nz+Z;if(wet.has(n)&&!seen.has(n)){seen.add(n);part.push(n);queue.push(n);}}}
    out.push(part);
  }
  return {wet,components:out};
}

export function gaussianBlur(values:Float32Array,size:readonly number[],sigma:number){
  const radius=Math.max(1,Math.ceil(3*sigma)),kernel=new Float32Array(2*radius+1);let total=0;
  for(let k=-radius;k<=radius;k++){kernel[k+radius]=Math.exp(-k*k/(2*sigma*sigma));total+=kernel[k+radius];}
  for(let k=0;k<kernel.length;k++)kernel[k]/=total;
  const [sx,sy,sz]=size,stride=[sy*sz,sz,1],before=new Float32Array(values.length),row=new Float64Array(sz);
  // Rows of the last axis at a time, in memory order. Each row only reads and writes between the first and last
  // nonzero sample of its support: the samples outside would add zero.
  const rows=sx*sy,first=new Int32Array(rows),last=new Int32Array(rows);
  for(let axis=0;axis<3;axis++){
    before.set(values);
    for(let r=0;r<rows;r++){const base=r*sz;let a=0,b=sz-1;while(a<sz&&before[base+a]===0)a++;while(b>a&&before[base+b]===0)b--;first[r]=a;last[r]=a<sz?b:-1;}
    if(axis===2){
      for(let r=0;r<rows;r++)if(last[r]>=0)for(let i=Math.max(0,first[r]-radius),end=Math.min(sz-1,last[r]+radius),base=r*sz;i<=end;i++){let a=0;const lo=Math.max(-radius,first[r]-i),hi=Math.min(radius,last[r]-i);
        for(let k=lo;k<=hi;k++)a+=kernel[k+radius]*before[base+i+k];values[base+i]=a;}
      continue;
    }
    const n=size[axis],step=axis===0?sy:1;
    for(let r=0;r<rows;r++){
      const i=axis===0?Math.floor(r/sy):r%sy,lo=Math.max(-radius,-i),hi=Math.min(radius,n-1-i);
      let low=sz,high=-1;
      for(let k=lo;k<=hi;k++){const s=r+k*step;if(last[s]<0)continue;low=Math.min(low,first[s]);high=Math.max(high,last[s]);}
      if(high<0)continue;
      row.fill(0,low,high+1);
      for(let k=lo;k<=hi;k++){
        const s=r+k*step;
        if(last[s]<0)continue;
        const weight=kernel[k+radius],from=r*sz+k*stride[axis];
        for(let q=first[s];q<=last[s];q++)row[q]+=weight*before[from+q];
      }
      for(let q=low,base=r*sz;q<=high;q++)values[base+q]=row[q];
    }
  }
}

/** One body's field on the half-cell lattice: each cell's fill fraction on its 2 x 2 x 2 samples, low-passed. */
function bodyLattice(cells:number[],wet:Map<number,number>,shape:readonly number[],capacity:number,spacing:number):Lattice{
  const [,ny,nz]=shape,lo=[Infinity,Infinity,Infinity],hi=[-Infinity,-Infinity,-Infinity];
  const ijk=cells.map(id=>[Math.floor(id/(ny*nz)),Math.floor(id/nz)%ny,id%nz]);
  for(const p of ijk)for(let a=0;a<3;a++){lo[a]=Math.min(lo[a],p[a]);hi[a]=Math.max(hi[a],p[a]);}
  const size=[0,1,2].map(a=>2*(hi[a]-lo[a]+1)+2*MARGIN) as [number,number,number];
  const field=new Float32Array(size[0]*size[1]*size[2]);
  cells.forEach((id,n)=>{const fill=wet.get(id)!/capacity,[x,y,z]=ijk[n].map((v,a)=>MARGIN+2*(v-lo[a]));
    for(let a=0;a<2;a++)for(let b=0;b<2;b++)for(let c=0;c<2;c++)field[((x+a)*size[1]+y+b)*size[2]+z+c]+=fill;});
  gaussianBlur(field,size,LIQUID_BODY_SIGMA_MM/(spacing*LIQUID_BODY_STEP));
  // Sample n of axis a sits at index lo - 0.25 + 0.5 (n - MARGIN): two samples inside each cell.
  return {field,size,origin:[0,1,2].map(a=>lo[a]-.25-LIQUID_BODY_STEP*MARGIN) as [number,number,number]};
}

const CUBE_EDGES=Uint8Array.of(0,1,2,3,4,5,6,7,0,2,1,3,4,6,5,7,0,4,1,5,2,6,3,7);
/** Surface nets of {field > level}: vertices in lattice coordinates, outward-wound triangles, outward normals
 * (minus the field gradient) and the enclosed volume (lattice units). */
export function surfaceNets(l:Lattice,level:number,withNormals:boolean,insideSample?:(index:number)=>void,cubes?:number[]){
  const {field,size:[sx,sy,sz],low}=l,[ox,oy,oz]=low??[0,0,0],X=sy*sz,Y=sz,cx=(sy-1)*(sz-1),cy=sz-1,cube=new Int32Array((sx-1)*cx).fill(-1);
  const inside=new Uint8Array(field.length);
  for(let i=0;i<field.length;i++)if(field[i]>level)inside[i]=1;
  const pos:number[]=[],tri:number[]=[],corner=new Float32Array(8),at=[0,1,Y,Y+1,X,X+1,X+Y,X+Y+1];
  for(let i=0;i<sx-1;i++)for(let j=0;j<sy-1;j++){
    const base=i*X+j*Y;
    let next=inside[base]+inside[base+Y]+inside[base+X]+inside[base+X+Y];
    for(let k=0;k<sz-1;k++){
      const p=base+k,held=next;
      next=inside[p+1]+inside[p+Y+1]+inside[p+X+1]+inside[p+X+Y+1];
      const count=held+next;
      if(count===0||count===8)continue;
      for(let c=0;c<8;c++)corner[c]=field[p+at[c]]-level;
      let x=0,y=0,z=0,n=0;
      for(let e=0;e<24;e+=2){const a=CUBE_EDGES[e],b=CUBE_EDGES[e+1],va=corner[a],vb=corner[b];if((va>0)===(vb>0))continue;
        const t=va/(va-vb);x+=(a>>2&1)+t*((b>>2&1)-(a>>2&1));y+=(a>>1&1)+t*((b>>1&1)-(a>>1&1));z+=(a&1)+t*((b&1)-(a&1));n++;}
      cube[i*cx+j*cy+k]=pos.length/3;pos.push(ox+i+x/n,oy+j+y/n,oz+k+z/n);cubes?.push(ox+i,oy+j,oz+k);
    }
  }
  const quad=(a:number,b:number,c:number,d:number,flip:boolean,interior:number)=>{if(a<0||b<0||c<0||d<0)return;
    insideSample?.(interior);
    if(flip)tri.push(a,c,b,a,d,c);else tri.push(a,b,c,a,c,d);};
  for(let i=1;i<sx-1;i++)for(let j=1;j<sy-1;j++)for(let k=1,p=i*X+j*Y+1,q=i*cx+j*cy+1;k<sz-1;k++,p++,q++){
    const v=inside[p];
    // Edge (i,j,k)-(i+1,j,k) and its four cubes around +x; likewise +y and +z (right-handed cycles).
    if(inside[p+X]!==v)quad(cube[q-cy-1],cube[q-1],cube[q],cube[q-cy],!v,v?p:p+X);
    if(inside[p+Y]!==v)quad(cube[q-cx-1],cube[q-cx],cube[q],cube[q-1],!v,v?p:p+Y);
    if(inside[p+1]!==v)quad(cube[q-cx-cy],cube[q-cy],cube[q],cube[q-cx],!v,v?p:p+1);
  }
  let volume=0;
  for(let t=0;t<tri.length;t+=3){const a=3*tri[t],b=3*tri[t+1],c=3*tri[t+2];
    volume+=(pos[a]*(pos[b+1]*pos[c+2]-pos[b+2]*pos[c+1])-pos[a+1]*(pos[b]*pos[c+2]-pos[b+2]*pos[c])+pos[a+2]*(pos[b]*pos[c+1]-pos[b+1]*pos[c]))/6;}
  const normals = withNormals ? fieldNormals(l, pos) : null;
  return {pos,tri,normals,volume};
}

/** Outward normals at lattice coordinates, from the trilinear gradient.
 * A smoothed field may supply the lighting of a measured boundary. */
export function fieldNormals(l: Lattice, pos: ArrayLike<number>) {
  const {field, size:[sx,sy,sz], low} = l, X = sy*sz, Y = sz, [ox,oy,oz] = low ?? [0,0,0];
  const normals=new Float32Array(pos.length);
  const size=[sx,sy,sz],stride=[X,Y,1],index=[0,0,0];
  for(let v=0;v<pos.length/3;v++){
    const x=pos[3*v],y=pos[3*v+1],z=pos[3*v+2],fx=x-Math.floor(x),fy=y-Math.floor(y),fz=z-Math.floor(z),
      i=Math.floor(x)-ox,j=Math.floor(y)-oy,k=Math.floor(z)-oz;
    for(let axis=0;axis<3;axis++){let s=0;
      for(let c=0;c<8;c++){
        const a=c>>2&1,b=c>>1&1,d=c&1;
        index[0]=Math.min(sx-1,i+a);index[1]=Math.min(sy-1,j+b);index[2]=Math.min(sz-1,k+d);
        const p=index[0]*X+index[1]*Y+index[2],w=stride[axis];
        s+=(a?fx:1-fx)*(b?fy:1-fy)*(d?fz:1-fz)*(field[index[axis]<size[axis]-1?p+w:p]-field[index[axis]>0?p-w:p]);
      }
      normals[3*v+axis]=-s;}
    const m=Math.hypot(normals[3*v],normals[3*v+1],normals[3*v+2])||1;
    for(let axis=0;axis<3;axis++)normals[3*v+axis]/=m;
  }
  return normals;
}

/** The level whose region holds `target` (lattice units): bisection on the sample count, then secant steps on
 * the surface's own enclosed volume. */
function volumeLevel(l:Lattice,target:number){
  let max=0;for(const v of l.field)max=Math.max(max,v);
  const count=(t:number)=>{let n=0;for(const v of l.field)if(v>t)n++;return n;};
  let a=0,b=max;
  for(let n=0;n<30;n++){const t=(a+b)/2;if(count(t)>target)a=t;else b=t;}
  let t0=Math.min(.5,(a+b)/2),v0=surfaceNets(l,t0,false).volume;
  if(Math.abs(v0-target)<=LIQUID_BODY_VOLUME_TOLERANCE*target)return t0;
  // Bracket on the surface volume (it falls as the level rises), then regula falsi.
  let lo=0,hi=max,vlo=Infinity,vhi=0;
  if(v0>target){lo=t0;vlo=v0;}else{hi=t0;vhi=v0;}
  for(let n=0;n<24;n++){
    const t=Number.isFinite(vlo)&&vhi<target&&vlo>target?lo+(hi-lo)*(vlo-target)/(vlo-vhi):(lo+hi)/2;
    const s=Math.min(hi-(hi-lo)*.02,Math.max(lo+(hi-lo)*.02,t)),v=surfaceNets(l,s,false).volume;
    if(Math.abs(v-target)<=LIQUID_BODY_VOLUME_TOLERANCE*target)return s;
    if(v>target){lo=s;vlo=v;}else{hi=s;vhi=v;}
  }
  return (lo+hi)/2;
}

/** Every wet cell's liquid as smooth bodies (see the module comment). `capacity` is the cell volume (mm3). */
export function liquidBodies(fluid:Record<string,number>,shape:readonly number[],capacity:number):LiquidBodies|null{
  const spacing=Math.cbrt(capacity),{wet,components}=wetComponents(fluid,shape);
  if(!wet.size)return null;
  const positions:number[]=[],normals:number[]=[],indices:number[]=[],covered=new Set<number>(),bodies:LiquidBodyStats[]=[],vertexBody:number[]=[];
  const drawn:{l:Lattice;level:number}[]=[];
  const unit=Math.pow(LIQUID_BODY_STEP,3)*capacity; // mm3 per lattice unit cube
  for(const [bodyIndex,cells] of components.entries()){
    for(const id of cells)covered.add(id);
    const recorded=cells.reduce((s,id)=>s+wet.get(id)!,0);
    let top=cells[0];for(const id of cells)if(id%shape[2]>top%shape[2])top=id;
    if(!(recorded>=LIQUID_BODY_MIN_MM3)){bodies.push({cells:cells.length,topCell:top,recordedMm3:recorded,drawnMm3:0,level:NaN,vertices:0});continue;}
    const l=bodyLattice(cells,wet,shape,capacity,spacing),level=volumeLevel(l,recorded/unit);
    const mesh=surfaceNets(l,level,true),base=positions.length/3;
    // A body under a few lattice cubes cannot be resolved by the level alone: scale it about its centre.
    let scale=1;const centre=[0,0,0],nv=mesh.pos.length/3;
    if(nv&&mesh.volume>0&&Math.abs(mesh.volume*unit-recorded)>LIQUID_BODY_VOLUME_TOLERANCE*recorded){
      scale=Math.cbrt(recorded/(mesh.volume*unit));
      for(let v=0;v<mesh.pos.length;v+=3)for(let a=0;a<3;a++)centre[a]+=mesh.pos[v+a]/nv;
    }
    for(let v=0;v<mesh.pos.length;v+=3)for(let a=0;a<3;a++){
      positions.push(l.origin[a]+LIQUID_BODY_STEP*(centre[a]+scale*(mesh.pos[v+a]-centre[a])));normals.push(mesh.normals![v+a]);}
    for(let v=0;v<nv;v++)vertexBody.push(bodyIndex);
    for(const t of mesh.tri)indices.push(base+t);
    // Cells holding at least half their volume whose centre lies inside the drawn body.
    const [,ny,nz]=shape;let full=0,inside=0;
    for(const id of cells){if(wet.get(id)!<.5*capacity)continue;full++;
      const x=Math.floor(id/(ny*nz)),y=Math.floor(id/nz)%ny,z=id%nz,[i,j,k]=[x,y,z].map((c,a)=>Math.round((c-.25-l.origin[a])/LIQUID_BODY_STEP));
      let s=0;for(let a=0;a<2;a++)for(let b=0;b<2;b++)for(let c=0;c<2;c++)s+=l.field[((i+a)*l.size[1]+j+b)*l.size[2]+k+c];
      if(s/8>level)inside++;}
    bodies.push({cells:cells.length,topCell:top,recordedMm3:recorded,drawnMm3:mesh.volume*unit*scale**3,level,vertices:nv,fullCells:full,fullCellsInside:inside});
    drawn.push({l,level});
  }
  if(!indices.length)return {positions:new Float32Array(),normals:new Float32Array(),indices:new Uint32Array(),covered,bodies,optical:null,vertexBody:new Uint32Array(),components};
  // One optical lattice over every drawn body (the bodies' lattices are aligned: same offset and step).
  const lo=[Infinity,Infinity,Infinity],hi=[-Infinity,-Infinity,-Infinity];
  for(const {l} of drawn)for(let a=0;a<3;a++){lo[a]=Math.min(lo[a],l.origin[a]);hi[a]=Math.max(hi[a],l.origin[a]+LIQUID_BODY_STEP*(l.size[a]-1));}
  const size=[0,1,2].map(a=>Math.round((hi[a]-lo[a])/LIQUID_BODY_STEP)+1) as [number,number,number];
  let optical:LiquidBodies['optical']=null;
  if(size.every(n=>n<=512)&&size[0]*size[1]*size[2]<=32*1024*1024){
    const data=new Uint8Array(size[0]*size[1]*size[2]);
    for(const {l,level} of drawn){
      const off=[0,1,2].map(a=>Math.round((l.origin[a]-lo[a])/LIQUID_BODY_STEP)),[sx,sy,sz]=l.size;
      for(let i=0;i<sx;i++)for(let j=0;j<sy;j++)for(let k=0;k<sz;k++){
        const v=Math.min(255,Math.round(255*.5*l.field[(i*sy+j)*sz+k]/level)),n=((i+off[0])*size[1]+j+off[1])*size[2]+k+off[2];
        if(v>data[n])data[n]=v;
      }
    }
    optical={data,size,origin:lo as [number,number,number]};
  }
  return {positions:new Float32Array(positions),normals:new Float32Array(normals),indices:new Uint32Array(indices),covered,bodies,optical,vertexBody:Uint32Array.from(vertexBody),components};
}

/** Where the liquid bodies are computed: a worker in a browser (the deferred tier of admission: the result is
 * installed when it arrives, tagged with its request), synchronously where there is no Worker (tests, where the
 * result is delivered before `request` returns). */
export type LiquidBodyBackend={request(seq:number,fluid:Record<string,number>,shape:readonly number[],capacity:number):void;dispose():void};
export type LiquidBodyBackendFactory=(onResult:(seq:number,result:LiquidBodies|null)=>void)=>LiquidBodyBackend;
export const liquidBodyBackend:LiquidBodyBackendFactory=onResult=>{
  if(typeof Worker!=='undefined'&&typeof window!=='undefined'){
    const worker=new Worker(new URL('./liquidBody.worker.ts',import.meta.url),{type:'module'});
    worker.onmessage=(event:MessageEvent<{seq:number;result?:LiquidBodies|null;error?:string}>)=>{
      if(event.data.error){console.error('liquid body worker:',event.data.error);onResult(event.data.seq,null);return;}
      onResult(event.data.seq,event.data.result??null);
    };
    return {request:(seq,fluid,shape,capacity)=>worker.postMessage({seq,fluid,shape:[...shape],capacity}),dispose:()=>worker.terminate()};
  }
  return {request:(seq,fluid,shape,capacity)=>onResult(seq,liquidBodies(fluid,shape,capacity)),dispose:()=>{}};
};
