import test from 'node:test';
import assert from 'node:assert/strict';
import {buildHeadCuts, corticalRows, NativeHeadCuts, strataDepth} from './nativeHeadBand.ts';
import {cutFaceBands} from './cutFaceBands.ts';
import {directedLoops} from './materialBoundarySurface.ts';

const shape = [12,12,14], id = (x,y,z) => (x*12+y)*14+z;
const regions = ['Scalp skin','Subcutaneous tissue and galea','Skull cortical bone','Diploe','Dura (assumed)']
  .map((name,i) => ({name,id:i+1,material:['soft_tissue','soft_tissue','bone','bone','membrane'][i]}));
const labels = new Uint16Array(12*12*14);
const base = {shape, labels, n:4, spacingMm:1, outward:[0,0,1], pialRegions:new Set()};
const quantum = .125/127;
function sheet(z, sign=1) {
  const positions=[], normals=[], triangles=[];
  for (let i=0; i<25; i++) for (let j=0; j<25; j++) {
    const a=25*i+j;
    positions.push(.5*i,.5*j,z+.04*(i-12));
    normals.push(-.08*sign,0,sign);
    if (i && j) triangles.push(...(sign>0 ? [a-26,a-1,a,a-26,a,a-25] : [a-26,a,a-1,a-26,a-25,a]));
  }
  return {positions:Float32Array.from(positions),normals:Float32Array.from(normals),triangles:Uint32Array.from(triangles)};
}
const source={sheets:{skin:sheet(11.6),skullOuter:sheet(7.65),skullInner:sheet(3.5),dura:sheet(2.45)},
  duraThicknessMm:.6,baseline:[]};
const rows=[];
for (let x=0;x<12;x++) for (let y=0;y<12;y++) for (let z=2;z<=11;z++) {
  const label = [5,0,3,4,4,3,2,2,1,1][z-2], cell=id(x,y,z);
  labels[cell]=label;
  if (!label || x<4 || x>8 || y<4 || y>8) continue;
  const words=[0,0];
  for (let bit=0;bit<64;bit++) {
    const dx=x-6+(bit>>4)/4-.375, dy=y-6+(bit>>2&3)/4-.375;
    if (Math.hypot(dx,dy) > (label===5 ? 1 : 1.6)) words[bit>>5] |= 1<<(bit&31);
  }
  rows.push([cell,label,words.every(w=>w===-1)?null:words.map(w=>w>>>0),null]);
}

test('native masks cut each source layer with its own finish and a shared rim within 0.00001 mm', t=>{
  const cuts=buildHeadCuts(base,source,regions,rows,quantum);
  assert.deepEqual(cuts.map(c=>c.kind),['scalp','bone','dura']);
  let worst=0, samples=0;
  for (const cut of cuts) {
    assert.equal(cut.patches.length,cut.kind==='bone'?2:1);
    assert.ok(cut.wall.wall.length && cut.depth.some(d=>d>.2));
    assert.equal(cut.rims,cut.patches.length);
    assert.equal(cut.welded,cut.rims);
    const rims=directedLoops(cut.wall.wall,()=>true);
    assert.equal(rims.length,2);
    const wallPoints=rims.flat().map(i=>cut.wall.positions.subarray(3*i,3*i+3));
    for (const {sheet,patch,hidden} of cut.patches) {
      assert.ok(hidden.length);
      const mesh=source.sheets[sheet];
      const point=v=>[0,1,2].map(a=>{
        let p=0;
        for(let k=0;k<3;k++) p+=mesh.positions[3*mesh.triangles[3*patch.face[v]+k]+a]*patch.bary[3*v+k];
        return p;
      });
      // The smaller of the patch boundaries surrounds the cut. The other is the intact sheet.
      const loops=directedLoops(patch.triangles,()=>true);
      const radius=loop=>Math.max(...loop.map(v=>{const [x,y]=point(v);return Math.hypot(x-6,y-6);}));
      const rim=loops.sort((a,b)=>radius(a)-radius(b))[0];
      assert.ok(rim.length>15 && Math.abs(radius(rim)-(sheet==='dura'?1:1.6))<.25);
      for(const v of rim) {
        const [x,y,z]=point(v);
        worst=Math.max(worst,Math.min(...wallPoints.map(p=>Math.hypot(p[0]-x,p[1]-y,p[2]-z))));
        samples++;
      }
    }
  }
  t.diagnostic(`${samples} rim points, max error ${worst} mm`);
  assert.ok(worst<=1e-5);
});

test('where the start names the layers of the scalp, a cut wall shows each at its own depth',()=>{
  // Skin 1, fat with galea 1, loose tissue 1 and pericranium 1 cell of the 4 mm scalp above the skull at 7.65.
  const named=[...regions,{id:18,name:'Loose areolar tissue under the galea (assumed)',material:'soft_tissue'},
    {id:19,name:'Pericranium under the scalp (assumed)',material:'soft_tissue'}];
  const relabel={8:19,9:18,10:2,11:1}, own=labels.slice(), edits=[];
  for(const [cell,label] of [...labels.entries()])if(label===1||label===2)own[cell]=relabel[cell%14];
  for(const [c,l,...rest] of rows)if(l<=2)edits.push([c,relabel[c%14],...rest]);
  const at={1:[],2:[],18:[],19:[]}, plain=[];
  for(const [names,into] of [[named,at],[named.slice(0,5).concat({...named[5],name:'x scalp'},{...named[6],name:'y scalp'}),plain]]){
    const [cut]=buildHeadCuts({...base,labels:own},source,names,edits,quantum);
    for(let v=0;v<cut.depth.length;v++){
      const {outer,inner}=cutFaceBands('scalp',cut.total[v]), galea=inner+.55*(cut.total[v]-inner), d=cut.depth[v];
      const band=d<outer?'skin':d<inner?'fat':d<galea?'galea':'deep', label=own[cut.wall.owners[v]];
      (Array.isArray(into)?into:into[label])?.push(Array.isArray(into)?[label,band]:band);
    }
  }
  const share=(bands,...of)=>bands.filter(b=>of.includes(b)).length/bands.length;
  assert.ok(at[19].length>20&&share(at[19],'deep')>.95,JSON.stringify([at[19].length,share(at[19],'deep')]));
  assert.ok(share(at[18],'deep')>.8&&share(at[1],'skin')>.8&&share(at[2],'fat','galea')>.8,JSON.stringify([share(at[18],'deep'),share(at[1],'skin'),share(at[2],'fat','galea')]));
  // Without the names the finish has shares alone, and the loose layer looks like fat and galea.
  const loose=plain.filter(([l])=>l===18).map(([,b])=>b);
  assert.ok(share(loose,'deep')<.2,String(share(loose,'deep')));
  for(const t of [3,7,12]){
    let last=-1;
    for(let d=0;d<=t;d+=.05){const x=strataDepth(d,t,.3*t,.6*t);assert.ok(x>=last&&x<=t);last=x;}
  }
});

