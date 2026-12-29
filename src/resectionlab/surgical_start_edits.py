"""A prepared field declared on an intact start: tissue taken out before the session begins (``startEdits`` revision 1).

A start package carries the case, the engine state and its recorded actions, and is checked by replaying them. It has
no place for a native world. The last action of a prepared field is therefore a ``configure`` with
``startEdits: {revision: 1, solids: [...]}``: oriented boxes whose scalp, bone and dura the native world clears when it
starts, in the order of the list. The state keeps the revision, a digest of the list and what it takes by region; every
native recording made on the start names them too. A package without the declaration is unchanged.

The list is an assumption of the research setup, not an operated opening: straight box edges, no scalp or dural flap,
no blood, no loaded tissue. Only the layers in ``REMOVABLE`` may be taken. A list that would take a sample of brain,
vessel, lesion, sinus roof or nerve is refused. The Python engine's own state still holds the closed head, so it admits
no further action and only the Sandbox opens such a start.
"""
from __future__ import annotations

from collections.abc import Mapping
import math

import numpy as np

from .core import semantic_digest

FIELD, PROPERTY, REVISION, STAGE = 'startEdits', 'startEditsV1', 1, 'prepared_field_declared'
CLASSES = ('soft_tissue', 'bone', 'membrane')
# The regions the scalp and bone clearance of the intact start takes, by the names their builders give them.
REMOVABLE = ('Scalp skin', 'Subcutaneous tissue and galea', 'Loose areolar tissue under the galea (assumed)',
             'Pericranium under the scalp (assumed)', 'Skull cortical bone', 'Dura (assumed)')
MAX_SOLIDS, SAMPLES = 1000, 4
STATEMENT = ('Prepared exposure made by declared removal of scalp, bone and dura. Straight box edges, no scalp flap. '
             'Not an operated opening.')
SANDBOX_ONLY = ('PREPARED_FIELD_SANDBOX_ONLY: This start is a prepared field. Its opening exists only in the Sandbox; '
                'Rehearse would show an intact head. Open it in the Sandbox, or open the intact start here.')
_KEYS = {'kind', 'centre', 'axes', 'half', 'classes'}


def _vector(value, name):
    if not isinstance(value, (list, tuple)) or len(value) != 3 or not all(
            type(v) in (int, float) and math.isfinite(v) for v in value):
        raise ValueError(f'START_EDITS_INVALID: {name} needs three finite numbers')
    return np.asarray(value, float)


def _box(solid):
    if not isinstance(solid, Mapping) or set(solid) != _KEYS or solid['kind'] != 'box':
        raise ValueError('START_EDITS_INVALID: a solid is a box with centre, axes, half and classes')
    if not isinstance(solid['axes'], (list, tuple)) or len(solid['axes']) != 3:
        raise ValueError('START_EDITS_INVALID: axes needs three rows')
    axes = np.stack([_vector(row, 'axes') for row in solid['axes']])
    half = _vector(solid['half'], 'half')
    gram = axes @ axes.T
    if (np.abs(np.sqrt(np.diag(gram)) - 1.) > 1e-9).any() or np.abs(gram - np.eye(3)).max() > 1e-6 or (half <= 0).any():
        raise ValueError('START_EDITS_INVALID: a box needs unit axes at right angles and a positive size')
    classes = solid['classes']
    if (not isinstance(classes, (list, tuple)) or not classes or len(set(classes)) != len(classes)
            or not set(classes) <= set(CLASSES)):
        raise ValueError('START_EDITS_INVALID: classes are among ' + ', '.join(CLASSES))
    return _vector(solid['centre'], 'centre'), axes, half, set(classes)


def taken(scene, solids):
    """Quarter-cell samples the boxes take together, by region id, from the labels alone: an upper bound of what the
    native world clears, whose grid also ends at the drawn pia."""
    labels, affine = np.asarray(scene.labels), np.asarray(scene.affine, float)
    inverse, shape = np.linalg.inv(affine), np.asarray(labels.shape)
    material = np.zeros(int(labels.max()) + 1, dtype=object)
    for region in scene.regions:
        if int(region['id']) < len(material):
            material[int(region['id'])] = str(region['material'])
    steps = (np.arange(SAMPLES) + .5) / SAMPLES - .5
    offsets = np.stack(np.meshgrid(steps, steps, steps, indexing='ij'), -1).reshape(-1, 3) @ affine[:3, :3].T
    reach, bits = np.linalg.norm(affine[:3, :3], axis=0).sum() / 2., {}
    for solid in solids:
        centre, axes, half, classes = _box(solid)
        corners = np.array([[x, y, z] for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)]) * half @ axes + centre
        index = corners @ inverse[:3, :3].T + inverse[:3, 3]
        lo = np.clip(np.floor(index.min(0)).astype(int) - 1, 0, shape)
        hi = np.clip(np.ceil(index.max(0)).astype(int) + 2, 0, shape)
        block = labels[tuple(slice(a, b) for a, b in zip(lo, hi))]
        cells = np.argwhere(np.isin(block, np.flatnonzero([m in classes for m in material]))) + lo
        near = (np.abs((cells @ affine[:3, :3].T + affine[:3, 3] - centre) @ axes.T) <= half + reach).all(1)
        cells = cells[near]
        points = (cells @ affine[:3, :3].T + affine[:3, 3])[:, None] + offsets
        inside = (np.abs((points - centre) @ axes.T) <= half).all(2)
        for cell, row in zip(np.ravel_multi_index(cells.T, labels.shape).tolist(), inside):
            if row.any():
                bits[cell] = bits.get(cell, False) | row
    out = {}
    flat = labels.ravel()
    for cell, row in bits.items():
        out[int(flat[cell])] = out.get(int(flat[cell]), 0) + int(np.count_nonzero(row))
    return out


