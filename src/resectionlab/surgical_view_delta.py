"""Field-level delta replies for live practice steps (``resectionlab.view-delta.v1``).

A live practice step at the episode endpoint answers with the whole view today. Most of it does not change
from one held 0.1 s step to the next (on the late real-head state 40 of 56 fields, 5.5 of 5.7 MB). Here the
bridge keeps, per session, the reply the client last received (its ``viewToken``), and a step whose request
names that token (``viewBase``) answers with only what changed:

* ``view`` holds the changed top-level view fields (always ``stateId``). An append-only ledger (the view's
  ``observations`` and ``history``, the reply's ``timeline``) is sent as its tail: the client keeps its first
  ``from`` entries and appends the tail.
* ``viewDelta`` = ``{schema, base, changed, removed, ledgers, carried}``: ``changed`` names every view field
  sent, ``removed`` the fields the full view no longer has, ``ledgers`` the ``from`` of each tail (view
  fields; ``timeline`` for the reply's own timeline), ``carried`` the reply fields the client copies from
  its base reply, and, when ``removed`` changed, ``removedCells: {added, dropped}`` (sorted cell ids).
* ``viewToken`` names the reply just sent; it is the next request's ``viewBase``. Only a request that carries
  ``viewBase`` (the empty string when the client holds nothing yet: a practice start, resume or inspect) is
  answered with a token; every other reply is exactly as before.

Fields the client holds are not built at all when the engine can tell cheaply that they did not change:
each top-level state key of the new state is compared with the base engine's (identity first, then value;
0.2-0.4 ms on the late state) and a field in ``DEPENDS`` is omitted from ``SurgicalEngine.view`` when none
of the keys it reads changed and the scene, protection and scenario declarations are the same objects.
Every other field is built and compared with the value the client holds; equal values are not sent.

Anything else is a full reply with a new token: no token or another token, a reconnect (a new process has a
new nonce), another case or episode, a seek or any other request in between (``flush_before`` drops the
base), an engine that is not the plain ``SurgicalEngine`` the base was built from, or a ledger whose prefix
is not the base's. A client that does not send ``viewBase`` always receives full replies. The client
reconstructs the full view from its base and the delta, so every consumer sees the same object as before;
it must keep the views it receives unmodified.
"""
import copy
import json
import secrets

from . import reference_paths
from .surgical_engine import SurgicalEngine
from .surgical_fluid_hydrostatic import FIELD as FLUID_LAW

SCHEMA = 'resectionlab.view-delta.v1'

# View fields copied from one state key each (SurgicalEngine.view).
DIRECT = ('removed', 'cuts', 'holds', 'contact', 'thermal', 'fluid', 'cutEdges', 'separatedAttachments',
          'transectedEdges', 'flapComponents', 'debris', 'sources', 'meshCutEdges', 'meshSeams',
          'vesselConnections', 'vesselWounds', 'deformationModel', 'drillingV2', 'vesselsV2', 'vascularGraphV1',
          'bipolarThermalV1', 'cusaV3', 'cusaV4', 'suctionTractionV1')
# The state keys each skippable view field reads, given the same STATIC_ATTRIBUTES. Audited readers:
#   scene, catalog, protection    scene.descriptor(), surgical_tools.catalog, guard_report(): scene and guards only
#   brainShiftV1                  surgical_brain_shift.view and surgical_bridge.brain_shift_display: the
#                                 'brainShiftV1' state, the scene and the declaration (_brain_shift)
#   originalTargetResidualMm3     surgical_sequence_outcomes.original_target_residual_mm3: 'removed', scene
#   moved                         view(): 'holds', 'detachedFragments', 'removed'; surgical_physics_v2.raster
#                                 (brain_shift=False) and surgical_exposure_geometry.local_deformation/moved:
#                                 'deformation', 'operativeExposureV1', 'removed', scene-cached rest geometry
#   deformation                   local_deformation: 'deformation', 'operativeExposureV1'
DEPENDS = {'scene': (), 'catalog': (), 'protection': (), 'brainShiftV1': ('brainShiftV1',),
           'originalTargetResidualMm3': ('removed',),
           'moved': ('holds', 'detachedFragments', 'removed', 'deformation', 'operativeExposureV1'),
           'deformation': ('deformation', 'operativeExposureV1'),
           'cutBoundaryTransportV1': ('tissueMechanicsV3', 'brainShiftV1', 'cusaV4', 'removed', 'holds',
                                      'detachedFragments', 'toolMechanicsRevision', 'cutEdges', 'transectedEdges'),
           **{name: (name,) for name in DIRECT}}
