import * as THREE from 'three';
import type {SurgicalTool, SurgicalSlot} from '../surgical-types';

type Shade = THREE.MeshStandardMaterial;
const yAxis=new THREE.Vector3(0,1,0);

// The accepted tube wall uses the upper half of the lathe's V range. A short
// satin finish at its distal end makes the edge readable from behind the face.
// The green and blue channels drive roughness and metalness, respectively.
const cusaWallFinish=(()=>{
  const rows=128, texels=new Uint8Array(rows*4);
  for(let row=0;row<rows;row++){
    const satin=THREE.MathUtils.smoothstep((row+.5)/rows,.95,.99);
    texels[row*4+1]=Math.round(255*THREE.MathUtils.lerp(.32,.44,satin));
    texels[row*4+2]=Math.round(255*THREE.MathUtils.lerp(.45,.20,satin));
    texels[row*4+3]=255;
  }
  const map=new THREE.DataTexture(texels,1,rows);
  map.magFilter=THREE.LinearFilter;
  map.minFilter=THREE.LinearMipmapLinearFilter;
  map.generateMipmaps=true;
  map.needsUpdate=true;
  return map;
})();

export function annularInstrumentShell(length:number, inner:number, outer:number):THREE.LatheGeometry {
  const lower=-length/2,upper=length/2;
  return new THREE.LatheGeometry([new THREE.Vector2(inner,lower),new THREE.Vector2(outer,lower),
    new THREE.Vector2(outer,upper),new THREE.Vector2(inner,upper),new THREE.Vector2(inner,lower)],32);
}

/** The V4 research tube fits the stock axial shaft and ends at the working centre. */
export function checkedCusaShaft(tool: SurgicalTool, slot: SurgicalSlot) {
  const parts = tool.physicalProfile?.parts;
  if (tool.id !== 'cusa' || tool.physicalProfile?.profileId !== 'cusa' || !parts || parts.length !== slot.contactGeometry?.length) return false;
  const shaft = slot.contactGeometry[parts.indexOf('shaft')];
  const working = slot.contactGeometry[parts.indexOf('aspiration-lumen')];
  return shaft?.part === 'shaft' && shaft.radiusMm === .5 && shaft.a[0] === 0 && shaft.a[1] === 0 && shaft.a[2] === -40 && shaft.b.every(v => v === 0)
    && working?.part === 'working' && working.radiusMm === 1.5 && working.a.every(v => v === 0) && working.b.every(v => v === 0);
}

export type CusaTipDescriptor={revision:2|3;outerRadiusMm:number;innerRadiusMm:number;exactLengthMm:number;
  faceLocal:[number,number,number];axisLocal:[number,number,number];
  shaft?:{aLocal:[number,number,number];bLocal:[number,number,number];radiusMm:number}};

/** The engine's flat-tip descriptor when it is complete and consistent, else undefined (no flat tube is drawn). */
export function cusaTipDescriptor(slot:SurgicalSlot):CusaTipDescriptor|undefined{
  const tip=(slot as SurgicalSlot&{cusaTip?:Partial<CusaTipDescriptor>}).cusaTip;
  if(!tip||(tip.revision!==2&&tip.revision!==3))return undefined;
  const finite=(v:unknown):v is number=>typeof v==='number'&&Number.isFinite(v);
  const vector=(v:unknown)=>Array.isArray(v)&&v.length===3&&v.every(finite);
  const ro=tip.outerRadiusMm,ri=tip.innerRadiusMm;
  if(!finite(ro)||!finite(ri)||!(ri>0&&ro>ri))return undefined;
  const axis=tip.axisLocal??[0,0,1];
  if(!vector(tip.faceLocal??[0,0,0])||!vector(axis)||Math.hypot(...axis)<1e-9)return undefined;
  // Revision 2 descriptors of earlier builds carry no length: the engine's exact length was 12 mm.
  const length=tip.exactLengthMm??12;
  if(!finite(length)||!(length>0))return undefined;
  if(tip.revision===3&&!(tip.shaft&&vector(tip.shaft.aLocal)&&vector(tip.shaft.bLocal)&&finite(tip.shaft.radiusMm)))return undefined;
  return {revision:tip.revision,outerRadiusMm:ro!,innerRadiusMm:ri!,exactLengthMm:length,
    faceLocal:(tip.faceLocal??[0,0,0]) as [number,number,number],axisLocal:axis as [number,number,number],shaft:tip.shaft};
}

