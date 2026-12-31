import assert from 'node:assert/strict';
import test from 'node:test';
import {Group,PerspectiveCamera,Vector3,Matrix4,Raycaster,GreaterDepth,LessEqualDepth} from 'three';
import {registerDesk} from '../hands-position.ts';
import {HandOverlay} from './handOverlay.ts';
import {deskMapping} from '../desk-mapping.mjs';

const calibrated=()=>({epochMs:Date.now(),scale:3,hands:[],pens:{},
  calibration:{step:'check',state:'passed',center:[119,92,.7]}});
const world=(board,x,y)=>board.localToWorld(new Vector3(x,y,0));
const close=(p,q)=>assert.ok(p.distanceTo(q)<1e-9,JSON.stringify([p.toArray(),q.toArray()]));

test('Hands alone shows a translucent, non-pickable desk at focus before a take, at the calibrated scale',()=>{
  const overlay=new HandOverlay(),board=overlay.board.group;
  const camera=new PerspectiveCamera(45,1,.1,1500),focus=new Vector3(3,-7,0);
  camera.position.copy(focus);camera.position.z=400;
  overlay.enabled=true;
  for(const [width,height] of [[1440,900],[1050,720]]){
    camera.aspect=width/height;camera.updateProjectionMatrix();
    for(const scale of [1,3,5]){
      overlay.frame={...calibrated(),scale};
      overlay.draw(camera,focus,new Map(),true);
      assert.ok(board.visible);
      assert.equal(overlay.bothHandsEpochMs,null);
      close(world(board,0,0),focus.clone().add(new Vector3(0,0,-.7/scale)));
      const a=world(board,-.5,-.5),b=world(board,.5,.5);
      close(b.clone().sub(a),new Vector3(200/scale,150/scale,0));
      const span=b.project(camera).sub(a.project(camera));
      assert.ok(Math.abs(span.x*width/(span.y*height)-4/3)<1e-10);
    }
  }
  const faces=board.children.filter(c=>c.isMesh&&c.visible);
  assert.deepEqual(faces.map(f=>f.material.depthFunc),[LessEqualDepth,GreaterDepth]);
  assert(faces[0].material.opacity>faces[1].material.opacity);
  const disposed=new Set();
  for(const part of board.children){
    const m=part.material;
    assert(m.transparent && m.opacity>0 && m.opacity<1 && !m.depthWrite);
    assert(part.renderOrder<overlay.hands.left.bones.renderOrder);
    for(const obj of [m,part.geometry])obj.addEventListener('dispose',()=>disposed.add(obj));
  }
  const ray=new Raycaster(camera.position,new Vector3(0,0,-1));
  assert.deepEqual(ray.intersectObject(board),[]);
  overlay.dispose();
  for(const part of board.children)assert(disposed.has(part.geometry)&&disposed.has(part.material));
});

