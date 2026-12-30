"""Opt-in ``surfaceRevision: 2`` of the operative working grid: brain, dura and bone where the scan shows them.

Revision 1 (undeclared) looks for the skull from the top of the grid, strips the dura from
the bone before the operation and keeps the head model's brain surface. Revision 2:

* The whole intracranial surface against bone gets the assumed one-cell dura, whatever the
  height of the grid. Where a loose vessel or tumour label lies against bone there is no dura:
  the start holds none there and draws none.
* The venous sinus gets its dural roof. A sinus runs between the two dural layers, so where its
  label touches the inner face of the bone its outermost cell becomes dura: the enhancement the
  label was read from includes the wall. Where the label is only one cell deep the lumen is kept
  and the innermost bone cell becomes the roof instead. The roof has its own region.
* No epidural plane is stripped in advance. The dura lies against the bone, and freeing it is
  part of the operation.
* With a ``resectionlab.brain-surface-estimate.v1`` file (the brain's outer edge one reader
  read on the scan), free space between the modelled brain top and the edge becomes cortex.
  Brain is never lowered, the cell against bone stays free for the dura, and a gap wider
  than ``maximumRaiseMm`` is a sulcus or fissure and stays open. Tumour, bone and vessel
  labels are never changed.
* Loose vessel cells of the source model lying on a vein the scene now declares
  (``surgical_vein_estimate``) are pieces of that same vein and are released to free space.

Revision 3 is revision 2 whose pia rises with the brain. The world holds brain only inside the registered pia, so under
revision 2 about half of the cells this module added held no tissue. The record then lists the raised columns and
``surgical_source_surfaces`` lays the pia on them, and over labelled tumour the head model's pia ran under; the move fades
with depth and a sulcus stays open. This changes contact.
Stray flecks of bone, scalp, dura and brain join the tissue round them, and the assumed ties of the vessels are declared.

Revision 4 replaces how revision 3 lifts the pia. Moving the old sheet onto every raised column copied the 1 mm cell steps
into it and pulled thin necks up where it had dipped inside one or two columns, which left loose slivers of cortex. The
raise may now step at most ``STEP_CELLS`` between neighbouring columns, sulci apart, and ``surgical_source_surfaces``
extracts the pia as one closed surface from the head model's brain together with the raised and tumour cells. Free cells
under that pia become cortex (``cortexUnderPia``): a model estimate, not a reading of the scan.
The dura is closed over loose vessel and tumour labels lying on bone (``close_dura``), where revisions 2 and 3 have none.
The pia is kept out of the dura over it. The other sheets are held closer to their cells, the drawn dura covers the sinus,
and a hole in the drawn dura over dura cells is closed; that changes the drawing only.

What was changed is recorded in ``surfaceEstimateV1``. Dural thickness and its adherence to
the bone are not known for any patient here.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from scipy import ndimage
from scipy.spatial import cKDTree

SCHEMA = 'resectionlab.brain-surface-estimate.v1'
PROPERTY = 'surfaceEstimateV1'
PROVENANCE = 'estimated brain surface'
REVISIONS = (1, 2, 3, 4)
# A working column takes the reading of the nearest read column within this distance across the axis.
COLUMN_MATCH_MM = 1.
# Revision 3: a piece of tissue up to this many cells that nothing holds is a fleck of the segmentation.
FLECK_CELLS = 30
# Revision 4: the raise leaves no step above this between face-neighbouring columns, unless the head model had it.
STEP_CELLS = 3
# Source-model vessel cells this close to a declared vein's traced axis are pieces of it.
SAME_VEIN_MM = 2.
BRAIN = ('cortex', 'white', 'deep', 'cerebellum', 'brainstem', 'tumour_rim', 'tumour_core')
VESSELS = ('vein', 'artery', 'angiography_vessel')
# The name holds "dura", so drawing, contact and cutting treat the roof as dura.
ROOF = 'Dural roof of the sagittal sinus (assumed)'
ROOF_ROW = (ROOF, 'membrane', 'dura', '#c4b3bc', 'dura', 'assumed')
# A vein cell this close to brain or CSF lies inside the skull (a sinus is up to about 7 mm deep under its roof); the
# jugular in the neck does not.
INSIDE_SKULL_MM = 8.
_FACES, _BLOCK = ndimage.generate_binary_structure(3, 1), np.ones((3, 3, 3), bool)
_TOUCH = ndimage.generate_binary_structure(3, 2)


def validate(record, *, host_case_hash=None):
    if not isinstance(record, dict) or record.get('schema') != SCHEMA or record.get('provenance') != PROVENANCE:
        raise ValueError(f'BRAIN_SURFACE_INVALID: a {SCHEMA} record with provenance "{PROVENANCE}" is required')
    if host_case_hash is not None and record.get('hostCaseHash') != host_case_hash:
        raise ValueError('BRAIN_SURFACE_OTHER_HOST: the surface was read for another head')
    points = np.asarray(record.get('pointsRasMm'), float)
    if points.ndim != 2 or points.shape[1:] != (3,) or not len(points) or not np.isfinite(points).all():
        raise ValueError('BRAIN_SURFACE_INVALID: finite edge points are required')
    if (type(record.get('readers')) is not int or record['readers'] < 1 or 'columnsUnread' not in record
            or any(not float(record.get(key) or 0.) > 0. for key in ('resolutionMm', 'positionUncertaintyMm',
                                                                      'maximumRaiseMm'))):
        raise ValueError('BRAIN_SURFACE_INVALID: readers, unread columns, resolution, uncertainty and the largest '
                         'raise are required')
    return record


def load(path, *, host_case_hash=None):
    return validate(json.loads(Path(path).read_text()), host_case_hash=host_case_hash)


def _brain(role):
    return np.any([mask for name, mask in role.items() if name in BRAIN], axis=0)


def raise_brain(record, role, shape, affine, *, step=None):
    """Fill free space between the modelled brain top and the edge read on the scan with cortex; edits ``role``.

    With ``step`` the raise is evened out (``_limit_steps``)."""
    affine = np.asarray(affine, float)
    inverse = np.linalg.inv(affine)
    spacing = float(np.linalg.norm(affine[:3, 0]))
    read = np.asarray(record['pointsRasMm'], float) @ inverse[:3, :3].T + inverse[:3, 3]
    low, high = np.floor(read[:, :2].min(axis=0)).astype(int), np.ceil(read[:, :2].max(axis=0)).astype(int) + 1
    low, high = np.maximum(low, 0), np.minimum(high, shape[:2])
    columns = np.stack(np.meshgrid(np.arange(low[0], high[0]), np.arange(low[1], high[1]), indexing='ij'), -1).reshape(-1, 2)
    distance, nearest = cKDTree(read[:, :2]).query(columns)
    brain, csf = _brain(role), role['csf']
    bone = role['cortical_bone'] | role['cancellous_bone']
    against_bone = ndimage.binary_dilation(bone, structure=ndimage.generate_binary_structure(3, 2))
    added = np.zeros(shape, bool)
    raised_by = []
    edges, tops = np.full(shape[:2], np.nan), np.full(shape[:2], -1)
    counts = {'columnsMatched': 0, 'columnsRaised': 0, 'columnsLeftAsSulcus': 0}
    limit = float(record['maximumRaiseMm']) / spacing
    for (i, j), near, index in zip(columns, distance, nearest):
        if near * spacing > COLUMN_MATCH_MM:
            continue
        edge = read[index, 2]
        # The brain top below the edge: the edge lies above it, or it is already high enough.
        top = np.flatnonzero(brain[i, j, :int(np.ceil(edge)) + 3])
        if not len(top):
            continue
        counts['columnsMatched'] += 1
        gap = edge - (top[-1] + .5)
        if gap > limit:
            counts['columnsLeftAsSulcus'] += 1
            continue
        edges[i, j], tops[i, j] = edge, top[-1]
        raised = 0
        for k in range(top[-1] + 1, top[-1] + 1 + max(0, int(round(gap)))):
            if not csf[i, j, k] or against_bone[i, j, k]:
                break
            added[i, j, k] = True
            raised += 1
        counts['columnsRaised'] += raised > 0
        if raised:
            raised_by.append([int(i), int(j), int(top[-1]), raised])
    if step is not None:
        raised_by, counts['stepLimit'] = _limit_steps(added, csf & ~against_bone, edges, tops, step)
        counts['columnsRaised'] = len(raised_by)
    over_tumour = role.get('tumour_rim', added & False) | role.get('tumour_core', added & False)
    below = np.zeros(shape, bool)
    below[:, :, 1:] = over_tumour[:, :, :-1]
    role['cortex'] = role['cortex'] | added
    role['csf'] = csf & ~added
    return {**counts, 'cortexCellsAdded': int(added.sum()), 'firstCellAddedOverTumour': int((added & below).sum())}, raised_by


def _limit_steps(added, free, edges, tops, step):
    """Even out the raise; edits ``added`` and returns the raised columns with what was done.

    Between two face-neighbouring columns that were read and are no sulcus, the lower one rises until the step is
    ``step`` cells, as far as its own edge and free space allow. Added cells still standing over a neighbour by more
    are then taken back. A step the head model had before stays, and so does every cell of the head model."""
    before, top = tops, tops + added.sum(axis=2)
    known = tops >= 0
    first = added.copy()

    def beside(field, worst, fill):
        padded = np.pad(np.where(known, field, fill), 1, constant_values=fill)
        return worst.reduce([padded[2:, 1:-1], padded[:-2, 1:-1], padded[1:-1, 2:], padded[1:-1, :-2]])
    while True:
        rows = np.argwhere(known & (top < beside(top, np.maximum, -1) - step) & (top + 1 <= np.nan_to_num(edges, nan=-1.)))
        rows = [(i, j) for i, j in rows if free[i, j, top[i, j] + 1]]
        if not rows:
            break
        for i, j in rows:
            top[i, j] += 1
            added[i, j, top[i, j]] = True
    while (over := known & (top > before) & (top > beside(top, np.minimum, 10 ** 6) + step)).any():
        for i, j in np.argwhere(over):
            added[i, j, top[i, j]] = False
            top[i, j] -= 1
    rows = np.argwhere(known & (top > before))
    return ([[int(i), int(j), int(before[i, j]), int(top[i, j] - before[i, j])] for i, j in rows],
            {'cells': step, 'cellsAdded': int((added & ~first).sum()), 'cellsTakenBack': int((first & ~added).sum())})


def release_superseded_vessels(vein_estimate, role, shape, affine):
    """Free the source model's loose vessel pieces that lie on a declared vein; the sinus and its branches stay."""
    affine = np.asarray(affine, float)
    released = {}
    lines = np.concatenate([np.asarray(row['stationsRasMm'], float) for row in vein_estimate['branches']])
    tree = cKDTree(lines)
    for name in VESSELS:
        mask = role.get(name)
        if mask is None or not mask.any():
            continue
        parts, count = ndimage.label(mask, np.ones((3, 3, 3)))
        largest = int(np.argmax(np.bincount(parts.ravel())[1:])) + 1
        loose = np.argwhere(mask & (parts != largest))
        if not len(loose):
            continue
        near = tree.query(loose @ affine[:3, :3].T + affine[:3, 3])[0] <= SAME_VEIN_MM
        cells = tuple(loose[near].T)
        role[name] = mask.copy()
        role[name][cells] = False
        role['csf'][cells] = True
        released[name] = int(near.sum())
    return released


