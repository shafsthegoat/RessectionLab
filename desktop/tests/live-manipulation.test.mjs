import assert from 'node:assert/strict';
import test from 'node:test';
import {Quaternion, Vector3} from 'three';
import {acrossShaft, bindSteeringInterrupts, completedDragIsCurrent, defaultPivot, heldDirections, heldVelocity, leash, microscopeBasis, millimetresPerPixel, planarEndpointIsCurrent, steerGap, steerIntent, steerLimits, steerTarget, throughPivot} from '../src/live-manipulation.ts';
import {checkedLiveEndpoint, liveState, LIVE_LOOP_SCHEMA, needsLiveEndpointInspection} from '../src/surgical-live-loop.ts';

// A microscope looking down -S at a focus 160 mm below it, image up = +A, image right = +R.
const camera = {position: [0, 0, 160], target: [0, 0, 0], up: [0, 1, 0]};
const down = new Quaternion().setFromAxisAngle(new Vector3(1, 0, 0), Math.PI).toArray(); // tool +Z points to -S
const pose = (p, q = down) => ({position: p, quaternion: q});
const close = (a, b, eps = 1e-9) => a.every((v, i) => Math.abs(v - b[i]) < eps);

test('the microscope basis and the drag gain follow the image', () => {
  const basis = microscopeBasis(camera);
  assert(close(basis.right.toArray(), [1, 0, 0]) && close(basis.up.toArray(), [0, 1, 0]) && close(basis.forward.toArray(), [0, 0, -1]));
  // A 26 mm field over 520 px at the focus: 0.05 mm per pixel; a tip 16 mm nearer the scope sees a 10 % smaller field.
  const fov = Math.atan(26 / 320) * 360 / Math.PI;
  assert(Math.abs(millimetresPerPixel(basis, [0, 0, 0], fov, 520) - .05) < 1e-12);
  assert(Math.abs(millimetresPerPixel(basis, [0, 0, 16], fov, 520) - .045) < 1e-12);
  assert.equal(millimetresPerPixel(basis, [0, 0, 161], fov, 520), 0);
  assert.equal(microscopeBasis({...camera, target: camera.position}), null);
  assert.equal(microscopeBasis(null), null);
});

test('a drag moves the tip in the image plane, held within the leash of the engine pose', () => {
  const basis = microscopeBasis(camera), accepted = pose([0, 0, 0]);
  // 10 px right and 10 px up at 0.05 mm/px: +0.5 R, +0.5 A, orientation unchanged.
  const moved = steerTarget(accepted, accepted, {dragPx: [10, -10]}, basis, .05, null);
  assert(close(moved.position, [.5, .5, 0]) && close(moved.quaternion, down));
  // A long drag cannot run ahead of the physics: the request stays within leashMm of the accepted pose.
  const far = steerTarget(accepted, accepted, {dragPx: [400, 0]}, basis, .05, null);
  assert(Math.abs(far.position[0] - steerLimits.leashMm) < 1e-9);
  // Reversing the drag reverses the request at once (no backlog of requested motion).
  const back = steerTarget(far, accepted, {dragPx: [-40, 0]}, basis, .05, null);
  assert(back.position[0] < far.position[0]);
});

test('W/S advance along the tool axis, tilt turns about the tip, roll only without a pivot', () => {
  const basis = microscopeBasis(camera), accepted = pose([0, 0, 0]);
  const advanced = steerTarget(accepted, accepted, {axial: 1, seconds: .1}, basis, .05, null);
  assert(close(advanced.position, [0, 0, -.5], 1e-9));
  const tilted = steerTarget(accepted, accepted, {dragPx: [8, 0], tilt: true}, basis, .05, null);
  assert(close(tilted.position, [0, 0, 0]) && Math.abs(steerGap(tilted, accepted).deg - 2) < 1e-6);
  const rolled = steerTarget(accepted, accepted, {roll: 1, seconds: .1}, basis, .05, null);
  assert(Math.abs(steerGap(rolled, accepted).deg - 3) < 1e-6 && close(rolled.position, [0, 0, 0]));
  const pivot = defaultPivot(accepted, 15);
  assert(close(pivot, [0, 0, 15]));
  const pinned = steerTarget(accepted, accepted, {roll: 1, seconds: .1}, basis, .05, pivot);
  assert(steerGap(pinned, accepted).deg < 1e-6);
});

