import test from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {NativeHeadCuts} from './nativeHeadBand.ts';
import {TiledHeadCuts} from './headCutTiles.ts';
import {gapsOf} from './cutGap.ts';
import {MaterialBandCore} from './materialBoundaryCore.ts';
import {LateHeadCuts,mergeHeadDelta} from './lateHeadCuts.ts';
import {nativeBandEdits} from './materialBoundarySurface.ts';
import {engineWalls} from './nativeWallRecord.ts';

/** A curved slab of scalp, skull and dura under its registered sheets, and what strokes of a 0.3 mm blade leave of it. */
const X=64, Y=60, Z=22, shape=[X,Y,Z], id=(x,y,z)=>(x*Y+y)*Z+z, quantum=.5/127;
const lift=(x,y)=>-.0015*((x-32)**2+(y-30)**2);
const regions=['Scalp skin','Subcutaneous tissue and galea','Skull cortical bone','Diploe','Dura (assumed)']
  .map((name,i)=>({name,id:i+1,material:['soft_tissue','soft_tissue','bone','bone','membrane'][i]}));
function sheet(z,sign=1){
  const p=[],n=[],t=[],m=X*1.25|0;
  for(let i=0;i<=m;i++)for(let j=0;j<=m;j++){
    const x=i/1.25,y=j/1.25,a=(m+1)*i+j;
    p.push(x,y,z+lift(x,y));n.push(.003*(x-32)*sign,.003*(y-30)*sign,sign);
    if(i&&j)t.push(...(sign>0?[a-m-2,a-1,a,a-m-2,a,a-m-1]:[a-m-2,a,a-1,a-m-2,a-m-1,a]));
  }
  return {positions:Float32Array.from(p),normals:Float32Array.from(n),triangles:Uint32Array.from(t)};
}
const source={sheets:{skin:sheet(19.6),skullOuter:sheet(11.6),skullInner:sheet(6),dura:sheet(5)},duraThicknessMm:.6,baseline:[]};
const labels=new Uint16Array(X*Y*Z);
for(let x=0;x<X;x++)for(let y=0;y<Y;y++)for(let z=0;z<Z;z++){
  const h=z-lift(x,y);
  labels[id(x,y,z)]=h>19.6?0:h>16?1:h>11.6?2:h>10?3:h>8?4:h>6?3:h>5?0:h>4.2?5:0;
}
const base={shape,labels,n:4,spacingMm:1,outward:[0,0,1],pialRegions:new Set()};
/** Rows of every cell near the strokes: [x0, y0, x1, y1, lowest z, half width]. */
function rowsOf(strokes){
  const out=new Map(),distance=(x,y,z)=>{
    let least=Infinity;
    for(const [a,b,c,d,low,half] of strokes){
      const l=(c-a)**2+(d-b)**2||1,t=Math.max(0,Math.min(1,((x-a)*(c-a)+(y-b)*(d-b))/l));
      least=Math.min(least,Math.max(Math.hypot(x-a-t*(c-a),y-b-t*(d-b))-half,low-z));
    }
    return least;
  };
  const f=new Int8Array(64);
  for(let x=0;x<X;x++)for(let y=0;y<Y;y++){
    if(!strokes.some(([a,b,c,d,,h])=>x>Math.min(a,c)-h-2&&x<Math.max(a,c)+h+2&&y>Math.min(b,d)-h-2&&y<Math.max(b,d)+h+2)||distance(x,y,99)>1.8)continue;
    for(let z=0;z<Z;z++){
      if(distance(x,y,z)>1.8)continue;
      const cell=id(x,y,z),label=labels[cell],words=[0,0];
      let gone=false;
      for(let b=0;b<64;b++){
        const d=distance(x+(b>>4)/4-.375,y+(b>>2&3)/4-.375,z+(b&3)/4-.375);
        f[b]=Math.max(-127,Math.min(127,Math.round(d/quantum)));
        if(d>0)words[b>>5]|=1<<(b&31);else gone=true;
      }
      const field=Buffer.from(f.buffer).toString('base64');
      if(label)out.set(cell,[cell,label,gone?words.map(w=>w>>>0):null,null,field]);
      else out.set(-1-cell,[-1-cell,1,null,null,field]);
    }
  }
  return out;
}
/** What has to be sent to come from one state to the next. */
function edit(from,to){
  const set=[],drop=[];
  for(const [cell,row] of to)if(JSON.stringify(from.get(cell))!==JSON.stringify(row))set.push(row);
  for(const cell of from.keys())if(!to.has(cell))drop.push(cell);
  return {set,drop};
}
/** Every triangle by its corners' places, normals, owners and depths, and every hidden source face: no order, no pieces.
 * With `steps` the numbers are rounded, otherwise they are exact. A whole build of a shallow cut does not reach the floor of the
 * tissue and takes a wrong thickness: with `steps` the depths are left out. */
