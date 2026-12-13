"""Stepping revision 2: a world clock separate from the tool-motion clock.

Revision 1 (no declaration) advances the whole world once per spatial substep
of the moving tool, so passive physics (tissue lattice, brain shift, vascular
graph, bleeding, fluids) is sampled at a rate set by how far and how fast a
tool travels. Revision 2 is declared by a replayed ``configure`` action with
``steppingRevision: 2`` and keeps two clocks:

* the motion clock samples the tool path exactly as revision 1 (one substep
  per 0.333 mm, or per 0.1 s at rest) and owns everything coupled to a tool
  contact: guards, refusals, injury admission, tool effects, contact seconds,
  material exposure, drill and bipolar heat (their powers are queued per
  contact substep and must be integrated over that substep's ``dt``);
* the world clock ticks at ``RATE_HZ`` in simulated time, counted from the
  declaration (integer tick count in ``state[FIELD]``), and advances brain
  shift, the tissue lattice (which keeps its own 1/120 s fixed step and
  remainder), suction-traction support, the post-deformation shaft recheck,
  the vascular graph and the bleeding/fluid fields. The same simulated
  duration gives the same number of world ticks however many spatial
  substeps the tool takes.

A run of substeps in which the moving hand is inactive, holds nothing, does
not articulate, no other hand is active or holding, and no protected
clearance or cranial contract applies is first tested by one batched
broad-phase query: every swept cover of the run against the current
occupancy, the other tools' capsules and (per substep, as in revision 1) the
placed operative objects. The contact-free prefix is advanced kinematically
("free flight"); the occupancy cannot change inside it except at a world
tick, after which the rest of the path is queried again. From the first
contacting substep the revision-1 per-substep path runs (the narrow phase),
with passive physics still on the world clock. A free-flight run is
checkpointed once, at its start; any refusal inside it restores that state
and replays the run through the narrow phase, which reproduces revision 1's
stop pose, reason and injury admission exactly.

The field laws themselves are unchanged: fluid relaxation is already a rate
law (a fraction ``4 s^-1 * dt`` of each cell per call, explicit Euler) and
overflow is an idempotent projection of over-capacity cells onto free
neighbours with room, so neither depends on the call count beyond the time
discretisation. ``RATE_HZ`` is therefore the declared discretisation of those
laws (assumed-research, chosen by the convergence measurements recorded in
docs/surgical-physics-v2.md).
"""
from __future__ import annotations

import copy
import math

import numpy as np

REVISION = 2
REVISION_3 = 3
REVISIONS = (REVISION, REVISION_3)
FIELD = 'worldClockV2'
RATE_HZ = 10
FREE_FLIGHT_BATCH = 256
# Revision 3: the longest idle span one ``advance`` action carries, in seconds (the action duration limit). A
# longer idle span is recorded as consecutive advances split every ADVANCE_MAX_SECONDS (``coalesce_idle``).
ADVANCE_MAX_SECONDS = 30
# Revision 3 rest law (assumed-research), recorded in ``worldClockV2.restLaw`` when revision 3 is declared and read
# from the state from then on, as the rate is (changing these constants never alters a declared episode).
# ``tolerancePerSecond``: the largest rate of change of a model's fields below which the model counts as at rest;
# over one world tick the tolerance is that rate times the tick, so where a decaying field freezes (for example a
# cooling temperature rise) does not depend on the world rate. Units are the model's own per second (mm/s, mm3/s,
# K/s). ``groups``: the predicate each named field belongs to; ``ledgers``: the fields that must not change at all.
# ``modelClocks``: paths that count simulated time or intervals and change on every tick by construction; the
# comparison ignores them (they stop, with their model, while the world rests).
REST_LAW = {
    'revision': 1,
    'tolerancePerSecond': {'fluid': 1e-8, 'debris': 1e-8, 'deformation': 1e-5, 'tissueMechanicsV3': 1e-5,
                           'vesselsV2': 1e-8, 'vascularGraphV1': 1e-8, 'drillingV2': 1e-3, 'bipolarThermalV1': 1e-3},
    'groups': {'fluid': 'fluid', 'debris': 'fluid', 'sources': 'fluid', 'fluidAddedMm3': 'fluid',
               'fluidEscapedMm3': 'fluid', 'deformation': 'mechanics', 'tissueMechanicsV3': 'mechanics',
               'drillingV2': 'thermal', 'bipolarThermalV1': 'thermal', 'vesselsV2': 'vascular',
               'vascularGraphV1': 'vascular'},
    'modelClocks': {'vesselsV2': ['elapsedSeconds'], 'bipolarThermalV1': ['elapsedSeconds'],
                    'vascularGraphV1': ['elapsedSeconds', 'interval', 'pending.interval']},
    'parameterSource': 'assumed-research'}


def enabled(engine):
    return FIELD in engine.state


def revision(engine):
    """The declared stepping revision (2 or 3), or None for revision 1."""
    state = engine.state.get(FIELD)
    return state['revision'] if state is not None else None


def revision_3(engine):
    state = engine.state.get(FIELD)
    return state is not None and state['revision'] == REVISION_3


def descriptor(engine=None):
    state = engine.state.get(FIELD) if engine is not None else None
    if state is not None and state['revision'] == REVISION_3:
        return descriptor_3(engine)
    return {'revision': REVISION, 'worldRateHz': state['rateHz'] if state else RATE_HZ,
            'motionClock': 'revision-1 spatial substeps (0.333 mm or 0.1 s)',
            'worldClock': ['brain shift', ('local hex continuum' if engine is not None and 'tissueMechanicsV3' in engine.state
                                          else 'tissue lattice (internal 1/120 s)'), 'suction-traction support',
                           'post-deformation shaft recheck', 'vascular graph', 'bleeding and fluid fields'],
            'motionCoupled': ['guards and refusals', 'injury admission', 'tool effects', 'contact seconds',
                              'material exposure', 'drill and bipolar heat'],
            'broadPhase': 'batched swept-cover query per world interval; contact-free prefix advances kinematically',
            'parameterSource': 'assumed-research'}


def configure(engine, rate_hz=None, revision=REVISION):
    """Declare revision 2 or 3 at ``rate_hz`` (the action's ``worldClockHz``; ``RATE_HZ`` when omitted).

    The rate is part of the declared model: it is stored in the state and
    replays with the recording, so changing ``RATE_HZ`` never alters a
    recording that declared its rate. Revision 3 may also be declared on an
    episode already at revision 2 (a saved revision-2 state continued under
    revision 3): the clock's origin, rate and tick count are kept and only the
    revision changes; ``worldClockHz`` is then refused.
    """
    from . import surgical_clock
    from . import surgical_vessel_rods as rods
    if revision not in REVISIONS:
        raise ValueError('INVALID_STEPPING_REVISION')
    if FIELD in engine.state:
        current = engine.state[FIELD]
        if revision == REVISION_3 and current['revision'] == REVISION and rate_hz is None:
            if (engine.state['holds'] or any(slot['inserted'] or slot['active'] or slot['grip']
                                             for slot in engine.state['slots'].values())):
                raise ValueError('STEPPING_REVISION_3_UPGRADE_REQUIRES_WITHDRAWN_INSTRUMENTS')
            # Revision 3 counts time in whole ticks: the clock is re-anchored so that the current time is its
            # current tick (the revision-2 phase, under one tick, is recorded and dropped).
            elapsed = float(engine.state['elapsedSeconds'])
            phase = elapsed - (current['originSeconds'] + current['ticks'] / current['rateHz'])
            current['revision'] = REVISION_3
            current['originSeconds'] = elapsed - current['ticks'] / current['rateHz']
            current['restLaw'] = copy.deepcopy(REST_LAW)
            engine.state['elapsedSeconds'] = aligned(current)
            return {'kind': 'stepping_revision_enabled', 'revision': REVISION_3, 'worldRateHz': current['rateHz'],
                    'continuedFrom': REVISION, 'droppedPhaseSeconds': phase}
        raise ValueError('STEPPING_REVISION_ALREADY_DECLARED')
    if not engine.scene.properties.get('tissuePhysicsV2'):
        raise ValueError('STEPPING_REVISION_2_REQUIRES_TISSUE_PHYSICS_V2')
    if not surgical_clock.enabled(engine):
        raise ValueError('STEPPING_REVISION_2_REQUIRES_SHARED_PHYSICAL_CLOCK')
    if 'planarBladeManeuverV1' in engine.scene.properties:
        raise ValueError('STEPPING_REVISION_2_UNSUPPORTED_PLANAR_MANEUVER')
    if rods.enabled(engine) or rods.mechanics(engine) is not None:
        # Rod contact uses each substep's tool velocity inside the lattice tick.
        raise ValueError('STEPPING_REVISION_2_UNSUPPORTED_VESSEL_RODS')
    rate = RATE_HZ if rate_hz is None else rate_hz
    if type(rate) is not int or not 1 <= rate <= 1000:
        raise ValueError('INVALID_WORLD_RATE')
    engine.state[FIELD] = {'revision': revision, 'rateHz': rate,
                           'originSeconds': float(engine.state['elapsedSeconds']), 'ticks': 0}
    if revision == REVISION_3:
        engine.state[FIELD]['restLaw'] = copy.deepcopy(REST_LAW)
    return {'kind': 'stepping_revision_enabled', 'revision': revision, 'worldRateHz': rate}


