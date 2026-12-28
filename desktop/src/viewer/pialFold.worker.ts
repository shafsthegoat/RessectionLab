import {foldField} from './pialAppearance.ts';
// The registered pia's fold field off the main thread (about 1.3 s for a 300 k-vertex pial mesh).
self.onmessage = (event: MessageEvent<{positions: Float32Array; normals: Float32Array; triangles: Uint32Array}>) => {
  const {positions, normals, triangles} = event.data;
  const field = foldField(positions, normals, triangles);
  (self as unknown as Worker).postMessage(field, [field.values.buffer as ArrayBuffer]);
};
