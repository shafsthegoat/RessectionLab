import test from 'node:test';
import assert from 'node:assert/strict';
import {MaterialBandCore} from './materialBoundaryCore.ts';
import {boundedRimWalk,directedLoops} from './materialBoundarySurface.ts';

const n=4, shape=[24,16,16], quantumMm=.125/127;
const id=(x,y,z)=>(x*16+y)*16+z;
const height=(x,y)=>8.18+.028*(x-8)**2-.014*(y-8)**2;
const sheet={positions:[],normals:[],triangles:[]};
for(let i=0;i<=56;i++)for(let j=0;j<=40;j++){
  const x=i*.4,y=j*.4,v=i*41+j;
  sheet.positions.push(x,y,height(x,y));
  sheet.normals.push(-.056*(x-8),.028*(y-8),1);
  if(i&&j)sheet.triangles.push(v-42,v-1,v,v-42,v,v-41);
}
const pial={positions:Float32Array.from(sheet.positions),normals:Float32Array.from(sheet.normals),triangles:Uint32Array.from(sheet.triangles)};
const init={n,shape,spacingMm:1,labels:new Uint16Array(24*16*16).fill(7),pialRegions:[7],
  regions:[{id:7,name:'brain',material:'soft_tissue'}],outward:[.33,-.26,1],pial};
const request=rows=>({rows,quantumMm,uncutQuantumMm:.5/127,law:'pia-clipped-v2',nativeFront:true,digest:'rim'});
const centreX=(x,len)=>Math.min(8+len,Math.max(8-len,x));
const vector=([x,y,z],len)=>[centreX(x,len)-x,8.12-y,7.68-z];
function removal(len,radius,gapRows=false) {
  const rows=[];
  for(let x=3;x<=13;x++)for(let y=5;y<=11;y++)for(let z=5;z<=11;z++){
    const front=new Int8Array(64),pia=new Int8Array(64),words=[0,0];
    for(let s=0;s<64;s++){
      const a=x+(s>>4)/4-.375,b=y+(s>>2&3)/4-.375,c=z+(s&3)/4-.375;
      const d=Math.hypot(...vector([a,b,c],len))-radius;
      front[s]=Math.max(-127,Math.min(127,Math.round(d*254))) || (gapRows && z>=7+(x&1) ? 0 : d>0?1:-1);
      pia[s]=Math.max(-127,Math.min(127,Math.round((height(a,b)-c)/quantumMm)));
      if(pia[s]>0&&d>0)words[s>>5]|=1<<(s&31);
    }
    rows.push([id(x,y,z),7,words.map(w=>w>>>0),pia.every(v=>v===127)?null:Buffer.from(pia).toString('base64'),
      front.every(v=>v===127)?null:Buffer.from(front).toString('base64')]);
  }
  return rows;
}
function patchPoint(patch,v){
  const {positions,triangles}=pial;
  return [0,1,2].map(a=>[0,1,2].reduce((s,k)=>s+patch.bary[3*v+k]*positions[3*triangles[3*patch.face[v]+k]+a],0));
}
const point=(p,v)=>Array.from(p.subarray(3*v,3*v+3));
for(const gapRows of [false,true])for(const [len,r] of [[0,1.84],[1.66,1.42],[1.66,1.25]])
  test('native '+(len?'capsule':'sphere')+' R='+r+' intersects the curved sheet on a common rim'+(gapRows?' across a label gap':''),t=>{
  // Leave a staggered gap of other tissue and empty cells under the drawn
  // sheet. Only FIELD 6 companion distances describe the opening there.
  const labels=init.labels.slice();
  if(gapRows)for(let c=0;c<labels.length;c++)if(c%16>=7+((c>>4)&1))labels[c]=(c>>8)&1?0:6;
  const rows=removal(len,r,gapRows).flatMap(row=>{
    if(labels[row[0]]===7)return [row];
    return row[4]?[[-1-row[0],7,null,null,row[4]]]:[];
  });
  const band=new MaterialBandCore({...init,labels}).build({...request(rows),nativeGapRows:gapRows});
  let lowest=1,count=0;
  for(const part of [band,...band.nativeUpdate.tiles.values()])if(part){
    for(const v of new Set(part.wall)){
      const direction=vector(point(part.positions,v),len),normal=point(part.normals,v);
      const dot=direction.reduce((sum,x,a)=>sum+x*normal[a],0)/Math.hypot(...direction);
      lowest=Math.min(lowest,dot);
      count++;
    }
  }
  t.diagnostic(JSON.stringify({count,lowest}));
  assert.ok(count>1000&&lowest>0);
  const loops=directedLoops(band.patch.triangles,()=>true).map(loop=>loop.map(v=>patchPoint(band.patch,v)));
  const residual=p=>Math.abs(Math.hypot(...vector(p,len))-r);
  const sheetEdge=loops.sort((a,b)=>Math.max(...a.map(residual))-Math.max(...b.map(residual)))[0];
  const walls=directedLoops(band.wall, v=>band.pialFace[v]>=0);
  assert.equal(walls.length,1);
  const wallEdge=walls[0].map(v=>point(band.positions,v));
  assert.ok(sheetEdge.length>50);
  assert.equal(wallEdge.length,sheetEdge.length);
  assert.equal(band.stats.rimVertices,wallEdge.length);
  assert.equal(band.stats.rimFallbacks,0);
  const gap=Math.max(...sheetEdge.map(p=>Math.min(...wallEdge.map(q=>Math.hypot(...p.map((x,a)=>x-q[a]))))));
  const all=sheetEdge.concat(wallEdge);
  const front=Math.max(...all.map(residual)),surface=Math.max(...all.map(([x,y,z])=>Math.abs(height(x,y)-z)));
  t.diagnostic(JSON.stringify({points:wallEdge.length,gap,front,surface}));
  assert.ok(gap<1e-5 && front<.025 && surface<.003);
  for(const p of all)if(p.every(x=>Math.abs((x+.375)*4-Math.round((x+.375)*4))<1e-5))assert.ok(residual(p)<1e-5);
});

test('a local rim edit reuses the distant opening and equals a full native build',()=>{
  const positions=Float32Array.from([...pial.positions,...pial.positions.map((x,i)=>i%3?x:x+24)]);
  const normals=Float32Array.from([...pial.normals,...pial.normals]);
  const triangles=Uint32Array.from([...pial.triangles,...pial.triangles.map(i=>i+pial.positions.length/3)]);
  const scene={...init,pial:{positions,normals,triangles},shape:[48,16,16],labels:new Uint16Array(48*16*16).fill(7)};
  const core=new MaterialBandCore(scene);
  const distant=removal(0,1.42).map(([c,...fields])=>[c+24*256,...fields]);
  const first=core.build(request(distant));
  assert.equal(first.nativeUpdate.rebuiltRims,1);
  let prior=[];
  for(const local of [removal(0,1.31),removal(0,1.74),removal(1.66,1.42),[]]){
    const delta=core.apply({...request([]),set:local,drop:prior.map(r=>r[0])});
    const full=new MaterialBandCore(scene).build(request([...local,...distant]),{reference:true});
    assert.equal(delta.nativeUpdate.rebuiltRims,local.length?1:0);
    assert.equal(full.nativeUpdate.rebuiltRims,local.length?2:1);
    for(const key of ['wall','positions','normals','owners','patch','hidden','nodes','vertexNodes','vertexWeights','pialFace','pialBary','tissue','tint'])
      assert.deepEqual(delta[key],full[key],key);
    prior=local;
  }
  assert.ok(first.stats.nativeCache.tissueBytes>0);
  assert.ok(first.stats.nativeCache.depthNodes>0);
  assert.equal(first.stats.nativeCache.crossings,first.stats.nativeCache.interior);
  const empty=core.apply({...request([]),set:[],drop:distant.map(r=>r[0])});
  assert.deepEqual(empty.stats.nativeCache,{cells:0,gaps:0,fronts:0,rims:0,tissueTiles:0,tissueBytes:0,
    interior:0,crossings:0,depthNodes:0,exteriorNodes:0});
});

test('an interior distance edit touching the rim halo reuses its unchanged weld walk',()=>{
  const rows=removal(0,1.42);
  const core=new MaterialBandCore(init);
  const first=core.build(request(rows));
  const i=rows.findIndex(row=>row[0]===id(8,8,8));
  const changed=rows[i].slice(),front=Buffer.from(changed[4],'base64');
  front[0]++; // Negative both times, inside the cavity and away from the seam.
  changed[4]=front.toString('base64');
  rows[i]=changed;
  const delta=core.apply({...request([]),set:[changed],drop:[]});
  const fresh=new MaterialBandCore(init).build(request(rows),{reference:true});
  assert.ok(delta.nativeUpdate.reusedWalks>0);
  assert.equal(delta.nativeUpdate.rim,false);
  for(const key of ['wall','positions','normals','owners','patch','hidden','nodes','vertexNodes','vertexWeights','pialFace','pialBary','tissue','tint'])
    assert.deepEqual(first[key],fresh[key],key);
  const installed=new Map(first.nativeUpdate.tiles);
  assert.ok(delta.nativeUpdate.tiles.size<installed.size);
  for(const [key,tile] of delta.nativeUpdate.tiles){
    if(tile)installed.set(key,tile);
    else assert.ok(installed.delete(key));
  }
  assert.equal(installed.size,fresh.nativeUpdate.tiles.size);
  for(const [key,tile] of installed){
    const other=fresh.nativeUpdate.tiles.get(key);
    for(const name of ['wall','positions','normals','owners','nodes','vertexNodes','vertexWeights','tissue','tint','depthMm'])
      assert.deepEqual(tile[name],other[name],name);
  }
});

test('an incomplete signed rim uses measured parallel edges for lighting and keeps the raw miss count',()=>{
  const rows=removal(0,1.84,true);
  const buildWithout=(x,y)=>new MaterialBandCore(init).build({
    ...request(rows.filter(row=>row[0]!==id(x,y,8))),nativeGapRows:true});
  const near=buildWithout(6,8);
  assert.ok(near.stats.rimFallbacks>0);
  assert.equal(near.stats.rimEstimatedNormals,near.stats.rimFallbacks);
  assert.equal(near.stats.weldedLoops,1);
  assert.ok(near.normals.every(Number.isFinite));
  const far=buildWithout(7,7);
  assert.ok(far.stats.rimEstimatedNormals>0&&far.stats.rimEstimatedNormals<far.stats.rimFallbacks,
    'a larger unsupported gap is still missing');
});

