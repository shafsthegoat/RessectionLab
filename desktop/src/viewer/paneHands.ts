/** Looking at a scan never drops what a hand holds. While the hands steer (LiveManipulation marks the field), the keyboard belongs to the operative
 * surfaces, and its leaving them ends every held key, drag and suction grip. So a press of the pointer in a slice pane works the pane and leaves the
 * keyboard where it is. With the hands down the panes take the keyboard as before (arrows step a slice). */
export const handsSteer=(root:Pick<ParentNode,'querySelector'>=document)=>!!root.querySelector('[data-operative-steering]');
/** On `mousedown`, whose default action is what moves the keyboard. */
export function keepHands(event:{preventDefault():void}){if(handsSteer())event.preventDefault();}
/** Without that default action a slice's scrubber does not follow the pointer by itself: its value at a height, the largest at the top. */
export function scrubberValue(track:{top:number;bottom:number},y:number,min:number,max:number,thumb=28){
  const top=track.top+thumb/2,run=track.bottom-thumb/2-top;
  return run>0?min+(max-min)*Math.min(1,Math.max(0,1-(y-top)/run)):min;
}