function canonical(cuts,steps){
  const out=new Map(),r=(v,s)=>steps?Math.round(v*s):v;
  const add=(name,item)=>{const held=out.get(name)??out.set(name,new Map()).get(name);held.set(item,(held.get(item)??0)+1);};
  const turned=names=>{const i=names.indexOf(names.reduce((a,b)=>a<b?a:b));return [names[i],names[(i+1)%3],names[(i+2)%3]].join('|');};
  for(const cut of cuts){
    if(!cut)continue;
    const {positions:p,normals:n,owners,wall}=cut.wall,name=v=>[r(p[3*v],2e4),r(p[3*v+1],2e4),r(p[3*v+2],2e4),r(n[3*v],1e3),r(n[3*v+1],1e3),r(n[3*v+2],1e3),owners[v],...(steps?[]:[cut.depth[v],cut.total[v]])].join();
    for(let t=0;t<wall.length;t+=3)add(`wall ${cut.kind}`,turned([name(wall[t]),name(wall[t+1]),name(wall[t+2])]));
    for(const {sheet,hidden,patch} of cut.patches){
      for(const f of hidden)add(`hidden ${sheet}`,f);
      const M=source.sheets[sheet],at=v=>[0,1,2].map(a=>r([0,1,2].reduce((s,j)=>s+patch.bary[3*v+j]*M.positions[3*M.triangles[3*patch.face[v]+j]+a],0),2e4)).join();
      for(let t=0;t<patch.triangles.length;t+=3)add(`patch ${sheet}`,turned([at(patch.triangles[t]),at(patch.triangles[t+1]),at(patch.triangles[t+2])]));
    }
  }
  return out;
}
/** Triangles in one and not in the other. A corner within rounding of a half step may fall either way: its triangles are counted. */
function apart(a,b){
  let differ=0,all=0;
  for(const name of new Set([...a.keys(),...b.keys()])){
    const p=a.get(name)??new Map(),q=b.get(name)??new Map();
    for(const [t,c] of p){all+=c;differ+=Math.max(0,c-(q.get(t)??0));}
    for(const [t,c] of q)differ+=Math.max(0,c-(p.get(t)??0));
  }
  return {differ,all};
}
/** The place that each wall vertex faces across its cut. */
function partners(pieces,facings){
  const out=new Map();
  for(const [key,cut] of pieces){
    const f=facings.get(key);
    if(!f)continue;
    const p=cut.wall.positions,n=cut.wall.normals;
    f.vertex.forEach((v,i)=>{
      const q=v<0?null:(f.keys?pieces.get(f.keys[f.piece[i]]):cut).wall.positions,name=[p[3*i],p[3*i+1],p[3*i+2],n[3*i],n[3*i+1],n[3*i+2]].join();
      // Of equally near partners either may be named: the distance decides.
      out.set(name,q?Math.hypot(q[3*v]-p[3*i],q[3*v+1]-p[3*i+1],q[3*v+2]-p[3*i+2]):-1);
    });
  }
  return out;
}
class Screen{
  pieces=new Map(); facings=new Map();
  take(cuts){
    const delta=cuts.build();
    for(const [key,cut] of delta){if(cut)this.pieces.set(key,cut);else{this.pieces.delete(key);this.facings.delete(key);}}
    for(const [key,cut] of delta)if(cut?.facing)this.facings.set(key,cut.facing);
    for(const [key,f] of cuts.facing){assert.ok(this.pieces.has(key));this.facings.set(key,f);}
    return delta;
  }
}
const random=seed=>()=>{seed=seed+0x6d2b79f5|0;let t=Math.imul(seed^seed>>>15,1|seed);t=t+Math.imul(t^t>>>7,61|t)^t;return((t^t>>>14)>>>0)/4294967296;};