test('a reflected native source still welds the cut to every clipped edge',()=>{
  const triangles=pial.triangles.slice();
  for(let i=0;i<triangles.length;i+=3)[triangles[i],triangles[i+1]]=[triangles[i+1],triangles[i]];
  const band=new MaterialBandCore({...init,pial:{...pial,triangles}}).build(request(removal(0,1.84)));
  assert.equal(band.weldReport[0].flipped,true);
  assert.equal(band.stats.flippedLoops,1);
  const loops=directedLoops(band.wall,v=>band.pialFace[v]>=0);
  assert.equal(loops.length,1);
  assert.equal(loops[0].length,band.weldReport[0].pial);
});

test('the bounded walk can backtrack at a notch but cannot span a missing edge',()=>{
  // A greedy move to (1,0) has no successor. The alternate walk can
  // advance along the other loop without exceeding 0.5 mm.
  const d=[[0,.21,.24],[.01,1,.1],[1,1,.2]];
  const walk=()=>boundedRimWalk(3,3,(i,j)=>d[i][j],.5**2);
  assert.deepEqual([...walk()],[0,0,1,1,1,0]);
  d[0][2]=.251;
  assert.equal(walk(),null);
});

for(const kerf of [false,true])test('pial union of a sphere and '+(kerf?'a crossing capsule':'an overlapping sphere')+' ignores a vessel extension',t=>{
  const labels=init.labels.map((_,c)=>c%16<7?7:6);
  const outsideCell=id(6,8,13);
  labels[outsideCell]=13;
  const scene={...init,labels,regions:[...init.regions,{id:13,name:'Vein',material:'vessel'}]};
  const edits=[];
  for(let x=3;x<=13;x++)for(let y=4;y<=12;y++)for(let z=5;z<=10;z++){
    const cell=id(x,y,z),gap=labels[cell]!==7;
    const front=new Int8Array(64),words=[0,0];
    for(let s=0;s<64;s++){
      const a=x+(s>>4)/4-.375,b=y+(s>>2&3)/4-.375,c=z+(s&3)/4-.375;
      const sphere=Math.hypot(a-7.34,b-8,c-7.7)-1.75;
      const second=kerf?Math.hypot(a-centreX(a,2.8),b-8.23,c-8)-.85:Math.hypot(a-9.1,b-8.1,c-7.6)-1.49;
      const d=Math.min(sphere,second);
      front[s]=Math.max(-127,Math.min(127,Math.round(d*254))) || (gap?0:d>0?1:-1);
      if(d>0)words[s>>5]|=1<<(s&31);
    }
    if(!front.every(d=>d===127))edits.push([gap?-1-cell:cell,7,gap?null:words.map(w=>w>>>0),null,Buffer.from(front).toString('base64')]);
  }
  const build=rows=>new MaterialBandCore(scene).build({...request(rows),nativeGapRows:true});
  const expected=build(edits);
  const vessel=[-1-id(6,8,8)-labels.length,13,null,null,Buffer.alloc(64,129).toString('base64')];
  // A physical cut vein above the pia must not create its own cortical wall.
  const external=[outsideCell,13,[0,0],null,Buffer.alloc(64,129).toString('base64')];
  const band=build([...edits,vessel,external]);
  const {rimVertices,rimFallbacks,pialLoops,wallLoops,weldedLoops}=band.stats;
  t.diagnostic(JSON.stringify({rimVertices,rimFallbacks,pialLoops,wallLoops,weldedLoops}));
  assert.ok(rimVertices>100);
  assert.deepEqual([rimFallbacks,pialLoops,wallLoops,weldedLoops],[0,1,1,1]);
  const distances=([x,y,z])=>[Math.hypot(x-7.34,y-8,z-7.7)-1.75,
    kerf?Math.hypot(x-centreX(x,2.8),y-8.23,z-8)-.85:Math.hypot(x-9.1,y-8.1,z-7.6)-1.49];
  // The offset solids are convex. Three corners in one prove the entire
  // triangle is covered. Subdivide only where a face straddles the junction.
  const midpoint=(a,b)=>a.map((x,i)=>(x+b[i])/2);
  let bound=0,faces=0;
  function check(a,b,c,level=0){
    const d=[a,b,c].map(distances);
    const excess=Math.min(...[0,1].map(i=>Math.max(...d.map(row=>row[i]))));
    if(excess<.125){bound=Math.max(bound,excess);return;}
    assert.ok(level<8,'wall more than half a substep outside both edits '+JSON.stringify({a,b,c}));
    const ab=midpoint(a,b),bc=midpoint(b,c),ca=midpoint(c,a);
    for(const sub of [[a,ab,ca],[b,bc,ab],[c,ca,bc],[ab,bc,ca]])check(...sub,level+1);
  }
  for(const part of [band,...band.nativeUpdate.tiles.values()])if(part){
    for(let i=0;i<part.wall.length;i+=3){
      check(...Array.from(part.wall.subarray(i,i+3),v=>point(part.positions,v)));
      faces++;
    }
  }
  t.diagnostic(JSON.stringify({faces,bound}));
  assert.ok(faces>1000);
  // Resolve the bisector to a fifth of a substep. Every vertex in this
  // strip must lie on both surfaces within the stated distance.
  let crease=0,rimCrease=0,n=0,nrim=0;
  for(const part of [band,...band.nativeUpdate.tiles.values()])if(part){
    for(const v of new Set(part.wall)){
      const [a,b]=distances(point(part.positions,v));
      if(Math.abs(a-b)<.05){
        const residual=Math.max(Math.abs(a),Math.abs(b));
        if(part.pialFace[v]>=0){nrim++;rimCrease=Math.max(rimCrease,residual);}
        else {n++;crease=Math.max(crease,residual);}
      }
    }
  }
  t.diagnostic(JSON.stringify({crease,rimCrease,n,nrim}));
  assert.ok(n>10&&nrim>0&&crease<.09&&rimCrease<.06);

  for(const key of ['positions','wall','patch','hidden'])assert.deepEqual(band[key],expected[key]);
});

test('native shading across a spherical section is continuous through tile, cell and sub-sample planes',async t=>{
  const {NativeFrontTiles}=await import('./nativeFrontTiles.ts');
  const {NATIVE_WALL_LIGHT:light,CAVITY_STEEP_AMBIENT,CORRIDOR_FILL,LAMP_WORKING_DISTANCE_MM:distance,
    WALL_WRAP,WALL_SCATTER_TINT,CAVITY_LAMP_WHITE,CAVITY_DEPTH_FALLOFF_MM}=await import('./cavityWallFinish.ts');
  const {PialDepthIndex}=await import('./pialDepthIndex.ts');
  const {TissueClassField,wallTissueAttributes}=await import('./cavityTissue.ts');
  const field=new TissueClassField(init.labels.map((_,c)=>(c>>8)<7?7:(c>>8)<9?8:9),shape,
    [...init.regions,{id:8,name:'White matter',material:'soft_tissue'},{id:9,name:'Tumour rim',material:'tumor'}]);
  const tiles=new NativeFrontTiles(init,quantumMm,new PialDepthIndex(pial.positions,pial.normals,pial.triangles),true);
  const positions=[],inward=[];
  // 0.01 mm arc steps from a grazing wall through the floor to the opposite wall.
  for(let s=-290;s<=290;s++){
    const a=.01*s/2,x=Math.sin(a),z=-Math.cos(a);
    positions.push(8+2*x,8,8+2*z);inward.push(x,0,z);
  }
  const pos=Float32Array.from(positions),depth=tiles.depths(pos);
  const {tint,tissue}=wallTissueAttributes(field,pos,Float32Array.from(inward),undefined,undefined,true);
  // Native diffuse terms under a unit coaxial lamp, before local occlusion, relief and specular.
  const mix=(a,b,t)=>a+(b-a)*t;
  let step=0,first,prev,floor;const bowl=[];
  const apertureAt=depth=>(light.deep+(1-light.deep-light.scatter)*Math.exp(-light.decayPerMm*depth)
    +light.scatter*Math.exp(-light.scatterDecayPerMm*depth))*(distance/(distance+depth))**2;
  assert.equal(apertureAt(0),1);
  assert.ok(apertureAt(2)>apertureAt(10)&&apertureAt(10)>apertureAt(20)&&apertureAt(20)>.25);
  for(let v=0;v<depth.length;v++){
    const open=-inward[3*v+2],d=depth[v],w=tissue.subarray(4*v,4*v+4);
    const wrap=w.reduce((s,x,i)=>s+x*WALL_WRAP[i],0);
    const wrapGain=Math.min(2.2,(open+wrap)/((1+wrap)*open));
    const aperture=apertureAt(d);
    const t=Math.max(0,(d-.3)/(CAVITY_DEPTH_FALLOFF_MM-.3)),fall=t*t*(3-2*t);
    const fill=CORRIDOR_FILL*mix(1,.75,fall)*mix(CAVITY_STEEP_AMBIENT,1,open)*mix(light.wallFill,light.floorFill,open);
    // Hold tissue class fixed on a hemispherical bowl under a planar
    // opening. Isolate its lighting from the mixed-tissue continuity check.
    const h=2*open,ratio=Math.max(0,(h-.3)/(CAVITY_DEPTH_FALLOFF_MM-.3));
    const ambient=CORRIDOR_FILL*mix(1,.75,ratio*ratio*(3-2*ratio))*mix(CAVITY_STEEP_AMBIENT,1,open)*mix(light.wallFill,light.floorFill,open);
    const diffuse=open*mix(light.grazing,1,open)*mix(1,Math.min(2.2,(open+WALL_WRAP[0])/((1+WALL_WRAP[0])*open)),WALL_SCATTER_TINT[0][0]);
    bowl.push(apertureAt(h)*(diffuse+ambient));
    const rgb=Array.from(tint.subarray(3*v,3*v+3),(x,k)=>{
      const scatter=w.reduce((s,a,i)=>s+a*WALL_SCATTER_TINT[i][k],0);
      return x*CAVITY_LAMP_WHITE[k]*aperture*(open*mix(light.grazing,1,open)*mix(1,wrapGain,scatter)+fill);
    });
    if(prev)step=Math.max(step,...rgb.map((x,k)=>Math.abs(x-prev[k])));
    if(!v)first=rgb;
    if(v===290)floor=rgb;
    prev=rgb;
  }
  // A bowl must not read as a ball: its floor is no brighter than the wall 40 and 60 degrees up either side.
  const at=deg=>bowl[290-Math.round(deg*Math.PI/180/.005)];
  t.diagnostic(JSON.stringify({step,first,floor,bowl:[0,40,60].map(at)}));
  assert.ok(at(0)<=at(40)*1.02&&at(0)<=at(60)*1.02);
  assert.ok(step<.01,'less than 1% linear RGB per 0.01 mm');
  // Split at an arbitrary tile seam. Duplicated vertices have exactly the same inputs.
  const band=new MaterialBandCore(init).build(request(removal(0,1.84))),seen=new Map();
  let shared=0;
  for(const part of [band,...band.nativeUpdate.tiles.values()])if(part)for(const v of new Set(part.wall)){
    const key=point(part.positions,v).join(),attributes=[part.depthMm[v],...point(part.tint,v),...point(part.normals,v)];
    if(seen.has(key)){assert.deepEqual(attributes,seen.get(key));shared++;}
    seen.set(key,attributes);
  }
  assert.ok(shared>100);
});

