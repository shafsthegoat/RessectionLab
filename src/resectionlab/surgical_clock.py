"""Versioned scheduling of persistent instruments on the engine's physical time.

Revision 1 is explicitly enabled by a replayed configure action. The absent
revision retains historical transitions. This schedules existing research laws;
it does not calibrate them or claim continuous simultaneous tool trajectories.
"""
from __future__ import annotations

import numpy as np

REVISION = 1
MAX_STEP_SECONDS = .1


def enabled(engine):
    return engine.state.get('physicalClockRevision') == REVISION


def configure(engine):
    # The finite-blade experiment has its own prescribed integration and must
    # not advertise a clock it does not execute.
    if 'planarBladeManeuverV1' in engine.scene.properties:
        raise ValueError('SHARED_CLOCK_UNSUPPORTED_PLANAR_MANEUVER')
    if 'retractorSurfaceContactV1' in engine.scene.properties:
        raise ValueError('SHARED_CLOCK_UNQUALIFIED_SURFACE_CONTACT')
    engine.state['physicalClockRevision'] = REVISION
    return {'kind': 'physical_clock_enabled', 'revision': REVISION}


def descriptor():
    return {'revision': REVISION, 'maxStepSeconds': MAX_STEP_SECONDS,
            'effectOrder': ['left', 'right'], 'coupling': 'instrument-effects-then-fields',
            'activation': 'persistent-switch-or-current-action',
            'scope': 'bounded sequential motion with persistent stationary other hand'}


def _open_flat_tube(engine, slot, params):
    """The flat-tip module when this slot carries the open annular CUSA tube (cusaTipRevision 3), else None."""
    if slot['instrument'] != 'cusa' or 'operativeToolProfileV1' not in params:
        return None
    from . import surgical_cusa_flat_tip as flat_tip
    if params['operativeToolProfileV1'] != flat_tip.profile_index() or not flat_tip.enabled(engine):
        return None
    return flat_tip if flat_tip.open_bore(engine) else None