test('editing reveals the grid, pivot and far edge on a translated and tilted desk',()=>{
  const overlay=new HandOverlay(),{group:board,guides}=overlay.board;
  const camera=new PerspectiveCamera(),focus=new Vector3();
  camera.position.z=300;
  const frame=calibrated(),center=frame.calibration.center;
  const pen={position:[108,115,60],quaternion:[0,0,0,1],pen:'A'};
  frame.pens.right=pen;
  frame.hands=[{slot:'right',confidence:.95,landmarks:Array.from({length:21},(_,i)=>[108+i,115,60])}];
  const area=registerDesk(frame,undefined,{camera:{position:[0,0,300],target:[0,0,0],up:[0,1,0]}},()=>null);
  overlay.frame=frame;
  overlay.enabled=true;
  overlay.station={area,resting:{}};
  const draw=()=>overlay.draw(camera,focus,new Map(),true);
  draw();
  const behind=board.children.find(c=>c.material.depthFunc===GreaterDepth&&c.isMesh);
  const opacity=behind.material.opacity;
  assert(guides.every(g=>!g.visible));

  const view={position:[14,-30,0],target:[0,0,0],up:[0,0,1]};
  const anchor={...area.anchor,position:[10,-12,30]};
  const desk=deskMapping({position:center,quaternion:pen.quaternion,scale:frame.scale},anchor,view);
  overlay.station={area:{...area,anchor,view,desk},resting:{},editingPlane:true};
  draw();
  assert(guides.every(g=>g.visible&&!g.material.depthTest&&!g.material.depthWrite));
  assert(behind.material.opacity>opacity);
  assert.equal(guides[0].geometry.attributes.position.count,10);
  const mint=guides.find(g=>g.material.color.getHex()===0x7cdcbc);
  const marks=mint.geometry.attributes.position;
  const vertices=Array.from({length:marks.count},(_,i)=>new Vector3().fromBufferAttribute(marks,i));
  assert(vertices.some(p=>p.x===0&&p.y===.5));
  assert(vertices.some(p=>p.y<0&&p.y>-.05));
  for(const x of [-.5,0,.5])for(const y of [-.5,0,.5]){
    close(world(board,x,y),new Vector3(...desk.point([center[0]+200*x,center[1]+150*y,0])));
  }
  const {cursor,points}=overlay.hands.right;
  assert(cursor.visible);
  close(cursor.position,new Vector3(...desk.point(pen.position)));
  for(const [i,p] of points.entries())close(p,new Vector3(...desk.point(frame.hands[0].landmarks[i])));
  const ray=new Raycaster(camera.position,world(board,0,0).sub(camera.position).normalize());
  assert.deepEqual(ray.intersectObject(board),[]);
  overlay.station.editingPlane=false;
  draw();
  assert(guides.every(g=>!g.visible));
  assert.equal(behind.material.opacity,opacity);
  overlay.dispose();
});

test('pen motion, selection, stream resets and orbit never move the registered desk or either hand frame',()=>{
  const overlay=new HandOverlay(),board=overlay.board.group,focus=new Vector3();
  const camera=new PerspectiveCamera(),unit=[0,0,0,1];
  const pen={position:[108,115,60],quaternion:unit,pen:'A'};
  const view={position:[0,0,300],target:[0,0,0],up:[0,1,0]};
  const frame={...calibrated(),pens:{right:pen},hands:[{slot:'right',confidence:.95,
    landmarks:Array.from({length:21},(_,i)=>[108+i,115,60])}]};
  const area=registerDesk(frame,undefined,{camera:view},()=>({distance:204}));
  overlay.enabled=true;
  overlay.station={area,showTracking:true,mounts:{right:{carrier:'A'},left:{carrier:'B'}},resting:{}};
  overlay.frame=frame;
  const draw=slot=>overlay.draw(camera,focus,new Map(),true,undefined,slot);
  camera.position.z=300;
  draw('left');
  const corners=()=>{
    for(const x of [-.5,.5])for(const y of [-.5,.5])
      close(world(board,x,y),new Vector3(200*x/3,150*y/3,93-.7/3));
  };
  corners();
  const cursor=overlay.hands.right.cursor;
  assert(cursor.visible);
  close(cursor.position,new Vector3(...area.desk.point(pen.position)));
  close(overlay.hands.right.points[0],cursor.position);
  camera.position.set(12,78,122);focus.set(4,5,6);camera.lookAt(focus);
  const changed=deskMapping(pen,{position:[-37,2,5],quaternion:unit},view);
  overlay.registers.right={desk:changed};
  pen.position=[138,115,30];
  draw('right');corners();
  close(cursor.position,new Vector3(...area.desk.point(pen.position)));
  close(overlay.hands.right.points[0],new Vector3(...area.desk.point([108,115,60])));
  delete overlay.frame.pens.right;
  delete overlay.registers.right;
  draw('left');corners();
  assert(!cursor.visible);
  overlay.dispose();
});