test('a stroke-limited shaft keeps every sample and rounds the pinned inner silhouette',t=>{
  const x0=8.08,y0=8.06,radius=1.78,rows=[],raw=new Map();
  const pia=new Map(removal(0,radius).map(row=>[row[0],row[3]]));
  for(let x=5;x<=11;x++)for(let y=5;y<=11;y++)for(let z=2;z<=10;z++){
    const front=new Int8Array(64),mask=[0,0];
    for(let s=0;s<64;s++){
      const a=x+(s>>4)/4-.375,b=y+((s>>2)&3)/4-.375,h=z+(s&3)/4-.375;
      const d=Math.max(3.43-h,Math.hypot(a-x0,b-y0)-radius);
      // The moving tube reached farther than the samples paid for by the stroke.
      front[s]=Math.max(-127,Math.min(127,Math.round((d-.44)*254)));
      if(d>0){mask[s>>5]|=1<<(s&31);front[s]=Math.max(1,front[s]);}
    }
    const cell=id(x,y,z);
    raw.set(cell,front);
    rows.push([cell,7,mask.map(w=>w>>>0),pia.get(cell)??null,Buffer.from(front).toString('base64')]);
  }
  const core=new MaterialBandCore(init),band=core.build({...request(rows),nativeGapRows:true});
  assert.equal(band.stats.rimFallbacks,0);
  let changed=0;
  for(const [cell,front] of band.nativeUpdate.clip)if(front)front.forEach((d,s)=>{
    const src=raw.get(cell)[s];
    assert.equal(Math.sign(d),Math.sign(src));
    if(src!==d)changed++;
  });
  const error=result=>{
    let worst=0,count=0;
    for(const tile of result.nativeUpdate.tiles.values())if(tile)for(const v of new Set(tile.wall)){
      const [x,y,z]=point(tile.positions,v);
      if(z>4.5&&z<7){
        count++;worst=Math.max(worst,Math.abs(Math.hypot(x-x0,y-y0)-radius));
      }
    }
    assert.ok(count>100);
    return worst;
  };
  const before=error(new MaterialBandCore(init).build(request(rows))),after=error(band);
  t.diagnostic(JSON.stringify({changed,before,after}));
  assert.ok(changed>0&&after<before/2);
  assert.ok(after<.125,'silhouette within half a sub-sample');
  // Retiring a row must also restore its neighbours' interpolation stencils.
  const drop=[id(6,8,6)],delta=core.apply({...request([]),set:[],drop});
  const full=new MaterialBandCore(init).build({...request(rows.filter(r=>r[0]!==drop[0])),nativeGapRows:true});
  for(const [key,tile] of delta.nativeUpdate.tiles)for(const attr of ['positions','wall','normals','tint'])
    assert.deepEqual(tile?.[attr],full.nativeUpdate.tiles.get(key)?.[attr]);
});

test('reusing sliver corners across motion and a cut gives the fresh guarded pose',async()=>{
  const {NativeCorticalMotion}=await import('./nativeCorticalMotion.ts');
  const affine=[[1,0,0,0],[0,1,0,0],[0,0,1,0],[0,0,0,1]];
  const load={};
  for(let i=0;i<24*16*16;i++)load[i]=[Math.sin(i),Math.cos(i),Math.sin(3*i)];
  const make=rows=>new NativeCorticalMotion(shape,affine,rows,()=>true);
  const held=make({});
  const core=new MaterialBandCore(init);
  for(const radius of [1.31,1.64]){
    const band=core.build(request(removal(0,radius)));
    const parts=[band,...band.nativeUpdate.tiles.values()].filter(Boolean);
    for(const rows of [load,{},load]){
      held.update(rows).protect(parts);
      const fresh=make(rows);
      fresh.protect(parts);
      for(const part of parts){
        const reference=fresh.pose(part);
        assert.deepEqual(held.pose(part),reference);
        const offsets=new Float32Array(reference.motion.length);
        held.offsets(part.positions,offsets);
        assert.deepEqual(offsets,reference.motion);
      }
    }
  }
});

test('under load the patch and every native wall piece share one RAS displacement field',async t=>{
  const {NativeCorticalMotion}=await import('./nativeCorticalMotion.ts');
  const {posePialPatch}=await import('./materialBoundaryDisplay.ts');
  const {BufferGeometry,BufferAttribute,Vector3}=await import('three');
  const rows=removal(0,1.84,true);
  const band=new MaterialBandCore(init).build({...request(rows),nativeGapRows:true});
  const {rimVertices,rimFallbacks,pialLoops,wallLoops,weldedLoops}=band.stats;
  assert.deepEqual([rimFallbacks,pialLoops,wallLoops,weldedLoops],[0,1,1,1]);
  const affine=[[0,-1,0,10],[1,0,0,11],[0,0,1,12],[0,0,0,1]],field={};
  const delta=(x,y,z)=>[.03*(z-8),-.04*(x-8),-2.1+.05*(y-8)];
  for(let i=0;i<24;i++)for(let j=0;j<16;j++)for(let k=0;k<16;k++){
    const [x,y,z]=delta(i,j,k);
    field[id(i,j,k)]=[-y,x,z];
  }
  const motion=new NativeCorticalMotion(shape,affine,field,()=>true);
  const {vertexFaceAdjacency}=await import('./incrementalVertexUpdate.ts');
  const adjacency=vertexFaceAdjacency(pial.triangles,pial.positions.length/3);
  const damaged=pial.triangles[3*band.hidden[0]];
  const sheet=motion.sheet(pial.positions,pial.triangles,adjacency,band.hidden,
    {indices:Uint32Array.of(damaged),positions:Float32Array.of(8,8,80)});
  motion.protect([band,...band.nativeUpdate.tiles.values()].filter(Boolean));
  const geometry=new BufferGeometry();
  const positions=pial.positions.slice();
  sheet.indices.forEach((v,i)=>positions.set(sheet.positions.subarray(i*3,i*3+3),v*3));
  for(const f of band.hidden)for(const v of pial.triangles.subarray(3*f,3*f+3)){
    const rest=point(pial.positions,v),d=delta(...rest);
    assert.ok(Math.hypot(...rest.map((x,a)=>x+d[a]-positions[3*v+a]))<1e-5);
  }
  geometry.setAttribute('position',new BufferAttribute(positions,3));
  const {current}=motion.pose(band);
  const patch=posePialPatch(band,{geometry,triangles:pial.triangles},undefined,current,motion);
  const edge=patch.attributes.position.array;
  for(let v=0;v<band.patch.face.length;v++){
    const rest=patchPoint(band.patch,v),d=delta(...rest);
    assert.ok(Math.hypot(...rest.map((x,a)=>x+d[a]-edge[3*v+a]))<1e-5);
  }
  let pairs=0,gap=0,error=0,stretch=1,aspectChange=1,faces=0;
  band.patch.wallVertex.forEach((i,j)=>{
    if(i<0)return;
    pairs++;
    gap=Math.max(gap,new Vector3().fromArray(edge,3*j).distanceTo(new Vector3().fromArray(current,3*i)));
  });
  assert.equal(pairs,rimVertices);
  const triangle=(a,b,c)=>{
    const u=b.clone().sub(a),v=c.clone().sub(a),n=u.clone().cross(v);
    const longest=Math.max(u.lengthSq(),v.lengthSq(),b.distanceToSquared(c));
    return {n,aspect:longest/n.length()};
  };
  for(const part of [band,...band.nativeUpdate.tiles.values()])if(part){
    const {current:q}=motion.pose(part),p=part.positions;
    for(let i=0;i<p.length;i+=3){
      const rest=new Vector3().fromArray(p,i),expected=rest.add(new Vector3(...delta(rest.x,rest.y,rest.z)));
      error=Math.max(error,expected.distanceTo(new Vector3().fromArray(q,i)));
    }
    for(let i=0;i<part.wall.length;i+=3){
      const vertices=array=>Array.from(part.wall.subarray(i,i+3),v=>new Vector3().fromArray(array,v*3));
      const a=vertices(p),b=vertices(q),before=triangle(...a),after=triangle(...b);
      faces++;
      assert.ok(before.n.dot(after.n)>0);
      aspectChange=Math.max(aspectChange,after.aspect/before.aspect);
      for(let k=0;k<3;k++){
        const l=(k+1)%3;
        stretch=Math.max(stretch,b[k].distanceTo(b[l])/a[k].distanceTo(a[l]));
      }
    }
  }
  t.diagnostic(JSON.stringify({faces,pairs,gap,error,stretch,aspectChange}));
  assert.ok(faces>1000&&pairs>100&&gap<1e-5&&error<1e-5&&stretch<1.1&&aspectChange<1.25);
});

