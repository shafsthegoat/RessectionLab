"""Where every label's material is in a resident world (``physics/ledger.hpp``), and an independent recount.

``material_ledger(world, label_table)`` reads the world between ticks and changes nothing. Amounts are original
(rest-frame) material, counted in sub-samples; one is ``sampleVolumeMm3`` (a voxel / 64), and the identity
``start = attached + looseInside + extractedOutside + aspirated + inTransit + unresolved`` is exact at that resolution
(``identityResidual`` 0 per label). ``recount_material`` counts again from the scene's own arrays and the grid's masks
and owners, without the engine's removal counters, and lists every disagreement.
"""
from __future__ import annotations

import numpy as np

PLACES = ('attached', 'looseInside', 'extractedOutside', 'aspirated', 'inTransit', 'unresolved')
# The reasons of an unresolved amount that has left the grid (the others are still represented).
REMOVED_UNRESOLVED = ('cutByOtherLaw', 'unbooked', 'splitUnknown')
_FULL = np.uint64(0xFFFFFFFFFFFFFFFF)


def start_bodies(engine):
    """{body id: taken out} of the start's displaced flaps, numbered as ``physics_world.moved_body_cells`` numbers them.
    A folded scalp or dura flap is hinged to the head; a parked bone flap is off it. Any other bone status is left
    undeclared, so the ledger reports it as unresolved."""
    from . import surgical_exposure_geometry as exposure
    declared = engine.scene.properties.get(exposure.PROPERTY, {}).get('bodies', {})
    bodies = (engine.state.get(exposure.PROPERTY) or {}).get('bodies', {})
    out = {}
    for index, name in enumerate(declared):
        if name not in bodies:
            continue
        if name in ('scalp', 'dura'):
            out[index + 1] = False
        elif bodies[name].get('status') == 'parked':
            out[index + 1] = True
    return out


def _lesion(label_table):
    return {int(r['id']) for r in label_table if r.get('target') or r.get('material') == 'tumor'}


def _totals(rows, labels, volume):
    """The lesion's (or the local target's) amounts in mm^3: what is inside, in transit and unresolved."""
    total = {place: sum(rows[label].get(place, 0) for label in labels if label in rows) for place in PLACES}
    start = sum(rows[label]['start'] for label in labels if label in rows)
    inside = total['attached'] + total['looseInside']
    out = {'startMm3': start * volume, **{f'{place}Mm3': n * volume for place, n in total.items()},
           'insideMm3': inside * volume, 'startSamples': start, 'insideSamples': inside,
           'inTransitSamples': total['inTransit'], 'unresolvedSamples': total['unresolved'],
           'fractionInside': inside / start if start else None,
           'fractionNotCleared': (inside + total['inTransit'] + total['unresolved']) / start if start else None}
    return out


def material_ledger(world, label_table, *, start_bodies=None, target=None):
    """The ledger of ``world``. ``label_table``: the scene's rows (``id``, ``name``, ``material``, ``target``).
    ``start_bodies``: {body id: taken out} for the start's flaps (``start_bodies(engine)``). ``target``: source cells
    of the local target; its lesion amounts come back under ``target``.

    ``lesion`` totals the labels that are a target or tumour. ``nonTargetLostMm3`` is, per other label, what is no
    longer in the head: aspirated, taken or carried outside, or cleared by a law that says nothing of where it went."""
    raw = world.material_ledger(dict(start_bodies or {}), [int(c) for c in (() if target is None else target)])
    volume = raw['sampleVolumeMm3']
    rows = {int(k): v for k, v in raw['labels'].items()}
    table = {int(r['id']): r for r in label_table}
    for label, row in rows.items():
        row['name'] = str(table.get(label, {}).get('name', label))
        row['material'] = str(table.get(label, {}).get('material', ''))
        row['mm3'] = {key: row[key] * volume for key in ('rest', 'start', *PLACES)}
    lesion = _lesion(label_table)
    lost = {}
    for label, row in rows.items():
        if label in lesion:
            continue
        removed = sum(int(raw['reasons'].get(reason, {}).get(label, 0)) for reason in REMOVED_UNRESOLVED)
        amount = row['aspirated'] + row['extractedOutside'] + removed
        if amount:
            lost[label] = {'name': row['name'], 'mm3': amount * volume, 'ofStart': amount / row['start']}
    cells = {int(k): v for k, v in raw.pop('target').items()}
    out = {**raw, 'labels': rows, 'lesion': _totals(rows, lesion, volume), 'nonTargetLostMm3': lost,
           'identityExact': all(row['identityResidual'] == 0 for row in rows.values())}
    if target is not None:
        # Removal from single cells has no route (the counters are per label): it is only start minus present.
        local = _totals(cells, lesion, volume)
        local['removedMm3'] = sum(cells[label]['removed'] for label in lesion if label in cells) * volume
        out['target'] = {**local, 'labels': cells}
    return out


