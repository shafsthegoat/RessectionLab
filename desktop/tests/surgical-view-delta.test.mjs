import test from 'node:test';
import assert from 'node:assert/strict';
import {SurgicalViewDeltaStore,surgicalViewChange,VIEW_DELTA_SCHEMA} from '../src/surgical-view-delta.ts';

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
