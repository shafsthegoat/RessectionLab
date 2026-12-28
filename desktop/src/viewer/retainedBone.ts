import {directedLoops, type BandBase} from './materialBoundarySurface.ts';
import type {HeadCut} from './nativeHeadBand.ts';

type Section = {points:number[]; triangles:number[]; faces:number[];height:Float32Array};
type Point = number[];

/** When the last physical sample is gone, a non-cutting distance in
 * the next tissue cannot define a cap in the material just removed. */
export function cutEndsAtFace(base:BandBase, labels:Set<number>, cell:number, mask:number[],
    z:number, step:number, fronts:Map<number,Int8Array>) {
  const {n,shape}=base, stride=[shape[1]*shape[2],shape[2],1][z], sub=[n*n,n,1][z];
  const k=Math.floor(cell/stride)%shape[z]+step, next=cell+step*stride;
  if(k<0 || k>=shape[z] || labels.has(base.labels[next]))return false;
  const gap=fronts.get(next);
  // An unmeasured gap already extends the last cut distance in the band.
  if(!gap)return false;
  for(let s=0;s<n*n*n;s++) {
    if(Math.floor(s/sub)%n!==(step>0?n-1:0))continue;
    if(!(mask[s>>>5]&(1<<(s&31))) && gap[s-step*(n-1)*sub]>=0)return true;
  }
  return false;
}

// Split a source face on the vertical planes of a sample column, carrying
// the source barycentrics through the split. Coordinates here are lattice
// faces, not sample centres.
function clip(poly:Point[], a:number, edge:number, dir:number) {
  const out:Point[]=[];
  for(let i=0;i<poly.length;i++){
    const p=poly[i], q=poly[(i+1)%poly.length];
    const u=dir*(p[a]-edge),v=dir*(q[a]-edge);
    if(u>=0)out.push(p);
    if(u*v<0){
      const cut=p.map((x,k)=>x+(q[k]-x)*u/(u-v));
      cut[a]=edge;
      out.push(cut);
    }
  }
  return out;
}

/** Substitute exactly the columns that contain missing bone. Inside a
 * column the visible faces follow the boundary of the retained samples,
 * including undercuts. The upper edge meets the original registered sheet.
 * The lower edge uses a physical shelf and a strip to the inner sheet. */