test('a cut head drawn by tiles after any sequence of edits is the one built from its end state, and the whole build',()=>{
  for(const seed of [1,2,3]){
    const next=random(seed),between=(a,b)=>a+(b-a)*next();
    const tiles=new TiledHeadCuts(base,source,regions,quantum,true),screen=new Screen();
    let strokes=[],state=new Map();
    for(let step=0;step<9;step++){
      const what=next();
      if(strokes.length>2&&what<.2)strokes=strokes.filter((_,i)=>i!==Math.floor(next()*strokes.length));
      else if(strokes.length&&what<.45)strokes=strokes.map((s,i)=>i===strokes.length-1?[s[0],s[1],s[2],s[3],Math.max(3,s[4]-between(1,6)),s[5]]:s);
      else{
        // A new cut anywhere, or one that goes on from the end of the last.
        const last=strokes.at(-1),from=last&&what<.75?[last[2],last[3]]:[between(8,54),between(8,50)],turn=between(0,7),long=between(3,16);
        strokes=[...strokes,[...from,Math.max(7,Math.min(56,from[0]+long*Math.cos(turn))),Math.max(7,Math.min(52,from[1]+long*Math.sin(turn))),between(3,18),between(.12,.5)]];
      }
      const to=rowsOf(strokes);
      tiles.stage(edit(state,to));state=to;
      screen.take(tiles);
      if(step%3!==2)continue;
      const fresh=new TiledHeadCuts(base,source,regions,quantum,true),again=new Screen(),whole=new NativeHeadCuts(base,source,regions,quantum,true,true);
      fresh.stage({set:[...state.values()],drop:[]});again.take(fresh);
      whole.stage({set:[...state.values()],drop:[]});
      for(const cut of screen.pieces.values())if(cut.kind==='scalp')assert.ok(cut.total.every(t=>Math.abs(t-8)<1e-3));
      assert.deepEqual([...screen.pieces.keys()].sort(),[...again.pieces.keys()].sort());
      const now=canonical(screen.pieces.values());
      assert.deepEqual(apart(now,canonical(again.pieces.values())).differ,0,`seed ${seed} step ${step}: against a fresh build`);
      assert.deepEqual(partners(screen.pieces,screen.facings),partners(again.pieces,again.facings));
      const {differ,all}=apart(canonical(screen.pieces.values(),true),canonical(whole.build().values(),true));
      assert.ok(all>500);
      assert.ok(differ<=all*2e-4,`seed ${seed} step ${step}: ${differ} of ${all} against the whole build`);
    }
  }
});

