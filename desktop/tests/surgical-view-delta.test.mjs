import test from 'node:test';
import assert from 'node:assert/strict';
import {SurgicalViewDeltaStore,surgicalViewChange,VIEW_DELTA_SCHEMA} from '../src/surgical-view-delta.ts';
import {practiceStatus} from '../src/operative-scenarios.ts';

const full=()=>({caseHash:'case',branchId:'ep',viewToken:'vd1:a:1',practiceMetrics:{m:1},planningAdmission:{available:true},
  timeline:[{n:1},{n:2,full:true}],view:{stateId:'s1',scene:{sceneId:'x'},removed:[1,2],fluid:{a:1},observations:[{o:1},{o:2}],
    history:[{n:1},{n:2,full:true}],cusaProgressV1:{cells:[1]}}});
const delta=(extra={})=>({caseHash:'case',branchId:'ep',viewToken:'vd1:a:2',outcome:{status:'accepted'},timeline:[{n:2},{n:3,full:true}],
  view:{stateId:'s2',fluid:{a:2},observations:[{o:3}],history:[{n:2},{n:3,full:true}]},
  viewDelta:{schema:VIEW_DELTA_SCHEMA,base:'vd1:a:1',changed:['stateId','fluid','observations','history'],removed:['cusaProgressV1'],
    ledgers:{observations:{from:2},history:{from:1}},carried:['planningAdmission','practiceMetrics'],timeline:{from:1}},...extra});

test('a step names the held reply and a delta rebuilds the complete response from it',()=>{
  const store=new SurgicalViewDeltaStore();
  assert.equal(store.base('practice','case'),'');assert.equal(store.base('preview','case'),undefined);
  const first=full();assert.equal(store.accept(first,'','case'),first);
  assert.equal(store.base('step','case'),'vd1:a:1');assert.equal(store.base('step','other'),'');
  const merged=store.accept(delta(),'vd1:a:1','case');
  assert.deepEqual(merged.view,{stateId:'s2',scene:{sceneId:'x'},removed:[1,2],fluid:{a:2},observations:[{o:1},{o:2},{o:3}],
    history:[{n:1},{n:2},{n:3,full:true}]});
  assert.deepEqual(merged.timeline,[{n:1},{n:2},{n:3,full:true}]);
  assert.equal(merged.practiceMetrics,first.practiceMetrics);assert.equal(merged.planningAdmission,first.planningAdmission);
  assert.equal('viewDelta' in merged,false);assert.equal(merged.viewToken,'vd1:a:2');
  // Unchanged fields are the base's own objects; the change names every other field.
  assert.equal(merged.view.scene,first.view.scene);assert.equal(merged.view.removed,first.view.removed);
  assert.deepEqual(surgicalViewChange(merged.view),{base:first.view,changed:['stateId','fluid','observations','history','cusaProgressV1']});
  assert.equal(surgicalViewChange(first.view),null);
  assert.deepEqual(merged.view.changedFields,['stateId','fluid','observations','history','cusaProgressV1']);
  assert.equal(Object.keys(merged.view).includes('changedFields'),false);assert.equal(first.view.changedFields,undefined);
  assert.equal(store.base('step','case'),'vd1:a:2');
});

test('a delta that is not of the held reply is refused, never merged onto another view',()=>{
  for(const [sent,reply] of [['vd1:a:9',delta({viewDelta:{...delta().viewDelta,base:'vd1:a:9'}})],['vd1:a:1',delta({caseHash:'other'})],
    ['vd1:a:1',delta({viewDelta:{...delta().viewDelta,ledgers:{observations:{from:5},history:{from:1}}}})],
    ['vd1:a:1',delta({viewDelta:{...delta().viewDelta,changed:['stateId','missing']}})]]){
    const store=new SurgicalViewDeltaStore();store.accept(full(),'','case');
    assert.throws(()=>store.accept(reply,sent,'case'),/LIVE_VIEW_DELTA_INVALID/);
  }
  const store=new SurgicalViewDeltaStore();
  assert.throws(()=>store.accept(delta(),'vd1:a:1','case'),/LIVE_VIEW_DELTA_INVALID/);
  // A full reply (a refused base, a reconnect) simply replaces the held one; no token clears it.
  store.accept(full(),'','case');const plain={...full(),viewToken:'vd1:b:1'};
  assert.equal(store.accept(plain,'vd1:a:1','case'),plain);assert.equal(store.base('step','case'),'vd1:b:1');
  store.accept({...full(),viewToken:undefined},'','case');assert.equal(store.base('step','case'),'');
});

test('merged native outcomes carry inactivity proximity only for the current selected hand',()=>{
  const store=new SurgicalViewDeltaStore();
  const first=full();
  first.view.cusaPassiveContactModel={revision:1};
  first.view.metrics={elapsedSeconds:0};
  first.view.slots={right:{instrument:'cusa'}};
  store.accept(first,'','case');
  const passiveContact={slot:'right',parts:['shaft'],cusaEffectProximity:true};
  const merged=store.accept(delta({outcome:{status:'accepted',stateId:'s2',passiveContact}}),'vd1:a:1','case');
  assert.deepEqual(merged.view.cusaPassiveContactModel,{revision:1});
  assert.deepEqual(merged.outcome.passiveContact,passiveContact);
  assert.deepEqual(practiceStatus(merged.view,undefined,false,merged.outcome,'right').urgent,{
    tone:'contact',text:'Shaft contacted tissue',detail:'Inactive CUSA effect range near tissue',cusaEffectProximity:true});
  assert.equal(practiceStatus(merged.view,undefined,false,merged.outcome,'left').urgent,null);
  assert.equal(practiceStatus(first.view,undefined,false,merged.outcome,'right').urgent,null);
});