test('with a pivot the requested shaft passes through the entry point', () => {
  const basis = microscopeBasis(camera), accepted = pose([0, 0, 0]), pivot = [0, 0, 15];
  const moved = steerTarget(accepted, accepted, {dragPx: [20, 0]}, basis, .05, pivot);
  const tip = new Vector3(...moved.position), axis = new Vector3(0, 0, 1).applyQuaternion(new Quaternion(...moved.quaternion));
  const offset = new Vector3(...pivot).sub(tip);
  assert(offset.clone().sub(axis.clone().multiplyScalar(offset.dot(axis))).length() < 1e-9 && offset.dot(axis) < 0);
  assert(close(throughPivot(new Vector3(0, 0, 0), new Vector3(0, 0, 15), new Quaternion(...down)).toArray(), down, 1e-12));
});

test('a steer intent carries the request, the act switch and the declared caps', () => {
  const intent = steerIntent('right', pose([1, 2, 3]), [0, 0, 15], true, {amplitude: 1});
  assert.deepEqual(intent, {kind: 'steer', slot: 'right', parameters: {amplitude: 1}, speedMmPerSecond: 5, angularDegPerSecond: 30,
    target: {position: [1, 2, 3], quaternion: down}, apply: true, pivot: [0, 0, 15]});
  assert.equal('pivot' in steerIntent('left', pose([0, 0, 0]), null, false, {}), false);
  assert.deepEqual(steerIntent('right', null, [0, 0, 15], true, {amplitude: 1}, 2),
    {kind: 'steer', slot: 'right', parameters: {amplitude: 1}, speedMmPerSecond: 5, angularDegPerSecond: 30,
      holdPosition: true, apply: true, gesture: 2});
  assert.deepEqual(heldDirections(new Set(['ArrowRight', 'KeyW', 'Space'])), {planar: [1, 0], axial: 1, roll: 0, act: true});
  const held = leash(pose([0, 0, 0], new Quaternion().setFromAxisAngle(new Vector3(0, 1, 0), 1).toArray()), pose([0, 0, 0], [0, 0, 0, 1]));
  assert(Math.abs(steerGap(held, pose([0, 0, 0], [0, 0, 0, 1])).deg - steerLimits.leashDeg) < 1e-6);
});

test('a completed drag cannot outlive its hand, source, camera or deadline', () => {
  const context = JSON.stringify(['case', 'episode', 'scene', 'right']);
  const drag = {context, delta: [-12, 0], tilt: false, projection: 'same camera', expiresAt: 1000};
  assert(completedDragIsCurrent(drag, context, 'same camera', 999));
  for (const other of [['case', 'episode', 'scene', 'left'], ['case', 'sibling', 'scene', 'right'],
    ['another case', 'episode', 'scene', 'right'], ['case', 'episode', 'different scene', 'right']]) {
    assert(!completedDragIsCurrent(drag, JSON.stringify(other), 'same camera', 999));
  }
  assert(!completedDragIsCurrent(drag, context, 'different camera', 999));
  assert(!completedDragIsCurrent(drag, context, undefined, 999));
  assert(!completedDragIsCurrent(drag, context, 'same camera', 1001));
});

test('a quick unpressed mouse sample must belong to the original accepted state and release burst', () => {
  const context = JSON.stringify(['case', 'episode', 'scene', 'right']);
  const press = {stamp: 100, expiresAt: 220, context, stateId: 'down-state', projection: 'same camera'};
  const event = {timeStamp: 100.3, isTrusted: true, pointerType: 'mouse', isPrimary: true, buttons: 0,
    shiftKey: false, ctrlKey: false, metaKey: false, altKey: false};
  const active = {now: 115.9, context, stateId: press.stateId, projection: press.projection};
  assert(planarEndpointIsCurrent(press, event, active));
  assert(planarEndpointIsCurrent(press, {...event, timeStamp: 120}, {...active, now: 220}));
  for (const update of [{timeStamp: 99.9}, {timeStamp: 120.1}, {buttons: 1}, {isPrimary: false},
    {isTrusted: false}, {pointerType: 'touch'}, {shiftKey: true}, {ctrlKey: true}, {metaKey: true}, {altKey: true}]) {
    assert(!planarEndpointIsCurrent(press, {...event, ...update}, active));
  }
  for (const update of [{now: 220.1}, {stateId: 'new-state'}, {stateId: undefined}, {projection: 'new camera'},
    {context: JSON.stringify(['case', 'episode', 'scene', 'left'])}, {context: JSON.stringify(['case', 'other-episode', 'scene', 'right'])}]) {
    assert(!planarEndpointIsCurrent(press, event, {...active, ...update}));
  }
});

