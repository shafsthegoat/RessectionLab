import {useEffect, useMemo, useState} from 'react';
import {Ruler} from 'lucide-react';
import type {Affine, Point3, SlicePlane} from './coordinates';
import {mprPixel, type MprView, type SliceFraming} from './mprFraming';
import {measureClick, measuredPoints, measureText, type PaneMeasure} from './paneMeasure';

/** One measurement at a time, in one pane. `framing` is the workspace's own with that pane magnified: the stored framing, the slice and the crosshair are not
 * touched, so the pane comes back as it was. */
export function usePaneMeasure(stored: SliceFraming, cursor: Point3, source: unknown) {
  const [measure, setMeasure] = useState<PaneMeasure | null>(null), plane = measure?.plane;
  useEffect(() => setMeasure(null), [source]);
  // Discard both ends even if the reader later returns to this exact slice.
  const clear = () => setMeasure(previous => previous?.points.length ? {...previous, points: []} : previous);
  useEffect(clear, [cursor[0], cursor[1], cursor[2]]);
  const framing = useMemo<SliceFraming>(() => ({fit: stored.fit, zoom: stored.zoom, ...(plane && {magnified: {plane, centre: cursor}})}),
    [plane, stored.fit, stored.zoom, ...(plane ? cursor : [0, 0, 0])]);
  return {framing, plane, clear, points: measuredPoints(measure, cursor),
    toggle: (at: SlicePlane) => setMeasure(plane === at ? null : {plane: at, at: cursor, points: []}),
    /** A press at a point of the measured pane sets an end. */
    press: (at: SlicePlane, point: Point3) => { if (measure && plane === at) setMeasure(measureClick(measure, point, cursor)); }};
}

export function PaneRuler({title, on, help, disabled, onClick}: {title: string; on: boolean; help: string; disabled?: boolean; onClick: () => void}) {
  return <button className="rl-viewer-expand rl-pane-ruler" aria-label={`Measure ${title}`} aria-pressed={on} disabled={disabled}
    title={on ? 'End the measurement' : `Measure a distance in this pane. ${help}`} onClick={onClick}><Ruler size={13}/></button>;
}

/** The line and the words, inside the pane's image. */
export function PaneMeasureLayer({title, view, plane, points, affine, help}: {title: string; view: MprView; plane: SlicePlane; points: Point3[]; affine: Affine; help: string}) {
  const ends = points.map(point => mprPixel(view, plane, point));
  return <>{ends.length > 0 && <svg className="rl-pane-line" aria-hidden="true" width="100%" height="100%">
    {ends.length === 2 && <line x1={ends[0][0]} y1={ends[0][1]} x2={ends[1][0]} y2={ends[1][1]}/>}
    {ends.map(([x, y], i) => <path key={i} d={`M${x - 4},${y}h8M${x},${y - 4}v8`}/>)}</svg>}
    <output className={`rl-pane-measure${ends.length ? '' : ' is-help'}`} aria-label={`${title} measurement`}>{measureText(plane, points, affine, help)}</output></>;
}