test('a patched field is rebuilt on copies of the edited containers only; the base stays as it was',()=>{
  const store=new SurgicalViewDeltaStore();
  const first={...full(),view:{...full().view,cusaV4:{removalFieldV1:{cells:{'5':[1,2],'9':[3]},emptied:[]},other:{x:[1,2]}},
    vesselLumenV1:{segments:[{id:'a',flow:1},{id:'b',flow:2}],source:{k:1}}}};
  const frozen=JSON.stringify(first.view);
  store.accept(first,'','case');
  const reply=delta({view:{stateId:'s2',observations:[],history:[{n:2},{n:3,full:true}]},
    viewDelta:{...delta().viewDelta,changed:['stateId','cusaV4','vesselLumenV1','observations','history'],removed:[],
      patches:{cusaV4:[[['removalFieldV1','cells','5'],[1]],[['removalFieldV1','cells','9']],[['removalFieldV1','emptied'],[9]]],
               vesselLumenV1:[[['segments',1,'flow'],3]]},removalFieldV1Changed:[5,9]}});
  const merged=store.accept(reply,'vd1:a:1','case');
  assert.deepEqual(merged.view.cusaV4,{removalFieldV1:{cells:{'5':[1]},emptied:[9]},other:{x:[1,2]}});
  assert.deepEqual(merged.view.vesselLumenV1.segments,[{id:'a',flow:1},{id:'b',flow:3}]);
  assert.equal(JSON.stringify(first.view),frozen);
  // Untouched sub-objects are the base's own; edited paths are new objects.
  assert.equal(merged.view.cusaV4.other,first.view.cusaV4.other);assert.equal(merged.view.vesselLumenV1.source,first.view.vesselLumenV1.source);
  assert.equal(merged.view.vesselLumenV1.segments[0],first.view.vesselLumenV1.segments[0]);
  assert.notEqual(merged.view.cusaV4,first.view.cusaV4);
  assert.deepEqual(merged.view.removalFieldV1Changed,[5,9]);assert.deepEqual(merged.view.cusaV4.removalFieldV1Changed,[5,9]);
  assert.equal(Object.keys(merged.view.cusaV4).includes('removalFieldV1Changed'),false);
  for(const bad of [{cusaV4:[[['nope','deeper'],1]]},{cusaV4:'x'},{stateId:[[['a'],1]]}]){
    const again=new SurgicalViewDeltaStore();again.accept(first,'','case');
    assert.throws(()=>again.accept({...reply,viewDelta:{...reply.viewDelta,patches:bad}},'vd1:a:1','case'),/LIVE_VIEW_DELTA_INVALID/);
  }
});

test('a patch with many ops into one container copies it once and stays exact (fluid law 2 cell patches)',async()=>{
  const {applyViewPatch}=await import('../src/surgical-view-delta.ts');
  const fluid={};for(let i=0;i<6000;i++)fluid[String(100000+3*i)]=i/6000;
  const base={fluid,metrics:{a:{b:1}},keep:{z:[1]}};
  const frozen=JSON.stringify(base);
  const ops=[];for(let i=0;i<3000;i+=2)ops.push([['fluid',String(100000+3*i)],.5]);
  ops.push([['fluid','100003']],[['metrics','a','b'],2],[['metrics','a','c'],3],[['metrics','a']],[['metrics','a'],{d:4}],[['metrics','a','e'],5]);
  const t=performance.now();const out=applyViewPatch(base,ops,'fluid');const ms=performance.now()-t;
  const expect=structuredClone(base);for(let i=0;i<3000;i+=2)expect.fluid[String(100000+3*i)]=.5;
  delete expect.fluid['100003'];
  assert.deepEqual(out.fluid,expect.fluid);
  assert.deepEqual(out.metrics,{a:{d:4,e:5}});
  assert.equal(out.keep,base.keep);assert.equal(JSON.stringify(base),frozen);
  assert.ok(ms<200,`patch took ${ms} ms`);
});

test('registered pial position edits rebuild the exact stream without changing the base',()=>{
  const field='sourcePialBoundaryV1';
  const source={schema:'resectionlab.source-pial-boundary.v1',positionsSha256:'positions',trianglesSha256:'triangles',
    ownersSha256:'owners',positionsByVertexLE:'A'.repeat(24)};
  const from=full();from.view[field]=source;
  const merge=ranges=>{
    const store=new SurgicalViewDeltaStore();store.accept(from,'','case');
    const message={caseHash:'case',viewToken:'vd1:a:2',view:{stateId:'s2'},
      viewDelta:{schema:VIEW_DELTA_SCHEMA,base:from.viewToken,changed:['stateId',field],removed:[],ledgers:{},carried:[],pialPositionRanges:ranges}};
    return store.accept(message,from.viewToken,'case').view[field];
  };
  const rebuilt=merge({length:24,edits:[[4,'BBCC'],[20,'DD==']]});
  assert.deepEqual(rebuilt,{...source,positionsByVertexLE:'AAAABBCC'+'A'.repeat(12)+'DD=='});
  assert.equal(source.positionsByVertexLE,'A'.repeat(24));
  for(const ranges of [{length:16,edits:[[4,'BBCC']]},{length:24,edits:[[4,'AA=+']]},
    {length:24,edits:[[4,'BBCC'],[4,'DDDD']]},{length:24,edits:[[22,'AAAA']]},{length:24,edits:[[4,'AA==']]}]){
    assert.throws(()=>merge(ranges),/LIVE_VIEW_DELTA_INVALID/);
  }
});