for(const altitude of [.001,.06,.12,.15])test('a weld spanning a displacement kink keeps its winding and tile copy at '+altitude,async()=>{
  const {NativeCorticalMotion}=await import('./nativeCorticalMotion.ts');
  const field={};
  for(let y=6;y<=10;y++)for(let z=6;z<=10;z++)field[id(8,y,z)]=[0,.25,0]; // a bend of .125 between the corners
  const motion=new NativeCorticalMotion(shape,[[1,0,0],[0,1,0],[0,0,1]],field,()=>true);
  const part={positions:Float32Array.of(7.5,8,8,8.5,8,8,8,8-altitude,8),
    wall:Uint32Array.of(0,1,2),normals:new Float32Array(9)};
  const raw=motion.pose(part).current;
  assert.equal(raw[7]>raw[1],altitude<.125);
  motion.protect([part]);
  const posed=motion.pose(part).current;
  if(altitude>.125)assert.deepEqual(posed,raw);
  assert.ok(posed[7]<posed[1]&&posed[1]===posed[4]);
  assert.deepEqual(motion.pose({positions:part.positions.slice(6),normals:new Float32Array(3)}).current,posed.slice(6));
});

test('incremental pial clipping matches fresh clips across local edits and shrinking rims',()=>{
  for(const gap of [false,true]){
    const core=new MaterialBandCore(init);
    let held=core.build(request(removal(0,1.4,gap)));
    for(const radius of [1.41,1.43,1.65,1.32,1.33]){
      const rows=removal(0,radius,gap);
      const delta=core.apply({...request([]),set:rows,drop:[]});
      if(delta.nativeUpdate.rim)held=delta;
      const full=new MaterialBandCore(init).build(request(rows),{reference:true});
      for(const key of ['positions','wall','normals','patch','hidden','pialFace','pialBary'])
        assert.deepEqual(held[key],full[key],key);
    }
  }
});

test('a small cut keeps its exterior depth queries from one build to the next',async()=>{
  const {PialDepthIndex}=await import('./pialDepthIndex.ts');
  // A few tiles under the sheet in a strip of brain one cell wide: most cells of their halo are exterior.
  const labels=init.labels.map((_,c)=>c%16===4&&(c>>4)%16===8?7:6);
  const rows=radius=>{
    const out=[];
    for(let x=6;x<=11;x++)for(let y=6;y<=11;y++)for(let z=2;z<=7;z++){
      const front=new Int8Array(64),words=[0,0];
      for(let s=0;s<64;s++){
        const d=Math.hypot(x+(s>>4)/4-.375-8.5,y+(s>>2&3)/4-.375-8.5,z+(s&3)/4-.375-4.5)-radius;
        front[s]=Math.max(-127,Math.min(127,Math.round(d*254)))||1;
        if(d>0)words[s>>5]|=1<<(s&31);
      }
      if(front.every(v=>v===127))continue;
      const packed=Buffer.from(front).toString('base64'),cell=id(x,y,z);
      out.push(labels[cell]===7?[cell,7,words.map(w=>w>>>0),null,packed]:[-1-cell,7,null,null,packed]);
    }
    return out;
  };
  const original=PialDepthIndex.prototype.depth,counts=[];
  let queries=0;
  PialDepthIndex.prototype.depth=function(...args){queries++;return original.apply(this,args);};
  try{
    const core=new MaterialBandCore({...init,labels});
    let prior=[];
    for(const radius of [.7,.9,.7,.9]){
      const next=rows(radius),req={...request(next),nativeGapRows:true};
      queries=0;
      if(prior.length)core.apply({...req,set:next,drop:prior.filter(r=>!next.some(x=>x[0]===r[0])).map(r=>r[0])});else core.build(req);
      counts.push(queries);prior=next;
    }
  }finally{PialDepthIndex.prototype.depth=original;}
  assert.ok(counts[0]>0);
  assert.deepEqual(counts.slice(2),[0,0],'the same places are not asked again: '+counts);
});

test('a cut crossing a native block face gives identical position and normal bits on both sides',()=>{
  const core=new MaterialBandCore(init),installed=new Map();
  let prior=[],rim,compared=0;
  for(const [length,radius] of [[0,1.16],[.8,1.3],[1.1,1.3],[.8,1.3]]){
    const rows=removal(length,radius,true),req={...request(rows),nativeGapRows:true};
    const delta=prior.length?core.apply({...req,set:rows,drop:prior.map(r=>r[0])}):core.build(req);
    if(delta.nativeUpdate.rim)rim=delta;
    for(const [key,tile] of delta.nativeUpdate.tiles){
      if(!tile){installed.delete(key);continue;}
      // A worker loses the emitted arrays at postMessage. Later marches
      // must only reuse private lattice storage, even after a tile shrinks.
      const transfer=[tile.positions,tile.normals,tile.wall,tile.owners,tile.tint].map(a=>a.buffer);
      installed.set(key,structuredClone(tile,{transfer}));
    }
    const full=new MaterialBandCore(init).build(req,{reference:true});
    assert.equal(installed.size,full.nativeUpdate.tiles.size);
    const shared=new Map();
    for(const [key,part] of [[-1,rim],...installed]){
      const fresh=key===-1?full:full.nativeUpdate.tiles.get(key);
      for(const field of ['positions','normals','wall','tint','tissue','nodes','vertexNodes','vertexWeights','patch','hidden','pialFace','pialBary','depthMm'])
        assert.deepEqual(part[field],fresh[field],field);
      if(key===-1)continue;
      for(const v of new Set(part.wall)){
        // Identify a crossing by its lattice edge, independently of the
        // computed position. A displaced copy cannot escape comparison.
        const edge=[];
        for(const i of part.vertexNodes.subarray(4*v,4*v+4))if(i>=0)
          edge.push(part.nodes.positions.subarray(3*i,3*i+3).join(','));
        const id=edge.sort().join('|'),bytes=[part.positions,part.normals].map(a=>
          Buffer.from(a.buffer,a.byteOffset+12*v,12).toString('hex'));
        const other=shared.get(id);
        if(other&&other.key!==key){assert.deepEqual(bytes,other.bytes,id);compared++;}
        shared.set(id,{key,bytes});
      }
    }
    prior=rows;
  }
  assert.ok(compared>100);
});

test('native sheet rebinding reads changed values and notices reused packet buffers',async()=>{
  const {NativeCorticalMotion}=await import('./nativeCorticalMotion.ts');
  const {vertexFaceAdjacency}=await import('./incrementalVertexUpdate.ts');
  const adjacency=vertexFaceAdjacency(pial.triangles,pial.positions.length/3);
  const make=()=>new NativeCorticalMotion(shape,[[1,0,0],[0,1,0],[0,0,1]],{},()=>true);
  const motion=make(),hidden=Uint32Array.of(12);
  const packet={indices:Uint32Array.of(40,2100),positions:Float32Array.of(1,2,3,4,5,6)};
  const draw=m=>m.sheet(pial.positions,pial.triangles,adjacency,hidden,packet);
  assert.deepEqual(draw(motion),draw(make()));
  packet.positions[5]=8;
  assert.deepEqual(draw(motion),draw(make()));
  packet.indices[1]=2101;
  assert.deepEqual(draw(motion),draw(make()));
});

test('ordered native rim slots preserve held surfaces through edits, shrink and clear',async()=>{
  const {RimReader}=await import('./nativeRimSlots.ts');
  const reader=new RimReader(),core=new MaterialBandCore(init,true);
  let prior=[],held,retained=0,steps=0;
  for(const [length,radius] of [[0,1.16],[.08,1.16],[.16,1.16],[1.1,1.3],[.8,1.3],[0,.6],[0,0],[0,1.16]]){
    const rows=radius?removal(length,radius,true):[],req={...request(rows),nativeGapRows:true};
    const out=held?core.apply({...req,set:rows,drop:prior.map(r=>r[0])}):core.build(req);
    if(out.nativeUpdate.rim){
      const order=out.nativeUpdate.rimOrder;
      retained+=order.vertices.length-order.vertexWrites;
      steps+=out.nativeUpdate.reusedSteps;
      assert.equal(out.positions.length,3*order.vertexWrites);
      assert.equal(out.wall.length,3*order.faceWrites);
      const update=structuredClone(out,{transfer:[order.vertices.buffer,order.faces.buffer,out.positions.buffer,out.wall.buffer]});
      if(!radius)assert.deepEqual([order.vertexLimit,order.faceLimit],[0,0]);
      const old=held?.positions.slice();
      reader.install(update);
      if(held){
        assert.deepEqual(held.positions,old);
        assert.throws(()=>reader.install(out),/Out of order/);
      }
      held=update;
    }
    const full=new MaterialBandCore(init).build(req,{reference:true});
    for(const field of ['positions','normals','wall','tint','tissue','owners','nodes','vertexNodes','vertexWeights','patch','hidden','pialFace','pialBary','depthMm'])
      assert.deepEqual(held[field],full[field],field);
    prior=rows;
  }
  assert.ok(retained>0);
  assert.ok(steps>0);
});

test('native front casts the atlas pose with one shared depth program until the atlas retires',async()=>{
  const THREE=await import('three');
  const {NativeDisplacement}=await import('./nativeDisplacement.ts');
  const make=()=>{
    const g=new THREE.BufferGeometry();
    for(const k of ['position','normal','sourcePialVoxel'])
      g.setAttribute(k,new THREE.BufferAttribute(new Float32Array(9).fill(4),3));
    return new THREE.Mesh(g,new THREE.MeshStandardMaterial());
  };
  const sheet=make(),a=make(),b=make(),atlas=new NativeDisplacement(sheet,shape,true);
  for(const mesh of [a,b]){
    mesh.userData.materialBoundary=true;
    atlas.wall(mesh);
    assert.equal(mesh.castShadow,true);
    assert.ok(mesh.customDepthMaterial.isMeshDepthMaterial);
    assert.notEqual(mesh.customDepthMaterial,sheet.customDepthMaterial);
    for(const [m,lib] of [[mesh.material,THREE.ShaderLib.standard],[mesh.customDepthMaterial,THREE.ShaderLib.depth]]){
      const shader={uniforms:{},vertexShader:lib.vertexShader,fragmentShader:lib.fragmentShader};
      m.onBeforeCompile(shader,null);
      assert.equal(shader.uniforms.nativeField,atlas.uniform);
      assert.match(shader.vertexShader,/vec3 nativePoint=position;/);
      assert.match(shader.vertexShader,/transformed\+=nativeDelta;/);
    }
  }
  assert.equal(a.customDepthMaterial,b.customDepthMaterial);
  let disposed=0;
  a.customDepthMaterial.addEventListener('dispose',()=>disposed++);
  a.geometry.dispose();b.geometry.dispose();
  assert.equal(disposed,0);
  atlas.dispose();
  assert.equal(disposed,1);
});