def advance_instruments(engine, key, op, p, q, active, dt, working_cells, eligible, *, hands=None, holds=True):
    """Validate contacts, apply each active tool once, and account contact time.

    Contacts are collected before either effect. Effects execute in stable slot
    order, independent of which hand owns an inspection. Current-tip removal
    queries still see preceding effects in that declared order. Global solvers,
    cooling, fluids, vascular evolution and elapsed time run once in the caller.

    Stepping revision 3 (surgical_world_clock) splits the call: a narrow substep
    passes ``hands={key}, holds=False`` (only the moving hand's own contact), and
    each world tick passes the hands without a control in that interval with
    ``key=None`` and ``holds=True`` (their contacts, effects and the held
    patches' contact seconds, on the tick's ``dt``). The defaults are the
    revision 1 and 2 call, unchanged.
    """
    from . import surgical_injury as injury
    from .surgical_motion import envelopes
    from .surgical_tools import TOOLS

    # Earlier injury profiles retain their archived shared-clock refusals.
    clock_injury = injury.converting(engine) and engine._injury['schema'] == injury.SHARED_CLOCK_SCHEMA
    records = []
    for hand in sorted(engine.state['slots']):
        if hands is not None and hand not in hands:
            continue
        slot = engine.state['slots'][hand]
        acting = hand == key
        effective = bool(active if acting else slot['active'])
        if not (effective or slot['inserted'] or acting and op not in ('inspect', 'place', 'exchange')):
            continue
        tool = getattr(engine, 'tools', TOOLS)[slot['instrument']]
        params = engine.parameters(slot)
        position = p if acting else np.asarray(slot['position'])
        quaternion = q if acting else np.asarray(slot['quaternion'])
        if acting:
            contacts = set(working_cells)
            effect_cells = eligible
        else:
            operative = getattr(engine, '_operative', False)
            tip = set() if operative else set(engine.touched(position, position, params['radiusMm']))
            revised = operative or (engine.state.get('toolMechanicsRevision') in (1, 2)
                and tool['effect'] not in ('remove', 'suction', 'irrigate', 'probe'))
            contacts = set() if revised else set(tip)
            frazier_contact = frazier_tube = False
            if slot['instrument'] == 'frazier_suction' and 'tissueMechanicsV3' in engine.state:
                from . import surgical_frazier_contact as frazier
                frazier_contact = frazier.enabled(engine, slot)
                frazier_tube = frazier.exact_tube(engine, slot)
            open_tube = _open_flat_tube(engine, slot, params)
            if open_tube is not None:
                # cusaTipRevision 3: the open tube's metal is tested exactly; the profile's
                # 'flat-annular-tip' sphere fills the open bore and would report phantom contacts.
                contacts.update(open_tube.pose_contacts(engine, position, quaternion))
            if frazier_tube:
                metal, aperture = frazier.tube_working(engine, slot)
                contacts.update(metal | aperture)
            for capsule in envelopes(tool, params, position, quaternion):
                a, b, radius, part = capsule
                if (open_tube is not None or frazier_tube) and part != 'shaft':
                    continue
                cells = set(engine.touched(a, b, radius))
                if part == 'shaft':
                    # The hand's held and compliant cells matter only against a contact (none: nothing to ask).
                    from . import reference_paths
                    obstructing = (cells - engine._shaft_held_cells(hand)
                                   if cells or reference_paths.use_reference('shaft-held-lazy') else cells)
                    if obstructing:
                        if not clock_injury:
                            raise ValueError('SHAFT_COLLISION:' + hand)
                        injury.admit(engine, 'SHAFT_COLLISION:' + hand, obstructing, hand,
                                     'apply', dt, params, active=effective)
                else:
                    if frazier_contact:
                        cells = frazier.refine_working(engine, cells, capsule, slot, slot)
                    contacts.update(cells)
            effect_cells = sorted(contacts if revised else tip)
        permitted = set()
        if getattr(engine, '_operative', False):
            from .surgical_operative_exposure import permits_contact
            permitted = permits_contact(engine, hand, op if acting else 'apply', contacts)
        from . import surgical_vessel_rods as rods
        compliant = rods.compliant_cells(engine, contacts) if rods.allows_tip_contact(
            engine, hand, op if acting else 'apply') else set()
        permitted.update(compliant)
        if effective and slot['instrument'] == 'cusa':
            from . import surgical_cusa_v4 as cusa_v4
            if cusa_v4.enabled(engine):
                permitted.update(cusa_v4.spared_contacts(engine, contacts))
        if effective and tool['materials'] and any(
                engine.by_label[int(engine.scene.labels.flat[cell])]['material'] not in tool['materials']
                for cell in contacts - permitted):
            if not clock_injury:
                raise ValueError('ACTIVE_TOOL_UNSUPPORTED_MATERIAL:' + hand)
            unsupported = [cell for cell in contacts - permitted
                           if engine.by_label[int(engine.scene.labels.flat[cell])]['material'] not in tool['materials']]
            reason = 'UNSUPPORTED_MATERIAL' if acting else 'OTHER_ACTIVE_TOOL_UNSUPPORTED_MATERIAL:' + hand
            # admit coalesces each cell with the swept check in this same microstep.
            injury.admit(engine, reason, unsupported, hand, op if acting else 'apply', dt, params, active=True)
        effect_cells = [cell for cell in effect_cells if cell not in compliant
                        and (cell in permitted or engine.by_label[int(engine.scene.labels.flat[cell])]['material'] in tool['materials'])]
        records.append((hand, tool, params, position, quaternion, effective, contacts, effect_cells))

    events = []
    contact_cells = set()
    vessels = set()
    v2 = bool(engine.scene.properties.get('tissuePhysicsV2'))
    injured_here = set()
    if clock_injury and engine.__dict__.get('_injury_seen'):
        injured_here = engine._injury_seen.intersection(engine.state['removed'])
    for hand, tool, params, position, quaternion, effective, contacts, effect_cells in records:
        if effective:
            operation = op if hand == key else 'apply'
            if injured_here:
                effect_cells = [cell for cell in effect_cells if cell not in injured_here]
            effects = engine._effect(hand, operation, effect_cells, position, quaternion, dt)
            if getattr(engine._cranial_access, 'method', None) == 'milling':
                effects = [{**effect, 'sourceSlot': hand,
                            'instrumentId': engine.state['slots'][hand]['instrument'],
                            'effectOperation': operation} for effect in effects]
            events.extend(effects)
        vessel_cells = []
        for cell in sorted(contacts):
            material = engine.by_label[int(engine.scene.labels.flat[cell])]['material']
            engine.state['materialExposure'][material] = engine.state['materialExposure'].get(material, 0.) + dt
            if material == 'vessel': vessel_cells.append(cell)
        vessels.update(vessel_cells)
        if v2:
            from .surgical_vessels_v2 import contact
            contact(engine, vessel_cells, dt, params['forceN'] if effective else 0.)
        if tool['effect'] in ('elevate', 'dissect'):
            contact_cells.update(contacts)
    engine.state['vesselEncounters'] = sorted(set(engine.state['vesselEncounters']) | vessels)
    if holds:
        for hold in engine.state['holds'].values(): contact_cells.update(hold['cells'])
    contact_cells.difference_update(engine.state['removed'])
    for cell in sorted(contact_cells):
        name = str(cell)
        engine.state['contact'][name] = engine.state['contact'].get(name, 0.) + dt
    return events
