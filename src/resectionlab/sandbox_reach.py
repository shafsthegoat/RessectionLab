"""A read-only, single-instrument comparison on a prepared Sandbox start.

No simulation, plan, recommendation or safety interpretation. The rigid
survey holds all posed flaps fixed and lets unposed soft tissue yield.
"""
from __future__ import annotations

from collections import OrderedDict

import numpy as np

from . import physics_clearance as clearance
from .reach_geometry import contacts
from .reach_outline import Outline, envelopes
from .surface_agreement import unit

UNKNOWN = 'UNKNOWN'
SCOPE = ('Rigid access to labelled points at the prepared start. Soft tissue yields. '
         'One tool, fixed flaps, no shift, retraction or removal. Vessel completeness and tract clearance UNKNOWN.')
SCHEMA = 'sandbox-reach-v1'


def _direction(best, tip, model):
    """Select the first enabled structure on each variant, including changes to the first stop."""
    n = best.shape[1]
    site = np.arange(n)
    limits, distances, status = [], None, []
    for variant, enabled in enumerate(model.enabled):
        back = np.where(enabled[:, None] != 0, best, -np.inf)
        hit = np.argmax(back, axis=0)
        first = back[hit, site]
        blocked = np.isfinite(first)
        code = np.where(blocked, np.where(tip[hit, site], 1, -1) * enabled[hit], 0)
        limits.append(code.tolist() if model.has_vessels else [int(k) if k else None for k in code])
        if variant == 0:
            distances = [round(float(x), 3) if np.isfinite(x) else None for x in first]
        status.append(np.where(blocked, -1, int(model.has_vessels)))
    states = np.stack(status)
    # Losing the last known obstruction with incomplete vessel inputs does
    # not establish a reversal to reachable. Keep that site indeterminate.
    known = np.all(states != 0, axis=0)
    different = known & (states != states[:1])
    flips = np.argmax(different, axis=0)  # zero exactly when no change
    classification = np.where(~known, '?', np.where(flips, 'S', np.where(states[0] < 0, 'B', 'R')))
    counts = {key: int((classification == letter).sum()) for letter, key in
              [('R', 'reachable'), ('B', 'blocked'), ('S', 'sensitive'), ('?', 'unknown')]}
    counts['nominalReachable'] = int((states[0] > 0).sum())
    return dict(limits=limits, shortMm=distances, classification=''.join(classification),
                firstFlip=flips.tolist(), counts=counts)


class PreparedReach:
    """Bounded in-memory cache tied to one immutable scene, start, outline and variant set."""

    def __init__(self, grid, scene, outline: Outline, layers, *, sizes=(1., 2.), standing=False):
        if (not len(outline.cells) or outline.points.shape != (len(outline.cells), 3)
                or not np.isfinite(outline.points).all() or outline.cells.ndim != 1
                or outline.cells.dtype.kind not in 'ui' or np.any(outline.cells < 0)
                or np.any(outline.cells >= grid.labels.size)):
            raise ValueError('Expected finite target points in RAS+ mm and one source cell per point')
        self.scene = scene
        self.outline = outline
        self.standing = standing
        self.sizes = tuple(sizes)
        self.model = envelopes(grid, layers, self.sizes)
        self.targets = dict(outline.info, cell=outline.cells.tolist(), ras=outline.points.round(6).tolist(),
                            retainedSamples=[int(m).bit_count() for m in grid.mask[outline.cells]],
                            provenance={str(k): layers.get(grid.regions[k]['name']) or UNKNOWN
                                        for k in np.unique(grid.labels.ravel()[outline.cells])})
        self._cache = OrderedDict()

    def measure(self, instrument, axis, *, roll=None, aperture=None, interrupted=lambda: False):
        axis = unit(axis)
        if roll is not None:
            roll = np.asarray(roll, float)
            length = np.linalg.norm(roll)
            if roll.shape != (4,) or not np.isfinite(length) or length < 1e-8:
                raise ValueError('Expected a finite tool orientation')
        if aperture is None:
            aperture = self.scene.tool_shape(instrument)['defaultAperture']
        aperture = float(aperture)
        if not np.isfinite(aperture) or aperture < 0.:
            raise ValueError('Invalid working aperture')
        key = (instrument, tuple(axis), tuple(roll) if roll is not None else None, aperture)
        if key not in self._cache:
            best, tip, q = contacts(self.model.obstacles, self.model.enabled.shape[1], self.scene,
                                    instrument, self.outline.points, axis, roll, aperture,
                                    standing=self.standing, interrupted=interrupted)
            result = _direction(best, tip, self.model)
            self._cache[key] = dict(axis=axis.tolist(), quaternion=q.tolist(), apertureMm=aperture, **result)
            if len(self._cache) > 6:
                self._cache.popitem(last=False)
        self._cache.move_to_end(key)
        return self._cache[key]