test('deferred atlas uploads keep one span per row and preserve every pending edit',async()=>{
  const THREE=await import('three');
  const {NativeDisplacement}=await import('./nativeDisplacement.ts');
  const g=new THREE.BufferGeometry();
  for(const k of ['position','normal','sourcePialVoxel'])
    g.setAttribute(k,new THREE.BufferAttribute(new Float32Array(512*3),3));
  const sheet=new THREE.Mesh(g,new THREE.MeshStandardMaterial());
  const atlas=new NativeDisplacement(sheet,shape),tex=atlas.uniform.value;
  const uploaded=tex.image.data.slice();
  tex.onUpdate(tex);
  // The last vertex's position and normal straddle the row boundary.
  g.attributes.position.setX(511,2);
  g.attributes.normal.setY(511,1);
  atlas.sheetRows(g,[511]);
  assert.equal(atlas.publish(),32);
  for(let i=1;i<=100;i++){
    g.attributes.position.setX(0,i);
    atlas.sheetRows(g,[0]);
    assert.equal(atlas.publish(),16);
  }
  assert.equal(tex.updateRanges.length,2);
  for(const {start,count} of tex.updateRanges){
    const stride=4*tex.image.width;
    assert.equal(Math.floor(start/stride),Math.floor((start+count-1)/stride));
    uploaded.set(tex.image.data.subarray(start,start+count),start);
  }
  assert.deepEqual(uploaded,tex.image.data);
  tex.clearUpdateRanges();
  tex.onUpdate(tex);
  g.attributes.position.setX(0,0);
  atlas.sheetRows(g,[0]);
  atlas.publish();
  assert.deepEqual(tex.updateRanges,[{start:4,count:4}]);
  atlas.dispose();
  g.dispose();
  sheet.material.dispose();
});

test('the native atlas returns donated storage after the last wall and patch are cleared',async()=>{
  const THREE=await import('three');
  const {NativeDisplacement}=await import('./nativeDisplacement.ts');
  const mesh=n=>{
    const g=new THREE.BufferGeometry();
    for(const k of ['position','normal','sourcePialVoxel'])g.setAttribute(k,new THREE.BufferAttribute(new Float32Array(n*3),3));
    return new THREE.Mesh(g,new THREE.MeshStandardMaterial());
  };
  const sheet=mesh(1),wall=mesh(34000),patch=mesh(1),empty=mesh(0);
  const atlas=new NativeDisplacement(sheet,shape);
  const initial=atlas.uniform.value.image.data.length;
  atlas.wall(empty); // The sheet can keep an empty rim mesh bound.
  atlas.wall(wall);
  atlas.patch(patch.geometry,wall.geometry);
  const grown=atlas.uniform.value;
  assert.ok(grown.image.data.length>initial);
  wall.geometry.dispose();
  atlas.publish();
  assert.equal(atlas.uniform.value,grown);
  patch.geometry.dispose();
  atlas.publish();
  assert.equal(atlas.uniform.value.image.data.length,initial);
  assert.equal(atlas.bindings.size,1);
  empty.geometry.dispose();
  empty.material.dispose();
  assert.equal(atlas.bindings.size,0);
  assert.equal(atlas.slots.length+atlas.free.length,0);
  let released=0;
  sheet.material.addEventListener('dispose',()=>released++);
  atlas.dispose();
  assert.equal(released,1,'a replacement with the same program key must bind its own atlas');
  const next=new NativeDisplacement(sheet,shape);
  const shader={uniforms:{},vertexShader:'void main() {}'};
  sheet.material.onBeforeCompile(shader);
  assert.equal(shader.uniforms.nativeField,next.uniform);
  next.dispose();
  for(const m of [sheet,wall,patch])m.material.dispose();
  sheet.geometry.dispose();
});

test('a sheet inside the brain is drawn and picked where the walls\' own field puts it, and let go when the field ends',async()=>{
  const THREE=await import('three');
  const {NativeDisplacement}=await import('./nativeDisplacement.ts');
  const {NativeCorticalMotion}=await import('./nativeCorticalMotion.ts');
  const shape=[24,16,16],at=(x,y,z)=>(x*16+y)*16+z,affine=[[1,0,0,0],[0,1,0,0],[0,0,1,0],[0,0,0,1]];
  const plane=z=>{
    const g=new THREE.PlaneGeometry(20,12,40,24);
    g.translate(11,7,z);
    return g;
  };
  const pia=plane(12);pia.setAttribute('sourcePialVoxel',pia.getAttribute('position').clone());
  const atlas=new NativeDisplacement(new THREE.Mesh(pia,new THREE.MeshStandardMaterial()),shape,true);
  const sheet=new THREE.Mesh(plane(6.3),new THREE.MeshStandardMaterial({side:THREE.DoubleSide})),raycast=sheet.raycast;
  atlas.follow(sheet);
  // Tissue drawn aside by up to four cells beside an opening: no limit on the size, and the opening does not hold it back.
  const removed=new Set(),rows={};
  for(let x=0;x<24;x++)for(let y=0;y<16;y++)for(let z=0;z<16;z++){
    if(x>=12&&x<=14)removed.add(at(x,y,z));
    else if(x>=6&&x<12)rows[at(x,y,z)]=[-(x-5)*.6,.2,(x-5)*.4];
  }
  const field=new NativeCorticalMotion(shape,affine,rows,cell=>!removed.has(cell));
  atlas.publish(field);
  const rest=sheet.geometry.getAttribute('position'),lookup=sheet.geometry.getAttribute('nativeLookup');
  const texel=i=>new THREE.Vector3().fromArray(atlas.uniform.value.image.data,4*i),offset=new THREE.Vector3(),posed=sheet.geometry.clone();
  let far=0;
  for(let i=0;i<rest.count;i++){
    const p=new THREE.Vector3().fromBufferAttribute(rest,i),f=p.clone().sub(p.clone().floor()),base=lookup.getX(i),drawn=new THREE.Vector3();
    if(base)for(let k=0;k<8;k++)drawn.addScaledVector(texel(base+k),(k&4?f.x:1-f.x)*(k&2?f.y:1-f.y)*(k&1?f.z:1-f.z));
    field.sample(p.x,p.y,p.z,offset);
    assert.ok(drawn.distanceTo(offset)<1e-5,`vertex ${i}: ${drawn.toArray()} vs ${offset.toArray()}`);
    far=Math.max(far,drawn.length());
    p.add(drawn);posed.getAttribute('position').setXYZ(i,p.x,p.y,p.z);
  }
  assert.ok(far>3.5);
  posed.computeBoundingSphere();
  const plain=new THREE.Mesh(posed,sheet.material);
  let hit=0;
  for(const [x,y] of [[3,7],[6.1,7.2],[8.3,5.1],[9.2,8.8],[13.1,7],[19,3]]){
    const caster=new THREE.Raycaster(new THREE.Vector3(x,y,40),new THREE.Vector3(.05,.02,-1).normalize());
    const [a,b]=[sheet,plain].map(mesh=>caster.intersectObject(mesh,false).map(h=>[h.faceIndex,...h.point.toArray()]));
    assert.equal(a.length,b.length);
    a.forEach((row,i)=>row.forEach((v,k)=>assert.ok(Math.abs(v-b[i][k])<1e-4)));
    hit+=a.length;
  }
  assert.ok(hit>4);
  assert.deepEqual([...rest.array],[...plane(6.3).getAttribute('position').array],'the resting geometry is not written');
  atlas.publish();
  assert.ok(lookup.array.every(v=>v===0));
  atlas.publish(field);
  assert.ok(lookup.array.some(v=>v>0));
  atlas.unfollow(sheet);
  assert.equal(sheet.geometry.hasAttribute('nativeLookup'),false);
  assert.equal(sheet.raycast,raycast);
  const original=pia.getAttribute('nativeLookup');
  atlas.dispose();
  assert.equal(pia.hasAttribute('nativeLookup'),false);
  assert.equal(sheet.geometry.getAttribute('nativeSpareLookup'),lookup);
  assert.equal(pia.getAttribute('nativeSpareLookup'),original);
  for(let i=0;i<2;i++){
    const fresh=new NativeDisplacement(new THREE.Mesh(pia,new THREE.MeshStandardMaterial()),shape,true);
    fresh.follow(sheet);
    assert.equal(sheet.geometry.hasAttribute('nativeSpareLookup'),false);
    assert.equal(sheet.geometry.getAttribute('nativeLookup'),lookup);
    assert.equal(pia.getAttribute('nativeLookup'),original);
    assert.ok(lookup.array.every(v=>v===0),'previous motion must not survive Reset');
    fresh.publish(field);
    assert.ok(lookup.array.some(v=>v>0));
    assert.ok(lookup.updateRanges.some(r=>r.start===0&&r.count===lookup.array.length));
    fresh.dispose();
    assert.equal(sheet.geometry.getAttribute('nativeSpareLookup'),lookup);
  }
});
test('native depth rays resolve the current offsets without realizing interior normals', async () => {
  const {NativeCorticalMotion}=await import('./nativeCorticalMotion.ts');
  const {NativeDisplacement,syncNativeTile}=await import('./nativeDisplacement.ts');
  const {CUT_WALL_MOTION,CUT_WALL_NORMAL,installCutWallMesh,posedCutWallGeometry}=await import('./cutBoundaryTransport.ts');
  const {BufferAttribute,BufferGeometry,DoubleSide,Mesh,MeshStandardMaterial,Raycaster,Vector3}=await import('three');
  const part={positions:Float32Array.of(7.5,8,8,8.5,8,8,8,7.94,8),
    wall:Uint32Array.of(0,1,2),normals:Float32Array.of(0,0,-1,0,0,-1,0,0,-1)};
  const attr=(data,size)=>new BufferAttribute(data,size);
  const key='RESECTIONLAB_REFERENCE_PATHS',prior=process.env[key];
  const ref='native-probe-full-wall-pose';
  const make=reference=>{
    process.env[key]=reference?ref:'';
    const geometry=new BufferGeometry().setIndex(attr(part.wall,1));
    geometry.setAttribute('position',attr(part.positions,3));
    geometry.setAttribute(CUT_WALL_MOTION,attr(new Float32Array(12),4));
    geometry.setAttribute(CUT_WALL_NORMAL,attr(part.normals.slice(),3));
    const mesh=new Mesh(geometry,new MeshStandardMaterial({side:DoubleSide}));
    const g=new BufferGeometry();
    g.setAttribute('position',attr(part.positions,3));
    g.setAttribute('sourcePialVoxel',g.getAttribute('position'));
    g.setAttribute('normal',attr(part.normals,3));
    const sheet=new Mesh(g,new MeshStandardMaterial());
    const atlas=new NativeDisplacement(sheet,shape);
    atlas.wall(mesh,part);
    installCutWallMesh(mesh,true);
    return {atlas,mesh,sheet,geometry};
  };
  const control=make(true),candidate=make(false);
  const affine=[[1,0,0,0],[0,1,0,0],[0,0,1,0],[0,0,0,1]];
  const caster=new Raycaster(new Vector3(8,7.97,5),new Vector3(0,0,1));
  const query=({mesh,geometry},reference)=>{
    process.env[key]=reference?ref:'';
    const hits=caster.intersectObject(mesh).map(hit=>[hit.distance,hit.point.toArray(),hit.faceIndex]);
    const posed=posedCutWallGeometry(geometry);
    assert.strictEqual(posedCutWallGeometry(geometry),posed);
    assert.strictEqual(mesh.geometry,geometry);
    return {position:posed.getAttribute('position').array.slice(),hits};
  };
  try{
    let previous;
    for(const offset of [.3,.7,0,.1,undefined]){
      const rows={};
      if(offset!==undefined){
        for(let x=6;x<=10;x++)for(let y=6;y<=10;y++)for(let z=6;z<=10;z++)rows[id(x,y,z)]=[0,(x-8)*.04,offset];
      }
      const field=offset===undefined?undefined:new NativeCorticalMotion(shape,affine,rows,()=>true);
      field?.protect([part]);
      control.atlas.publish(field);
      candidate.atlas.publish(field);
      // The wet floor may already have consumed these same offsets.
      if(offset===.7)syncNativeTile(candidate.geometry,true);
      const fullBefore=candidate.geometry.userData.nativePoseVersion;
      const actual=query(candidate,false),expected=query(control,true);
      assert.deepEqual(actual,expected);
      assert.ok(actual.hits.length);
      if(previous!==undefined&&offset!==undefined)assert.notDeepEqual(actual.position,previous);
      previous=actual.position;
      if(field)assert.equal(candidate.geometry.userData.nativePoseVersion,fullBefore);
      assert.deepEqual(candidate.geometry.getAttribute(CUT_WALL_MOTION).array,control.geometry.getAttribute(CUT_WALL_MOTION).array);
      if(offset===.1){
        process.env[key]='';
        const posed=posedCutWallGeometry(candidate.geometry),version=posed.getAttribute('position').version;
        syncNativeTile(candidate.geometry);
        assert.deepEqual(candidate.geometry.getAttribute(CUT_WALL_NORMAL).array,control.geometry.getAttribute(CUT_WALL_NORMAL).array);
        assert.equal(posedCutWallGeometry(candidate.geometry).getAttribute('position').version,version);
      }
    }
    // Full inspection stays available after repeated position-only reads.
    syncNativeTile(candidate.geometry);
    assert.deepEqual(candidate.geometry.getAttribute(CUT_WALL_NORMAL).array,control.geometry.getAttribute(CUT_WALL_NORMAL).array);

    // Geometry identity and the offset attribute version survive rebinding.
    // Another atlas with the same local revision still supplies a new pose.
    const last=query(candidate,false);
    const attrVersion=candidate.geometry.getAttribute(CUT_WALL_MOTION).version;
    candidate.geometry.dispose();
    candidate.atlas.dispose();
    candidate.atlas=new NativeDisplacement(candidate.sheet,shape);
    candidate.atlas.wall(candidate.mesh,part);
    const rows={};
    for(let x=6;x<=10;x++)for(let y=6;y<=10;y++)for(let z=6;z<=10;z++)rows[id(x,y,z)]=[0,0,.2];
    const rebound=new NativeCorticalMotion(shape,affine,rows,()=>true);
    for(let i=0;i<5;i++)candidate.atlas.publish(rebound);
    assert.equal(candidate.geometry.getAttribute(CUT_WALL_MOTION).version,attrVersion);
    const attached=query(candidate,false);
    assert.notDeepEqual(attached.position,last.position);
    assert.ok(attached.hits[0][0]>last.hits[0][0]);
  }finally{
    if(prior===undefined)delete process.env[key];else process.env[key]=prior;
    for(const {atlas,mesh,sheet,geometry} of [control,candidate]){
      geometry.dispose();atlas.dispose();mesh.material.dispose();sheet.geometry.dispose();sheet.material.dispose();
    }
  }
});

