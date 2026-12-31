import test from 'node:test';
import assert from 'node:assert/strict';
import {changesAt,evidenceAt,flipAt,groupAt,nearestSite,rankingText,sameReachStart,stopAt,variantName} from '../src/sandbox-reach.ts';
import {handleRay,openingView,pickDot,projectOutline} from '../src/viewer/reachProjection.ts';

const example=()=>({
  start:{episodeId:'episode-5',caseHash:'case-3'},headline:'No reversal in the tested vessel outlines.',
  targets:{ras:[[0,0,0],[2,0,1],[0,2,1],[0,0,2],[-3,-3,1]],spacingMm:3,corridor:[0,0,-1]},
  structures:[{name:'Vein',provenance:'estimated'},{name:'Scalp skin',posed:true,provenance:'estimated'}],
  variants:[{structures:[],mm:0},{structures:[1],mm:1},{structures:[1],mm:-1}],
  directions:[
    {limits:[[0,0,1,-2,null],[1,1,1,-2,null],[0,0,0,-2,null]],classification:'SSSB?',firstFlip:[1,1,2,0,0],shortMm:[null,null,5.526,2,null]},
    {limits:[[0,-2,0,-2,null],[0,-2,0,-2,null],[0,-2,0,-2,null]],classification:'RBRB?',firstFlip:[0,0,0,0,0],shortMm:[null,2,null,2,null]},
  ],comparison:{reverses:false,reversalVariants:[]},
});

test('nominal key distinguishes each exclusive direction, sensitive sites and unknown evidence',()=>{
  const m=example();
  assert.deepEqual(m.targets.ras.map((_,i)=>groupAt(m,i)),['both','current','saved','neither','unknown']);
  assert.deepEqual(m.targets.ras.map((_,i)=>changesAt(m,i)),[true,true,true,false,false]);
  assert.equal(groupAt(m,0,1),'saved');
  assert.equal(groupAt(m,2,2),'both');
  assert.equal(stopAt(m,0,4),'Vessel evidence UNKNOWN');
  assert.match(stopAt(m,0,2),/Vein · estimated · tip · 5.53 mm short/);
  assert.match(stopAt(m,1,1),/Folded scalp · assumed pose · shaft · 2.00 mm short/);
  assert.equal(flipAt(m,0,1),'Vein +1 mm → Vein · estimated · tip');
  assert.equal(flipAt(m,0,2),'Vein −1 mm → Reaches the point');
  assert.equal(flipAt(m,1,4),'Sensitivity UNKNOWN');
});

test('reversal leads the result, and case or episode changes invalidate directions',()=>{
  const m=example();
  assert.equal(rankingText(m),m.headline);
  m.comparison={reverses:true,reversalVariants:[1]};
  assert.equal(rankingText(m),'The order reverses with Vein +1 mm.');
  m.variants[1].structures=[1,2];
  assert.equal(variantName(m,1),'All estimates +1 mm');
  assert.equal(sameReachStart(m,'episode-5','case-3'),true);
  assert.equal(sameReachStart(m,'episode-4','case-3'),false);
  assert.equal(sameReachStart(m,'episode-5','case-1'),false);
  assert.equal(nearestSite(m,[.1,.1,1.9]),3);
});

test('the inspection distinguishes eroded estimates, absent support and assumed flap positions',()=>{
  const map={...example(),offsetsMm:[-2,-1,0,1,2]};
  assert.equal(evidenceAt(map,{...map.structures[0],cellsByOffset:[0,4,18,27,40]}),'Vein · estimated · erased at −2 mm');
  assert.equal(evidenceAt(map,{...map.structures[0],support:'UNKNOWN'}),'Vein · estimated · retained support UNKNOWN');
  assert.equal(evidenceAt(map,map.structures[1]),'Scalp skin · folded scalp · estimated · assumed pose');
  assert.equal(evidenceAt(map,{...map.structures[1],name:'Diploe'}),'Diploe · bone flap · estimated · assumed pose');
});

test('RAS projection is physical, nearer places occlude deeper ones until cut or rotated',()=>{
  const m=example();
  const view=projectOutline(m,openingView,430,355);
  const [a,b,c]=view.sites;
  assert.ok(Math.abs((b.x-a.x)/view.perMm-2)<1e-8);
  assert.ok(Math.abs((a.y-c.y)/view.perMm-2)<1e-8);
  assert.equal(pickDot(view.ordered,a.x,a.y),3);
  assert.equal(pickDot(view.ordered,1,1),undefined);
  assert.equal(pickDot(projectOutline(m,{...openingView,cut:.6},430,355).ordered,a.x,a.y),0);
  const side=projectOutline(m,{...openingView,yaw:Math.PI/2},430,355);
  assert.ok(Math.abs(side.sites[3].x-side.sites[0].x)>1.99*view.perMm);
  assert.equal(pickDot(side.ordered,side.sites[0].x,side.sites[0].y),0);
  assert.deepEqual(m.targets.ras[0],[0,0,0]);
});

test('handle projections preserve the slope even at a window edge and do not invent an end-on tilt',()=>{
  const p={x:50,y:100,radius:4};
  const ray=handleRay(p,{x:.8,y:.6,z:0},400,360);
  assert.deepEqual(ray,{kind:'line',x:14,y:73});
  assert.deepEqual(handleRay(p,{x:0,y:0,z:-1},400,360),{kind:'axial',toward:false});
  assert.deepEqual(handleRay({...p,x:17},{x:.8,y:.6,z:0},400,360),{kind:'short'});
});