test('mask-only scalp removal reaches the sloped roof without replacing any signed gap samples',()=>{
  const edits=rows.filter(r=>r[1]<=2).map(([c,l])=>[c,l,[0,0],null]);
  assert.equal(edits.length,100);
  const signed=(cell,bytes)=>[cell,1,null,null,Buffer.from(bytes).toString('base64')];
  const band=new NativeHeadCuts(base,source,regions,quantum,true);
  const count=(set,drop=[])=>{
    band.stage({set,drop});
    const cut=[...band.build().values()].find(c=>c?.kind==='scalp');
    return cut.opening.removed.reduce((s,v)=>s+v,0);
  };
  assert.equal(count(edits),400);
  // One older front on an emptied cell must not close a through-opening.
  const cell=id(7,6,11),gap=-1-id(7,6,12)-labels.length;
  const full=signed(cell,new Int8Array(64).fill(-127));
  full[2]=[0,0];
  assert.equal(count([full]),400);
  // Here every roof node lies in the gap. Positive and exactly-zero
  // samples are distinct from missing data, even within a mixed row.
  assert.equal(count([signed(gap,Int8Array.from({length:64},(_,s)=>[-127,0,127,-1][s>>4]))]),392);
  assert.equal(count([signed(gap,new Int8Array(64).fill(127))]),384);
  assert.equal(count([],[gap]),400);
  // A retained outer cell stops the walk. The deeper losses remain.
  assert.equal(count([],[cell]),384);
});

test('a measured gap blocks mask loss from reaching an unsampled roof beyond it',()=>{
  const band=new NativeHeadCuts(base,{...source,sheets:{...source.sheets,skin:sheet(12.8)}},regions,quantum,true);
  const edits=rows.filter(r=>r[1]<=2).map(([c,l])=>[c,l,[0,0],null]);
  const gap=-1-id(7,6,12)-labels.length;
  const count=()=>{
    const [cut]=band.build().values();
    return cut.opening.removed.reduce((s,v)=>s+v,0);
  };
  band.stage({set:edits,drop:[]});
  assert.equal(count(),400);
  band.stage({set:[[gap,1,null,null,Buffer.alloc(64,127).toString('base64')]],drop:[]});
  assert.equal(count(),384);
});

test('an analytic scalp cut with no reach across the gap keeps the native positive clamp',()=>{
  const edits=rows.filter(r=>r[1]<=2).map(([c,l])=>[c,l,[0,0],null,Buffer.alloc(64,129).toString('base64')]);
  const band=new NativeHeadCuts(base,source,regions,quantum,true);
  band.stage({set:edits,drop:[]});
  const [cut]=band.build().values();
  assert.equal(cut.opening.removed.reduce((s,v)=>s+v,0),100);
});

test('a mask-only cell entirely below a registered thin sheet does not open it',()=>{
  const band=new NativeHeadCuts(base,{...source,sheets:{...source.sheets,dura:sheet(4)}},regions,quantum,true);
  band.stage({set:[[id(6,6,2),5,[0,0],null]],drop:[]});
  const [cut]=band.build().values();
  assert.equal(cut.opening.removed.some(Boolean),false);
});

test('an edit confined to subcutaneous material leaves skin and bone closed, and baseline removals stay authored',()=>{
  const edits=rows.filter(row=>row[1]===2);
  const [cut]=buildHeadCuts(base,source,regions,edits,quantum);
  assert.equal(cut.kind,'scalp');
  assert.ok(cut.wall.wall.length);
  assert.equal(cut.patches.length,0);
  assert.deepEqual(buildHeadCuts(base,{...source,baseline:edits.map(row=>row[0])},regions,edits,quantum),[]);
});

test('a blind bore opens the outer table only and its wall picks retained material',()=>{
  const edits=rows.filter(([cell,label])=>label===3 && cell%14===7);
  const [cut]=buildHeadCuts(base,source,regions,edits,quantum);
  assert.deepEqual(cut.patches.map(p=>p.sheet),['skullOuter']);
  assert.equal(cut.welded,1);
  const emptied=new Set(edits.filter(row=>row[2]?.every(w=>!w)).map(row=>row[0]));
  const owners=cut.wall.owners.filter(c=>c>=0);
  assert.ok(owners.length && owners.every(c=>!emptied.has(c) && [3,4].includes(labels[c])));
});

