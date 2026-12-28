"""Sparse material identity lookup over immutable source cells.

No patient-sized occupancy array is allocated during transitions. Dense conversion
is explicitly available for inspection/tests, never required by the engine.
"""
from itertools import repeat
from operator import is_
from types import MappingProxyType

import numpy as np
from .core import immutable_array
from . import native_backend
from . import reference_paths

_native_fallback = object()


def values_many(occupancy, ids):
    """Occupancy values of a 1-D int64 cover, element for element ``occupancy[int(i)]``.

    Occupancy owners answer through their ``values_many``; any other indexable
    (a plain array in test doubles) through its own array indexing.
    """
    method = getattr(occupancy, 'values_many', None)
    if method is not None:
        return method(ids)
    return np.asarray(occupancy[ids])


_MAX_SORTED_CLEARED_BYTES = 8 * 1024**2
# A cover at most this size, or small beside the sparse maps, is resolved cell
# by cell against the live mappings. Larger covers use the array paths, whose
# per-call cost is proportional to the moved and membership maps.
_SMALL_QUERY_CELLS = 64


def _exact_integer_set(cells):
    """True when every member is an exact int in int64 range (as the original generator test)."""
    if not cells:
        return True
    return (all(map(is_, map(type, cells), repeat(int)))
            and min(cells) >= -(1 << 63) and max(cells) < (1 << 63))


def add_operative_destinations(base, cleared, pairs, bodies, destinations, memberships):
    """Apply exposure pairs in their declared order and keep all source memberships."""
    for original, target in pairs:
        previous = destinations.get(target)
        if previous is None and base[target] and target not in cleared:
            previous = target + 1
        if previous is not None:
            if bodies.get(previous - 1) != bodies[original]:
                raise ValueError('OPERATIVE_DISPLACEMENT_COLLISION')
            memberships.setdefault(target, [previous - 1]).append(original)
        destinations[target] = original + 1


class _OperativeDestinations:
    """A checked overlay over the immutable, unshifted base raster."""

    def __init__(self, labels, base, pairs, targets, cleared, bodies):
        self.labels, self.pairs, self.targets = labels, pairs, targets
        self.base_occupants = frozenset(cell for cell in targets if base[cell])
        self.cleared_targets = self.base_occupants.intersection(cleared)
        self.bodies = MappingProxyType(bodies.copy())
        moved, groups = {}, {}
        add_operative_destinations(base, cleared, pairs, bodies, moved, groups)
        self.moved = MappingProxyType(moved)
        self.memberships = MappingProxyType({cell: tuple(owners) for cell, owners in groups.items()})


def reuse_operative_destinations(engine, base, cleared, pairs, destinations, memberships):
    """Reuse validated exposure claims when no held or soft claim shares a target."""
    labels, bodies = engine.scene.labels, engine._operative_body_for_cell
    if type(pairs) is not tuple or type(bodies) is not dict or labels.flags.writeable:
        return False
    memo = engine.__dict__.get('_unshifted_operative_destinations')
    same_pairs = memo is not None and memo.labels is labels and memo.pairs is pairs
    targets = memo.targets if same_pairs else frozenset(target for _, target in pairs)
    if not targets.isdisjoint(destinations):
        return False
    if (not same_pairs or memo.cleared_targets != memo.base_occupants.intersection(cleared)
            or memo.bodies != bodies):
        if not all(type(cell) is int and type(body) is str for cell, body in bodies.items()):
            return False
        memo = _OperativeDestinations(labels, base, pairs, targets, cleared, bodies)
        engine._unshifted_operative_destinations = memo
    destinations.update(memo.moved)
    memberships.update((cell, list(owners)) for cell, owners in memo.memberships.items())
    return True


