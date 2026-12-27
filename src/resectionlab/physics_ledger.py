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
    """True where ``bone`` lies between its centroid and the point and none of it lies beyond the point."""
    inverse = np.linalg.inv(affine)
    at = points @ inverse[:3, :3].T + inverse[:3, 3]
    centre = np.argwhere(bone).mean(0)
    d = at - centre
    return ~_meets(at, d, np.inf, bone) & _meets(np.broadcast_to(centre, at.shape), d, 1., bone)


def recount_material(world, ledger, *, labels, affine, label_table, material, start_bodies=None, target=None):
    """Count again from the scene's arrays (``labels``, ``material`` as the native scene took them) and the grid's
    masks and owners, and compare with ``ledger`` (``material_ledger``). Not covered: which static samples were cut
    free while held (counted with the static ones) and free soft pieces (opt-in)."""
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
    owners = {int(cell): int(body) for cell, body in world.grid.owners().items() if now[int(cell)]}
    bodies = {}
    for cell, body in owners.items():
        bodies.setdefault(body, []).append(cell)
    places = {name: np.zeros(top, np.int64) for name in
              ('attached', 'looseInside', 'bodyOutside', 'held', 'presentUnresolved')}
    owned = np.asarray(sorted(owners), np.int64)
    if len(owned):
        places['attached'] -= per_label(owned, _count(now[owned]))
    places['attached'] += totals['present']

    anchored = set(world.attach.bonded_bodies()) if world.attach else set()
    joints = world.rigid.hinges()
    while True:
        more = {child for child, parent in joints if not parent or parent in anchored} - anchored
        if not more:
            break
        anchored |= more
    held = {world.grasp.hand(slot)['body'] for slot in ('left', 'right')} - {0}
    bone_labels = [label for label, row in table.items() if row.get('material') == 'bone']
    bone = np.isin(labels, bone_labels) & (rest.reshape(labels.shape) != 0)
    offsets = (np.stack([np.arange(64) // 16, (np.arange(64) // 4) % 4, np.arange(64) % 4], 1) + .5) / 4 - .5
    for body, members in bodies.items():
        members = np.asarray(sorted(members), np.int64)
        amounts = per_label(members, _count(now[members]))
        try:
            pose = world.rigid.state(body)
        except (IndexError, KeyError, ValueError):
            declared = start_bodies.get(body)
            places['presentUnresolved' if declared is None else 'bodyOutside' if declared else 'attached'] += amounts
            continue
        if body in anchored:
            places['attached'] += amounts
            continue
        if body in held:
            places['held'] += amounts
            continue
        set_bits = ((now[members][:, None] >> np.arange(64, dtype=np.uint64)) & np.uint64(1)).astype(bool)
        which, sub = np.nonzero(set_bits)
        ijk = np.stack(np.unravel_index(members[which], labels.shape), 1)
        source = (ijk + offsets[sub]) @ affine[:3, :3].T + affine[:3, 3]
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
        places['bodyOutside' if outside.all() else 'held' if outside.any() else 'looseInside'] += amounts

    disagreements = []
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

        checks = (
            ('rest', mine['rest'], theirs['rest']),
            ('start', mine['start'], theirs['start']),
            ('static and attached', mine['attached'], theirs['attached'] + given('cutFreeWhileHeld')),
            ('loose inside', mine['looseInside'], theirs['looseInside']),
            ('held or crossing', mine['held'], theirs['inTransit'] - given('cutFreeWhileHeld')),
            ('left the grid', mine['removed'], theirs['aspirated'] + theirs['extractedOutside'] - mine['bodyOutside']
             + theirs['unresolved'] - mine['presentUnresolved']),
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