test('board follows mode and registration events and disappears on loss or invalid calibration',()=>{
  const win=new EventTarget(),data={handsMode:'hide'};
  win.document={documentElement:{dataset:data}};
  const overlay=new HandOverlay(),camera=new PerspectiveCamera(),board=overlay.board.group;
  camera.position.z=100;
  let changes=0;
  overlay.bind(win,()=>changes++);
  const draw=(active=true)=>overlay.draw(camera,new Vector3(),new Map(),active);
  const push=detail=>win.dispatchEvent(new CustomEvent('sandbox-hands',{detail}));
  const pass=calibrated();
  for(const frame of [null,{...pass,epochMs:pass.epochMs-1201},{...pass,error:'lost'},
    ...[{state:'failed'},{state:'busy'},{step:'desk'},{center:undefined}].map(c=>
      ({...pass,calibration:{...pass.calibration,...c}}))]){
    push(frame);draw();assert(!board.visible);
  }
  push(calibrated());draw(false);assert(!board.visible);
  draw();assert(board.visible);
  const prev=changes;
  win.dispatchEvent(new CustomEvent('sandbox-hand-registration',{detail:{slot:'left',desk:{}}}));
  assert.equal(changes,prev+1);
  push(null);assert(!board.visible);assert.deepEqual(overlay.registers,{});
  data.handsMode='show';win.dispatchEvent(new Event('sandbox-hands-mode'));
  push(calibrated());draw();assert(board.visible);
  delete data.handsMode;win.dispatchEvent(new Event('sandbox-hands-mode'));
  assert(!board.visible);assert(!overlay.group.visible);
  push(calibrated());draw();assert(!board.visible);
  overlay.dispose();
});

test('two independent translucent hands share the frozen pen transform, expire and protect tips',()=>{
  const overlay=new HandOverlay(), tool=new Group(), camera=new PerspectiveCamera(60,1,.1,500);
  camera.position.z=100;
  const drawn=new Map([['right',{group:tool}]]), center=new Vector3();
  const neutral={position:[0,0,0],quaternion:[0,0,0,1]};
  const desk=deskMapping({...neutral,scale:3},neutral,{position:[0,0,100],target:[0,0,0],up:[0,1,0]});
  const target={...neutral,position:[1,0,0]};
  overlay.enabled=true;overlay.hideAtTip=false;
  overlay.registers.right={desk,target};
  overlay.frame={epochMs:Date.now(),scale:3,calibration:{center:[0,0,0]},
    hands:['left','right'].map((slot,i)=>({slot,confidence:.3+i*.6,
      landmarks:Array.from({length:21},(_,k)=>[3*k,0,0])}))};
  overlay.draw(camera,center,drawn,true);
  const {left,right}=overlay.hands;
  assert(overlay.group.visible);
  assert.equal(overlay.bothHandsEpochMs,overlay.frame.epochMs);
  assert(left.material.opacity<right.material.opacity);
  assert.equal(left.bones.count,20);assert.equal(right.joints.count,21);
  const matrix=new Matrix4();right.joints.getMatrixAt(10,matrix);
  assert.equal(matrix.elements[12],10);
  assert(!right.cursor.visible);
  target.position[0]=1.01;
  overlay.draw(camera,center,drawn,true);
  assert(right.cursor.visible);
  close(right.cursor.position,new Vector3(...target.position));
  overlay.hideAtTip=true;
  overlay.draw(camera,center,drawn,true);
  assert(right.joints.count<21 && left.bones.count<20);
  overlay.frame.epochMs-=200;overlay.draw(camera,center,drawn,true);
  assert(!overlay.group.visible);
  assert.equal(overlay.bothHandsEpochMs,null);
  overlay.dispose();
});