test('a depth ray at a wall places only the faces near it and hits what the whole posed wall gives',async()=>{
  const {NativeCorticalMotion}=await import('./nativeCorticalMotion.ts');
  const {NativeDisplacement}=await import('./nativeDisplacement.ts');
  const {CUT_WALL_MOTION,CUT_WALL_NORMAL,installCutWallMesh,posedCutWallGeometry}=await import('./cutBoundaryTransport.ts');
  const THREE=await import('three'),attr=(data,size)=>new THREE.BufferAttribute(data,size);
  const size=61,p=[],wall=[];
  for(let i=0;i<size;i++)for(let j=0;j<size;j++){
    p.push(3+i*.2,2+j*.18,8+Math.sin(i*.4)*.5+Math.cos(j*.3)*.4);
    if(i&&j){const v=i*size+j;wall.push(v-size-1,v-1,v,v-size-1,v,v-size);}
  }
  const part={positions:Float32Array.from(p),wall:Uint32Array.from(wall),normals:new Float32Array(p.length).fill(1)};
  const geometry=new THREE.BufferGeometry().setIndex(attr(part.wall,1));
  geometry.setAttribute('position',attr(part.positions,3));
  geometry.setAttribute(CUT_WALL_MOTION,attr(new Float32Array(p.length/3*4),4));
  geometry.setAttribute(CUT_WALL_NORMAL,attr(part.normals.slice(),3));
  geometry.computeBoundingBox();
  const material=new THREE.MeshStandardMaterial({side:THREE.DoubleSide}),mesh=new THREE.Mesh(geometry,material),g=new THREE.BufferGeometry();
  for(const name of ['position','sourcePialVoxel'])g.setAttribute(name,attr(Float32Array.of(0,0,0,1,0,0,0,1,0),3));
  g.setAttribute('normal',attr(Float32Array.of(0,0,1,0,0,1,0,0,1),3));
  const atlas=new NativeDisplacement(new THREE.Mesh(g,material),shape,true);
  atlas.wall(mesh,part);
  installCutWallMesh(mesh,true);
  const placed=[],read=NativeCorticalMotion.prototype.offsetAt;
  try{
    for(const turn of [0,1,2]){
      const rows={};
      for(let x=2;x<=16;x++)for(let y=1;y<=14;y++)for(let z=5;z<=11;z++)rows[id(x,y,z)]=[Math.sin(x+turn)*.2,Math.cos(y*turn)*.2,Math.sin(x*y+turn)*.3+(turn&&x>13?3*turn:0)];
      const field=new NativeCorticalMotion(shape,[[1,0,0],[0,1,0],[0,0,1]],rows,()=>true);
      field.protect([part]);
      for(let k=0;k<25;k++){
        atlas.publish(field);
        const caster=new THREE.Raycaster(new THREE.Vector3(4+(k*37%100)/10,3+(k*53%90)/10,2),new THREE.Vector3(Math.sin(k)*.3,Math.cos(k)*.3,1).normalize());
        let n=0;
        NativeCorticalMotion.prototype.offsetAt=function(...a){n++;return read.apply(this,a);};
        const hits=caster.intersectObject(mesh);
        NativeCorticalMotion.prototype.offsetAt=read;
        placed.push(n);
        const whole=new THREE.Mesh(posedCutWallGeometry(geometry),material),expected=caster.intersectObject(whole);
        const read_=list=>list.map(h=>[h.distance,h.point.toArray(),h.faceIndex,h.face.normal.toArray()]);
        assert.deepEqual(read_(hits),read_(expected));
      }
    }
    assert.ok(placed.reduce((a,b)=>a+b)<.2*75*size*size,'a fold held far from the ray does not make it place the rest: most vertices are never placed');
  }finally{NativeCorticalMotion.prototype.offsetAt=read;geometry.dispose();atlas.dispose();material.dispose();g.dispose();}
});

