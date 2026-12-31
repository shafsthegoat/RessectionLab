import * as THREE from 'three';
import type {HandSlot} from '../hands-protocol';

// Project the measured endpoints first. A constant width in screen pixels
// keeps the hand readable at desk scale and leaves tissue visible under zoom.
const vertexShader=`
  uniform vec2 viewport;
  uniform bool joint;
  varying vec2 pane;
  varying vec2 offset;
  varying float halfSpan;

  void main(){
    mat4 toClip=projectionMatrix*modelViewMatrix*instanceMatrix;
    vec4 center=toClip[3];
    vec4 axis=joint ? vec4(0.0) : 0.5*toClip[1];
    vec4 a=center-axis, b=center+axis;
    if(min(a.w,b.w)<=0.0){
      gl_Position=vec4(2.0,2.0,2.0,1.0);
      return;
    }
    vec2 start=a.xy/a.w, end=b.xy/b.w;
    vec2 span=(end-start)*viewport*0.5;
    halfSpan=length(span)*0.5;
    vec2 along=halfSpan>0.001 ? normalize(span) : vec2(1.0,0.0);
    vec2 across=vec2(-along.y,along.x);
    float margin=joint ? 4.5 : 3.25;
    offset=position.xy*vec2(halfSpan+margin,margin);
    vec2 delta=along*offset.x+across*offset.y;
    pane=0.5*(start+end)+2.0*delta/viewport;
    gl_Position=vec4(pane,0.0,1.0);
  }
`;

const fragmentShader=`
  uniform vec3 ink;
  uniform vec3 edge;
  uniform bool joint;
  uniform float alpha;
  uniform vec2 viewport;
  uniform vec2 tips[2];
  varying vec2 pane;
  varying vec2 offset;
  varying float halfSpan;

  void main(){
    float distanceToAxis=length(vec2(max(abs(offset.x)-halfSpan,0.0),offset.y));
    float radius=joint ? 2.35 : 1.25;
    float feather=max(0.25,0.5*fwidth(distanceToAxis));
    float d=distanceToAxis-radius;
    float coverage=1.0-smoothstep(1.0-feather,1.0+feather,d);
    // A finger passing the blade fades locally. Never blink an entire
    // segment just because one endpoint crossed the protected circle.
    vec2 aspect=vec2(viewport.x/viewport.y,1.0);
    float nearest=min(length((pane-tips[0])*aspect),length((pane-tips[1])*aspect));
    coverage*=smoothstep(0.09,0.18,nearest);
    vec3 colour=mix(ink,edge,smoothstep(-feather,feather,d));
    gl_FragColor=vec4(colour,alpha*coverage);
    #include <colorspace_fragment>
  }
`;

export function skeleton(side:HandSlot) {
  const viewport=new THREE.Vector4();
  const tips=[new THREE.Vector2(4,4),new THREE.Vector2(4,4)];
  function setTips(projected:THREE.Vector3[]){
    tips.forEach((point,i)=>point.set(projected[i]?.x??4,projected[i]?.y??4));
  }
  const material=new THREE.ShaderMaterial({
    vertexShader,fragmentShader,
    uniforms:{
      ink:{value:new THREE.Color(side==='right'?0xffd329:0x5ee8ff)},
      edge:{value:new THREE.Color(0x172026)},
      viewport:{value:new THREE.Vector2()},
      tips:{value:tips},
      joint:{value:false},
      alpha:{value:0}
    },
    transparent:true,depthWrite:false,depthTest:false,toneMapped:false
  });
  const quad=new THREE.PlaneGeometry(2,2);
  const joints=new THREE.InstancedMesh(quad,material,21);
  const bones=new THREE.InstancedMesh(quad,material,20);
  for(const mesh of [bones,joints]){
    mesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
    mesh.frustumCulled=false;
    mesh.renderOrder=mesh===joints?60.1:60;
    mesh.visible=false;
    mesh.raycast=()=>{};
  }
  material.onBeforeRender=(renderer,scene,camera,geometry,object)=>{
    renderer.getCurrentViewport(viewport);
    const ratio=renderer.getRenderTarget()?1:renderer.getPixelRatio();
    material.uniforms.viewport.value.set(viewport.z/ratio,viewport.w/ratio);
    material.uniforms.joint.value=object===joints;
    material.uniforms.alpha.value=material.opacity;
    material.uniformsNeedUpdate=true;
  };
  const points=Array.from({length:21},()=>new THREE.Vector3());
  const ring=new THREE.Mesh(new THREE.RingGeometry(.81,1,40),
    new THREE.MeshBasicMaterial({depthWrite:false,depthTest:false,transparent:true,opacity:.88,toneMapped:false}));
  ring.renderOrder=61;
  ring.visible=false;
  ring.raycast=()=>{};
  const cursor=new THREE.Group();
  cursor.name=side+' tracked pen tip';
  cursor.visible=false;
  const rim=(inner:number,outer:number,color:THREE.ColorRepresentation,order:number,arc=false)=>{
    const mesh=new THREE.Mesh(new THREE.RingGeometry(inner,outer,36,1,Math.PI*.65,Math.PI*(arc?1.7:2)),
      new THREE.MeshBasicMaterial({color,transparent:true,opacity:.95,depthWrite:false,depthTest:false,toneMapped:false}));
    mesh.renderOrder=order;
    mesh.raycast=()=>{};
    return mesh;
  };
  const border=rim(.56,1.14,0x172026,62);
  const tip=rim(.7,1,material.uniforms.ink.value,63);
  cursor.add(border,tip);
  // A fading open arc is the last sighting during a brief occlusion. The
  // full circle is reserved for a measured position. Keep the dark edge
  // on both so a lost frame doesn't flash white over bright tissue.
  const traceEdge=rim(.56,1.14,0x172026,62,true);
  const trace=rim(.7,1,material.uniforms.ink.value,63,true);
  trace.add(traceEdge);
  trace.name=side+' last measured pen tip';
  trace.visible=false;
  function fadeTrace(opacity:number){
    trace.material.opacity=traceEdge.material.opacity=opacity;
  }
  const parts=[bones,joints,ring,cursor,trace];
  function hide(){
    for(const part of parts)part.visible=false;
  }
  function dispose(){
    for(const part of parts)part.removeFromParent();
    joints.dispose();bones.dispose();quad.dispose();material.dispose();
    for(const mesh of [ring,border,tip,trace,traceEdge]){mesh.geometry.dispose();mesh.material.dispose();}
  }
  return {joints,bones,points,material,ring,cursor,trace,parts,setTips,fadeTrace,hide,dispose};
}
