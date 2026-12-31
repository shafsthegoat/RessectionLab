"""G19, comparing drawn triangles and occupied material at a prepared start.

RAS+ millimetres throughout. No time step, inferred tissue, proximity pick or
reclassification of a generic vessel as a particular estimated vein.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property
from itertools import product

import numpy as np
from scipy.spatial import cKDTree

from .physics_clearance import quaternion_about

FULL = np.uint64(2**64 - 1)
BITS = np.arange(64, dtype=np.uint64)
OFFSETS = (np.array(list(product(range(4), repeat=3))) + .5) / 4 - .5
STIFF = {'vessel', 'membrane', 'bone'}


def unit(vector):
    v = np.asarray(vector, float)
    length = np.linalg.norm(v)
    if v.shape != (3,) or not np.isfinite(length) or length < 1e-9:
        raise ValueError('Expected a finite nonzero direction in RAS+')
    return v / length


def tissue(region):
    name, material = region['name'].lower(), region['material']
    if material == 'bone':
        return 'bone'
    if 'dura' in name:
        return 'dura'
    if any(word in name for word in ('vein', 'venous', 'sinus')):
        return 'vein'
    return 'other vessel' if material == 'vessel' else material


def drawn(hit):
    if not hit:
        return 'UNKNOWN'
    name, material = (hit.get('object') or '').lower(), hit.get('material')
    if 'dura' in name or material == 'membrane':
        return 'dura'
    if material == 'bone' or any(word in name for word in ('skull', 'bone', 'diplo')):
        return 'bone'
    if any(word in name for word in ('vein', 'venous', 'sinus')):
        return 'vein'
    if material == 'vessel' or any(word in name for word in ('vessel', 'artery', 'angiogra')):
        return 'vessel'
    return material or 'UNKNOWN'


def matches(actual, visible):
    return (actual not in ('empty', 'UNKNOWN') and
            (actual == visible or (visible == 'vessel' and actual in ('vein', 'other vessel'))))


def _slabs(delta, direction, half):
    """Ray vs axis-aligned boxes. Half-open intervals also cover grid-parallel rays."""
    near, far = delta - half, delta + half
    moving = direction != 0
    inside = (near <= 0) & (far > 0)
    a = np.divide(near, direction, out=np.where(inside, -np.inf, np.inf), where=moving)
    b = np.divide(far, direction, out=np.full_like(a, np.inf), where=moving)
    return np.maximum(0, np.minimum(a, b).max(axis=-1)), np.maximum(a, b).min(axis=-1)


@dataclass
class RetainedGrid:
    labels: np.ndarray
    affine: np.ndarray
    regions: dict
    mask: np.ndarray  # flat, 64 occupied sub-samples per cell, excluding body-owned cells
    moved: np.ndarray  # posed cell centres in RAS+
    keys: np.ndarray
    moved_mask: np.ndarray

    @classmethod
    def read(cls, grid, labels, affine, regions, owned, moved):
        masks = np.zeros(labels.size, np.uint64)
        for ids in np.array_split(np.flatnonzero(labels), 16):
            masks[ids] = grid.mask(ids)
        keys = np.asarray(moved.cells if moved else [], dtype=np.int64)
        centres = np.asarray(moved.centres if moved else [], float).reshape(-1, 3)
        posed_bits = masks[keys]
        for cells in (owned or {}).values():
            masks[list(cells)] = 0
        return cls(labels, affine, {int(r['id']): r for r in regions}, masks, centres, keys, posed_bits)

    @cached_property
    def inverse(self):
        return np.linalg.inv(self.affine)

    def ras(self, keys):
        return np.stack(np.unravel_index(keys, self.labels.shape), -1) @ self.affine[:3, :3].T + self.affine[:3, 3]

    @cached_property
    def _posed_boxes(self):
        """Uncut posed cells are whole boxes. Split a cut one into its surviving subcells only."""
        full = self.moved_mask == FULL
        centres = self.moved @ self.inverse[:3, :3].T + self.inverse[:3, 3]
        ids = np.flatnonzero(~full)
        i, j = np.nonzero((self.moved_mask[ids, None] >> BITS) & 1)
        xyz = np.vstack([centres[full], centres[ids[i]] + OFFSETS[j]])
        half = np.r_[np.full(full.sum(), .5), np.full(len(i), .125)]
        return cKDTree(xyz), half, np.r_[self.keys[full], self.keys[ids[i]]]

    def _posed_front(self, origins, directions, depth, keys, posed):
        tree, half, source = self._posed_boxes
        if not tree.n:
            return
        mid = (tree.maxes + tree.mins) / 2
        start, stop = _slabs(mid - origins, directions, (tree.maxes - tree.mins + 1) / 2)
        stop = np.minimum(stop, depth)
        for i in np.flatnonzero(stop > start):
            # A sphere around each 2-cell chord contains every box that touches it.
            u = directions[i]
            n = int(np.ceil((stop[i] - start[i]) * np.linalg.norm(u) / 2)) + 1
            p = origins[i] + np.linspace(start[i], stop[i], n)[:, None] * u
            candidates = sorted({j for group in tree.query_ball_point(p, 1 + np.sqrt(3) / 2) for j in group})
            if not candidates:
                continue
            lo, hi = _slabs(tree.data[candidates] - origins[i], u, half[candidates, None])
            best = np.where(hi > lo + 1e-9, lo, np.inf).argmin()
            if hi[best] > lo[best] + 1e-9 and lo[best] < depth[i]:
                depth[i], keys[i], posed[i] = lo[best], source[candidates[best]], True

    def fronts(self, origins, directions):
        """Exact positive-length quarter-cell intervals. Return one entry even on a miss."""
        origins, directions = np.asarray(origins, float), np.asarray(directions, float)
        if origins.shape != directions.shape or origins.ndim != 2 or origins.shape[1] != 3 or not (
                np.isfinite(origins).all() and np.allclose(np.linalg.norm(directions, axis=1), 1, rtol=1e-8)):
            raise ValueError('Expected paired origins and unit directions in RAS+ mm')
        inv = self.inverse
        points = origins @ inv[:3, :3].T + inv[:3, 3]
        vectors = directions @ inv[:3, :3].T
        depth = np.full(len(points), np.inf)
        keys, posed = np.zeros(len(points), int), np.zeros(len(points), bool)
        dims = 4 * np.array(self.labels.shape)
        for a in range(0, len(points), 96):
            o, v = (points[a:a+96] + .5) * 4, vectors[a:a+96] * 4
            boundaries = [np.zeros((len(o), 1))]
            for axis, size in enumerate(dims):
                delta = np.arange(size + 1) - o[:, axis, None]
                step = v[:, axis, None]
                boundaries.append(np.divide(delta, step, out=np.full_like(delta, np.inf), where=step != 0))
            t = np.sort(np.hstack(boundaries), axis=1)
            lo, hi = t[:, :-1], t[:, 1:]
            ray, i = np.nonzero((lo >= 0) & (hi > lo + 1e-9) & np.isfinite(hi))
            xyz = np.floor(o[ray] + v[ray] * ((lo[ray, i] + hi[ray, i]) * .5)[:, None])
            valid = ((xyz >= 0) & (xyz < dims)).all(1)
            xyz = xyz[valid].astype(int)
            ray, i = ray[valid], i[valid]
            cell = np.ravel_multi_index((xyz // 4).T, self.labels.shape)
            bit = ((xyz % 4) @ [16, 4, 1]).astype(np.uint64)
            hits = np.flatnonzero((self.mask[cell] >> bit) & 1)
            r, first = np.unique(ray[hits], return_index=True)
            keys[a+r], depth[a+r] = cell[hits[first]], lo[r, i[hits[first]]]
        self._posed_front(points, vectors, depth, keys, posed)
        result = []
        for k, d, flap, o, v in zip(keys, depth, posed, origins, directions, strict=True):
            if not np.isfinite(d):
                result.append(dict(front='empty', depth=None, cell=None, frontRas=None, posed=False))
                continue
            label = int(self.labels.flat[k])
            region = self.regions[label]
            result.append(dict(front=tissue(region), label=label, name=region['name'], depth=float(d), cell=int(k),
                               frontRas=(o + d * v).tolist(), posed=bool(flap)))
        return result

    @cached_property
    def _index(self):
        static = np.flatnonzero(self.mask)
        centres = np.vstack((self.ras(static), self.moved))
        return cKDTree(centres), np.r_[static, self.keys], len(static)

    def samples(self, a, b, radius):
        """Samples that could meet any part of the swept segment, including posed bodies."""
        tree, keys, split = self._index
        offsets = OFFSETS @ self.affine[:3, :3].T
        reach = radius + np.linalg.norm(offsets, axis=1).max()
        n = int(np.ceil(np.linalg.norm(b - a) / 2)) + 1
        found = tree.query_ball_point(np.linspace(a, b, n), np.hypot(reach, 1))
        ids = np.array(sorted({key for group in found for key in group}), int)
        moved = ids >= split
        masks = self.mask[keys[ids]].copy()
        masks[moved] = self.moved_mask[ids[moved] - split]
        i, bit = np.nonzero((masks[:, None] >> BITS) & 1)
        return tree.data[ids[i]] + offsets[bit], keys[ids[i]], bit, moved[i]

    def witness(self, key, point, part, **details):
        label = int(self.labels.flat[key])
        region = self.regions[label]
        return dict(label=label, name=region['name'], tissue=tissue(region), cell=int(key), ras=list(map(float, point)),
                    part=part, **details)

    def rigid(self, scene, target, axis, travel):
        """G19 continuous translation of every catalogue capsule and the CUSA flat end.

        Contact is at an occupied sample centre. This independent witness is
        separate from the native way query's stepped clearance and skin.
        """
        q = quaternion_about(axis)
        pose = dict(position=target.tolist(), quaternion=q.tolist())
        solid = scene.posed_tool('cusa', pose, float(scene.tool_shape('cusa')['defaultAperture']))
        rows = [(r[:3], r[3:6], r[6], False) for r in np.asarray(solid['capsules']).reshape(-1, 7)]
        if tube := solid.get('flatTube'):
            rows.append((np.array(tube['start']), np.array(tube['end']), tube['outerRadius'], True))
        hits = []
        for index, (start, end, radius, flat) in enumerate(rows):
            if (end - start) @ axis < 0:
                start, end = end, start
            length = (end - start) @ axis
            if np.linalg.norm((end - start) - length * axis) > 1e-5:
                raise ValueError('The registered CUSA comparator requires an axial solid')
            p, keys, bits, posed = self.samples(start - travel * axis, end, radius)
            z = (p - end) @ axis
            lateral = np.linalg.norm(p - end - z[:, None] * axis, axis=1)
            cap = 0. if flat else np.sqrt(np.maximum(0, radius**2 - lateral**2))
            back = cap - z
            contact = (lateral <= radius) & (back >= 0) & (-cap - z - length <= travel)
            if not contact.any():
                continue
            labels = self.labels.ravel()[keys]
            tip = (target - p) @ axis - back < 3.
            for label in np.unique(labels[contact]):
                for at_tip in (True, False):
                    eligible = contact & (labels == label) & (tip == at_tip)
                    if not eligible.any():
                        continue
                    j = np.argmax(np.where(eligible, back, -np.inf))
                    hits.append(self.witness(keys[j], p[j], 'tip' if at_tip else 'shaft', posed=bool(posed[j]),
                                             sub=int(bits[j]), row=index, shortMm=float(min(back[j], travel)),
                                             initialOverlap=bool(back[j] > travel),
                                             hard=bool(posed[j] or self.regions[label]['material'] in STIFF)))
        hits.sort(key=lambda hit: -hit['shortMm'])
        return dict(first=hits[0] if hits else None, hard=next((h for h in hits if h['hard']), None),
                    tip=next((h for h in hits if h['part'] == 'tip'), None),
                    shaft=next((h for h in hits if h['part'] == 'shaft'), None))

    def sweep(self, world, origin, axis, travel):
        """The engine's read-only sweep of the same tool and way, without the other hand."""
        answer = world.way_query('right', tuple(origin), tuple(axis), tuple(quaternion_about(axis)),
                                 travel, tool_margin=-1000.)
        if answer['status'] != 'ok':
            return dict(refused=answer['reason'], first=None, block=None)
        touches = []
        for key in ('firstStiff', 'firstSoft', 'blockedAt'):
            at = answer[key + 'Mm']
            if at < 0:
                continue
            cell, point = answer[key + 'Cell'], answer[key + 'Ras']
            part = 'shaft' if (origin + axis * at - point) @ axis >= 3 else 'tip'
            item = self.witness(cell, point, part, shortMm=travel - at, initialOverlap=at == 0.)
            if key == 'blockedAt':
                block = item
            else:
                touches.append(item)
        return dict(first=max(touches, key=lambda hit: hit['shortMm'], default=None),
                    block=None if answer['clear'] else block)


