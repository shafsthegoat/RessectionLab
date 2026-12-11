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
FIELD = 'worldClockV2'
RATE_HZ = 10
FREE_FLIGHT_BATCH = 256


def enabled(engine):
    return FIELD in engine.state


def descriptor(engine=None):
    state = engine.state.get(FIELD) if engine is not None else None
    return {'revision': REVISION, 'worldRateHz': state['rateHz'] if state else RATE_HZ,
            'motionClock': 'revision-1 spatial substeps (0.333 mm or 0.1 s)',
            'worldClock': ['brain shift', ('local hex continuum' if engine is not None and 'tissueMechanicsV3' in engine.state
                                          else 'tissue lattice (internal 1/120 s)'), 'suction-traction support',
                           'post-deformation shaft recheck', 'vascular graph', 'bleeding and fluid fields'],
            'motionCoupled': ['guards and refusals', 'injury admission', 'tool effects', 'contact seconds',
                              'material exposure', 'drill and bipolar heat'],
            'broadPhase': 'batched swept-cover query per world interval; contact-free prefix advances kinematically',
            'parameterSource': 'assumed-research'}


def configure(engine, rate_hz=None):
    """Declare revision 2 at ``rate_hz`` (the action's ``worldClockHz``; ``RATE_HZ`` when omitted).

    The rate is part of the declared model: it is stored in the state and
    replays with the recording, so changing ``RATE_HZ`` never alters a
    recording that declared its rate.
    """
    from . import surgical_clock
    from . import surgical_vessel_rods as rods
    if FIELD in engine.state:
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
    engine.state[FIELD] = {'revision': REVISION, 'rateHz': rate,
                           'originSeconds': float(engine.state['elapsedSeconds']), 'ticks': 0}
    return {'kind': 'stepping_revision_enabled', 'revision': REVISION, 'worldRateHz': rate}


def due(state, elapsed):
    """World ticks owed at simulated time ``elapsed`` (the motion clock's)."""
    return int(math.floor((elapsed - state['originSeconds']) * state['rateHz'] + 1e-9)) - state['ticks']


def world_tick(engine, key, *, active_hand=None):
    """Advance passive physics by one world period, in revision 1's order."""
    from . import surgical_deformation_v2 as brain
    from . import surgical_vessels_v2 as vessel
    from . import surgical_injury as injury
    from . import surgical_suction_traction as suction_traction
    from .surgical_effects import tick_fields
    from .surgical_motion import envelopes
    state = engine.state[FIELD]
    dt = 1. / state['rateHz']
    events = []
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
    for position, (shaft_key, shaft_slot) in enumerate(slots.items()):
        own_held = engine._shaft_held_cells(shaft_key)
        if plan is None:
            plan, contacts = _shaft_plan(engine, list(slots.items())[position:])
        rows = plan[shaft_key]
        for index, (a, b, radius, part) in enumerate(rows):
            if part != 'shaft':
                continue
            cells = contacts.get((shaft_key, index)) if contacts is not None else None
            if cells is None:
                cells = engine.touched(a, b, radius)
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
    """Run every world tick owed at the current motion time, then the post checks."""
    state = engine.state[FIELD]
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
    drill.end_step(engine, dt)
    bipolar_heat.end_step(engine, dt)
    _post_checks(engine)
    events.extend(advance_world(engine, key, active_hand=active_hand))
    if injury_count is not None:
        events.extend(copy.deepcopy(engine.state['injuryV1']['events'][injury_count:]))
        engine.__dict__.pop('_injury_seen', None)
    return events


# ---------------------------------------------------------------------------
# Trajectory loop with broad-phase free flight


def _flight_allowed(engine, key, op, active, articulate):
    """Static conditions under which an inactive move may skip the narrow phase."""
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
        previous = finite(slot['position'], 3)
        slot.update(position=p.tolist(), quaternion=q.tolist())
        slot['inserted'] = True
        state['elapsedSeconds'] += dt
        state['travelMm'] += float(np.linalg.norm(p - previous))
        span += dt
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
    if span:
        drill.begin_step(engine); bipolar_heat.begin_step(engine)
        drill.end_step(engine, span); bipolar_heat.end_step(engine, span)
    return events


_flight_counters = {'freeSubsteps': 0, 'narrowSubsteps': 0, 'broadQueries': 0, 'replays': 0}


def counters():
    return dict(_flight_counters)


def reset_counters():
    for name in _flight_counters:
        _flight_counters[name] = 0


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
            return None, ()
        if shared_rollback:
            return se._shared_ledger_checkpoint(engine.state)
        return se._microstep_checkpoint(engine.state), ()

    def roll_back(old, restore):
        if journal is not None:
            journal.rollback()
            return
        engine.state = old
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
        old, restore = checkpoint()
        try:
            delta_events = substep(p, quat, done)
        except ValueError as error:
            if check is not None: se._checked_operation(check)
            if stop_now(error):
                raise
            roll_back(old, restore)
            reason = str(error)
            contact_position = p.tolist()
            return False
        if journal is not None:
            journal.record(lambda index=done: substep(p, quat, index))
        events.extend(delta_events)
        done += 1
        _flight_counters['narrowSubsteps'] += 1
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
                if _others_clear(engine, key):
                    slot = engine.state['slots'][key]
                    first, sweeps = _first_contact(engine, key, run, {'position': slot['position'], 'quaternion': slot['quaternion']})
                    _flight_counters['broadQueries'] += 1
                else:
                    first = 0
            if first:
                old, restore = checkpoint()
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
                    roll_back(old, restore)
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