class MaterialOccupancy:
    def __init__(self, labels, cleared, moved, memberships=None):
        self.memberships = memberships or {}
        self.labels = labels.ravel()
        self.cleared = frozenset(cleared)
        self._integer_cleared = self.cleared if _exact_integer_set(self.cleared) else None
        self._sorted_integer_cleared = None
        self.moved = dict(moved)

    def _small_query(self, ids, sparse):
        """Admit a one-dimensional cover small enough for exact per-cell lookups."""
        return (ids.ndim == 1 and self.cleared is self._integer_cleared and type(self.moved) is dict
                and (ids.size <= _SMALL_QUERY_CELLS or ids.size * 8 <= sparse))

    def _cell_values(self, ids):
        """Per-cell occupancy of a 1-D int64 cover: moved owner, else cleared/empty 0, else cell + 1.

        This is the rule of the native and array paths, read from the live
        public mappings, so a caller's edit between queries is still honoured.
        """
        present = (self.labels[ids] != 0).tolist()
        moved, cleared = self.moved, self.cleared
        values = []
        for cell, occupied in zip(ids.tolist(), present):
            owner = moved.get(cell)
            values.append((0 if not occupied or cell in cleared else cell + 1) if owner is None else owner)
        return values

    def __getitem__(self, indices):
        if np.isscalar(indices):
            i = int(indices)
            return self.moved.get(i, 0 if i in self.cleared or not self.labels[i] else i + 1)
        ids = np.asarray(indices, dtype=np.int64)
        if self._small_query(ids, len(self.moved)):
            return np.array(self._cell_values(ids), dtype=np.int64).reshape(ids.shape)
        if self.cleared is self._integer_cleared:
            native = native_backend.occupancy_values(self.labels, ids, self.cleared, self.moved, _native_fallback)
            if native is not _native_fallback:
                return native
        values = np.where(self.labels[ids] != 0, ids + 1, 0)
        if self.cleared:
            if self.cleared is self._integer_cleared and ids.size <= len(self.cleared):
                # Collision covers are small while the cleared ledger grows
                # throughout an episode. Query its immutable hash set directly
                # instead of rebuilding/sorting the complete ledger each time.
                cleared = np.fromiter((cell in self.cleared for cell in ids.flat),
                                      dtype=np.bool_, count=ids.size).reshape(ids.shape)
            elif self.cleared is self._integer_cleared and len(self.cleared) <= _MAX_SORTED_CLEARED_BYTES // 8:
                # The owner already holds an immutable exact cleared set. Large
                # capsule covers need no repeated unique/sort of that ledger.
                # Search accepts arbitrary query ordering, shape and duplicates.
                if self._sorted_integer_cleared is None:
                    self._sorted_integer_cleared = immutable_array(sorted(self.cleared), np.int64)
                ledger = self._sorted_integer_cleared
                positions = np.minimum(np.searchsorted(ledger, ids), len(ledger) - 1)
                cleared = ledger[positions] == ids
            else:
                cleared = np.isin(ids, np.fromiter(self.cleared, dtype=np.int64))
            values[cleared] = 0
        if self.moved:
            # Moved ownership takes precedence over a cleared source location.
            # Rebuild these small sparse arrays so the public mapping remains
            # authoritative even if a caller updates it between queries.
            keys = np.array(sorted(self.moved), dtype=np.int64)
            positions = np.searchsorted(keys, ids)
            positions = np.minimum(positions, len(keys) - 1)
            matched = keys[positions] == ids
            owners = np.array([self.moved[int(k)] for k in keys], dtype=np.int64)
            values[matched] = owners[positions[matched]]
        return values

    def values_many(self, ids):
        """Values of a cover in one array query; each equals the scalar ``self[int(i)]``.

        ``RESECTIONLAB_REFERENCE_PATHS=occupancy-lookup`` answers through the
        scalar lookup instead, the reference for this equality.
        """
        ids = np.asarray(ids, dtype=np.int64)
        if reference_paths.use_reference('occupancy-lookup'):
            return np.array([self[cell] for cell in ids.ravel().tolist()], dtype=np.int64).reshape(ids.shape)
        return np.asarray(self[ids])

    def material_ids(self, indices):
        ids = np.asarray(indices, dtype=np.int64)
        memberships = self.memberships
        if (type(memberships) is dict and type(self).__getitem__ is MaterialOccupancy.__getitem__
                and self._small_query(ids, len(self.moved) + 4 * len(memberships))):
            # Same set, filled in the same order: retained single owners in
            # cover order, then every shared cell's sources in ascending cell order.
            result = set()
            shared = []
            for cell, value in zip(ids.tolist(), self._cell_values(ids)):
                if cell in memberships:
                    shared.append(cell)
                elif value != 0:
                    result.add(int(value) - 1)
            for cell in sorted(set(shared)):
                result.update(memberships[cell])
            return sorted(result)
        values = self[ids]
        if self.memberships:
            shared = np.isin(ids, np.fromiter(self.memberships, dtype=np.int64))
            result = set((values[(values != 0) & ~shared] - 1).tolist())
            for cell in np.unique(ids[shared]):
                result.update(self.memberships[int(cell)])
        else:
            result = set((values[values != 0] - 1).tolist())
        return sorted(result)

    def __array__(self, dtype=None, copy=None):
        result = np.where(self.labels != 0, np.arange(len(self.labels), dtype=np.int32) + 1, 0)
        if self.cleared: result[list(self.cleared)] = 0
        if self.moved:
            result[list(self.moved)] = list(self.moved.values())
        return result.astype(dtype, copy=False) if dtype is not None else result


def material_fraction(engine, sources):
    """Fraction of each source cell that is still material (additive query; whole cells are 1 or 0).

    Under removal field revision 2 with the pia-clipped material boundary this is
    the retained sub-sample count over n**3 (a boundary cell starts below 1; an
    exterior cell is 0). Otherwise the removal field's retained fraction, and 1
    for cells outside it. Removed cells are 0. Occupancy itself is unchanged.
    """
    from . import surgical_removal_field as removal_field
    sources = [int(source) for source in sources]
    removed = set(engine.state['removed'])
    field = removal_field.state(engine)
    if field is None:
        return np.asarray([0. if source in removed else 1. for source in sources])
    frame = removal_field._frame(engine, field['declaration']['subSamplesPerAxis'])
    from .surgical_material_boundary import current_masks_and_radii
    masks, _ = current_masks_and_radii(engine, field, frame, sources)
    fraction = masks.sum(axis=1) / frame.count
    fraction[[source in removed for source in sources]] = 0.
    return fraction