def _largest(mask, structure):
    parts, count = ndimage.label(mask, structure)
    return parts == int(np.argmax(np.bincount(parts.ravel())[1:])) + 1 if count else mask


def sinus_roof(role, affine, *, branches=None, join_faces=True):
    """Put a one-cell dural roof between the venous sinus and the bone; edits ``role`` and returns (mask, receipt).

    The outermost lumen cell becomes dura where a lumen cell off the bone lies beside it. Elsewhere the lumen is one
    cell deep and the bone cells it touches become dura, unless that would leave no bone over the roof. A lumen cell
    whose loss would part the lumen, or part it from the declared veins (the mask ``branches``), is treated as one cell
    deep. ``join_faces=False`` is the looser rule, under which a lumen joined only at edges counts as one: it is run for
    comparison and recorded, never built.
    """
    from .surgical_host_rehearsal import _BRAIN_ROLES
    empty = np.zeros(role['vein'].shape, bool)
    if not role['vein'].any():
        return empty, {'lumenCellsBefore': 0, 'lumenCellsAfter': 0}
    sinus = _largest(role['vein'], _BLOCK)
    bone = role['cortical_bone'] | role['cancellous_bone']
    depth = bone.shape[2]
    top = np.where(bone.any(axis=2), depth - 1 - np.argmax(bone[:, :, ::-1], axis=2), -1)[:, :, None]
    content = role['csf'] | np.any([role[name] for name in _BRAIN_ROLES], axis=0)
    spacing = np.linalg.norm(np.asarray(affine, float)[:3, :3], axis=0)
    inside = ndimage.distance_transform_edt(~content, sampling=spacing) <= INSIDE_SKULL_MM
    touching = (sinus & inside & (np.arange(depth)[None, None, :] < top)
                & ndimage.binary_dilation(bone, _TOUCH))
    taken = touching & ndimage.binary_dilation(sinus & ~touching, _TOUCH)
    if branches is not None:
        taken &= ~ndimage.binary_dilation(branches, _BLOCK)
    # Give cells back until what was joined face to face (open to flow) and edge to edge is joined again.
    main = _largest(sinus, _FACES)
    kept = 0
    while True:
        lumen = sinus & ~taken
        whole = _largest(main & lumen, _FACES)
        beside = join_faces & taken & main & ndimage.binary_dilation(main & lumen & ~whole, _FACES)
        back = beside & ndimage.binary_dilation(whole, _FACES)      # the cells that bridge, before any others
        if not back.any():
            back = beside
        if not back.any():
            back = taken & ndimage.binary_dilation(lumen & ~_largest(lumen, _BLOCK), _BLOCK)
        if not back.any():
            break
        taken &= ~back
        kept += int(back.sum())
    thin = touching & ~taken
    # Bone over a thin lumen: never the outermost bone cell, so the roof is not laid bare to the scalp.
    beyond = np.any([role[name] for name in ('skin', 'subcutaneous', 'areolar', 'pericranium', 'extracranial', 'air') if name in role], axis=0)
    from_bone = bone & ndimage.binary_dilation(thin, _TOUCH)
    bare = from_bone & ndimage.binary_dilation(beyond, _TOUCH)
    from_bone &= ~bare
    # Where the bone is too thin to give a cell, the lumen gives it after all, so long as it stays one lumen.
    below = np.arange(depth)[None, None, :] < top
    last = sinus & ~taken & inside & below & ndimage.binary_dilation(bone & ~from_bone, _TOUCH)
    last &= ndimage.binary_dilation(sinus & ~taken & ~last, _TOUCH)
    if branches is not None:
        last &= ~ndimage.binary_dilation(branches, _BLOCK)
    while last.any():
        lumen = sinus & ~taken & ~last
        back = last & ndimage.binary_dilation(lumen & ~_largest(lumen, _BLOCK), _BLOCK)
        if not back.any():
            break
        last &= ~back
    taken |= last
    roof = taken | from_bone
    role['vein'] = role['vein'] & ~taken
    for name in ('cortical_bone', 'cancellous_bone'):
        role[name] = role[name] & ~from_bone
    role['dura'] = role['dura'] | roof
    lumen = sinus & ~taken
    open_ = lumen & inside & below & ndimage.binary_dilation(bone & ~from_bone, _TOUCH)
    return roof, {
        'region': ROOF, 'provenance': 'assumed layer', 'thicknessCells': 1,
        'fromLumenCells': int(taken.sum()), 'ofTheseUnderThinBone': int(last.sum()), 'fromBoneCells': int(from_bone.sum()),
        'lumenCellsKeptOneDeep': int((thin & ~last).sum()), 'ofTheseKeptToStayJoined': kept,
        'fromLumenColumns': np.argwhere(taken.any(axis=2)).tolist(),
        'fromBoneColumns': np.argwhere(from_bone.any(axis=2)).tolist(),
        'lumenCellsBefore': int(sinus.sum()), 'lumenCellsAfter': int(lumen.sum()),
        'lumenPiecesAfter': int(ndimage.label(lumen, _BLOCK)[1]),
        'faceJoinedLumenBefore': int(main.sum()), 'faceJoinedLumenAfter': int(_largest(lumen, _FACES).sum()),
        'lumenCellsStillOnBone': int(open_.sum()), 'boneCellsLeftSoNoneIsBare': int(bare.sum()),
        'rule': 'the outermost lumen cell on the inner face of the bone; the innermost bone cells where the lumen is one '
                'cell deep', 'unknown': ['thickness of the sinus wall']}


