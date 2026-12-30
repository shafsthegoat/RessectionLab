// The Sandbox's unassisted display: no label reaches the settings the viewer draws from, the readings or the panel; the assisted display keeps them.
import test,{before,after} from 'node:test';
import assert from 'node:assert/strict';
import * as React from 'react';
import {mkdtemp,mkdir,rm} from 'node:fs/promises';
import {createServer} from 'vite';
import {fileURLToPath} from 'node:url';
import path from 'node:path';
import {renderToStaticMarkup} from 'react-dom/server';
let server,cache,mode,Hud,Choice,Panel,tissue,classes;
before(async()=>{
  const output=fileURLToPath(new URL('../../testcases/outputs/field-display/',import.meta.url));await mkdir(output,{recursive:true});cache=await mkdtemp(path.join(output,'test-vite-'));
  server=await createServer({root:fileURLToPath(new URL('../',import.meta.url)),cacheDir:cache,logLevel:'error',optimizeDeps:{noDiscovery:true,include:[]},server:{middlewareMode:true,hmr:false,ws:false},appType:'custom'});
  mode=await server.ssrLoadModule('/src/field-display.ts');
  ({PracticeHud:Hud}=await server.ssrLoadModule('/src/viewer/PracticeHud.tsx'));
  ({SurgicalPanel:Panel,FieldDisplayChoice:Choice}=await server.ssrLoadModule('/src/SurgicalPanel.tsx'));
  tissue=await server.ssrLoadModule('/src/viewer/scanTissue.ts');
  classes=await server.ssrLoadModule('/src/viewer/cavityTissue.ts');
});
after(async()=>{await server?.close();if(cache)await rm(cache,{recursive:true,force:true});});
const forbidden=/tumou?r|lesion|glioma|residual|target|cortex|white matter|gr[ae]y matter/i;
const layers=[{name:'Tumour rim',kind:'tumor',color:'#ff0000'},{name:'Cerebral cortex',kind:'soft_tissue',displayKind:'grayMatter',color:'#00ff00'},
  {name:'White matter',kind:'soft_tissue',displayKind:'whiteMatter',color:'#0000ff'},{name:'Vein',kind:'vein',color:'#123456'},{name:'Skull',kind:'bone',color:'#654321'}];

test('the Sandbox opens unassisted, other workspaces keep their labels, and every change is recorded',()=>{
  assert.equal(mode.unassisted(),false,'outside the Sandbox the labelled display applies');
  mode.showSandboxField(true);
  assert.equal(mode.unassisted(),true);
  mode.chooseFieldDisplay('assisted');assert.equal(mode.unassisted(),false);
  mode.chooseFieldDisplay('unassisted');mode.showSandboxField(false);
  assert.equal(mode.unassisted(),false);
  assert.deepEqual(mode.fieldDisplayHistory().map(row=>row.display),['unassisted','assisted','unassisted','outside-sandbox']);
  assert.ok(mode.fieldDisplayHistory().every(row=>Number.isFinite(Date.parse(row.at))));
  assert.deepEqual(globalThis.__rlFieldDisplay,{display:'outside-sandbox',history:mode.fieldDisplayHistory()});
});

test('unassisted settings give every parenchymal label one colour, hide and cut nothing, and leave the assisted choices stored',()=>{
  const stored={layerOpacity:{'Cerebral cortex':.1},layerColor:{'Tumour rim':'#ff00ff'},clipping:{axis:'x',value:0,enabled:true},obliqueClip:{enabled:true,normal:[0,0,1],offset:0},
    volumeRendering:{enabled:true,isolateLabels:true},operativeView:'surgeon',contrast:1.2,
    microscope:{target:[0,0,0],outward:[0,0,1],angleDeg:0,azimuthDeg:0,workingDistanceMm:200,fieldMm:40,focusOffsetMm:0,light:2,tissueStyle:'labels',inspectionTransparency:true,inspectionCutaway:true}};
  const shown=mode.unassistedSettings(stored,layers);
  assert.equal(new Set(['Tumour rim','Cerebral cortex','White matter'].map(name=>shown.layerColor[name])).size,1);
  assert.equal(shown.layerColor.Vein,undefined);assert.equal(shown.layerColor.Skull,undefined);
  assert.ok(Object.values(shown.layerOpacity).every(v=>v===1));
  assert.equal(shown.clipping,undefined);assert.equal(shown.obliqueClip,undefined);
  assert.equal(shown.volumeRendering.enabled,false);assert.equal(shown.volumeRendering.isolateLabels,false);
  assert.deepEqual([shown.microscope.tissueStyle,shown.microscope.inspectionTransparency,shown.microscope.inspectionCutaway],['operative',false,false]);
  // A change made while unassisted (a zoomed microscope) keeps what the user had chosen for the assisted display.
  const kept=mode.keepAssistedChoices({...shown,contrast:.8,microscope:{...shown.microscope,fieldMm:25}},stored);
  assert.deepEqual(kept,{...stored,contrast:.8,microscope:{...stored.microscope,fieldMm:25},resultInspection:undefined,clipBox:undefined,sourcedVesselContext:undefined});
});

