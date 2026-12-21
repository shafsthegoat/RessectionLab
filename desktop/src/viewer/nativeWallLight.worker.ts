import {TissueClassField,finishProbes} from './cavityTissue.ts';
import type {MaterialBandInit} from './materialBoundaryCore.ts';
import type {LightJob} from './nativeWallLight.ts';

let field:TissueClassField;
self.onmessage=({data}:MessageEvent<Pick<MaterialBandInit,'shape'|'labels'|'regions'>|LightJob>)=>{
  if('shape' in data){
    field=new TissueClassField(data.labels,data.shape,data.regions);
    return;
  }
  const start=performance.now(),{key,seq,samples,count}=data;
  const {tint,tissue}=finishProbes(field,samples,count,data.pooled);
  self.postMessage({key,seq,tint,tissue,ms:performance.now()-start},
    {transfer:data.pooled?[tint.buffer]:[tint.buffer,tissue.buffer]});
};