# Built view fields (computed by a builder, not copied from one state key). Audited by reading each builder
# and the functions it calls, and checked by poisoning (surgical_view_audit; tests/test_surgical_view_dependencies):
#   displayFieldPoolsV1  surgical_field_pools.view/_pools: 'patientPosition', 'fluid', the scene.
#                        When the hydrostatic law is declared, this builder also emits fluidBodiesV2,
#                        which reads the law's body state and occupancy, so the shared builder runs.
#   vesselLumenV1        surgical_vessel_lumen.view: 'vesselLumenV1' (cuts, lateral breaches), 'removed'
#                        (_lost_wall_owners), 'deformation' and 'brainShiftV1' (_positions, active_map), and
#                        'vascularGraphV1' only through surgical_vascular_graph.consequence_evidence(...)['segments'],
#                        which also reads 'removed' and the scene. Positive, plus that segments value as its key:
#                        when 'vascularGraphV1' is the only one of these keys that changed and the segments encode
#                        to the same canonical JSON as the base's, the field is the base's.
#   operativeExposureV1  surgical_operative_exposure.summary (+ surgical_bone_rest.public_view): its own state,
#                        'removed', 'slots' (closure readiness), and, through object positions (field dressing,
#                        topical sheet, cavity lining, clips) and occupancy, 'holds', 'detachedFragments',
#                        'deformation', 'brainShiftV1', 'injuryV1', 'observations', 'vascularGraphV1' (vessel rods'
#                        source points). Negative: it is carried only when every changed key is in INDEPENDENT,
#                        keys no function it reaches reads (a key the audit has not covered forces a rebuild).
#   physics              surgical_physics_v2.descriptor and the instrument descriptors: on the late real-head state
#                        it needs 'slots', 'sources', 'toolMechanicsRevision', 'vascularGraphV1' and
#                        'vesselBleedingV1'; its vascular summary changes on every held step, so it is never
#                        carried; it is sent as a sub-field patch instead (PATCHED).
#   sourceVacancyV1      surgical_bridge.source_vacancy_display: the view's 'removed' and 'brainShiftV1' and the
#                        engine's occupancy, keyed by the engine on 'removed', 'holds', 'detachedFragments',
#                        'deformation', 'brainShiftV1' and the operative exposure geometry ('operativeExposureV1').
#                        Positive; carried with the new state id in place of the base's.
#   materialBoundaryV1   surgical_material_boundary.view: the removal field (rf.state: 'cusaV4'), 'removed' (band and the
#                        retained mask) and scene-cached tables (the registered pia, the sub-sample frame).
#   declaredModelsV1     SurgicalEngine.view: the 'declaration' of 'embeddedVesselsV1' and 'membranesV1'.
#   sourcePialBoundaryV1 surgical_pial_boundary.view: its own state record (digests), the projection of
#                        _base_motion_result ('brainShiftV1' through active_map, 'deformation' and 'operativeExposureV1'
#                        through local_deformation) and, with the material boundary declared ('cusaV4'), the single
#                        transport of _single_transport: cut_transport (the reads of cutBoundaryTransportV1), the
#                        scene-cached boundary table and 'removed'.
DEPENDS.update({'displayFieldPoolsV1': ('patientPosition', 'fluid'),
                'materialBoundaryV1': ('cusaV4', 'removed'),
                'declaredModelsV1': ('embeddedVesselsV1', 'membranesV1'),
                'sourcePialBoundaryV1': tuple(dict.fromkeys((
                    'sourcePialBoundaryV1', 'deformation', 'operativeExposureV1',
                    *DEPENDS['cutBoundaryTransportV1'])))})
LUMEN_DEPENDS = ('vesselLumenV1', 'removed', 'deformation', 'brainShiftV1')
HELD_UNREAD = frozenset({'elapsedSeconds', 'worldClockV2', 'fluid', 'fluidAddedMm3', 'fluidRemovedMm3',
                         'vesselBleedingV1', 'cusaV4', 'materialExposure', 'travelMm'})
