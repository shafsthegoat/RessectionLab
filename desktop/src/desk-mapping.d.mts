import type {SurgicalPose} from './surgical-types';
import type {Point3} from './viewer/coordinates';
import type {ViewerCameraState} from './viewer/workspaceSettings';

export function deskMapping(take: SurgicalPose & {scale?: number}, anchor: SurgicalPose, view: ViewerCameraState): {
  point(position: Point3): Point3;
  pose(sample: SurgicalPose): SurgicalPose;
};