def configure(engine, declaration):
    """Admit the declaration on an intact Sandbox start and record it in the state."""
    from . import surgical_removal_field as removal_field
    from . import surgical_world_clock as world_clock
    if not isinstance(declaration, Mapping) or set(declaration) != {'revision', 'solids'} or type(
            declaration['revision']) is not int or declaration['revision'] != REVISION:
        raise ValueError(f'START_EDITS_INVALID: revision {REVISION} and its solids')
    solids = declaration['solids']
    if not isinstance(solids, (list, tuple)) or not 0 < len(solids) <= MAX_SOLIDS:
        raise ValueError(f'START_EDITS_INVALID: between 1 and {MAX_SOLIDS} solids')
    if not engine._operative or 'preparedExposureV1' in engine.scene.properties or engine.state['removed']:
        raise ValueError('START_EDITS_REQUIRE_AN_INTACT_START')
    field = removal_field.state(engine)
    if field is None or not world_clock.revision_3(engine):
        raise ValueError('START_EDITS_REQUIRE_THE_SANDBOX_MODELS')
    if int(field['declaration']['subSamplesPerAxis']) != SAMPLES:
        raise ValueError('START_EDITS_REQUIRE_QUARTER_CELL_SAMPLES')
    names = {int(region['id']): str(region['name']) for region in engine.scene.regions}
    counts = taken(engine.scene, solids)
    if not counts:
        raise ValueError('START_EDITS_TAKE_NOTHING')
    kept = sorted(names[label] for label in counts if names[label] not in REMOVABLE)
    if kept:
        raise ValueError('START_EDITS_REFUSED: the list would take ' + ', '.join(kept)
                         + '; only scalp, skull bone and dura may be taken')
    volume = engine.scene.voxel_mm3 / SAMPLES ** 3
    engine.state[PROPERTY] = {
        'revision': REVISION, 'stage': STAGE, 'provenance': 'assumed-research', 'statement': STATEMENT,
        'digest': semantic_digest(_plain(solids)), 'solids': len(solids),
        'takenAtMostMm3ByRegion': {names[label]: round(counts[label] * volume, 3) for label in sorted(counts)}}
    return {'kind': 'prepared_field_declared', 'revision': REVISION, 'digest': engine.state[PROPERTY]['digest']}


def _plain(solids):
    return [{'kind': 'box', 'centre': [float(v) for v in s['centre']], 'axes': [[float(v) for v in row] for row in s['axes']],
             'half': [float(v) for v in s['half']], 'classes': [str(c) for c in s['classes']]} for s in solids]


def _declaration(actions):
    for action in reversed(actions or ()):
        if isinstance(action, Mapping) and FIELD in action:
            return action[FIELD]
    return None


def declared(engine):
    """``(record, solids)`` of a prepared field, or None. The list is the recorded action's and must have the state's digest."""
    record = engine.state.get(PROPERTY)
    if record is None:
        return None
    solids = _plain(_declaration(engine.actions)['solids'])
    if semantic_digest(solids) != record['digest']:
        raise ValueError('START_EDITS_INCONSISTENT: the recorded list is not the declared one')
    return record, solids


def clear(world, scene_regions, solids):
    """Take the declared solids out of a native world that has not started. Nothing outside ``REMOVABLE`` may go."""
    names = {int(region['id']): str(region['name']) for region in scene_regions}
    for solid in solids:
        for label, count in world.grid.clear_solid(solid, solid['classes']).items():
            if count and names.get(int(label)) not in REMOVABLE:
                raise ValueError('START_EDITS_REFUSED: the native world lost ' + str(names.get(int(label), label)))


def summary(toolbox):
    """What the page needs of a saved prepared field before its history is verified: revision, digest and count."""
    try:
        declaration = _declaration(toolbox['branches'][toolbox['branchId']]['actions'])
        return None if declaration is None else {'revision': declaration['revision'], 'stage': STAGE, 'solids': len(declaration['solids']),
                                                 'digest': semantic_digest(_plain(declaration['solids'])), 'statement': STATEMENT}
    except (KeyError, TypeError):
        return None