test('publishing only the current corrections writes the same atlas as asking every vertex (A12)',async()=>{
  const THREE=await import('three');
  const {NativeCorticalMotion}=await import('./nativeCorticalMotion.ts');
  const {NativeDisplacement}=await import('./nativeDisplacement.ts');
  const sheetMesh=()=>{
    const g=new THREE.BufferGeometry();
    for(const k of ['position','normal','sourcePialVoxel'])g.setAttribute(k,new THREE.BufferAttribute(new Float32Array(6),3));
    return new THREE.Mesh(g,new THREE.MeshStandardMaterial());
  };
  const tile=positions=>{
    const g=new THREE.BufferGeometry();
    g.setAttribute('position',new THREE.BufferAttribute(Float32Array.from(positions),3));
    return new THREE.Mesh(g,new THREE.MeshStandardMaterial());
  };
  const parts=[{positions:Float32Array.of(7.5,8,8,8.5,8,8,8,7.94,8),wall:Uint32Array.of(0,1,2),normals:new Float32Array(9)},
    {positions:Float32Array.of(8,7.94,8,9,8,8,8.5,8,8),wall:Uint32Array.of(0,1,2),normals:new Float32Array(9)}];
  const make=reference=>{
    const prior=process.env.RESECTIONLAB_REFERENCE_PATHS;
    process.env.RESECTIONLAB_REFERENCE_PATHS=reference?'native-override-per-vertex':'';
    try{return new NativeDisplacement(sheetMesh(),shape);}finally{process.env.RESECTIONLAB_REFERENCE_PATHS=prior;}
  };
  // `held` keeps one field, whose clamped points remember their texels until a tile is released or bound.
  const fast=make(false),slow=make(true),held=make(false),lasting=new NativeCorticalMotion(shape,[[1,0,0],[0,1,0],[0,0,1]],{},()=>true);
  const fastTiles=parts.map(p=>tile(p.positions)),slowTiles=parts.map(p=>tile(p.positions)),heldTiles=parts.map(p=>tile(p.positions));
  for(const [atlas,tiles] of [[fast,fastTiles],[slow,slowTiles],[held,heldTiles]])for(const t of tiles)atlas.wall(t);
  for(const [step,amount] of [[0,1],[1,.4],[2,1.3],[3,0],[4,1]]){
    const field={};
    for(let y=6;y<=10;y++)for(let z=6;z<=10;z++)field[id(8,y,z)]=[0,amount,.1*step];
    const motion=new NativeCorticalMotion(shape,[[1,0,0],[0,1,0],[0,0,1]],field,()=>true);
    motion.protect(parts);lasting.update(field).protect(parts);
    if(step===2){
      // A released tile returns its texels; a new one reuses them.
      for(const tiles of [fastTiles,slowTiles,heldTiles])tiles[1].geometry.dispose();
      fastTiles[1]=tile(parts[1].positions);slowTiles[1]=tile(parts[1].positions);
      heldTiles[1]=tile(parts[1].positions);
      fast.wall(fastTiles[1]);slow.wall(slowTiles[1]);held.wall(heldTiles[1]);
    }
    fast.publish(motion);slow.publish(motion);held.publish(lasting);
    if(step===0)assert.ok(fast.written.size+fast.correctionCount>0,'corrections to publish');
    assert.deepEqual(fast.uniform.value.image.data,slow.uniform.value.image.data,'step '+step);
    assert.deepEqual(held.uniform.value.image.data,slow.uniform.value.image.data,'one field, step '+step);
  }
  fast.publish();slow.publish();
  assert.deepEqual(fast.uniform.value.image.data,slow.uniform.value.image.data);
});

test('the cells a cut adds or gives back are found in two ordered lists, and an unordered list says nothing',async()=>{
  const {changedCells}=await import('./nativeCorticalMotion.ts');
  assert.deepEqual(changedCells([1,4,9],[1,5,9,12]),[4,5,12]);
  assert.deepEqual(changedCells([],[3]),[3]);
  assert.deepEqual(changedCells([3,7],[3,7]),[]);
  assert.equal(changedCells([3,2],[2,3]),undefined);
  assert.equal(changedCells(undefined,[2]),undefined);
});

test('a field kept across cuts matches a fresh field after its retained cells change (A12)',async()=>{
  const {NativeCorticalMotion}=await import('./nativeCorticalMotion.ts');
  const field={};
  for(let x=4;x<=12;x++)for(let y=4;y<=12;y++)for(let z=4;z<=12;z++)field[id(x,y,z)]=[.01*x,-.02*y,.015*z+.001*x*y];
  const affine=[[0,-1,0,10],[1,0,0,11],[0,0,1,12],[0,0,0,1]];
  let removed=new Set([id(8,8,8)]);
  const kept=new NativeCorticalMotion(shape,affine,field,c=>!removed.has(c));
  const cubes=[];for(let x=5;x<=11;x++)for(let y=5;y<=11;y++)cubes.push([x,y,8]);
  const read=m=>cubes.flatMap(([x,y,z])=>m.cube(x,y,z).flatMap(v=>v.toArray()));
  read(kept);
  for(const cut of [[id(8,9,8),id(9,8,8)],[id(7,7,8),id(7,8,9)],[],[id(10,10,8)]]){
    const prior=removed,next=new Set([...prior,...cut]);
    if(!cut.length)next.delete(id(8,8,8)); // a Reset restores a cell
    const changed=[...next].filter(c=>!prior.has(c)).concat([...prior].filter(c=>!next.has(c)));
    removed=next;
    const rows={...field};for(const k in rows)rows[k]=rows[k].map(v=>v*1.1);
    kept.retain(c=>!removed.has(c),changed).update(rows);
    const fresh=new NativeCorticalMotion(shape,affine,rows,c=>!removed.has(c));
    assert.deepEqual(read(kept),read(fresh));
  }
});

test('a strap one cell thick is drawn where the engine moved it, and an emptied cell beside it continues it',async()=>{
  const {NativeCorticalMotion}=await import('./nativeCorticalMotion.ts');
  const {Vector3}=await import('three');
  const identity=[[1,0,0,0],[0,1,0,0],[0,0,1,0]],out=new Vector3();
  // The tool pushes one cell of the strap 1.5 mm along x; its neighbours follow less.
  const rows={[id(8,8,7)]:[.5,0,0],[id(8,8,8)]:[1.5,0,0],[id(8,8,9)]:[.5,0,0]};
  const strap=new NativeCorticalMotion(shape,identity,rows,c=>Math.floor(c/256)===8&&Math.floor(c/16)%16===8);
  strap.sample(8,8,8,out);
  assert.deepEqual(out.toArray(),[1.5,0,0]);
  strap.sample(9,8,8,out); // no pair of retained cells leads here: the average of those around it
  assert.deepEqual(out.toArray(),[1,0,0]);
  // Retained up to x = 8, moving in proportion to x: the first emptied centre goes on in the same proportion.
  const ramp={};for(let x=5;x<=8;x++)for(let y=5;y<=11;y++)for(let z=5;z<=11;z++)ramp[id(x,y,z)]=[.25*x,0,-.5*x];
  const wall=new NativeCorticalMotion(shape,identity,ramp,c=>Math.floor(c/256)<=8);
  wall.sample(9,8,8,out);
  assert.deepEqual(out.toArray(),[2.25,0,-4.5]);
  // Opposite motions one cell apart are the steepest continuation, and the bound still covers it.
  const steep={};for(let y=5;y<=11;y++)for(let z=5;z<=11;z++){steep[id(8,y,z)]=[1,0,0];steep[id(7,y,z)]=[-1,0,0];}
  const edge=new NativeCorticalMotion(shape,identity,steep,c=>Math.floor(c/256)<=8);
  edge.sample(9,8,8,out);
  assert.equal(out.x,3);
  assert.ok(edge.motionBound(Float64Array.of(1,0,0,-1,0,0),0)>=out.x);
  // `native-cortical-tent`: a worker has no launch selectors, so the pose guard is told which field to use.
  const {NativeBandPose}=await import('./nativeBandPose.ts');
  const worker=tent=>new NativeBandPose({shape,affine:identity,rest:new Float32Array(),triangles:new Uint32Array(),labels:init.labels,regions:[7],tent}).field.tent;
  assert.deepEqual([worker(true),worker(false)],[true,false]);
});

test('ordered motion worker returns the serial clamp and tapered sheet across a cut, motion and reset',async()=>{
  const {NativeBandPose}=await import('./nativeBandPose.ts');
  const {NativeCorticalMotion}=await import('./nativeCorticalMotion.ts');
  const {vertexFaceAdjacency}=await import('./incrementalVertexUpdate.ts');
  const affine=[[0,-1,0,2],[1,0,0,0],[0,0,1,0],[0,0,0,1]];
  const lane=new NativeBandPose({shape,affine,rest:pial.positions,triangles:pial.triangles,labels:init.labels,regions:[7]});
  const resident=new NativeBandPose({shape,affine,rest:pial.positions,triangles:pial.triangles,labels:init.labels,regions:[7],persistent:true});
  const columns=new NativeBandPose({shape,affine,rest:pial.positions,triangles:pial.triangles,labels:init.labels,regions:[7],persistent:true,columns:true});
  const adjacency=vertexFaceAdjacency(pial.triangles,pial.positions.length/3);
  const core=new MaterialBandCore(init),tiles=new Map();
  const {runSize}=await import('./nativeRayBlocks.ts');
  let rim,removed=new Set(),fixes=0,boxes;
  for(const [seq,radius] of [1.31,0,1.64,0,1.31].entries()){
    const keys=Int32Array.from({length:seq===1?4:24*16*16},(_,i)=>i);
    const values=Float64Array.from({length:keys.length*3},(_,i)=>Math.sin(i*7+seq)*3);
    const rows={};
    for(const id of keys)rows[id]=values.subarray(3*id,3*id+3);
    const packet={indices:Uint32Array.of(1,300),positions:Float32Array.of(1,4,9,8,6,7)};
    const input={seq,keys,values,packet};
    if(radius){
      const band=(seq===4?new MaterialBandCore(init):core).build({...request(removal(0,radius)),digest:String(seq)});
      const edit=band.nativeUpdate;
      if(edit.rim){rim=band;input.rim=band;input.hidden=band.hidden;}
      if(edit.reset){tiles.clear();input.reset=true;}
      input.tiles=edit.tiles;
      for(const [id,t] of edit.tiles){tiles.delete(id);if(t)tiles.set(id,t);}
      input.removed=seq===2?Int32Array.of(id(8,8,7)):new Int32Array();
      removed=new Set(input.removed);
    }
    const result=lane.prepare(structuredClone(input));
    const fast=resident.prepare(structuredClone(input));
    assert.deepEqual({...fast,ms:0},{...result,ms:0});
    assert.deepEqual({...columns.prepare(structuredClone(input)),ms:0},{...result,ms:0});
    const make=()=>new NativeCorticalMotion(shape,affine,rows,id=>!removed.has(id));
    const fresh=make(),admitted=make(),parts=[rim,...tiles.values()];
    fresh.protect(parts);
    admitted.adopt(result.corrections,pial.positions,pial.triangles);
    fixes+=result.corrections.length;
    admitted.eachCorrection((x,y,z,d)=>{
      const q=Float32Array.from(admitted.projection(d));
      const length=Math.hypot(q[3],q[4],q[5]);
      for(let a=0;a<3;a++){
        const shaded=q[a]+q[a+3]*q[6]/length;
        assert.ok(Math.abs(shaded-d.getComponent(a))<2e-6);
      }
    });
    for(const part of parts)assert.deepEqual(admitted.pose(part),fresh.pose(part));
    assert.deepEqual(result.sheet,fresh.sheet(pial.positions,pial.triangles,adjacency,rim.hidden,packet));
    // Each run of the sheet is bounded by its own motion: no drawn vertex lies outside, and still runs are not widened.
    boxes=result.sheetBoxes??boxes;
    const drawn=pial.positions.slice(),{indices,positions}=result.sheet;
    indices.forEach((v,i)=>drawn.set(positions.subarray(3*i,3*i+3),3*v));
    for(let i=0;i<pial.triangles.length;i++)for(let a=0;a<3;a++){
      const run=Math.floor(i/runSize),x=drawn[3*pial.triangles[i]+a],pad=result.sheetMargins[run]+1e-5;
      assert.ok(x>=boxes[6*run+a]-pad&&x<=boxes[6*run+3+a]+pad);
    }
    if(seq===1)assert.ok(Math.min(...result.sheetMargins)<.5*Math.max(...result.sheetMargins));
  }
  assert.ok(fixes>0);
});