def register(grid, scene, world, sites):
    """Axial air stations, true whole-solid witness lines, and the 49 G19 face rays."""
    rays, ways = [], []
    for site in sites:
        target = np.array(site['ras'], float)
        travel = float(site.get('travelMm', 45.))
        if target.shape != (3,) or not np.isfinite(target).all() or not np.isfinite(travel) or travel <= 0:
            raise ValueError('Expected a finite RAS+ target in mm and a positive air distance')
        for name, vector in site['directions'].items():
            axis = unit(vector)
            origin = target - travel * axis
            rigid = grid.rigid(scene, target, axis, travel)
            native = grid.sweep(world, origin, axis, travel)
            way = dict(site=site['site'], angle=name, aim=target.tolist(), direction=axis.tolist(),
                       travelMm=travel, rigid=rigid, native=native)
            ways.append(way)

            def ray(kind, shift, **data):
                rays.append(dict(site=site['site'], angle=name, kind=kind, origin=(origin + shift).tolist(),
                                 direction=axis.tolist(), **data))

            ray('axis', np.zeros(3))
            for kind, hit in {**rigid, 'touch': native['first'], 'block': native['block']}.items():
                if hit:
                    delta = hit['ras'] - target
                    ray(kind, delta - (delta @ axis) * axis, witness=hit)
            right = unit(np.cross(axis, [0., 1., 0.] if abs(axis[1]) < .999 else [1., 0., 0.]))
            up = np.cross(right, axis)
            for i, j in product(range(-4, 5), repeat=2):
                if i*i + j*j <= 16:
                    ray('face', (i * right + j * up) / 4, radialXY=[i/4, j/4])
    return rays, ways