function cusaShaftFromCover(slot:SurgicalSlot,tool:SurgicalTool){
  const parts=tool.physicalProfile?.parts??[], segment=slot.contactGeometry?.[parts.indexOf('shaft')];
  return segment?.part==='shaft'?{aLocal:segment.a as [number,number,number],bLocal:segment.b as [number,number,number],
    radiusMm:segment.radiusMm}:undefined;
}

/** Parts of the proximal assembly not drawn in the requested-pose ghost (the accepted instrument draws them). */
export const GHOST_HIDDEN_FORMS=new Set(['proximal-shank','motor-handpiece','ultrasonic-handpiece','driver-grip','flat-handle','spring-grip',
  'lever-arm','valve-grip','pencil-grip','angled-neck','finger-loop']);

/** Native local capsules describe the moving limbs, conservative guard and
 * distal shaft. Model the visible metal/insulation inside each capsule. */
export function operativeInstrument(tool:SurgicalTool,slot:SurgicalSlot,ghost:boolean,cusaTube=false):THREE.Group {
  const group=new THREE.Group();
  group.name='instrument:'+tool.id;
  group.userData.physicsContactGeometry=true;
  const material=(color:string,metalness:number,roughness:number)=>new THREE.MeshStandardMaterial({
    color:ghost?'#8ce8d2':color,metalness,roughness,transparent:ghost,opacity:ghost?.2:1,depthWrite:!ghost,
  });
  // Removal field revision 2: the flat-faced CUSA tube from the engine descriptor (`slot.cusaTip`).
  const flat=tool.id==='cusa'?cusaTipDescriptor(slot):undefined;
  const steel=material('#d5dce0',.68,.25), bevel=material('#edf3f4',.62,.18),
    body=material('#75818b',.65,.35), insulation=material('#345c85',.14,.4),
    ceramic=material('#ddc9a6',.25,.39), recessed=material('#263039',.33,.55);
  group.userData.profileIndicator=insulation;
  const metalwork=(parent:THREE.Group,geometry:THREE.BufferGeometry,shade:Shade,y=0)=>{
    const mesh=new THREE.Mesh(geometry,shade);mesh.position.y=y;mesh.castShadow=!ghost;mesh.receiveShadow=!ghost;
    parent.add(mesh);return mesh;
  };
  const solid=(parent:THREE.Group,r:number,length:number,shade:Shade)=>{
    metalwork(parent,new THREE.CapsuleGeometry(r,length,4,16),shade);
  };
  const cylinder=(parent:THREE.Group,r:number,length:number,shade:Shade,y=0)=>
    metalwork(parent,new THREE.CylinderGeometry(r,r,length,24),shade,y);
  const parts=tool.physicalProfile?.parts??[], segments=slot.contactGeometry??[];
  const suction=segments[parts.indexOf('suction-lumen')];
  const suctionOuter=slot.suctionMouthGeometry?.outerRadiusMm??(suction?.radiusMm??0)*.94;
  const suctionInner=slot.suctionMouthGeometry?.innerRadiusMm??suctionOuter*.68;

  if(flat){
    // The drawn metal is the engine's collision metal, every dimension from the descriptor (no hard-coded length).
    // Moderate metalness: without an environment map a near-mirror metal renders almost black, and the open
    // bore must read as darker than the wall and its rim face.
    const titanium=material('#c3c8cb',.45,.32), bore=material('#2b2f33',.3,.7), face=material('#e8ebec',.4,.22);
    for(const m of [titanium,bore,face])m.side=THREE.DoubleSide;
    const tube=new THREE.Group();tube.name='instrument:cusa-flat-tip';
    // Tool-local frame of the tip: origin at faceLocal, +Z along axisLocal.
    tube.position.set(...flat.faceLocal);
    tube.quaternion.setFromUnitVectors(new THREE.Vector3(0,0,1),new THREE.Vector3(...flat.axisLocal).normalize());
    group.add(tube);
    const ro=flat.outerRadiusMm, ri=flat.innerRadiusMm, length=flat.exactLengthMm;
    const along=(mesh:THREE.Mesh)=>{mesh.rotation.x=Math.PI/2;return mesh;}; // lathe/cylinder +Y -> tool +Z
    const parts:THREE.Mesh[]=[];
    if(flat.revision===3){
      // The back, outer wall, annular rim and lumen skin meet at the declared edges.
      const profile=[new THREE.Vector2(ri,-length),new THREE.Vector2(ro,-length),new THREE.Vector2(ro,0)];
      const wallFinish=ghost?titanium:titanium.clone();
      if(ghost){
        profile.push(new THREE.Vector2(ri,0));
        face.polygonOffset=true;face.polygonOffsetFactor=-1;face.polygonOffsetUnits=-1;
      }else{
        wallFinish.roughness=wallFinish.metalness=1;
        wallFinish.roughnessMap=wallFinish.metalnessMap=cusaWallFinish;
        face.roughness=.32;face.metalness=.26;
      }
      const wallGeometry=new THREE.LatheGeometry(profile,48);
      if(!ghost)wallGeometry.normalizeNormals();
      const wall=along(new THREE.Mesh(wallGeometry,wallFinish));
      wall.name='instrument:cusa-flat-wall';parts.push(wall);
      const rim=new THREE.Mesh(new THREE.RingGeometry(ri,ro,48,1),face);
      rim.name='instrument:cusa-flat-rim';parts.push(rim);
      // The inner wall (r = Ri), darker than the outer wall so the open lumen reads as a bore.
      const lumen=along(new THREE.Mesh(new THREE.CylinderGeometry(ri,ri,length,48,1,true),bore));
      lumen.position.z=-length/2;lumen.name='instrument:cusa-flat-bore';parts.push(lumen);
    }else{
      // Revision 2 collides with a SOLID cylinder r <= Ro, z in [-L, 0]: the face is closed metal.
      const body=along(new THREE.Mesh(new THREE.CylinderGeometry(ro,ro,length,48,1,true),titanium));
      body.position.z=-length/2;body.name='instrument:cusa-flat-tube';
      const ring=new THREE.Mesh(new THREE.RingGeometry(ri,ro,48,1),face);ring.name='instrument:cusa-flat-face';
      const mouth=new THREE.Mesh(new THREE.CircleGeometry(ri,48),bore);mouth.name='instrument:cusa-flat-mouth';
      parts.push(body,ring,mouth);
    }
    // The shaft capsule behind the exact length (its round end closes the revision 3 bore at L - Ro on the axis).
    const shaft=flat.shaft??cusaShaftFromCover(slot,tool);
    if(shaft){
      const a=new THREE.Vector3(...shaft.aLocal),b=new THREE.Vector3(...shaft.bLocal),span=a.distanceTo(b);
      const capsule=new THREE.Mesh(new THREE.CapsuleGeometry(shaft.radiusMm,span,8,48),titanium);
      capsule.position.copy(a).add(b).multiplyScalar(.5);
      capsule.quaternion.setFromUnitVectors(yAxis,span?b.clone().sub(a).normalize():new THREE.Vector3(0,0,1));
      capsule.name='instrument:cusa-flat-shaft';parts.push(capsule);
    }
    for(const mesh of parts){mesh.castShadow=!ghost;mesh.receiveShadow=!ghost;tube.add(mesh);}
    group.userData.cusaFlatTip={revision:flat.revision,outerRadiusMm:ro,innerRadiusMm:ri,exactLengthMm:length};
  }
  for(const [index,segment] of segments.entries()){
    const form=parts[index];
    // The flat tube above replaces the distal capsules (they are conservative helpers inside the cylinder).
    // The catalogue names the stock CUSA's parts ('aspiration-lumen' for the working sphere), so the flat
    // tube's working part is matched by its contact role, not its catalogue form.
    if(flat&&(form==='flat-annular-tip'||form==='shaft'||segment.part==='working'))continue;
    const mouth=form==='suction-lumen'?slot.suctionMouthGeometry:undefined;
    const a=new THREE.Vector3(...(mouth?.startMm??segment.a)), b=new THREE.Vector3(...(mouth?.endMm??segment.b));
    const length=a.distanceTo(b),r=segment.radiusMm;
    const frame=new THREE.Group();
    frame.name='instrument:'+form;
    frame.position.copy(a).add(b).multiplyScalar(.5);
    const direction=length?b.clone().sub(a).normalize():new THREE.Vector3(0,0,1);
    frame.quaternion.setFromUnitVectors(yAxis,direction);group.add(frame);
    // The requested-pose ghost shows the working part only: a translucent handpiece over the field hid the tissue
    // (its frame stays, empty, so every contact part keeps its named frame).
    if(ghost&&GHOST_HIDDEN_FORMS.has(form))continue;

    if(form==='finger-loop'){
      const loop=new THREE.Shape();
      loop.absellipse(0,0,r*.89,length/2+r*.85,0,2*Math.PI,false,0);
      const hole=new THREE.Path();hole.absellipse(0,0,r*.62,length/2+r*.51,0,2*Math.PI,true,0);
      loop.holes.push(hole);
      const mesh=metalwork(frame,new THREE.ExtrudeGeometry(loop,{depth:r*.24,bevelEnabled:false,curveSegments:24}),steel);
      mesh.position.z=-r*.12;
    }else if(form==='motor-handpiece'||form==='ultrasonic-handpiece'||form==='driver-grip'){
      // The grip is drawn at the width of the capsule tissue meets, its rings flush with it.
      solid(frame,r*.98,length,form==='driver-grip'?ceramic:body);
      for(let j=1;j<8;j++)cylinder(frame,r,length*.012,insulation,length*(j/9-.47));
    }else if(form==='spring-grip'||form==='lever-arm'){
      const mesh=metalwork(frame,new THREE.CapsuleGeometry(r*.94,length,4,16),steel);
      mesh.scale.z=.42;
      if(form!=='lever-arm')for(let j=0;j<5;j++){
        const ridge=cylinder(frame,r*.96,length*.009,body,length*(j/12-.3));ridge.scale.z=.48;
      }
    }else if(form==='valve-grip'||form==='pencil-grip'){
      solid(frame,r*.88,length,form==='valve-grip'?steel:body);
      for(const fraction of [-.35,-.27,.33])cylinder(frame,r*.96,length*.025,insulation,length*fraction);
    }else if(form==='shaft'&&cusaTube){
      // The 0.78 mm bore is illustrative. The solver still uses the recorded shaft and working sphere.
      metalwork(frame,annularInstrumentShell(length,.39,r),steel).name='instrument:cusa-shaft-bore';
    }else if((form==='shaft'||form==='proximal-shank')&&suctionInner>0&&suctionOuter<=r){
      metalwork(frame,annularInstrumentShell(length,suctionInner,suctionOuter),steel);
    }else if(form==='proximal-shank'||form==='angled-neck'){
      solid(frame,r,length,steel);
    }else if(form==='shaft'){
      const shank=cylinder(frame,r*.95,length,steel);
      if(tool.id==='scalpel'){
        shank.scale.x=.58;
        shank.scale.z=.34;
      }
      // Short bands at the rear of the declared distal shaft. They never
      // extend the modeled working length into an unreviewed handle.
      for(const y of [.9,1.5,2.1])cylinder(frame,r,.15,body,-length/2+y).scale.copy(shank.scale);
    }else if(form==='fluted-burr'){
      const rotor=new THREE.Group();frame.add(rotor);
      rotor.name='instrument:profile-burr';
      metalwork(rotor,new THREE.SphereGeometry(r*.95,24,18),steel);
      // Six curved flutes share a bounded spherical head, each inside its cover.
      for(let j=0;j<6;j++){
        const curve=[];
        for(let k=1;k<16;k++){
          const theta=Math.PI*k/16,phi=j*Math.PI/3+.85*Math.cos(theta);
          curve.push(new THREE.Vector3(r*.95*Math.sin(theta)*Math.cos(phi),
            r*.95*Math.cos(theta),r*.95*Math.sin(theta)*Math.sin(phi)));
        }
        metalwork(rotor,new THREE.TubeGeometry(new THREE.CatmullRomCurve3(curve),18,r*.035,5,false),body);
      }
    }else if(form==='aspiration-lumen'&&cusaTube){
      // The shaft's open rim is at the centre of the contact and treatment sphere.
      continue;
    }else if(form.endsWith('lumen')||form==='irrigation-nozzle'){
      // The historical CUSA sphere describes numerical contact and treatment.
      const len=length||r*.95,outer=mouth?.outerRadiusMm??r*(length?.94:.74),inner=mouth?.innerRadiusMm??outer*.68;
      const shell=annularInstrumentShell(len,inner,outer);
      metalwork(frame,shell,form==='aspiration-lumen'?ceramic:steel);
      if(form!=='suction-lumen')cylinder(frame,inner*.995,.05,recessed,-len*.35);
    }else if(['scissor-edge','blade-heel','blade-point','side-cutter','driver-bit'].includes(form)){
      if(form==='side-cutter'||form==='driver-bit'){
        const cutter=metalwork(frame,new THREE.CylinderGeometry(r*.87,r,length,form==='driver-bit'?6:8),body);
        cutter.rotation.y=Math.PI/8;
        // One flute band per ~1.6 mm of cutter, at least three. The 5 mm
        // revision 1 cutter keeps its three bands; the 14 mm revision 3
        // router flute carries the same pitch along its full checked length.
        const bands=Math.max(3,Math.round(length/1.6));
        if(form==='side-cutter')for(let j=0;j<bands;j++)cylinder(frame,r*.94,.11,bevel,length*(j/(bands+1)-.3));
      }else{
        // Tapered and beveled steel edge, constructed in the authored X/Z
        // plane so a change in the shaft's roll also turns the cutting plane.
        const tangent=direction.clone(),normal=new THREE.Vector3(0,1,0);
        const edge=new THREE.Vector3().crossVectors(normal,tangent).normalize();
        const vertices:number[]=[];
        for(const [t,w] of [[0,.90],[1,form==='blade-point'?.04:.54]]){
          const center=a.clone().lerp(b,t);
          for(const [side,h] of [[-1,0],[.35,.19],[1,0],[.35,-.19]])
            vertices.push(...center.clone().addScaledVector(edge,side*w*r).addScaledVector(normal,h*r).toArray());
        }
        const blade=new THREE.BufferGeometry();blade.setAttribute('position',new THREE.Float32BufferAttribute(vertices,3));
        blade.setIndex([0,4,1,1,4,5,1,5,2,2,5,6,2,6,3,3,6,7,3,7,0,0,7,4,0,1,3,1,2,3,4,7,5,5,7,6]);
        blade.computeVertexNormals();frame.position.set(0,0,0);frame.quaternion.identity();
        metalwork(frame,blade,bevel);
      }
    }else if(form==='paddle-strip'){
      // Each strip is its cover's own cross-section, cut where it meets its neighbour, with a square end as the blade's edge.
      const section=new THREE.Shape(),half=Math.asin(.5/r);
      section.absarc(0,0,r,Math.PI/2-half,Math.PI/2+half,false);section.absarc(0,0,r,Math.PI*1.5-half,Math.PI*1.5+half,false);
      const strip=new THREE.ExtrudeGeometry(section,{depth:length,bevelEnabled:false,curveSegments:16});
      strip.translate(0,0,-length/2);strip.rotateX(Math.PI/2);
      // The two faces are lit as one flat plate, so the six strips read as a blade and not as rods.
      const at=strip.getAttribute('position'),normal=strip.getAttribute('normal');
      for(let j=0;j<at.count;j++)if(Math.abs(normal.getX(j))<.999&&Math.abs(normal.getY(j))<.5)normal.setXYZ(j,0,0,Math.sign(at.getZ(j)));
      metalwork(frame,strip,steel);
    }else if(form==='guard-post'||form==='guard-foot'){
      solid(frame,r,length,ceramic);
    }else if(form==='insulated-arm'||form==='forceps-arm'){
      solid(frame,r*.95,length,form==='insulated-arm'?insulation:steel);
    }else if(['serrated-jaw','dressing-jaw','gripping-cup','clip-seat','needle-jaw','fine-jaw'].includes(form)){
      solid(frame,r*.68,length,steel);
      const grooved=['serrated-jaw','gripping-cup','clip-seat','dressing-jaw'].includes(form);
      if(grooved)for(let j=0;j<4;j++)cylinder(frame,r*.94,length*.065,form==='clip-seat'?insulation:body,length*(.17+j*.085));
      if(form==='needle-jaw')cylinder(frame,r*.86,length*.44,ceramic,length*.21);
    }else{
      solid(frame,r,length,form==='electrode'?ceramic:form==='chuck'||form==='pivot'?body:steel);
    }
  }
  return group;
}