test('an edit sends only the pieces near it',()=>{
  const long=[[10,10,10,50,3,.15],[10,50,54,50,3,.15]],tiles=new TiledHeadCuts(base,source,regions,quantum,true),screen=new Screen();
  const before=rowsOf(long),after=rowsOf([...long,[54,50,54,48,10,.15]]);
  tiles.stage({set:[...before.values()],drop:[]});screen.take(tiles);
  assert.ok(screen.pieces.size>25);
  tiles.stage(edit(before,after));
  const delta=screen.take(tiles);
  assert.ok(delta.size>0&&delta.size<=6*2,`${delta.size} pieces`);
  tiles.stage({set:[],drop:[]});
  assert.equal(screen.take(tiles).size,0);
  // A cut that deepens under the skin does not rebuild the rim round the whole of it.
  const shallow=[[20,20,40,20,14,.15]],deep=[[20,20,40,20,9,.15]],one=new TiledHeadCuts(base,source,regions,quantum,true),its=new Screen();
  one.stage({set:[...rowsOf(shallow).values()],drop:[]});its.take(one);
  assert.ok(one.spent.rim>0);
  one.stage(edit(rowsOf(shallow),rowsOf([...shallow,[30,20,31,20,13,.15]])));
  assert.ok(its.take(one).size>0);
  assert.equal(one.spent.rim,0);
  one.stage(edit(rowsOf([...shallow,[30,20,31,20,13,.15]]),rowsOf(deep)));its.take(one);
  const again=new TiledHeadCuts(base,source,regions,quantum,true),fresh=new Screen();
  again.stage({set:[...rowsOf(deep).values()],drop:[]});fresh.take(again);
  assert.equal(apart(canonical(its.pieces.values()),canonical(fresh.pieces.values())).differ,0);
  // The same rows once more change nothing on the screen.
  tiles.stage({set:[...after.values()].slice(0,200),drop:[]});
  assert.equal(screen.take(tiles).size,0);
});

const affine=[[1,0,0,0],[0,1,0,0],[0,0,1,0],[0,0,0,1]];
async function sceneMaker(){
  const {OperativeSourceScene}=await import('./operativeSourceScene.ts'),THREE=await import('three');
  return ()=>{
    const surfaces=new Map();
    for(const [name,mesh] of Object.entries(source.sheets)){
      const body=name==='skin'?'scalp':name==='dura'?'dura':'bone',cells=Int32Array.from({length:mesh.positions.length/3},(_,v)=>
        id(...[0,1,2].map((a)=>Math.max(0,Math.min(shape[a]-1,Math.round(mesh.positions[3*v+a]))))));
      surfaces.set(name,{...mesh,name,body,cells,ownerCells:cells,layers:[regions[body==='scalp'?0:body==='bone'?2:4].name]});
    }
    const scene=new OperativeSourceScene({surfaces,grid:{shape,affine},outlines:{},tracts:[]},regions,base.outward,()=>new THREE.MeshStandardMaterial());
    scene.setOwner(labels,regions);
    return scene;
  };
}

