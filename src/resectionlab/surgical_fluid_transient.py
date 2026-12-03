"""Opt-in, bounded face transport for hydrostatic bodies on the recorded grid."""

from collections import deque
import math

import numpy as np


# Assumed-research propagation bound. There is no case measurement of transit speed.
SPEED_MM_PER_SECOND = 160.


def adjacent(cell, geo):
    x, rest = divmod(cell, geo.strides[0])
    y, z = divmod(rest, geo.strides[1])
    for index, length, stride in zip((x, y, z), geo.shape, geo.strides):
        if index > 0:
            yield cell - stride
        if index + 1 < length:
            yield cell + stride


def prepare(engine):
    """A source-label exterior collar for an operative host; grid outlets for generated scenes."""
    found = engine.__dict__.get('_fluid_transient_domain')
    if found is not None and found[0] is engine.scene:
        return found[1]
    exterior = None
    labels = engine.scene.labels
    if 'operativeExposureV1' in engine.state and any('scalp skin' == r['name'].lower() for r in engine.scene.regions):
        from scipy.ndimage import binary_erosion, binary_fill_holes
        # Accept only border-connected background at least one free face away from the
        # original filled source domain; the admitted current occupancy still governs flow.
        exterior = binary_erosion(~binary_fill_holes(labels != 0), border_value=1).ravel()
    engine.__dict__['_fluid_transient_domain'] = (engine.scene, exterior)
    return exterior


def outlet(geo, exterior, cell):
    x, rest = divmod(cell, geo.strides[0])
    y, z = divmod(rest, geo.strides[1])
    return (exterior is not None and bool(exterior[cell])) or any(
        p == 0 or p + 1 == n for p, n in zip((x, y, z), geo.shape))


def downhill(geo, exterior, start, free_at, eps, limit):
    path = [start]
    while len(path) < limit and not outlet(geo, exterior, path[-1]):
        cell = path[-1]
        height = geo.height(cell)
        candidates = [(geo.height(n), n) for n in adjacent(cell, geo) if free_at(n)
                      and (geo.height(n) < height - eps or (geo.height(n) <= height + eps and n < cell))]
        if not candidates:
            break
        path.append(min(candidates)[1])
    return path


def settle(geo, lookup, flood, exterior, cells, current, targets, target_q, spill, capacity_q,
           passes, alpha, reserved, eps, limit):
    escaped = 0
    if not passes:
        if (current > capacity_q).any():
            raise ValueError('FLUID_LOCAL_INLET_CAPACITY')
        return cells, current, escaped
    for _ in range(passes):
        cells, current, drained = _advance_face(geo, lookup, flood, exterior, cells, current, targets, target_q,
                                                max(0, spill - escaped), alpha, capacity_q, reserved, eps, limit)
        escaped += drained
        if not len(cells):
            break
    if (current > capacity_q).any():
        raise ValueError('FLUID_LOCAL_INLET_CAPACITY')
    return cells, current, escaped


def _advance_face(geo, lookup, flood, exterior, cells, current, targets, target_q, spill, alpha,
                  capacity_q, reserved, eps, limit):
    """Advance stock through its computed flood without depositing it past travelled faces.

    Target levels still come from hydrostatic equilibrium. Equal shortest paths
    break ties by current-grid cell. Moving cells carry their body's existing
    mixture; capacity, uptake and integer species accounting stay in the caller.
    """
    current_q = dict(zip(cells.tolist(), current.tolist()))
    wanted_q = dict(zip(targets.tolist(), target_q.tolist()))
    admitted = set(flood.cells.tolist()) if flood is not None else set()
    if flood is not None:
        admitted.update(flood.escape_path)
    admitted.update(current_q)
    admitted.update(wanted_q)
    free_at = lookup.scalar()
    destinations = [cell for cell, q in wanted_q.items() if q > current_q.get(cell, 0)]
    drains = set()
    if spill:
        for source in current_q:
            admitted.update(downhill(geo, exterior, source, free_at, eps, limit))
        for cell in admitted:
            if outlet(geo, exterior, cell):
                drains.add(cell)
            for n in adjacent(cell, geo):
                if outlet(geo, exterior, n) and free_at(n):
                    drains.add(n)
        destinations.extend(drains)
        admitted.update(drains)
    # Reverse routes through an admitted free face. Add local source cells above
    # the flooded level even if no equilibrium stock stays there.
    allowed = admitted - reserved
    distance = {cell: 0 for cell in sorted(set(destinations) & allowed)}
    queue = deque(distance)
    while queue:
        cell = queue.popleft()
        for n in adjacent(cell, geo):
            if n in allowed and n not in distance:
                distance[n] = distance[cell] + 1
                queue.append(n)
    new = current_q.copy()
    escaped = 0
    for source, amount in sorted(current_q.items()):
        keep = wanted_q.get(source, 0)
        surplus = amount - keep
        if surplus <= 0:
            continue
        give = min(surplus, max(math.ceil(alpha * surplus), amount - capacity_q))
        source_distance = distance.get(source, 0)
        receiving_faces = [source] if source in drains else sorted(
            (n for n in adjacent(source, geo) if distance.get(n, source_distance) < source_distance),
            key=lambda n: (distance[n], n))
        for cell in receiving_faces:
            if cell in drains:
                sent = min(give, max(0, spill - escaped))
                escaped += sent
            else:
                room = max(0, capacity_q - new.get(cell, 0))
                if not distance[cell] and cell in wanted_q:
                    room = min(room, max(0, wanted_q[cell] - new.get(cell, 0)))
                sent = min(give, room)
                new[cell] = new.get(cell, 0) + sent
            give -= sent
            new[source] -= sent
            if not give:
                break
        # The writer's bolus arrives once per world tick. Let the remaining
        # face intervals clear any inlet excess before publishing that tick.
        overflow = new[source] - capacity_q
        if overflow > 0:
            for n in adjacent(source, geo):
                if n in reserved or not free_at(n):
                    continue
                if outlet(geo, exterior, n):
                    escaped += overflow
                    new[source] -= overflow
                    overflow = 0
                    break
                sent = min(overflow, max(0, capacity_q - new.get(n, 0)))
                new[source] -= sent
                new[n] = new.get(n, 0) + sent
                overflow -= sent
                if not overflow:
                    break
    ordered = sorted(cell for cell, q in new.items() if q > 0)
    return np.asarray(ordered, dtype=np.int64), np.asarray([new[c] for c in ordered], dtype=np.int64), escaped
