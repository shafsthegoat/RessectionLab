/** A button's click fires when its press ends. These record when the press began (pointer or key down on that button), so
 * the command the click sends carries the first ordinary input of the activation. A press abandoned off the button is
 * forgotten, and a click with no recorded press (programmatic, accessibility) keeps its own stamp. */
type ButtonLike = {contains(other: unknown): boolean};
type Press = {target?: unknown; timeStamp: number};
let pressed: {on: unknown; at: number} | null = null;
const buttonOf = (target: unknown) => (target as {closest?: (selector: string) => ButtonLike | null} | null | undefined)?.closest?.('button') ?? null;

/** Spread on the element that holds the buttons. */
export const pressCapture = {
  onPointerDownCapture: (event: Press & {button: number}) => { if (event.button === 0) pressed = {on: buttonOf(event.target), at: event.timeStamp}; },
  onKeyDownCapture: (event: Press & {key: string; repeat: boolean}) => {
    if (!event.repeat && (event.key === 'Enter' || event.key === ' ')) pressed = {on: buttonOf(event.target), at: event.timeStamp};
  },
  onPointerOutCapture: (event: Press & {relatedTarget?: unknown}) => {
    const on = buttonOf(event.target);
    if (on && !on.contains(event.relatedTarget as never)) pressed = null;
  },
  onPointerCancelCapture: () => { pressed = null; },
};

/** The stamp of the activation a click completes. */
export function pressStamp(click: {timeStamp: number; currentTarget?: unknown}): number {
  const press = pressed;
  pressed = null;
  return press?.on && press.on === click.currentTarget ? press.at : click.timeStamp;
}