test('a full inspection only recovers the committed endpoint of its original practice episode', () => {
  const origin = {caseHash:'case',branchId:'episode',position:6,practiceEpisode:{episodeId:'episode',parent:{checkpointSeal:'source'}},
    practiceMetrics:{originalTargetVolumeMm3:30},view:{stateId:'first',scene:{sceneId:'scene'}}};
  const endpoint = {...origin,position:8,branches:[{id:'episode',steps:8}],view:{...origin.view,stateId:'final'}};
  assert.equal(checkedLiveEndpoint(origin, endpoint, 'final'), endpoint);
  assert.equal(checkedLiveEndpoint(origin, endpoint), endpoint);
  assert.throws(() => checkedLiveEndpoint(origin, endpoint, 'unseen-final'), /LIVE_ENDPOINT_UNAVAILABLE/);
  for (const reply of [{...endpoint,position:7},{...endpoint,readOnly:true},{...endpoint,caseHash:'other-case'},
    {...endpoint,practiceEpisode:{...endpoint.practiceEpisode,parent:{checkpointSeal:'other-source'}}},
    {...endpoint,view:{...endpoint.view,scene:{sceneId:'other-scene'}}}])
    assert.throws(() => checkedLiveEndpoint(origin, reply, 'final'));
});

test('a lost final refusal requires inspection even though its state ID stayed the same', () => {
  const summary = {stateId:'same',quanta:[{quantum:0,status:'accepted'},{quantum:1,status:'rejected'}]};
  assert(needsLiveEndpointInspection('same', 0, summary));
  assert(!needsLiveEndpointInspection('same', 1, summary));
  assert(needsLiveEndpointInspection('older', 1, summary));
  assert(!needsLiveEndpointInspection('same', undefined, {...summary,quanta:[]}));
});

test('a new live packet cannot replace an earlier request that has no GPU fence', () => {
  const latest = {schema:LIVE_LOOP_SCHEMA,loopId:'run',stateId:'final',quantum:4,inputSeq:3,reply:{view:{stateId:'final'}}};
  const event = {id:'run',event:'live',live:latest};
  assert.equal(liveState(event,'run'), latest);
  assert.equal(liveState(event,'different-run',0), null);
  assert.throws(() => liveState(event,'run',0), /quantum 0 still awaits a GPU fence/);
  const summary = {stateId:'final',quanta:[{quantum:4}],display:{status:'timeout',pending:{quantum:4,stateId:'final'}}};
  assert(needsLiveEndpointInspection('final',undefined,summary), 'decoding the endpoint does not certify its display');
  assert(!needsLiveEndpointInspection('final',4,summary), 'an actual GUI fence can precede a delayed mailbox acknowledgement');
});

// Interruptions that end a held steering input without the operator releasing it (Sandbox and Rehearse share them).
function interruptRig({pointer=null}={}){
  const surfaceA=new EventTarget(),surfaceB=new EventTarget(),win=new EventTarget(),doc=Object.assign(new EventTarget(),{hidden:false});
  const control=new AbortController(),stops=[],forgot=[];let active=pointer;
  bindSteeringInterrupts({surfaces:[surfaceA,surfaceB],window:win,document:doc,signal:control.signal,stop:()=>stops.push(1),
    activePointer:()=>active,pointerEnded:id=>forgot.push(id)});
  return {surfaceA,surfaceB,win,doc,control,stops,forgot,setPointer:id=>{active=id;}};
}
const pointerEvent=(type,pointerId)=>Object.assign(new Event(type),{pointerId});
const focusOut=relatedTarget=>Object.assign(new Event('focusout'),{relatedTarget});

test('window blur and a hidden document stop steering; a visible one does not',()=>{
  const rig=interruptRig();
  rig.win.dispatchEvent(new Event('blur'));
  assert.equal(rig.stops.length,1,'window blur');
  rig.doc.dispatchEvent(new Event('visibilitychange'));
  assert.equal(rig.stops.length,1,'a visible document is not an interruption');
  rig.doc.hidden=true;
  rig.doc.dispatchEvent(new Event('visibilitychange'));
  assert.equal(rig.stops.length,2,'hidden');
});