def compare(a, b):
    """Each site's advantage must survive at the same site across the same variants."""
    # JSON null maps to NaN. Neither a block nor a reach may be inferred from it.
    left, right = np.asarray(a['limits'], float), np.asarray(b['limits'], float)
    known = np.isfinite(left) & np.isfinite(right)
    both = known & (left == 0) & (right == 0)
    a_only = known & (left == 0) & (right != 0)
    b_only = known & (left != 0) & (right == 0)
    neither = known & (left != 0) & (right != 0)
    rows = []
    for i in range(len(left)):
        rows.append(dict(both=int(both[i].sum()), aOnly=int(a_only[i].sum()), bOnly=int(b_only[i].sum()),
                         neither=int(neither[i].sum()), unknown=int((~known[i]).sum())))
    delta = a_only.sum(axis=1) - b_only.sum(axis=1)
    signs = np.where(known.all(1), np.sign(delta), np.nan)
    reversals = np.flatnonzero((signs * signs[0]) < 0).tolist()
    opposite = np.any(signs > 0) and np.any(signs < 0)
    def changes(values):
        return np.isfinite(values).all(0) & np.any((values == 0) != (values[:1] == 0), axis=0)

    sensitive = changes(left) | changes(right)
    return dict(reverses=bool(opposite), reversalVariants=reversals,
                ties=np.flatnonzero(signs == 0).tolist(), byVariant=rows,
                alwaysAOnly=np.flatnonzero(a_only.all(0)).tolist(), alwaysBOnly=np.flatnonzero(b_only.all(0)).tolist(),
                sensitive=int(sensitive.sum()))


def reach_map(prepared: PreparedReach, instrument, directions, *, roll=None, orientations=None, aperture=None,
              start=None, interrupted=lambda: False):
    """Measure all directions at one fixed set of sites. Compare the first two if present.

    'directions' maps names to inward RAS+ vectors. 'orientations' optionally
    preserves each heading's own roll. Index zero is always the nominal model.
    """
    if not directions:
        raise ValueError('Supply at least one direction')
    results = []
    for name, axis in directions.items():
        if interrupted():
            raise InterruptedError('Reach comparison closed')
        orientation = (orientations or {}).get(name, roll)
        result = prepared.measure(instrument, axis, roll=orientation, aperture=aperture, interrupted=interrupted)
        results.append(dict(name=name, **result))
    comparison = compare(*results[:2]) if len(results) >= 2 else None
    has_variants = len(prepared.model.variants) > 1
    if comparison and comparison['reverses']:
        headline = 'The direction reaching more places reverses with vessel size.'
    elif not prepared.model.has_vessels:
        headline = 'Vessel evidence UNKNOWN. No unobstructed point is counted as reachable.'
    elif not has_variants:
        headline = 'Single geometry. Sensitivity was not measured.'
    elif comparison:
        headline = 'No reversal in the tested vessel outlines.'
    else:
        headline = 'One direction at the prepared start.'
    test = (dict(mode='standing', allowanceMm=clearance.ROUTE_PENETRATION_MM,
                 probeFloorMm=clearance.FREEDOM_PROBE_MM, posedDecimalPlaces=2,
                 solid='Stationary working-space capsules and flat-ended posed comparison')
            if prepared.standing else dict(mode='sweep', allowanceMm=0.,
                                          solid='Continuous axial sweep from outside through every capsule and flat tube'))
    return dict(headline=headline, schema=SCHEMA, comparison=comparison, scope=SCOPE, start=start or {},
                frame='RAS+ mm', instrument=instrument, test=dict(test, tipMm=clearance.TIP_MM, subcells=4),
                evidence=dict(vascularCompleteness=UNKNOWN, tracts=UNKNOWN, coverage='Unreviewed model',
                              vesselGeometry='present' if prepared.model.has_vessels else UNKNOWN),
                targets=prepared.targets, structures=prepared.model.structures, variants=prepared.model.variants,
                offsetsMm=[-x for x in reversed(prepared.sizes)] + [0., *prepared.sizes],
                variation='Independent Euclidean cell-centre envelopes, clipped at grid edge. Growth overlays labels. '
                          'Original cuts stay. Shrinkage can erase a thin label. No edit to the start.',
                encoding={'limits': '[variant][place], 0 reaches, +structure id at tip, -id at shaft, null UNKNOWN',
                          'shortMm': 'Nominal distance short at first stop, null if none recorded',
                          'classification': 'R reaches all, B blocked all, S sensitive, ? UNKNOWN',
                          'firstFlip': 'First variant reversing nominal reach at each place, 0 if none',
                          'comparison': 'A and B are the first two directions. All indices except structure ids start at 0.'},
                directions=results)