def close_dura(role, affine, *, floor, declared=None):
    """Put assumed dura between bone and every vessel, tumour or brain cell inside the vault that still lies on it.

    ``assumed_dura`` lays dura in free and brain cells only, so a loose vessel or tumour label on the bone left a hole
    in it. The innermost bone cell becomes dura there, so the label keeps all its cells. Where that would lay the dura
    bare to the scalp a vessel cell gives way instead, if its vessel stays joined round it. ``declared`` is the mask of
    the estimated veins, whose cells never change. Below ``floor`` (a grid level) vessels do pass the skull: left alone.
    Edits ``role`` and returns the receipt."""
    absent = np.zeros(role['dura'].shape, bool)
    anywhere = lambda names: np.any([role.get(name, absent) for name in names], axis=0)
    declared = absent if declared is None else declared
    bone, brain, vessels = anywhere(('cortical_bone', 'cancellous_bone')), anywhere(BRAIN), anywhere(VESSELS)
    beyond = anywhere(('skin', 'subcutaneous', 'areolar', 'pericranium', 'extracranial', 'air'))
    depth = bone.shape[2]
    level = np.arange(depth)[None, None, :]
    top = np.where(bone.any(axis=2), depth - 1 - np.argmax(bone[:, :, ::-1], axis=2), -1)[:, :, None]
    spacing = np.linalg.norm(np.asarray(affine, float)[:3, :3], axis=0)
    inside = ndimage.distance_transform_edt(~(brain | role['csf']), sampling=spacing) <= INSIDE_SKULL_MM
    # Tumour and vessel layers are written after the dura and own the cells they share with it.
    owners = vessels | declared | anywhere(('tumour_rim', 'tumour_core'))
    content = (owners | brain & ~role['dura']) & inside & (level < top) & (level >= floor)
    on_bone = lambda bone: content & ndimage.binary_dilation(bone, _FACES)
    before = on_bone(bone)
    given = bone & ndimage.binary_dilation(before, _FACES)
    given &= ~ndimage.binary_dilation(beyond, _TOUCH)
    for name in ('cortical_bone', 'cancellous_bone'):
        role[name] = role[name] & ~given
    role['dura'] = role['dura'] | given
    bone, yielded = bone & ~given, []
    for cell in np.argwhere(on_bone(bone) & vessels & ~declared):
        box = tuple(slice(max(c - 1, 0), c + 2) for c in cell)
        around = (vessels | declared)[box].copy()
        around[tuple(c - s.start for c, s in zip(cell, box))] = False
        if ndimage.label(around, _BLOCK)[1] > 1:
            continue                                        # the vessel would come apart here
        vessels[tuple(cell)] = content[tuple(cell)] = False
        for name in VESSELS:
            if name in role:
                role[name] = role[name].copy()
                role[name][tuple(cell)] = False
        role['dura'][tuple(cell)] = True
        yielded.append(cell.tolist())
    after = on_bone(bone)
    return {'provenance': 'assumed layer', 'thicknessCells': 1,
            'rule': 'the innermost bone cell over a vessel, tumour or brain cell lying on bone becomes dura; where the bone is '
                    'too thin for that, a vessel cell that does not join its vessel',
            'cellsOnBoneBefore': int(before.sum()), 'fromBoneCells': int(given.sum()), 'fromVesselCells': len(yielded),
            'cellsOnBoneAfter': int(after.sum()), 'closedAt': np.argwhere(given).tolist() + yielded,
            'leftOnBone': np.argwhere(after).tolist(),
            'unknown': ['whether a vein really passes the dura at any of these places']}