test('focus leaving the operative surfaces stops steering; moving between them does not',()=>{
  const rig=interruptRig();
  rig.surfaceA.dispatchEvent(focusOut(rig.surfaceB));
  assert.equal(rig.stops.length,0,'focus moved to the other steering surface');
  rig.surfaceA.dispatchEvent(focusOut(new EventTarget()));
  assert.equal(rig.stops.length,1,'focus moved to another control');
  rig.surfaceB.dispatchEvent(focusOut(null));
  assert.equal(rig.stops.length,2,'focus left the window');
});

test('a cancelled or lost pointer stops the drag that owns it and forgets a pending endpoint of any pointer',()=>{
  const rig=interruptRig({pointer:7});
  rig.surfaceA.dispatchEvent(pointerEvent('pointercancel',3));
  assert.equal(rig.stops.length,0,'another pointer');
  assert.deepEqual(rig.forgot,[3]);
  rig.surfaceA.dispatchEvent(pointerEvent('pointercancel',7));
  assert.equal(rig.stops.length,1,'pointercancel');
  rig.surfaceB.dispatchEvent(pointerEvent('lostpointercapture',7));
  assert.equal(rig.stops.length,2,'lostpointercapture');
  rig.setPointer(null);
  rig.surfaceB.dispatchEvent(pointerEvent('lostpointercapture',7));
  assert.equal(rig.stops.length,2,'no drag, nothing to stop');
});

test('disarming the surfaces (aborting the signal) removes every interruption listener',()=>{
  const rig=interruptRig({pointer:1});
  rig.control.abort();
  rig.win.dispatchEvent(new Event('blur'));
  rig.doc.hidden=true;rig.doc.dispatchEvent(new Event('visibilitychange'));
  rig.surfaceA.dispatchEvent(focusOut(null));
  rig.surfaceA.dispatchEvent(pointerEvent('pointercancel',1));
  assert.equal(rig.stops.length,0);
});

test('held native translation is independent of tip drift and respects the speed cap', () => {
  const velocity = (p, ...keys) => heldVelocity(pose(p), microscopeBasis(camera), heldDirections(new Set(keys)));
  const first = velocity([0, 0, 0], 'KeyW');
  assert(close(first, [0, 0, -5]));
  assert.deepEqual(first, velocity([0, 0, -3], 'KeyW'));
  const diagonal = velocity([0, 0, -3], 'KeyW', 'ArrowRight');
  assert(diagonal[0] > 0 && diagonal[2] < 0 && Math.abs(Math.hypot(...diagonal) - 5) < 1e-9);
});

test('a drawn blade moves across its shaft and looks the same in the image', () => {
  const basis = microscopeBasis(camera);
  const pose = {position: [0, 0, 0], quaternion: new Quaternion().setFromAxisAngle(new Vector3(1, 0, 0), Math.PI - .5).toArray()};
  const shaft = new Vector3(0, 0, 1).applyQuaternion(new Quaternion(...pose.quaternion));
  const moved = acrossShaft(basis.up.clone(), pose, basis);
  assert.ok(Math.abs(moved.dot(shaft)) < 1e-9);
  assert.ok(Math.abs(moved.dot(basis.up) - 1) < 1e-9 && Math.abs(moved.dot(basis.right)) < 1e-9);
  const held = heldVelocity(pose, basis, {planar: [0, 1], axial: 0, roll: 0, act: false}, true);
  assert.ok(Math.abs(new Vector3(...held).length() - steerLimits.speedMmPerSecond) < 1e-9 && Math.abs(new Vector3(...held).dot(shaft)) < 1e-9);
  // A shaft seen from the side has no such motion of the same look: it keeps the image motion.
  const side = {...pose, quaternion: new Quaternion().setFromAxisAngle(new Vector3(1, 0, 0), Math.PI / 2).toArray()};
  assert.ok(acrossShaft(basis.up.clone(), side, basis).distanceTo(basis.up) < 1e-9);
  const drag = steerTarget({...pose, quaternion: [0, 0, 0, 1]}, pose, {dragPx: [0, -10], stroke: true}, basis, .1, null);
  assert.ok(Math.abs(new Vector3(...drag.position).dot(shaft)) < 1e-9);
  assert.ok(new Quaternion(...drag.quaternion).angleTo(new Quaternion(...pose.quaternion)) < 1e-6);
});
