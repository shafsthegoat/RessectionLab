'use strict';
// Ordinary hidden desktop controls with independently checked sidecar pixels and screen picks.
const {app,dialog}=require('electron');
const assert=require('node:assert/strict');
const crypto=require('node:crypto');
const fs=require('node:fs');
const path=require('node:path');
const {createRequire}=require('node:module');
const {pathToFileURL}=require('node:url');

const release=process.env.MATERIAL_SECTION_RUNTIME;
const root=release?path.resolve(release):path.resolve(__dirname,'../..');
const requireDesktop=createRequire(path.join(root,'desktop/package.json'));
const {verificationDirectory}=requireDesktop('./electron/verification-output.cjs');
const input=path.resolve(process.env.MATERIAL_SECTION_CASE||'');
const output=verificationDirectory(root);
assert(input.startsWith(path.join(root,'testcases')+path.sep)&&fs.existsSync(input),'Use a local testcases archive');
assert(output.startsWith(path.join(root,'testcases')+path.sep)&&!fs.existsSync(output),'Use a fresh testcases report directory');
fs.mkdirSync(output,{recursive:true});
const receipt=JSON.parse(fs.readFileSync(process.env.MATERIAL_SECTION_RECEIPT||path.join(path.dirname(input),'complete.json'),'utf8'));
const checks=JSON.parse(process.env.MATERIAL_SECTION_CHECKS||JSON.stringify([
  {name:'pilot',position:119,focus:[57.615,16.788,35.198],materials:[4]},
  {name:'parked',position:187,focus:[46.804,40.551,37.73],materials:[4,5,7,8]},
  {name:'resection',position:379,focus:[36.993,37.069,31.672],materials:[7,8,19]},
  {name:'closure',position:458,focus:[46.804,40.551,37.73],materials:[4,5,7,8]},
]));
assert(checks.length&&checks.every(s=>Number.isInteger(s.position)&&receipt.actions[s.position-1]?.stateAfter&&/^[a-z0-9-]+$/.test(s.name)));
const hash=file=>crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex');
const digest=bytes=>crypto.createHash('sha256').update(bytes).digest('hex');
const original=hash(input),report={input,inputSha256:original,harnessSha256:hash(__filename),windowEverVisible:false,captures:[],checks:[]};
const save=()=>fs.writeFileSync(path.join(output,'report.json'),JSON.stringify(report,null,2));
const fatal=error=>{report.error=error?.stack||String(error);save();console.error(report.error);app.exit(1);};
process.on('uncaughtException',fatal);process.on('unhandledRejection',fatal);
dialog.showErrorBox=(title,message)=>fatal(Error(title+' '+message));
if(process.platform==='darwin')app.setActivationPolicy('accessory');
app.setPath('userData',path.join(output,'hidden-profile'));
process.argv.push('--case',input,'--automation-hidden');
const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms));

if(release){
  assert(!process.env.MATERIAL_SECTION_APP_BUNDLE,'Use one declared release source');
  const manifest=path.join(root,'build-receipt.json');
  const frozen=JSON.parse(fs.readFileSync(manifest,'utf8'));
  const renderer=path.join(root,'desktop/dist/assets',frozen.rendererAsset);
  const sectionModule='src/resectionlab/surgical_material_section.py';
  assert.equal(hash(renderer),frozen.rendererAssetSHA256);
  assert.equal(hash(path.join(root,sectionModule)),frozen.files[sectionModule]);
  report.release={root,manifestSha256:hash(manifest),rendererSha256:frozen.rendererAssetSHA256,
    nativeSha256:frozen.nativeSHA256,sectionSamplerSha256:frozen.files[sectionModule]};
  app.setAppPath(path.join(root,'desktop'));
}

