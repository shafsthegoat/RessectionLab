import * as THREE from 'three';
/** Uncompressed buffer/attachment estimates; excludes driver/program overhead,
 * default-framebuffer MSAA storage and allocation granularity. Resource counts
 * are reported separately and are never converted into memory bytes. */
export class GeometryByteCounter {
  // Every read visits the current attributes and counts their current sizes.
  // A generation tag deduplicates uploads within this read without retaining
  // the geometries or allocating a Set for every instrumented frame.
  private readonly seen=new WeakMap<THREE.BufferAttribute|THREE.InterleavedBuffer,number>();
  private generation=0;
  bytes=0;
  reset(){this.generation++;this.bytes=0;}
  private count(attribute:THREE.BufferAttribute|THREE.InterleavedBufferAttribute|null){
    if(!attribute)return;
    const buffer=attribute instanceof THREE.InterleavedBufferAttribute?attribute.data:attribute;
    if(this.seen.get(buffer)===this.generation)return;
    this.seen.set(buffer,this.generation);
    this.bytes+=buffer.array.byteLength;
  }
  add(geometry:THREE.BufferGeometry){
    this.count(geometry.index);
    for(const name in geometry.attributes)if(Object.hasOwn(geometry.attributes,name))this.count(geometry.attributes[name]);
  }
}
export function geometryBufferBytes(geometries:Iterable<THREE.BufferGeometry>):number {
  const counter=new GeometryByteCounter();
  for(const geometry of geometries)counter.add(geometry);
  return counter.bytes;
}
export function renderTargetBytes(target:THREE.WebGLRenderTarget):number {
  const bytes=(type:THREE.TextureDataType)=>type===THREE.FloatType||type===THREE.UnsignedIntType||type===THREE.UnsignedInt248Type?4:type===THREE.HalfFloatType||type===THREE.UnsignedShortType?2:1;
  const channels=(format:number)=>format===THREE.RedFormat?1:format===THREE.RGFormat?2:format===THREE.RGBFormat?3:4;
  const color=target.textures.reduce((sum,texture)=>sum+bytes(texture.type)*channels(texture.format),0);
  const depth=target.depthBuffer?(target.depthTexture?bytes(target.depthTexture.type):4):0;
  // Multisampled targets may keep both the resolved texture and per-sample
  // attachments, depending on the driver's multisample-to-texture support.
  return target.width*target.height*(color+depth)*(1+target.samples);
}