def _count(masks):
    masks = np.ascontiguousarray(masks, np.uint64)
    return np.unpackbits(masks.view(np.uint8).reshape(-1, 8), axis=1).sum(1).astype(np.int64)


def _meets(at, d, until, bone):
    """Whether a cell of ``bone`` lies on ``at`` + t d for t in [0, until], walking all rays together (voxels)."""
    shape = np.asarray(bone.shape)
    cell = np.floor(at + .5).astype(np.int64)
    found = np.zeros(len(at), bool)
    live = np.flatnonzero(np.all((cell >= 0) & (cell < shape), axis=1))
    step = np.sign(d).astype(np.int64)
    with np.errstate(divide='ignore', invalid='ignore'):
        delta = np.where(step != 0, 1. / np.abs(d), np.inf)
        first = np.where(step != 0, (cell + .5 * step - at) / d, np.inf)
    while len(live):
        c = cell[live]
        hit = bone[c[:, 0], c[:, 1], c[:, 2]]
        found[live[hit]] = True
        live = live[~hit]
        axis = np.argmin(first[live], axis=1)
        more = first[live, axis] <= until
        more &= np.isfinite(first[live, axis])
        live, axis = live[more], axis[more]
        cell[live, axis] += step[live, axis]
        first[live, axis] += delta[live, axis]
        c = cell[live]
        live = live[np.all((c >= 0) & (c < shape), axis=1)]
    return found


def _outside(points, bone, affine):
    """True beyond ``bone``'s box, and within it where bone lies between its centroid and the point and none of it lies
    beyond the point."""
    inverse = np.linalg.inv(affine)
    at = points @ inverse[:3, :3].T + inverse[:3, 3]
    cells = np.argwhere(bone)
    centre = cells.mean(0)
    d = at - centre
    beyond = ((at < cells.min(0) - .5) | (at > cells.max(0) + .5)).any(1)
    return beyond | (~_meets(at, d, np.inf, bone) & _meets(np.broadcast_to(centre, at.shape), d, 1., bone))