INDEPENDENT = {'operativeExposureV1': HELD_UNREAD | {'vascularGraphV1'}}
DISPLAY_DEPENDS = {'sourceVacancyV1': ('removed', 'holds', 'detachedFragments', 'deformation', 'brainShiftV1',
                                       'operativeExposureV1')}
# Fields first skipped by the dirty-set publication of December 10 (RESECTIONLAB_REFERENCE_PATHS=live-full-view
# builds them for every shown state, as before).
DIRTY_SET_FIELDS = frozenset({'materialBoundaryV1', 'sourcePialBoundaryV1'})
# Fields sent as a patch of the base's value (changed paths only) when that is under half their size.
PATCHED = ('vesselLumenV1', 'physics', 'operativeExposureV1', 'vascularGraphV1', 'vesselBleedingV1', 'cusaV4',
           'displayFieldPoolsV1', 'metrics', 'fluid', 'cutBoundaryTransportV1')


def independent_of(name, engine):
    """State keys the builder of ``name`` never reads (INDEPENDENT), for this engine."""
    free = INDEPENDENT[name]
    if name == 'operativeExposureV1':
        from . import surgical_vessel_rods as rods
        if rods.enabled(engine):
            free = free - {'vascularGraphV1'}  # Vessel rods' source points read the graph's cut faces.
    return free


def lumen_key(engine):
    """The vascular segments the lumen view reads, as canonical JSON (None without a declared graph)."""
    from . import surgical_vascular_graph as graph
    if not graph.enabled(engine):
        return None
    return json.dumps(graph.consequence_evidence(engine)['segments'], sort_keys=True, separators=(',', ':'),
                      allow_nan=False)


def _same_lumen_geometry(prior, current, changed):
    from . import surgical_fluid_hydrostatic as hydrostatic
    from . import surgical_vessel_lumen as lumen
    if lumen.wall_loss_revision_2(current) and any(
            breach.get('lostCells') for breach in current.state[lumen.PROPERTY].get('lateralBreaches', {}).values()):
        # The revision-2 outlet uses actual open cells and can move with the container.
        if changed.intersection(('cusaV4', 'operativeExposureV1', 'holds', 'detachedFragments', 'removed')):
            return False
        if FLUID_LAW in changed:
            def mode(state):
                return hydrostatic.container_law(state), hydrostatic.finite_boundary(state)
            if mode(prior.state) != mode(current.state):
                return False
    inputs = changed.intersection(LUMEN_DEPENDS)
    if not inputs:
        return True
    if inputs != {'removed'} or reference_paths.use_reference('view-lumen-support'):
        return False
    # The validated sections read removal through their own wall owners.
    # The graph's unsupported flow edges use those same owners. Other
    # hydraulic changes are still checked separately using lumen_key.
    if not current.scene._vessel_lumen_local_support:
        return True
    edited = set(prior.state['removed']).symmetric_difference(current.state['removed'])
    owners = lumen.wall_owners(current)
    return not any(cell in owners for cell in edited)


# Reply fields outside the view: surgical_planning_admission.planning_admission(scene, protection) and
# surgical_practice.metrics(engine, case) ('removed', scene, case).
TOP_DEPENDS = {'planningAdmission': (), 'practiceMetrics': ('removed',)}
STATIC_ATTRIBUTES = ('scene', 'protection', 'guard_config', '_brain_shift', '_navigation', '_injury', '_operative',
                     '_operative_tool_revision', '_operative_body_for_cell', 'tools', '_cranial_access',
                     '_cranial_stages', '_procedure_policy', '_protection_contract')
LEDGERS = ('observations',)
_MISSING = object()


class Base:
    """The last reply this session sent for one live episode, as the client holds it."""
    __slots__ = ('token', 'identity', 'episode', 'engine', 'case', 'view', 'observations', 'timeline', 'position',
                 'top', 'keys')

    def __init__(self, token, identity, episode, engine, case, view, observations, timeline, position, top, keys=None):
        self.token, self.identity, self.episode, self.engine, self.case = token, identity, episode, engine, case
        self.view, self.observations, self.timeline, self.position, self.top = view, observations, timeline, position, top
        self.keys = keys or {}


