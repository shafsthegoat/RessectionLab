import {inspectionSite, type InspectionGeometry} from './cutInspection.ts';
import {inspectCutMicroscope} from './microscope.ts';
import type {Point3} from './coordinates.ts';
import type {MicroscopeSettings} from './workspaceSettings';

type Request = {id: number; geometry: InspectionGeometry; near: Point3 | null; microscope: MicroscopeSettings; from: Point3; aspect: number};
self.onmessage = ({data}: MessageEvent<Request>) => {
  const {id, geometry, near, microscope, from, aspect} = data;
  const site = inspectionSite(geometry, near);
  self.postMessage({id, found: site && inspectCutMicroscope(site, microscope, from, aspect)});
};
