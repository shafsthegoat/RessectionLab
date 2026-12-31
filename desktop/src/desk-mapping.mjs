import {Matrix4, Quaternion, Vector3} from 'three';

// Used by both the live page and the Node hand report. Freeze the calibrated
// pose and the camera's right, up and viewer-facing axes at the neutral take.
export function deskMapping(take, anchor, view) {
  const axes = new Matrix4().lookAt(new Vector3(...view.position), new Vector3(...view.target), new Vector3(...view.up));
  const basis = new Quaternion().setFromRotationMatrix(axes).normalize();
  const inverse = basis.clone().invert();
  const origin = new Vector3(...take.position), tip = new Vector3(...anchor.position);
  const neutral = new Quaternion(...take.quaternion).normalize().invert();
  const tool = new Quaternion(...anchor.quaternion).normalize();
  const scale = take.scale ?? 3;
  function point(position) {
    return new Vector3(...position).sub(origin).divideScalar(scale).applyQuaternion(basis).add(tip).toArray();
  }
  function pose(sample) {
    // Change the axes of the relative rotation. Only translation is scaled.
    const delta = new Quaternion(...sample.quaternion).normalize().multiply(neutral);
    const quaternion = delta.premultiply(basis).multiply(inverse).multiply(tool).normalize().toArray();
    return {position:point(sample.position), quaternion};
  }
  return {point, pose};
}