test('load rings follow reported forces on the actual tool even when the camera loses tracking',()=>{
  const overlay=new HandOverlay(), tool=new Group(), camera=new PerspectiveCamera(60,1,.1,500);
  const ring=overlay.hands.left.ring;
  camera.position.z=100;overlay.enabled=true;
  tool.position.set(2,3,4);
  const draw=reactionN=>overlay.draw(camera,new Vector3(),new Map([['left',{group:tool}]]),true,{left:{reactionN}});
  for(const [n,colour] of [[0,0x80c8ef],[.005,0xf9c462],[.1,0xff695f]]){
    draw(n);
    assert.equal(ring.visible,true);
    assert.equal(ring.material.color.getHex(),colour);
    assert.deepEqual(ring.position.toArray(),[2,3,4]);
  }
  const distant=ring.scale.x;
  camera.position.z=10;draw(.1);
  assert(Math.abs(ring.scale.x-distant/16)<1e-9,'The ring keeps a constant screen radius under close zoom');
  camera.position.z=2;draw(.1);
  assert(!ring.visible);
  camera.position.z=100;
  draw(undefined);assert(!ring.visible);
  tool.userData.parked=true;draw(1);assert(!ring.visible);
  overlay.dispose();
});

test('a short dropout fades only the missing hand and keeps the paper in place without counting a new observation',t=>{
  let now=1000;
  t.mock.method(Date,'now',()=>now);
  const overlay=new HandOverlay(),camera=new PerspectiveCamera(),focus=new Vector3();
  camera.position.z=300;
  overlay.enabled=true;
  const hands=['left','right'].map(slot=>({slot,confidence:.9,landmarks:Array.from({length:21},(_,i)=>[90+i,95,6])}));
  const draw=()=>overlay.draw(camera,focus,new Map(),true);
  overlay.frame={...calibrated(),hands};
  draw();
  const full=overlay.hands.left.material.opacity;
  assert.equal(overlay.bothHandsEpochMs,1000);
  now+=145;
  draw();
  assert(overlay.board.group.visible&&overlay.hands.left.joints.visible);
  assert(overlay.hands.left.material.opacity<full);
  assert.equal(overlay.bothHandsEpochMs,null);
  overlay.frame={...calibrated(),hands:hands.slice(1)};
  draw();
  assert.equal(overlay.bothHandsEpochMs,null);
  now+=90;
  draw();
  assert(!overlay.hands.left.joints.visible&&overlay.hands.right.joints.visible);
  assert(overlay.board.group.visible);
  overlay.frame={...calibrated(),hands};draw();
  const {left,right}=overlay.hands;
  assert(left.material.opacity>0&&left.material.opacity<.4);
  assert(left.material.opacity<right.material.opacity);
  for(let i=0;i<8;i++){
    now+=33;
    overlay.frame={...calibrated(),hands};draw();
  }
  assert(left.material.opacity>.88);
  overlay.dispose();
});

test('a lost tip leaves only a fading arc, with no carryover on transfer, set-down, plane change or expiry',t=>{
  let now=200;
  t.mock.method(Date,'now',()=>now);
  const overlay=new HandOverlay(),camera=new PerspectiveCamera(),focus=new Vector3();
  overlay.enabled=true;
  camera.position.z=200;
  const pen={pen:'A',position:[117,101,33],quaternion:[0,0,0,1]};
  const draw=(pens={},hands=[])=>{
    overlay.frame={...calibrated(),pens,hands};
    overlay.draw(camera,focus,new Map(),true);
  };
  const wrist=slot=>({slot,confidence:.95,landmarks:Array.from({length:21},(_,i)=>[115+i,102,41])});
  const {left,right}=overlay.hands;
  draw({right:pen},[wrist('right')]);
  assert(right.cursor.visible&&!right.trace.visible);
  const seen=right.cursor.position.clone();
  now+=30;
  draw();
  assert(!right.cursor.visible&&right.trace.visible);
  close(right.trace.position,seen);
  assert(right.trace.geometry.parameters.thetaLength<2*Math.PI);
  const start=right.trace.material.opacity;
  assert(start>0 && start<1);
  assert.equal(right.trace.children[0].material.opacity,start);
  now+=100;
  camera.position.x=60;camera.lookAt(focus);
  draw();
  assert(right.trace.visible&&right.trace.material.opacity<start);
  close(right.trace.position,seen);
  assert.equal(overlay.bothHandsEpochMs,null);

  now+=5;
  draw({left:pen},[wrist('left')]);
  assert(left.cursor.visible&&!right.trace.visible);
  assert(left.joints.visible&&!right.joints.visible&&!right.bones.visible);
  now+=20;
  draw({left:{...pen,position:[118,190,3]}});
  assert(!left.cursor.visible&&!left.trace.visible);
  draw({left:pen});
  now+=10;
  const area=registerDesk(overlay.frame,undefined,{camera:{position:[0,0,200],target:[0,0,0],up:[0,1,0]}},()=>null);
  overlay.station={area,resting:{},mounts:{}};
  draw();
  assert(!left.trace.visible);
  draw({left:pen});
  now+=125;
  overlay.draw(camera,focus,new Map(),true);
  assert(!left.cursor.visible&&left.trace.visible);
  now+=105;
  overlay.draw(camera,focus,new Map(),true);
  assert(!left.trace.visible);
  overlay.dispose();
});