def _same(a, b):
    if a is b:
        return True
    try:
        return bool(a == b)
    except (TypeError, ValueError):  # An array-valued comparison is treated as a change.
        return False


def changed_state_keys(prior, current):
    a, b = prior.state, current.state
    return {key for key in a.keys() | b.keys()
            if key not in a or key not in b or not _same(a[key], b[key])}


def static_same(prior, current):
    return all(_same(prior.__dict__.get(name, _MISSING), current.__dict__.get(name, _MISSING))
               for name in STATIC_ATTRIBUTES)


def _ledger_prefix(entries, base_count, base_entries):
    """True when ``entries`` starts with exactly the ``base_count`` entries of ``base_entries``."""
    if len(entries) < base_count or len(base_entries) != base_count:
        return False
    if not base_count:
        return True
    if entries[0] is base_entries[0] and entries[base_count - 1] is base_entries[base_count - 1]:
        # Ledger entries are shared between an engine and its fork and never edited (_append_only_ledgers).
        return all(x is y for x, y in zip(entries, base_entries))
    return _same(entries[:base_count], base_entries)


def base_for(session, args, identity, episode, prior, case):
    """The session's base when this request may be answered with a delta, else None.

    The base's engine is ``prior`` itself, or, while a live loop runs (surgical_live_loop), an earlier engine of
    the loop's own lineage: the engines its quanta produced, in order, with no other writer in between.
    """
    token = args.get('viewBase')
    if token is not None and (not isinstance(token, str) or len(token) > 128):
        raise ValueError('Invalid live view base token')
    base = session.__dict__.get('surgical_live_view')
    if not token or base is None:
        return None
    if (base.token != token or base.identity != identity or base.episode != episode
            or not (base.engine is prior or in_lineage(session, base.engine, prior))
            or base.case is not case or type(prior) is not SurgicalEngine
            or prior.__dict__.get('_resident') is not None):
        return None
    return base


def in_lineage(session, ancestor, head):
    """True when ``ancestor`` and ``head`` are engines of the running live loop's lineage, ``head`` its newest."""
    lineage = session.__dict__.get('surgical_live_lineage')
    return (type(lineage) is list and bool(lineage) and lineage[-1] is head
            and any(engine is ancestor for engine in lineage))


def _pial_position_ranges(before, after):
    """Changed runs in the fixed-width base64 stream on the same registered mesh."""
    field = 'positionsByVertexLE'
    if (type(before) is not dict or type(after) is not dict or before.keys() != after.keys()
            or before.get('schema') != 'resectionlab.source-pial-boundary.v1'
            or any(not isinstance(before.get(key), str) or not before[key]
                   for key in ('positionsSha256', 'trianglesSha256', 'ownersSha256'))
            or any(before[key] != after[key] for key in before if key != field)):
        return None
    old, new = before.get(field), after.get(field)
    if (type(old) is not str or type(new) is not str or len(new) < 4096
            or len(new) % 4 or len(old) != len(new)):
        return None
    runs = []
    open_start = None
    changed_chars = 0
    for offset in range(0, len(new), 512):
        end = min(offset + 512, len(new))
        if old[offset:end] != new[offset:end]:
            changed_chars += end - offset
            if changed_chars + 32 * len(runs) >= len(new) // 2:
                return None
            if open_start is None:
                open_start = offset
        elif open_start is not None:
            runs.append([open_start, new[open_start:offset]])
            open_start = None
    if open_start is not None:
        runs.append([open_start, new[open_start:]])
    return {'length': len(new), 'edits': runs} if runs else None