test('the pointer reads a position: no label and no distance to one',()=>{
  const lines=[{key:'nav',tone:'navigation',text:'Navigation · tip on Tumour rim · preoperative image shows Tumour rim · 0.0 mm to nearest preoperative tumour voxel centre'},
    {key:'nav-truth',tone:'truth',text:'tumour actually 1 mm away'},{key:'map',tone:'unknown',text:'preoperative CST (left) 4 mm from registered site'},
    {key:'bleed',tone:'bleeding',text:'modelled tumour-bed ooze'},{key:'suction-grip-left',tone:'suction',text:'Simulated left suction · grip engaged'}];
  const shown=mode.unassistedReadings(lines,{reportedImageRasMm:[1.04,-2,3],registration:{declaredTargetErrorRmsMm:1.5}});
  assert.deepEqual(shown.map(line=>line.key),['nav','map','suction-grip-left']);
  assert.equal(shown[0].text,'Navigation · RAS 1.0 / -2.0 / 3.0 mm · declared registration RMS 1.5 mm · uncompensated for shift');
  assert.ok(shown.every(line=>!forbidden.test(line.text)));
});

test('the status chip says nothing of what is left, and the assisted one still does',()=>{
  const view={stateId:'s',metrics:{elapsedSeconds:65},slots:{right:{instrument:'cusa',active:false,inserted:true}},removed:[],observations:[]};
  const hud=unassisted=>renderToStaticMarkup(React.createElement(Hud,{view,interaction:{practiceHud:{episodeId:'e',originalTargetVolumeMm3:10},selectedSlot:'right'},unassisted}));
  assert.doesNotMatch(hud(true),forbidden);assert.match(hud(true),/1:05/);
  assert.match(hud(false),/Residual UNKNOWN/);
});

test('the choice is one labelled control, unassisted first',()=>{
  mode.chooseFieldDisplay('unassisted');
  const markup=renderToStaticMarkup(React.createElement(Choice));
  assert.match(markup,/<legend>Tissue labels<\/legend>/);
  assert.match(markup,/checked="" value="unassisted"\/>Unassisted.*value="assisted"\/>Assisted/s);
});

test('equal scan brightness gives equal tissue colour; the assisted tints of tumour and cortex stay apart',()=>{
  const srgb=v=>v.map(c=>255*(c<=.0031308?12.92*c:1.055*Math.min(1,c)**(1/2.4)-.055)),distance=(a,b)=>Math.hypot(...a.map((v,i)=>v-b[i]));
  for(let level=0;level<=1;level+=.05){
    const [white,grey,dark]=tissue.scanTissueWeights(level);
    assert.ok(Math.abs(white+grey+dark-1)<1e-9&&[white,grey,dark].every(v=>v>=0));
    // Continuous: a brightness step a scan can barely resolve (2 % of the window) never draws an edge.
    assert.ok(distance(srgb(tissue.scanTissueAlbedo(level)),srgb(tissue.scanTissueAlbedo(Math.min(1,level+.02))))<10);
  }
  assert.ok(distance(srgb(tissue.scanTissueAlbedo(.24)),srgb(tissue.scanTissueAlbedo(.73)))>40,'cortex and white matter brightness look different');
  const hex=h=>[1,3,5].map(i=>parseInt(h.slice(i,i+2),16));
  assert.ok(distance(hex(classes.WALL_TISSUE_SRGB.rim),hex(classes.WALL_TISSUE_SRGB.grey))>40,'the assisted display still tints tumour');
});