export function retainedBone(base:BandBase, masks:Map<number,number[]>, labels:Set<number>,
    z:number, sign:number, lo:number, hi:number, top:Section, bottom:Section, exact=false, registration?:{i:number;j:number;ny:number}){
  const {n,shape}=base, x=(z+1)%3, y=(z+2)%3;
  const pitch=[shape[1]*shape[2],shape[2],1], bits=[n*n,n,1];
  const width=n*shape[y], columns=new Set<number>();
  for(const [c,mask] of masks){
    const i=n*(Math.floor(c/pitch[x])%shape[x]),j=n*(Math.floor(c/pitch[y])%shape[y]);
    for(let s=0;s<n*n*n;s++)if(!(mask[s>>>5]&(1<<(s&31))))
      columns.add((i+Math.floor(s/bits[x])%n)*width+j+Math.floor(s/bits[y])%n);
  }
  const start=Math.max(0,lo)*n, end=Math.min(shape[z],hi)*n;
  function owner(i:number,j:number,k:number){
    if(k<start||k>=end||i<0||j<0||i>=shape[x]*n||j>=width)return -1;
    const c=Math.floor(i/n)*pitch[x]+Math.floor(j/n)*pitch[y]+Math.floor(k/n)*pitch[z];
    if(!labels.has(base.labels[c]))return -1;
    const mask=masks.get(c);
    if(!mask)return c;
    const b=i%n*bits[x]+j%n*bits[y]+k%n*bits[z];
    return mask[b>>>5]&(1<<(b&31))?c:-1;
  }
  function surface(i:number,j:number,dir:number){
    for(let k=dir>0?end-n:start;k>=start&&k<end;k-=dir*n){
      const c=Math.floor(i/n)*pitch[x]+Math.floor(j/n)*pitch[y]+k/n*pitch[z];
      if(labels.has(base.labels[c]))return k+(dir>0?n:0);
    }
    return NaN;
  }
  function at(i:number,j:number){
    if(!registration)return NaN;
    const a=i-registration.i,b=j-registration.j;
    return b>=0 && b<registration.ny ? top.height[a*registration.ny+b] : NaN;
  }
  // Outer seam fragments are on the registered triangles. The upper
  // edge of each physical wall face must use the very same subdivision.
  const rim=new Map<number, Map<number,Point>>(),topCorner=new Set<number>();
  const crown=new Set<number>(),cut=new Set<number>(),seam=new Set<number>();
  let outside=false;
  const p:number[]=[], idx:number[]=[], owners:number[]=[], norms:number[]=[];
  const points=new Map<string,number>();
  function vertex(v:number[],a:number,d:number,cell:number){
    const key=v.slice(0,3).join(',');
    let t=points.get(key);
    if(t===undefined){
      t=owners.length;points.set(key,t);owners.push(cell);
      p.push(0,0,0);norms.push(0,0,0);
      p[3*t+x]=v[0]/n-.5;p[3*t+y]=v[1]/n-.5;p[3*t+z]=v[2]/n-.5;
    }
    if(outside)crown.add(t);else cut.add(t);
    norms[3*t+(x+a)%3]+=d;
    return t;
  }
  function quad(v:number[],a:number,d:number,cell:number){
    const u=(a+(d>0?1:2))%3, w=(a+(d>0?2:1))%3;
    const q0=vertex(v,a,d,cell);
    v[u]++;const q1=vertex(v,a,d,cell);
    v[w]++;const q2=vertex(v,a,d,cell);
    v[u]--;const q3=vertex(v,a,d,cell);
    idx.push(q0,q1,q2,q0,q2,q3);
  }
  for(const key of columns){
    const i=Math.floor(key/width), j=key%width;
    for(let k=start;k<end;k++){
      const c=owner(i,j,k);
      for(let a=0;a<3;a++)for(let d=-1;d<=1;d+=2){
        if(c<0 && (a===2 || columns.has(key+d*(a?1:width))))continue;
        const other=owner(i+(a===0?d:0),j+(a===1?d:0),k+(a===2?d:0));
        if((c<0)===(other<0))continue;
        const v=[i,j,k];if(d>0)v[a]++;
        const A=i+(a===0?d:0),B=j+(a===1?d:0),h=k+(sign>0?1:0);
        outside=!exact && (a===2? d===sign && h===surface(i,j,sign):
          sign*(h-(c>=0?surface(A,B,sign):surface(i,j,sign)))>0);
        quad(v,a,c<0?-d:d,c<0?other:c);
      }
    }
  }
  outside=false;
  const patches:HeadCut['patches']=[];
  // Below a lip, a ray that already left the last retained box must not
  // meet a registration step at the same edge. Continue the inner face
  // one neighbouring sample, without disturbing its intact outer face.
  const lower=new Set(columns), shelf=new Map<number,number>();
  for(const key of columns)for(const d of [-width,width,-1,1]){
    const k=key+d;
    if((d===1 && k%width===0) || (d===-1 && key%width===0))continue;
    if(lower.has(k))continue;
    const i=Math.floor(k/width), j=k%width;
    for(let r=sign>0?start:end-1;r>=start&&r<end;r+=sign){
      const c=owner(i,j,r);
      if(c<0)continue;
      lower.add(k);
      const h=r+(sign>0?0:1);
      shelf.set(k,h);
      quad([i,j,h],2,-sign,c);
      break;
    }
  }
  for(const [key,h] of shelf)for(let a=0;a<2;a++)for(const d of [-1,1]){
    const next=shelf.get(key+d*(a?1:width));
    if(next===undefined || (next-h)*sign<=0)continue;
    const i=Math.floor(key/width),j=key%width;
    for(let r=Math.min(h,next);r<Math.max(h,next);r++){
      const c=owner(i,j,r);
      if(c<0)continue;
      const v=[i,j,r];if(d>0)v[a]++;
      quad(v,a,d,c);
    }
  }
  let rimVertices=0, rimFallbacks=0, rims=0, welded=0;
  // Split a crossing edge at the support height. A single quad would
  // fold there, putting two oppositely wound triangles over the same area.
  function join(u:Point,v:Point,h:number,a:number,d:number,dir:number,self:boolean,c:number):void {
    const du=u[2]-h, dv=v[2]-h;
    if(du===0 && dv===0)return;
    if(du*dv<0){
      const touch=u.map((value,k)=>value+(v[k]-value)*du/(du-dv));
      touch[2]=h;
      join(u,touch,h,a,d,dir,self,c);
      join(touch,v,h,a,d,dir,self,c);
      return;
    }
    const side=(dir*(du+dv)>0?-d:d)*(self?-1:1);
    const winding=(a?1:-1)*(v[1-a]-u[1-a])*(du+dv);
    const b0=vertex(u,a,side,c),b1=vertex(v,a,side,c);
    const b2=dv?vertex([v[0],v[1],h],a,side,c):b1;
    const b3=du?vertex([u[0],u[1],h],a,side,c):b0;
    seam.add(b0);seam.add(b1);
    if(winding*side>0){
      if(dv)idx.push(b0,b1,b2);
      if(du)idx.push(b0,b2,b3);
    }else{
      if(dv)idx.push(b0,b2,b1);
      if(du)idx.push(b0,b3,b2);
    }
  }
  function table(section:Section, outer:boolean){
    const {points:p,triangles:t,faces}=section;
    const face:number[]=[],bary:number[]=[],triangles:number[]=[],sourceFaces:number[]=[],hidden:number[]=[];
    const domain=outer?columns:lower;
    outside=outer&&!exact;
    const dir=outer?sign:-sign, joined=new Map<number,number>();
    for(let f=0;f<faces.length;f++){
      const tri=[0,1,2].map(m=>{
        const v=t[3*f+m]*3;
        return [(p[v+x]+.5)*n,(p[v+y]+.5)*n,(p[v+z]+.5)*n,+(m===0),+(m===1),+(m===2)];
      });
      const minCell=(a:number)=>Math.floor(Math.min(tri[0][a],tri[1][a],tri[2][a]));
      const upper=(a:number)=>Math.ceil(Math.max(tri[0][a],tri[1][a],tri[2][a]));
      const i0=minCell(0),i1=upper(0),j0=minCell(1),j1=upper(1);
      let overlaps=false;
      for(let i=i0;i<i1&&!overlaps;i++)for(let j=j0;j<j1;j++)if(domain.has(i*width+j)){overlaps=true;break;}
      if(!overlaps)continue;
      hidden.push(faces[f]);
      for(let i=i0;i<i1;i++){
        const row=clip(clip(tri,0,i,1),0,i+1,-1);
        if(row.length<3)continue;
        for(let j=j0;j<j1;j++){
          const poly=clip(clip(row,1,j,1),1,j+1,-1);
          if(poly.length<3)continue;
          if(!domain.has(i*width+j)){
            const at=face.length;
            for(const v of poly){face.push(faces[f]);bary.push(v[3],v[4],v[5]);}
            for(let k=2;k<poly.length;k++){triangles.push(at,at+k-1,at+k);sourceFaces.push(faces[f]);}
            continue;
          }
          for(let k=0;k<poly.length;k++){
            const u=poly[k], v=poly[(k+1)%poly.length];
            for(let a=0;a<2;a++){
              if(u[a]!==v[a] || u[1-a]===v[1-a])continue;
              const d=u[a]===(a?j:i)?-1:u[a]===(a?j:i)+1?1:0;
              if(!d || domain.has(i*width+j+d*(a?1:width)))continue;
              const self=!outer && shelf.has(i*width+j);
              const l=i+(a||self?0:d),m=j+(!a||self?0:d);
              let r=dir>0?end-1:start,c=-1;
              for(;r>=start&&r<end;r-=dir){c=owner(l,m,r);if(c>=0)break;}
              if(c<0){rimFallbacks++;continue;}
              const h=r+(dir>0?1:0);
              const key=2*((i+(a===0&&d>0?1:0))*width+j+(a===1&&d>0?1:0))+a;
              joined.set(key,(joined.get(key)??0)+Math.abs(v[1-a]-u[1-a]));
              if (outer && !exact) {
                let edge=rim.get(key);
                if(!edge)rim.set(key,edge=new Map());
                for(const w of [u,v])edge.set(w[1-a],[...w.slice(0,3),c]);
                const start=[i,j,h];
                if(d>0)start[a]++;
                topCorner.add(vertex(start,a,-d,c));
                start[1-a]++;
                topCorner.add(vertex(start,a,-d,c));
              } else join(u,v,h,a,d,dir,self,c);
              rimVertices++;
            }
          }
        }
      }
    }
    // A rim is closed only if every projected edge meets the sheet,
    // including edges split across several source triangles.
    const footprint:number[]=[];
    for(const key of domain)footprint.push(key,key+width,key+width+1,key,key+width+1,key+1);
    for(const loop of directedLoops(footprint,()=>true)){
      rims++;
      if(loop.every((u,i)=>{
        const v=loop[(i+1)%loop.length],key=2*Math.min(u,v)+(Math.abs(u-v)===width?1:0);
        return (joined.get(key)??0)>1-1e-6;
      }))welded++;
    }
    if(hidden.length)patches.push({sheet:outer?'skullOuter':'skullInner',hidden:Uint32Array.from(hidden),
      patch:{face:Int32Array.from(face),bary:Float32Array.from(bary),triangles:Uint32Array.from(triangles),sourceFaces:Uint32Array.from(sourceFaces)}});
  }
  table(top,true);table(bottom,false);
  for(let v=0;v<norms.length;v+=3){
    const s=Math.hypot(norms[v],norms[v+1],norms[v+2]);
    if(s)for(let a=0;a<3;a++)norms[v+a]/=s;
    else norms[v+z]=sign;
  }
  if(!exact){
    // Round the inside of a step, preserving the outer lip. Across any four
    // columns at a corner a retained floor can meet a taller, continuous
    // neighbour. Fit toward the next sample plane by less than half a pitch.
    for(const t of cut){
      if(seam.has(t)||crown.has(t))continue;
      const i=Math.round((p[3*t+x]+.5)*n),j=Math.round((p[3*t+y]+.5)*n);
      const k=Math.round((p[3*t+z]+.5)*n);
      let entered=0,flanks=0,voids=0;
      for(let a=i-1;a<=i;a++)for(let b=j-1;b<=j;b++){
        const below=owner(a,b,k-(sign>0?1:0)),above=owner(a,b,k-(sign>0?0:1));
        if(below<0)voids++;
        else if(above<0)entered++;
        else flanks++;
      }
      if(!voids&&entered&&flanks)p[3*t+z]+=sign*.32/n;
    }
    // The physical roof can be displaced from the registered outer
    // triangle. Fit the last 2 mm of the wall to that triangle, reducing
    // the offset linearly to zero toward the bed. Do not lay a second
    // surface over unedited columns.
    const anchor=new Map<number,{from:number;to:number}>();
    const line=(t:number)=>Math.round((p[3*t+x]+.5)*n)*width+Math.round((p[3*t+y]+.5)*n);
    for(const t of topCorner){
      const key=line(t),i=Math.floor(key/width),j=key%width;
      const h=(at(i,j)+at(i-1,j)+at(i,j-1)+at(i-1,j-1))*.25;
      const from=p[3*t+z]*sign;
      if(Number.isFinite(h) && from<(anchor.get(key)?.from??Infinity))anchor.set(key,{from,to:h});
    }
    const sections=new Map<number,number[]>();
    for(const [key,edge] of rim){
      const a=key%2,uv=[...edge.values()].sort((u,v)=>u[1-a]-v[1-a]);
      const nodes:number[]=[];
      for(const q of uv){
        const coord=q[1-a],corner=Math.abs(coord-Math.round(coord))<1e-8;
        const ij=Math.round(q[0])*width+Math.round(q[1]);
        const h=anchor.get(ij);
        if(corner){
          if(h)h.to=sign*(q[2]/n-.5);
        }else{
          const t=vertex(q,2,sign,q[3]);
          if(!nodes.length || nodes[nodes.length-1]!==t)nodes.push(t);
          crown.add(t);seam.add(t);
        }
      }
      if(nodes.length)sections.set(key,nodes);
    }
    const corner=new Map<number,number>(),canonical=new Int32Array(owners.length);
    for(let t=0;t<owners.length;t++){
      canonical[t]=t;
      if(seam.has(t))continue;
      const key=line(t),h=anchor.get(key);
      if(!h)continue;
      const down=h.from-sign*p[3*t+z], extent=2/base.spacingMm;
      if(down>=extent)continue;
      const dz=Math.max(0,down);
      p[3*t+z]=sign*(h.to-dz*Math.max(.01,1+(h.to-h.from)/extent));
      if(down<=0){
        canonical[t]=corner.get(key)??t;
        corner.set(key,canonical[t]);
        crown.add(canonical[t]);
      }
    }
    // Replace each top edge by its ordered source fragments. Splitting
    // the adjacent wall triangle avoids both a T-junction and a chord
    // across two registered faces at different inclinations.
    function split(i:number,j:number,k:number,depth=0){
      if(i===j||i===k||j===k)return;
      for(let turn=0;turn<3;turn++){
        if(depth<3 && crown.has(i) && crown.has(j) && !seam.has(i) && !seam.has(j)){
          const u=line(i),v=line(j),d=Math.abs(u-v);
          const nodes=d===1||d===width ? sections.get(2*Math.min(u,v)+(d===width?1:0)) : undefined;
          if(nodes){
            let last=i;
            for(let q=0;q<nodes.length;q++){
              const next=nodes[u<v?q:nodes.length-1-q];
              split(last,next,k,depth+1);
              last=next;
            }
            split(last,j,k,depth+1);
            return;
          }
        }
        const r=i;i=j;j=k;k=r;
      }
      idx.push(i,j,k);
    }
    const faces=idx.splice(0);
    for(let q=0;q<faces.length;q+=3)split(canonical[faces[q]],canonical[faces[q+1]],canonical[faces[q+2]]);
    // Fit a continuous normal field on the retained boundary by averaging
    // the incident normals over the connected triangles. Keep the actual
    // positions for intersections, including at a thin remaining lip.
    const accum=new Float64Array(norms.length);
    for(let pass=0;pass<16;pass++){
      accum.fill(0);
      for(let t=0;t<idx.length;t+=3){
        const i=idx[t]*3,j=idx[t+1]*3,k=idx[t+2]*3;
        for(let a=0;a<3;a++){
          const w=norms[i+a]+norms[j+a]+norms[k+a];
          accum[i+a]+=w;accum[j+a]+=w;accum[k+a]+=w;
        }
      }
      for(let i=0;i<norms.length;i+=3){
        const s=Math.hypot(accum[i],accum[i+1],accum[i+2]);
        if(s>1e-9)for(let a=0;a<3;a++)norms[i+a]=accum[i+a]/s;
      }
    }
    // The lip shares the direction of the original outer table.
    // Heights are signed in the chosen local normal direction.
    for(const t of crown){
      const i=Math.round((p[3*t+x]+.5)*n),j=Math.round((p[3*t+y]+.5)*n);
      const a=at(i-1,j-1),b=at(i,j-1),c=at(i-1,j),d=at(i,j);
      const u=(a+c-b-d)*n*.5,v=(a+b-c-d)*n*.5;
      const m=Math.hypot(u,v,1);
      if(!Number.isFinite(m))continue;
      norms[t*3+x]=u/m;norms[t*3+y]=v/m;norms[t*3+z]=sign/m;
    }
  }
  const wall={positions:Float32Array.from(p),normals:Float32Array.from(norms),wall:Uint32Array.from(idx),owners:Int32Array.from(owners)};
  return {wall,patches,rims,welded,rimVertices,rimFallbacks,crown};
}