def assumed_dura(role):
    """Every free or brain cell inside the skull that touches bone, one cell thick; edits ``role``."""
    from .surgical_host_rehearsal import _BRAIN_ROLES
    bone = role['cortical_bone'] | role['cancellous_bone']
    intracranial = role['csf'] | np.any([role[name] for name in _BRAIN_ROLES], axis=0)
    against_bone = ndimage.binary_dilation(bone, structure=ndimage.generate_binary_structure(3, 2))
    # CSF or brain estimated above the outermost bone of its column is not inside the skull.
    depth = bone.shape[2]
    top = np.where(bone.any(axis=2), depth - 1 - np.argmax(bone[:, :, ::-1], axis=2), -1)[:, :, None]
    role['dura'] = intracranial & against_bone & (np.arange(depth)[None, None, :] < top)
    for name in ('csf', *_BRAIN_ROLES):
        role[name] = role[name] & ~role['dura']


def join_flecks(labels, regions, roles, *, limit=FLECK_CELLS):
    """Give each stray piece of bone, scalp, dura or brain to the tissue round it; edits ``labels``.

    The engine bonds tissue of one group through cell faces, and ties dura to bone. A small piece with neither is a
    fleck of the segmentation that would come away at a touch with nothing cut. It takes the label most of its faces
    touch, vessels apart (a lumen does not grow), or becomes free space. Vessels are not changed: they do touch
    tissue, but the engine holds no bond between a vessel and what it lies on (``unheld_vessels``). ``roles`` gives
    every label's declared role; a role this module cannot place is refused.
    """
    from .surgical_source_surfaces import OUTSIDE_SKULL, PARENCHYMA
    kinds = {**dict.fromkeys(OUTSIDE_SKULL, 'scalp'), **dict.fromkeys((*PARENCHYMA, 'tract'), 'brain'), 'dura': 'dura',
             'cortical_bone': 'bone', 'cancellous_bone': 'bone'}
    names = {int(row['id']): row['name'] for row in regions}
    group = {int(row['id']): 'vessel' if row['material'] == 'vessel' else kinds.get(roles[int(row['id'])]) for row in regions}
    unknown = [names[i] for i, kind in group.items() if kind is None]
    if unknown:
        raise ValueError(f'SURFACE_FLECKS_UNKNOWN_ROLE: say which tissue {", ".join(unknown)} belongs to')
    of = lambda *kinds: np.isin(labels, [i for i, kind in group.items() if kind in kinds])
    joined, left = {}, {}
    for kind in ('bone', 'scalp', 'dura', 'brain'):
        pieces, count = ndimage.label(of(kind))
        sizes = np.bincount(pieces.ravel(), minlength=count + 1)
        sizes[0] = 0
        held = {int(sizes.argmax())}
        if kind == 'dura':
            held |= set(np.unique(pieces[ndimage.binary_dilation(of('bone'))]).tolist())
        for index, box in enumerate(ndimage.find_objects(pieces), 1):
            if index in held:
                continue
            box = tuple(slice(max(s.start - 1, 0), s.stop + 1) for s in box)
            piece, near = pieces[box] == index, labels[box]
            source = names[int(near[piece][0])]
            if sizes[index] > limit:
                left[source] = left.get(source, 0) + int(sizes[index])
                continue
            faces = np.zeros(max(names) + 1, int)
            for axis in range(3):
                for step in (-1, 1):
                    moved = np.zeros_like(piece)
                    to, from_ = [slice(None)] * 3, [slice(None)] * 3
                    to[axis], from_[axis] = (slice(1, None), slice(None, -1)) if step == 1 else (slice(None, -1), slice(1, None))
                    moved[tuple(to)] = piece[tuple(from_)]
                    faces += np.bincount(near[moved & ~piece], minlength=len(faces))
            faces[[0, *(i for i, other in group.items() if other in ('vessel', kind))]] = 0
            target = int(faces.argmax()) if faces.any() else 0
            near[piece] = target
            row = joined.setdefault(source, {'pieces': 0, 'cells': 0, 'to': {}})
            row['pieces'] += 1
            row['cells'] += int(sizes[index])
            to = names.get(target, 'free space')
            row['to'][to] = row['to'].get(to, 0) + int(sizes[index])
    return {'rule': f'a piece of at most {limit} cells that no face joins to its own tissue (or, for dura, to bone)',
            'joined': joined, 'largerPiecesLeftCells': left}


