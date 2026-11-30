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
import secrets

from .surgical_engine import SurgicalEngine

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
           **{name: (name,) for name in DIRECT}}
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
                 'top')

    def __init__(self, token, identity, episode, engine, case, view, observations, timeline, position, top):
        self.token, self.identity, self.episode, self.engine, self.case = token, identity, episode, engine, case
        self.view, self.observations, self.timeline, self.position, self.top = view, observations, timeline, position, top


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
    """The session's base when this request may be answered with a delta, else None."""
    token = args.get('viewBase')
    if token is not None and (not isinstance(token, str) or len(token) > 128):
        raise ValueError('Invalid live view base token')
    base = session.__dict__.get('surgical_live_view')
    if not token or base is None:
        return None
    if (base.token != token or base.identity != identity or base.episode != episode or base.engine is not prior
            or base.case is not case or type(prior) is not SurgicalEngine
            or prior.__dict__.get('_resident') is not None):
        return None
    return base


def build_view(base, engine, *, state_id, metrics=None, display):
    """The full view (as the client will hold it) and the delta view and its descriptor.

    ``display(engine, view, carried)`` adds the bridge's display fields to ``view`` (fields named in
    ``carried`` are the client's own and need nothing added).
    """
    prior = base.engine
    keys = changed_state_keys(prior, engine) if type(engine) is SurgicalEngine else None
    omit = set()
    if keys is not None and static_same(prior, engine):
        omit = {name for name, reads in DEPENDS.items() if name in base.view and not keys.intersection(reads)}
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
    display(engine, full, carried)
    changed = ['stateId']
    sent = {'stateId': full['stateId']}
    for name, value in full.items():
        if name in ('stateId', 'history', 'observations') or name in carried:
            continue
        if name not in base.view or not _same(value, base.view[name]):
            changed.append(name)
            sent[name] = value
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
    if 'removed' in sent and isinstance(base.view.get('removed'), list):
        # Requested by the viewer (render-geometry DELTA-REQUESTS 3): the cells added to and dropped from
        # ``removed`` since the base, exact set differences of the two lists.
        now, before = set(sent['removed']), set(base.view['removed'])
        extra['removedCells'] = {'added': sorted(now - before), 'dropped': sorted(before - now)}
    held = {name: value for name, value in full.items() if name not in ('history', 'observations')}
    carry = set()
    if keys is not None and static_same(prior, engine):
        carry = {name for name, reads in TOP_DEPENDS.items() if name in base.top and not keys.intersection(reads)}
    return held, list(observations) if type(observations) is list else None, sent, {
        'changed': changed, 'removed': removed, 'ledgers': ledgers, 'carry': carry, **extra}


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


def remember(session, result, *, identity, episode, engine, case, held_view, observations, timeline, position, top):
    """Make ``result`` (full or delta, already final) this session's base and stamp its token."""
    if type(engine) is not SurgicalEngine or engine.__dict__.get('_resident') is not None:
        session.__dict__.pop('surgical_live_view', None)
        return
    token = new_token(session)
    result['viewToken'] = token
    session.surgical_live_view = Base(token, identity, episode, engine, case, held_view, observations,
                                      list(timeline), position, top)


def forget(session):
    session.__dict__.pop('surgical_live_view', None)
