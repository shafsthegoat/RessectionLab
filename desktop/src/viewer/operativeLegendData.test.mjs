import assert from 'node:assert/strict';
import test from 'node:test';
import {operativeLegend,originalLabelLocation} from './operativeLegendData.ts';
import {applyOperativeSurface} from './operativeMaterial.ts';
import {MeshStandardMaterial} from 'three';

test('registered label identity and color distinguish the supplied target from the vascular estimate',()=>{
  const registeredAffine=[[-1,0,0,10],[0,2,0,8],[0,0,3,9],[0,0,0,1]];
  const region=(name,material,color,target=false)=>({name,material,color,target});
  const input=(layerId,provenance)=>({layerId,provenance,reviewStatus:'unreviewed',registeredAffine,sourceArray:{shape:[4,5,6]}});
  const scene={
    regions:[region('mapped target','tumor','#9863db',true),region('candidate','vessel','#e54491')],
    source:{adapter:{sourceLayers:{'mapped target':input('enhancing_target',{kind:'observed_source_annotation',method:'Released enhancement mask'}),
      candidate:input('candidate-blood-signal',{model:'experimental-T1CE'})},sourceManifest:{
      series:[{id:'post',modality:'T1CE'}],layers:[{id:'enhancing_target',label:'enhancing target',source_series:'post'},
        {id:'candidate-blood-signal',source_series:'post'}]}}}
  };
  const original=structuredClone(scene);
  const optics={operativeView:'surgeon',microscope:{tissueStyle:'operative'}};
  const [target,vessels]=operativeLegend(scene,optics);
  assert.equal(target.title,'Supplied enhancing target');
  assert.equal(target.series,'T1CE');
  assert.equal(target.sourceColor,'#9863db');
  assert.notEqual(target.sourceColor,target.fieldColor);
  assert.equal(vessels.title,'vessel estimate');
  assert.equal(vessels.model,'experimental-T1CE');
  assert.equal(vessels.fieldColor,'#ac6579');
  assert.equal(vessels.sourceColor,'#e54491');
  for(const [i,row] of [target,vessels].entries()){
    const material=new MeshStandardMaterial({color:row.sourceColor});
    applyOperativeSurface(material,scene.regions[i].material,optics);
    assert.equal('#'+material.color.getHexString(),row.fieldColor);
    material.dispose();
  }
  assert.deepEqual(originalLabelLocation(target,[8,10,18]),{point:[2,1,3],within:true});
  assert.equal(originalLabelLocation(vessels,[100,22,22]).within,false);
  assert.deepEqual(scene,original);
  const sourceStyle=operativeLegend(scene,{operativeView:'surgeon',microscope:{tissueStyle:'labels'}});
  assert.equal(sourceStyle[1].fieldColor,sourceStyle[1].sourceColor);
});
test('a swatch is the colour its surface is drawn with: the case layer kind, not the engine material class',()=>{
  // name, engine material, case layer kind
  const rows=[['Tumour rim','tumor','tumor'],['Vein','vessel','vein'],['Artery','vessel','artery'],['Cerebral cortex','soft_tissue','grayMatter'],['Dura (assumed)','membrane','dura']];
  const scene={regions:rows.map(([name,material])=>({name,material,color:'#123456',target:false}))};
  const layers=rows.map(([name,,kind])=>({name,kind}));
  const optics={operativeView:'surgeon',microscope:{tissueStyle:'operative'}};
  const legend=operativeLegend(scene,optics,layers);
  for(const [i,row] of legend.entries()){
    const material=new MeshStandardMaterial({color:'#123456'});
    applyOperativeSurface(material,layers[i].kind,optics);
    assert.equal(row.fieldColor,'#'+material.color.getHexString(),row.name);
    material.dispose();
  }
  assert.notEqual(legend[1].fieldColor,legend[2].fieldColor,'a vein and an artery are told apart');
  // A declared display kind is what is drawn; a region without a case layer keeps its material class.
  const [shown,bare]=operativeLegend({regions:scene.regions.slice(1,3)},optics,[{name:'Vein',kind:'vein',displayKind:'artery'}]);
  assert.equal(shown.fieldColor,legend[2].fieldColor);assert.equal(bare.fieldColor,'#ac6579');
});
test('unmapped tissue has no attributed patient method, source voxel or provenance',()=>{
  const [row]=operativeLegend({regions:[{name:'phantom insert',material:'tumor',color:'#ffffff',target:true}]},{});
  assert.equal(row.method,undefined);assert.equal(row.layerId,undefined);
  assert.equal(originalLabelLocation(row,[0,0,0]),null);
});