def unheld_vessels(labels, regions):
    """The assumed ties of the vessels: how many separate pieces lie face to face on which tissue."""
    vessel = np.isin(labels, [int(r['id']) for r in regions if r['material'] == 'vessel'])
    pieces, count = ndimage.label(vessel)
    touching = {}
    for row in regions:
        if row['material'] != 'vessel':
            touched = np.unique(pieces[ndimage.binary_dilation(labels == int(row['id']))])
            if (touched > 0).any():
                touching[row['name']] = int((touched > 0).sum())
    return {'provenance': 'assumed attachment', 'heldBy': 'no engine law yet: this declares what should hold them',
            'vesselLabels': sorted(int(r['id']) for r in regions if r['material'] == 'vessel'),
            'tiedLabels': sorted(int(r['id']) for r in regions if r['material'] != 'vessel'),
            'rule': 'a vessel is tied where it lies face to face on held tissue of a tied label, until that contact is cut or cleared',
            'stands for': 'pia and arachnoid on brain and tumour; the wall of a canal, dura or scalp elsewhere',
            'unknown': ['strength of the tie', 'stiffness of the tie'], 'pieces': int(count), 'piecesTouching': touching}


def correct(role, shape, affine, *, brain_surface=None, vein_estimate=None, revision=2):
    """Revision 2 or later of the roles of one working grid, before any opening is authored; returns its declaration.

    ``sinus_roof`` and, from revision 4, ``close_dura`` belong to it too, but run after the declared veins are placed under the dura.
    """
    record = {'surfaceRevision': int(revision), 'dura': 'assumed: one cell against the bone, whole head, with a roof over the '
                                            'venous sinus; ' + ('closed over loose vessel and tumour labels on bone' if revision >= 4
                                                                else 'none under loose vessel or tumour labels on bone'),
              'epiduralPlane': 'none: the dura lies against the bone until the operation frees it',
              'unknown': ['dural thickness', 'dural adherence to the inner table']}
    if vein_estimate is not None:
        record['releasedVesselCells'] = release_superseded_vessels(vein_estimate, role, shape, affine)
    if brain_surface is not None:
        effect, raised = raise_brain(brain_surface, role, shape, affine, step=STEP_CELLS if revision >= 4 else None)
        record['brainSurface'] = {**{key: value for key, value in brain_surface.items() if key != 'pointsRasMm'},
                                  'pointsRead': len(brain_surface['pointsRasMm']), 'effect': effect}
        if revision >= 3:
            record['brainSurface']['raisedColumns'] = {'columns': raised, 'each': 'i, j, top brain cell before, cells added'}
    assumed_dura(role)
    return record