def due(state, elapsed):
    """World ticks owed at simulated time ``elapsed`` (the motion clock's)."""
    return int(math.floor((elapsed - state['originSeconds']) * state['rateHz'] + 1e-9)) - state['ticks']


def aligned(state, ticks=None):
    """Revision 3's simulated time of world tick ``ticks`` (the current one by default): derived from the integer
    tick count, never accumulated, so ticks and elapsed time cannot drift apart."""
    return state['originSeconds'] + (state['ticks'] if ticks is None else ticks) / state['rateHz']


def align(engine, key):
    """Revision 3: end an ordinary action on a world tick.

    An ordinary action (not ``advance`` or ``quantum``) runs its motion substeps and the world ticks they owe. Its
    end is then carried to the next world tick boundary, as a quantum's tick ends: the action's hand, whose substeps
    covered the first part of that tick, is stationary for the rest of it only (``dwell`` over the remaining time),
    and the tick runs with that hand as the moving hand (every other hand stationary over the whole tick). The
    elapsed time then becomes the derived time of the tick count. An end within 1e-6 tick of a boundary
    (floating-point sums of substep durations) is that boundary: short of it, the hand dwells for the sliver left
    and the boundary tick runs once as the owed tick, never as an extra stationary tick; past it, nothing runs.
    """
    from . import surgical_injury as injury
    world = engine.state[FIELD]
    position = (engine.state['elapsedSeconds'] - world['originSeconds']) * world['rateHz']
    nearest = round(position)
    target = nearest if abs(position - nearest) < 1e-6 else math.ceil(position)
    owed = target - world['ticks']
    events = []
    if owed > 0:
        count = len(engine.state['injuryV1']['events']) if injury.converting(engine) else None
        remaining = aligned(world, world['ticks'] + 1) - engine.state['elapsedSeconds']
        engine._injury_seen = set()
        try:
            if remaining > 1e-12 and engine.state['slots'][key]['inserted']:
                events.extend(dwell(engine, key, remaining))
            engine.__dict__['_moving_hands'] = frozenset((key,))
            events.extend(world_tick(engine, key))
            # Further owed ticks (none after an ordinary trajectory, whose substeps run every tick they pass) are
            # whole stationary ticks.
            engine.__dict__['_moving_hands'] = frozenset()
            for _ in range(owed - 1):
                events.extend(world_tick(engine, key))
            _post_checks(engine)
        finally:
            engine.__dict__.pop('_moving_hands', None)
            engine.__dict__.pop('_injury_seen', None)
        if count is not None:
            events.extend(copy.deepcopy(engine.state['injuryV1']['events'][count:]))
    if owed < 0:
        raise ValueError('WORLD_CLOCK_OUT_OF_STEP')
    engine.state['elapsedSeconds'] = aligned(engine.state[FIELD])
    return events


def world_tick(engine, key, *, active_hand=None):
    """Advance passive physics by one world period, in revision 1's order.

    Revision 3 first runs, on this tick's ``dt``, every effect that is not the
    moving hands' own contact: the contacts, effects and contact seconds of each
    hand without a control in this interval (``_stationary_instruments``) and
    the thermal interval of every heat source (``_integrate_heat``).
    """
    from . import surgical_deformation_v2 as brain
    from . import surgical_vessels_v2 as vessel
    from . import surgical_injury as injury
    from . import surgical_suction_traction as suction_traction
    from .surgical_effects import tick_fields
    from .surgical_motion import envelopes
    state = engine.state[FIELD]
    dt = 1. / state['rateHz']
    events = []
    if state['revision'] == REVISION_3:
        events.extend(_stationary_instruments(engine, key, dt))
        _integrate_heat(engine, dt)
    if engine.__dict__.get('_brain_shift') is not None:
        from .surgical_brain_shift import advance
        events.extend(advance(engine))
    if 'tissueMechanicsV3' in engine.state:
        from .surgical_tissue_mechanics_v3 import tick as continuum_tick
        continuum_tick(engine, dt, active_hand=active_hand)
    else:
        brain.tick(engine, dt)
    if suction_traction.enabled(engine):
        events.extend(suction_traction.after_tick(engine, key))
    from . import surgical_world_state as world_state
    removed_before = None
    with world_state.unchanged_world(engine):
        # No writer runs here before the first shaft admission (which releases the pin).
        engine.occupancy()
        if engine.state.get('deformation'):
            removed_before = len(engine.state['removed'])
            _shaft_recheck(engine, dt)
    if removed_before is not None and len(engine.state['removed']) != removed_before:
        events.extend(suction_traction.reconcile_late_removal(engine))
    vessel.tick(engine, dt)
    tick_fields(engine, dt)
    state['ticks'] += 1
    return events


def _shaft_plan(engine, items):
    """Envelopes of each slot in ``items`` and the contacts of every shaft envelope, in one batched query.

    ``touched`` is a pure query, so evaluating every shaft envelope of an
    unchanged state at once gives exactly the contacts the per-envelope loop
    would read. One ``touched_many`` builds the occupancy key once instead of
    once per envelope, and the vessel-lumen wall geometry is derived once per
    section (``unchanged_state``) instead of once per capsule.
    """
    from contextlib import nullcontext
    from .surgical_motion import envelopes
    from . import surgical_world_state as world_state
    plan, queries, owners = {}, [], []
    for shaft_key, shaft_slot in items:
        rows = list(envelopes(engine.tools[shaft_slot['instrument']], engine.parameters(shaft_slot),
                              shaft_slot['position'], shaft_slot['quaternion']))
        plan[shaft_key] = rows
        for index, (a, b, radius, part) in enumerate(rows):
            if part == 'shaft':
                queries.append((a, b, radius)); owners.append((shaft_key, index))
    scope = nullcontext()
    if 'vesselLumenV1' in engine.state:
        from .surgical_vessel_lumen import unchanged_state
        scope = unchanged_state(engine)
    with scope:
        found = engine.touched_many(tuple(queries)) if queries else ()
    return plan, dict(zip(owners, found, strict=True))