_OFFSETS = (np.stack([np.arange(64) // 16, (np.arange(64) // 4) % 4, np.arange(64) % 4], 1) + .5) / 4 - .5
_BIT = np.uint64(1) << np.arange(64, dtype=np.uint64)


def _parts(mask):
    """The face-connected parts of one cell's 4^3 sub-samples, by a walk over the set bits."""
    left = {(s // 16, s // 4 % 4, s % 4) for s in range(64) if mask >> s & 1}
    parts = []
    while left:
        todo, bits = [left.pop()], 0
        while todo:
            a, b, c = todo.pop()
            bits |= 1 << (16 * a + 4 * b + c)
            for near in ((a + 1, b, c), (a - 1, b, c), (a, b + 1, c), (a, b - 1, c), (a, b, c + 1), (a, b, c - 1)):
                if near in left:
                    left.remove(near)
                    todo.append(near)
        parts.append(bits)
    return parts


class _Nodes:
    """The parts of the retained cells of ``masks``, in cell order: ``cell``, ``bits`` and a lookup by cell."""

    def __init__(self, masks):
        cells = np.flatnonzero(masks)
        unique, which = np.unique(masks[cells], return_inverse=True)
        parts = [[int(m)] if m == _FULL else _parts(int(m)) for m in unique]
        sizes = np.asarray([len(p) for p in parts], np.int64)
        flat = np.asarray([bits for p in parts for bits in p], np.uint64)
        n = sizes[which]
        self.cell = np.repeat(cells, n)
        self.bits = flat[_ranges((np.cumsum(sizes) - sizes)[which], n)]

    def near(self, cells):
        """(row, node) for every node of ``cells[row]``."""
        low = np.searchsorted(self.cell, cells, 'left')
        n = np.searchsorted(self.cell, cells, 'right') - low
        return np.repeat(np.arange(len(cells)), n), _ranges(low, n)

    def holding(self, cells, subs):
        """The node that holds sub-sample ``subs[i]`` of ``cells[i]``, or -1."""
        cells, subs = np.asarray(cells, np.int64), np.asarray(subs, np.int64)
        row, node = self.near(cells)
        hit = (self.bits[node] & _BIT[subs[row]]) != 0
        out = np.full(len(cells), -1, np.int64)
        out[row[hit]] = node[hit]
        return out


def _ranges(starts, lengths):
    """``concatenate([arange(s, s + n)])``."""
    return np.arange(lengths.sum()) + np.repeat(starts - (np.cumsum(lengths) - lengths), lengths)


def _components(nodes, shape, group, tied, bonds=()):
    """A fragment number per node: face contact within a bond group or across a tie, and the static bonds."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components

    rows, columns = [], []
    ijk = np.unravel_index(nodes.cell, shape)
    for axis, (stride, high) in enumerate(((16, 0xFFFF000000000000), (4, 0xF000F000F000F000), (1, 0x8888888888888888))):
        face = (nodes.bits & np.uint64(high)) >> np.uint64(3 * stride)
        here = np.flatnonzero((face != 0) & (ijk[axis] + 1 < shape[axis]))
        other = nodes.cell[here] + int(np.prod(shape[axis + 1:]))
        row, there = nodes.near(other)
        here = here[row]
        joined = (face[here] & nodes.bits[there]) != 0
        a, b = nodes.cell[here], nodes.cell[there]
        joined &= (group[a] == group[b]) | tied(a, b) | tied(b, a)
        rows.append(here[joined])
        columns.append(there[joined])
    for a, b in bonds:
        ends = nodes.holding([a[0], b[0]], [a[1], b[1]])
        if (ends >= 0).all():
            rows.append(ends[:1])
            columns.append(ends[1:])
    rows, columns = np.concatenate(rows), np.concatenate(columns)
    graph = coo_matrix((np.ones(len(rows), np.int8), (rows, columns)), shape=(len(nodes.cell),) * 2)
    return connected_components(graph, directed=False)[1]


def recount_material(world, ledger, *, labels, affine, label_table, material, soft=None, start_bodies=None,
                     target=None):
    """Count again from the scene (``labels``, ``material`` and ``soft`` as the native scene took them) and the grid's
    masks, and compare with ``ledger`` (``material_ledger``). The recount labels its own fragments, decides which are
    anchored and places each separated one by where it is; only the pose of a body, the soft mesh's displacement, the
    grip and the joints are asked of the engine, never its deferred or freed lists. A body still joined at rest to
    static material without a joint is a disagreement. Ties the engine has released are not known here."""
    start_bodies = dict(start_bodies or {})
    labels, affine = np.asarray(labels), np.asarray(affine, float)
    flat = labels.ravel().astype(np.int64)
    cells = np.flatnonzero(flat)
    rest = np.zeros(flat.size, np.uint64)
    rest[cells] = _FULL
    pia = np.asarray(material['piaCells'], np.int64)
    if len(pia):
        bits = (np.asarray(material['piaValues']).reshape(len(pia), 64) > 0).astype(np.uint64)
        rest[pia] = np.bitwise_or.reduce(bits << np.arange(64, dtype=np.uint64), axis=1)
        rest[flat == 0] = 0
    start = rest.copy()
    start[np.asarray(material['startCells'], np.int64)] = np.asarray(material['startMasks'], np.uint64)
    start[np.asarray(material['startEmptied'], np.int64)] = 0
    now = rest.copy()
    edited, masks = world.grid.edited()
    now[np.asarray(edited, np.int64)] = np.asarray(masks, np.uint64)

    table = {int(r['id']): r for r in label_table}
    top = max(max(table, default=0), int(flat.max())) + 1

    def per_label(which, amounts):
        return np.bincount(flat[which], weights=amounts, minlength=top).astype(np.int64)

    totals = {name: per_label(cells, _count(mask[cells])) for name, mask in
              (('rest', rest), ('start', start), ('present', now))}
    places = {name: np.zeros(top, np.int64) for name in
              ('attached', 'looseInside', 'outside', 'inTransit', 'presentUnresolved')}
    owners = {int(cell): int(body) for cell, body in world.grid.owners().items() if now[int(cell)]}
    bodies, poses = {}, {}
    for cell, body in owners.items():
        bodies.setdefault(body, []).append(cell)
    for body in bodies:
        try:
            poses[body] = world.rigid.state(body)
        except (IndexError, KeyError, ValueError):
            pass   # a start flap or parked bone: no rigid body

    # --- what the engine is asked: geometry and the joints, bonds and grip that physically hold something ---
    bonds = world.attach.bonds() if world.attach else []
    anchored_bodies = {b['body'] for b in bonds if b['body']}
    joints = world.rigid.hinges() if world.rigid else []
    while True:
        more = {child for child, parent in joints if not parent or parent in anchored_bodies} - anchored_bodies
        if not more:
            break
        anchored_bodies |= more
    grips = [world.grasp.hand(slot) for slot in ('left', 'right')] if world.grasp else []
    held_bodies = {g['body'] for g in grips} - {0}

    regions = (soft or {}).get('regions', [])
    region = np.full(top, -1, np.int64)
    ties = np.zeros((max(1, len(regions)), top), bool)
    for r, row in enumerate(regions):
        region[np.asarray(row['labels'], np.int64)] = r
        ties[r, [label for label in row.get('tiedLabels', ()) if label < top]] = True
    classes = sorted({str(row.get('material', '')) for row in table.values()})
    by_label = np.asarray([region[l] if region[l] >= 0 else -1 - classes.index(str(table.get(l, {}).get('material', ''))
                                                                              ) if l in table else -1 - len(classes)
                           for l in range(top)], np.int64)
    group = by_label[flat]

    def tied(a, b):
        r = region[flat[a]]
        return (r >= 0) & ties[np.maximum(r, 0), flat[b]]

    bone_labels = [label for label, row in table.items() if row.get('material') == 'bone']
    bone = np.isin(labels, bone_labels) & (rest.reshape(labels.shape) != 0)

    def source_of(cell, sub):
        return (np.stack(np.unravel_index(cell, labels.shape), 1) + _OFFSETS[sub]) @ affine[:3, :3].T + affine[:3, 3]

    def moved_of(cell, sub):
        points = source_of(cell, sub)
        of = region[flat[cell]]
        for r in np.unique(of[of >= 0]):
            if world.soft is not None:
                points[of == r] = world.soft.deformed(regions[r]['name'], points[of == r])
        return points

    # --- static anatomy: fragments, anchoring, and where each separated one is ---
    flaps = np.asarray(sorted(c for c, body in owners.items() if body not in poses), np.int64)
    present, began = now.copy(), start.copy()
    present[np.asarray(sorted(owners), np.int64)] = 0
    began[flaps] = 0
    nodes, first = _Nodes(present), _Nodes(began)
    if len(nodes.cell):
        fragment = _components(nodes, labels.shape, group, tied, [(b['a'], b['b']) for b in bonds if not b['body']])
        n = int(fragment.max()) + 1
        low = np.log2((nodes.bits & (~nodes.bits + np.uint64(1))).astype(np.float64)).astype(np.int64)
        start_node = first.holding(nodes.cell, low)
        whole = np.where(start_node >= 0, _components(first, labels.shape, group, tied)[start_node], -1)
        counts = _count(nodes.bits)
        size = np.bincount(fragment, counts, n)
        retained = np.bincount(whole[whole >= 0], counts[whole >= 0], int(whole.max()) + 1)
        ijk = np.stack(np.unravel_index(nodes.cell, labels.shape), 1)
        edge = np.bincount(fragment, ((ijk == 0) | (ijk == np.asarray(labels.shape) - 1)).any(1), n) > 0
        bulk = (whole >= 0) & (2 * size[fragment] > retained[np.maximum(whole, 0)])
        anchored = edge | (np.bincount(fragment, bulk, n) > 0)
        anchored_whole = set(whole[anchored[fragment]].tolist()) - {-1}

        # Anchored by size alone, yet wholly beyond the skull where it was not at rest: it has left.
        check = np.flatnonzero((anchored & ~edge)[fragment])
        if len(check) and bone.any():
            check = check[np.argsort(fragment[check], kind='stable')]
            _, begin, sizes = np.unique(fragment[check], return_index=True, return_counts=True)
            rank = np.arange(len(check)) - np.repeat(begin, sizes)
            check = check[rank % np.repeat(np.maximum(1, sizes // 48), sizes) == 0]
            high = np.log2(nodes.bits[check].astype(np.float64)).astype(np.int64).clip(0, 63)
            cell, sub = np.tile(nodes.cell[check], 2), np.concatenate([low[check], high])
            sub = np.where((nodes.bits[np.tile(check, 2)] & _BIT[sub]) != 0, sub, np.tile(low[check], 2))
            of = fragment[np.tile(check, 2)]
            stayed = np.bincount(of, ~_outside(moved_of(cell, sub), bone, affine), n)
            was_in = np.bincount(of, ~_outside(source_of(cell, sub), bone, affine), n)
            anchored &= ~((stayed == 0) & (was_in > 0) & ~edge)

        gripped = set()
        for grip in grips:
            if grip['gripSamples']:
                cell, sub = np.asarray(grip['gripSamples'], np.int64).T
                node = nodes.holding(cell, sub)
                gripped |= set(fragment[node[node >= 0]].tolist())
        kind = np.where(anchored[fragment], 'attached', '').astype('<U17')
        loose = np.flatnonzero(~anchored[fragment])
        if len(loose):
            bits = (nodes.bits[loose][:, None] & _BIT) != 0
            which, sub = np.nonzero(bits)
            of = fragment[loose][which]
            out = _outside(moved_of(nodes.cell[loose][which], sub), bone, affine) if bone.any() else None
            for f in np.unique(fragment[loose]):
                members = loose[fragment[loose] == f]
                if int(f) in gripped:
                    name = 'inTransit'
                elif not (bulk[members].any() or int(whole[members[0]]) in anchored_whole) or out is None:
                    name = 'presentUnresolved'
                else:
                    mine = out[of == f]
                    name = 'outside' if mine.all() else 'inTransit' if mine.any() else 'looseInside'
                kind[members] = name
        for name in places:
            these = kind == name
            places[name] += np.bincount(flat[nodes.cell[these]], counts[these], top).astype(np.int64)
    if len(flaps):
        declared = [start_bodies.get(owners[int(c)]) for c in flaps]
        for name, value in (('presentUnresolved', None), ('outside', True), ('attached', False)):
            these = flaps[[d is value for d in declared]]
            places[name] += per_label(these, _count(now[these]))

    # --- bodies: a moving piece is where its pose puts it ---
    joined = []
    free = [body for body in poses if body not in anchored_bodies]
    if free:
        together = present.copy()
        carried = np.asarray(sorted(c for body in free for c in bodies[body]), np.int64)
        together[carried] = now[carried]
        every = _Nodes(together)
        fragment = _components(every, labels.shape, group, tied)
        moving = np.isin(every.cell, carried)
        for f in np.intersect1d(fragment[moving], fragment[~moving]):
            cells_of = every.cell[(fragment == f) & moving]
            joined.append((int(flat[cells_of[0]]), 'body still joined at rest', owners[int(cells_of[0])], 0))
    for body in poses:
        pose = poses[body]
        members = np.asarray(sorted(bodies[body]), np.int64)
        amounts = per_label(members, _count(now[members]))
        if body in anchored_bodies:
            places['attached'] += amounts
            continue
        if body in held_bodies:
            places['inTransit'] += amounts
            continue
        which, sub = np.nonzero((now[members][:, None] & _BIT) != 0)
        source = source_of(members[which], sub)
        weight = np.asarray([float(table[int(label)].get('densityKgPerM3', 1.)) for label in flat[members]])[which]
        centre = (source * weight[:, None]).sum(0) / weight.sum()
        x, y, z, w = np.asarray(pose['quaternion'], float) / np.linalg.norm(pose['quaternion'])
        turn = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                         [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                         [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
        points = (source - centre) @ turn.T + np.asarray(pose['position'], float)
        if not bone.any():
            places['presentUnresolved'] += amounts
            continue
        outside = _outside(points, bone, affine)
        places['outside' if outside.all() else 'inTransit' if outside.any() else 'looseInside'] += amounts

    disagreements = joined
    reasons = ledger['reasons']
    rows = {}
    for label in np.flatnonzero(totals['rest']):
        label = int(label)
        mine = {name: int(values[label]) for name, values in {**totals, **places}.items()}
        mine['removed'] = mine['start'] - mine['present']
        rows[label] = mine
        theirs = ledger['labels'].get(label)
        if theirs is None:
            disagreements.append((label, 'missing from the ledger', mine['start'], 0))
            continue

        def given(*names):
            return sum(int(reasons.get(name, {}).get(label, 0)) for name in names)

        gone = given(*REMOVED_UNRESOLVED)
        checks = (
            ('rest', mine['rest'], theirs['rest']),
            ('start', mine['start'], theirs['start']),
            ('attached', mine['attached'], theirs['attached']),
            ('loose inside', mine['looseInside'], theirs['looseInside']),
            ('held or crossing', mine['inTransit'], theirs['inTransit']),
            ('still represented, unresolved', mine['presentUnresolved'], theirs['unresolved'] - gone),
            ('outside and still represented', min(mine['outside'], theirs['extractedOutside']), mine['outside']),
            ('left the grid', mine['removed'],
             theirs['aspirated'] + theirs['extractedOutside'] - mine['outside'] + gone),
            ('sum of places', mine['start'], sum(theirs[place] for place in PLACES)))
        disagreements += [(label, what, a, b) for what, a, b in checks if a != b]
    if target is not None:
        chosen = np.unique(np.asarray(list(target), np.int64))
        chosen = chosen[flat[chosen] != 0]
        began, left = per_label(chosen, _count(start[chosen])), per_label(chosen, _count(start[chosen] & ~now[chosen]))
        for label, row in ledger['target']['labels'].items():
            for what, a, b in (('target start', int(began[label]), row['start']),
                               ('target removed', int(left[label]), row['removed'])):
                if a != b:
                    disagreements.append((label, what, a, b))
    return {'labels': rows, 'disagreements': disagreements}