def camera_rays(view):
    """Map picked pixels to their actual rays. Reconstruct all misses from the same camera."""
    f, camera, n = view['field'], view['camera'], view['n']
    points = view['grid']
    if n != 88 or len(points) != n*n or len({tuple(p['pixel']) for p in points}) != n*n:
        raise ValueError('G19 needs all 88 × 88 unique pixels, including misses')
    origin = np.array(camera['position'])
    scale = 2 * np.tan(np.deg2rad(camera['fov']) / 2) / f['h']
    right, up = np.array(camera['right']), np.array(camera['up'])
    rays, max_error = [], 0.
    for point in points:
        x, y = point['pixel']
        axis = unit(camera['forward'] + (x - f['left'] - f['w']/2) * scale * right
                    - (y - f['top'] - f['h']/2) * scale * up)
        if point['ras'] is not None:
            delta = point['ras'] - origin
            max_error = max(max_error, float(np.linalg.norm(axis * np.linalg.norm(delta) - delta)))
            axis = unit(delta)
        rays.append(dict(point, origin=origin.tolist(), direction=axis.tolist()))
    if max_error >= .25 and any(r['ras'] is None for r in rays):
        raise ValueError('G19 camera reconstruction exceeds the quarter-cell check at picked pixels')
    return rays, max_error