test('a marked scalpel shows one blade and its load, with optional tracking overlays',()=>{
  const overlay=new HandOverlay(),camera=new PerspectiveCamera(60,1,.1,500),focus=new Vector3();
  camera.position.z=100;overlay.enabled=true;
  const tool=new Group(),drawn=new Map([['right',{group:tool}]]);
  const frame=calibrated();
  const pen={pen:'A',position:[122,92,21],quaternion:[0,0,0,1]};
  frame.pens.right=pen;
  // A long finger crosses through the tip. Keep the endpoints and the
  // segment for the shader to mask locally rather than dropping the finger.
  frame.hands=[{slot:'right',confidence:1,landmarks:Array.from({length:21},(_,i)=>[i?160:70,92,20])}];
  const area=registerDesk(frame,undefined,{camera:{position:[0,0,100],target:[0,0,0],up:[0,1,0]}},()=>null);
  const mount={carrier:'A',instrument:'scalpel'};
  const target={...pen,position:[5,0,0]};
  overlay.station={area,mounts:{right:mount},resting:{}};
  overlay.registers.right={target};
  overlay.frame=frame;
  overlay.draw(camera,focus,drawn,true,{right:{reactionN:.12}});
  const right=overlay.hands.right;
  assert(right.cursor.visible && !right.bones.visible && !overlay.board.group.visible);
  assert(right.ring.visible && !overlay.bothHandsEpochMs);
  // A temporary unmount during placement must not flash the tracking layer.
  frame.calibration.tipMm={A:.8};
  overlay.station.placing=true;
  delete overlay.station.mounts.right;
  delete overlay.registers.right;
  overlay.draw(camera,focus,drawn,true);
  assert(!right.cursor.visible && !right.bones.visible && !overlay.board.group.visible);
  overlay.station.placing=false;
  overlay.draw(camera,focus,drawn,true);
  assert(right.bones.visible,'Show the hand again for pickup');
  overlay.station.mounts.right=mount;
  overlay.registers.right={target};
  mount.instrument='cusa';
  overlay.draw(camera,focus,drawn,true);
  assert(!right.bones.visible&&right.cursor.visible);
  mount.instrument='scalpel';
  overlay.station.showTracking=true;
  overlay.draw(camera,focus,drawn,true);
  assert.equal(right.bones.count,5);
  assert.deepEqual(right.material.uniforms.tips.value[0].toArray(),[0,0]);
  assert(right.material.opacity>0&&right.material.opacity<.6);
  assert(right.cursor.visible);
  close(right.cursor.position,new Vector3(...target.position));
  const fills=overlay.board.group.children.filter(c=>c.isMesh&&!overlay.board.guides.includes(c));
  assert.equal(fills.length,2);
  assert(fills.every(c=>!c.visible));
  mount.instrument='cusa';
  overlay.hideAtTip=false;
  overlay.draw(camera,focus,drawn,true);
  assert(fills.every(c=>c.visible));
  assert.deepEqual(right.material.uniforms.tips.value[0].toArray(),[4,4]);
  assert(right.cursor.visible);
  for(const x of [.9,.6,1,1.001]){
    target.position[0]=x;
    overlay.draw(camera,focus,drawn,true);
    assert.equal(right.cursor.visible,x>1);
  }
  frame.epochMs-=121;
  overlay.draw(camera,focus,drawn,true);
  assert(!right.cursor.visible);
  overlay.dispose();
});