def _shaft_recheck(engine, dt):
    """The post-deformation shaft recheck of revision 1's substep, on one batched query per tick.

    Exactly the per-envelope loop: slots in state order, each slot's own held
    cells and envelopes taken when its turn comes, ``touched`` per shaft
    envelope. The contacts are read from one batched query of the unchanged
    state; an admission can change the state (injury mode records, removes or
    displaces), so after one every later envelope is queried afresh, as the
    loop would. ``RESECTIONLAB_REFERENCE_PATHS=shaft-recheck`` runs the loop.
    """
    from . import reference_paths
    from . import surgical_injury as injury
    from . import surgical_world_state as world_state
    from .surgical_motion import envelopes
    if reference_paths.use_reference('shaft-recheck'):
        world_state.release(engine)
        for shaft_key, shaft_slot in engine.state['slots'].items():
            own_held = engine._shaft_held_cells(shaft_key)
            shaft_tool = engine.tools[shaft_slot['instrument']]
            for a, b, radius, part in envelopes(shaft_tool, engine.parameters(shaft_slot),
                                                shaft_slot['position'], shaft_slot['quaternion']):
                pressed = set(engine.touched(a, b, radius)) - own_held if part == 'shaft' else ()
                if pressed:
                    injury.admit(engine, 'POST_DEFORMATION_SHAFT_COLLISION:' + shaft_key, pressed,
                                 shaft_key, 'inspect', dt, engine.parameters(shaft_slot))
        return
    slots = engine.state['slots']
    plan = contacts = None
    lazy = not reference_paths.use_reference('shaft-held-lazy')
    for position, (shaft_key, shaft_slot) in enumerate(slots.items()):
        # The hand's own held and compliant cells matter only against a shaft contact: asked at the first one
        # (before any admission of this hand can change the state), never when its shafts touch nothing.
        own_held = None if lazy else engine._shaft_held_cells(shaft_key)
        if plan is None:
            plan, contacts = _shaft_plan(engine, list(slots.items())[position:])
        rows = plan[shaft_key]
        for index, (a, b, radius, part) in enumerate(rows):
            if part != 'shaft':
                continue
            cells = contacts.get((shaft_key, index)) if contacts is not None else None
            if cells is None:
                cells = engine.touched(a, b, radius)
            if not len(cells):
                continue
            if own_held is None:
                own_held = engine._shaft_held_cells(shaft_key)
            pressed = set(cells) - own_held
            if pressed:
                world_state.release(engine)
                injury.admit(engine, 'POST_DEFORMATION_SHAFT_COLLISION:' + shaft_key, pressed,
                             shaft_key, 'inspect', dt, engine.parameters(shaft_slot))
                # The state may have changed: no precomputed contact is valid now.
                contacts = None
        if contacts is None:
            plan = None


def _post_checks(engine):
    """Revision 1's end-of-substep checks of parked flaps, detached bone and membrane patches."""
    for hold_key, hold in engine.state['holds'].items():
        if hold.get('kind') == 'bone-flap-v1':
            from .surgical_bone_transport import check_sweep
            check_sweep(engine, hold_key, hold['offset'], engine.state['slots'][hold_key])
    if engine._cranial_access is not None:
        from .surgical_bone_transport import check_detached
        check_detached(engine)
    if engine._cranial_stages is not None:
        from .surgical_membrane_transport import check_sweep as check_membrane_sweep, check_detached as check_membrane_detached
        from .surgical_cranial_stages import validate_effects
        for hold_key, hold in engine.state['holds'].items():
            if hold.get('kind') == 'membrane-patch-v1':
                check_membrane_sweep(engine, hold_key, hold['offset'], engine.state['slots'][hold_key])
        check_membrane_detached(engine)
        validate_effects(engine)


def advance_world(engine, key, *, active_hand=None):
    """Run every world tick owed at the current motion time, then the post checks.

    Inside a revision-3 quantum (``deferred``) nothing runs: the quantum's one
    tick runs after both hands' controls.
    """
    state = engine.state[FIELD]
    if engine.__dict__.get('_world_deferred'):
        return []
    events = []
    count = due(state, engine.state['elapsedSeconds'])
    if count > 0:
        contact = engine.state.get('tissueMechanicsV3', {}).get('declaration', {}).get('passiveContactRevision')
        for _ in range(count):
            if active_hand is not None and contact is not None:
                events.extend(world_tick(engine, key, active_hand=active_hand))
            else:
                events.extend(world_tick(engine, key))
        _post_checks(engine)
    return events


def close_substep(engine, key, dt, events, injury_count, *, active_hand=None):
    """Revision 2's end of one narrow-phase substep (called from the engine's substep).

    The motion part (contacts, guards, effects, pose, elapsed time and travel)
    has run. Heat queued by this substep's contacts is integrated over its own
    ``dt``; passive physics runs only for the world ticks now owed.
    """
    from . import surgical_drilling_v2 as drill
    from . import surgical_bipolar_thermal as bipolar_heat
    if engine.state[FIELD]['revision'] == REVISION_3:
        # Revision 3: the substep's heat input is banked as energy; the thermal interval runs on world ticks.
        _bank_heat(engine, dt)
        engine.state[FIELD].pop('rest', None)
    else:
        drill.end_step(engine, dt)
        bipolar_heat.end_step(engine, dt)
    _post_checks(engine)
    events.extend(advance_world(engine, key, active_hand=active_hand))
    if injury_count is not None:
        events.extend(copy.deepcopy(engine.state['injuryV1']['events'][injury_count:]))
        engine.__dict__.pop('_injury_seen', None)
    return events


# ---------------------------------------------------------------------------
# Stepping revision 3: the moving hands' contact on the motion clock, every other effect on world ticks

def descriptor_3(engine=None):
    state = engine.state.get(FIELD) if engine is not None else None
    return {'revision': REVISION_3, 'worldRateHz': state['rateHz'] if state else RATE_HZ,
            'motionClock': "revision-1 spatial substeps of each moving hand's own contact (0.333 mm or 0.1 s)",
            'worldClock': ['contacts, effects and contact seconds of hands without a control in the interval',
                           'held patches\' contact seconds', 'drill and bipolar thermal intervals',
                           'brain shift', 'tissue mechanics', 'suction-traction support',
                           'post-deformation shaft recheck', 'vascular graph', 'bleeding and fluid fields'],
            'motionCoupled': ["the moving hand's guards, refusals, injury admission, effects, contact seconds, "
                              'material exposure and heat input (banked as energy for the next world tick)'],
            'quantum': 'one world tick carrying at most one control per slot, applied left then right',
            'idle': 'advance actions of whole world ticks, split every %d s' % ADVANCE_MAX_SECONDS,
            'freeFlight': ('move, withdraw and place of an inactive hand holding nothing, with the other hand '
                           'active or holding: swept covers clear of occupancy (held patches included), of the '
                           "other instruments' capsules and of placed objects, between world ticks"),
            'time': 'integer world ticks; elapsed = origin + ticks / rate; every action ends on a world tick',
            'rest': {**copy.deepcopy(state['restLaw'] if state else REST_LAW), 'predicates': list(_REST_PREDICATES)},
            'parameterSource': 'assumed-research'}


def narrow_hands(engine, key):
    """``advance_instruments`` scope of a narrow substep: revision 3 resolves only the moving hand's own contact."""
    if engine.state[FIELD]['revision'] == REVISION_3:
        return {'hands': frozenset((key,)), 'holds': False}
    return {}


def _moving(engine, key):
    moving = engine.__dict__.get('_moving_hands')
    return moving if moving is not None else frozenset((key,))


def _stationary_instruments(engine, key, dt):
    """Contacts, effects and contact seconds of every hand without a control in this interval, on the tick's dt."""
    from . import surgical_clock
    from . import surgical_drilling_v2 as drill
    from . import surgical_bipolar_thermal as bipolar_heat
    moving = _moving(engine, key)
    hands = frozenset(hand for hand in engine.state['slots'] if hand not in moving)
    v2 = bool(engine.scene.properties.get('tissuePhysicsV2'))
    if v2:
        drill.begin_step(engine); bipolar_heat.begin_step(engine)
    events = surgical_clock.advance_instruments(engine, None, 'apply', None, None, False, dt, (), (),
                                                hands=hands, holds=True)
    if v2:
        _bank_heat(engine, dt)
    return events


