"""A live simulation loop for practice episodes (``resectionlab.live-loop.v1``).

A held practice control today is one request per 0.1 s tick: the next tick is sent only after the desktop has
shown the previous state, so the simulation advances only as fast as the slowest link. Here, while a live control
is engaged, the sidecar advances the engine itself in fixed quanta of simulated time, back to back, and streams
the states to the desktop, which shows the newest one it can.

* **Quanta are ordinary actions.** Each quantum is one checked ``move`` or ``apply`` of ``quantumSeconds`` toward
  the current input, sent through the bridge's ordinary live step (``surgical_bridge``): the same action contract,
  guards, refusals, injury, recording, state ids and deferred archive commit as a held control's step. A recorded
  loop session is a sequence of ordinary actions and replays through ``SurgicalEngine.step`` to the same ids.
* **Input is asynchronous.** The desktop posts its newest intent (hold direction or pose target, activation
  parameters, release) at any time; the loop samples the newest intent at the start of each quantum and records
  which input it sampled. A release or a stop ends the loop at the end of the current quantum. A refusal, a
  partial action, a contact stop or an engine limit ends it exactly as a held control's step would
  (``hold_stop``, the rule of ``desktop/src/practice-input.ts`` ``practiceHoldStop``).
* **Real-time pacing.** A quantum starts no earlier than its simulated start time on the wall clock. A quantum that
  overruns is never shortened, lengthened or dropped: the loop falls behind and reports the simulated-time lag
  (wall time elapsed minus simulated time advanced) of every quantum.
* **Coalesced display.** A quantum's reply is not built (``surgical_bridge.QuietStep``). When the desktop has
  acknowledged the last state it was sent, the newest state is built as a view delta against that acknowledged
  state (``surgical_view_delta.build_view`` with the acknowledged base: its engine is an earlier engine of this
  loop's lineage) and sent; states in between are recorded but never shown. At most one state is ever unacknowledged;
  newer states replace the pending one instead of queueing. The delta is computed directly against the state the
  desktop holds, so the view it reconstructs equals the full view of the newest state field for field, and its
  ``changedFields`` are every field that differs from what the desktop holds, whatever was skipped.
* **One writer.** The loop runs as one job on the bridge's single numerical worker (``BridgeRuntime``); every
  engine read and write of the loop happens on that thread. Input, acknowledgements and stop requests only touch
  this object's mailbox under its lock. Any other numerical request first stops the loop and runs after the loop's
  job returns, after the current quantum.

With wall-clock input the quantum that samples an input change depends on timing, so two runs of the same gesture
may record different actions; the recording, not the input timing, is what replays. A scripted run binds each
input to a quantum index (``script``) and is deterministic.
"""
import math
import threading
import time

import numpy as np

SCHEMA = 'resectionlab.live-loop.v1'
KINDS = ('advance', 'retract', 'apply', 'pose')
# The held control advances or retracts 0.5 mm per 0.1 s step (desktop/src/practice-input.ts).
DEFAULT_SPEED_MM_PER_S = 5.0
MIN_QUANTUM, MAX_QUANTUM = 0.025, 0.2
MAX_SECONDS = 60.0
FINAL_ACK_WAIT_S = 3.0
# Building a shown state's view runs on the simulation's own thread (the engine holds the GIL). While the loop is
# behind real time, an acknowledged desktop is sent a new state at most this often, so showing states cannot starve
# the simulation; the first state that sampled a new input is always sent as soon as the desktop is ready.
DEFAULT_DISPLAY_INTERVAL_S = 0.2
_PARAMETER_LIMIT = 32


def _number(value, label, low=-math.inf, high=math.inf):
    if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError(f'LIVE_LOOP_INVALID: {label}')
    return float(value)


def _pose(value, label):
    if not isinstance(value, dict) or set(value) - {'position', 'quaternion'}:
        raise ValueError(f'LIVE_LOOP_INVALID: {label}')
    position, quaternion = value.get('position'), value.get('quaternion')
    if not isinstance(position, list) or len(position) != 3 or not isinstance(quaternion, list) or len(quaternion) != 4:
        raise ValueError(f'LIVE_LOOP_INVALID: {label}')
    return {'position': [_number(v, label) for v in position], 'quaternion': [_number(v, label) for v in quaternion]}