test('the scene that takes pieces hides the same source triangles and opens the same gaps as one that takes the whole cut',async()=>{
  const make=await sceneMaker();
  const live=make(),fresh=make(),tiles=new TiledHeadCuts(base,source,regions,quantum,true);
  const cuts=[[12,12,12,40,3,.15],[12,40,40,40,3,.15],[40,40,40,14,8,.15],[14,30,20,30,14,.3]],states=[1,2,3,4,3,2].map(n=>rowsOf(cuts.slice(0,n)));
  const index=(scene,name)=>Array.from(scene.group.getObjectByName('source-surface:'+name)?.geometry.index?.array??[]);
  const gaps=scene=>{
    const out=new Map();
    for(const {piece,kind} of scene.headWalls.values()){
      const g=piece.mesh.geometry,p=g.getAttribute('position').array,n=g.getAttribute('normal').array,gap=g.getAttribute('cutGap')?.array;
      if(kind==='scalp')for(let v=0;v<gap.length;v++)out.set([p[3*v],p[3*v+1],p[3*v+2],n[3*v],n[3*v+1],n[3*v+2]].map(x=>Math.round(x*1e4)).join(),gap[v]);
    }
    return out;
  };
  // Tissue drawn apart: every wall that looks along +x moves by half a millimetre.
  const part=scene=>{
    for(const {piece} of scene.headWalls.values()){
      const g=piece.mesh.geometry,p=g.getAttribute('position'),n=g.getAttribute('normal');
      let moved=false;
      for(let v=0;v<p.count;v++)if(n.getX(v)>.5){p.setX(v,p.getX(v)+.5);moved=true;}
      if(moved)p.needsUpdate=true;
    }
    scene.measureHeadGaps();
  };
  const same=(a,b)=>{
    assert.ok(a.size>1000);
    let other=0;
    // The normals of the two builds round alike but for a few.
    for(const [at,gap] of a)if(!(b.has(at)&&Math.abs(b.get(at)-gap)<2e-3))other++;
    assert.ok(other<=a.size*2e-3,`${other} of ${a.size}`);
  };
  try{
    let was=new Map();
    for(const state of states){
      tiles.stage(edit(was,state));was=state;
      live.updateHeadCuts(tiles.build(),tiles.facing);
      const whole=new NativeHeadCuts(base,source,regions,quantum,true,true);
      whole.stage({set:[...state.values()],drop:[]});
      const all=whole.build();
      for(const [key] of [...fresh.headWalls])if(!all.has(key))all.set(key,null);
      fresh.updateHeadCuts(all);
      for(const name of ['skin','skullOuter','skullInner','dura'])assert.deepEqual(index(live,name),index(fresh,name),name);
      same(gaps(live),gaps(fresh));
    }
    // Only pieces that moved, or that face one that did, are measured again.
    const versions=()=>new Map([...live.headWalls].map(([key,{piece}])=>[key,piece.mesh.geometry.getAttribute('cutGap')?.version]));
    const before=versions();
    live.measureHeadGaps();
    assert.deepEqual(versions(),before);
    part(live);part(fresh);
    same(gaps(live),gaps(fresh));
    const once=new Map([...live.headWalls].map(([key,{piece}])=>[key,piece.mesh.geometry]));
    for(const g of once.values()){
      const f=g.userData.facing;
      if(!f)continue;
      const again=gapsOf(g.getAttribute('position').array,f,new Float32Array(f.vertex.length),1,f.keys?.map(k=>once.get(k)?.getAttribute('position').array));
      assert.deepEqual(g.getAttribute('cutGap').array,again);
    }
    // An end to every cut gives the source sheets back.
    tiles.stage({set:[],drop:[...was.keys()]});
    live.updateHeadCuts(tiles.build(),tiles.facing);
    assert.equal(live.headWalls.size,0);
    for(const name of ['skin','skullOuter','skullInner','dura'])assert.deepEqual(index(live,name),Array.from(source.sheets[name].triangles),name);
  }finally{live.dispose();fresh.dispose();}
});

/** An engine wall without a cavity. */
const emptyWall=reset=>{const words=new Int32Array(26+36);words.set([1,reset?1:0,0]);words[25]=36;return words.buffer;};