test('only lost material below the pia seeds a cortical band in mixed native rows',()=>{
  const brain={...base,spacingMm:.9999999999999999,brainLabels:new Set([7])};
  const pia=btoa(String.fromCharCode(127,255).repeat(32));
  const rest=[id(1,0,0),7,[0x55555555,0x55555555],pia];
  const lost=[id(8,0,0),7,[0x55555554,0x55555555],pia];
  const adjacent=[id(8,1,0),5,[0,0],null], acrossEdge=[id(7,11,13),5,[0,0],null];
  const extraRing=[id(8,3,0),5,[0,0],null];
  assert.deepEqual(corticalRows(brain,[rest,lost,adjacent,acrossEdge,extraRing],2),[lost,adjacent]);
});

async function headSceneFixture(){
  const {OperativeSourceScene}=await import('./operativeSourceScene.ts');
  const THREE=await import('three');
  const affine=[[1,0,0,0],[0,1,0,0],[0,0,1,0],[0,0,0,1]];
  const make=(surfaces=new Map())=>{
    for(const [name,mesh] of Object.entries(source.sheets)) {
      const body=name==='skin'?'scalp':name==='dura'?'dura':'bone';
      const cells=Int32Array.from({length:mesh.positions.length/3},(_,v)=>id(
        Math.round(mesh.positions[3*v]),Math.round(mesh.positions[3*v+1]),Math.round(mesh.positions[3*v+2])));
      surfaces.set(name,{...mesh,name,body,cells,ownerCells:cells,layers:[regions[body==='scalp'?0:body==='bone'?2:4].name]});
    }
    const scene=new OperativeSourceScene({surfaces,grid:{shape,affine},outlines:{},tracts:[]},regions,base.outward,()=>new THREE.MeshStandardMaterial());
    scene.setOwner(labels,regions);
    return scene;
  };
  return {affine,make};
}

test('only native views replace the sheet and wall together and reset restores the original source indices', async()=>{
  const {affine,make}=await headSceneFixture();
  const surfaces=new Map(),scene=make(surfaces);
  const view={stateId:'a',scene:{shape,affine,regions,sceneId:'test'},removed:[],moved:[],
    episodeDisplay:{episodeId:'test',revision:1,fieldRevisions:{materialBoundaryV1:1}},
    materialBoundaryV1:{wordBits:32,shape,affine,subSamplesPerAxis:4,pialDistanceQuantumMm:quantum,
      schema:'resectionlab.material-boundary-view.v1',materialBoundary:'pia-clipped-v1',bandMm:2,bandDigest:'a',rows}};
  const get=name=>scene.group.getObjectByName(name);
  try {
    const skin=get('source-surface:skin'), pristine=skin.geometry.index;
    scene.update(view);
    assert.equal(get('source-native-wall:scalp'),undefined);
    assert.equal(skin.geometry.index,pristine);
    const head={...view,stateId:'b',materialBoundaryV1:{...view.materialBoundaryV1,bandDigest:'b',nativeBaselineRemoved:[]}};
    assert.equal(scene.prefetchMaterialBand(head),false);
    scene.update(head);
    assert.notEqual(skin.geometry.index,pristine);
    for(const kind of ['scalp','bone'])
      assert.equal(get('source-native-wall:'+kind)?.material.userData.cutFace,kind);
    assert.equal(get('source-native-wall:dura'),undefined);
    const leaf=get('source-retained:dura');
    assert.ok(leaf.visible && leaf.material.userData.duraSheet);
    assert.equal(get('source-surface:dura').visible,false);
    assert.ok(!leaf.userData.retainedFaces.includes(id(6,6,2)));
    assert.ok(leaf.userData.retainedFaces.includes(id(8,6,2)));
    assert.equal(get('source-native-wall:bone').castShadow,true,'cut rim screens the bed from the lamp');
    assert.equal(get('source-native-wall:scalp').castShadow,false);
    assert.equal(leaf.castShadow,false);
    assert.equal(get('source-surface:skullOuter').castShadow,false);
    for(const name of surfaces.keys()) assert.equal(!!get('source-native-patch:'+name), name!=='dura');
    assert.equal(scene.cavity.field,null);
    scene.update({...view,stateId:'c',materialBoundaryV1:{...view.materialBoundaryV1,bandDigest:'c',rows:[],nativeBaselineRemoved:[]}});
    assert.equal(skin.geometry.index,pristine);
    assert.equal(get('source-native-wall:scalp'),undefined);
    assert.equal(get('source-native-patch:skin'),undefined);
    assert.ok(leaf.userData.retainedFaces.includes(id(6,6,2)));
  } finally {scene.dispose();}
});