test('the tray receives the field click, a set-down marker persists, and closing clears both meshes',async()=>{
  const {publishStation,emptyStation}=await import('../hands-routing.ts');
  const win=new EventTarget(),overlay=new HandOverlay(),camera=new PerspectiveCamera(),focus=new Vector3();
  win.document={documentElement:{dataset:{handsMode:'show'}}};
  const pane={contains:()=>true,getBoundingClientRect:()=>({width:520,height:440,left:10,top:10})};
  overlay.bind(win,()=>{},()=>pane);
  win.dispatchEvent(new CustomEvent('sandbox-hands',{detail:calibrated()}));
  const station=emptyStation(),catalog=[{id:'scalpel',name:'Scalpel',geometry:'blade',radiusMm:1,shaftRadiusMm:.8,workingLengthMm:40,parameters:{}}];
  station.tray=true;
  station.resting.A={instrument:'scalpel',position:[1,2,3],quaternion:[0,0,0,1]};
  publishStation(win,station);
  camera.position.z=250;
  const draw=()=>overlay.draw(camera,focus,new Map(),true,undefined,'left',{catalog});
  draw();
  assert(overlay.tray.group.visible&&!overlay.board.group.visible);
  const selected=[];
  win.addEventListener('hands-tray-pick',e=>selected.push(e.detail));
  const click=()=>win.dispatchEvent(Object.assign(new Event('pointerdown',{cancelable:true}),{clientX:270,clientY:230,button:0}));
  assert.equal(click(),false);
  assert.deepEqual(selected,['scalpel']);
  station.tray=false;
  draw();
  assert(overlay.board.group.visible&&!overlay.tray.group.visible);
  const copy=overlay.group.children.find(c=>c.position.equals(new Vector3(1,2,3)));
  assert(copy);
  assert.equal(click(),true);
  publishStation(win);
  assert.equal(copy.parent,null);
  overlay.dispose();
});

test('a picked patch shows its actual paper and fresh tip before pickup, never a trace as live',async()=>{
  const {publishStation,emptyStation}=await import('../hands-routing.ts');
  const {selectSurface}=await import('../hands-position.ts');
  const win=new EventTarget(),overlay=new HandOverlay(),camera=new PerspectiveCamera(),focus=new Vector3();
  win.document={documentElement:{dataset:{handsMode:'show'}}};
  overlay.bind(win,()=>{});
  camera.position.z=250;
  const frame=calibrated(),station=emptyStation();
  frame.pens.right={pen:'A',position:[119,92,0],quaternion:[0,1,0,0]};
  const site={point:[5,-2,9],normal:[.6,0,.8],object:'skin'};
  station.area=selectSurface(frame,15,10,{camera:{up:[0,1,0]}},()=>site,()=>({distance:10}));
  publishStation(win,station);
  const read=()=>{
    let shown;
    win.dispatchEvent(new CustomEvent('hands-preview-probe',{detail:{slot:'right',reply:v=>{shown=v;}}}));
    return shown;
  };
  const draw=()=>{
    win.dispatchEvent(new CustomEvent('sandbox-hands',{detail:frame}));
    overlay.draw(camera,focus,new Map(),true);
  };
  draw();
  const {paper,tip}=read();
  close(new Vector3(...paper),new Vector3(5.15,-2,9.2));
  close(new Vector3(...tip),new Vector3(...paper));
  assert(overlay.board.guides.every(g=>g.visible));
  frame.pens={};
  draw();
  assert.equal(read().tip,null);
  overlay.dispose();
  assert.equal(read(),undefined);
});