def compare(grid, rays):
    """Retain the cause of every mismatch and any surface occluding a physical sample."""
    entries = grid.fronts([r['origin'] for r in rays], [r['direction'] for r in rays])
    rows = []
    for ray, entry in zip(rays, entries, strict=True):
        hit = ray['hit']
        visible = drawn(hit)
        distance = hit['distance'] if hit else None
        if ray.get('ras') is not None:
            distance = float(np.linalg.norm(np.subtract(ray['ras'], ray['origin'])))
        delta = None if distance is None or entry['depth'] is None else distance - entry['depth']
        if entry['depth'] is None:
            cause = 'drawn over empty grid' if distance is not None else 'empty ray'
        elif distance is None:
            cause = 'no drawn pick'
        elif not matches(entry['front'], visible):
            cause = f"{visible} over {entry['front']}"
        elif abs(delta) > 1.:
            cause = 'drawn too far forward' if delta < 0 else 'drawn too far behind'
        else:
            cause = None
        result = dict(**ray, **entry, drawn=visible, delta=delta, match=cause is None, cause=cause)
        if witness := ray.get('witness'):
            projected = float(np.dot(np.subtract(witness['ras'], ray['origin']), ray['direction']))
            result.update(witnessDepth=projected, sameWitness=entry.get('label') == witness['label'],
                          witnessDelta=None if distance is None else distance - projected)
        rows.append(result)
    return rows