def _restore(out, retained):
    """Restore a throwaway reader. Never snapshot or step the live world for a comparison."""
    from . import physics_episode, physics_world
    from .reach_outline import layers_from, prepared_outline
    from .surface_agreement import RetainedGrid

    engine, scene = out.engine, out.scene
    owner = out.owner
    if retained is not None and retained['scene'] is scene and retained['profile'] == owner.profile:
        baseline = retained['baseline']
    elif owner.continued:
        # A continuation's runner.baseline() already includes the operator's work.
        raise ValueError('Original prepared geometry unavailable. Reopen the prepared start.')
    else:
        baseline = out.runner.baseline()
    with owner.profile.activate():
        world = physics_world.module().World(scene, out.hands, out.rate)
        world.restore(baseline)
        if world.grid is None:
            raise ValueError('This start has no material grid.')
        owned = physics_world.moved_body_cells(engine)
        moved = physics_episode._moved_bodies(engine)
        if owned and moved is None:
            raise ValueError('This simulation profile omits the posed flaps.')
        grid = RetainedGrid.read(world.grid, np.asarray(engine.scene.labels), np.asarray(engine.scene.affine),
                                 engine.scene.regions, owned, moved)
        outline = prepared_outline(grid, engine)
        return PreparedReach(grid, scene, outline, layers_from(engine.scene.properties))


def paused_comparison(episode, identity, slot, instrument, saved, retained):
    """Take A from the accepted pause frame, never a requested or preview pose."""
    from time import perf_counter

    out = episode._publication
    paused_at = out.paused_at if out is not None else None

    def stopped():
        return (episode._publication is not out or episode._stop is not None or
                not episode._paused or paused_at is None or out.paused_at != paused_at)

    if out is None or stopped() or out.frame is None:
        return dict(status='refused', code='NOT_PAUSED', reason='Pause this Sandbox to compare directions.')
    if not out.reach_lock.acquire(blocking=False):
        return dict(status='refused', code='BUSY', reason='A reach comparison is still running.')
    try:
        frame = out.frame
        hand = next((h for h in frame['hands'] if h['slot'] == slot), None)
        if not hand or not hand.get('inserted') or hand['instrument'] != instrument or hand.get('active'):
            return dict(status='refused', code='HAND_CHANGED', reason='Use an inserted, inactive instrument.')
        start = perf_counter()
        cached = out.reach_cache is not None
        if not cached:
            out.reach_cache = _restore(out, retained)
        sampled = perf_counter()
        orientations = {'current': hand['quaternion'], 'saved': saved}
        axes = {name: clearance.shaft_axis(q) for name, q in orientations.items()}
        data = reach_map(out.reach_cache, instrument, axes, orientations=orientations, aperture=hand.get('jawOpeningMm'),
                         start=dict(caseHash=identity, stateId=out.state_id, episodeId=episode.episode_id,
                                    scene=out.scene.digest, slot=slot, pauseRevision=frame['revision']),
                         interrupted=stopped)
        if stopped():
            raise InterruptedError()
        return dict(status='map', map=data, cachedStart=cached, prepareMs=(sampled-start)*1e3,
                    measureMs=(perf_counter()-sampled)*1e3)
    except InterruptedError:
        return dict(status='refused', code='CLOSED', reason='Sandbox changed. Pause and compare again.')
    except ValueError as exc:
        return dict(status='refused', code='UNAVAILABLE', reason=str(exc)[:200])
    finally:
        out.reach_lock.release()
