// The navigation pointer in the live Sandbox: what of a reading reaches the page, where the linked slices go, and that looking at a scan drops nothing.
import assert from 'node:assert/strict';
import {test} from 'node:test';
import {PointerFollower,pointerReading,pointerText} from '../src/pointer-reading.ts';
import {decodeEpisodeInputEffects} from '../src/surgical-episode.ts';
import {effectNote,handCardModel} from '../src/sandbox.ts';
import {unassistedReadings} from '../src/field-display.ts';
import {inverseAffine,transformPoint,volumeBounds,clampCursor} from '../src/viewer/coordinates.ts';
import {patientSliceNavigation} from '../src/viewer/sliceNavigation.ts';
import {handsSteer,keepHands,scrubberValue} from '../src/viewer/paneHands.ts';

const at=[12.34,-7.06,81.5],raw={kind:'navigation',probe:'navigation_pointer',reportedImageRasMm:at,imageRegion:{regionId:7,name:'PRIVATE REGION',material:'soft_tissue'},
  registration:{declaredTargetErrorRmsMm:2,evidenceClass:'assumed-research'},distanceToPlannedTumourMm:4.321,nearestPlannedTumourImageRasMm:[1.111,2.222,3.333],
  shiftCompensation:'none: preoperative image only',tipRasMm:[11.111,-6.666,80.888],contact:true,contactClasses:2,cells:[99]};
const row=(more={})=>decodeEpisodeInputEffects({revision:9,effects:[{inputSeq:4,slot:'right',status:'accepted',operation:'apply',readout:raw,...more}]})[0];

test('a reading reaches the page as the reported position, the declared error and the touch, and nothing else',()=>{
  const effect=row();
  assert.deepEqual(effect.pointer,{reportedImageRasMm:at,registrationRmsMm:2,contact:true});
  // The scan's region there, the planned tumour and the true tip stay behind: no later code of the page can print them.
  for(const word of ['PRIVATE','4.321','1.111','2.222','11.111','readout','imageRegion','Tumour'])assert.ok(!JSON.stringify(effect).includes(word),word);
  assert.equal(pointerReading(null),null);assert.equal(pointerReading({kind:'model-estimate'}),null);
  assert.deepEqual(row({readout:{kind:'model-estimate',result:'unknown'}}).readout,{kind:'model-estimate',result:'unknown'},'a stimulator keeps its own');
  assert.throws(()=>row({readout:{...raw,reportedImageRasMm:[1,2]}}),/navigation reading/);
});

test('the card says the reported position, its declared error and that shift is not compensated',()=>{
  const text='Navigation · RAS 12.3 / -7.1 / 81.5 mm · declared registration RMS 2.0 mm · uncompensated for shift';
  assert.equal(pointerText(row().pointer),text);
  assert.equal(effectNote(row(),{effect:'navigate'}),null,'not "nothing measurable changed"');
  const card={slot:'right',tool:'Navigation pointer',inserted:true,active:false,holding:null,progress:null,stopped:null,depth:'Touching',effect:null,selected:true};
  assert.deepEqual(handCardModel({...card,navigation:text}).lines,[{kind:'navigation',text},{kind:'depth',text:'Touching'}]);
  assert.deepEqual(handCardModel({...card,navigation:null}).lines,[{kind:'depth',text:'Touching'}]);
  assert.equal(unassistedReadings([{key:'nav',tone:'navigation',text:'PRIVATE'}],{reportedImageRasMm:at,registration:{declaredTargetErrorRmsMm:2}})[0].text,text,'one wording');
});

test('the slices follow the newest reading, and stay where the user puts them while the pointer rests',t=>{
  t.mock.timers.enable({apis:['setTimeout']});
  const shown=[],follow=new PointerFollower(r=>shown.push(r)),say=(x,press=null)=>follow.take('right',{reportedImageRasMm:[x,0,0],registrationRmsMm:2,contact:true},press);
  say(1);assert.deepEqual(shown.map(r=>[r.index,r.reportedImageRasMm[0]]),[[1,1]],'at once');
  say(2);say(3);assert.equal(shown.length,1);
  t.mock.timers.tick(100);assert.deepEqual(shown.map(r=>r.reportedImageRasMm[0]),[1,3],'the newest, not each');
  t.mock.timers.tick(500);for(let i=0;i<40;i++)say(3.01);t.mock.timers.tick(500);
  assert.equal(shown.length,2,'a pointer at rest is one reading');
  say(3,1);assert.equal(shown.length,3,'asked anew at the same place');
  for(let i=0;i<40;i++)say(3,1);t.mock.timers.tick(500);assert.equal(shown.length,3,'and held there');
  say(4,1);say(5,1);follow.clear();t.mock.timers.tick(500);assert.equal(shown.length,4,'nothing of a session that is over');
});

test('each pane shows the slice of the reported position, within one voxel',()=>{
  // The source grid of the PTNT_9458 start (1.2 mm), and an oblique one.
  const angle=.2,c=Math.cos(angle),s=Math.sin(angle);
  for(const [affine,shape] of [[[[1.2,0,0,-104.219],[0,1.2,0,-127.794],[0,0,1.2,-129.964],[0,0,0,1]],[173,222,219]],[[[c,-s,0,-80],[s,c,0,-90],[0,0,2,-60],[0,0,0,1]],[160,180,70]]]){
    const inverse=inverseAffine(affine),bounds=volumeBounds(shape,affine);
    for(const point of [[12.34,-7.06,40.5],[-30.2,25.9,3.3],[4.7,9.9,61.6]]){
      const cursor=clampCursor(point,bounds),voxel=transformPoint(inverse,cursor);
      assert.deepEqual(cursor,point,'inside the scan the crosshair is the reported position itself');
      for(const [plane,axis] of [['sagittal',0],['coronal',1],['axial',2]]){
        const nav=patientSliceNavigation(affine,inverse,shape,cursor,plane),shown=bounds[0][axis]+(nav.index-1)/(nav.count-1)*(bounds[1][axis]-bounds[0][axis]);
        assert.ok(Math.abs(nav.value-point[axis])<1e-6);
        assert.ok(Math.abs(shown-point[axis])<=nav.step,`${plane}: slice ${nav.index} of ${nav.count} is ${shown}, the pointer ${point[axis]}`);
        if(affine[0][1]===0)assert.ok(Math.abs(nav.index-1-voxel[axis])<=.5+1e-6,'and the voxel it is in');
      }
    }
  }
});

test('a press in a pane keeps the keyboard with the hands only while they steer',()=>{
  const was=globalThis.document;
  try{
    for(const steering of [true,false]){
      globalThis.document={querySelector:selector=>selector==='[data-operative-steering]'&&steering?{}:null};
      let prevented=0;keepHands({preventDefault:()=>prevented++});
      assert.equal(handsSteer(),steering);assert.equal(prevented,steering?1:0);
    }
  }finally{globalThis.document=was;}
  const track={top:100,bottom:328};
  assert.equal(scrubberValue(track,114,-50,50),50);assert.equal(scrubberValue(track,314,-50,50),-50);assert.equal(scrubberValue(track,214,-50,50),0);
  assert.equal(scrubberValue(track,0,-50,50),50);assert.equal(scrubberValue({top:0,bottom:10},5,-50,50),-50);
});
