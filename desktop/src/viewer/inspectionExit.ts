/** Which input ends a Sandbox cut inspection (R2). Inspect cut (I or the button) flies the camera to the
 * cut floor and hides the instruments so they do not cover it. Any HAND input ends it on the same frame: the camera returns to the working view
 * the user had and the instruments are drawn again, so a user never moves a tool they cannot see. Camera-only input (orbit, wheel, pan) keeps it;
 * I and the button still toggle. */

/** The document event the episode's goal sender dispatches for every hand goal it posts (a steer, Bring, tray change, Space, grip, let go or
 * withdraw). */
export const HAND_INPUT_EVENT = 'operative-hand-input';

type KeyLike = {code: string; ctrlKey?: boolean; metaKey?: boolean; altKey?: boolean; repeat?: boolean; target?: unknown};

/** A key that moves or works a hand: the steering keys (arrows, W/S, Q/E), Space or Enter (apply; Enter on a button presses that button
 * instead), G (grip), X (exchange gesture), F (Bring to the
 * working point) and L (let go). Pause (P, K), mode (M), Inspect (I), the hand switch (Tab) and the tray steps ([ ]) are not hand motion. */
export function endsInspectionKey(event: KeyLike): boolean {
  if (event.ctrlKey || event.metaKey || event.altKey) return false;
  const target = event.target as {tagName?: string; isContentEditable?: boolean} | null | undefined;
  const tag = target?.tagName?.toUpperCase();
  if (tag === 'INPUT' || tag === 'SELECT' || tag === 'TEXTAREA' || target?.isContentEditable) return false;
  return /^(Arrow(Up|Down|Left|Right)|Key[WSQEGXFL]|Space)$/.test(event.code) || event.code === 'Enter' && tag !== 'BUTTON';
}

/** A posted episode command that moves or works a hand. A cancellation stops one: letting go of a key pressed before the inspection was asked
 * for must not take it away before it settles. */
export function endsInspectionCommand(command: string): boolean {
  return command === 'setGoal';
}

/** Tell the open viewer that a hand input was posted (no-op outside a document, e.g. in the meter's own tests). */
export function announceHandInput(slot: string | undefined) {
  if (typeof document === 'undefined' || typeof CustomEvent === 'undefined') return;
  document.dispatchEvent(new CustomEvent(HAND_INPUT_EVENT, {detail: {slot}}));
}