test('engine sentences and contacts name bone, dura, vessels and instruments; every parenchymal region is brain, met once',()=>{
  const said=mode.unassistedWords(layers);
  assert.equal(said('blocked by Tumour rim and Skull near the estimated vein; Cerebral cortex is 1 mm away'),'blocked by brain and Skull near the estimated vein; brain is 1 mm away');
  assert.equal(said(null),null);
  assert.deepEqual(mode.unassistedNames(['Tumour rim','Vein','White matter'],layers),['brain','Vein']);
  const contact=(what,kind,depthMm,part)=>({what,kind,depthMm,part,samples:1});
  assert.deepEqual(mode.unassistedContacts([contact('Cerebral cortex','soft',.4,'tip'),contact('Tumour rim','soft',1.2,'tip'),contact('White matter','soft',.2,'shaft'),contact('Skull','stiff',0,'shaft'),contact('bipolar','tool',0,'tip')],layers)
    .map(c=>[c.what,c.part,c.depthMm]),[['brain','tip',1.2],['brain','shaft',.2],['Skull','shaft',0],['bipolar','tip',0]]);
});

test('the panel of an intact head: unassisted it names no label and no plan, assisted it keeps both',()=>{
  const hand={position:[0,0,-5],quaternion:[0,0,0,1],parameters:{},instrument:'scalpel',inserted:true,active:false,grip:[]};
  const body={cells:[],status:'attached',cutCount:0,edgeCount:172,seamEdges:[],closedAnchors:[],anchorsMm:[],gripMm:[1,2,3],angleRad:0,heldBy:null};
  const view={stateId:'s',steppingModelV1:{revision:3,worldClockHz:40},scene:{sceneId:'scene',shape:[2,2,2],resolutionMm:[1,1,1],affine:[[1,0,0,0],[0,1,0,0],[0,0,1,0],[0,0,0,1]],
      regions:layers.map((layer,id)=>({id,name:layer.name,color:layer.color,material:'soft_tissue'})),approximations:[],environment:{target:{initialVolumeMm3:10}}},
    catalog:[{id:'scalpel',name:'Scalpel',category:'Cutting',effect:'incise',materials:['scalp','tumor'],radiusMm:1}],slots:{left:hand,right:hand},metrics:{elapsedSeconds:0,targetRemovedMm3:0,nonTargetRemovedMm3:0},
    removed:[],moved:[],cuts:[],contact:[],thermal:{},fluid:{},history:[],operativeExposureV1:{bodies:{scalp:body,bone:body,dura:body},objects:[],complete:false,accessOpen:false}};
  const nothing=()=>null,c={view,result:{caseHash:'case',branchId:'episode',branches:[{id:'episode',steps:3}],position:3,view,outcome:null,
      practiceEpisode:{episodeId:'episode',parent:{branchId:'main',position:3,stateId:'start',checkpointSeal:'seal'}}},preview:null,slot:'right',pose:hand,path:[],parameters:{},pending:false,mode:'navigate',error:null,
    episodeAvailable:true,episode:{episodeId:'episode',message:null,behind:false,last:null,paused:false,simulatedS:4},episodeHand:nothing,selectSlot(){},setParameters(){},
    sandbox:{active:true,mode:'operate',baselineRetained:true,intent:'run',status:{run:'running',text:'Running',clock:'4 s'},clockS:4,toolChanges:{},handNote:nothing,stoppedOn:nothing,workingSpaceAt:nothing,
      spaceAskable:()=>false,nextNoteFadeMs:nothing,handState:nothing,placedInstrument:nothing,applying:()=>false,practiceResumed:()=>false,layers}};
  const start={stage:'intact_opening_planned',kind:'intact',label:'Intact head · opening planned, not performed · 0 opening actions',planLine:'Planned, not done: scalp incision, burr hole, bone flap and dural opening (bone flap Ø 48 mm).'};
  const world={options:[],start,opening:null,error:null,onSwitch(){}};
  const shown=display=>{mode.chooseFieldDisplay(display);
    return renderToStaticMarkup(React.createElement(Panel,{c,available:true,sandbox:true,preparedEntry:true,start,world,onFixture(){},onFrameField(){},anatomyControls:React.createElement('b',null,'Tumour rim')}));};
  const plain=shown('unassisted'),labelled=shown('assisted');mode.chooseFieldDisplay('unassisted');
  assert.match(plain,/Started from an intact head/);assert.match(plain,/UNKNOWN/);
  assert.doesNotMatch(plain.replace(/neither a label nor a planned opening is shown/,''),/planned|perimeter|48 mm|172|landmark/i);
  assert.doesNotMatch(plain,forbidden);assert.doesNotMatch(plain,/Frame operative field|compatible:/);
  for(const words of [/Planned, not done/,/0 of 172 perimeter/,/Tumour rim/,/Frame operative field/])assert.match(labelled,words);
});