test('a freed core of bone is drawn and touched where the engine has it, over the hole it left, until a Reset', async()=>{
  const THREE=await import('three'), {affine,make}=await headSceneFixture(), scene=make(new Map());
  const body=2**20, cells=[4,5,6,7].map(z=>id(6,6,z)), full=2**32-1;
  const band={wordBits:32,shape,affine,subSamplesPerAxis:4,pialDistanceQuantumMm:quantum,schema:'resectionlab.material-boundary-view.v1',
    materialBoundary:'pia-clipped-v1',bandMm:2,nativeBaselineRemoved:[]};
  const view={stateId:'a',nativeWorldV1:{},scene:{shape,affine,regions,sceneId:'test'},removed:[],moved:[],materialBoundaryV1:{...band,bandDigest:'a',rows},
    episodeDisplay:{episodeId:'test',revision:1,fieldRevisions:{materialBoundaryV1:1}},
    bodyCellsV1:{keys:Int32Array.from(cells),rows:Uint32Array.from(cells.flatMap(()=>[body,full,full])),width:3}};
  const ras=v=>new THREE.Vector3(...affine.slice(0,3).map(r=>r[0]*v[0]+r[1]*v[1]+r[2]*v[2]+r[3]));
  const pose=(p,angle)=>({keys:Int32Array.of(body),rows:Float64Array.of(...p,0,Math.sin(angle/2),0,Math.cos(angle/2),0,0,0,0,0,0),width:13});
  const get=name=>scene.group.getObjectByName(name);
  try {
    const at=ras([6,6,30]).toArray();
    scene.update({...view,rigidBodies:pose(at,0)});
    const wall=get('free-body:'+body), sheet=get(`free-body:${body}:surface`), {geometry}=wall;
    assert.equal(wall.material.userData.cutFace,'bone');
    assert.ok(sheet.material.userData.boneSurface);
    assert.ok(get('source-native-wall:bone'));
    // One more pose: the same geometry under another matrix.
    const turned=[at[0]+2,at[1],at[2]-3];
    scene.update({...view,rigidBodies:pose(turned,.5),episodeDisplay:{...view.episodeDisplay,revision:2}});
    assert.equal(get('free-body:'+body).geometry,geometry);
    const [drawn]=scene.summary().freeBodies;
    assert.deepEqual([drawn.id,drawn.kind,drawn.samples],[body,'bone',256]);
    assert.ok(Math.hypot(...drawn.at.map((v,i)=>v-turned[i]))<.05,`${drawn.at} against ${turned}`);
    // Pointed at from the side, it answers with its own cell at the place it is seen.
    scene.group.updateMatrixWorld(true);
    const ray=new THREE.Raycaster(new THREE.Vector3(turned[0],turned[1]-20,turned[2]),new THREE.Vector3(0,1,0));
    const [hit]=ray.intersectObjects(scene.picks), found=scene.resolve(hit,()=>[0,0,0]);
    assert.equal(hit.object.userData.nativeBody,body);
    assert.ok(cells.includes(found.cell));
    assert.deepEqual(found.point,hit.point.toArray());
    assert.equal(found.layer,regions[labels[found.cell]-1].name);
    let disposed=0;
    geometry.addEventListener('dispose',()=>disposed++);
    scene.update({...view,bodyCellsV1:undefined,materialBoundaryV1:{...band,bandDigest:'c',rows:[]}});
    assert.equal(get('free-body:'+body),undefined);
    assert.equal(disposed,1);
    assert.equal(scene.summary().freeBodies,undefined);
    assert.ok(!scene.picks.some(mesh=>mesh.userData.nativeBody));
  } finally {scene.dispose();}
});

test('the signed distance, including the full cells beyond a bore, clips both skull tables, scalp and dura', t=>{
  const q=.5/127;
  const front=rows.map(([cell,label,words])=>{
    const x=Math.floor(cell/(12*14)),y=Math.floor(cell/14)%12;
    const bytes=Int8Array.from({length:64},(_,bit)=>{
      const d=Math.hypot(x-6+(bit>>4)/4-.375,y-6+(bit>>2&3)/4-.375)-(label===5?1:1.6);
      return Math.max(-127,Math.min(127,Math.round(d/q))) || (d>0?1:-1);
    });
    return [cell,label,words,null,Buffer.from(bytes).toString('base64')];
  });
  const cuts=buildHeadCuts(base,source,regions,front,q);
  assert.equal(cuts.length,3);
  for(const c of cuts){
    assert.equal(c.rims,c.kind==='bone'?2:1);
    assert.equal(c.welded,c.rims);
    const p=c.wall.positions;
    let worst=0;
    for(const v of new Set(c.wall.wall))
      worst=Math.max(worst,Math.abs(Math.hypot(p[3*v]-6,p[3*v+1]-6)-(c.kind==='dura'?1:1.6)));
    t.diagnostic(c.kind+' bore worst error '+worst+' mm');
    assert.ok(worst<.05);
  }
});

test('the native bore and kerf use measured nodes at both skull tables, skin and dura',async t=>{
  const {MaterialBandCore}=await import('./materialBoundaryCore.ts');
  const init={...base,regions,pial:null,pialRegions:[],head:{...source,bandMm:2}};
  const core=new MaterialBandCore(init);
  const request={nativeFront:true,nativeGapRows:true,quantumMm:quantum,uncutQuantumMm:.5/127,digest:'front'};
  for(const half of [0,1.18]){
    const rows=[];
    for(const [label,lo,hi] of [[1,8,11],[3,4,7],[5,2,2]]){
      for(let x=2;x<=10;x++)for(let y=3;y<=9;y++)for(let z=lo-2;z<=hi+2;z++){
        const cell=id(x,y,z),front=new Int8Array(64),mask=[0,0];
        for(let k=0;k<64;k++){
          const u=x+(k>>4)/4-.375,v=y+(k>>2&3)/4-.375,w=z+(k&3)/4-.375;
          const d=Math.hypot(Math.max(0,Math.abs(u-6)-half),v-6-.15*(w-hi))-1.28;
          if(d>0)mask[k>>5]|=1<<(k&31);
          front[k]=Math.max(-127,Math.min(127,Math.round(d*254)))||(d>0?1:-1);
        }
        if(front.every(x=>x===127))continue;
        const bytes=Buffer.from(front).toString('base64');
        if(z>=lo&&z<=hi)rows.push([cell,labels[cell],mask.every(w=>w===-1)?null:mask.map(w=>w>>>0),null,bytes]);
        else rows.push([-1-cell-label*labels.length,label,null,null,bytes]);
      }
    }
    const result=core.build({...request,rows});
    assert.equal(result.nativeUpdate.head.size,3);
    for(const cut of result.nativeUpdate.head.values()){
      assert.equal(cut.welded,cut.kind==='bone'?2:1);
      assert.ok(cut.rimVertices>50);
      assert.equal(cut.rimFallbacks,0);
      t.diagnostic(JSON.stringify({half,kind:cut.kind,vertices:cut.rimVertices,fallbacks:cut.rimFallbacks}));
    }
    const reset=core.apply({...request,set:[],drop:rows.map(r=>r[0])});
    assert.deepEqual([...reset.nativeUpdate.head.values()],[null,null,null]);
  }
});