def dwell(engine, key, dt):
    """The rest of a quantum's tick for a hand whose control stopped (at contact): stationary at its stop pose,
    with a stationary hand's contacts, effects and contact seconds over ``dt`` (``_stationary_instruments`` for one
    hand; held patches are counted on the tick)."""
    from . import surgical_clock
    from . import surgical_drilling_v2 as drill
    from . import surgical_bipolar_thermal as bipolar_heat
    v2 = bool(engine.scene.properties.get('tissuePhysicsV2'))
    if v2:
        drill.begin_step(engine); bipolar_heat.begin_step(engine)
    events = surgical_clock.advance_instruments(engine, None, 'apply', None, None, False, dt, (), (),
                                                hands=frozenset((key,)), holds=False)
    if v2:
        _bank_heat(engine, dt)
    return events


def _heat_models(engine):
    from . import surgical_drilling_v2 as drill
    from . import surgical_bipolar_thermal as bipolar_heat
    models = []
    if engine.scene.properties.get('tissuePhysicsV2'):
        if drill.profile(engine) is not None:
            models.append(('drill', '_drill_step_powers'))
        if bipolar_heat.PROPERTY in engine.scene.properties:
            models.append(('bipolar', '_bipolar_step_powers'))
    return models


def _bank_heat(engine, dt):
    """Add the heat input queued over an interval of ``dt`` (watts) to the energy banked for the next world tick."""
    for name, attribute in _heat_models(engine):
        powers = engine.__dict__.get(attribute) or {}
        if powers:
            bank = engine.state[FIELD].setdefault('heatJ', {}).setdefault(name, {})
            for cell, power in powers.items():
                bank[str(int(cell))] = bank.get(str(int(cell)), 0.) + power * dt
        engine.__dict__[attribute] = {}


def _integrate_heat(engine, dt):
    """One thermal interval of ``dt`` per heat model, with the energy banked since the last tick as mean power.

    Energy banked on a cell removed before the tick left with the tissue; it is
    counted in ``heatRemovedWithTissueJ`` and not deposited.
    """
    from . import surgical_drilling_v2 as drill
    from . import surgical_bipolar_thermal as bipolar_heat
    state = engine.state[FIELD]
    banks = state.pop('heatJ', {})
    models = _heat_models(engine)
    if not models:
        return
    removed = set(engine.state['removed'])
    for name, attribute in models:
        bank = banks.get(name, {})
        powers = {}
        for cell, energy in bank.items():
            if int(cell) in removed:
                state['heatRemovedWithTissueJ'] = state.get('heatRemovedWithTissueJ', 0.) + energy
            else:
                powers[cell if name == 'drill' else int(cell)] = energy / dt
        engine.__dict__[attribute] = powers
    if any(name == 'drill' for name, _ in models):
        drill.end_step(engine, dt)
    if any(name == 'bipolar' for name, _ in models):
        bipolar_heat.end_step(engine, dt)


class deferred:
    """Inside a revision-3 quantum: no world tick runs until both controls are applied."""

    def __init__(self, engine, moving):
        self.engine, self.moving = engine, frozenset(moving)

    def __enter__(self):
        self.engine.__dict__['_world_deferred'] = True
        self.engine.__dict__['_moving_hands'] = self.moving
        return self

    def __exit__(self, *exc):
        self.engine.__dict__.pop('_world_deferred', None)
        return False


def ticks_of(engine, duration):
    """Whole world ticks in ``duration`` seconds, or None when it is not a whole number of ticks."""
    rate = engine.state[FIELD]['rateHz']
    ticks = round(duration * rate)
    return ticks if ticks >= 1 and abs(duration * rate - ticks) < 1e-9 else None


def _duration(value, code):
    """A recorded duration: an int or float (not a bool), finite and positive."""
    if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
        raise ValueError(code)
    return float(value)


def validate_action(engine, action, validate_control):
    """Duration and (empty) path of a revision-3 ``advance``, ``quantum`` or ``quanta`` action; raises otherwise."""
    if not revision_3(engine):
        raise ValueError('ADVANCE_AND_QUANTUM_REQUIRE_STEPPING_REVISION_3')
    operation = action['operation']
    tick = 1. / engine.state[FIELD]['rateHz']
    if operation == 'quanta':
        if set(action) - {'slot', 'operation', 'duration', 'controls'}:
            raise ValueError('QUANTA_CARRY_ONLY_CONTROLS')
        ticks = action.get('controls')
        limit = ADVANCE_MAX_SECONDS * engine.state[FIELD]['rateHz']
        if type(ticks) is not list or not 1 <= len(ticks) <= limit:
            raise ValueError('QUANTA_REQUIRE_ONE_TO_%d_TICKS' % limit)
        if 'duration' in action and abs(_duration(action['duration'], 'QUANTA_DURATION_IS_THEIR_TICKS')
                                        - len(ticks) * tick) > 1e-9:
            raise ValueError('QUANTA_DURATION_IS_THEIR_TICKS')
        if 'closureReadinessV1' in engine.state:
            # Closure readiness judges each transition as a whole; a run of ticks is not one.
            raise ValueError('QUANTA_UNSUPPORTED_UNDER_CLOSURE_READINESS')
        for controls in ticks:
            if type(controls) is not list or not controls or type(controls[0]) is not dict:
                raise ValueError('QUANTUM_REQUIRES_ONE_CONTROL_PER_SLOT')
            # The form of each tick here; what depends on the state (each control as its standalone action) is
            # validated at execution, against the state of its own tick (``_execute_quantum``). The run is atomic.
            validate_action(engine, quantum_of(action, controls), None)
        return len(ticks) * tick, []
    if operation == 'advance':
        if set(action) - {'slot', 'operation', 'duration'}:
            raise ValueError('ADVANCE_CARRIES_ONLY_A_DURATION')
        duration = _duration(action.get('duration', tick), 'ADVANCE_DURATION_MUST_BE_WHOLE_WORLD_TICKS')
        if not duration <= ADVANCE_MAX_SECONDS or ticks_of(engine, duration) is None:
            raise ValueError('ADVANCE_DURATION_MUST_BE_WHOLE_WORLD_TICKS')
        return duration, []
    if set(action) - {'slot', 'operation', 'duration', 'controls'}:
        raise ValueError('QUANTUM_CARRIES_ONLY_CONTROLS')
    if 'duration' in action and abs(_duration(action['duration'], 'QUANTUM_DURATION_IS_ONE_WORLD_TICK') - tick) > 1e-12:
        raise ValueError('QUANTUM_DURATION_IS_ONE_WORLD_TICK')
    controls = action.get('controls')
    if type(controls) is not list or not 1 <= len(controls) <= 2 or any(type(c) is not dict for c in controls):
        raise ValueError('QUANTUM_REQUIRES_ONE_CONTROL_PER_SLOT')
    slots = [control.get('slot') for control in controls]
    if slots != sorted(set(slots)) or any(slot not in engine.state['slots'] for slot in slots):
        raise ValueError('QUANTUM_CONTROLS_IN_SLOT_ORDER')
    if action['slot'] != slots[0]:
        raise ValueError('QUANTUM_SLOT_IS_ITS_FIRST_CONTROL')
    for control in controls:
        if control.get('operation') not in QUANTUM_OPERATIONS:
            raise ValueError('UNSUPPORTED_QUANTUM_CONTROL')
        if 'duration' in control and abs(_duration(control['duration'], 'QUANTUM_DURATION_IS_ONE_WORLD_TICK') - tick) > 1e-12:
            raise ValueError('QUANTUM_DURATION_IS_ONE_WORLD_TICK')
        if validate_control is not None:
            validate_control({**control, 'duration': tick})
    return tick, []


def quantum_of(action, controls):
    """The ``quantum`` action of one tick of a ``quanta`` run."""
    return {'slot': controls[0].get('slot'), 'operation': 'quantum', 'controls': controls}


