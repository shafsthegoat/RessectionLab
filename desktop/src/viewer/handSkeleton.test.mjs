import assert from 'node:assert/strict';
import test from 'node:test';
import {Group,Raycaster,Vector3} from 'three';
import {skeleton} from './handSkeleton.ts';

test('right and left landmarks have distinct bright strokes with a dark edge and no scene depth or picking',()=>{
  for(const [side,colour] of [['right',0xffd329],['left',0x5ee8ff]]){
    const hand=skeleton(side);
    const {bones,joints,ring,material}=hand;
    assert.equal(material.uniforms.ink.value.getHex(),colour);
    assert.ok(material.uniforms.ink.value.g>10*material.uniforms.edge.value.g);
    assert.ok(material.transparent && !material.depthTest && !material.depthWrite && !material.toneMapped);
    assert.equal(bones.count,20);
    assert.equal(joints.count,21);
    assert.ok(bones.renderOrder<joints.renderOrder && joints.renderOrder<ring.renderOrder);
    const scene=new Group();
    scene.add(...hand.parts);
    for(const part of hand.parts){
      assert.equal(part.visible,false);
      part.visible=true;
    }
    const ray=new Raycaster(new Vector3(.9,0,1),new Vector3(0,0,-1));
    assert.deepEqual(ray.intersectObject(scene),[]);
    hand.hide();
    assert.ok(hand.parts.every(part=>!part.visible));
    const resources=new Set([bones,joints]);
    scene.traverse(mesh=>{
      if(mesh.geometry)resources.add(mesh.geometry);
      if(mesh.material)resources.add(mesh.material);
    });
    const disposed=[];
    for(const res of resources)res.addEventListener('dispose',()=>disposed.push(res));
    hand.dispose();
    assert.equal(scene.children.length,0);
    assert.equal(disposed.length,resources.size);
    assert.deepEqual(new Set(disposed),resources);
  }
});

test('each draw uses the current pane in screen pixels and the current confidence or fade',()=>{
  const {material,bones,joints,dispose}=skeleton('right');
  const renderer={
    getCurrentViewport:v=>v.set(60,24,1280,900),
    getPixelRatio:()=>2,
    getRenderTarget:()=>null
  };
  const draw=(mesh,alpha)=>{
    material.opacity=alpha;
    material.uniformsNeedUpdate=false;
    material.onBeforeRender(renderer,null,null,mesh.geometry,mesh);
    assert.equal(material.uniformsNeedUpdate,true);
    assert.equal(material.uniforms.joint.value,mesh===joints);
    assert.equal(material.uniforms.alpha.value,alpha);
    return material.uniforms.viewport.value.toArray();
  };
  assert.deepEqual(draw(bones,.9),[640,450]);
  assert.deepEqual(draw(joints,.9),[640,450]);
  renderer.getCurrentViewport=v=>v.set(0,0,500,720);
  assert.deepEqual(draw(bones,.3),[250,360]);
  renderer.getRenderTarget=()=>({});
  assert.deepEqual(draw(joints,.3),[500,720]);
  dispose();
});