def build_view(base, engine, *, state_id, metrics=None, display, pial_position_ranges=False):
    """The full view (as the client will hold it) and the delta view and its descriptor.

    ``display(engine, view, carried)`` adds the bridge's display fields to ``view`` (fields named in
    ``carried`` are the client's own and need nothing added).
    """
    prior = base.engine
    keys = changed_state_keys(prior, engine) if type(engine) is SurgicalEngine else None
    omit, reuse, memo = set(), {}, {}
    if keys is not None and static_same(prior, engine):
        omit = {name for name, reads in DEPENDS.items() if name in base.view and not keys.intersection(reads)
                and (name not in DIRTY_SET_FIELDS or not reference_paths.use_reference('live-full-view'))}
        if 'materialBoundaryV1' in omit and keys.intersection(DISPLAY_DEPENDS['sourceVacancyV1']):
            from .surgical_material_boundary import VIEW_SCHEMA_3
            if base.view['materialBoundaryV1'].get('schema') == VIEW_SCHEMA_3:
                omit.discard('materialBoundaryV1')
        if FLUID_LAW in engine.state:
            omit.discard('displayFieldPoolsV1')
        omit.update(name for name in INDEPENDENT if name in base.view and keys <= independent_of(name, engine))
        if 'vesselLumenV1' in base.view and _same_lumen_geometry(prior, engine, keys):
            if 'vascularGraphV1' not in keys:
                omit.add('vesselLumenV1')
                if 'vesselLumenV1' in base.keys:
                    memo['vesselLumenV1'] = base.keys['vesselLumenV1']
            else:
                memo['vesselLumenV1'] = lumen_key(engine)
                held = base.keys['vesselLumenV1'] if 'vesselLumenV1' in base.keys else lumen_key(prior)
                if memo['vesselLumenV1'] == held:
                    omit.add('vesselLumenV1')
        reuse = {name: base.view[name] for name, reads in DISPLAY_DEPENDS.items()
                 if name in base.view and not keys.intersection(reads)}
    observations = engine.state.get('observations') if type(engine.state) is dict else None
    ledger = (keys is not None and type(observations) is list and base.observations is not None
              and _ledger_prefix(observations, len(base.observations), base.observations))
    if ledger:
        omit.add('observations')
    options = {'_omit_fields': frozenset(omit)} if omit else {}
    if metrics is not None:
        options['_metrics'] = metrics
    built = engine.view(_state_id=state_id, include_history=False, **options)
    carried = omit - {'observations'}
    full = {**built, **{name: base.view[name] for name in carried}}
    display(engine, full, carried, reuse)
    changed = ['stateId']
    sent = {'stateId': full['stateId']}
    patches = {}
    pial_ranges = None
    for name, value in full.items():
        if name in ('stateId', 'history', 'observations') or name in carried:
            continue
        if name not in base.view or not _same(value, base.view[name]):
            changed.append(name)
            if (name == 'sourcePialBoundaryV1' and pial_position_ranges
                    and not reference_paths.use_reference('view-pial-position-ranges')):
                pial_ranges = _pial_position_ranges(base.view.get(name), value)
                if pial_ranges is not None:
                    continue
            patch = _patch_for(name, base.view.get(name, _MISSING), value)
            if patch is None:
                sent[name] = value
            else:
                patches[name] = patch
    removed = [name for name in base.view if name not in full and name not in ('history', 'observations')]
    ledgers = {}
    if ledger:
        tail = observations[len(base.observations):]
        if tail:
            changed.append('observations')
            sent['observations'] = copy.deepcopy(tail)
            ledgers['observations'] = {'from': len(base.observations)}
    else:
        changed.append('observations')
        sent['observations'] = full['observations']
    extra = {}
    if pial_ranges is not None:
        extra['pialPositionRanges'] = pial_ranges
    if 'removed' in sent and isinstance(base.view.get('removed'), list):
        # Requested by the viewer (render-geometry DELTA-REQUESTS 3): the cells added to and dropped from
        # ``removed`` since the base, exact set differences of the two lists.
        now, before = set(sent['removed']), set(base.view['removed'])
        extra['removedCells'] = {'added': sorted(now - before), 'dropped': sorted(before - now)}
    held = {name: value for name, value in full.items() if name not in ('history', 'observations')}
    carry = set()
    if keys is not None and static_same(prior, engine):
        carry = {name for name, reads in TOP_DEPENDS.items() if name in base.top and not keys.intersection(reads)}
    if patches:
        extra['patches'] = patches
    cells = _removal_field_rows(base.view.get('cusaV4'), full.get('cusaV4')) if 'cusaV4' in changed else None
    if cells is not None:
        extra['removalFieldV1Changed'] = cells
    return held, list(observations) if type(observations) is list else None, sent, {
        'changed': changed, 'removed': removed, 'ledgers': ledgers, 'carry': carry, 'memo': memo, **extra}