def combine(outcomes, kind, rate=None):
    """The outcome of a run of one-tick outcomes, as one action of those ticks reports it.

    ``kind`` 'quanta': events in tick order, then one ``quanta`` receipt (ticks, partial tick); the status and reason
    are those of the first partial tick (a recorded run ends at it). ``kind`` 'advance': every tick's events except
    the per-advance receipt, then one ``world_advance`` receipt totalling the ticks and rest ticks, with the last
    tick's rest state. The episode loop (surgical_episode_loop) builds a committed run's receipt with this same
    function from the ticks it ran one by one, so the recorded receipt equals the replayed one.
    """
    events = []
    if kind == 'advance':
        receipts = []
        for outcome in outcomes:
            for event in outcome['events']:
                (receipts if event.get('kind') == 'world_advance' else events).append(event)
        last = receipts[-1]
        ticks = sum(r['ticks'] for r in receipts)
        events.append({'kind': 'world_advance', 'ticks': ticks, 'restTicks': sum(r['restTicks'] for r in receipts),
                       'seconds': ticks / rate, 'atRest': last['atRest'],
                       'awake': list(last['awake'])})
        return {'status': 'accepted', 'reason': None, 'completedFraction': 1., 'events': events}
    partial = None
    for index, outcome in enumerate(outcomes):
        events.extend(outcome['events'])
        if partial is None and outcome['status'] == 'partial':
            partial = (index, outcome)
    events.append({'kind': 'quanta', 'ticks': len(outcomes), 'partialTick': None if partial is None else partial[0]})
    if partial is None:
        return {'status': 'accepted', 'reason': None, 'completedFraction': 1., 'events': events}
    index, outcome = partial
    return {'status': 'partial', 'reason': outcome['reason'], 'contactPosition': outcome.get('contactPosition'),
            'completedFraction': (index + outcome['completedFraction']) / len(outcomes), 'events': events}


QUANTUM_OPERATIONS = ('move', 'apply', 'activate', 'deactivate', 'inspect', 'place', 'withdraw', 'hold', 'grasp',
                      'release')