test('every signed wall and weld normal faces the bore or the round-ended kerf', t=>{
  const q=.5/127;
  for(const [half,r] of [[0,1.53],[1.42,.62]]){
    const dx=x=>Math.max(6-half,Math.min(6+half,x))-x;
    const front=rows.map(([cell,label])=>{
      const x=Math.floor(cell/(12*14)),y=Math.floor(cell/14)%12;
      const words=[0,0], bytes=new Int8Array(64);
      for(let bit=0;bit<64;bit++){
        const d=Math.hypot(dx(x+(bit>>4)/4-.375),6-y-(bit>>2&3)/4+.375)-r;
        if(d>0)words[bit>>5]|=1<<(bit&31);
        bytes[bit]=Math.max(-127,Math.min(127,Math.round(d/q))) || (d>0?1:-1);
      }
      return [cell,label,words.every(w=>w===-1)?null:words.map(w=>w>>>0),null,Buffer.from(bytes).toString('base64')];
    });
    const cuts=buildHeadCuts(base,source,regions,front,q);
    assert.equal(cuts.length,3);
    for(const {kind,wall,rims,welded} of cuts){
      assert.equal(rims,kind==='bone'?2:1);
      assert.equal(welded,rims);
      const {positions:p,normals:n}=wall,vertices=new Set(wall.wall);
      let lowest=1;
      for(const v of vertices){
        const x=dx(p[3*v]),y=6-p[3*v+1];
        lowest=Math.min(lowest,(x*n[3*v]+y*n[3*v+1])/Math.hypot(x,y));
      }
      t.diagnostic(JSON.stringify({kind,half,vertices:vertices.size,lowest}));
      assert.ok(vertices.size>200 && lowest>0);
    }
  }
});

test('native head edit rebuilds only touched sheet openings through changes and reset',async()=>{
  const {MaterialBandCore}=await import('./materialBoundaryCore.ts');
  const twin={};
  for(const [name,m] of Object.entries(source.sheets))twin[name]={
    positions:Float32Array.from([...m.positions,...m.positions.map((v,i)=>i%3?v:v+16)]),
    normals:Float32Array.from([...m.normals,...m.normals]),
    triangles:Uint32Array.from([...m.triangles,...m.triangles.map(i=>i+m.positions.length/3)])};
  const labels=new Uint16Array(28*12*14);labels.set(base.labels);labels.set(base.labels,16*12*14);
  const init={...base,shape:[28,12,14],labels,regions,pial:null,pialRegions:[],head:{...source,sheets:twin,bandMm:2}};
  const core=new MaterialBandCore(init),request=rows=>({rows,nativeFront:true,quantumMm:quantum,digest:'head'});
  const distant=rows.map(([c,...rest])=>[c+16*12*14,...rest]);
  const held=core.build(request(distant)).nativeUpdate.head;
  assert.equal(held.size,3);
  let previous=[];
  for(const local of [rows,rows.filter(row=>row[0]%14!==7),rows,[]]){
    const edit=core.apply({...request([]),set:local,drop:previous.map(row=>row[0])});
    const full=new MaterialBandCore(init).build(request([...local,...distant]),{reference:true});
    for(const [k,v] of edit.nativeUpdate.head){
      assert.ok(Number(k.split('/')[1])<16*12*14);
      if(v)held.set(k,v);else held.delete(k);
    }
    assert.deepEqual(held,full.nativeUpdate.head);
    previous=local;
  }
});

test('overlapping native openings weld across a whole missing dura column',async t=>{
  const {NativeHeadCuts}=await import('./nativeHeadBand.ts');
  const owner=labels.slice(),set=[];
  for(let x=2;x<=10;x++)for(let y=2;y<=10;y++)for(let z=1;z<=4;z++){
    const c=id(x,y,z);
    if(x===8&&y===6&&z===2)owner[c]=13;
    const front=new Int8Array(64),words=[0,0];
    for(let s=0;s<64;s++){
      const a=x+(s>>4)/4-.375,b=y+(s>>2&3)/4-.375;
      const d=Math.min(Math.hypot(a-5,b-6),Math.hypot(a-7,b-6))-1.27;
      front[s]=Math.max(-127,Math.min(127,Math.round(d*254)));
      if(d>0)words[s>>5]|=1<<(s&31);
    }
    const physical=owner[c]===5;
    if(!front.every(d=>d===127))set.push([physical?c:-1-c,5,physical&&!words.every(w=>w===-1)?words.map(w=>w>>>0):null,null,Buffer.from(front).toString('base64')]);
  }
  const head=new NativeHeadCuts({...base,labels:owner},source,regions,.5/127,true);
  head.stage({set,drop:[]});
  const [cut]=head.build().values();
  t.diagnostic(JSON.stringify([cut.rimVertices,cut.rimFallbacks,cut.rims,cut.welded]));
  assert.ok(cut.rimVertices>100);
  assert.deepEqual([cut.rimFallbacks,cut.rims,cut.welded],[0,1,1]);
  assert.equal(directedLoops(cut.wall.wall,()=>true).length,2);
});