for(const nativeGapRows of [true,false])test('direct first frame equals every refined crossing, ownership and weld under progressive edits, gaps '+nativeGapRows,t=>{
  const labels=init.labels.map((_,c)=>nativeGapRows&&c%16>=7+((c>>4)&1)?0:7);
  const direct=new MaterialBandCore({...init,labels},false,true),worker=new MaterialBandCore({...init,labels});
  let prior=[],vertices=0,updates=0;
  for(const radius of [1.42,1.63,1.84,2.14,0]){
    const rows=radius?removal(1.66,radius,nativeGapRows).flatMap(row=>
      labels[row[0]]===7?[row]:row[4]?[[-1-row[0],7,null,null,row[4]]]:[]):[];
    const run=core=>prior.length?core.apply({...request([]),set:rows,drop:prior.map(row=>row[0])}):
      core.build({...request(rows),nativeGapRows});
    const first=run(direct),refined=run(worker);
    assert.deepEqual(first.nativeUpdate.clip,refined.nativeUpdate.clip);
    assert.deepEqual([...first.nativeUpdate.tiles.keys()],[...refined.nativeUpdate.tiles.keys()]);
    for(const [key,part] of [[-1,first],...first.nativeUpdate.tiles]){
      const final=key===-1?refined:refined.nativeUpdate.tiles.get(key);
      if(!part){assert.equal(final,null);continue;}
      for(const name of ['wall','positions','normals','owners','nodes','vertexNodes','vertexWeights','tissue','tint','depthMm','patch','hidden','pialFace','pialBary'])
        assert.deepEqual(part[name],final[name],name+' in block '+key);
      vertices+=part.positions.length/3;updates++;
    }
    prior=rows;
  }
  assert.ok(vertices>10000);
  t.diagnostic(JSON.stringify({vertices,updates}));
});

for(const evict of [false,true])test('persistent native rims retire the prepared box and '+
  (evict?'alternate distances after grid eviction':'keep both distances in a stable grid'),()=>{
  const core=new MaterialBandCore(init,false,true,false,true);
  core.build({...request([]),nativeFront:false});
  assert.ok(core.builder);
  let held=core.build(request(removal(0,1.4)));
  assert.equal(core.builder,undefined);
  const scratch=core.native.rimScratch;
  assert.ok(scratch);
  const grid=core.native.grid;
  assert.ok(grid);
  const retired=new Set();
  for(const radius of [1.401,1.41,1.42,1.41,1.42,1.41]){
    // A different opening can take the shared scratch between visits.
    if(evict){core.native.grid.retire();core.native.grid=undefined;}
    const rows=removal(0,radius);
    const delta=core.apply({...request([]),set:rows,drop:[]});
    if(delta.nativeUpdate.rim)held=delta;
    const full=new MaterialBandCore(init).build(request(rows),{reference:true});
    for(const key of ['positions','wall','normals','patch','hidden','pialFace','pialBary','tissue','tint'])
      assert.deepEqual(held[key],full[key],key);
    assert.equal(core.native.rimScratch,scratch);
    const spare=core.native.spare;
    if(!evict){
      assert.equal(core.native.grid,grid);
      assert.equal(spare,undefined);
      for(const part of core.native.rims.values()){
        const live=core.native.clips.get(part);
        assert.equal(live.uncut,grid.field.uncut);
        assert.equal(live.pia,grid.field.pia);
      }
      continue;
    }
    if(!spare)continue;
    for(const part of core.native.rims.values()){
      const live=core.native.clips.get(part);
      assert.notEqual(live.uncut,spare.uncut);
      assert.notEqual(live.pia,spare.pia);
    }
    retired.add(spare.uncut);
  }
  if(evict)assert.equal(retired.size,2);
});

test('a retained tent checks cell identity through page holes, permutations, removal and Reset',async()=>{
  const {VectorRows}=await import('./nativeFieldRows.ts');
  const {NativeCorticalMotion}=await import('./nativeCorticalMotion.ts');
  const affine=[[0,-2,0],[.5,0,0],[0,0,.75]],removed=new Set();
  const kept=new NativeCorticalMotion(shape,affine,{},id=>!removed.has(id));
  const read=field=>[0,1,2,7,8,10,14].flatMap(x=>[0,3,8,14].flatMap(y=>
    field.cube(x,y,y).flatMap(v=>v.toArray())));
  read(kept);
  const ids=[0,1,256,257,id(7,8,9),id(8,8,8),id(9,8,8),id(14,14,14)];
  for(const list of [ids,[...ids].reverse(),ids.slice(2,4),[],[0,256],ids]){
    const values=Float64Array.from({length:list.length*3},(_,i)=>Math.sin(3*i+list.length));
    const cols=new VectorRows(Int32Array.from(list),values);
    const c=id(8,8,8);
    if(removed.has(c))removed.delete(c);else removed.add(c);
    kept.retain(i=>!removed.has(i),[c]).update(cols.record());
    const raw=Object.fromEntries(list.map((k,i)=>[k,values.subarray(3*i,3*i+3)]));
    assert.deepEqual(read(kept),read(new NativeCorticalMotion(shape,affine,raw,i=>!removed.has(i))));
  }
});

test('what a cut leaves of the layer over the cortex goes when the last tissue the engine held under it goes',()=>{
  const labels=init.labels.slice();
  for(let c=0;c<labels.length;c++)if(c%16>=8)labels[c]=6;
  // An opening of 5 x 5 cells. Six samples of the layer were missed over its middle; one brain sample touches them from below.
  const row=(x,y,z,kept)=>{
    const front=new Int8Array(64).fill(-60),words=[0,0];
    for(const s of kept){front[s]=60;words[s>>5]|=1<<(s&31);}
    const text=Buffer.from(front).toString('base64');
    return z<8?[id(x,y,z),7,words.map(w=>w>>>0),null,text]:[-1-id(x,y,z),7,null,null,text];
  };
  const rows=[],kept={8:[20,21,22,36,37,38],7:[23]};
  for(let x=6;x<=10;x++)for(let y=6;y<=10;y++)for(let z=5;z<=8;z++)rows.push(row(x,y,z,x===8&&y===8&&kept[z]||[]));
  const core=new MaterialBandCore({...init,labels}),over=band=>band.patch.face.reduce((n,_,v)=>{
    const [x,y]=patchPoint(band.patch,v);return n+(Math.hypot(x-8,y-8)<.7);
  },0);
  assert.ok(over(core.build({...request(rows),nativeGapRows:true}))>0,'one sample of tissue holds it');
  const after=core.apply({set:[row(8,8,7,[])],drop:[],quantumMm,digest:'gone'});
  assert.ok(after.nativeUpdate.rim,'the opening is drawn again though no layer row changed');
  assert.equal(over(after),0,'nothing holds it');
  const whole=new MaterialBandCore({...init,labels}).build({...request(rows.map(r=>r[0]===id(8,8,7)?row(8,8,7,[]):r)),nativeGapRows:true});
  for(const key of ['wall','positions','patch','hidden'])assert.deepEqual(after[key],whole[key],key);
});

test('the walk along a rim finds what going through every pair of the two loops finds',()=>{
  // Every pair in turn, as the walk was written first.
  const whole=(m,k,distance2,limit2)=>{
    const cost=Array.from({length:m+1},()=>Array(k+1).fill(Infinity)),up=Array.from({length:m+1},()=>Array(k+1).fill(0));
    for(let i=0;i<=m;i++)for(let j=0;j<=k;j++){
      const above=i?cost[i-1][j]:Infinity,left=j?cost[i][j-1]:Infinity,best=i||j?Math.min(above,left):0,d=distance2(i%m,j%k);
      if(best<Infinity&&d<=limit2){cost[i][j]=best+d;up[i][j]=above<left?1:0;}
    }
    if(cost[m][k]===Infinity)return null;
    const path=[];
    for(let i=m,j=k;i||j;){path.unshift(up[i][j]);if(up[i][j])i--;else j--;}
    return Uint8Array.from(path);
  };
  let seed=5,found=0,none=0;
  const random=()=>(seed=(Math.imul(seed,1103515245)+12345)>>>0)/2**32;
  for(let trial=0;trial<300;trial++){
    const ring=n=>Array.from({length:n},(_,i)=>[Math.cos(2*Math.PI*i/n)+.3*(random()-.5),Math.sin(2*Math.PI*i/n)+.3*(random()-.5)]);
    const a=ring(3+Math.floor(30*random())),b=ring(3+Math.floor(30*random())),d2=(i,j)=>(a[i][0]-b[j][0])**2+(a[i][1]-b[j][1])**2,limit=(.3+random())**2;
    const expected=whole(a.length,b.length,d2,limit);
    assert.deepEqual(boundedRimWalk(a.length,b.length,d2,limit),expected);
    if(expected)found++;else none++;
  }
  assert.ok(found>50&&none>50,`${found} with and ${none} without a walk`);
});