def coalesce_idle(engine, ticks):
    """Durations of the ``advance`` actions recording an idle span of ``ticks`` world ticks.

    Deterministic split points: whole spans of ADVANCE_MAX_SECONDS from the
    start of the span, then the remainder, so the same span is always recorded
    by the same actions and replays to the same state.
    """
    rate = engine.state[FIELD]['rateHz']
    if type(ticks) is not int or ticks < 0:
        raise ValueError('INVALID_IDLE_TICKS')
    per = ADVANCE_MAX_SECONDS * rate
    spans = [per] * (ticks // per) + ([ticks % per] if ticks % per else [])
    return [span / rate for span in spans]


# Rest predicates, one per model, in the order the receipt reports them (see ``_rest``).
_REST_PREDICATES = ('sources', 'brainShift', 'fluid', 'mechanics', 'thermal', 'vascular', 'ledgers')


def _max_change(old, new, clocks=()):
    """Largest absolute numeric change between two JSON values, or None when their structure differs.

    ``clocks``: dotted paths (relative to these values) that are ignored.
    """
    if type(old) in (int, float) and type(new) in (int, float) and type(old) is not bool and type(new) is not bool:
        return abs(float(new) - float(old))
    if type(old) is not type(new):
        return None
    if type(old) is dict:
        if old.keys() != new.keys():
            return None
        worst = 0.
        for name, value in old.items():
            if name in clocks:
                continue
            inner = tuple(path[len(name) + 1:] for path in clocks if path.startswith(name + '.'))
            change = _max_change(value, new[name], inner)
            if change is None:
                return None
            worst = max(worst, change)
        return worst
    if type(old) is list:
        if len(old) != len(new):
            return None
        worst = 0.
        for a, b in zip(old, new):
            change = _max_change(a, b)
            if change is None:
                return None
            worst = max(worst, change)
        return worst
    return 0. if old == new else None


def _ledger_digest(engine, names):
    """One canonical digest of the ledger fields (every field no predicate names): equal exactly when unchanged."""
    from .surgical_engine import _chunked_owned_digest, _owned_digest
    value = {'scene': '', 'state': {name: engine.state[name] for name in names}}
    digest = _chunked_owned_digest(value)
    return digest if digest is not None else _owned_digest(value)


def _awake_before_tick(engine):
    """The cheap rest predicates, read before a tick: an active instrument (an open source never sleeps) and a brain
    shift still settling. When one fails the tick is awake and no state is copied or compared."""
    awake = []
    if any(slot['active'] for slot in engine.state['slots'].values()):
        awake.append('sources')
    shift = engine.state.get('brainShiftV1')
    if engine.__dict__.get('_brain_shift') is not None and (shift is None or shift['level'] != shift['settlingSteps']):
        if shift is not None or _brain_shift_may_start(engine):
            awake.append('brainShift')
    return awake


def _rest_snapshot(engine):
    """What the rest comparison needs from the state before a tick: copies of the fields the law names (the models
    with a tolerance and their groups) and one digest of every other field (the ledgers)."""
    from . import reference_paths
    from .surgical_engine import _detached

    # The engine copier preserves exact builtin leaves, order and aliases, and falls back to deepcopy for
    # unsupported types and custom copy hooks. Each model still has its own copy memo.
    detach = copy.deepcopy if reference_paths.use_reference('rest-snapshot-deepcopy') else _detached
    law = engine.state[FIELD]['restLaw']
    named = law['groups']
    models = {name: detach(engine.state[name]) for name in named if name in engine.state}
    ledgers = sorted(name for name in engine.state if name not in named and name not in ('elapsedSeconds', FIELD))
    return {'models': models, 'ledgers': ledgers, 'digest': _ledger_digest(engine, ledgers)}


def _rest(engine, before):
    """Rest predicates after a full world tick from the state ``before`` (taken by ``_rest_snapshot``).

    * sources and brainShift: read before the tick (``_awake_before_tick``);
    * fluid, mechanics, thermal, vascular: each field the declared rest law names changed by at most its
      ``tolerancePerSecond`` times the tick (model clocks excluded);
    * ledgers: every other field (contact seconds, exposure, removal, injuries, holds) is unchanged.
    Returns the names of the predicates that do not hold (empty: at rest).
    """
    world = engine.state[FIELD]
    law = world['restLaw']
    tick = 1. / world['rateHz']
    awake = []
    models = before['models']
    for name in sorted(set(models) | set(n for n in law['groups'] if n in engine.state)):
        old, new = models.get(name), engine.state.get(name)
        if old == new:
            continue
        group = law['groups'][name]
        rate = law['tolerancePerSecond'].get(name)
        change = _max_change(old, new, tuple(law['modelClocks'].get(name, ()))) if rate is not None else None
        if change is None or change > rate * tick:
            if group not in awake:
                awake.append(group)
    ledgers = sorted(name for name in engine.state if name not in law['groups'] and name not in ('elapsedSeconds', FIELD))
    if ledgers != before['ledgers'] or _ledger_digest(engine, ledgers) != before['digest']:
        awake.append('ledgers')
    return [name for name in _REST_PREDICATES if name in awake]


def _brain_shift_may_start(engine):
    from .surgical_brain_shift import access_open
    return access_open(engine)


def execute_advance(engine, action, duration, check):
    """A revision-3 ``advance``: exactly as many world ticks as its duration holds, every hand stationary.

    Each pass runs one tick and sets the elapsed time to the tick's derived time. A tick of an awake world runs
    the world tick; after it the rest predicates are evaluated (cheap ones before the tick), and when all hold the
    state records ``rest``. While ``rest`` is recorded a tick only counts the tick, until any other action wakes the
    world (every substep and quantum clears ``rest``). Rest is only recorded after a tick that ran. Deterministic
    from the state, so replay is exact.
    """
    from .surgical_engine import _checked_operation
    from . import surgical_injury as injury
    state = engine.state
    world = state[FIELD]
    ticks = ticks_of(engine, duration)
    rest_ticks = 0
    events = []
    count = len(state['injuryV1']['events']) if injury.converting(engine) else None
    if abs(state['elapsedSeconds'] - aligned(world)) > 1e-9:
        raise ValueError('WORLD_CLOCK_OUT_OF_STEP')
    engine.__dict__['_moving_hands'] = frozenset()
    try:
        for _ in range(ticks):
            if check is not None:
                _checked_operation(check)
            world = state[FIELD]
            if world.get('rest') is not None:
                world['ticks'] += 1
                state['elapsedSeconds'] = aligned(world)
                rest_ticks += 1
                continue
            awake = _awake_before_tick(engine)
            before = None if awake else _rest_snapshot(engine)
            state['elapsedSeconds'] = aligned(world, world['ticks'] + 1)
            engine._injury_seen = set()
            try:
                events.extend(world_tick(engine, action['slot']))
                _post_checks(engine)
            finally:
                engine.__dict__.pop('_injury_seen', None)
            world = state[FIELD]
            state['elapsedSeconds'] = aligned(world)
            _finalize_tick(engine)
            if before is not None:
                awake = _rest(engine, before)
                if not awake:
                    world['rest'] = {'sinceTick': world['ticks']}
            world['awake'] = awake
    finally:
        engine.__dict__.pop('_moving_hands', None)
    world = engine.state[FIELD]
    if count is not None:
        events.extend(copy.deepcopy(engine.state['injuryV1']['events'][count:]))
    events.append({'kind': 'world_advance', 'ticks': ticks, 'restTicks': rest_ticks, 'seconds': ticks / world['rateHz'],
                   'atRest': world.get('rest') is not None, 'awake': list(world.get('awake', []))})
    return {'status': 'accepted', 'reason': None, 'completedFraction': 1., 'events': events}


def _finalize_tick(engine):
    """What the engine does after every action (``finalize_action``, CUSA reconciliation), after each full tick, so a
    span of ticks reaches the same state in one action or in many (``combine``)."""
    from .surgical_effects import finalize_action
    from . import surgical_cusa_v4 as cusa_v4
    finalize_action(engine)
    if cusa_v4.PROPERTY in engine.state:
        cusa_v4.reconcile_removed(engine)


def wake(engine):
    """Any action other than an advance ends a rest (revision 3)."""
    world = engine.state.get(FIELD)
    if world is not None and world['revision'] == REVISION_3:
        world.pop('rest', None)


# ---------------------------------------------------------------------------
# Trajectory loop with broad-phase free flight


def _flight_allowed(engine, key, op, active, articulate):
    """Static conditions under which an inactive move may skip the narrow phase."""
    if engine.state[FIELD]['revision'] == REVISION_3:
        return _flight_allowed_3(engine, key, op, active, articulate)
    if active or articulate or op not in ('move', 'withdraw'):
        return False
    if engine.state['holds'] or engine._protected_ids or engine._cranial_access is not None:
        return False
    if engine._cranial_stages is not None:
        return False
    if any(slot['active'] for slot in engine.state['slots'].values()):
        return False
    if engine._operative:
        from . import surgical_operative_exposure as exposure
        if any(exposure.holding(engine, hand) for hand in engine.state['slots']):
            return False
        instrument = engine.state['slots'][key]['instrument']
        if instrument in ('dressing_forceps', 'craniotome') or key == getattr(engine, '_field_dressing_hand', None):
            return False
    return True


def _flight_allowed_3(engine, key, op, active, articulate):
    """Revision 3's static conditions: the moving hand is inactive and holds nothing; the others may be active or hold.

    Clearance proof of a free-flight run (``run_trajectory``): between two world
    ticks nothing but the moving hand changes the world, because every other
    effect runs on world ticks only and the run ends at the next owed tick. So
    the occupancy, the other instruments' poses, the held patches (whose cells
    the occupancy carries at their held offsets) and the placed objects are fixed
    over the run, and the run is contact-free exactly when every swept cover of
    the moving hand misses the occupancy (``_first_contact`` through ``_covers``,
    a superset of ``touched``), every capsule of the other instruments
    (``pair_conflict`` after separation) and every placed object
    (``_objects_clear`` or the per-substep ``check_motion``); a held specimen of
    another hand is checked per substep (``check_specimen``). After each tick the
    rest of the path is queried again. Any refusal inside the run restores its
    start and replays it through the narrow phase.
    """
    if active or articulate or op not in ('move', 'withdraw', 'place'):
        return False
    if key in engine.state['holds'] or engine._protected_ids or engine._cranial_access is not None:
        return False
    if engine._cranial_stages is not None:
        return False
    if engine.state['slots'][key]['active']:
        return False
    if engine._operative:
        from . import surgical_operative_exposure as exposure
        if exposure.holding(engine, key):
            return False
        instrument = engine.state['slots'][key]['instrument']
        if instrument in ('dressing_forceps', 'craniotome') or key == getattr(engine, '_field_dressing_hand', None):
            return False
    return True


def _others_clear(engine, key):
    """Every other inserted hand touches no tissue (its contact ledgers stay unchanged)."""
    from . import surgical_cusa_flat_tip as flat_tip
    queries = []
    for hand, slot in sorted(engine.state['slots'].items()):
        if hand == key or not slot['inserted']:
            continue
        tool = engine.tools[slot['instrument']]
        params = engine.parameters(slot)
        if not engine._operative:
            queries.append((slot['position'], slot['position'], params['radiusMm']))
        # The open CUSA tube (tip revision 3) collides with its wall ring, not the profile sphere that fills its bore.
        queries.extend((a, b, radius) for a, b, radius, _ in flat_tip.contact_parts(engine, slot, params=params))
    return not queries or not any(len(cells) for cells in engine.touched_many(tuple(queries)))


def _sweep_function(engine, key, slot):
    from .surgical_motion import axial_dissector_sweep, swept_envelopes
    fixed_passive_dissector = slot['instrument'] == 'dissector' and getattr(engine, '_fixed_dissector_extent', False)
    if engine._axial_tool_sweep and fixed_passive_dissector:
        return axial_dissector_sweep
    return swept_envelopes


def _first_contact(engine, key, poses, start_pose):
    """Index of the first pose whose swept motion touches tissue or another tool (len(poses) if none), and every sweep."""
    from .surgical_engine import _capsules_separated
    from .surgical_motion import envelopes, pair_conflict
    slot = engine.state['slots'][key]
    tool = engine.tools[slot['instrument']]
    params = engine.parameters(slot)
    sweep_params = engine._sweep_parameters(key, slot) if engine._operative else params
    sweep = _sweep_function(engine, key, slot)
    others = [envelopes(engine.tools[other['instrument']], engine.parameters(other), other['position'], other['quaternion'])
              for other_key, other in engine.state['slots'].items() if other_key != key]
    queries, owners, sweeps = [], [], []
    previous = {'position': start_pose['position'], 'quaternion': start_pose['quaternion'],
                **{k: v for k, v in slot.items() if k not in ('position', 'quaternion')}}
    conflict = len(poses)
    for index, (p, q) in enumerate(poses):
        end = {'position': p, 'quaternion': q}
        swept = sweep(tool, sweep_params, previous, end)
        sweeps.append(swept)
        if not engine._operative:
            queries.append((previous['position'], p, params['radiusMm'])); owners.append(index)
        for a, b, radius, _ in swept:
            queries.append((a, b, radius)); owners.append(index)
        if conflict == len(poses):
            for other in others:
                if not _capsules_separated(swept, other, pair_conflict) and pair_conflict(swept, other):
                    conflict = index
                    break
        previous = {**previous, 'position': p.tolist(), 'quaternion': q.tolist()}
    first = conflict
    for owner, cells in zip(owners, _covers(engine, queries)):
        if owner >= first:
            break
        if len(cells):
            first = owner
            break
    return first, sweeps


def _covers(engine, queries):
    """Material contacts of every capsule, as ``touched`` gives them, or a conservative superset.

    The full-cell covers come from the batched native kernel against the
    current occupancy. When their union holds no material and no vessel-lumen
    section lies within the run's bounds, every capsule is contact-free and one
    empty result per query is returned. Otherwise each capsule gets the
    unrefined occupancy contacts plus the vessel-lumen refinement ``touched``
    applies; the removal field's refinement only drops contacts, so leaving it
    out can only send a free substep to the narrow phase.
    """
    from .geometry import capsule_voxel_indices_batch
    if not queries:
        return ()
    if ('sourcePialBoundaryV1' in engine.state or
            engine.scene.properties.get('gliomaMaterialsV1', {}).get('vesselMotionModel')):
        return tuple(engine.touched(*query) for query in queries)
    check = getattr(engine, '_transition_check', None)
    cache = engine._cell_cover_cache
    shape = engine.grid.shape
    # The cover cache's own canonical values and kernel, without filling its LRU
    # with one-off free-flight capsules.
    prepared = [cache._query_values(*query)[0] for query in queries]
    covers = []
    for begin in range(0, len(prepared), 64):
        for indices in capsule_voxel_indices_batch(engine.grid, tuple(prepared[begin:begin + 64]), check=check,
                                                   _candidate_grid=cache._candidate_grid):
            covers.append(np.ravel_multi_index(indices.T, shape) if len(indices) else np.zeros(0, np.int64))
    owner = engine.occupancy()
    union = np.unique(np.concatenate(covers)) if covers else np.zeros(0, np.int64)
    lumen = 'vesselLumenV1' in engine.state
    if not owner.material_ids(union):
        if not lumen:
            return tuple(() for _ in queries)
        from .surgical_vessel_lumen import _candidate_sections
        points = np.array([point for a, b, _ in queries for point in (a, b)], dtype=float)
        radius = max(float(r) for _, _, r in queries)
        if next(_candidate_sections(engine, points.min(axis=0), points.max(axis=0), radius), None) is None:
            return tuple(() for _ in queries)
    result = []
    from contextlib import nullcontext
    from . import surgical_world_state as world_state
    scope = nullcontext()
    if lumen and world_state.active(engine):
        # The state is fixed during this query, so each section's wall geometry
        # (lost owners, missing spans, pieces, bounds, junctions, opening) is
        # derived once per broad-phase run instead of once per capsule.
        from .surgical_vessel_lumen import unchanged_state
        scope = unchanged_state(engine)
    with scope:
        for query, cells in zip(queries, covers):
            contacts = owner.material_ids(cells)
            if lumen:
                from .surgical_vessel_lumen import refine_contacts
                contacts = refine_contacts(engine, *query, contacts)
            result.append(contacts)
    return result


def _objects_clear(engine, sweeps):
    """True when every placed operative object is provably clear of the whole run's sweep."""
    from .surgical_engine import _capsules_separated
    from .surgical_motion import pair_conflict
    from .surgical_operative_exposure import PROPERTY, object_envelopes
    objects = [o for o in engine.state[PROPERTY]['objects'] if o['status'] != 'retrieved']
    if any(o.get('fieldDressingRevision') == 2 for o in objects):
        return False
    capsules = [capsule for swept in sweeps for capsule in swept]
    return all(_capsules_separated(capsules, object_envelopes(engine, obj), pair_conflict) for obj in objects)


_access_tools = frozenset(('cusa', 'cortical_probe', 'brain_retractor', 'bipolar_forceps', 'frazier_suction', 'irrigation',
                           'tumor_forceps', 'micro_scissors', 'subcortical_probe', 'dissector', 'scalpel'))


def _access_check(engine, key, p):
    """``surgical_operative_exposure.check_motion``'s closed-access depth test, without its object loop."""
    from .surgical_operative_exposure import PROPERTY, _access, _source
    if engine.state['slots'][key]['instrument'] not in _access_tools:
        return
    dura = _source(engine, 'dura')
    outward = np.asarray(dura['outward'])
    offset = np.asarray(p) - dura['restCenterMm']
    depth = offset @ outward
    if depth < -0.5 and not _access(engine):
        footprint = engine.scene.properties[PROPERTY].get('accessDepthFootprintMm')
        if footprint is None or np.linalg.norm(offset - depth * outward) <= footprint:
            raise ValueError('OPERATIVE_INTRACRANIAL_ACCESS_CLOSED')


def _free_flight(engine, key, op, poses, sweeps, dt, check):
    """Advance ``poses`` kinematically; return world-tick events. Raises on any refusal."""
    from .surgical_engine import _checked_operation, finite
    from . import surgical_drilling_v2 as drill
    from . import surgical_bipolar_thermal as bipolar_heat
    from . import surgical_injury as injury
    slot = engine.state['slots'][key]
    state = engine.state
    world = state[FIELD]
    if engine._operative:
        from . import surgical_operative_exposure as exposure
        # Objects cannot move inside free flight, so one screen covers the run.
        objects_clear = _objects_clear(engine, sweeps)
    rest = hasattr(engine, '_bone_rest')
    if rest:
        from .surgical_bone_rest import check_tool
    third = world['revision'] == REVISION_3
    specimens = []
    if third and engine._operative and state['holds']:
        from .surgical_specimen_sweep import check as check_specimen
        specimens = [hand for hand in state['holds']
                     if hand != key and state['slots'][hand]['instrument'] == 'tumor_forceps']
    if third and op == 'place' and engine._operative and rest:
        from .surgical_exterior import require_outside_plane
    events = []
    span = 0.
    for (p, q), swept in zip(poses, sweeps):
        if check is not None:
            _checked_operation(check)
        if engine._operative:
            # Revision 1's per-substep placed-object and bone-rest checks (pure).
            if objects_clear:
                _access_check(engine, key, p)
            else:
                exposure.check_motion(engine, key, op, p, q)
            if rest:
                check_tool(engine, swept)
                if third and op == 'place':
                    require_outside_plane(engine, swept)
            for hand in specimens:
                check_specimen(engine, hand, key, swept, state['holds'][hand]['offset'])
        previous = finite(slot['position'], 3)
        slot.update(position=p.tolist(), quaternion=q.tolist())
        if op != 'place':
            slot['inserted'] = True
        state['elapsedSeconds'] += dt
        state['travelMm'] += float(np.linalg.norm(p - previous))
        span += dt
        if third:
            if due(world, state['elapsedSeconds']) > 0:
                count = len(state['injuryV1']['events']) if injury.converting(engine) else None
                engine._injury_seen = set()
                try:
                    events.extend(advance_world(engine, key))
                finally:
                    engine.__dict__.pop('_injury_seen', None)
                if count is not None:
                    events.extend(copy.deepcopy(state['injuryV1']['events'][count:]))
            continue
        if due(world, state['elapsedSeconds']) > 0:
            # Heat stored by earlier contacts cools over the elapsed span (no
            # power is queued in free flight) before the world tick.
            drill.begin_step(engine); bipolar_heat.begin_step(engine)
            drill.end_step(engine, span); bipolar_heat.end_step(engine, span)
            span = 0.
            count = len(state['injuryV1']['events']) if injury.converting(engine) else None
            engine._injury_seen = set()
            try:
                events.extend(advance_world(engine, key))
            finally:
                engine.__dict__.pop('_injury_seen', None)
            if count is not None:
                events.extend(copy.deepcopy(state['injuryV1']['events'][count:]))
    if span and not third:
        drill.begin_step(engine); bipolar_heat.begin_step(engine)
        drill.end_step(engine, span); bipolar_heat.end_step(engine, span)
    return events


_flight_counters = {'freeSubsteps': 0, 'narrowSubsteps': 0, 'broadQueries': 0, 'replays': 0}


def counters():
    return dict(_flight_counters)


def reset_counters():
    for name in _flight_counters:
        _flight_counters[name] = 0


def _tube_admission(engine, key, p, quat):
    """The moving tube's pose as its compliant contact admits it (``tubeContactRevision``, Hex8 revision 4).

    Returns (position, quaternion, stop reason or None, events). Without the declaration, for other
    tools, or with no tissue of the patch in reach it returns the proposal unchanged.
    """
    from . import surgical_passive_contact as passive
    slot = engine.state['slots'][key]
    result = passive.admit_tube_pose(engine, key, p, quat,
                                     previous={'position': slot['position'], 'quaternion': slot['quaternion']})
    if result is None or result['status'] in ('clear', 'indenting', 'relieving'):
        return p, quat, None, ()
    return (np.asarray(result['position'], float), np.asarray(result['quaternion'], float),
            'TUBE_CONTACT_LIMIT', result['events'])


def run_trajectory(engine, key, op, segments, active, duration, total, articulate,
                   jaw_target, previous_jaw, progress_reason, cusa_v3, check, events):
    """Revision 2's trajectory loop: revision 1's narrow phase plus broad-phase free flight."""
    from . import reference_paths
    from . import surgical_engine as se
    from .surgical_motion import _trajectory_quaternion
    Rotation, Slerp = se.Rotation, se.Slerp
    done = 0
    reason = None
    contact_position = None
    path_fraction = None
    completed_length = 0.
    shared_rollback = (se._microstep_checkpoint is se._STOCK_MICROSTEP_CHECKPOINT
                       and not reference_paths.use_reference('rollback'))
    dt = duration / total
    flight = _flight_allowed(engine, key, op, active, articulate)
    world = engine.state[FIELD]
    from . import surgical_rollback_journal as rollback_journal
    from . import surgical_world_state as world_state
    # Sparse rollback copies and a redo journal (surgical_rollback_journal);
    # the reference keeps one copy per substep and per free-flight run.
    journal = rollback_journal.Journal(engine) if rollback_journal.enabled(shared_rollback) else None

    def checkpoint():
        if journal is not None:
            journal.before()
            return None, (), None
        if shared_rollback:
            old, restore = se._shared_ledger_checkpoint(engine.state)
        else:
            old, restore = se._microstep_checkpoint(engine.state), ()
        savepoint = None
        if '_wall_transition' in engine.__dict__:
            from .surgical_material_boundary import save_wall_checkpoint
            savepoint = save_wall_checkpoint(engine, old)
        return old, restore, savepoint

    def roll_back(old, restore, savepoint):
        if journal is not None:
            journal.rollback()
            return
        engine.state = old
        if savepoint is not None:
            from .surgical_material_boundary import restore_wall_checkpoint
            restore_wall_checkpoint(engine, savepoint)
        se._restore_ledgers(restore)

    def stop_now(error):
        code = str(error).split(':', 1)[0]
        return ((code == 'PROTECTED_STRUCTURE' and not getattr(engine, '_restoring_legacy_guard_partial', False))
                or engine._cranial_access is not None
                or code.startswith(('CRANIAL_ACCESS_', 'CRANIOTOMY_', 'BONE_FLAP_', 'VESSEL_WALL_SWEEP_')))

    def substep(p, quat, index):
        """One narrow-phase substep, the ``index``-th of the action (also its journal replay)."""
        try:
            if articulate and engine._operative:
                engine._operative_prior_jaw = (key, engine.parameters(engine.state['slots'][key])['jawOpeningMm'])
            if articulate:
                engine.state['slots'][key]['parameters']['jawOpeningMm'] = (
                    jaw_target if index + 1 == total else previous_jaw + (jaw_target - previous_jaw) * (index + 1) / total)
            return engine._substep(key, op, p, quat, active, dt)
        finally:
            if articulate and engine._operative:
                engine.__dict__.pop('_operative_prior_jaw', None)

    def narrow(p, quat):
        nonlocal done, reason, contact_position
        if check is not None: se._checked_operation(check)
        # tubeContactRevision: a tube in compliant contact advances to its admitted pose and stops at the limit.
        p, quat, tube_stop, tube_events = _tube_admission(engine, key, p, quat)
        old, restore, savepoint = checkpoint()
        try:
            delta_events = substep(p, quat, done)
        except ValueError as error:
            if check is not None: se._checked_operation(check)
            if stop_now(error):
                raise
            roll_back(old, restore, savepoint)
            reason = str(error)
            contact_position = p.tolist()
            return False
        if journal is not None:
            journal.record(lambda index=done: substep(p, quat, index))
        events.extend(delta_events)
        done += 1
        _flight_counters['narrowSubsteps'] += 1
        if tube_stop is not None:
            events.extend(tube_events)
            reason, contact_position = tube_stop, p.tolist()
            return False
        return True

    for start, end, n in segments:
        interpolation = Slerp([0, 1], Rotation.from_quat([start['quaternion'], end['quaternion']]))
        quaternion_chunk = None
        poses = []
        for j in range(n):
            t = (j + 1) / n
            p = ((1 - t) * se.finite(start['position'], 3) + t * se.finite(end['position'], 3))
            quat, quaternion_chunk = _trajectory_quaternion(interpolation, j, n, quaternion_chunk, Rotation, Slerp)
            if quat is None:
                quat = interpolation(t).as_quat()
            poses.append((p, quat))
        j = 0
        while j < n and not reason:
            if not flight:
                narrow(*poses[j]); j += 1
                continue
            # The run up to and including the next owed world tick.
            elapsed = engine.state['elapsedSeconds']
            stop = j
            while stop < n - 1 and stop - j < FREE_FLIGHT_BATCH - 1:
                elapsed += dt
                if due(world, elapsed) > 0:
                    break
                stop += 1
            run = poses[j:stop + 1]
            first, sweeps = len(run), []
            with world_state.unchanged_world(engine):
                # The broad phase only queries: one keyed occupancy owner serves it all.
                # Revision 3 accounts the other hands' contacts on world ticks, which free flight runs.
                if engine.state[FIELD]['revision'] == REVISION_3 or _others_clear(engine, key):
                    slot = engine.state['slots'][key]
                    first, sweeps = _first_contact(engine, key, run, {'position': slot['position'], 'quaternion': slot['quaternion']})
                    _flight_counters['broadQueries'] += 1
                else:
                    first = 0
            if first:
                old, restore, savepoint = checkpoint()
                ticks_before = engine.state[FIELD]['ticks']
                try:
                    events_before = len(events)
                    events.extend(_free_flight(engine, key, op, run[:first], sweeps[:first], dt, check))
                except ValueError:
                    # Any refusal inside free flight replays the run through the
                    # narrow phase, which stops (or raises) exactly as revision 1.
                    # (``world`` keeps naming the pre-rollback clock dict, as it
                    # always has; it only shapes how later runs are split.)
                    if check is not None: se._checked_operation(check)
                    roll_back(old, restore, savepoint)
                    del events[events_before:]
                    _flight_counters['replays'] += 1
                    for p, quat in run[:first]:
                        if not narrow(p, quat):
                            break
                    j += first
                    continue
                if journal is not None:
                    # A free-flight run replays as itself; it costs its world ticks.
                    journal.record(lambda poses=run[:first], swept=sweeps[:first]:
                                   _free_flight(engine, key, op, poses, swept, dt, check),
                                   1 + engine.state[FIELD]['ticks'] - ticks_before)
                done += first
                _flight_counters['freeSubsteps'] += first
                j += first
            for p, quat in run[first:]:
                if not narrow(p, quat):
                    break
                j += 1
        if reason: break
        segment_length = float(np.linalg.norm(np.subtract(end['position'], start['position'])))
        if len(segments) > 1 and active and progress_reason:
            remaining = float(np.linalg.norm(np.subtract(engine.state['slots'][key]['position'], end['position'])))
            if remaining > 1e-5:
                length = sum(float(np.linalg.norm(np.subtract(b['position'], a['position']))) for a, b, _ in segments)
                path_fraction = (completed_length + max(0., segment_length - remaining)) / max(length, 1e-15)
                reason = progress_reason
                contact_position = engine.state['slots'][key]['position'][:]
                events.append({'kind': 'cusa_contact_dwell' if cusa_v3 else 'drill_contact_dwell', 'position': contact_position,
                               'remainingPathMm': length * (1. - path_fraction)})
                break
        completed_length += segment_length
    return done, reason, contact_position, path_fraction
