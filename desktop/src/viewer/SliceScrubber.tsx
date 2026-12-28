import type {KeyboardEvent, PointerEvent} from 'react';
import {ChevronDown, ChevronUp} from 'lucide-react';
import {handsSteer, scrubberValue} from './paneHands';

/** The slice controls at the edge of a pane: a step up, the scrubber, a step down. */
export function SliceScrubber({title, description, navigation, onChange, onKeyDown}: {title: string; description: string;
  navigation?: {value: number; min: number; max: number; step: number} | null; onChange: (value: number) => void; onKeyDown?: (event: KeyboardEvent<HTMLElement>) => void}) {
  // While the hands steer, the press does not take the keyboard (paneHands.ts), and the scrubber follows the pointer here.
  const follow = (event: PointerEvent<HTMLInputElement>) => {
    if (navigation && handsSteer()) onChange(scrubberValue(event.currentTarget.getBoundingClientRect(), event.clientY, navigation.min, navigation.max));
  };
  // A press on a disabled control is told to nobody and still takes the keyboard away: it falls through to the pane instead.
  const off = (disabled: boolean) => ({disabled, style: disabled ? {pointerEvents: 'none' as const} : undefined});
  return <div className="rl-slice-scrubber" role="group" aria-label={`${title} slice navigation`}>
    <button aria-label={`Next ${title} slice`} title="Next slice" {...off(!navigation || navigation.value >= navigation.max - 1e-6)} onClick={() => navigation && onChange(navigation.value + navigation.step)}><ChevronUp size={15}/></button>
    <input type="range" className="rl-slice-range" aria-label={`${title} slice position`} aria-orientation="vertical" aria-valuetext={description} title={description} min={navigation?.min ?? 0} max={navigation?.max ?? 1} step="any"
      value={navigation?.value ?? 0} {...off(!navigation || navigation.max - navigation.min < 1e-6)} onChange={event => onChange(Number(event.target.value))} onKeyDown={onKeyDown}
      onPointerDown={event => { if (event.button === 0 && handsSteer()) event.currentTarget.setPointerCapture(event.pointerId); if (event.button === 0) follow(event); }}
      onPointerMove={event => { if (event.buttons === 1) follow(event); }}/>
    <button aria-label={`Previous ${title} slice`} title="Previous slice" {...off(!navigation || navigation.value <= navigation.min + 1e-6)} onClick={() => navigation && onChange(navigation.value - navigation.step)}><ChevronDown size={15}/></button>
  </div>;
}
