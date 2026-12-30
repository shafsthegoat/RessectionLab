import test from 'node:test';
import assert from 'node:assert/strict';
import {AlwaysDepth,Box3,Group,Raycaster,Vector3} from 'three';
import {deskMapping} from '../desk-mapping.mjs';
import {floatingInstrument,HandsTray,trayHit} from './handsTray.ts';

const zero=[0,0,0],unit=[0,0,0,1],center=[105,82,.7];
function tool(i){
  const id='tool'+i;
  return {id,name:'Instrument '+i,assembly:{instrument:id,defaultAperture:4,parts:[
    {form:'shaft',role:'shaft',a0:[0,0,-85-i],b0:[0,0,-5],a1:zero,b1:zero,radius:.7},
    {form:'pencil-grip',role:'handle',a0:[0,0,-155-i],b0:[0,0,-85-i],a1:zero,b1:zero,radius:4},
    ...[-.5,.5].map(sign=>({form:'fine-jaw',role:'working',a0:[0,0,-6],b0:zero,
      a1:zero,b1:[sign,0,0],radius:.4})),
  ]}};
}
const desk=scale=>deskMapping({position:[90,90,28],quaternion:unit,scale},{position:[5,7,-2],quaternion:unit},
  {position:[72,-212,133],target:zero,up:[0,1,0]});

test('a preview is an inactive solid with the native jaws, axis and tip, independent of the hand mesh',()=>{
  const t=tool(0),model=floatingInstrument(t),other=floatingInstrument(t),{group}=model;
  assert.deepEqual(group.position.toArray(),zero);
  assert.deepEqual(group.quaternion.toArray(),unit);
  assert.equal(group.userData.effectiveActive,false);
  assert.equal(group.userData.jaws.opening,4);
  const body=group.getObjectByName('instrument:body'),jaws=group.getObjectByName('instrument:jaws');
  assert.equal(body.geometry,other.group.getObjectByName(body.name).geometry);
  assert.notEqual(jaws.geometry,other.group.getObjectByName(jaws.name).geometry);
  assert.notEqual(body.material,other.group.getObjectByName(body.name).material);
  for(const mesh of group.children){
    assert(!mesh.castShadow&&!mesh.receiveShadow);
    assert(!mesh.material.transparent);
  }
  const box=new Box3().setFromObject(group);
  assert(box.min.z<-155 && box.max.z<.5 && box.max.z>0);
  const disposed=[];
  for(const o of [body.geometry,jaws.geometry,body.material])o.addEventListener('dispose',()=>disposed.push(o.uuid));
  new Group().add(group);
  model.dispose();
  assert.equal(group.parent,null);
  assert.deepEqual(disposed.sort(),[jaws.geometry.uuid,body.material.uuid].sort());
  other.dispose();
});

test('all tools including a partial row fit the paper and agree with pinch and ray picks after desk registration',()=>{
  const tray=new HandsTray(),parent=new Group();
  parent.add(tray.group);
  const catalog=Array.from({length:22},(_,i)=>tool(i));
  assert.equal(trayHit(catalog,center,[41,145,40]),catalog[0].id);
  assert.equal(tray.hit(catalog,center,[105,19,90]),catalog.at(-1).id);
  for(const scale of [1,3,5]){
    const transform=desk(scale);
    tray.draw(catalog,transform,center);
    tray.group.updateMatrixWorld(true);
    const ray=(x,y)=>new Raycaster(new Vector3(...transform.point([x,y,100])),
      new Vector3(...transform.point([x,y,-1])).sub(new Vector3(...transform.point([x,y,0]))).normalize());
    for(const t of catalog){
      const model=tray.group.getObjectByName('instrument:'+t.id);
      // Check actual vertices in paper space, including corners of the longer handles.
      const p=new Vector3(),bounds=new Box3();
      for(const child of model.children){
        const vertices=child.geometry.attributes.position;
        for(let j=0;j<vertices.count;j++){
          p.fromBufferAttribute(vertices,j).applyMatrix4(model.matrix);
          bounds.expandByPoint(p);
        }
        assert(child.material.transparent && child.renderOrder>59 && child.renderOrder<60);
      }
      assert(bounds.min.z>0);
      for(const {x,y} of [bounds.min,bounds.max]){
        assert(Math.abs(x)<96 && Math.abs(y)<72);
        assert.equal(trayHit(catalog,center,[center[0]+x,center[1]+y,20]),t.id);
      }
      const middle=bounds.getCenter(p),x=center[0]+middle.x,y=center[1]+middle.y;
      assert.equal(trayHit(catalog,center,[x,y,30]),t.id);
      assert.equal(tray.pick(ray(x,y)),t.id);
      assert.deepEqual(ray(x,y).intersectObject(parent),[],'the normal scene ray cannot select a preview');
    }
    for(const [x,y] of [[4,82],[205,82],[105,157],[41,19],[169,19]]){
      assert.equal(tray.pick(ray(x,y)),undefined);
      assert.equal(tray.hit(catalog,center,[x,y,0]),undefined);
    }
    const first=ray(41,145);
    first.far=5;
    assert.equal(tray.pick(first),undefined);
    parent.visible=false;
    assert.equal(tray.pick(ray(41,145)),undefined);
    parent.visible=true;
  }
  tray.dispose();
  assert.equal(parent.children.length,0);
});

test('hover and reopen retain the models and label texture, while catalogue replacement releases owned resources',()=>{
  const text=[];
  const ctx={scale(){},translate(){},fillRect(){},fillText(name){text.push(name);}};
  const tray=new HandsTray(),catalog=[tool(0),tool(1),tool(2)],transform=desk(2);
  const prior=globalThis.document;
  try{
    globalThis.document={createElement:()=>({getContext:()=>ctx})};
    tray.draw(catalog,transform,center);
    const face=tray.group.getObjectByName('Instrument names'),map=face.material.map;
    const rim=tray.group.getObjectByName('Hovered instrument'),models=[...tray.group.children];
    assert.equal(face.material.depthFunc,AlwaysDepth);
    assert(!rim.visible);
    let releases=0;
    map.addEventListener('dispose',()=>releases++);
    for(let i=0;i<100;i++){
      tray.group.visible=false;
      tray.draw(catalog.map(t=>({...t})),transform,center,catalog[i%3].id);
      assert(tray.group.visible && rim.visible);
      assert.equal(tray.hit(catalog,center,[center[0]+rim.position.x,center[1]+rim.position.y,40]),catalog[i%3].id);
      assert.equal(face.material.map,map);
      models.forEach((m,j)=>assert.equal(m,tray.group.children[j]));
    }
    assert.deepEqual(text,catalog.map(t=>t.name));
    assert.equal(releases,0);
    tray.draw([tool(4)],transform,center);
    assert(!rim.visible);
    assert.equal(releases,1);
    assert.equal(models.at(-1).parent,null);
    face.material.map.addEventListener('dispose',()=>releases++);
    tray.draw([],transform,center);
    assert.equal(releases,2);
    assert(!tray.group.visible);
    tray.dispose();
  }finally{
    if(prior===undefined)delete globalThis.document;
    else globalThis.document=prior;
  }
});