app.on('browser-window-created',(_event,window)=>{
  window.on('show',()=>{report.windowEverVisible=true;window.hide();});
  window.webContents.once('did-finish-load',async()=>{
    try{
      const THREE=requireDesktop('three');
      const js=code=>window.webContents.executeJavaScript(code,true);
      const wait=async(expression,seconds=180)=>{
        const deadline=Date.now()+seconds*1000;
        while(Date.now()<deadline){const value=await js(expression);if(value)return value;await delay(100);}
        throw Error('Timed out '+expression+'\n'+await js('document.body.innerText'));
      };
      const click=async title=>js(`(()=>{const b=[...document.querySelectorAll('button')].find(x=>x.textContent.trim()===${JSON.stringify(title)});if(!b||b.disabled)throw Error('Missing '+${JSON.stringify(title)});b.click();})()`);
      const selector=(label)=>`[aria-label="${label}"]`;
      const value=async(label,n)=>js(`(()=>{const el=document.querySelector(${JSON.stringify(selector(label))});Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(el,${JSON.stringify(String(n))});el.dispatchEvent(new Event('input',{bubbles:true}));el.dispatchEvent(new Event('change',{bubbles:true}));})()`);
      const ready='document.querySelector(".rl-viewer")?.dataset.surfacesPending==="0"&&!document.querySelector(".viewer-loading")';
      window.webContents.setBackgroundThrottling(false);
      window.setContentSize(1440,900);
      await js(`window.materialFrame=null;window.materialPick=null;window.materialGpu=[];
        const canvas=()=>document.querySelector('.rl-viewer canvas');
        document.addEventListener('anatomy-frame',event=>{window.materialFrame=event.detail;});
        document.addEventListener('anatomy-gpu',event=>{if(event.detail.completed){
          window.materialGpu.push(event.detail.serial);if(window.materialGpu.length>80)window.materialGpu.shift();
        }});
        new MutationObserver(()=>{const element=canvas();if(element&&!element.materialVerifier){element.materialVerifier=true;element.addEventListener('anatomy-material-section-pick',event=>{window.materialPick=event.detail;});}}).observe(document.body,{childList:true,subtree:true});
        const element=canvas();if(element){element.materialVerifier=true;element.addEventListener('anatomy-material-section-pick',event=>{window.materialPick=event.detail;});}`);
      await wait(ready,1800);
      report.graphics={featureStatus:app.getGPUFeatureStatus(),basic:await app.getGPUInfo('basic')};
      report.numericalBackend=(await js('window.resectionApi.ping()')).numericalBackend;
      if(report.release){
        assert.equal(window.webContents.getURL(),pathToFileURL(path.join(root,'desktop/dist/index.html')).href);
        assert.equal(report.numericalBackend.requested,'cpp');
        assert.equal(report.numericalBackend.selected,'cpp');
        assert.equal(report.numericalBackend.binarySha256,report.release.nativeSha256);
      }
      report.webgl=await js(`(()=>{const gl=document.querySelector('.rl-viewer canvas')?.getContext('webgl2');
        if(!gl)return null;const info=gl.getExtension('WEBGL_debug_renderer_info');return {
          renderer:gl.getParameter(info?.UNMASKED_RENDERER_WEBGL??gl.RENDERER),vendor:gl.getParameter(info?.UNMASKED_VENDOR_WEBGL??gl.VENDOR),
          version:gl.getParameter(gl.VERSION),
        };})()`);
      await click('Rehearse');
      await wait(`!!document.querySelector('[aria-label="Surgical timeline"]')&&!!window.materialFrame?.surgicalStateId`,1800);

      const paneRect=()=>js(`document.querySelector('.rl-viewer-anatomy-image').getBoundingClientRect().toJSON()`);
      const projection=frame=>new THREE.Matrix4().fromArray(frame.materialSection.worldToClip);
      const screenPoint=(matrix,rect,ras)=>{
        const ndc=new THREE.Vector3(...ras).applyMatrix4(matrix);
        return {x:rect.left+rect.width*(ndc.x+1)/2,y:rect.top+rect.height*(1-ndc.y)/2,ndc};
      };
      const vesselFraming=async(check,station,frame)=>{
        const pane=await paneRect(),matrix=projection(frame);
        const cards=await js(`Array.from(document.querySelectorAll('.operative-depth-section,.operative-source-locator-fold')).flatMap(element=>{
          const rect=element.getBoundingClientRect();
          return rect.width&&rect.height?[{element:element.className,...rect.toJSON()}]:[];
        })`);
        const target=(name,ras)=>{
          const {x,y,ndc}=screenPoint(matrix,pane,ras);
          return {name,ras,x,y,visible:ndc.z>=-1&&ndc.z<=1&&x>pane.left&&x<pane.right&&y>pane.top&&y<pane.bottom};
        };
        const witnesses=[target('bore centre',station.centre.toArray())];
        if(check.unresolvedPickRasMm)witnesses.push(target('unresolved vessel',check.unresolvedPickRasMm));
        const {across,down}=frame.materialSection.request.plane;
        const u=new THREE.Vector3(...across),v=new THREE.Vector3(...down),r=station.radius+station.wall+.32;
        for(let i=0;i<8;i++){
          const angle=i*Math.PI/4;
          witnesses.push(target('annulus margin '+i,station.centre.clone().addScaledVector(u,r*Math.cos(angle)).addScaledVector(v,r*Math.sin(angle)).toArray()));
        }
        const bounds={left:Math.min(...witnesses.map(p=>p.x))-3,right:Math.max(...witnesses.map(p=>p.x))+3,
          top:Math.min(...witnesses.map(p=>p.y))-3,bottom:Math.max(...witnesses.map(p=>p.y))+3};
        const obscuredBy=cards.filter(card=>bounds.left<card.right&&bounds.right>card.left&&bounds.top<card.bottom&&bounds.bottom>card.top);
        return {pane,cards,witnesses,bounds,obscuredBy};
      };
      const pick=async({x,y})=>js(`(()=>{
        const x=${x},y=${y},target=document.elementFromPoint(x,y);
        if(!target?.matches('.rl-viewer-anatomy-image'))return null;
        window.materialPick=null;target.dispatchEvent(new MouseEvent('dblclick',{clientX:x,clientY:y,bubbles:true}));
        return window.materialPick;
      })()`);

      const raster=async frame=>{
        const cap=frame.materialSection,request=cap.request,plane=request.plane;
        const packet=await js(`window.resectionApi.inspectMaterialSection(${JSON.stringify(request)})`);
        assert.equal(packet.status,'ready');
        for(const key of ['caseHash','sceneId','stateId','branchId','position'])assert.equal(packet[key],request[key]);
        assert.equal(packet.frameIndex,request.frameIndex??null);
        assert.deepEqual(packet.plane,plane);
        assert.deepEqual(packet.vascularCoverage,cap.vascularCoverage);
        const bytes=Buffer.from(packet.regionIdsU16LE,'base64');
        assert.equal(bytes.length,2*plane.width*plane.height);
        const sample=(x,y)=>bytes.readUInt16LE((y*plane.width+x)*2);
        const mask=packet.unresolvedVesselMaskBitsLE&&Buffer.from(packet.unresolvedVesselMaskBitsLE,'base64');
        if(mask)assert.equal(mask.length,Math.ceil(plane.width*plane.height/8));
        const unresolved=(x,y)=>{
          const i=y*plane.width+x;
          return !!(mask&&mask[i>>3]&(1<<(i&7)));
        };
        return {request,plane,sample,unresolved,maskSha256:mask?digest(mask):null,sha256:digest(bytes),coverage:packet.vascularCoverage};
      };

      const selectPixel=async(check,frame,material,keep)=>{
        const {request,plane,sample,unresolved}=material;
        const rect=await paneRect(),matrix=projection(frame);
        const candidates=[];
        for(let y=5;y<plane.height-5;y++)for(let x=5;x<plane.width-5;x++){
          const id=sample(x,y);
          if(keep?!check.materials.includes(id):id!==0||unresolved(x,y))continue;
          if([sample(x-1,y),sample(x+1,y),sample(x,y-1),sample(x,y+1)].some(other=>other!==id))continue;
          if(!keep&&![sample(x-4,y),sample(x+4,y),sample(x,y-4),sample(x,y+4)].some(other=>check.materials.includes(other)))continue;
          const ras=plane.origin.map((v,i)=>v+plane.stepMm*((x+.5)*plane.across[i]+(y+.5)*plane.down[i]));
          const {x:screenX,y:screenY,ndc}=screenPoint(matrix,rect,ras);
          if(Math.abs(ndc.x)>.70||Math.abs(ndc.y)>.70||Math.abs(ndc.z)>=1)continue;
          candidates.push({id,ras,x:screenX,y:screenY,distance:ndc.lengthSq()});
        }
        candidates.sort((a,b)=>a.distance-b.distance);
        for(const candidate of candidates.slice(0,12)){
          const hit=await pick(candidate);
          if(hit&&hit.stateId===request.stateId&&hit.point&&hit.regionId===candidate.id&&
            hit.classification!=='unresolved-vessel')return {candidate,hit};
        }
        throw Error('Could not select a '+(keep?'retained solid':'bounded transparent void')+' pixel at '+check.name);
      };

      const vesselStation=async(check,state)=>{
        const caseHash=receipt.caseHash;
        const accepted=await js(`window.resectionApi.surgicalRehearsal(${JSON.stringify({caseHash,command:'inspect',practiceHistory:'selected'})})`);
        assert.equal(accepted.view.stateId,state);
        const {vesselLumenV1:binding,operativeExposureV1:exposure}=accepted.view;
        const {mode,stationIndex,regionId,referenceBreach,sourceCentrelineSha256}=check.vesselLumen;
        const materialEntry=mode==='lateral-material',lateral=mode==='lateral'||materialEntry,intact=mode==='intact';
        if(referenceBreach)assert(materialEntry&&sourceCentrelineSha256===binding?.sourceCentrelineSha256,
          'The paired side opening belongs to another fitted source');
        const segment=binding?.segments.find(item=>{
          const eligible=intact||referenceBreach?item.continuity==='intact-modeled-lumen'&&!item.lateralBreach:
            lateral?item.lateralBreach:item.cut;
          return eligible&&(!check.vesselLumen.segmentId||item.id===check.vesselLumen.segmentId);
        });
        assert(segment,'The accepted state needs the requested source-bound vessel station');
        const exterior=new THREE.Vector3(...exposure.exteriorNormalRas).normalize();
        let station;
        if(intact||materialEntry){
          assert(Number.isInteger(regionId)&&accepted.view.scene.regions.some(r=>r.id===regionId&&r.material==='vessel'));
        }
        if(intact){
          assert(Number.isInteger(stationIndex)&&stationIndex>=0&&stationIndex+1<segment.pointsRasMm.length);
          assert(!segment.unsupportedSpans?.includes(stationIndex),'The registered station lost wall support');
          const a=new THREE.Vector3(...segment.pointsRasMm[stationIndex]),b=new THREE.Vector3(...segment.pointsRasMm[stationIndex+1]);
          const out=b.clone().sub(a).normalize(),centre=a.clone().lerp(b,.5);
          if(out.dot(exterior)<0)out.negate();
          station={part:'intact',centre,aim:centre,out,stationIndex,regionId,
            softRegionIds:accepted.view.scene.regions.filter(r=>r.material==='soft_tissue').map(r=>r.id),
            radius:THREE.MathUtils.lerp(segment.lumenRadiiMm[stationIndex],segment.lumenRadiiMm[stationIndex+1],.5)};
        }else if(lateral){
          const breach=referenceBreach??segment.lateralBreach;
          const inner=new THREE.Vector3(...breach.innerRasMm),outer=new THREE.Vector3(...breach.outerRasMm);
          assert(inner.toArray().concat(outer.toArray()).every(Number.isFinite)&&inner.distanceTo(outer)>0&&breach.openingRadiusMm>0);
          const aim=outer.clone().lerp(inner,.5);
          station={part:materialEntry?'lateral-material':'lateral',centre:materialEntry?aim:outer,aim,radius:breach.openingRadiusMm,
            depthMm:inner.distanceTo(outer),out:outer.clone().sub(inner).normalize(),sealFraction:breach.sealFraction,
            regionId,control:!!referenceBreach};
        }else{
          const at=part=>{
            const {segmentIndex:i,fraction:t}=segment.cut[part];
            const centre=new THREE.Vector3(...segment.pointsRasMm[i]).lerp(new THREE.Vector3(...segment.pointsRasMm[i+1]),t);
            const radius=THREE.MathUtils.lerp(segment.lumenRadiiMm[i],segment.lumenRadiiMm[i+1],t);
            return {part,centre,aim:centre,radius};
          };
          const before=at('before'),after=at('after');
          before.out=after.centre.clone().sub(before.centre).normalize();
          after.out=before.out.clone().negate();
          station=check.vesselLumen.rim==='after'?after:check.vesselLumen.rim==='before'?before:
            before.out.dot(exterior)>=after.out.dot(exterior)?before:after;
          station.cutGapMm=before.centre.distanceTo(after.centre);
        }
        const tilt=exterior.clone().cross(station.out).normalize();
        const ref=Math.abs(exterior.z)>.95?new THREE.Vector3(0,1,0):new THREE.Vector3(0,0,1);
        const right=ref.clone().cross(exterior).normalize();
        const azimuth=THREE.MathUtils.radToDeg(Math.atan2(right.clone().cross(tilt).dot(exterior),right.dot(tilt)));
        const angle=Math.round(Math.min(70,THREE.MathUtils.radToDeg(exterior.angleTo(station.out))));
        const angleDirection=5*Math.round(azimuth/5);
        const cameraDirection=exterior.clone().applyAxisAngle(right.clone().applyAxisAngle(exterior,THREE.MathUtils.degToRad(angleDirection)),THREE.MathUtils.degToRad(angle)).normalize();
        const screenRight=ref.clone().cross(cameraDirection).normalize();
        // Translate within the inspection plane to keep its witness away from source inset cards.
        const focus=station.centre.clone().addScaledVector(cameraDirection,intact||materialEntry?0:lateral?.025:.06)
          .addScaledVector(screenRight,2.5).toArray();
        return {...station,segmentId:segment.id,sourcePathIndex:segment.sourcePathIndex,wall:segment.wallThicknessMm,focus,angle,azimuth,
          angleDirection,sourceCentrelineSha256:binding.sourceCentrelineSha256};
      };

      const rgba=({x,y},capture)=>{
        const column=Math.round(x*capture.size.width/capture.width),row=Math.round(y*capture.size.height/capture.height);
        const i=(row*capture.size.width+column)*4,bytes=capture.bytes;
        return [bytes[i+2],bytes[i+1],bytes[i],bytes[i+3]];
      };
      const pixelWitness=async(target,frame,material,capture,ordinary)=>{
        const {plane,sample,unresolved,maskSha256,coverage}=material,origin=new THREE.Vector3(...plane.origin);
        const u=new THREE.Vector3(...plane.across),v=new THREE.Vector3(...plane.down);
        const del=target.clone().sub(origin);
        const x=Math.floor(del.dot(u)/plane.stepMm),y=Math.floor(del.dot(v)/plane.stepMm);
        assert(x>=0&&x<plane.width&&y>=0&&y<plane.height,'Vessel witness lies outside the cap raster');
        const point=origin.addScaledVector(u,(x+.5)*plane.stepMm).addScaledVector(v,(y+.5)*plane.stepMm);
        const screen=screenPoint(projection(frame),await paneRect(),point.toArray());
        const hit=await pick(screen);
        assert.equal(hit?.stateId,frame.materialSection.request.stateId,'Vessel witness lies outside the current accepted on-screen cap');
        const id=sample(x,y);
        assert.equal(hit.regionId,id,'The on-screen pick disagrees with its independent native raster sample');
        const classification=id?'solid':maskSha256?(unresolved(x,y)?'unresolved-vessel':'open'):
          coverage?.unboundVesselSamples===0?'open':'indeterminate';
        if(hit.classification)assert.equal(hit.classification,classification);
        assert.equal(hit.rgba?.[3],id?255:0,'The installed texture opacity disagrees with accepted material');
        const {x:screenX,y:screenY}=screen,colour=rgba(screen,capture),ordinaryColour=rgba(screen,ordinary);
        const error=id?Math.max(...hit.rgba.slice(0,3).map((channel,i)=>Math.abs(channel-colour[i]))):null;
        return {rasMm:point.toArray(),column:x,row:y,screen:[screenX,screenY],regionId:id,
          classification,installedRgba:hit.rgba,captureRgba:colour,ordinaryRgba:ordinaryColour,maxChannelDifference:error,hit};
      };

      const checkIntact=async(station,frame,material,capture,ordinary)=>{
        const plane=material.plane,u=new THREE.Vector3(...plane.across),v=new THREE.Vector3(...plane.down);
        const normal=u.clone().cross(v);
        const alignment=Math.abs(normal.dot(station.out));
        assert(alignment>.94,'The scope’s available tilt cannot resolve a near-transverse annulus at this station');
        assert.equal(plane.stepMm,.0625);
        const at=(radius,angle)=>station.centre.clone().addScaledVector(u,radius*Math.cos(angle)).addScaledVector(v,radius*Math.sin(angle));
        const centre=await pixelWitness(station.centre,frame,material,capture,ordinary);
        assert.equal(centre.regionId,0,'The accepted transverse section plugs the bore');
        assert.equal(centre.classification,'open','The reported bore centre has unresolved source material');
        const near=hit=>Math.abs(new THREE.Vector3(...hit.point).sub(station.centre).dot(station.out))<.25;
        assert(!centre.hit.vesselHits?.some(hit=>near(hit)&&
          (hit.mesh==='operative-vessel-lumen:'+station.segmentId||hit.mesh.startsWith('source-vessels:'))),
        'A near mesh plugs the section’s bore');
        const walls=[],surrounding=[];
        for(let i=0;i<8;i++){
          const angle=(i+.25)*Math.PI/4;
          const wall=await pixelWitness(at(station.radius+.5*station.wall,angle),frame,material,capture,ordinary);
          if(wall.regionId===station.regionId)walls.push({octant:i,...wall});
          const neighbour=await pixelWitness(at(station.radius+station.wall+.32,angle),frame,material,capture,ordinary);
          if(station.softRegionIds.includes(neighbour.regionId))surrounding.push({octant:i,...neighbour});
        }
        assert(new Set(walls.filter(wall=>wall.maxChannelDifference<=24).map(wall=>Math.floor(wall.octant/2))).size>=3,
          'Rendered screenshot does not show the exact accepted annulus across three quadrants');
        assert(surrounding.some(witness=>witness.maxChannelDifference<=24),
          'No rendered neighbouring retained material is resolved outside the ring');
        return {mode:'intact',segmentId:station.segmentId,sourcePathIndex:station.sourcePathIndex,stationIndex:station.stationIndex,
          sourceCentrelineSha256:station.sourceCentrelineSha256,centreRasMm:station.centre.toArray(),axisRas:station.out.toArray(),
          radiusMm:station.radius,wallMm:station.wall,wallProvenance:'Assumed research thickness on registered source centreline',
          regionId:station.regionId,axisFromNormalDeg:THREE.MathUtils.radToDeg(Math.acos(Math.min(1,alignment))),centre,walls,surrounding};
      };

      const checkLateralMaterial=async(station,frame,material,capture,ordinary)=>{
        const {plane}=material,u=new THREE.Vector3(...plane.across),v=new THREE.Vector3(...plane.down);
        const alignment=Math.abs(u.clone().cross(v).dot(station.out));
        assert(alignment>.94,'The accepted material plane does not face the matched side aperture');
        const centre=await pixelWitness(station.centre,frame,material,capture,ordinary);
        assert.equal(centre.regionId,station.control?station.regionId:0,'The matched wall centre has unexpected material');
        assert.equal(centre.classification,station.control?'solid':'open');
        if(station.control)assert(centre.maxChannelDifference<=24,'The intact control wall is occluded in the screenshot');
        else assert(!centre.hit.vesselHits?.some(hit=>Math.abs(new THREE.Vector3(...hit.point).sub(station.centre).dot(station.out))<station.depthMm*.75&&
          (hit.mesh==='operative-vessel-lumen:'+station.segmentId||hit.mesh.startsWith('source-vessels:'))),
        'The side channel still hits a near vessel mesh');
        const wall=[];
        for(let i=0;i<8;i++){
          const angle=(i+.25)*Math.PI/4,r=2.1*station.radius;
          const target=station.centre.clone().addScaledVector(u,r*Math.cos(angle)).addScaledVector(v,r*Math.sin(angle));
          const witness=await pixelWitness(target,frame,material,capture,ordinary);
          if(witness.regionId===station.regionId)wall.push(witness);
        }
        assert(wall.filter(witness=>witness.maxChannelDifference<=24).length>=3,
          'Retained sidewall material is occluded around the accepted channel');
        return {mode:station.part,control:station.control,segmentId:station.segmentId,sourcePathIndex:station.sourcePathIndex,
          sourceCentrelineSha256:station.sourceCentrelineSha256,centreRasMm:station.centre.toArray(),outwardRas:station.out.toArray(),
          apertureRadiusMm:station.radius,channelDepthMm:station.depthMm,wallMm:station.wall,alignment,centre,wall};
      };
      const checkVessel=async(station,frame,material,capture,ordinary)=>{
        const rect=await paneRect(),eye=new THREE.Vector3(...frame.cameraState.position),matrix=projection(frame);
        const lateral=station.part==='lateral';
        assert(eye.clone().sub(station.centre).normalize().dot(station.out)>(lateral ? .87 : .5),
          'The optical view does not face the sampled vessel opening');
        const centre=await pick(screenPoint(matrix,rect,station.aim.toArray()));
        assert(centre?.point&&centre.stateId===frame.materialSection.request.stateId,
          'The aperture ray did not reach the accepted inspection plane');
        assert.equal(centre?.regionId,0,'The accepted section plugs the aperture centre');
        const apertureSample=await pixelWitness(station.aim,frame,material,capture,ordinary);
        assert.equal(apertureSample.regionId,0,'The independent aperture sample has retained material');
        assert.equal(apertureSample.classification,'open');
        const meshName='operative-vessel-lumen:'+station.segmentId;
        const nearRim=hit=>{
          const d=new THREE.Vector3(...hit.point).sub(station.centre).dot(station.out);
          return d<.035&&d>-(lateral?station.depthMm+.035:.035);
        };
        const wallAtRim=hit=>hit.mesh===meshName&&nearRim(hit);
        assert(!centre.vesselHits?.some(hit=>nearRim(hit)&&(hit.mesh===meshName||hit.mesh.startsWith('source-vessels:'))),
          'The centre ray hits a vessel surface in the near opening');
        const u=(Math.abs(station.out.z)<.9?new THREE.Vector3(0,0,1):new THREE.Vector3(0,1,0)).cross(station.out).normalize();
        const v=station.out.clone().cross(u).normalize();
        const annulus=[];
        for(let k=0;k<8;k++){
          const a=k*Math.PI/4,r=lateral?1.65*station.radius:station.radius+.46*station.wall;
          const target=station.centre.clone().addScaledVector(u,r*Math.cos(a)).addScaledVector(v,r*Math.sin(a));
          const ray=await pick(screenPoint(matrix,rect,target.toArray()));
          if(ray?.stateId!==centre.stateId)continue;
          const hit=ray?.vesselHits?.find(wallAtRim);
          if(hit){
            const screen=screenPoint(matrix,rect,target.toArray());
            annulus.push({targetRasMm:target.toArray(),hit,captureRgba:rgba(screen,capture),ordinaryRgba:rgba(screen,ordinary)});
          }
        }
        assert(annulus.length>=3,'No resolved wall rim at the declared annular radius');
        return {segmentId:station.segmentId,sourcePathIndex:station.sourcePathIndex,sourceCentrelineSha256:station.sourceCentrelineSha256,
          cutGapMm:station.cutGapMm,channelDepthMm:station.depthMm,sealFraction:station.sealFraction,
          rim:station.part,centreRasMm:station.centre.toArray(),outwardRas:station.out.toArray(),
          radiusMm:station.radius,wallMm:station.wall,wallProvenance:'Assumed research thickness on registered source centreline',
          apertureSample,centre,annulus};
      };

      const rendered=async(width,height,state,section,check,station)=>{
        const target=check.focus??station?.focus;
        const targetReady=target&&!check.camera?.focusOffsetMm
          ? `window.materialFrame?.cameraState?.target?.every((v,i)=>Math.abs(v-${JSON.stringify(target)}[i])<.001)&&` : '';
        return wait(`innerWidth===${width}&&innerHeight===${height}&&${ready}&&${targetReady}
        window.materialFrame?.surgicalStateId===${JSON.stringify(state)}&&
        ${section?'document.querySelector(\'[data-material-section-status="ready"]\')&&window.materialFrame?.materialSection?.request.stateId===window.materialFrame?.surgicalStateId':'!window.materialFrame?.materialSection'}&&
        !window.materialFrame?.interactive&&(!window.materialFrame?.gpuTimingSupported||
        window.materialGpu.includes(window.materialFrame?.serial))&&window.materialFrame`,180);
      };
      const capture=async(file,width,height)=>{
        assert(!window.isVisible());
        await js(`new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve(true))))`);
        const image=await window.webContents.capturePage(undefined,{stayHidden:true,stayAwake:true});
        const png=image.toPNG();
        fs.writeFileSync(path.join(output,file),png);
        return {file,width,height,size:image.getSize(),bytes:image.toBitmap(),sha256:digest(png)};
      };

      for(const check of checks){
        const state=receipt.actions[check.position-1].stateAfter;
        await value('Surgical timeline',check.position);
        await wait(`${ready}&&window.materialFrame?.surgicalStateId===${JSON.stringify(state)}&&!window.materialFrame?.interactive`,1800);
        await click('Surgeon / Microscope');
        const station=check.vesselLumen?await vesselStation(check,state):null;
        if(check.focus||check.camera||station){
          await js(`document.querySelector('.surgeon-view details').open=true`);
          const focus=check.focus??station?.focus;
          if(focus){
            for(const [i,coordinate] of ['R','A','S'].entries())await value('Microscope focus '+coordinate,focus[i]);
            await click('Apply microscope focus');
          }
          if(station){
            await value('Viewing angle',station.angle);
            await value('Angle direction',station.angleDirection);
            await value('Field / magnification',12);
          }else if(check.camera){
            for(const [key,label] of [['angleDeg','Viewing angle'],['azimuthDeg','Angle direction'],
              ['workingDistanceMm','Working distance'],['fieldMm','Field / magnification'],['focusOffsetMm','Focus plane offset']]){
              if(Number.isFinite(check.camera[key]))await value(label,check.camera[key]);
            }
          }
        }
        for(const [width,height] of [[1440,900],[1050,720]]){
          window.setContentSize(width,height);
          let ordinary=null,ordinaryFrame=null;
          if(station||check.compareOrdinary){
            await click('Surgeon / Microscope');
            ordinaryFrame=await rendered(width,height,state,false,check,station);
            ordinary=await capture(check.name+'-ordinary-'+width+'x'+height+'.png',width,height);
          }
          await click('Inspection cutaway');
          const frame=await rendered(width,height,state,true,check,station);
          assert.equal(frame.materialSection.request.position,check.position);
          const taken=await capture(check.name+'-'+width+'x'+height+'.png',width,height);
          const entry={file:taken.file,sha256:taken.sha256,width,height,pngSize:taken.size,state,renderSerial:frame.serial,camera:frame.cameraState,
            gpuCompletion:frame.gpuTimingSupported?'timestamp query completed':'timestamp query unavailable',
            request:frame.materialSection.request};
          if(station?.part==='intact')entry.vesselFraming=await vesselFraming(check,station,frame);
          if(ordinary){
            for(const axis of ['position','target','up']){
              const before=ordinaryFrame.cameraState[axis],after=frame.cameraState[axis];
              assert(Math.hypot(...before.map((value,i)=>value-after[i]))<1e-9,'The ordinary and cutaway views changed the lens '+axis);
            }
            assert.equal(ordinaryFrame.sourceSignalFingerprint,frame.sourceSignalFingerprint,'The inspection changed source MRI');
            assert.deepEqual(ordinaryFrame.cursor,frame.cursor,'The inspection changed the linked source cursor');
            entry.ordinary={file:ordinary.file,sha256:ordinary.sha256,width,height,pngSize:ordinary.size,renderSerial:ordinaryFrame.serial,
              camera:ordinaryFrame.cameraState,sourceSignalFingerprint:ordinaryFrame.sourceSignalFingerprint,cursor:ordinaryFrame.cursor};
          }
          report.captures.push(entry);save();
          if(entry.vesselFraming){
            assert(entry.vesselFraming.witnesses.every(witness=>witness.visible),'A bore or unresolved-vessel witness is outside the viewport');
            assert.equal(entry.vesselFraming.obscuredBy.length,0,'A source context card obscures the bore or unresolved-vessel witness');
          }
          const material=await raster(frame);
          entry.raster={sha256:material.sha256,unresolvedVesselMaskSha256:material.maskSha256,
            coverage:material.coverage,stepMm:material.plane.stepMm};
          if(station){
            const verify=station.part==='intact'?checkIntact:station.part==='lateral-material'?checkLateralMaterial:checkVessel;
            entry.vessel=await verify(station,frame,material,taken,ordinary);
          }
          if(check.unresolvedPickRasMm){
            const target=new THREE.Vector3(...check.unresolvedPickRasMm);
            entry.unresolvedPick=await pixelWitness(target,frame,material,taken,ordinary??taken);
            assert.equal(entry.unresolvedPick.classification,'unresolved-vessel');
            assert.equal(entry.unresolvedPick.hit.classification,'unresolved-vessel');
            await wait(`Array.from(document.querySelectorAll('[role="status"]')).some(element=>element.textContent.trim()==='Vessel estimate · wall unresolved')`,5);
            const visibleLabel=await capture(check.name+'-unresolved-pick-'+width+'x'+height+'.png',width,height);
            entry.unresolvedPick.file=visibleLabel.file;
            entry.unresolvedPick.sha256=visibleLabel.sha256;
          }
          if(check.pick!==false&&width===1440){
            const solid=await selectPixel(check,frame,material,true),voidPick=await selectPixel(check,frame,material,false);
            const accepted=await js('window.materialFrame?.surgicalStateId');
            assert.equal(accepted,state);assert.equal(voidPick.hit.layer,null);
            report.checks.push({name:check.name,solid,void:voidPick,accepted});
          }
          save();
        }
      }
      assert(!report.windowEverVisible);assert.equal(hash(input),original);
      report.passed=true;save();app.exit(0);
    }catch(error){fatal(error);}
  });
});

if(process.env.MATERIAL_SECTION_APP_BUNDLE){
  const resources=path.resolve(process.env.MATERIAL_SECTION_APP_BUNDLE,'Contents/Resources');
  Object.defineProperty(process,'resourcesPath',{value:resources});
  Object.defineProperty(app,'isPackaged',{value:true});
  app.setAppPath(path.join(resources,'app.asar'));
  require(path.join(resources,'app.asar/electron/main.cjs'));
}else require(path.join(root,'desktop/electron/main.cjs'));