def _diff(before, after, path, ops):
    """Append to ``ops`` the edits that turn ``before`` into ``after``: ``[path, value]`` sets, ``[path]`` deletes."""
    if type(before) is dict and type(after) is dict:
        for key, value in after.items():
            if key not in before:
                ops.append([path + [key], value])
            elif not _same(before[key], value):
                _diff(before[key], value, path + [key], ops)
        ops.extend([path + [key]] for key in before if key not in after)
        return
    if type(before) is list and type(after) is list and len(before) == len(after) and after:
        for index, (old, new) in enumerate(zip(before, after)):
            if not _same(old, new):
                _diff(old, new, path + [index], ops)
        return
    ops.append([path, after])


def _patch_for(name, before, after):
    """The ops turning the client's ``before`` into ``after``, or None when sending ``after`` whole is smaller."""
    if type(before) is not dict or type(after) is not dict:
        return None
    if name not in PATCHED and (name not in ('sourceVacancyV1', 'operatorObservationV1', 'fluidBodiesV2')
                                or reference_paths.use_reference('view-display-patches')):
        return None
    ops = []
    _diff(before, after, [], ops)
    size = lambda value: len(json.dumps(value, separators=(',', ':'), allow_nan=False))
    if not ops or size(ops) * 2 > size(after):
        return None
    return ops
    if sent * 2 > size(after):
        return None
    return ops


def apply_patch(value, ops):
    """``value`` with ``ops`` applied, copying only the containers on each edited path (the client's merge)."""
    root = {'': value}
    for op in ops:
        path = [''] + op[0]
        node = root
        for key in path[:-1]:
            child = node[key]
            child = dict(child) if type(child) is dict else list(child)
            node[key] = child
            node = child
        if len(op) == 2:
            node[path[-1]] = op[1]
        else:
            del node[path[-1]]
    return root['']


def _removal_field_rows(before, after):
    """Source cells whose removal-field row (membership or sub-sample mask words) differs between two views.

    Requested by the viewer (render-geometry DELTA-REQUESTS 3): ``cusaV4.removalFieldV1`` rows that changed
    since the base, including cells that left ``cells`` (emptied or taken whole). None without a field.
    """
    from .surgical_removal_field import PROPERTY
    old = (before or {}).get(PROPERTY) if type(before) is dict else None
    new = (after or {}).get(PROPERTY) if type(after) is dict else None
    if type(old) is not dict or type(new) is not dict:
        return None
    a, b = _field_rows(old), _field_rows(new)
    if a is None or b is None:
        return None
    return sorted(cell for cell in a.keys() | b.keys() if a.get(cell) != b.get(cell))


def timeline_rows(base, timeline, position, project):
    """The reply's indexed timeline as a tail over the base's, or None when the base's rows are not its prefix.

    ``project(history, position, start)`` builds the rows from boundary ``start`` on (surgical_bridge).
    Returns ``(rows_sent, start)``; ``rows_sent`` is None when nothing changed.
    """
    count = len(base.timeline)
    if not _ledger_prefix(timeline, count, base.timeline):
        return None
    if len(timeline) == count and position == base.position:
        return None, count
    # A row depends on its receipt and on whether its boundary is the cursor; rows before both cursors stay.
    start = max(0, min(count, base.position, position) - 1)
    return project(timeline, position, start), start


def new_token(session):
    # A random per-session nonce: a token of another session or an earlier process never names this base.
    nonce = session.__dict__.setdefault('surgical_live_view_nonce', secrets.token_hex(6))
    serial = session.__dict__.get('surgical_live_view_serial', 0) + 1
    session.surgical_live_view_serial = serial
    return f'vd1:{nonce}:{serial}'


def remember(session, result, *, identity, episode, engine, case, held_view, observations, timeline, position, top,
             keys=None):
    """Make ``result`` (full or delta, already final) this session's base and stamp its token."""
    if type(engine) is not SurgicalEngine or engine.__dict__.get('_resident') is not None:
        session.__dict__.pop('surgical_live_view', None)
        return
    token = new_token(session)
    result['viewToken'] = token
    session.surgical_live_view = Base(token, identity, episode, engine, case, held_view, observations,
                                      list(timeline), position, top, keys)


def forget(session):
    session.__dict__.pop('surgical_live_view', None)


def _field_rows(field):
    cells = field.get('cells')
    if type(cells) is not dict:
        return None
    return {int(cell): words for cell, words in cells.items()}