test('a re-cut opening updates the sheet index in place and matches a fresh build (A11)', async()=>{
  const {affine,make}=await headSceneFixture();
  const wider=rows.map(([cell,label,,pia])=>{
    const x=Math.floor(cell/(12*14)),y=Math.floor(cell/14)%12,words=[0,0];
    for (let bit=0;bit<64;bit++) {
      const dx=x-6+(bit>>4)/4-.375, dy=y-6+(bit>>2&3)/4-.375;
      if (Math.hypot(dx,dy) > (label===5 ? 1.4 : 2.0)) words[bit>>5] |= 1<<(bit&31);
    }
    return [cell,label,words.every(w=>w===-1)?null:words.map(w=>w>>>0),pia];
  });
  const view=(stateId,digest,band)=>({stateId,scene:{shape,affine,regions,sceneId:'test'},removed:[],moved:[],
    episodeDisplay:{episodeId:'test',revision:1,fieldRevisions:{materialBoundaryV1:1}},
    materialBoundaryV1:{wordBits:32,shape,affine,subSamplesPerAxis:4,pialDistanceQuantumMm:quantum,
      schema:'resectionlab.material-boundary-view.v1',materialBoundary:'pia-clipped-v1',bandMm:2,bandDigest:digest,rows:band,nativeBaselineRemoved:[]}});
  const live=make(), fresh=make();
  const original=new Map(), pristineOf=(scene,name)=>original.get(name);
  original.set('skin',live.group.getObjectByName('source-surface:skin').geometry.index);
  try {
    live.update(view('a','a',rows));
    const skin=live.group.getObjectByName('source-surface:skin'), first=skin.geometry.index;
    // The worker's incremental reply: a head delta for the same openings (updateHeadCuts), against a fresh install.
    const cuts=buildHeadCuts(base,source,regions,wider,quantum);
    first.clearUpdateRanges();
    live.updateHeadCuts(new Map(cuts.map(c=>[c.kind,c])));
    fresh.update(view('a','a',rows));
    fresh.installHeadCuts(buildHeadCuts(base,source,regions,wider,quantum));
    const again=fresh.group.getObjectByName('source-surface:skin').geometry.index;
    assert.equal(skin.geometry.index,first,'the working index is updated in place');
    assert.deepEqual(Array.from(skin.geometry.index.array),Array.from(again.array),'the same drawn sheet as a fresh install');
    const uploaded=first.updateRanges.reduce((n,r)=>n+r.count,0);
    assert.ok(uploaded>0&&uploaded<first.array.length,'only the changed triangles are uploaded');
    for(const name of ['skullOuter','skullInner','dura']){
      const a=live.group.getObjectByName('source-surface:'+name)?.geometry.index,b=fresh.group.getObjectByName('source-surface:'+name)?.geometry.index;
      if(a&&b)assert.deepEqual(Array.from(a.array),Array.from(b.array),name);
    }
    // A new first cell changes the opening key. At retirement some faces still belong
    // to the narrower cut and others must become visible. Compare every sheet.
    const smaller=buildHeadCuts(base,source,regions,rows,quantum);
    const change=new Map(cuts.map(c=>[c.kind,null]));
    for(const cut of smaller)change.set(cut.kind+'/new',cut);
    live.updateHeadCuts(change);
    fresh.installHeadCuts(buildHeadCuts(base,source,regions,rows,quantum));
    for(const name of ['skin','skullOuter','skullInner','dura']){
      const index=scene=>scene.group.getObjectByName('source-surface:'+name)?.geometry.index.array;
      assert.deepEqual(index(live),index(fresh),name+' after a key change');
    }
    live.updateHeadCuts(new Map(smaller.map(c=>[c.kind+'/new',null])));
    assert.equal(skin.geometry.index,pristineOf(live,'skin'),'an ended opening restores the original index');
  } finally {live.dispose();fresh.dispose();}
});

test('a native band that gains head cuts keeps its drawn band until the new band draws, then matches a fresh scene (A11)', async()=>{
  const {affine,make}=await headSceneFixture();
  const view=(stateId,band,baseline=[])=>({stateId,scene:{shape,affine,regions,sceneId:'test'},removed:[],moved:[],nativeWorldV1:{},
    episodeDisplay:{episodeId:'test',revision:1,fieldRevisions:{materialBoundaryV1:1}},
    materialBoundaryV1:{wordBits:32,shape,affine,subSamplesPerAxis:4,pialDistanceQuantumMm:quantum,nativeCutFront:1,
      schema:'resectionlab.material-boundary-view.v1',materialBoundary:'pia-clipped-v1',bandMm:2,bandDigest:stateId,rows:band,nativeBaselineRemoved:baseline}});
  const live=make(),fresh=make();
  const drawn=scene=>{
    const names=[];scene.group.traverse(o=>{if(/^source-native|cavity|wall/.test(o.name))names.push(o.name);});
    return {names:names.sort(),indices:['skin','skullOuter','skullInner','dura'].map(n=>Array.from(scene.group.getObjectByName('source-surface:'+n)?.geometry.index?.array??[]))};
  };
  try {
    live.update(view('plain',rows,rows.map(r=>r[0])));
    assert.equal(live.materialBand?.head,false,'no head edit yet');
    const backend=live.materialBand.backend,drop=live.dropMaterialBand.bind(live);
    let dropped=0;live.dropMaterialBand=(...a)=>{dropped++;return drop(...a);};
    live.update(view('head',rows));
    assert.equal(dropped,0,'handed over, never dropped first');
    fresh.update(view('head',rows));
    assert.equal(live.materialBand.head,true);
    assert.notEqual(live.materialBand.backend,backend,'a whole new band');
    assert.equal(live.retiringBand,undefined,'the drawn band is retired once the new band drew');
    assert.deepEqual(drawn(live),drawn(fresh));
    // With the rows' base unchanged the edit joins the running band instead, and draws the same.
    const baseline=[],start=rows.filter(r=>!r[2]),was=process.env.RESECTIONLAB_REFERENCE_PATHS;
    for(const rebuild of [false,true]){
      const joined=make();
      if(rebuild)process.env.RESECTIONLAB_REFERENCE_PATHS='native-head-rebuild';
      try{
        joined.update(view('start',start,baseline));
        const band=joined.materialBand;
        assert.equal(band.head,false);
        joined.update(view('head',rows,baseline));
        assert.equal(joined.materialBand.head,true);
        assert.equal(joined.materialBand===band,!rebuild);
        assert.deepEqual(drawn(joined),drawn(fresh));
      }finally{
        if(was===undefined)delete process.env.RESECTIONLAB_REFERENCE_PATHS;else process.env.RESECTIONLAB_REFERENCE_PATHS=was;
        joined.dispose();
      }
    }
  } finally {live.dispose();fresh.dispose();}
});