test('head cuts that follow the picture late end as the ones it waits for, are never drawn before their unit, and come back after a failure',async()=>{
  const make=await sceneMaker(),was=process.env.RESECTIONLAB_REFERENCE_PATHS;
  const strokes=[[12,12,12,40,8,.15],[12,40,40,40,8,.15],[40,40,40,14,8,.15],[14,30,20,30,14,.3],[22,20,30,22,3,.3]];
  const states=[0,1,2,3,4,5].map(n=>n?rowsOf(strokes.slice(0,n)):new Map([[id(2,2,2),[id(2,2,2),99,[4294967294,4294967295],null]]]));
  const baseline=[],bodies={keys:Int32Array.of(id(30,30,9)),rows:Uint32Array.of(2**20,2**32-1,2**32-1),width:3};
  const view=(i,k,extra)=>{
    const band={wordBits:32,shape,affine,subSamplesPerAxis:4,pialDistanceQuantumMm:quantum,uncutDistanceQuantumMm:quantum,nativeCutFront:1,nativeGapRows:1,bandMm:2,
      schema:'resectionlab.material-boundary-view.v1',materialBoundary:'pia-clipped-v1',bandDigest:'wall'+i,rows:[...states[k].values()],nativeBaselineRemoved:baseline};
    if(i)nativeBandEdits.set(band,{base:'wall'+(i-1),rows:states[k].size,...edit(states[k-1]??new Map(),states[k])});
    engineWalls.set(band,{base:i?'wall'+(i-1):null,record:emptyWall(!i)});
    return {stateId:'s'+i,nativeWorldV1:{},scene:{shape,affine,regions,sceneId:'test'},removed:[],moved:[],...extra,
      episodeDisplay:{episodeId:'test',revision:i+1,fieldRevisions:{materialBoundaryV1:i+1}},materialBoundaryV1:band};
  };
  const sum=a=>a&&createHash('sha1').update(new Uint8Array(a.buffer,a.byteOffset,a.byteLength)).digest('hex').slice(0,8)+':'+a.length;
  const loosed={bodyCellsV1:bodies,rigidBodies:{keys:Int32Array.of(2**20),rows:Float64Array.of(30,30,30,0,0,0,1,0,0,0,0,0,0),width:13}};
  const drawn=scene=>{
    const pieces=new Map();
    for(const [key,{piece}] of [...scene.headWalls].sort(([a],[b])=>a<b?-1:1)){
      const g=piece.mesh.geometry;
      pieces.set(key,[g.index.array,...['position','normal','cutDepth','cutTotal','cutGap'].map(n=>g.getAttribute(n)?.array)].map(sum).join());
    }
    const sheets=['skin','skullOuter','skullInner','dura'].map(n=>sum(scene.group.getObjectByName('source-surface:'+n).geometry.index.array));
    return {pieces,sheets,patches:scene.headPatches.map(p=>p.key+':'+p.mesh.name).sort()};
  };
  /** The scene with the worker's builder, which answers only when asked. */
  const slow=(scene,first)=>{
    scene.update(first);
    const {sheets,duraThicknessMm}=source,jobs=[],{backend}=scene.materialBand;
    const core=new MaterialBandCore({...base,pialRegions:[],regions,pial:null,head:{sheets,duraThicknessMm,baseline,bandMm:2}},true,false,false,true);
    backend.attachHead=()=>true;
    core.build({nativeFront:true,headOnly:true,rows:first.materialBoundaryV1.rows,quantumMm:quantum,digest:'start'});
    backend.build=job=>jobs.push(job);
    return {jobs,answer(){
      const {seq,edit,request}=jobs.shift(),result=structuredClone(edit?core.apply(edit):core.build(request));
      if(scene.materialBand.lateHead?.has(seq))scene.receiveLateHead(scene.materialBand,seq,result);else scene.applyMaterialBand(seq,result);
    }};
  };
  const run=(paths,go)=>{
    process.env.RESECTIONLAB_REFERENCE_PATHS=paths;
    try{return go();}finally{if(was===undefined)delete process.env.RESECTIONLAB_REFERENCE_PATHS;else process.env.RESECTIONLAB_REFERENCE_PATHS=was;}
  };
  const wanted=run('native-display-cpu,native-head-in-step',()=>{
    const scene=make(),out=[];
    try{
      const {jobs,answer}=slow(scene,view(0,0));
      for(let i=0;i<states.length;i++){scene.update(view(i,i));while(jobs.length)answer();scene.update(view(i,i));out.push(drawn(scene));}
    }finally{scene.dispose();}
    return out;
  });
  assert.ok(wanted.at(-1).pieces.size>6,String(wanted.at(-1).pieces.size));
  run('native-display-cpu',()=>{
    const scene=make();
    try{
      const {jobs,answer}=slow(scene,view(0,0));
      // The first opening takes the head in: nothing is drawn yet that could stay behind.
      scene.update(view(1,1));
      assert.equal(jobs.length,1);
      answer();scene.update(view(1,1));
      assert.deepEqual(drawn(scene),wanted[1]);
      let asked=0;scene.onAsyncChange=()=>{asked++;};
      // The units install at once with the old cuts; each reply brings its own.
      for(const i of [2,3]){
        scene.update(view(i,i));
        assert.equal(scene.materialBand.drawn.result.digest,'wall'+i,'the unit is drawn');
        assert.deepEqual(drawn(scene),wanted[1],'the cuts are not yet');
      }
      assert.equal(scene.materialBand.lateHead.waiting,2);
      asked=0;
      answer();assert.deepEqual(drawn(scene),wanted[2]);
      answer();assert.deepEqual(drawn(scene),wanted[3]);
      assert.equal(asked,2);
      const [log]=scene.asyncLog.filter(e=>e.kind==='head-cut').slice(-1);
      assert.deepEqual([log.outcome,log.wallRevision],['applied',4]);
      // Prepared but not drawn: the reply waits for its unit.
      const next=view(4,4);
      scene.prepareCorticalBand(next);
      assert.equal(jobs.length,1);
      answer();
      assert.deepEqual(drawn(scene),wanted[3],'no cut before its unit');
      scene.update(next);
      assert.deepEqual(drawn(scene),wanted[4]);
      // A build that fails is done once more, whole.
      const last=view(5,5);
      scene.update(last);
      scene.failMaterialBand(jobs.shift().seq,Error('test'));
      assert.deepEqual([jobs.length,jobs[0].edit,jobs[0].request.headOnly],[1,undefined,true]);
      answer();
      assert.deepEqual(drawn(scene),wanted[5],'after a failure');
      assert.equal(scene.materialBand.lateHead.waiting,0);
    }finally{scene.dispose();}
    // Tissue that comes loose is drawn with the surfaces it leaves.
    const loose=make();
    try{
      const {jobs,answer}=slow(loose,view(0,0));
      loose.update(view(1,1));answer();loose.update(view(1,1));
      loose.update(view(2,2));
      loose.prepareCorticalBand(view(3,3,loosed));
      assert.equal(loose.materialBand.drawn.result.digest,'wall2');
      answer();answer();
      const now=view(3,3,loosed);
      loose.update(now);
      assert.equal(loose.materialBand.drawn.result.digest,'wall3');
      assert.equal(jobs.length,0);
      assert.deepEqual(drawn(loose),wanted[3]);
    }finally{loose.dispose();}
  });
});