test('an intact head opens unassisted on the whole head and the middle of the scan: neither tells where the plan or the label is',async()=>{
  const optics=await server.ssrLoadModule('/src/viewer/microscope.ts');
  const affine=[[1,0,0,-50],[0,1,0,-60],[0,0,1,-70],[0,0,0,1]],source={shape:[101,121,141],affine,frame:'RAS+'},box=[[-45,-55,-65],[45,55,65]];
  assert.deepEqual([...mode.scanCentre(source)],[0,0,0]);
  const hand={position:[80,0,40],quaternion:[0,.6,0,.8],inserted:false};
  const view=normal=>({scene:{shape:[40,40,40],affine,regions:[]},slots:{right:hand},operativeExposureV1:{exteriorNormalRas:normal,bodies:{scalp:{cells:[1]},bone:{cells:[]},dura:{cells:[2]}}}});
  const right=view([.9,.1,.42]),left=view([-.9,.3,.3]),camera=v=>optics.exposureOverviewCamera(v,34,1,source,box,true);
  assert.deepEqual(camera(right),camera(left));assert.deepEqual(camera(right).target.map(n=>n+0),[0,0,0]);
  assert.notDeepEqual(optics.exposureOverviewCamera(right,34,1,source,box),optics.exposureOverviewCamera(left,34,1,source,box),'the assisted view faces the planned opening');
  const settings={operativeView:undefined,camera:camera(right)},scope=v=>optics.defaultSurgeonView(v,settings,[9,9,9],true).microscope;
  assert.deepEqual(scope(right),scope(left));assert.notDeepEqual(scope(right).target,[9,9,9]);
});

test('uncut surfaces: unassisted every parenchymal label has one colour, gloss and finish; assisted they differ',async()=>{
  const {applyOperativeSurface}=await server.ssrLoadModule('/src/viewer/operativeMaterial.ts'),{MeshStandardMaterial,Vector3}=await server.ssrLoadModule('/node_modules/three/build/three.module.js');
  const look=kind=>{const material=new MeshStandardMaterial();material.userData={lesionGrain:new Vector3(9,9,9),wetFilm:{value:0,strength:0}};
    applyOperativeSurface(material,kind,{operativeView:'surgeon',microscope:{}});return [material.color.getHexString(),material.roughness];};
  mode.chooseFieldDisplay('unassisted');mode.showSandboxField(true);
  const plain=['grayMatter','whiteMatter','tract','tumor'].map(look),vein=look('vein');
  mode.chooseFieldDisplay('assisted');const labelled=['grayMatter','whiteMatter'].map(look),blue=look('vein');
  mode.chooseFieldDisplay('unassisted');mode.showSandboxField(false);
  for(const one of plain)assert.deepEqual(one,plain[0]);
  assert.notDeepEqual(labelled[0],labelled[1]);assert.notDeepEqual(vein,blue);
});

test('the operative clock advances while anatomy stays committed and ignores a different episode',()=>{
  const view={stateId:'fixed',episodeDisplay:{episodeId:'current',elapsedSeconds:1756,stale:[],hands:{}},
    metrics:{elapsedSeconds:0},slots:{right:{instrument:'cranial_drill',active:false,inserted:true}},removed:[],observations:[]};
  const read=episodeId=>renderToStaticMarkup(React.createElement(Hud,{view,liveClock:{episodeId,elapsedSeconds:1831},
    interaction:{practiceHud:{episodeId:'current',originalTargetVolumeMm3:10},selectedSlot:'right'},unassisted:true}));
  assert.match(read('current'),/>30:31</);
  assert.match(read('previous'),/>29:16</);
  assert.equal(view.episodeDisplay.elapsedSeconds,1756);
});

test('a labelled lesion without a prepared brain surface: the unassisted field is withheld, and the record does not call it unassisted',()=>{
  const brain={kind:'soft_tissue',displayKind:'grayMatter'},lesion={kind:'tumor',displayKind:'tumor'};
  assert.equal(mode.unassistedWithheld([brain,lesion],false),true);
  assert.equal(mode.unassistedWithheld([brain,lesion],true),false,'with the pia the lesion layer is simply not drawn');
  assert.equal(mode.unassistedWithheld([brain],false),false,'nothing to give away');
  const now=()=>globalThis.__rlFieldDisplay.display;
  mode.chooseFieldDisplay('unassisted');mode.showSandboxField(true);assert.equal(now(),'unassisted');
  mode.withholdUnassisted(true);assert.equal(now(),'withheld');assert.equal(mode.unassisted(),true,'no label comes back while it is withheld');
  mode.chooseFieldDisplay('assisted');assert.equal(now(),'assisted');
  mode.chooseFieldDisplay('unassisted');mode.withholdUnassisted(false);assert.equal(now(),'unassisted');
  mode.showSandboxField(false);
});