test('first head edit with the same baseline reuses the direct cortex and matches every fresh head column',async()=>{
  const {MaterialBandCore}=await import('./materialBoundaryCore.ts');
  const init={...base,pialRegions:[],regions,pial:null},head={...source,bandMm:2};
  const core=new MaterialBandCore(init,false,true,false,true);
  const start=rows.filter(r=>!r[2]);
  const request={nativeFront:true,quantumMm:quantum,rows:start,digest:'start'};
  core.build(request);
  const before=core.native;
  assert.equal(core.attachHead(head,start,quantum,false),true);
  assert.equal(init.head,undefined);
  const result=core.apply({set:rows.filter(r=>r[2]),drop:[],quantumMm:quantum,digest:'cut'});
  assert.equal(core.native,before);
  const fresh=new MaterialBandCore({...init,head},false,true,false,true).build({...request,rows,digest:'cut'});
  assert.ok(result.nativeUpdate.head.size>=3);
  assert.deepEqual(result.nativeUpdate.head,fresh.nativeUpdate.head);
});

test('the wall worker takes the head layers between two edits, and before its first build',async()=>{
  const {MaterialBandCore}=await import('./materialBoundaryCore.ts');
  const replies=[],previous=globalThis.self,Channel=globalThis.MessageChannel,channels=[];
  let next;
  globalThis.MessageChannel=class extends Channel{constructor(){super();channels.push(this);}};
  globalThis.self={postMessage(reply){replies.push(reply);next?.();}};
  const send=data=>globalThis.self.onmessage({data:structuredClone(data)});
  const reply=async()=>{while(!replies.length)await new Promise(resolve=>{next=resolve;});return replies.shift();};
  try{
    await import('./materialBoundary.worker.ts');
    const init={...base,pialRegions:[],regions,pial:null},head={...source,bandMm:2},start=rows.filter(r=>!r[2]);
    const request={nativeFront:true,quantumMm:quantum,rows:start,digest:'start'},args=[head,start,quantum,false];
    send({type:'init',init,persistent:true});
    send({type:'head',args});
    send({type:'build',seq:1,request:{...request,rows}});
    assert.ok((await reply()).result.nativeUpdate.head.size>=3);
    send({type:'init',init:{...init,head:undefined},persistent:true});
    send({type:'build',seq:1,request});
    assert.equal((await reply()).result.nativeUpdate.head,undefined);
    send({type:'head',args});
    send({type:'apply',seq:2,edit:{set:rows.filter(r=>r[2]),drop:[],quantumMm:quantum,digest:'cut'}});
    const {seq,result}=await reply();
    assert.equal(seq,2);
    assert.equal(result.nativeUpdate.reset,false);
    const fresh=new MaterialBandCore({...init,head},false,true,false,true).build({...request,rows,digest:'cut'});
    assert.deepEqual(result.nativeUpdate.head,fresh.nativeUpdate.head);
    // Beside the engine's wall: the openings alone, whole and then by an edit.
    send({type:'build',seq:3,request:{...request,headOnly:true}});
    assert.equal((await reply()).result.nativeUpdate.head.size,0);
    send({type:'apply',seq:4,edit:{set:rows.filter(r=>r[2]),drop:[],quantumMm:quantum,digest:'cut'}});
    const alone=await reply();
    assert.equal(alone.seq,4);
    assert.equal(alone.result.digest,'cut');
    assert.equal(alone.result.nativeUpdate.tiles.size,0);
    assert.deepEqual(alone.result.nativeUpdate.head,fresh.nativeUpdate.head);
  }finally{for(const c of channels)c.port1.close();globalThis.MessageChannel=Channel;if(previous===undefined)delete globalThis.self;else globalThis.self=previous;}
});

test('head cube scan visits precisely the mixed cubes inside the shell in lattice order', async()=>{
  const {headCubes}=await import('./nativeHeadBand.ts');
  const size=[4,5,6], [nx,ny,nz]=size;
  const offsets=[0,1,nz,nz+1,ny*nz,ny*nz+1,(ny+1)*nz,(ny+1)*nz+1];
  for(let k=0;k<256;k++){
    const volume=nx*ny*nz;
    const values=Float32Array.from({length:volume},(_,i)=>((k>>((i+i%3)%8))&1)?1:(i%2?-1:0));
    const pia=Float32Array.from({length:volume},(_,i)=>k%7===0?0:(k+i)%5-3);
    const expected=[];
    for(let x=0;x+1<nx;x++)for(let y=0;y+1<ny;y++)for(let z=0;z+1<nz;z++){
      const b=(x*ny+y)*nz+z;
      if(offsets.some(d=>values[b+d]<=0)&&offsets.some(d=>values[b+d]>0)&&offsets.some(d=>pia[b+d]>0))expected.push(b);
    }
    assert.deepEqual([...headCubes(size,values,pia)],expected);
  }
});

