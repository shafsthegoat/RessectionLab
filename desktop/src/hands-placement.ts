import {plainReason, shaftAxis} from './sandbox.ts';
import type {GoalResult, ToolChangeStage} from './sandbox.ts';
import type {EpisodeGoal, EpisodeSlot} from './surgical-episode';
import type {AcceptedPose, AcceptedSlotPose} from './surgical-state-stream';
import type {SurgicalPose} from './surgical-types';
import type {SurfaceHit} from './sandbox-probe';

interface PlacementPort {
  pose(): AcceptedPose | undefined | null;
  holding(): boolean;
  hasJaws: boolean;
  stopped(): boolean;
  send(goal: EpisodeGoal): Promise<GoalResult>;
  progress(stage: ToolChangeStage): void;
  surface(origin: number[], axis: number[]): SurfaceHit | null;
  /** The original tool is definitely still in place. A timeout or a missing POSE cannot establish this. */
  unchanged?(reason: string): void;
}

const gap = (a: number[], b: number[]) => Math.hypot(...a.map((v, i) => v - b[i]));
const held = 'Release the held tissue or object before equipping a tool.';
const stopped = 'Tool placement stopped.';

/** A mapped tip in RAS mm. Local +Z points into the field. Never fall back to an authored working point. */
export async function placeHandsTool(port: PlacementPort, slot: EpisodeSlot, instrument: string, destination: SurgicalPose): Promise<string | null> {
  if (destination.position.length !== 3 || destination.quaternion.length !== 4 ||
      ![...destination.position, ...destination.quaternion].every(Number.isFinite) ||
      Math.abs(Math.hypot(...destination.quaternion) - 1) > .001) return 'The tracked tool pose is invalid.';
  const pose: SurgicalPose = {position: [...destination.position], quaternion: [...destination.quaternion]};
  const axis = shaftAxis(pose);
  // Native place checks the shape at its default aperture. A fresh exchange also
  // resets a previously edited opening when re-equipping the same pair of jaws.
  const needsExchange = (hand: AcceptedSlotPose) => hand.instrument !== instrument || port.hasJaws;
  // A tip in an empty pocket below the surface can still be behind tissue. The ray is an
  // additional veto only. The native place guard checks the full instrument in the current world.
  const obstruction = (beforeWithdrawal = false) => {
    const frame = port.pose();
    const hand = frame?.slots[slot];
    if (!hand) return 'The hand state is not available yet.';
    if (hand.held || hand.grip || port.holding()) return held;
    const blocked = (reason: string) => {
      if (beforeWithdrawal && hand.inserted && hand.instrument === instrument) port.unchanged?.(reason);
      return reason;
    };
    // Either exchange at the old position or placement at the new position can pick
    // up a parked hold (physics_episode.TAKE_BACK_MM). Leave that to the Sandbox tray.
    if (frame.left?.some(tool => gap(tool.position, pose.position) <= 3 ||
        (needsExchange(hand) && gap(tool.position, hand.position) <= 3)) ||
        (!frame.left && Object.values(frame.slots).some(s => s.placed))) return blocked('Move clear of the instrument left in the field.');
    const back = 250;
    const hit = port.surface(pose.position.map((v, i) => v - axis[i] * back), axis);
    if (hit && hit.distance <= back) return blocked('The tool would cross the tissue surface. Lift the tip into free space.');
    return null;
  };
  if (port.stopped()) return stopped;
  const blocked = obstruction(true);
  if (blocked) return blocked;
  const read = () => port.pose()?.slots[slot];
  // A goal event can precede its POSE. Wait for both before using the next guard,
  // especially after withdrawing or exchanging the instrument being checked.
  async function step(stage: ToolChangeStage, goal: EpisodeGoal, confirmed: (hand: AcceptedSlotPose) => boolean) {
    if (port.stopped()) return stopped;
    const before = read();
    if (!before) return 'The hand state is not available yet.';
    if (before.held || before.grip || port.holding()) return held;
    port.progress(stage);
    const answer = await port.send(goal);
    if (!answer.ok) {
      if (answer.reason === 'SIMULATION_BEHIND') {
        const reason = 'Simulation behind. Lift clear, wait for real time and retry.';
        // Admission refused the command before it entered the world. After a
        // successful withdrawal the old tool cannot be reclaimed this way.
        if (goal.kind === 'withdraw' && before.instrument === instrument) port.unchanged?.(reason);
        return reason;
      }
      if (answer.reason?.startsWith('PLACE_OCCUPIED:'))
        return `The tool would overlap ${plainReason(answer.reason)}. Lift the tip into free space.`;
      return `Tool placement stopped while ${stage} (${plainReason(answer.reason ?? answer.status)}).`;
    }
    const until = performance.now() + 2500;
    while (!port.stopped()) {
      const hand = read();
      if (hand?.held || hand?.grip || port.holding()) return held;
      if (hand && !hand.active && !hand.driven && confirmed(hand)) return null;
      if (performance.now() >= until) return `The engine did not confirm the tool pose after ${stage}.`;
      await new Promise(resolve => setTimeout(resolve, 25));
    }
    return stopped;
  }
  if (read()?.active || read()?.driven) {
    const error = await step('deactivating', {kind: 'deactivate', slot}, () => true);
    if (error) return error;
  }
  if (read()?.inserted) {
    // Native place only checks a withdrawn hand. A zero-distance withdrawal takes
    // the free instrument out in place without sweeping it through the field.
    const error = await step('withdrawing', {kind: 'withdraw', slot, distanceMm: 0}, hand => !hand.inserted);
    if (error) return error;
  }
  const withdrawn = read();
  if (!withdrawn || withdrawn.inserted || withdrawn.active || withdrawn.driven) return stopped;
  if (needsExchange(withdrawn)) {
    const error = await step('exchanging', {kind: 'exchange', slot, instrument}, hand => !hand.inserted && hand.instrument === instrument);
    if (error) return error;
  }
  const mounted = read();
  if (!mounted || mounted.inserted || mounted.active || mounted.driven || mounted.instrument !== instrument) return stopped;
  const refused = obstruction();
  if (refused) return refused;
  return step('placing', {kind: 'place', slot, pose}, hand =>
    hand.inserted && hand.instrument === instrument && gap(hand.position, pose.position) < .01 &&
    Math.min(gap(hand.quaternion, pose.quaternion), gap(hand.quaternion, pose.quaternion.map(x => -x))) < .001);
}
