import {nativeRayBlocks} from './nativeRayBlocks.ts';

self.onmessage=({data}:MessageEvent<{position:Float32Array;index:Uint32Array|Uint16Array|null}>)=>{
  const boxes=nativeRayBlocks(data.position,data.index);
  (self as unknown as Worker).postMessage(boxes,[boxes.buffer as ArrayBuffer]);
};