def validate_intent(value):
    """A checked copy of a control intent, or None for a release.

    ``{kind, slot, parameters?, speedMmPerSecond?, target?}``: ``advance``/``retract`` move the tip along the
    instrument axis at ``speedMmPerSecond`` (the held control's 5 mm/s by default), ``apply`` applies at the tip,
    ``pose`` moves toward ``target`` at no more than that speed. ``parameters`` are the action's parameters as the
    desktop's control resolves them (the same dict a held step sends).
    """
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) - {'kind', 'slot', 'parameters', 'speedMmPerSecond', 'target'}:
        raise ValueError('LIVE_LOOP_INVALID: intent')
    kind, slot = value.get('kind'), value.get('slot')
    if kind not in KINDS or not isinstance(slot, str) or not slot or len(slot) > 64:
        raise ValueError('LIVE_LOOP_INVALID: intent kind or slot')
    intent = {'kind': kind, 'slot': slot}
    parameters = value.get('parameters', {})
    if not isinstance(parameters, dict) or len(parameters) > _PARAMETER_LIMIT:
        raise ValueError('LIVE_LOOP_INVALID: parameters')
    intent['parameters'] = {str(k): _number(v, 'parameter ' + str(k)) for k, v in parameters.items()}
    intent['speedMmPerSecond'] = _number(value.get('speedMmPerSecond', DEFAULT_SPEED_MM_PER_S), 'speed', 0., 50.)
    if kind == 'pose':
        intent['target'] = _pose(value.get('target'), 'target')
    elif 'target' in value:
        raise ValueError('LIVE_LOOP_INVALID: only a pose intent has a target')
    return intent


def _rotate(quaternion, vector):
    x, y, z, w = quaternion
    u = np.array([x, y, z], float)
    v = np.asarray(vector, float)
    return v + 2 * np.cross(u, np.cross(u, v) + w * v)


def quantum_action(slot_state, intent, quantum):
    """The ordinary engine action of one quantum: what a held control sends, for ``quantum`` seconds."""
    position = [float(v) for v in slot_state['position']]
    quaternion = [float(v) for v in slot_state['quaternion']]
    norm = math.sqrt(sum(v * v for v in quaternion)) or 1.
    unit = [v / norm for v in quaternion]
    reach = intent['speedMmPerSecond'] * quantum
    kind = intent['kind']
    if kind in ('advance', 'retract'):
        offset = _rotate(unit, [0., 0., reach if kind == 'advance' else -reach])
        end = {'position': [float(p + d) for p, d in zip(position, offset)], 'quaternion': quaternion}
    elif kind == 'apply':
        end = {'position': position, 'quaternion': quaternion}
    else:
        target = intent['target']['position']
        delta = np.subtract(target, position)
        length = float(np.linalg.norm(delta))
        if length > reach > 0:
            delta = delta * (reach / length)
        end = {'position': [float(p + d) for p, d in zip(position, delta)],
               'quaternion': list(intent['target']['quaternion'])}
    return {'slot': intent['slot'], 'operation': 'apply' if kind == 'apply' else 'move', 'duration': quantum,
            'path': [end], 'parameters': dict(intent['parameters'])}


def hold_stop(outcome):
    """Why a held control stops after this outcome (``practiceHoldStop``), or None to continue."""
    status = (outcome or {}).get('status')
    if status != 'accepted':
        return ('Contact limit · partial action retained.' if status == 'partial'
                else 'Action refused.' if status == 'rejected' else 'No accepted action.')
    if (outcome.get('reason') or outcome.get('completedFraction', 1.) < 1
            or any(event.get('kind') == 'contact_stop' for event in outcome.get('events', ()))):
        return 'Engine limit reached.'
    return None


def _clock_state(engine):
    from . import surgical_world_clock as world_clock
    state = engine.state
    declared = state.get(world_clock.FIELD) or {}
    return float(state.get('elapsedSeconds') or 0.), int(declared.get('ticks') or 0)