test('late head cuts keep the newest of every piece and what it faces',()=>{
  const cut=(n,facing)=>({n,...(facing?{facing}:{})}),faces=n=>({vertex:Int32Array.of(n)});
  const merged=mergeHeadDelta({head:new Map([['a',cut(1,faces(1))],['b',cut(1,faces(1))],['c',null]]),facing:new Map([['d',faces(1)],['b2',faces(1)]])},
    {head:new Map([['b',cut(2)],['b2',cut(2)]]),facing:new Map([['a',faces(2)]])});
  assert.deepEqual([...merged.head].sort(),[['a',cut(1,faces(2))],['b',cut(2)],['b2',cut(2,faces(1))],['c',null]]);
  assert.deepEqual([...merged.facing],[['d',faces(1)]]);
  const late=new LateHeadCuts();
  late.send(3,{after:3,wallRevision:30,at:100});late.send(4,{after:4,wallRevision:40,at:120});late.send(5,{after:5,wallRevision:50,at:130});
  late.reply(4,{head:new Map([['a',cut(1)]])},7);
  assert.deepEqual([late.waiting,late.has(3),late.has(5)],[2,false,true]);
  assert.equal(late.take(3),undefined,'its unit is not drawn');
  late.reply(5,{head:new Map([['b',null]])},8);
  const {head,...job}=late.take(5);
  assert.deepEqual([[...head.keys()].sort(),job.at,job.wallRevision,job.edits,late.waiting],[['a','b'],100,50,3,0]);
});