test('sparse and full head rebuilds agree on every buffer through edits and removal', ()=>{
  const builders=[true,false].map(sparse=>new NativeHeadCuts(base,source,regions,.5/127,true,sparse));
  const front=rows.map(([cell,label,words])=>{
    const x=Math.floor(cell/(12*14)),y=Math.floor(cell/14)%12;
    const bytes=Int8Array.from({length:64},(_,i)=>{
      const d=Math.hypot(x-6+(i>>4)/4-.375,y-6+(i>>2&3)/4-.375)-(label===5?1:1.6);
      return Math.max(-127,Math.min(127,Math.round(d*254)));
    });
    return [cell,label,words,null,Buffer.from(bytes).toString('base64')];
  });
  // Rebuild just the scalp, then change signed samples on and beside an
  // edge without moving the lattice. Move the lattice once, then undo it.
  const scalp=front.filter(([,label])=>label<=2);
  const changed=scalp.find(([cell])=>cell===id(7,7,11));
  const bytes=Buffer.from(changed[4],'base64');
  const edits=[{set:rows,drop:[]},{set:front,drop:[]},{set:scalp,drop:[]},{set:scalp,drop:[]}];
  for(const [i,value] of [[0,0],[1,90],[11,170],[7,2]]){
    bytes[i]=value;
    edits.push({set:[[...changed.slice(0,4),bytes.toString('base64')]],drop:[]});
  }
  const far=id(9,7,11);
  edits.push({set:[[far,1,null,null,Buffer.alloc(64,127).toString('base64')]],drop:[]},
    {set:[],drop:[far]},{set:[],drop:rows.map(r=>r[0])});
  for(const edit of edits){
    const [a,b]=builders.map(builder=>{builder.stage(edit);return builder.build();});
    assert.ok(a.size);
    assert.deepEqual(a,b);
  }
});

test('Inspect cut picks a native burr hole without a cortical wound and respects retained scalp', async()=>{
  const {inspectionSite}=await import('./cutInspection.ts');
  const {inspectCutMicroscope}=await import('./microscope.ts');
  const {affine,make}=await headSceneFixture(), scene=make();
  const view={nativeWorldV1:{},scene:{shape,affine,regions,sceneId:'test'},removed:[],moved:[]};
  const update=(revision,rows)=>scene.update({...view,stateId:String(revision),
    episodeDisplay:{episodeId:'test',revision,fieldRevisions:{materialBoundaryV1:revision}},
    materialBoundaryV1:{wordBits:32,shape,affine,subSamplesPerAxis:4,pialDistanceQuantumMm:quantum,
      schema:'resectionlab.material-boundary-view.v1',materialBoundary:'pia-clipped-v1',
      bandMm:2,bandDigest:String(revision),nativeBaselineRemoved:[],rows}});
  const inspect=()=>{
    const geometry=scene.inspectionGeometry(true);
    assert.ok(geometry?.walls.length,'an installed bone wall is inspectable');
    const site=inspectionSite(structuredClone(geometry),[6,6,10]);
    assert.ok(site && site.depthMm>3 && Math.abs(site.mouth[0]-6)<1 && Math.abs(site.mouth[1]-6)<1);
    return inspectCutMicroscope(site,{},[0,0,1]).floorVisible;
  };
  try {
    update(1,rows.filter(r=>r[1]<=2));
    assert.equal(scene.inspectionGeometry(true),null,'a scalp window alone is not a bone cut');
    update(2,rows.filter(r=>r[1]===3||r[1]===4));
    assert.equal(inspect(),0,'the uncut skin blocks the view');
    update(3,rows.filter(r=>r[1]!==5));
    assert.ok(inspect()>0,'the bore is visible through the exposed window');
    assert.ok(scene.inspectionGeometry()?.walls.length,'the hole remains inspectable after withdrawal');
    update(4,[]);
    assert.equal(scene.inspectionGeometry(true),null);
  } finally {scene.dispose();}
});

test('a deeper pass inside a cleared layer preserves its mesh but retains new distances for the next rim',()=>{
  const signed=(x,y,z,d)=>[id(x,y,z),labels[id(x,y,z)],[0,0],null,Buffer.alloc(64,d).toString('base64')];
  const edits=rows.filter(r=>r[1]<=2).map(([c,label])=>[c,label,[0,0],null,Buffer.alloc(64,-50).toString('base64')]);
  const target=signed(6,6,9,-120),near=signed(4,6,9,-100);
  const head=new NativeHeadCuts(base,source,regions,quantum,true,true);
  head.stage({set:edits,drop:[]});
  const first=head.build();
  assert.equal(first.size,1);
  head.stage({set:[target],drop:[]});
  assert.equal(head.build().size,0);
  // An equally deep update at a rim changes interpolation and the gradient.
  head.stage({set:[near],drop:[]});
  assert.equal(head.build().size,1);
  // Removing an adjacent row brings the rim up to the earlier deep edit.
  const drop=[id(6,5,9)],updated=new Map(edits.map(row=>[row[0],row]));
  for(const r of [target,near])updated.set(r[0],r);
  updated.delete(drop[0]);
  head.stage({set:[],drop});
  const fresh=new NativeHeadCuts(base,source,regions,quantum,true,false);
  fresh.stage({set:[...updated.values()],drop:[]});
  assert.deepEqual(head.build(),fresh.build());
});

test('a crossing on one table cannot invalidate cleared scalp above it',()=>{
  const signed=(x,y,z,d)=>[id(x,y,z),labels[id(x,y,z)],[0,0],null,Buffer.alloc(64,d).toString('base64')];
  const cleared=rows.filter(r=>r[1]<=2).map(([c,label])=>[c,label,[0,0],null,Buffer.alloc(64,-50).toString('base64')]);
  const edit=[signed(6,6,9,-95),signed(6,6,7,-90)];
  const builds=[false,true].map(sparse=>{
    const head=new NativeHeadCuts(base,source,regions,quantum,true,sparse);
    head.stage({set:[...cleared,signed(6,6,7,-40)],drop:[]});
    const held=head.build();
    head.stage({set:edit,drop:[]});
    const delta=head.build();
    for(const [id,value] of delta)held.set(id,value);
    return {held,delta};
  });
  assert.equal(builds[0].delta.size,2);
  assert.equal(builds[1].delta.size,1);
  assert.deepEqual(builds[0].held,builds[1].held);
});