class LiveLoop:
    """One live loop: its mailbox (any thread) and its run (the numerical worker only)."""

    def __init__(self, loop_id, *, quantum, max_seconds, intent, seq=0, real_time=True, script=None,
                 display_interval=DEFAULT_DISPLAY_INTERVAL_S, clock=time.monotonic):
        self.loop_id = loop_id
        self.quantum = _number(quantum, 'quantumSeconds', MIN_QUANTUM, MAX_QUANTUM)
        self.max_seconds = _number(max_seconds, 'maxSeconds', self.quantum, MAX_SECONDS)
        self.real_time = bool(real_time)
        self.display_interval = _number(display_interval, 'displayIntervalSeconds', 0., 1.)
        self.clock = clock
        self._cond = threading.Condition()
        self._intent = validate_intent(intent)
        if self._intent is None:
            raise ValueError('LIVE_LOOP_INVALID: a loop starts with an intent')
        self._seq = int(seq)
        self._ack = None
        self._stop = None
        self._script = sorted(self._checked_script(script or []), key=lambda row: row[0])
        self.current_request = None

    @staticmethod
    def _checked_script(script):
        if not isinstance(script, list) or len(script) > 10000:
            raise ValueError('LIVE_LOOP_INVALID: script')
        rows = []
        for row in script:
            if not isinstance(row, dict) or set(row) - {'quantum', 'intent', 'seq'} or type(row.get('quantum')) is not int:
                raise ValueError('LIVE_LOOP_INVALID: script row')
            rows.append((row['quantum'], row.get('seq'), validate_intent(row.get('intent'))))
        return rows

    # --- mailbox: any thread ---------------------------------------------------------------------------------
    def post(self, *, seq=None, intent=..., ack=None, stop=None):
        """Record the newest input (``intent`` None is a release), an acknowledgement, or a stop request."""
        checked = validate_intent(intent) if intent is not ... else ...
        with self._cond:
            if seq is not None:
                if type(seq) is not int or seq < self._seq:
                    return False  # An older input than the one held: ignored.
                self._seq = seq
            if checked is not ...:
                self._intent = checked
            if ack is not None:
                self._ack = ack
            if stop is not None and self._stop is None:
                self._stop = str(stop)[:200]
            self._cond.notify_all()
        return True

    def stop(self, reason):
        self.post(stop=reason)

    # --- the run: the numerical worker only --------------------------------------------------------------------
    def run(self, session, args, make_request, emit):
        """Run quanta until a release, stop or limit; ``emit(payload)`` sends a shown state. Returns the summary."""
        identity, episode = args['caseHash'], args['expectedEpisodeId']
        cached = session.surgical_sessions.get(identity)
        if cached is None:
            raise ValueError('LIVE_LOOP_STALE: the episode is not open')
        engine = cached[1]
        # The id the bridge's last step returned for this very engine (its sole-writer identity), else the digest.
        known = session.__dict__.get('surgical_step_identity')
        current = known[2] if known is not None and known[0] == identity and known[1] is engine else engine.state_id
        if args.get('expectedStateId') != current:
            raise ValueError('SURGICAL_STATE_STALE: The scene changed. Refresh before applying this action.')
        from . import surgical_world_clock as world_clock
        if not engine.state.get(world_clock.FIELD):
            raise ValueError('LIVE_LOOP_REQUIRES_STEPPING_REVISION_2')
        state_id = args['expectedStateId']
        token = args.get('viewBase') or ''
        session.surgical_live_lineage = [engine]
        session.surgical_live_quiet = True
        quantum, quanta, shown = self.quantum, [], []
        newest = None          # the newest state not yet shown: a QuietStep, or a reply already built
        newest_meta = None
        unacked = None         # the token of the state sent and not yet acknowledged
        skipped = 0
        shown_seq, shown_at, due = self._seq, -math.inf, -math.inf
        reason, final_outcome, failure = None, None, None
        sim0, ticks0 = _clock_state(engine)
        t0 = self.clock()
        script = list(self._script)

        def show():
            nonlocal newest, unacked, token, skipped, shown_seq, shown_at
            started = shown_at = self.clock()
            shown_seq = newest_meta['inputSeq']
            reply = newest.reply(token) if hasattr(newest, 'reply') else newest
            built = self.clock()
            token = reply.get('viewToken') or ''
            unacked = token
            meta = {**newest_meta, 'skippedBefore': skipped, 'buildMs': (built - started) * 1000,
                    'sentAtS': built - t0, 'delta': 'viewDelta' in reply}
            shown.append(meta)
            emit({'schema': SCHEMA, 'loopId': self.loop_id, **meta, 'reply': reply})
            newest, skipped = None, 0

        def acknowledged():
            nonlocal unacked
            if unacked is not None and self._ack == unacked:
                unacked = None
            return unacked is None

        def wanted():
            # Under the mailbox lock: the newest state may be sent now (DEFAULT_DISPLAY_INTERVAL_S).
            if newest is None or not acknowledged():
                return False
            now = self.clock()
            return (newest_meta['inputSeq'] != shown_seq or not self.real_time or now < due
                    or now - shown_at >= self.display_interval)

        try:
            index = 0
            while True:
                with self._cond:
                    while script and script[0][0] <= index:
                        _, seq, intent = script.pop(0)
                        self._intent = intent
                        if seq is not None:
                            self._seq = seq
                    if self._stop is not None:
                        reason = self._stop
                        break
                    intent, seq = self._intent, self._seq
                if intent is None:
                    reason = 'Hold released.'
                    break
                if index * quantum + quantum > self.max_seconds + 1e-9:
                    reason = 'Time limit reached. Hold again to continue.'
                    break
                slots = engine.state['slots']
                if intent['slot'] not in slots:
                    reason = 'Practice state changed.'
                    break
                action = quantum_action(slots[intent['slot']], intent, quantum)
                step_args = {'caseHash': identity, 'command': 'step', 'expectedStateId': state_id,
                             'expectedEpisodeId': episode, 'practiceHistory': 'selected', 'viewBase': token,
                             'action': action}
                before, _ = _clock_state(engine)
                started, started_epoch_ms = self.clock(), time.time() * 1000
                request = make_request(index)
                self.current_request = request
                result = session.execute('surgicalRehearsal', step_args, request, lambda *unused, **kw: None)
                self.current_request = None
                ended = self.clock()
                quiet = hasattr(result, 'reply')
                outcome = result.outcome if quiet else result['outcome']
                final_outcome = outcome
                if outcome.get('status') != 'rejected':
                    engine = session.surgical_sessions[identity][1]
                    session.surgical_live_lineage.append(engine)
                    state_id = outcome['stateId'] if quiet else result['view']['stateId']
                sim, ticks = _clock_state(engine)
                # Simulated-time lag: how late this quantum started against its simulated start on the wall clock
                # (never negative in real time: a quantum never starts early).
                lag = (started - t0) - (before - sim0)
                row = {'quantum': index, 'inputSeq': seq, 'kind': intent['kind'], 'status': outcome.get('status'),
                       'stateId': state_id, 'startS': started - t0, 'endS': ended - t0, 'stepMs': (ended - started) * 1000,
                       'simulatedS': sim - sim0, 'worldTicks': ticks - ticks0, 'lagS': lag,
                       'startEpochMs': started_epoch_ms}
                quanta.append(row)
                if newest is not None:
                    skipped += 1
                newest = result
                newest_meta = {'quantum': index, 'inputSeq': seq, 'stateId': state_id, 'simulatedS': sim - sim0,
                               'lagS': lag, 'status': outcome.get('status'), 'startEpochMs': started_epoch_ms}
                if not quiet:
                    # A refusal (or any step the bridge answered in full) already holds its reply and is final.
                    reason = hold_stop(outcome) or 'Practice state changed.'
                    break
                reason = hold_stop(outcome)
                if reason is not None:
                    break
                due = t0 + (sim - sim0)
                with self._cond:
                    ready = wanted()
                if ready:
                    show()
                index += 1
                # Real time: the next quantum starts no earlier than its simulated start on the wall clock. While
                # waiting, an acknowledgement shows the newest state at once; input is sampled when the quantum starts.
                while self.real_time:
                    with self._cond:
                        while (self._stop is None and not (newest is not None and acknowledged())
                               and (remaining := due - self.clock()) > 0):
                            self._cond.wait(remaining)
                        ready = wanted()
                    if not ready:
                        break
                    show()
            if newest is not None:
                # The final state is always shown: after the pending one is acknowledged, or after a bounded wait.
                # The desktop merges every state it receives in order, so the delta stays exact either way.
                deadline = self.clock() + FINAL_ACK_WAIT_S
                with self._cond:
                    # A stop (another request, a cancel) sends it at once: that request must not wait on the display.
                    while self._stop is None and not acknowledged() and (remaining := deadline - self.clock()) > 0:
                        self._cond.wait(remaining)
                show()
        except Exception as error:  # noqa: BLE001 - reported in the summary, then re-raised by the caller
            failure = error
        finally:
            session.__dict__.pop('surgical_live_quiet', None)
            session.__dict__.pop('surgical_live_lineage', None)
            self.current_request = None
        if failure is not None:
            raise failure
        wall = self.clock() - t0
        sim, ticks = _clock_state(engine)
        return {'schema': SCHEMA, 'loopId': self.loop_id, 'reason': reason, 'outcome': final_outcome,
                'stateId': state_id, 'quantumSeconds': quantum, 'realTime': self.real_time,
                'quanta': quanta, 'shown': shown, 'wallSeconds': wall, 'simulatedSeconds': sim - sim0,
                'worldTicks': ticks - ticks0, 'viewToken': token}