def fill_cortex_under_pia(case_path, asset_path, output, landmarks_path):
    """A new intact case whose free cells under the registered pia are cortex (``surfaceEstimateV1.cortexUnderPia``).

    Surfaces must then be built again for it: the pia itself is extracted without these cells and does not move."""
    from dataclasses import replace
    from . import surgical_source_surfaces as sheets
    from .core import thaw_json
    from .imaging import load_case, read_case_artifacts, save_case
    from .surgical_engine import SurgicalEngine
    from .surgical_scene import from_case
    case = load_case(case_path)
    mapping = (read_case_artifacts(case_path).get('surgical_toolbox') or {}).get('mapping')
    original, marks = from_case(case, mapping), json.loads(Path(landmarks_path).read_text())
    if marks.get('caseHash') != case.semantic_hash or marks.get('sceneId') != original.identity:
        raise ValueError('The landmarks do not bind to this intact source.')
    context = sheets.operative_context(case)
    metadata = thaw_json(case.metadata)
    record = metadata['surgical_properties'].get(PROPERTY) or {}
    if sheets.surface_revision(context) < 4 or 'cortexUnderPia' in record:
        raise ValueError('SURFACE_REVISION_4_REQUIRED: this fills an unfilled start of surface revision 4 or later')
    arrays = sheets.read_asset(asset_path, case_hash=case.semantic_hash)['arrays']
    cells = sheets.cells_under_pia(context, arrays['surface.pial.positions'].astype(float),
                                    arrays['surface.pial.triangles'].astype(np.int64))
    name = next(name for name in context['names'] if context['roleOf'][name] == 'cortex')
    compartments = {key: np.array(value, bool) for key, value in case.compartments.items()}
    compartments[name].flat[cells] = True
    record['cortexUnderPia'] = {
        'provenance': 'model estimate: filled by the builder, not segmented and not read on the scan', 'label': name,
        'rule': 'free cells between the top brain cell of a column and the registered pia over it', 'count': int(len(cells)),
        'volumeMm3': round(float(len(cells) * abs(np.linalg.det(context['affine'][:3, :3]))), 1), 'cells': cells.tolist()}
    updated = replace(case, revision=case.revision + 1, metadata=metadata, compartments=compartments)
    scene = from_case(updated, mapping)
    output = Path(output)
    destination, rebound = output / 'host-rehearsal.ressectionlab', output / 'landmarks.json'
    if destination.exists() or rebound.exists():
        raise FileExistsError('choose an output directory without an existing case or landmarks')
    output.mkdir(parents=True, exist_ok=True)
    artifacts = None if mapping is None else {'surgical_toolbox': {
        'mapping': scene.regions, 'branches': {'main': SurgicalEngine(scene).snapshot()}, 'branchId': 'main', 'position': 0,
        'parents': {'main': None}, 'timeline': {'main': []}}}
    save_case(updated, destination, **({} if artifacts is None else {'artifacts': artifacts}))
    rebound.write_text(json.dumps({**marks, 'caseHash': updated.semantic_hash, 'sceneId': scene.identity}, indent=1))
    return {'case': str(destination), 'landmarks': str(rebound), 'caseHash': updated.semantic_hash,
            'sceneId': scene.identity, 'cells': int(len(cells))}


def main():
    import argparse
    parser = argparse.ArgumentParser(description=fill_cortex_under_pia.__doc__)
    parser.add_argument('case', type=Path, help='Operative case of surface revision 4 (host-rehearsal.ressectionlab)')
    parser.add_argument('surfaces', type=Path, help='The registered surfaces built for it (operative-source-surfaces.npz)')
    parser.add_argument('output', type=Path)
    parser.add_argument('--landmarks', type=Path, required=True, help='Landmarks bound to the case')
    args = parser.parse_args()
    print(json.dumps(fill_cortex_under_pia(args.case, args.surfaces, args.output, args.landmarks)))


if __name__ == '__main__':
    main()