def score(rows, material):
    """The minimum count and both fractions apply independently to each material."""
    def belongs(key):
        return key in ('vein', 'other vessel', 'vessel') if material == 'vessel' else key == material

    physical = [row for row in rows if belongs(row['front'])]
    shown = sum(belongs(row['drawn']) for row in rows)
    errors = [row['delta'] for row in physical if belongs(row['drawn']) and row['delta'] is not None]
    close = sum(abs(d) <= 1. for d in errors)
    n = len(physical)
    outcome = ('UNVERIFIED' if min(shown, n) < 30 else 'PASS' if 10*close >= 9*max(shown, n) else 'FAIL')
    reason = ('fewer than 30 hits in one or both counts' if outcome == 'UNVERIFIED' else
              'less than 90% within 1 mm in one or both counts' if outcome == 'FAIL' else None)
    return dict(material=material, physical=n, drawn=shown, within1=close, verdict=outcome, reason=reason,
                ofPhysical=100*close/n if n else None, ofDrawn=100*close/shown if shown else None,
                medianMm=float(np.median(errors)) if errors else None,
                absP95Mm=float(np.percentile(np.abs(errors), 95)) if errors else None)


def worst(outcomes):
    results = set(outcomes)
    if 'FAIL' in results:
        return 'FAIL'
    return 'PASS' if results == {'PASS'} else 'UNVERIFIED'


def summarize(camera, registered, sites, ways):
    areas = {'all': camera}
    for site in sites:
        target = np.asarray(site['ras'])
        areas[site['site']] = [r for r in camera if (point := r['ras'] or r['frontRas']) is not None
                               and np.linalg.norm(target - point) <= 25.]
    table = []
    for name, subset in areas.items():
        for material in ('bone', 'dura', 'vessel', 'vein', 'soft_tissue', 'tumor'):
            table.append(dict(area=name, **score(subset, material)))
    axial = []
    for way in ways:
        group = [r for r in registered if (r['site'], r['angle']) == (way['site'], way['angle'])]
        face = [r for r in group if r['kind'] == 'face']
        assert len(face) == 49
        by_kind = {r['kind']: r for r in group if r['kind'] != 'face'}
        # A hard witness can be hidden behind an earlier soft stop. Report it without
        # treating the intervening anatomy itself as a drawing error.
        def check(kind):
            row = by_kind.get(kind)
            if not row:
                refusal = way['native'].get('refused') if kind == 'touch' else None
                return 'UNVERIFIED', refusal or 'no contact through the target'
            if row['witness']['initialOverlap']:
                return 'UNVERIFIED', 'already overlapping at the starting station'
            if not row['sameWitness']:
                return 'FAIL', 'the front and first contact have different labels'
            if not row['match']:
                return 'FAIL', row['cause']
            return 'PASS', None

        solid, a = check('first')
        native, b = check('touch')
        reasons = [source + ' ' + why for source, why in (('solid', a), ('native', b)) if why]
        axial.append(dict(**way, rays=by_kind, faceMatches=sum(r['match'] for r in face),
                          rigidVerdict=solid, nativeVerdict=native, reasons=reasons,
                          verdict=worst([solid, native])))
    # The generic vessel class can never establish a vein-specific result.
    camera_result = worst(r['verdict'] for r in table if r['material'] in ('bone', 'dura', 'vessel'))
    tool_result = worst(r['verdict'] for r in axial)
    return dict(camera=table, directions=axial, cameraVerdict=camera_result, toolVerdict=tool_result,
                verdict=worst([camera_result, tool_result]))
