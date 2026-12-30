#!/usr/bin/env python3
"""Scores one recorded Sandbox session after it has ended, and compares two scored sessions.

  score_sandbox_session.py trace RECORDING TRACE --case CASE.json [--every 40] [--max-seconds 420]
  score_sandbox_session.py score RECORDING TRACE --case CASE.json --out SCORE.json [--route A] [--session live.json]
                                 [--t0-tick N] [--moment NAME=TICK|NAME=SECONDSs ...] [--series]
  score_sandbox_session.py material RECORDING TRACE --case CASE.json --out TABLE.json [--at TICK ...]
  score_sandbox_session.py compare A.json B.json --out TABLE.json [--repeat-a A2.json ...] [--repeat-b B2.json ...]
  score_sandbox_session.py stress-band RECORDING TRACE --case CASE.json --score SCORE.json --out OUT.json
  score_sandbox_session.py trace RECORDING TRACE --case CASE.json --stiffness 0.5
  score_sandbox_session.py stress-order --first TRACE:FROM:TO --second TRACE:FROM:TO --out OUT.json

Everything here reads engine state the person or driver at the controls never saw. It is evidence about a finished run
and must not be read by an operator, a policy or a driver.

``trace`` replays the native recording (``native_tick_trace.replay_once``; a heavy job) and keeps, for every tick, both
hands, what each touches and what left the grid; for every original sample of the case's targets, when and how it left;
and a saved state every ``--every`` ticks. It stops cleanly at ``--max-seconds`` and continues when run again. The last
part says whether the replay ended on the recording's own digest; a trace that did not is refused by ``score``.

``score`` restores saved states (stepping the recording's own commands to the exact tick) and measures them with geometry
of its own: the quarter-millimetre samples moved by the published displacement of the tissue or the pose of their body,
the folded flaps, the declared solids of the tools. No contact, clearance or view code of the engine or the app is used,
so a disagreement with them shows. Missing evidence is reported as null with the reason, never as zero.

Definitions (mm, RAS+). A sample is 1/64 mm3 of a 1 mm cell and keeps its identity (cell, place in the cell) for the whole
session. ``attached`` tissue belongs to no loose body and is joined through sample faces to the mass it was imaged in
(``Bonds``); ``loose`` is inside the head and not joined; ``in transit`` is in a tool's grip; ``delivered`` was carried
wholly outside the head, let go there and is still there; ``aspirated`` was removed by the ultrasonic aspirator's own law and
passed its suction (the model has no other passage of solid through the tube); ``unresolved`` is everything the record
does not settle, with the cause: cut away, cleared by the engine, not told apart, outside without an observed release.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import pickle
import sys
import time
import zlib
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'scripts')]

SUB = np.stack(np.meshgrid(*[np.arange(4)] * 3, indexing='ij'), -1).reshape(-1, 3)      # sample 16 a + 4 b + c
OFFSET = (SUB - 1.5) / 4.
HALF = .125
BITS = np.uint64(1) << np.arange(64, dtype=np.uint64)
STIFF = {'bone': (4, 5), 'dura': (6,), 'vein': (13,), 'artery': (14,), 'vessel': (15,)}
ANATOMY = tuple(range(7, 16))       # what lies under the dura: brain, tumour, vessels
LAWS = (None, 'fragmentation', 'sharpEdge', 'bluntSeparation', 'puncture', 'tear', 'extract', 'other')
CLASSES = ('attachedInside', 'looseInside', 'deliveredOutside', 'aspiratedOut', 'inTransit', 'unresolved')
REACH_MM, REACH_S = .25, .25
HOLD_N, STOP_S = .005, .5
TOUCH_MM = .1                        # a tool this near a sample's centre is on it
VIEW_H = .03125                     # the ray lattice; the protocol's 0.125 and 0.0625 mm lattices are subsets of it
SCENE_MM, WIDEST_MM = 400., 40.      # how far up and down a line of sight matter is looked for; how far aside a target is followed
BLADE = 'brain_retractor'


def unit(v):
    v = np.asarray(v, float)
    return v / np.linalg.norm(v)


def matrix(q):
    x, y, z, w = unit(q)
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def bits_of(masks):
    return (np.asarray(masks, np.uint64)[:, None] & BITS).astype(bool)


def sha(path):
    return 'sha256:' + hashlib.sha256(Path(path).read_bytes()).hexdigest()


def find_recording(path):
    path = Path(path)
    found = [path] if (path / 'recording.json').exists() else sorted(p.parent for p in path.glob('*/recording.json'))
    if len(found) != 1:
        raise SystemExit(f'{path} holds {len(found)} native recordings; name one')
    return found[0]


def write(path, value):
    def plain(x):
        if isinstance(x, np.ndarray):
            return x.tolist()
        if isinstance(x, np.generic):
            return x.item()
        raise TypeError(type(x))

    def clean(x):       # NaN is not JSON, and an unknown is null
        if isinstance(x, dict):
            return {str(k): clean(v) for k, v in x.items()}
        if isinstance(x, (list, tuple)):
            return [clean(v) for v in x]
        if isinstance(x, (float, np.floating)):
            return float(x) if math.isfinite(x) else None        # every digit: what is compared is what was measured
        return x
    Path(path).write_text(json.dumps(clean(json.loads(json.dumps(value, default=plain))), indent=1) + '\n')


# --- the scene and one posed state ------------------------------------------------------------------------------------
class Anatomy:
    """The declared start: labels, frame, tools; the same for every state of one recording."""

    def __init__(self, inputs, case):
        self.labels = np.asarray(inputs[0]).ravel()
        self.shape = np.asarray(inputs[0]).shape
        self.affine = np.asarray(inputs[1], float).reshape(4, 4)
        self.axes = self.affine[:3, :3]
        self.inverse = np.linalg.inv(self.affine)
        self.names = {int(r['id']): r.get('name') or f'label {r["id"]}' for r in inputs[2]}
        self.density = np.zeros(1 + max(self.names))
        for r in inputs[2]:
            self.density[int(r['id'])] = float(r.get('densityKgPerM3') or 0.)
        self.tools = {t['id']: t for t in inputs[3]}
        self.regions = [(r['name'], tuple(int(x) for x in r['labels'])) for r in (inputs[5] or {}).get('regions', ())] if len(inputs) > 5 else []
        self.strides = np.array([self.shape[1] * self.shape[2], self.shape[2], 1])
        self.cells = np.flatnonzero(self.labels)
        self.ijk = np.stack(np.unravel_index(self.cells, self.shape), 1)
        self.centres = self.ijk @ self.axes.T + self.affine[:3, 3]
        self.offsets = OFFSET @ self.axes.T
        self.slot = np.full(self.labels.size, -1, np.int64)
        self.slot[self.cells] = np.arange(len(self.cells))
        self.region = np.full(1 + max(self.names), -1)
        for k, (_, labels) in enumerate(self.regions):
            self.region[list(labels)] = k
        self.group = self.region[self.labels[self.cells]]      # what bonds to what: a soft region, else a tissue by itself
        self.group = np.where(self.group >= 0, self.group, -1 - self.labels[self.cells].astype(np.int64))
        self.targets = {name: Target(self, name, t) for name, t in case['targets'].items()}

    @property
    def followed(self):
        """The bond groups in which pieces that come apart are looked for: those of the targets, or of the soft regions."""
        return {int(self.group[self.slot[t.cells[0]]]) for t in self.targets.values()} or {int(g) for g in np.unique(self.group[self.group >= 0])}

    def rest(self, cells, subs):
        cells = np.asarray(cells, np.int64)
        return np.stack(np.unravel_index(cells, self.shape), 1) @ self.axes.T + self.affine[:3, 3] + self.offsets[subs]

    def outside(self, points):
        """1 above everything the image holds in the same column (in the air over the skin), 0 not, -1 past the grid's side or
        under it, where the image cannot tell. ``+k`` is the way out of every opening made here (the crown); joined air
        alone would not do, since unlabelled cells inside the skull are fluid."""
        if not hasattr(self, 'top'):
            solid = self.labels.reshape(self.shape) > 0
            self.top = np.where(solid.any(2), self.shape[2] - 1 - solid[:, :, ::-1].argmax(2), -1)
        ijk = np.rint(np.asarray(points, float) @ self.inverse[:3, :3].T + self.inverse[:3, 3]).astype(int)
        side = ((ijk[:, :2] < 0) | (ijk[:, :2] >= np.array(self.shape[:2]))).any(1) | (ijk[:, 2] < 0)
        inside = np.clip(ijk[:, :2], 0, np.array(self.shape[:2]) - 1)
        return np.where(side, -1, ijk[:, 2] > self.top[inside[:, 0], inside[:, 1]])


class Target:
    """One target's original samples, fixed before the run."""

    def __init__(self, anatomy, name, given):
        cells = np.array(sorted(int(c) for c in given['cells']), np.int64)
        masks = np.array([int(given['cells'][str(c)], 16) for c in cells], np.uint64)
        row, self.sub = np.nonzero(bits_of(masks))
        self.name, self.cells, self.masks, self.row, self.cell = name, cells, masks, row, cells[row]
        self.point = np.asarray(given['rasMm'], float)
        self.rest = anatomy.rest(self.cell, self.sub)
        self.key = self.cell * 64 + self.sub
        self.label = anatomy.labels[self.cell]
        self.digest = 'sha256:' + hashlib.sha256(json.dumps([self.key.tolist(), self.point.tolist()]).encode()).hexdigest()
        if given.get('samples') and int(given['samples']) != len(row):
            raise SystemExit(f'{name}: {len(row)} samples, the case says {given["samples"]}')
        if given.get('label') and set(np.unique(self.label).tolist()) != {int(given['label'])}:
            raise SystemExit(f'{name}: its samples are not all of label {given["label"]}')
        if given.get('identitySha256') and given['identitySha256'] != self.digest:
            raise SystemExit(f'{name}: its samples or its place are not the frozen ones')


class State:
    """One posed state of a restored world: every sample where it is, by its tissue's displacement or its body's pose.
    ``rest`` gives the head as it was imaged, whole and unmoved. ``owner``: every cell's body, where a journal knows it.
    ``last``: an earlier state of the same head; only what differs from it is placed again, to the same digit."""

    def __init__(self, world, anatomy, bodies, tick=0, rest=False, owner=None, last=None):
        self.world, self.a, self.bodies, self.tick = world, anatomy, bodies, int(tick)
        a, grid = anatomy, world.grid
        self.rest = rest
        self.mask = np.asarray((grid.rest_mask if rest else grid.mask)(a.cells), np.uint64)
        if owner is not None and not rest:
            self.owner = np.array(owner, np.int64)
        else:
            self.owner = np.zeros(len(a.cells), np.int64) if rest else np.fromiter((grid.owner(int(c)) for c in a.cells), np.int64, len(a.cells))
        self.slot = a.slot
        self.pose = {}
        owned = np.unique(self.owner[(self.owner != 0) & (self.mask != 0)]).tolist()
        for b in owned:
            if b in bodies:
                try:
                    s = world.rigid.state(int(b))
                    self.pose[int(b)] = (np.asarray(bodies[int(b)]['restCentre'], float), np.asarray(s['position'], float), matrix(s['quaternion']))
                except Exception:       # the body left the world with its cells
                    pass
        self.flaps = sorted(b for b in owned if b not in self.pose)
        self.fold = self.folded()
        self.field = {} if rest or world.soft is None else self.fields()
        if last is None or rest:
            self.centre = self.move(np.arange(len(a.cells)), a.centres)
        else:
            changed = self.differs(last)
            self.centre = last.centre.copy()
            self.centre[changed] = self.move(changed, a.centres[changed])
        self.instruments = []
        if rest:
            return
        hands = world.hands()
        for h in hands:
            if h['inserted'] and h['instrument'] in a.tools:
                self.instruments.append(Tool(a.tools[h['instrument']]['toolShape'], h['position'], h['quaternion'], h['jawOpeningMm'], h['slot'], h['instrument']))
        held = {int(h.get('placedId') or 0) for h in hands if h['inserted']}
        for p in (world.grasp.placed() if world.grasp is not None else ()):
            if p['attached'] and int(p['id']) not in held and p['instrument'] in a.tools:
                self.instruments.append(Tool(a.tools[p['instrument']]['toolShape'], p['position'], p['quaternion'], p['jawOpeningMm'], 'placed', p['instrument']))
        self.instruments += self.let_go()

    @property
    def unplaced(self):
        """Cells that still hold matter whose place is not known: a view past them is not either."""
        return int((~np.isfinite(self.centre[self.mask != 0]).all(1)).sum())

    def let_go(self):
        """The instruments a hand dropped: rigid bodies, posed at their centre of mass, which only the publication tells."""
        fallen = self.world.rigid.instruments() if hasattr(self.world.rigid, 'instruments') else {}
        if not fallen:
            return []
        import sys as modules
        told = modules.modules[type(self.world).__module__].Publication()
        self.world.publish(told, 0, True)
        rows = next(d for d in told.take() if d['name'] == 'releasedInstrumentsV1')
        out = []
        for body, (_, opening, *middle) in zip(np.asarray(rows['keys']).tolist(), np.asarray(rows['rows'], float).reshape(-1, 5)):
            pose, name = self.world.rigid.state(int(body)), fallen[int(body)]
            tip = np.asarray(pose['position'], float) - matrix(pose['quaternion']) @ np.asarray(middle)
            out.append(Tool(self.a.tools[name]['toolShape'], tip, pose['quaternion'], opening, 'dropped', name))
        return out

    def fields(self):
        """{(soft region, side of its elements, element): everything that decides how matter in that element is moved}. An
        element spans whole cells; matter of a region where it holds no piece has not moved."""
        out = {}
        for name in self.world.soft.regions:
            node, piece = self.world.soft.nodes(name), self.world.soft.pieces(name)
            corners = np.asarray(piece['nodes'], np.int64).reshape(-1, 8)
            if not len(corners):
                continue
            place = np.asarray(node['rest'], float).reshape(-1, 3)[corners] @ self.a.inverse[:3, :3].T + self.a.inverse[:3, 3] + .5
            low = place.min(1)
            side = int(round(float(place[0].max(0)[0] - low[0][0])))
            rows = np.concatenate([np.asarray(node['u'], float).reshape(-1, 3)[corners].reshape(-1, 24), np.asarray(piece['anchor'], float)[:, None],
                                   np.asarray(piece['samples'], float)[:, None]], 1)
            for e, row in zip(np.rint(low / side).astype(int).tolist(), rows):
                key = (name, side, *e)
                out[key] = out.get(key, b'') + row.tobytes()
        return out

    def differs(self, old):
        """The cells whose matter is not where or what it was in ``old``: cut, in another body, in an element that has moved, in a
        body that has moved."""
        a = self.a
        changed = (self.mask != old.mask) | (self.owner != old.owner)
        moved = [k for k in self.field.keys() | old.field.keys() if self.field.get(k) != old.field.get(k)]
        for side in {k[1] for k in moved}:
            corner = side * np.array([k[2:] for k in moved if k[1] == side])
            ijk = (corner[:, None] + np.stack(np.meshgrid(*[np.arange(side)] * 3, indexing='ij'), -1).reshape(-1, 3)).reshape(-1, 3)
            ijk = ijk[((ijk >= 0) & (ijk < np.array(a.shape))).all(1)]
            slots = a.slot[ijk @ a.strides]
            changed[slots[slots >= 0]] = True
        bodies = [b for b in self.pose.keys() | old.pose.keys()
                  if (b in self.pose) != (b in old.pose) or any(not np.array_equal(x, y) for x, y in zip(self.pose[b], old.pose[b]))]
        bodies += [b for b in self.flaps if self.fold is not old.fold]
        if bodies:
            changed |= np.isin(self.owner, bodies)
        return np.flatnonzero(changed)

    def beside(self, slots):
        """``slots`` and the cells that share a face with them."""
        a, out = self.a, [slots]
        for axis, side in FACES:
            inside = slots[(a.ijk[slots, axis] + side >= 0) & (a.ijk[slots, axis] + side < a.shape[axis])]
            out.append(a.slot[a.cells[inside] + side * a.strides[axis]])
        out = np.unique(np.concatenate(out))
        return out[out >= 0]

    def folded(self):
        """How far each cell of a folded flap lies from its place in the image (cells, 3), NaN where nobody says. The engine
        lays such a cell down whole, its samples keeping the grid's directions, and publishes where they are
        (``contact.moved_samples``): these places are the engine's own, not an independent reading."""
        a = self.a
        here = (self.mask != 0) & np.isin(self.owner, self.flaps)
        if not here.any() or self.world.contact is None:
            return np.full((len(a.cells), 3), np.nan) if here.any() else None

        def read(points, cells):
            cells, first = np.unique(np.asarray(cells, np.int64), return_index=True)
            slots = a.slot[cells]
            sub_ = bits_of(np.asarray(self.world.grid.mask(cells), np.uint64)).argmax(1)       # samples come in the order of their bits
            return slots, np.asarray(points, float).reshape(-1, 3)[first] - a.centres[slots] - a.offsets[sub_]
        kept = getattr(a, 'fold', None)
        fresh = kept is None or not np.isfinite(kept[here]).all()
        for b in () if fresh else self.flaps:       # the flaps lie where the start laid them, unless a cell of each says otherwise
            k = np.flatnonzero(here & (self.owner == b))[0]
            at = tuple((a.centres[k] + kept[k]).tolist())
            slots, shift = read(*self.world.contact.moved_samples(self.world.grid, at, at, .9))
            fresh |= not (slots == k).any() or np.abs(shift[slots == k] - kept[k]).max() > 1e-9
        if fresh:
            kept = np.full((len(a.cells), 3), np.nan)
            low, high = a.centres.min(0) - 200., a.centres.max(0) + 200.
            slots, shift = read(*self.world.contact.moved_samples(self.world.grid, tuple(low.tolist()), tuple(high.tolist()), float(np.linalg.norm(high - low))))
            kept[slots] = shift
            a.fold = kept
        return kept

    def move(self, slots, points):
        """``points`` at rest, each of the cell at ``slots``, where they are now. NaN where that is not known."""
        out = np.array(points, float)
        owner, region = self.owner[slots], self.a.region[self.a.labels[self.a.cells[slots]]]
        for k, (name, _) in enumerate(self.a.regions):
            here = (owner == 0) & (region == k)
            if here.any() and self.world.soft is not None and not self.rest:
                out[here] += np.asarray(self.world.soft.displacement_at(name, points[here]))
        for b, (centre, position, turn) in self.pose.items():
            here = owner == b
            if here.any():
                out[here] = (points[here] - centre) @ turn.T + position
        if self.flaps:
            here = np.isin(owner, self.flaps)
            out[here] = points[here] + self.fold[slots[here]]
        return out

    def frames(self, slots):
        """Which way the edges of the samples in ``slots`` lie: the grid's, or as their loose body has turned."""
        axes = np.linalg.qr(self.a.axes)[0]
        out = np.repeat(axes[None], len(slots), 0)
        for b, (_, _, turn) in self.pose.items():
            out[self.owner[slots] == b] = turn @ axes
        return out

    def samples(self, slots):
        """(slot, sub) of what is left in the cells at ``slots``."""
        row, sub = np.nonzero(bits_of(self.mask[slots]))
        return slots[row], sub

    def posed(self, slot, sub):
        return self.move(slot, self.a.centres[slot] + self.a.offsets[sub])

    def near(self, a, b, reach, labels=None, among=None):
        """Cells whose centre is within ``reach`` + a cell's half diagonal of the segment ``a`` to ``b``; of ``among`` only."""
        a, b = np.asarray(a, float), np.asarray(b, float)
        axis = b - a
        box = reach + 1.
        at = slice(None) if among is None else among
        with np.errstate(invalid='ignore'):
            some = np.flatnonzero((self.mask[at] != 0) & ((self.centre[at] >= np.minimum(a, b) - box) & (self.centre[at] <= np.maximum(a, b) + box)).all(1))
        some = some if among is None else among[some]
        t = np.clip((self.centre[some] - a) @ axis / max(axis @ axis, 1e-12), 0., 1.)
        some = some[np.linalg.norm(self.centre[some] - a - t[:, None] * axis, axis=1) <= reach + .87]
        return some if labels is None else some[np.isin(self.a.labels[self.a.cells[some]], labels)]

    def names(self, slots):
        """What the matter of each cell is: a tissue, loose with its body, or folded away with a flap."""
        kind = np.array([self.a.names.get(k, '') for k in range(1 + max(self.a.names))], object)[self.a.labels[self.a.cells[slots]]]
        owner = self.owner[slots]
        return np.where(owner == 0, kind, np.where(np.isin(owner, self.flaps), 'folded ', 'loose ') + kind)

    # what is where ------------------------------------------------------------------------------------------------
    def partition(self, ledger):
        if getattr(self, 'parted', None) is None or self.parted.ledger is not ledger:
            self.parted = Partition(self, ledger)
        return self.parted


def popcount(masks):
    return np.bitwise_count(np.asarray(masks, np.uint64)).astype(np.int64)


class Bonds:
    """Which samples of a soft region are no longer joined to the mass they were part of in the image.

    Joined means through sample faces inside one bond group and no loose body, as the engine's detachment law has it. A
    sample is attached while its piece keeps more than half of the piece of the image it belongs to (so a fleck that was
    imaged apart is attached to itself), holds over 2^20 samples or reaches the scene's edge. The matter outside a window
    round every changed cell is as imaged: its pieces are found once per window, so one state costs the window only."""

    def __init__(self, anatomy, rest, groups):
        self.a, self.rest, self.tables, self.window = anatomy, rest, {}, None
        self.mine = np.isin(anatomy.group, list(groups)) & (rest != 0)
        self.slots = np.flatnonzero(self.mine)
        self.base, self.table = self.nodes(rest[self.slots])
        self.count = int(self.base[-1])
        self.at = np.full(len(rest), -1, np.int64)
        self.at[self.slots] = np.arange(len(self.slots))
        self.edges = self.joints(self.slots, self.slots, self.at, self.base, self.table, self.base, self.table)
        self.edge_cells = np.searchsorted(self.base, self.edges, 'right') - 1
        self.size = self.sizes(self.base, self.table)
        self.piece = self.group(self.count, self.edges)
        self.piece_size = np.bincount(self.piece, self.size)
        self.border = ((anatomy.ijk == 0) | (anatomy.ijk == np.array(anatomy.shape) - 1)).any(1)

    def nodes(self, masks):
        """First node of every cell (one more at the end) and the node of every sample, as an index into a shared table."""
        from scipy.ndimage import label
        kinds, index = np.unique(masks, return_inverse=True)
        for m in kinds.tolist():
            if m not in self.tables:
                parts, n = label(bits_of([m]).reshape(4, 4, 4))
                self.tables[m] = parts.ravel().astype(np.int8) - 1, n
        table = np.array([self.tables[m][0] for m in kinds.tolist()], np.int8).reshape(-1, 64)
        n = np.array([self.tables[m][1] for m in kinds.tolist()], np.int64)
        return np.r_[0, np.cumsum(n[index])].astype(np.int64), (table, index)

    @staticmethod
    def sizes(base, table):
        rows, index = table
        each = np.array([np.bincount(r[r >= 0], minlength=64)[:64] for r in rows]).reshape(-1, 64)
        n = np.diff(base)
        cell = np.repeat(np.arange(len(n)), n)
        return each[index[cell], np.arange(len(cell)) - base[cell]].astype(np.int64)

    def joints(self, some, there, at, base, table, base2, table2):
        """Pairs of nodes that share a sample face: inside ``some`` cells, to cells that ``at`` places in the second table."""
        a, out = self.a, []
        for axis in range(3):
            hi, lo = np.flatnonzero(SUB[:, axis] == 3), np.flatnonzero(SUB[:, axis] == 0)
            for side in ((1,) if some is there else (1, -1)):
                inside = np.flatnonzero((a.ijk[some, axis] + side >= 0) & (a.ijk[some, axis] + side < a.shape[axis]))
                other = a.slot[a.cells[some[inside]] + side * a.strides[axis]]
                ok = other >= 0
                inside, other = inside[ok], other[ok]
                ok = (at[other] >= 0) & (a.group[other] == a.group[some[inside]])
                p, q = inside[ok], at[other[ok]]
                mine, its = (hi, lo) if side > 0 else (lo, hi)
                for begin in range(0, len(p), 200000):
                    i, j = p[begin:begin + 200000], q[begin:begin + 200000]
                    kinds = table[1][i].astype(np.int64) * len(table2[0]) + table2[1][j]     # few pairs of patterns, many cells
                    kinds, index = np.unique(kinds, return_inverse=True)
                    x, y = table[0][kinds // len(table2[0])][:, mine], table2[0][kinds % len(table2[0])][:, its]
                    pair = np.where((x >= 0) & (y >= 0), x.astype(np.int64) * 64 + y, -1)
                    pair.sort(1)
                    pair[:, 1:][pair[:, 1:] == pair[:, :-1]] = -1
                    each = pair[index] if len(kinds) else pair
                    row, k = np.nonzero(each >= 0)
                    out.append(np.stack([base[i[row]] + each[row, k] // 64, base2[j[row]] + each[row, k] % 64], 1))
        return np.concatenate(out) if out else np.zeros((0, 2), np.int64)

    @staticmethod
    def group(n, edges):
        from scipy.sparse import coo_matrix
        from scipy.sparse.csgraph import connected_components
        return connected_components(coo_matrix((np.ones(len(edges), np.int8), (edges[:, 0], edges[:, 1])), (n, n)), directed=False)[1]

    def loose(self, mask, owner):
        """(slots, bits not joined to the mass, piece number of every sample) for the cells that hold any."""
        changed = np.flatnonzero(self.mine & ((mask != self.rest) | (owner != 0)))
        none = np.zeros(0, np.int64), np.zeros(0, np.uint64), np.zeros((0, 64), np.int64)
        if not len(changed):
            return none
        ijk = self.a.ijk[changed]
        low, high = (ijk.min(0) - 1) // 8 * 8, (ijk.max(0) + 1) // 8 * 8 + 8
        if self.window is None or (low < self.window[0]).any() or (high > self.window[1]).any():
            if self.window is not None:
                low, high = np.minimum(low, self.window[0]), np.maximum(high, self.window[1])
            self.window = low, high
            inside = ((self.a.ijk >= low) & (self.a.ijk < high)).all(1)
            self.near = np.flatnonzero(inside & self.mine)
            self.far = np.where(inside, -1, self.at)
            keep = ~inside[self.slots][self.edge_cells].any(1)
            self.outer = self.group(self.count, self.edges[keep])
            cell = np.repeat(np.arange(len(self.slots)), np.diff(self.base))
            beyond = ~inside[self.slots[cell]]
            n = self.outer.max() + 1
            self.outer_size = np.bincount(self.outer[beyond], self.size[beyond], n)
            self.outer_border = np.bincount(self.outer[beyond], self.border[self.slots[cell[beyond]]], n) > 0
        n = len(self.outer_size)
        near = np.where(owner[self.near] == 0, mask[self.near], np.uint64(0))
        some = self.near[near != 0]
        base, table = self.nodes(near[near != 0])
        at = np.full(len(mask), -1, np.int64)
        at[some] = np.arange(len(some))
        inner = self.joints(some, some, at, base, table, base, table)
        cross = self.joints(some, None, self.far, base, table, self.base, self.table)
        piece = self.group(int(base[-1]) + n, np.concatenate([inner, np.stack([cross[:, 0], base[-1] + self.outer[cross[:, 1]]], 1)]))
        cell = np.repeat(np.arange(len(some)), np.diff(base))
        size = np.bincount(piece, np.r_[self.sizes(base, table), self.outer_size])
        border = np.bincount(piece, np.r_[self.border[some[cell]], self.outer_border]) > 0
        node = np.arange(len(cell)) - base[cell]
        first = (table[0][table[1][cell]] == node[:, None]).argmax(1)       # a sample of every node, and the imaged piece it was part of
        row, whole = self.at[some[cell]], np.zeros(len(size))
        whole[piece[:len(cell)]] = self.piece_size[self.piece[self.base[row] + self.table[0][self.table[1][row], first]]]
        off = (size > 0) & (whole > 0) & ~border & (size <= whole / 2) & (size <= 1 << 20)
        kept = table[0][table[1]].astype(np.int64)
        number = np.where(kept >= 0, piece[base[:-1, None] + kept], -1)
        gone = (number >= 0) & off[number]
        bits = (gone * BITS).sum(1, dtype=np.uint64)
        some, bits, number = some[bits != 0], bits[bits != 0], np.where(gone, number, -1)[bits != 0]
        return some, bits, number


class Partition:
    """The one answer to where every original sample is, for a target, a whole tissue, a view or a reach.

    What the grid still holds is attached, loose, in transit or delivered by the piece it belongs to, whole pieces only; what
    left the grid is where the ``Ledger`` puts its identity. A piece is in transit while a tool holds it or while it lies
    across the rim, part in the head and part out. It counts as delivered when every corner of it was outside the head
    while it was still held, it was let go there, and all of it is outside now. One that got outside in any other way, has
    no known pose or left the imaged field at its side is unresolved. ``pieces`` says of each what it is and why."""

    def __init__(self, state, ledger):
        self.s, self.ledger, self.a = state, ledger, state.a
        a = self.a
        self.held, self.pieces = {int(h['heldBody']): h for h in state.world.hands() if h.get('heldBody')}, []
        self.bodies = {int(b): self.piece(int(b)) for b in np.unique(state.owner[(state.owner > 0) & (state.mask != 0)])}
        if ledger.bonds is None:
            ledger.bonds = Bonds(a, np.asarray(state.world.grid.rest_mask(a.cells), np.uint64), a.followed)
        self.loose_at, self.loose_bits, number = ledger.bonds.loose(state.mask, state.owner)
        self.soft = np.full((len(self.loose_at), 64), -1, np.int64)      # the class of each loose sample no body owns
        self.free([np.nonzero(number == piece) for piece in np.unique(number[number >= 0])])
        self.row = np.full(len(a.cells), -1, np.int64)
        self.row[self.loose_at] = np.arange(len(self.loose_at))
        early = ledger.until(state.tick)
        self.keys, self.fates, self.causes = ledger.key[early], ledger.fate[early], ledger.cause[early]
        self.order = np.argsort(self.keys, kind='stable')

    def named(self, what, why, slots, subs, **more):
        """One piece as a row of ``pieces``; returns its class."""
        labels, n = np.unique(self.a.labels[self.a.cells[slots]], return_counts=True)
        self.pieces.append(dict(what=CLASSES[what], why=why, samples=int(len(subs)), byTissue={self.a.names[int(l)]: int(k) for l, k in zip(labels, n)}, **more))
        return what

    def rim(self, corners):
        """(class, why) of a piece no tool holds, by where its ``corners`` lie."""
        where = self.a.outside(corners)
        if (where < 0).any():
            return CLASSES.index('unresolved'), 'past the side of the image, or its place is not known'
        if (where == 1).all():
            return CLASSES.index('unresolved'), 'outside, but nobody saw it let go there'
        if (where == 1).any():
            return CLASSES.index('inTransit'), 'across the rim'
        return CLASSES.index('looseInside'), 'loose in the head'

    def piece(self, body):
        slots = np.flatnonzero((self.s.owner == body) & (self.s.mask != 0))
        row, sub_ = np.nonzero(bits_of(self.s.mask[slots]))
        if body in self.held:
            got = CLASSES.index('inTransit'), f"held by the {self.held[body]['slot']} hand"
        elif body not in self.s.pose:
            got = CLASSES.index('unresolved'), 'its place is not known'
        else:
            centre, position, turn = self.s.pose[body]
            got = self.rim((corners_at_rest(self.a, slots[row], sub_) - centre) @ turn.T + position)
            let_go = next((r for r in reversed(self.ledger.released.get(body, ())) if r[0] <= self.s.tick), None)
            if got[1].startswith('outside') and let_go and let_go[1]:
                got = CLASSES.index('deliveredOutside'), f'let go outside at tick {let_go[0]}'
        return self.named(*got, slots[row], sub_, body=body)

    def free(self, pieces):
        """Places the pieces that came apart and were made no body: in a tool's grip, across the rim, or loose. The engine says
        that a hand holds tissue, not which: it is the piece nearest its jaws, if neither another piece nor attached tissue
        lies as near to within 0.1 mm."""
        points = [self.s.posed(self.loose_at[row], sub_) for row, sub_ in pieces]
        grip = {}
        for h in self.s.world.hands() if pieces else ():
            tool = next((t for t in self.s.instruments if t.slot == h['slot']), None)
            if not h.get('heldMaterial') or h.get('heldBody') or h['instrument'] == BLADE or tool is None:
                continue
            gap = np.array([tool.gap(tool.local(p)).min() for p in points])
            slot, sub_ = self.s.samples(self.s.near(*tool.world(np.array([[0., 0., 0.], [0., 0., -6.]])), 2.))
            still = (self.s.owner[slot] == 0) & ~self.apart(slot, sub_)
            joined = tool.gap(tool.local(self.s.posed(slot[still], sub_[still]))).min() if still.any() else np.inf
            close = np.flatnonzero(gap <= min(.35, gap.min() + .1, joined + .1))
            for k in close:
                sure = len(close) == 1 and joined > gap[k] + .1
                grip[k] = (CLASSES.index('inTransit'), f"held by the {h['slot']} hand") if sure else (
                    CLASSES.index('unresolved'), f"in or beside the jaws of the {h['slot']} hand: which matter they hold is not known")
        for k, (row, sub_) in enumerate(pieces):
            self.soft[row, sub_] = self.named(*(grip.get(k) or self.rim(corners_of(self.a, points[k]))), self.loose_at[row], sub_, body=None)

    def apart(self, slot, sub_):
        """Which of the samples are in a piece that came apart and is no body."""
        row = np.full(len(self.a.cells), -1, np.int64)
        row[self.loose_at] = np.arange(len(self.loose_at))
        there = row[slot]
        return (there >= 0) & ((self.loose_bits[there] & BITS[sub_]) != 0) if len(self.loose_at) else np.zeros(len(slot), bool)

    def of(self, keys):
        """One class per sample and whether the grid still holds it."""
        s = self.s
        slot, sub_ = self.a.slot[keys // 64], keys % 64
        present = (s.mask[slot] & BITS[sub_]) != 0
        code = np.full(len(keys), CLASSES.index('unresolved'))
        owner = s.owner[slot]
        code[present & (owner == 0)] = 0
        row = self.row[slot]
        apart = present & (owner == 0) & (row >= 0)
        apart[apart] = self.soft[row[apart], sub_[apart]] >= 0
        code[apart] = self.soft[row[apart], sub_[apart]]
        for b, what in self.bodies.items():
            code[present & (owner == b)] = what
        if len(self.keys):
            at = np.clip(np.searchsorted(self.keys, keys, sorter=self.order), 0, len(self.keys) - 1)
            hit = self.order[at]
            gone = ~present & (self.keys[hit] == keys)
            code[gone] = self.fates[hit[gone]]
        return code, present

    def label(self, label):
        """Samples of a whole tissue in each class."""
        mine = self.a.labels[self.a.cells] == label
        n = popcount(self.s.mask)
        out = np.zeros(len(CLASSES), np.int64)
        out[0] = n[mine & (self.s.owner == 0)].sum()
        for b, what in self.bodies.items():
            out[what] += n[mine & (self.s.owner == b)].sum()
        soft = self.soft[mine[self.loose_at]]
        out += np.bincount(soft[soft >= 0], minlength=len(CLASSES))
        out[0] -= (soft >= 0).sum()
        _, once = np.unique(self.keys, return_index=True)
        once = once[(self.s.mask[self.a.slot[self.keys[once] // 64]] & BITS[self.keys[once] % 64]) == 0]
        out += np.bincount(self.fates[once][self.a.labels[self.keys[once] // 64] == label], minlength=len(CLASSES))
        slots = np.flatnonzero(mine)
        rest = np.asarray(self.s.world.grid.rest_mask(self.a.cells[slots]), np.uint64)
        out[CLASSES.index('unresolved')] += self.before(mine).sum() + self.recount(slots, rest)['goneButNotBooked']
        return out

    def before(self, mine):
        """Samples of the image, cell by cell, that were gone when the recording began."""
        if self.ledger.start is None:
            return np.zeros(1, np.int64)
        return popcount(np.asarray(self.s.world.grid.rest_mask(self.a.cells[mine]), np.uint64) & ~self.ledger.start[mine])

    def recount(self, slots, wanted):
        """Whether the bits ``wanted`` of the cells ``slots`` are each in the grid now or in the ledger, once: identities against
        identities, not totals. Returns what is wrong, by count."""
        lost = wanted & ~self.s.mask[slots]
        if self.ledger.start is not None:
            lost &= self.ledger.start[slots]
        booked = np.zeros(len(self.a.cells), np.uint64)
        slot, bit = self.a.slot[self.keys // 64], BITS[self.keys % 64]
        np.bitwise_or.at(booked, slot, bit)
        chosen = np.zeros(len(self.a.cells), np.uint64)
        chosen[slots] = wanted
        twice = len(self.keys) - len(np.unique(self.keys))
        return dict(bookedTwice=int(twice), goneButNotBooked=int(popcount(lost & ~booked[slots]).sum()),
                    bookedButStillThere=int(popcount(booked & chosen & self.s.mask).sum()))


# --- a tool's declared solid, by distance (no engine contact code) -------------------------------------------------------
class Tool:
    def __init__(self, shape, position, quaternion, opening=0., slot='', name=''):
        self.position, self.turn, self.slot, self.name = np.asarray(position, float), matrix(quaternion), slot, name
        tube = shape.get('flatTube') or shape.get('suctionMouth')
        self.parts, self.names, mouth = [], [], 0.
        for p in shape['parts']:
            a, b = (np.asarray(p[k + '0'], float) + opening * np.asarray(p[k + '1'], float) for k in 'ab')
            if p.get('role') == 'working' and tube:      # the tube is the working end; the declaration's capsule only stands in for it
                mouth = min(mouth, a[2], b[2])
                continue
            self.parts.append((a, b, float(p['radius'])))
            self.names.append('tip' if p.get('role') == 'working' else 'shaft' if p.get('form', 'shaft') in ('shaft', 'proximal-shank', 'insulated-arm') else 'handle')
        self.mouth = mouth
        self.tube = (float(tube['start'][2]), float(tube['end'][2]), float(tube['outerRadius'])) if tube else None
        self.bore = float(tube['innerRadius']) if tube else None
        self.back = min(min(a[2], b[2]) for a, b, _ in self.parts)

    def local(self, points):
        return (np.asarray(points, float) - self.position) @ self.turn

    def world(self, local):
        return np.asarray(local, float) @ self.turn.T + self.position

    def gaps(self, local):
        """From each point to every declared part, and to the tube last: (points, parts)."""
        out = np.empty((len(local), len(self.parts) + bool(self.tube)))
        for k, (a, b, radius) in enumerate(self.parts):
            ab = b - a
            t = np.clip((local - a) @ ab / max(ab @ ab, 1e-12), 0., 1.)
            out[:, k] = np.linalg.norm(local - a - t[:, None] * ab, axis=1) - radius
        if self.tube:
            low, high, radius = self.tube
            along = np.maximum(low - local[:, 2], local[:, 2] - high)
            across = np.hypot(local[:, 0], local[:, 1]) - radius
            out[:, -1] = np.where((along <= 0) & (across <= 0), np.maximum(along, across), np.hypot(along.clip(0), across.clip(0)))
        return out

    def gap(self, local):
        return self.gaps(local).min(1)

    def part(self, local):
        """The declared part each point is nearest to: the working end, the shaft or the handle."""
        k = self.gaps(local).argmin(1)
        names = np.array([*self.names, 'tip'], object)[k]
        return np.where((k == len(self.parts)) & (local[:, 2] < self.mouth), 'shaft', names) if self.tube else names

    def nearest(self, local):
        """The point of every declared part nearest to each point: (points, parts, 3)."""
        out = []
        for a, b, radius in self.parts:
            ab = b - a
            t = np.clip((local - a) @ ab / max(ab @ ab, 1e-12), 0., 1.)
            on = a + t[:, None] * ab
            d = local - on
            n = np.linalg.norm(d, axis=1, keepdims=True)
            out.append(np.where(n > radius, on + d * radius / np.maximum(n, 1e-12), local))
        if self.tube:
            low, high, radius = self.tube
            r = np.hypot(local[:, 0], local[:, 1])[:, None]
            out.append(np.concatenate([local[:, :2] * np.minimum(1., radius / np.maximum(r, 1e-12)), np.clip(local[:, 2:], low, high)], 1))
        return np.stack(out, 1)

    def rays(self, origins, direction):
        """How many lengths of ``direction`` to the solid's first face along each ray; the open bore counts as closed."""
        o, d = self.local(origins), np.asarray(direction, float) @ self.turn
        d = np.broadcast_to(d, o.shape)
        out = np.full(len(o), np.inf)
        for a, b, radius in self.parts:
            ab = b - a
            length = np.linalg.norm(ab)
            if length > 1e-9:
                out = np.minimum(out, ray_cylinder(o - a, d, ab / length, length, radius))
            for end in (a, b):
                c = o - end
                n, p, q = (d * d).sum(1), (c * d).sum(1), (c * c).sum(1) - radius * radius
                h = p * p - n * q
                t = (-p - np.sqrt(np.maximum(h, 0.))) / n
                out = np.where((h >= 0) & (t >= 0) & (t < out), t, out)
        if self.tube:
            low, high, radius = self.tube
            out = np.minimum(out, ray_cylinder(o - np.array([0., 0., low]), d, np.array([0., 0., 1.]), high - low, radius))
        return out


def ray_cylinder(o, d, axis, length, radius):
    """First hit of each ray with a closed flat-ended cylinder from the origin along ``axis``."""
    oz, dz = o @ axis, d @ axis
    op, dp = o - oz[:, None] * axis, d - dz[:, None] * axis
    a, b, c = (dp * dp).sum(1), (op * dp).sum(1), (op * op).sum(1) - radius * radius
    with np.errstate(divide='ignore', invalid='ignore'):
        t = (-b - np.sqrt(b * b - a * c)) / a
        z = oz + t * dz
        out = np.where((t >= 0) & (z >= 0) & (z <= length), t, np.inf)
        for plane in (0., length):
            t = (plane - oz) / dz
            r = op + t[:, None] * dp
            out = np.where((t >= 0) & ((r * r).sum(1) <= radius * radius) & (t < out), t, out)
    return out


CORNERS = np.concatenate([np.zeros((1, 3)), np.stack(np.meshgrid(*[[-HALF, HALF]] * 3, indexing='ij'), -1).reshape(-1, 3)])


def cube_gaps(tool, points, frames):
    """From a posed tool to each sample's own cube, whose edges lie along ``frames`` (3, 3) or one frame a sample: the gap and
    the part of the tool. Where they are apart it is the distance between two convex solids, found by going back and forth
    between their nearest points; where they overlap it is the deepest of the cube's centre and corners, negative."""
    if not len(points):
        return np.zeros(0), np.zeros(0, object)
    frames = np.broadcast_to(frames, (len(points), 3, 3))
    corners = tool.local((points[:, None] + np.einsum('nij,cj->nci', frames, CORNERS)).reshape(-1, 3))
    depth = tool.gap(corners).reshape(len(points), -1)
    out, part = depth.min(1), tool.part(corners[np.arange(len(points)) * len(CORNERS) + depth.argmin(1)])
    apart = np.flatnonzero((out > 0) & (out < 2.))
    if len(apart):
        centre, turn = tool.local(points[apart]), np.einsum('ji,njk->nik', tool.turn, frames[apart])
        n = len(tool.parts) + bool(tool.tube)
        c, f = np.repeat(centre, n, 0), np.repeat(turn, n, 0)
        k = np.tile(np.arange(n), len(apart))
        x, row = c.copy(), np.arange(len(c))
        for _ in range(60):
            on = tool.nearest(x)[row, k]
            x = c + np.einsum('nij,nj->ni', f, np.clip(np.einsum('nji,nj->ni', f, on - c), -HALF, HALF))
        d = np.linalg.norm(x - tool.nearest(x)[row, k], axis=1).reshape(-1, n)
        better = d.min(1) < out[apart]
        out[apart] = np.minimum(out[apart], d.min(1))
        part = part.copy()
        part[apart[better]] = tool.part(x.reshape(len(apart), n, 3)[np.arange(len(apart)), d.argmin(1)])[better]
    return out, part


def solid_contacts(state, tool, reach=1.5, without=None):
    """The nearest matter of each kind to each part of a posed tool: {(what, part): (gap, point, centre gap, its point)} in mm.

    ``gap`` is from the declared solid to the quarter-mm cubes of matter (negative inside) with the sample it was found at,
    ``centre gap`` to the cubes' centres alone, with its own. The engine's contact holds tools off sample centres, so a tool
    resting on something overlaps the cubes by up to 0.22 mm there: the two together bound the answer at this grid. A cube
    of moving tissue keeps the grid's directions here (it may be sheared by a few hundredths of a mm)."""
    a = state.a
    ends = tool.world(np.array([[0., 0., 0.], [0., 0., tool.back]]))
    found = {}

    def take(names, points, gaps, parts, middles):
        for key in sorted(set(zip(names.tolist(), parts.tolist()))):
            here = np.flatnonzero((names == key[0]) & (parts == key[1]))
            i, j = here[np.argmin(gaps[here])], here[np.argmin(middles[here])]
            if gaps[i] <= reach and gaps[i] < found.get(key, (np.inf,))[0]:
                found[key] = (float(gaps[i]), points[i].tolist(), float(middles[j]), points[j].tolist())

    slots = state.near(*ends, reach + max(r for _, _, r in tool.parts))
    if len(slots):
        slot, sub = state.samples(slots)
        points = state.posed(slot, sub)
        g = tool.gap(tool.local(points))
        close = g <= reach + .25
        slot, points, names = slot[close], points[close], state.names(slot[close])
        if without is not None:         # a tissue left out by its label
            keep = a.labels[a.cells[slot]] != without
            slot, points, names = slot[keep], points[keep], names[keep]
        if len(slot):
            best, parts = cube_gaps(tool, points, state.frames(slot))
            take(names.astype(str), points, best, parts, tool.gap(tool.local(points)))
    for other in state.instruments:
        if other.slot == tool.slot and other.name == tool.name:
            continue
        gap, point, mine, theirs = tool_gap(tool, other)
        for k in range(len(gap)):
            key = (f'{other.name} {theirs[k]}', str(mine[k]))
            if gap[k] <= reach and gap[k] < found.get(key, (np.inf,))[0]:
                found[key] = (float(gap[k]), point[k].tolist(), float(gap[k]), point[k].tolist())
    return found


def tool_gap(one, two):
    """Distances from points every 0.25 mm along the axes of ``one``'s parts to the solid of ``two``, less the radius."""
    points, radius = [], []
    for a, b, r in one.parts:
        n = max(2, int(np.linalg.norm(b - a) / .25) + 1)
        points.append(a + np.linspace(0, 1, n)[:, None] * (b - a))
        radius.append(np.full(n, r))
    if one.tube:
        z = np.arange(one.tube[0], one.tube[1] - one.tube[2], .25)
        points.append(np.stack([0 * z, 0 * z, z], 1))
        radius.append(np.full(len(z), one.tube[2]))
    points, radius = np.concatenate(points), np.concatenate(radius)
    world = one.world(points)
    there = two.local(world)
    return two.gap(there) - radius, world, one.part(points), two.part(there)


# --- the first thing each ray meets ---------------------------------------------------------------------------------------
class View:
    """Parallel rays (``scale`` None) or a camera's (``scale`` pixels at unit depth), on a square lattice of ``n`` steps
    each way from the middle, ``step`` apart (mm, or pixels for a camera)."""

    def __init__(self, middle, forward, up, half, step, scale=None, principal=None, name=''):
        self.f = unit(forward)
        self.r = unit(np.cross(self.f, up))
        self.u = np.cross(self.r, self.f)
        self.c, self.step, self.scale, self.name = np.asarray(middle, float), float(step), scale, name
        self.principal = principal or (0., 0.)      # a camera's middle pixel relative to its own axis
        self.n = int(math.ceil(half / step))
        self.side = 2 * self.n + 1

    def project(self, points):
        d = points - self.c
        x, y, z = d @ self.r, d @ self.u, d @ self.f
        if self.scale:
            with np.errstate(divide='ignore', invalid='ignore'):
                x, y = x / z * self.scale - self.principal[0], y / z * self.scale - self.principal[1]
        return x / self.step + self.n, y / self.step + self.n, z

    def lattice(self):
        s = (np.arange(self.side) - self.n) * self.step
        y, x = np.meshgrid(s, s, indexing='ij')
        if self.scale:
            d = ((x.ravel() + self.principal[0]) / self.scale)[:, None] * self.r + ((y.ravel() + self.principal[1]) / self.scale)[:, None] * self.u + self.f
            return np.broadcast_to(self.c, d.shape), d       # depth along f equals the ray parameter
        return self.c + x.ravel()[:, None] * self.r + y.ravel()[:, None] * self.u - SCENE_MM * self.f, self.f


FACES = [(axis, side) for axis in range(3) for side in (-1, 1)]


PAD_MM, TIE_MM = .005, 1e-6


def boxes(view, corners):
    """The quads ``corners`` in the lattice of ``view`` with their pad, and the box of lattice points each may meet, empty
    (last before first) for one that meets none."""
    x, y, z = (v.reshape(-1, 4) for v in view.project(corners.reshape(-1, 3)))
    with np.errstate(invalid='ignore', divide='ignore'):
        ok = np.isfinite(x).all(1) & np.isfinite(y).all(1) & (z.min(1) > (0. if view.scale else -np.inf))
        pad = np.nan_to_num(PAD_MM / view.step * (view.scale / z.min(1) if view.scale else np.ones(len(z))), posinf=0.)
        low = [np.ceil(v.min(1) - pad) for v in (x, y)]
        high = [np.floor(v.max(1) + pad) for v in (x, y)]
    ok &= (high[0] >= 0) & (high[1] >= 0) & (low[0] < view.side) & (low[1] < view.side)
    box = [np.where(ok, np.nan_to_num(v, posinf=0., neginf=0.), other).astype(np.int64) for v, other in ((low[0], 0), (high[0], -1), (low[1], 0), (high[1], -1))]
    return (x, y, z, pad), box


def raster(view, corners, keys=None):
    """(depth, face, ties) at each lattice point over the quads ``corners`` (n, 4, 3): the first quad each ray meets, -1 where
    there is none.

    A quad reaches ``PAD_MM`` past its edges, so that neighbours whose corners differ by rounding leave no crack. A ray that
    meets quads at one depth takes the one it truly passes through, then the lowest of ``keys``. Every ray whose answer
    hangs on that, or on the pad, is listed in ``ties`` with all it might meet: (ray, quad or -1 for nothing, depth)."""
    keys = np.zeros(len(corners), np.int64) if keys is None else np.asarray(keys, np.int64)
    (x, y, z, pad), (lo_x, hi_x, lo_y, hi_y) = boxes(view, corners)
    depth = np.full(view.side ** 2, np.inf)
    face = np.full(view.side ** 2, -1, np.int64)
    none = np.zeros(0, np.int64), np.zeros(0, np.int64), np.zeros(0)
    ids = np.flatnonzero((hi_x >= lo_x) & (hi_y >= lo_y))
    if not len(ids):
        return depth, face, none
    lo_x, lo_y = lo_x[ids], lo_y[ids]
    wide, high = hi_x[ids] - lo_x + 1, hi_y[ids] - lo_y + 1
    x, y, z, pad = x[ids], y[ids], z[ids], pad[ids]
    pixels, depths, owners, sure = [], [], [], []
    size = np.maximum(wide, high)
    for k in np.unique(np.minimum(size, 64)):
        sel = np.flatnonzero(np.minimum(size, 64) == k)
        w, h = int(wide[sel].max()), int(high[sel].max())
        for j in range(h):
            for i in range(w):
                px, py = lo_x[sel] + i, lo_y[sel] + j
                keep = (i < wide[sel]) & (j < high[sel]) & (px >= 0) & (py >= 0) & (px < view.side) & (py < view.side)
                s, px, py = sel[keep], px[keep], py[keep]
                hit, within = np.full(len(s), np.inf), np.zeros(len(s), bool)
                for t in ((0, 1, 2), (0, 2, 3)):
                    (x0, x1, x2), (y0, y1, y2), (z0, z1, z2) = (v[s][:, t].T for v in (x, y, z))
                    area = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
                    with np.errstate(divide='ignore', invalid='ignore'):
                        # how far inside each edge the ray passes, in the lattice's unit
                        b = ((px - x0) * (y2 - y0) - (x2 - x0) * (py - y0)) / area
                        c = ((x1 - x0) * (py - y0) - (px - x0) * (y1 - y0)) / area
                        side = np.abs(area)
                        inside = np.minimum(np.minimum(b * side / np.hypot(x2 - x0, y2 - y0), c * side / np.hypot(x1 - x0, y1 - y0)),
                                            (1 - b - c) * side / np.hypot(x2 - x1, y2 - y1))
                        zz = np.clip(z0 + b * (z1 - z0) + c * (z2 - z0), np.minimum(np.minimum(z0, z1), z2), np.maximum(np.maximum(z0, z1), z2))
                        good = (side > 1e-9) & (inside >= -pad[s])
                    # the shared diagonal is no edge of the quad: either half answers for a ray on it
                    within |= good & (inside >= -1e-9)
                    hit = np.where(good & (zz < hit), zz, hit)
                got = np.isfinite(hit)
                pixels.append(py[got] * view.side + px[got]); depths.append(hit[got]); owners.append(ids[s[got]]); sure.append(within[got])
    pixels, depths, owners, sure = (np.concatenate(v) for v in (pixels, depths, owners, sure))
    if not len(pixels):
        return depth, face, none
    through = np.full(view.side ** 2, np.inf)       # the first quad each ray truly passes through
    np.minimum.at(through, pixels[sure], depths[sure])
    np.minimum.at(depth, pixels, depths)
    first, solid = depths <= depth[pixels] + TIE_MM, sure & (depths <= through[pixels] + TIE_MM)
    order = np.flatnonzero(first | solid)
    order = order[np.lexsort((owners[order], keys[owners[order]], ~sure[order], ~first[order], pixels[order]))]
    ray, at = np.unique(pixels[order], return_index=True)
    chosen = order[at]
    face[ray], depth[ray] = owners[chosen], depths[chosen]
    # what else each ray might meet: whatever it truly passes at the first such depth, and what the pad alone put before it
    likely = solid[order] | ~sure[chosen][np.searchsorted(ray, pixels[order])]
    order = order[likely]
    open_ = ray[~sure[chosen] & ~np.isfinite(through[ray])]
    ties = np.r_[pixels[order], open_], np.r_[owners[order], np.full(len(open_), -1)], np.r_[depths[order], np.full(len(open_), np.inf)]
    many = np.bincount(np.searchsorted(ray, ties[0]), minlength=len(ray))[np.searchsorted(ray, ties[0])] > 1
    return depth, face, tuple(v[many] for v in ties)


def surface(state, slots):
    """The faces that bound matter in the cells at ``slots``: corners where they are now, slot, sub, cut face or not.

    A face is drawn where the sample beside it is gone, was never there, moves with another body or layer, or has moved by
    more otherwise than the pads of two faces cover (``raster``): no ray slips between two samples into the solid.
    ``cut`` faces look onto a sample that was there at the start."""
    a = state.a
    slot, sub = state.samples(slots)
    if not len(slot):
        return np.zeros((0, 4, 3)), slot, sub, np.zeros(0, bool)
    group = np.where(state.owner > 0, state.owner, -1 - a.region[a.labels[a.cells]])
    if not hasattr(state, 'rest_mask'):
        state.rest_mask = np.asarray(state.world.grid.rest_mask(a.cells), np.uint64)
    shift = state.posed(slot, sub) - (a.centres[slot] + a.offsets[sub])
    corners, slots_out, subs_out, cuts = [], [], [], []
    weight = np.array([16, 4, 1])
    for axis, side in FACES:
        at_edge = SUB[sub, axis] == (0 if side < 0 else 3)
        next_sub = np.where(at_edge, sub - 3 * side * weight[axis], sub + side * weight[axis])
        next_cell = a.cells[slot] + np.where(at_edge, side * a.strides[axis], 0)
        in_grid = ~at_edge | ((a.ijk[slot, axis] + side >= 0) & (a.ijk[slot, axis] + side < a.shape[axis]))
        there = np.where(in_grid, state.slot[np.where(in_grid, next_cell, 0)], -1)
        full = (there >= 0) & ((state.mask[there] & BITS[next_sub]) != 0)
        same = full & (group[there] == group[slot])
        open_ = ~same
        moved = np.flatnonzero(same & (np.abs(shift).max(1) > PAD_MM))
        if len(moved):
            other = state.posed(there[moved], next_sub[moved]) - (a.centres[there[moved]] + a.offsets[next_sub[moved]])
            open_[moved[np.linalg.norm(other - shift[moved], axis=1) > 2 * PAD_MM]] = True
        i = np.flatnonzero(open_)
        square = np.zeros((4, 3))
        others = [k for k in range(3) if k != axis]
        square[:, axis] = side * HALF
        square[:, others[0]], square[:, others[1]] = (-HALF, HALF, HALF, -HALF), (-HALF, -HALF, HALF, HALF)
        rest = a.centres[slot[i]] + a.offsets[sub[i]]
        out = np.zeros((len(i), 4, 3))
        for k in range(4):
            c = square[k] @ a.axes.T
            pulled = rest + .9 * c        # the displacement is read inside the sample's own piece of tissue
            out[:, k] = state.move(slot[i], pulled) + .1 * turned(state, slot[i], c)
        corners.append(out); slots_out.append(slot[i]); subs_out.append(sub[i])
        cuts.append((there[i] >= 0) & ~full[i] & ((state.rest_mask[there[i]] & BITS[next_sub[i]]) != 0))
    return np.concatenate(corners), np.concatenate(slots_out), np.concatenate(subs_out), np.concatenate(cuts)


def turned(state, slot, vector):
    out = np.broadcast_to(vector, (len(slot), 3)).copy()
    for b, (_, _, turn) in state.pose.items():
        here = state.owner[slot] == b
        out[here] = out[here] @ turn.T
    return out


class Canvas:
    """What the rays of a view meet first, instruments aside, kept from state to state: only the faces of cells that changed and
    of their neighbours are made again, and only the rays such a face covers or covered are followed again. The answer is
    the one a fresh view gives."""

    def __init__(self, view, reach, depth, labels=None, flaps=True):
        self.view, self.reach, self.labels, self.flaps, self.drawn = view, reach, labels, flaps, None
        self.line = view.c if view.scale else view.c - SCENE_MM * view.f, view.c + depth * view.f

    def faces(self, state, among=None):
        """(corners, slot, sample, label, what, cut) of the faces near the view."""
        slots = state.near(*self.line, self.reach, self.labels, among)
        if not self.flaps:
            slots = slots[~np.isin(state.owner[slots], state.flaps)]
        corners, slot, sub, cut = surface(state, slots)
        label = state.a.labels[state.a.cells[slot]].astype(int)
        label[np.isin(state.owner[slot], state.flaps)] = -2
        return [corners, slot, state.a.cells[slot] * 64 + sub, label, state.names(slot), cut]

    def follow(self, some):
        """(depth, sample, label, what, cut) of the first of the faces ``some`` each ray meets, and the rays' ties."""
        corners, _, key, label, what, cut = (v[some] for v in self.kept)
        depth, face, (ray, quad, deep) = raster(self.view, corners, key)
        # one row more, for the rays that meet nothing
        key, label, what, cut = np.r_[key, -1], np.r_[label, 0], np.r_[what, np.array(['nothing'], object)], np.r_[cut, False]
        return [depth, key[face], label[face], what[face], cut[face]], [ray, key[quad], label[quad], deep]

    def look(self, state):
        if self.drawn is None:
            self.kept = self.faces(state)
            self.first, self.ties = self.follow(slice(None))
        elif self.drawn is not state:
            touched = state.beside(state.differs(self.drawn))
            stale = np.isin(self.kept[1], touched)
            fresh = self.faces(state, touched)
            side = self.view.side
            edge = np.zeros((side + 1, side + 1), np.int64)
            for corners in (self.kept[0][stale], fresh[0]):       # the rays under either
                x0, x1, y0, y1 = boxes(self.view, corners)[1]
                k = (x1 >= x0) & (y1 >= y0)
                x0, y0, x1, y1 = np.maximum(x0[k], 0), np.maximum(y0[k], 0), np.minimum(x1[k], side - 1) + 1, np.minimum(y1[k], side - 1) + 1
                for y, x, one in ((y0, x0, 1), (y0, x1, -1), (y1, x0, -1), (y1, x1, 1)):
                    np.add.at(edge, (y, x), one)
            again = edge.cumsum(0).cumsum(1)[:side, :side] > 0
            self.kept = [np.concatenate([old[~stale], new]) for old, new in zip(self.kept, fresh)]
            if again.any():
                under = np.pad(again.cumsum(0, dtype=np.int64).cumsum(1), ((1, 0), (1, 0)))
                x0, x1, y0, y1 = boxes(self.view, self.kept[0])[1]
                k = (x1 >= x0) & (y1 >= y0)
                x0, y0, x1, y1 = np.maximum(x0, 0), np.maximum(y0, 0), np.minimum(x1, side - 1) + 1, np.minimum(y1, side - 1) + 1
                first, ties = self.follow(np.flatnonzero(k)[(under[y1, x1] - under[y0, x1] - under[y1, x0] + under[y0, x0])[k] > 0])
                again = again.ravel()
                self.first = [np.where(again, new, old) for new, old in zip(first, self.first)]
                self.ties = [np.concatenate([old[~again[self.ties[0]]], new[again[ties[0]]]]) for old, new in zip(self.ties, ties)]
        self.drawn = state
        return [v.copy() for v in self.first], self.ties


class Hits:
    """What each ray of a view meets first. ``label``: the tissue, 0 nothing, -1 an instrument, -2 a folded flap. ``ties`` names
    everything the rays at an edge might meet: (ray, sample key or -1, label)."""

    def __init__(self, state, canvas, tools=True):
        view = self.view = canvas.view
        (self.depth, self.key, self.label, self.what, self.cut), (*ties, deep) = canvas.look(state)
        self.ties = tuple(ties)
        if tools:
            origins, direction = view.lattice()
            for tool in state.instruments:
                d = tool.rays(origins, direction) - (0. if view.scale else SCENE_MM)
                nearer, equal = d < self.depth - TIE_MM, np.isfinite(d) & (d <= self.depth + TIE_MM) & (d >= self.depth - TIE_MM)
                more = np.flatnonzero(equal)
                self.ties = np.r_[self.ties[0], more, more], np.r_[self.ties[1], self.key[more], 0 * more - 1], np.r_[self.ties[2], self.label[more], 0 * more - 1]
                deep = np.r_[deep, self.depth[more], d[more]]
                self.depth[nearer], self.label[nearer], self.cut[nearer], self.key[nearer] = d[nearer], -1, False, -1
                self.what[nearer] = tool.name
                self.ties, deep = tuple(v[~nearer[self.ties[0]]] for v in self.ties), deep[~nearer[self.ties[0]]]
                # past the pad's quad lies the tool, not what the ray would meet behind it
                behind = deep > d[self.ties[0]] + TIE_MM
                self.ties = self.ties[0], np.where(behind, -1, self.ties[1]), np.where(behind, -1, self.ties[2])
                deep = np.where(behind, d[self.ties[0]], deep)

    def shares(self, rays):
        """{what: share of ``rays``}, tissue by name."""
        kinds, n = np.unique(self.what[rays].astype(str), return_counts=True)
        return {str(k): float(c / len(rays)) for k, c in zip(kinds, n)}

    def maybe(self, wanted, tied):
        """(rays that meet it whatever the ties turn out to be, rays that may): ``wanted`` by ray, ``tied`` by row of ``ties``."""
        always, ever = wanted.copy(), wanted.copy()
        always[self.ties[0][~tied]] = False
        ever[self.ties[0][tied]] = True
        return always, ever


def variants(view):
    """The lattices of the protocol inside one fine lattice: {name: indices of its rays}; the finest unshifted first."""
    out = {}
    for pitch in (.0625, .125):
        step = int(round(pitch / view.step))
        shifts = [0] if step < 2 else [0, step // 2]
        for sy in shifts:
            for sx in shifts:
                k = [np.arange((view.n + s) % step, view.side, step) for s in (sy, sx)]
                out[f'{pitch}{"" if not (sx or sy) else f" shifted {sx * view.step:g},{sy * view.step:g}"}'] = (
                    pitch, (k[0][:, None] * view.side + k[1]).ravel())
    return out


def route_view(target, bone_centre, half, step):
    f = unit(target.point - np.asarray(bone_centre, float))
    up = np.array([0., 0., 1.]) - f[2] * f
    up = up if np.linalg.norm(up) > 1e-6 else np.array([0., 1., 0.])       # anterior only where superior lies along the view
    return View(target.point, f, up, half, step, name='route')


def visibility(state, target, view_of, radius, ledger, fine=True, kept=None):
    """Visible fraction of a target's original material and what covers it, in one view, with every declared variant.

    ``range`` spans the variants and, in each, what the rays at an edge or at two equal depths might meet. ``inSight`` is None
    where that range, or matter whose place is not known, leaves it open. ``kept``: a dict that carries each view from one
    state to the next, for a series."""
    code, present = state.partition(ledger).of(target.key)
    inside = present & np.isin(code, (0, 1, 4))
    where = np.full((len(code), 3), np.nan)
    where[inside] = state.posed(state.slot[target.cell[inside]], target.sub[inside])
    carried = np.flatnonzero(inside & (code == CLASSES.index('inTransit')))
    out = state.a.outside(where[carried]) if len(carried) else np.zeros(0, int)
    inside[carried[out != 0]] = False       # in the grip, but no longer in the head
    step = VIEW_H if fine else 2 * VIEW_H
    probe = view_of(1., 1.)
    d = where[inside] - target.point
    half = max([radius] + ([float(np.nanmax(np.abs(np.stack([d @ probe.r, d @ probe.u])))) + .25] if np.isfinite(d).any() else []))
    unknown = [f'{state.unplaced} cells of matter have no known place'] if state.unplaced else []
    if (out < 0).any():
        unknown.append('some of it was carried past the side of the image')
    if half > WIDEST_MM:
        unknown.append(f'some of it lies {half:.1f} mm aside, past the {WIDEST_MM:g} mm looked at')
    wide = math.ceil(min(half, WIDEST_MM))
    kept = {} if kept is None else kept
    name = target.name, probe.name, step
    if name not in kept or kept[name].view.n * step < wide:
        view = view_of(float(wide), step)
        kept[name] = Canvas(view, view.n * step * math.sqrt(2) + .5, SCENE_MM)
    view = kept[name].view
    hits = Hits(state, kept[name])
    s = (np.arange(view.side) - view.n) * step
    y, x = np.meshgrid(s, s, indexing='ij')
    disk = (x * x + y * y <= radius * radius).ravel()
    keys, n = np.sort(target.key[inside]), len(target.key)
    mine, tied = np.isin(hits.key, keys), np.isin(hits.ties[1], keys)
    always, ever = hits.maybe(mine, tied)
    cortex = hits.maybe(hits.label == 7, hits.ties[2] == 7)
    rows = {}
    for name, (pitch, rays) in variants(view).items():
        in_disk = rays[disk[rays]]
        any_ = np.isin(hits.ties[0], rays) & tied
        count = lambda which: int(len(np.unique(hits.key[rays[which[rays]]])))  # noqa: E731
        most = len(np.unique(np.r_[hits.key[rays[mine[rays]]], hits.ties[1][any_]]))
        rows[name] = dict(visibleSamples=count(mine), exposedMm2=float(mine[rays].sum() * pitch * pitch), cortexFirst=float((hits.label[in_disk] == 7).mean()),
                          range=dict(visibleSamples=[count(always), most], exposedMm2=[float(k[rays].sum() * pitch * pitch) for k in (always, ever)],
                                     cortexFirst=[float(k[in_disk].mean()) for k in cortex]), firstInDisk=hits.shares(in_disk))
    best = rows[next(iter(rows))]
    spread = {k: [min(r['range'][k][0] for r in rows.values()), max(r['range'][k][1] for r in rows.values())] for k in ('visibleSamples', 'exposedMm2', 'cortexFirst')}
    low, high = spread['visibleSamples']
    return dict(visibleFraction=best['visibleSamples'] / n, **best | dict(range=spread), inSight=None if unknown or (not low and high) else bool(low), original=n, variants=rows,
                halfWidthMm=view.n * step, known=not unknown, unknown=unknown, optics='geometric only: fluid, light and colour are not in this reading')


# --- the opening ------------------------------------------------------------------------------------------------------------
def opening(state, whole, centre, inward, labels, half=40., step=.25, depth=22.):
    """The hole cut in one layer, seen along its own rim's normal. It is open where a ray that met the layer in the whole head
    passes it all now (``clear``); its rim lies on the outer face round the part that is gone or over 1 mm deeper there.
    Matter thinned but not passed is a recess: beside a hole it is reported apart, alone it is no opening.

    ``whole``: the same head at rest. Folded flaps are left out here (they are cover, scored with the views). Returns the
    largest hole's area in its rim plane, centre, normal, longest chord, and the rim on the outer face."""
    from scipy.ndimage import binary_dilation, label
    from scipy.spatial import ConvexHull
    inward = unit(inward)
    for turn in range(6):
        up = np.array([0., 1., 0.]) if abs(inward[1]) < .9 else np.array([0., 0., 1.])
        view = View(centre, inward, up, half, step)
        view.c = view.c + .37 * step * (view.r + view.u)     # off the sample edges, which a view along the grid would graze
        now, was = (Hits(s, Canvas(view, half * 1.45, depth, labels, flaps=False), tools=False).depth.reshape(view.side, view.side) for s in (state, whole))
        with np.errstate(invalid='ignore'):
            met = was < depth
            gone, clear = met & ~(now < was + 1.), met & ~(now < depth)
        parts, count = label(gone)
        sizes = np.bincount(parts[clear], minlength=count + 1)[1:] if count else np.zeros(1)      # by what passes, not by what is thinned
        if not sizes.any():
            return dict(open=False, areaMm2=0., clearMm2=0., recessMm2=float(gone.sum() * step ** 2))
        hole = parts == 1 + int(sizes.argmax())
        y, x = np.nonzero(hole)
        j, i = np.nonzero(binary_dilation(hole, np.ones((3, 3))) & met & ~gone)
        if len(j) < 8 or not np.ptp(x) or not np.ptp(y):
            return dict(open=True, areaMm2=float(hole.sum() * step ** 2), clearMm2=float(sizes.max() * step ** 2), reason='too small for a rim plane')
        points = view.c + ((i - view.n) * step)[:, None] * view.r + ((j - view.n) * step)[:, None] * view.u + was[j, i][:, None] * view.f
        middle = points.mean(0)
        normal = np.linalg.svd(points - middle, full_matrices=False)[2][2]
        normal = normal if normal @ inward > 0 else -normal
        if turn and normal @ inward > math.cos(math.radians(.5)):
            break
        inward = normal
    cos = abs(view.f @ normal)
    flat = view.c + ((x.mean() - view.n) * step) * view.r + ((y.mean() - view.n) * step) * view.u
    flat = flat + view.f * (((middle - flat) @ normal) / (view.f @ normal))
    tilt = np.stack([view.r - view.f * (view.r @ normal) / (view.f @ normal), view.u - view.f * (view.u @ normal) / (view.f @ normal)])
    pixel = np.stack([x, y], 1)
    hull = pixel[ConvexHull(pixel).vertices] * step @ tilt          # the hole's own pixels, laid on the rim plane
    area = float(hole.sum() * step ** 2 / cos)
    return dict(open=True, areaMm2=area, clearMm2=float((hole & clear).sum() * step ** 2 / cos), recessMm2=float((hole & ~clear).sum() * step ** 2 / cos), otherHolesMm2=float((sizes.sum() - sizes.max()) * step ** 2),
                centreRasMm=flat, inwardNormal=normal, maxChordMm=float(np.linalg.norm(hull[:, None] - hull[None], axis=-1).max()) + step,
                equivalentDiameterMm=2 * math.sqrt(area / math.pi), rimPlaneRmsMm=float(np.sqrt((((points - middle) @ normal) ** 2).mean())),
                rimRasMm=points[::max(1, len(points) // 400)], latticeMm=step, viewsTried=turn + 1, clipped=bool(hole[[0, -1]].any() or hole[:, [0, -1]].any()))


def contour_distance(rim, outline):
    from scipy.spatial import cKDTree
    a, b = np.asarray(rim, float), np.asarray(outline, float)
    d, e = cKDTree(b).query(a)[0], cKDTree(a).query(b)[0]
    return dict(meanMm=float((d.mean() + e.mean()) / 2), maxMm=float(max(d.max(), e.max())))


# --- trace ------------------------------------------------------------------------------------------------------------------
TRACE = 'resectionlab.session-trace.v2'     # v1 told a mixed tick's samples apart by place, and its `active` missed apply steps
COLUMNS = ('tick', 'position', 'quaternion', 'command', 'commandTurn', 'inserted', 'active', 'instrument', 'holding', 'heldBody', 'heldOutside', 'suction', 'softN',
           'stopN', 'stiffN', 'stopBodies', 'removed', 'contactN', 'gap', 'gapSample', 'centreGap', 'touchN')


class Trace:
    """Everything ``score`` needs from the ticks; resumable, one npz a part."""

    def __init__(self, folder):
        self.folder = Path(folder)
        self.meta = json.loads((self.folder / 'trace.json').read_text()) if (self.folder / 'trace.json').exists() else None

    def load(self):
        parts = [dict(np.load(p)) for p in sorted(self.folder.glob('ticks-*.npz'))]
        self.columns = {k: np.concatenate([p[k] for p in parts]) for k in parts[0]}
        self.journal = self.rows('changes', ('tick', 'cell', 'mask', 'owner'))
        self.losses = self.rows('losses', ('losses',))['losses'].reshape(-1, 5)
        self.taken = self.rows('taken', ('tick', 'cell', 'bits'))
        self.start = dict(np.load(self.folder / 'start.npz'))
        self.bodies = {int(k): v for k, v in self.meta['bodies'].items()}
        self.tools = self.meta['instruments']
        self.first = int(self.columns['tick'][0])
        return self

    def rows(self, name, fields):
        parts = [np.load(p) for p in sorted(self.folder.glob(name + '-[0-9]*.npz'))]
        return {k: np.concatenate([p[k] for p in parts]) if parts else np.zeros(0, np.int64) for k in fields}

    def at(self, tick):
        """Row of the state after ``tick`` ticks."""
        return int(np.clip(np.searchsorted(self.columns['tick'], tick), 0, len(self.columns['tick']) - 1))

    def snapshot(self, tick, exact=False):
        ticks = sorted(int(p.stem) for p in (self.folder / 'states').glob('[0-9]*.z'))      # not the ._ files macOS leaves on other disks
        best = max((t for t in ticks if t <= tick), default=None)
        if best is None or (exact and best != tick):
            raise SystemExit(f'{self.folder} has no saved state at tick {tick}')
        return best, zlib.decompress((self.folder / 'states' / f'{best:06d}.z').read_bytes())


class Ledger:
    """What became of every original sample that left the grid, by its own identity (cell and sample), once.

    ``rows``: (tick, key, fate, cause), a key being cell * 64 + sample. ``released``: {body: [(tick, wholly outside the
    head when it was let go), ...]}, in order. Built from a trace by ``of``; a sample whose cause the record cannot name stays unresolved."""

    def __init__(self, rows=(), released=None, undecided=()):
        rows = sorted(rows, key=lambda r: (r[0], r[1]))
        self.tick = np.array([r[0] for r in rows], np.int64)
        self.key = np.array([r[1] for r in rows], np.int64)
        self.fate = np.array([CLASSES.index(r[2]) for r in rows], np.int64)
        self.causes = sorted({r[3] for r in rows})
        self.cause = np.array([self.causes.index(r[3]) for r in rows], np.int64)
        self.released, self.undecided = dict(released or {}), list(undecided)
        self.start, self.bonds = None, None       # the grid when the recording began; what holds together (made when asked)

    def until(self, tick):
        return self.tick <= tick

    @classmethod
    def of(cls, trace, anatomy):
        mask, owner = trace.start['mask'].copy(), trace.start['owner'].copy()
        j, out, undecided = trace.journal, [], []
        begin = np.flatnonzero(np.r_[True, np.diff(j['tick']) != 0]) if len(j['tick']) else np.zeros(0, int)
        c = trace.columns
        for a, b in zip(begin, np.r_[begin[1:], len(j['tick'])].astype(int)):
            tick, slot = int(j['tick'][a]), anatomy.slot[j['cell'][a:b]]
            now = j['mask'][a:b]
            if (now & ~mask[slot]).any():
                raise SystemExit(f'matter came back into the grid at tick {tick}: identities cannot be followed')
            gone, before = mask[slot] & ~now, owner[slot].copy()
            mask[slot], owner[slot] = now, j['owner'][a:b]
            if not gone.any():
                continue
            row, sub_ = np.nonzero(bits_of(gone))
            keys = j['cell'][a:b][row] * 64 + sub_
            events = [tuple(int(x) for x in e[1:]) for e in trace.losses[trace.losses[:, 0] == tick]]
            mine = trace.taken['tick'] == tick
            r, k = np.nonzero(bits_of(trace.taken['bits'][mine])) if mine.any() else (np.zeros(0, int),) * 2
            taken = trace.taken['cell'][mine][r] * 64 + k if mine.any() else None
            i = trace.at(tick)
            held = [int(x) for x in c['heldBody'][max(i - 1, 0)]]
            suction = int(c['suction'][i])
            got = attribute(keys, anatomy.labels[keys // 64].astype(int), before[row], events, taken, suction, held)
            undecided += [tick] if any(w.startswith('not told apart') for _, w in got) else []
            out += [(tick, int(key), fate, why) for key, (fate, why) in zip(keys, got)]
        released = {}
        for i, hand in zip(*np.nonzero((c['heldBody'][:-1] > 0) & (c['heldBody'][1:] != c['heldBody'][:-1]))):       # by tick
            released.setdefault(int(c['heldBody'][i, hand]), []).append((int(c['tick'][i + 1]), bool(c['heldOutside'][i, hand] == 1)))
        ledger = cls(out, released, undecided)
        ledger.start = trace.start['mask']
        return ledger


def attribute(keys, labels, owners, events, taken, suction, held):
    """[(fate, cause)] of the samples ``keys`` that left the grid in one tick.

    ``events``: (hand or -1, law, label, count) as the engine's outcomes and label totals give them. When one tool took all
    of them the law is the event's. When the engine also cleared scraps in that tick only ``taken`` tells which sample went
    where: the identities the same tick takes when it is run again from the same state with the clearing held back. They
    count only if they are among ``keys`` and match the events label by label. Otherwise every sample stays unresolved."""
    tools = {(h, law) for h, law, _, _ in events if h >= 0}
    if not tools:
        return [('unresolved', 'cleared by the engine')] * len(keys)
    want = {}
    for h, _law, label, n in events:
        if h >= 0:
            want[label] = want.get(label, 0) + n
    count = lambda some: {int(l): int(n) for l, n in zip(*np.unique(labels[some], return_counts=True))}  # noqa: E731
    mine = np.ones(len(keys), bool)
    if count(mine) != want:
        mine = np.isin(keys, taken) if taken is not None else ~mine
        if taken is None or len(set(taken.tolist())) != int(mine.sum()) or count(mine) != want:
            return [('unresolved', 'not told apart: a tool and the engine\'s clearing took samples in one tick')] * len(keys)
    if len(tools) > 1:
        return [('unresolved', 'not told apart: two tools took samples in one tick') if m else ('unresolved', 'cleared by the engine') for m in mine]
    (hand, law), = tools
    law = LAWS[law]
    if law == 'fragmentation':
        got = ('aspiratedOut', 'ultrasonic aspirator') if suction == int(mine.sum()) else ('unresolved', 'fragmented without passing the suction')
    elif law == 'extract':
        whole = held[hand] == 0 or bool((owners[mine] == held[hand]).all())
        got = ('deliveredOutside', 'extracted') if whole else ('unresolved', 'extracted, but not the piece that was held')
    else:
        got = ('unresolved', law)
    return [got if m else ('unresolved', 'cleared by the engine') for m in mine]


def cube_distance(points, centres, frames):
    """Distance from every point to every sample's posed cube: ``frames`` (n, 3, 3) holds its edge directions as columns,
    1 mm of imaged tissue long (so a stretched or sheared sample is met where it is)."""
    d = points[:, None] - centres[None]
    square = np.einsum('nji,njk->nik', frames, frames)
    along = np.einsum('nji,pnj->pni', frames, d)
    u = np.zeros_like(along)
    for _ in range(8):         # the nearest point of a parallelepiped, one edge at a time; exact at once when they are square
        for k in range(3):
            rest = along[..., k] - (u * square[None, :, :, k]).sum(-1) + u[..., k] * square[None, :, k, k]
            u[..., k] = np.clip(rest / square[None, :, k, k], -HALF, HALF)
    return np.linalg.norm(d - np.einsum('nij,pnj->pni', frames, u), axis=-1)


class Face:
    """The least gap from a tool's working face (the annulus round the open mouth, without the lumen) to posed samples.

    Coarse points first; what can still hold the nearest point is met again 8 x 8 times denser, so the answer is at most
    0.005 mm too large. Beyond 1 mm the coarse answer stands, up to ``slack`` too large."""

    def __init__(self, tool):
        _, self.high, self.outer = tool.tube
        self.inner = tool.bore
        self.coarse, self.slack = self.grid(24, 3)
        self.middle, self.close = self.grid(96, 5)
        self.fine = np.stack(np.meshgrid(*[(np.arange(8) - 3.5) / 8] * 2, indexing='ij'), -1).reshape(-1, 2) * [2 * math.pi / 96, (self.outer - self.inner) / 4]

    def points(self, polar):
        r = np.clip(polar[:, 1], self.inner, self.outer)
        return np.stack([r * np.cos(polar[:, 0]), r * np.sin(polar[:, 0]), np.full(len(r), self.high)], 1)

    def grid(self, around, across):
        polar = np.stack(np.meshgrid(np.arange(around) * 2 * math.pi / around, np.linspace(self.inner, self.outer, across), indexing='ij'), -1).reshape(-1, 2)
        return polar, math.hypot(math.pi * self.outer / around, (self.outer - self.inner) / (across - 1) / 2)

    def gap(self, position, turn, centres, axes, frames_of):
        """(gap, index of the sample). ``frames_of(indices)``: the posed cubes, asked only for the near ones."""
        rough = np.linalg.norm((np.abs((self.points(self.coarse) @ turn.T + position)[:, None] - centres[None]) @ axes - HALF).clip(0), axis=-1).min(0)
        if rough.min() > 1.:
            return float(rough.min()), int(rough.argmin())
        near = np.flatnonzero(rough <= rough.min() + self.slack + .1)       # 0.1: what a sample's own stretch may add
        frames = frames_of(near)
        d = cube_distance(self.points(self.middle) @ turn.T + position, centres[near], frames)
        if d.min() <= 0.:
            return 0., int(near[d.min(0).argmin()])
        maybe = np.flatnonzero(d.min(0) <= d.min() + self.close)
        some = np.flatnonzero(d[:, maybe].min(1) <= d.min() + self.close)
        d = cube_distance(self.points((self.middle[some][:, None] + self.fine[None]).reshape(-1, 2)) @ turn.T + position, centres[near[maybe]], frames[maybe]).min(0)
        return float(d.min()), int(near[maybe[d.argmin()]])


class Observer:
    """Called by the replay at every tick; writes a part of the trace."""

    def __init__(self, folder, anatomy, meta, every, extra, limit):
        self.folder, self.a, self.meta, self.every, self.extra, self.limit = Path(folder), anatomy, meta, every, extra, limit
        self.rows, self.losses, self.began, self.world, self.stopped = [], [], time.time(), None, False
        self.changes, self.mixed, self.pieces = [], [], {}
        self.known, self.axes = set(), np.linalg.qr(anatomy.axes)[0]
        self.tool = {k: Tool(t['toolShape'], [0, 0, 0], [0, 0, 0, 1]) for k, t in anatomy.tools.items()}
        self.face = {k: Face(t) for k, t in self.tool.items() if k == 'cusa'}
        (self.folder / 'states').mkdir(parents=True, exist_ok=True)

    def keep(self, world, tick):
        path = self.folder / 'states' / f'{tick:06d}.z'
        if not path.exists():
            path.write_bytes(zlib.compress(bytes(world.snapshot()), 6))

    def new_bodies(self, world):
        for d in world.attach.detachments() if world.attach is not None else ():
            b = int(d['body'])
            if b in self.known or str(b) in self.meta['bodies']:
                continue
            self.known.add(b)
            near = np.array([c for c in self.changed if world.grid.owner(int(c)) == b], np.int64)
            if not len(near):
                near = self.a.cells[np.fromiter((world.grid.owner(int(c)) == b for c in self.a.cells), bool, len(self.a.cells))]
            if len(near):
                self.book(world, b, near, int(d['tick']), bool(d['entered']))

    def old_bodies(self, world):
        """The pieces a recording begins with and lists no detachment for: a body with a pose. A folded flap has none."""
        for b in np.unique(self.owner[(self.owner > 0) & (self.mask != 0)]).tolist():
            try:
                world.rigid.state(b)
            except Exception:
                continue
            if str(b) not in self.meta['bodies']:
                self.known.add(b)
                self.book(world, b, self.a.cells[self.owner == b], 0, True)

    def book(self, world, b, cells, tick, entered):
        row, sub = np.nonzero(bits_of(world.grid.mask(cells)))
        weight = self.a.density[self.a.labels[cells[row]]]
        points = self.a.rest(cells[row], sub)
        labels, counts = np.unique(self.a.labels[cells[row]], return_counts=True)
        self.meta['bodies'][str(b)] = dict(tick=tick, entered=entered, samples=int(len(row)), restCentre=(weight[:, None] * points).sum(0) / weight.sum() if weight.sum() else points.mean(0),
                                           byLabel={int(l): int(n) for l, n in zip(labels, counts)})

    def __call__(self, world, tick, result):
        grid = world.grid
        if result is not None and world.ticks != self.clock + 1:
            self.meta['resets'].append(tick)
        self.clock = world.ticks
        if self.meta['resets']:     # replayed on to check the digest; nothing after a reset is booked or scored
            self.world, self.reset_at = world, tick
            return False
        if result is None:
            grid.set_journal_limit(1 << 22)
            self.world, self.revision, self.changed = world, grid.revision, np.zeros(0, np.int64)
            self.flags = world.cutting.ledger()['removedByFlag'] if world.cutting is not None else {}
            self.count = grid.removed_by_label()
            self.mask = np.asarray(grid.mask(self.a.cells), np.uint64)
            self.owner = np.fromiter((grid.owner(int(c)) for c in self.a.cells), np.int64, len(self.a.cells))
            if not (self.folder / 'start.npz').exists():
                np.savez_compressed(self.folder / 'start.npz', mask=self.mask, owner=self.owner)
            self.present = {k: ((np.asarray(grid.mask(t.cells), np.uint64)[t.row] & BITS[t.sub]) != 0) for k, t in self.a.targets.items()}
            self.where = {k: t.rest.copy() for k, t in self.a.targets.items()}
            self.new_bodies(world)
            self.old_bodies(world)
            self.keep(world, tick)
            return False
        hands = world.hands()
        self.suction = 0
        if grid.revision != self.revision:
            cells, overflow = grid.changes_since(self.revision)
            if overflow:
                raise SystemExit(f'the grid journal overflowed at tick {tick}')
            self.revision, self.changed = grid.revision, np.asarray(cells, np.int64)
            self.new_bodies(world)
            self.account(world, tick, result, hands)
        # as the cutting laws have it: switched on, or an apply step taken in this tick
        driven = {o['slot'] for o in result.get('outcomes', ()) if o['operation'] == 'apply' and o['status'] != 'refused'}
        row = self.row(world, tick, hands, driven)
        self.rows.append(row)
        if tick % self.every == 0 or tick in self.extra:
            self.keep(world, tick)
            if time.time() - self.began > self.limit:
                self.stopped = True
                return True
        return False

    def account(self, world, tick, result, hands):
        """Books the state of every cell that changed in this tick, and what the engine says took how much, by hand and law."""
        slot = self.a.slot[self.changed]
        cells, slot = self.changed[slot >= 0], slot[slot >= 0]
        now = np.asarray(world.grid.mask(cells), np.uint64)
        owner = np.fromiter((world.grid.owner(int(c)) for c in cells), np.int64, len(cells))
        differs = (now != self.mask[slot]) | (owner != self.owner[slot])
        self.changes += [(tick, int(c), int(m), int(o)) for c, m, o in zip(cells[differs], now[differs], owner[differs])]
        self.mask[slot], self.owner[slot] = now, owner
        if (owner[differs] > 0).any():
            self.pieces = {}
        count = world.grid.removed_by_label()
        lost = {l: n - self.count.get(l, 0) for l, n in count.items() if n != self.count.get(l, 0)}
        self.count = count
        if not lost:
            return
        flags = world.cutting.ledger()['removedByFlag'] if world.cutting is not None else {}
        self.suction = flags.get('suction', 0) - self.flags.get('suction', 0)
        self.flags = flags
        rest, tools = dict(lost), set()
        for o in result.get('outcomes', ()):
            by = o.get('removedByLabel') or {}
            if not by:
                continue
            slot = o['slot']
            law = 'extract' if o['effect'] == 'extract' else world.cutting.hand(slot)['law']
            law = law if law in LAWS else 'other'
            tools.add((slot, law))
            for l, n in by.items():
                self.losses.append((tick, 0 if slot == 'left' else 1, LAWS.index(law), int(l), int(n)))
                rest[l] = rest.get(l, 0) - int(n)
        for l, n in rest.items():
            if n:
                self.losses.append((tick, -1, LAWS.index('other'), int(l), int(n)))
        if tools and any(rest.values()):
            self.mixed.append(tick)
        for name, t in self.a.targets.items():
            self.present[name] = (self.mask[self.a.slot[t.cells]][t.row] & BITS[t.sub]) != 0

    def outside(self, world, body):
        """Whether every corner of the piece ``body`` is outside the head now: 1 or 0, -1 when it cannot be told."""
        if not body:
            return -1
        if body not in self.pieces:
            slots = np.flatnonzero((self.owner == body) & (self.mask != 0))
            row, sub_ = np.nonzero(bits_of(self.mask[slots]))
            self.pieces[body] = corners_at_rest(self.a, slots[row], sub_)
        known = self.meta['bodies'].get(str(body))
        try:
            s = world.rigid.state(int(body))
        except Exception:       # it left the world in this tick
            return -1
        if known is None or not len(self.pieces[body]):
            return -1
        at = (self.pieces[body] - np.asarray(known['restCentre'])) @ matrix(s['quaternion']).T + np.asarray(s['position'])
        return int((self.a.outside(at) == 1).all())

    def touching(self, world, i, hand, tool):
        """{(cell, sub): N} that the working face of hand ``i`` presses on tissue with: rows of the engine's contact that carry a
        force, of the tool in the hand and not one left in place, at the face. None when the engine gives no force by row."""
        if world.contact is None or world.soft is None:
            return {}
        rows, force = world.contact.row_origins(0), world.soft.report(world.soft.regions[0])['contactForces']
        if len(rows) != len(force):
            return None if rows else {}
        out, at = {}, world.contact.row_sources(0)['world']
        local = (at - np.asarray(hand['position'])) @ matrix(hand['quaternion']) if len(rows) else at
        for (slot, placed, c, b, _), n, q in zip(rows, force, local):
            if slot == i and not placed and n > 0 and q[2] >= tool.tube[1] - 1.:
                out[int(c), int(b)] = out.get((int(c), int(b)), 0.) + float(n)
        return out

    def row(self, world, tick, hands, driven):
        out = {k: [] for k in COLUMNS if k not in ('tick', 'suction')}
        self.fixed = getattr(self, 'fixed', {})
        for name, t in self.a.targets.items():
            live = np.flatnonzero(self.present[name])
            self.fixed[name] = live[self.owner[self.a.slot[t.cell[live]]] == 0]
            self.where[name][live] = t.rest[live] + np.asarray(world.soft.displacement_at('brain', t.rest[live])) if world.soft is not None and len(live) else t.rest[live]
        for i, h in enumerate(hands):
            c = world.contact.hand(h['slot']) if world.contact is not None else {}
            held = h.get('holding') or ''
            out['position'].append(h['position']); out['quaternion'].append(h['quaternion'])
            out['command'].append(h['commandPosition']); out['commandTurn'].append(h['commandQuaternion'])
            out['inserted'].append(bool(h['inserted'])); out['active'].append(bool(h['active'] or h['slot'] in driven))
            out['instrument'].append(self.index(h['instrument'])); out['holding'].append(self.index(held)); out['heldBody'].append(int(h.get('heldBody') or 0))
            out['heldOutside'].append(self.outside(world, int(h.get('heldBody') or 0)))
            out['softN'].append(c.get('softForceN', (np.nan,) * 3)); out['contactN'].append(c.get('forceN', (np.nan,) * 3))
            out['stopN'].append(h['stopForceN']); out['stiffN'].append(h.get('stiffForceN', np.nan))
            out['stopBodies'].append(h.get('stopBodies', (-1,) * 4)); out['removed'].append(int(h['removedSubSamples']))
            gaps, samples, forces, depths = [], [], [], []
            face, tool = (self.face.get(h['instrument']), self.tool.get(h['instrument'])) if h['inserted'] else (None, None)
            touched = {}
            for name, t in self.a.targets.items():
                gap, sample, force, depth, live = np.nan, -1, np.nan, np.nan, self.fixed[name]
                if face is not None and len(live):
                    turn, at = matrix(h['quaternion']), np.asarray(h['position'], float)
                    gap, k = face.gap(at, turn, self.where[name][live], self.axes, lambda some, t=t, live=live: self.frames(world, t.rest[live[some]]))
                    sample = int(live[k])
                    if gap <= .5:
                        touched = touched if touched or touched is None else self.touching(world, i, h, tool)
                        force = np.nan if touched is None else sum(touched.get(x, 0.) for x in zip(t.cell[live].tolist(), t.sub[live].tolist()))
                        depth = float(tool.gap((self.where[name][live] - at) @ turn).min())
                gaps.append(gap); samples.append(sample); forces.append(force); depths.append(depth)
            out['gap'].append(gaps); out['gapSample'].append(samples); out['touchN'].append(forces); out['centreGap'].append(depths)
        out['tick'], out['suction'] = tick, self.suction
        return out

    def frames(self, world, rest):
        """The posed cube of each sample at ``rest``: how its three edges lie now, by the displacement across it."""
        out = np.repeat(self.axes[None], len(rest), 0)
        if world.soft is not None and len(rest):
            step = .9 * HALF
            for k in range(3):
                e = step * self.axes[:, k]
                out[:, :, k] += (np.asarray(world.soft.displacement_at('brain', rest + e)) - np.asarray(world.soft.displacement_at('brain', rest - e))) / (2 * step)
        return out

    def index(self, name):
        known = self.meta['instruments']
        if name not in known:
            known.append(name)
        return known.index(name)

    def finish(self, tick, done):
        first = self.rows[0]['tick'] if self.rows else tick
        if self.rows:
            np.savez_compressed(self.folder / f'ticks-{first:06d}.npz', **{k: np.array([r[k] for r in self.rows]) for k in COLUMNS})
        np.savez_compressed(self.folder / f'losses-{first:06d}.npz', losses=np.array(self.losses, np.int64).reshape(-1, 5))
        t = np.array([r[:2] + r[3:] for r in self.changes], np.int64).reshape(-1, 3)
        np.savez_compressed(self.folder / f'changes-{first:06d}.npz', tick=t[:, 0], cell=t[:, 1], owner=t[:, 2], mask=np.array([r[2] for r in self.changes], np.uint64))
        if not self.meta['resets']:
            self.keep(self.world, tick)
        self.meta.update(next=tick, done=done, seconds=round(self.meta.get('seconds', 0) + time.time() - self.began, 1))
        write(self.folder / 'trace.json', self.meta)


def touches_kin(anatomy, mask, owner, slot, sub_):
    """Whether each sample has a face neighbour in ``mask`` of its own bond group (soft region, or tissue) and body."""
    a, out, weight = anatomy, np.zeros(len(slot), bool), np.array([16, 4, 1])
    group = a.group
    for axis, side in FACES:
        edge = SUB[sub_, axis] == (0 if side < 0 else 3)
        there = np.where(edge, a.cells[slot] + side * a.strides[axis], a.cells[slot])
        inside = ~edge | ((a.ijk[slot, axis] + side >= 0) & (a.ijk[slot, axis] + side < a.shape[axis]))
        other = np.where(inside, a.slot[np.where(inside, there, 0)], -1)
        bit = np.where(edge, sub_ - 3 * side * weight[axis], sub_ + side * weight[axis])
        out |= (other >= 0) & ((mask[other] & BITS[bit]) != 0) & (group[other] == group[slot]) & (owner[other] == owner[slot])
    return out


def corners_of(anatomy, points):
    """The corners of the samples at ``points``, 2 % inside: one that lies on the edge of a column is not in the next."""
    return (points[:, None] + .98 * (CORNERS[1:] @ np.linalg.qr(anatomy.axes)[0].T)[None]).reshape(-1, 3)


def corners_at_rest(anatomy, slots, subs):
    return corners_of(anatomy, anatomy.centres[slots] + anatomy.offsets[subs])


def identify(recording, folder, anatomy, ticks, args):
    """Which samples the tool took in each tick in which the engine's clearing took some too.

    The tick is run once more in a world of its own, from the recorded state before it, with every piece of two samples or
    more counted as attached (``farSamples`` 1), so that only lone samples are still cleared. A lone one is told from a
    taken one by leaving it out beforehand: the tool then takes the same others, where without a taken one it would take
    another or fewer. ``attribute`` checks the answer against the engine's own counts; what does not add up is not written."""
    import native_tick_trace as replay
    cells, out = anatomy.cells, []
    trace_ = Trace(folder)

    def run(tick, start, without=None):
        got = {}

        def observe(world, now, result):
            if now == tick - 1:
                got['snapshot'] = bytes(world.snapshot())
                if without is not None:
                    world.grid.clear(int(cells[without[0]]), int(BITS[without[1]]))
                world.attach.set_parameters({'farSamples': 1, 'farMm': 1e-9, 'supportRevision': 1})
                got['before'] = np.asarray(world.grid.mask(cells), np.uint64)
                got['owner'] = np.fromiter((world.grid.owner(int(c)) for c in cells), np.int64, len(cells)) if without is None else None
            elif now == tick:
                got['now'] = np.asarray(world.grid.mask(cells), np.uint64)
                got['took'] = sum(int(n) for o in result.get('outcomes', ()) for n in (o.get('removedByLabel') or {}).values())
            return now >= tick
        replay.replay_once(recording, workers=args.workers, detail=False, start=start, observe=observe,
                           override=f'stiffness-{args.stiffness!r}' if args.stiffness is not None else None)
        gone = got['before'] & ~got['now']
        slot = np.flatnonzero(gone)
        row, sub_ = np.nonzero(bits_of(gone[slot]))
        return got, slot[row], sub_
    for tick in ticks:
        got, slot, sub_ = run(tick, trace_.snapshot(tick - 1))
        lone = len(slot) - got['took']
        if lone > 0:
            maybe = np.flatnonzero(~touches_kin(anatomy, got['now'], got['owner'], slot, sub_))
            keys, keep = set(zip(slot.tolist(), sub_.tolist())), np.ones(len(slot), bool)
            for i in maybe if len(maybe) > lone else ():
                one = (int(slot[i]), int(sub_[i]))
                again, s, b = run(tick, (tick - 1, got['snapshot']), one)
                keep[i] = again['took'] != got['took'] or set(zip(s.tolist(), b.tolist())) != keys - {one}
            if len(maybe) == lone:
                keep[maybe] = False
            slot, sub_ = slot[keep], sub_[keep]
        if len(slot) == got['took']:
            out += [(tick, int(cells[i]), int(BITS[b])) for i, b in zip(slot, sub_)]
    if out:
        np.savez_compressed(Path(folder) / f'taken-{out[0][0]:06d}.npz', tick=np.array([r[0] for r in out], np.int64), cell=np.array([r[1] for r in out], np.int64),
                            bits=np.array([r[2] for r in out], np.uint64))


def open_case(recording, case):
    from resectionlab import physics_world
    native = physics_world.module()
    if native is None:
        raise SystemExit('the native physics world is not available: ' + str(physics_world.unavailable_reason()))
    recording = find_recording(recording)
    with open(recording / 'scene.pkl', 'rb') as stream:
        return recording, Anatomy(pickle.load(stream), case), Path(native.__file__)


def trace(args):
    import native_tick_trace as replay
    case = json.loads(Path(args.case).read_text())
    recording, anatomy, binary = open_case(args.recording, case)
    folder = Path(args.trace)
    folder.mkdir(parents=True, exist_ok=True)
    old = Trace(folder)
    source = dict(recording=str(recording), targetsSha256={k: t.digest for k, t in anatomy.targets.items()}, recordingSha256=sha(recording / 'recording.json'), caseSha256=sha(args.case), nativeSha256=sha(binary))
    if old.meta:
        if old.meta['source'] != source:
            raise SystemExit('this trace was begun from another recording, case or build')
        if old.meta['done']:
            raise SystemExit('this trace is complete')
        if (old.meta.get('stress') or {}).get('stiffness') != args.stiffness:
            raise SystemExit('this trace was begun with another stiffness')
        meta, start = old.meta, old.snapshot(old.meta['next'], exact=True)
    else:
        meta, start = dict(schema=TRACE, source=source, instruments=[''], bodies={}, resets=[], every=args.every,
                           stress={'stiffness': args.stiffness} if args.stiffness is not None else None,
                           targets={k: len(t.key) for k, t in anatomy.targets.items()}), None
    seen = Observer(folder, anatomy, meta, args.every, set(args.at), args.max_seconds)
    _, digest, expected, _ = replay.replay_once(recording, workers=args.workers, detail=False, start=start, observe=seen,
                                                   override=f'stiffness-{args.stiffness!r}' if args.stiffness is not None else None)
    last = seen.rows[-1]['tick'] if seen.rows else (start[0] if start else 0)
    if meta['resets']:
        last = seen.reset_at
    if not seen.stopped:
        meta['replay'] = dict(digest=digest, recorded=expected, equal=digest == expected, ticks=last)
    seen.finish(last, not seen.stopped)
    identify(recording, folder, anatomy, seen.mixed, args)
    print(json.dumps(dict(({} if seen.stopped else meta['replay']), ticks=last, done=not seen.stopped, seconds=meta['seconds'])))
    return 0 if seen.stopped or digest == expected or args.stiffness not in (None, 1.) else 1


# --- score ------------------------------------------------------------------------------------------------------------------
class Session:
    """A traced recording opened for scoring: any tick's state, by restoring the last saved one and stepping to it."""

    def __init__(self, recording, folder, case, live=None):
        import native_tick_trace as replay
        self.replay, self.trace = replay, Trace(folder)
        self.recording, self.a, self.binary = open_case(recording, case)
        self.command = json.loads((self.recording / 'recording.json').read_text())
        self.live_path, self.live = live, None
        self.authentic()
        self.trace.load()
        self.whole()
        self.losses, self.ledger = self.trace.losses, Ledger.of(self.trace, self.a)

    def authentic(self):
        """The trace is of this recording, these samples and this engine, and its replay ended where the recording did."""
        meta = self.trace.meta
        if not meta or not meta.get('done'):
            raise SystemExit('the trace is not complete')
        if meta['schema'] != TRACE:
            raise SystemExit(f'the trace is {meta["schema"]}; trace the recording again for {TRACE}')
        now = dict(recordingSha256=sha(self.recording / 'recording.json'), nativeSha256=sha(self.binary), targetsSha256={k: t.digest for k, t in self.a.targets.items()})
        wrong = [k for k, v in now.items() if meta['source'].get(k) != v]
        if wrong:
            raise SystemExit(f'the trace was made from another {", ".join(k.removesuffix("Sha256") for k in wrong)}')
        self.stress = meta.get('stress')
        unchanged = not self.stress or float(self.stress['stiffness']) == 1.
        last = Trace(self.trace.folder).snapshot(meta['next'], exact=True)[1] if not meta['resets'] else b''
        ended = 'sha256:' + hashlib.sha256(last).hexdigest()
        if unchanged and not (meta['replay']['equal'] and meta['replay']['recorded'] == self.command['finalDigest']):
            raise SystemExit("the replay did not end on the recording's digest")
        if not meta['resets'] and ended != (self.command['finalDigest'] if unchanged else meta['replay']['digest']):
            raise SystemExit('the last saved state is not the one the replay ended on')
        if self.live_path:
            self.live = json.loads(Path(self.live_path).read_text())['sandboxSession']
            names = {e.get('episodeId') for e in self.live.get('ends') or []}
            if self.command.get('episodeId') not in names:
                raise SystemExit(f'the session record is of episode {", ".join(map(str, names)) or "none"}, the recording of {self.command.get("episodeId")}')

    def whole(self):
        """No tick and no saved state is missing between the start and the end."""
        meta, ticks = self.trace.meta, self.trace.columns['tick']
        end = meta['next'] if not meta['resets'] else int(ticks[-1])
        if not np.array_equal(ticks, np.arange(1, end + 1)):
            raise SystemExit('the trace has missing or doubled ticks')
        kept = {int(p.stem) for p in (self.trace.folder / 'states').glob('[0-9]*.z')}
        missing = set(range(0, end, int(meta['every']))) - kept
        if missing:
            raise SystemExit(f'the trace has no saved state at tick {min(missing)}')

    def provenance(self):
        """What a comparison needs to know that two scores are of different runs from the same start."""
        c, start = self.command, self.trace.start
        stats = c.get('stats') or {}
        return dict(episodeId=c.get('episodeId'), startedAt=self.recording.name[:15], recordingSha256=self.trace.meta['source']['recordingSha256'],
                    logSha256='sha256:' + hashlib.sha256(json.dumps([[r, q] for r, _, q in c['log']], sort_keys=True).encode()).hexdigest(),
                    finalDigest=c['finalDigest'], sceneDigest=c['sceneDigest'], startSha256='sha256:' + hashlib.sha256(self.trace.snapshot(0, exact=True)[1]).hexdigest(),
                    intactStart=bool((start['owner'] == 0).all() and np.array_equal(start['mask'], self.rest)), traceSchema=self.trace.meta['schema'],
                    endedOnTheRecordedState=not self.stress, stress=self.stress, resets=self.trace.meta['resets'], pausedWallSeconds=stats.get('pausedWallSeconds'),
                    **self.setting(), controller=self.controller())

    def setting(self):
        """The scene without the brain's stiffness, as one digest, and that stiffness: what a mechanics control may change."""
        with open(self.recording / 'scene.pkl', 'rb') as stream:
            inputs = pickle.load(stream)
        young, h = None, hashlib.sha256()
        for r in (inputs[5] or {}).get('regions', ()):
            if r['name'] == 'brain':
                young = [float(x) for x in r['youngPa']]
                r['youngPa'], r['provenanceJson'] = None, None

        def take(x):
            if isinstance(x, dict):
                for k in sorted(x, key=str):
                    h.update(str(k).encode()); take(x[k])
            elif isinstance(x, (list, tuple)):
                h.update(b'[')
                for v in x:
                    take(v)
            elif isinstance(x, np.ndarray):
                h.update(f'{x.dtype}{x.shape}'.encode()); h.update(np.ascontiguousarray(x).tobytes())
            else:
                h.update(repr(x).encode())
        take(list(inputs))
        return dict(brainYoungPa=young, sceneButStiffnessSha256='sha256:' + h.hexdigest())

    def controller(self):
        """What drove the session and through which window, from its record; None without one."""
        if not self.live_path:
            return None
        whole = json.loads(Path(self.live_path).read_text())
        return dict(harnessSha256=whole.get('harnessSha256'), engineModules=whole.get('engineModules'), rendererAssets=whole.get('rendererAssets'), stepping=whole.get('stepping'),
                    fluidLaw=whole.get('fluidLaw'), removalField=whole.get('removalField'), cusaSettings=whole.get('cusaSettings'), size=self.live.get('size'), policySeed=self.live.get('seed'),
                    completed=self.live.get('completed'), excluded=self.live.get('excluded'))

    @property
    def rest(self):
        if not hasattr(self, '_rest'):
            self._rest = np.asarray(self.state(0).world.grid.rest_mask(self.a.cells), np.uint64)
        return self._rest

    def walk(self, ticks, see):
        """``see(state)`` at each of ``ticks``, in order: one world stepped on from the last saved state before the first, and begun
        again only where a later saved state is nearer than the next tick wanted. The state holds while ``see`` runs."""
        ticks = sorted(set(ticks))
        if ticks and self.trace.meta['resets'] and ticks[-1] >= self.trace.meta['resets'][0]:
            raise SystemExit(f'tick {ticks[-1]} lies after a reset of the session at {self.trace.meta["resets"][0]}; nothing after a reset is scored')
        every = int(self.trace.meta['every'])

        def observe(world, now, _result):
            if now == ticks[0]:
                see(self.posed(world, ticks.pop(0)))
            return not ticks or ticks[0] - now > 2 * every
        while ticks:
            self.replay.replay_once(self.recording, detail=False, start=self.trace.snapshot(ticks[0]), observe=observe,
                                    override=f"stiffness-{self.stress['stiffness']!r}" if self.stress else None)

    def grid(self, tick):
        """(mask, owner) of every cell after ``tick``, from the trace's own list of changes."""
        j = self.trace.journal
        end = int(np.searchsorted(j['tick'], tick, side='right'))
        if getattr(self, 'kept', None) is None or self.kept[0] > end:
            self.kept = [0, self.trace.start['mask'].copy(), self.trace.start['owner'].copy()]
        begin, mask, owner = self.kept
        slot = self.a.slot[j['cell'][begin:end]]
        mask[slot], owner[slot] = j['mask'][begin:end], j['owner'][begin:end]       # in order: the last change of a cell stands
        self.kept[0] = end
        return mask, owner

    def attached(self, tick, keys):
        """Which samples are in the grid, in no loose body and joined to the mass, after ``tick``."""
        mask, owner = self.grid(tick)
        slot, sub_ = self.a.slot[keys // 64], keys % 64
        out = ((mask[slot] & BITS[sub_]) != 0) & (owner[slot] == 0)
        if out.any():
            if self.ledger.bonds is None:
                self.ledger.bonds = Bonds(self.a, self.rest, self.a.followed)
            if getattr(self, 'apart', (None,))[0] != self.kept[0]:
                self.apart = self.kept[0], *self.ledger.bonds.loose(mask, owner)[:2]
            loose = dict(zip(self.apart[1].tolist(), self.apart[2].tolist()))
            out &= np.array([not loose.get(int(a), 0) >> int(b) & 1 for a, b in zip(slot, sub_)], bool)
        return out

    def classes(self, tick, keys):
        return self.state(tick).partition(self.ledger).of(keys)

    def state(self, tick):
        found = []
        self.walk([tick], found.append)
        return found[0]

    def posed(self, world, tick):
        """The state of ``world``, its cells checked one by one against the trace's own list of changes."""
        mask, owner = self.grid(tick)
        self.recent = State(world, self.a, self.trace.bodies, tick, owner=owner, last=getattr(self, 'recent', None))
        bodies = np.flatnonzero(owner)
        if not np.array_equal(self.recent.mask, mask) or any(world.grid.owner(int(c)) != b for c, b in zip(self.a.cells[bodies], owner[bodies])):
            raise SystemExit(f'the cells of the state at tick {tick} are not those the trace lists')
        return self.recent

    def lost(self, first, last, laws=None):
        """Samples that left the grid in ticks (first, last], by label name and by the law that took them."""
        t = self.losses
        keep = (t[:, 0] > first) & (t[:, 0] <= last)
        out, by = {}, {}
        for _, _, law, label, n in t[keep]:
            law = LAWS[law] or 'other'
            name = self.a.names[int(label)]
            out[name] = out.get(name, 0) + int(n)
            by.setdefault(law, {})[name] = by.setdefault(law, {}).get(name, 0) + int(n)
        return dict(samples=out, mm3={k: v / 64. for k, v in out.items()}, byLaw=by, totalMm3=sum(out.values()) / 64.)


class Clock:
    """Active seconds at the end of each tick: the engine's own monotonic completion times, less the pauses its command log
    names. Without them the page's receipt times stand in, or ticks over the rate; then ``why`` says so and nothing that
    needs active time is compared. A second past the last known completion has no tick, and a stall is active time."""

    def __init__(self, session):
        self.rate, self.why, self.pauses = float(session.command['rateHz']), [], []
        end = int(session.command['revision'])
        at, self.how = np.full(end + 1, np.nan), 'monotonic completion of each tick, less logged pauses'
        path = Path(session.live_path).with_name('session-trace.json') if session.live_path else None
        page = json.loads(path.read_text()) if path is not None and path.exists() else {}
        rows = [(t['revision'], t['endWall']) for e in (page.get('latency') or {}).get('episodes') or [] if e.get('episodeId') == session.command.get('episodeId')
                for n in e.get('native') or [] for t in n['ticks'] if t.get('endWall') is not None]
        if not rows and page.get('poses'):
            rows = [(p[2], p[0] / 1000.) for p in page['poses'] if p[2] is not None]
            self.how = 'when the page received each state, less logged pauses'
            self.why.append('no completion times: a state was received some time after it was done')
        if rows:
            rows = np.array(rows, float)
            rows = rows[(rows[:, 0] >= 1) & (rows[:, 0] <= end)]
            rows = rows[np.unique(rows[:, 0], return_index=True)[1]]
            at[rows[:, 0].astype(int)] = rows[:, 1]
            at[0] = min(rows[0, 1] - rows[0, 0] / self.rate, 0.) if self.why else 0.
            if (np.diff(rows[:, 1]) < 0).any():
                self.why.append('the tick times run backwards')
            if not self.why and not np.isfinite(at[:int(rows[-1, 0]) + 1]).all():
                self.why.append('ticks without a completion time')
        else:
            at, self.how = np.arange(end + 1) / self.rate, 'ticks over the rate: simulated time'
            self.why.append('no real times in this record')
        self.pause(session, at)
        self.at, self.known = at, np.flatnonzero(np.isfinite(at))

    def pause(self, session, at):
        total = float((session.command.get('stats') or {}).get('pausedWallSeconds') or 0.)
        spans = sorted({int(r) for r, _, c in session.command['log'] if c['command'] == 'pause'})
        if not spans or total <= 0.:
            if total > 0.:
                self.why.append(f'{total:g} s of pause that no command places')
            return
        if any('simulated' in w or 'no real times' in w for w in self.why):
            return          # ticks over the rate hold no pause
        after = [next((t for t in range(r + 1, len(at)) if np.isfinite(at[t])), None) for r in spans]
        before = [next((t for t in range(r, -1, -1) if np.isfinite(at[t])), None) for r in spans]
        took = [total] if len(spans) == 1 else [at[b] - at[a] - (b - a) / self.rate if b else 0. for a, b in zip(before, after)]
        if abs(sum(took) - total) > .05 * len(spans):
            self.why.append('the gaps at the logged pauses do not add up to the time the engine was paused')
        for r, b, seconds in zip(spans, after, took):
            if b:
                at[b:] -= seconds
                self.pauses.append([r, float(seconds)])

    def seconds(self, tick):
        """Active seconds when ``tick`` was done; None when the record does not know."""
        return float(self.at[tick]) if 0 <= tick < len(self.at) and np.isfinite(self.at[tick]) else None

    def tick(self, seconds):
        """The last tick known to be done at that second; None past the last known one."""
        done = self.at[self.known]
        return int(self.known[np.searchsorted(done, seconds + 1e-9, side='right') - 1]) if seconds <= done[-1] + 1e-9 and seconds >= done[0] - 1e-9 else None

    def slack(self, tick):
        """How many ticks later than ``tick`` the last completed one may have been at a boundary put there."""
        later = self.known[self.known > tick]
        return int(later[0] - tick) if len(later) else None

    def spent(self, first, last):
        """Active seconds of each tick in (first, last]."""
        at = np.interp(np.arange(first, last + 1), self.known, self.at[self.known])
        return np.diff(at)


def runs(flags):
    edges = np.flatnonzero(np.diff(np.r_[False, flags, False].astype(int)))
    return list(zip(edges[::2], edges[1::2]))


def orders(session, hand):
    """What was asked of a hand: (tick it was applied at, tick it ended, goal), from the engine's log of the person's commands."""
    slot, out, end = ('left', 'right')[hand], [], int(session.trace.columns['tick'][-1])
    for revision, _, c in session.command['log']:
        of = (c.get('goal') or c).get('slot')
        if c['command'] in ('stop', 'reset', 'pause') or (c['command'] in ('setGoal', 'cancelGoal') and of in (slot, None)):
            if out and out[-1][1] is None:
                out[-1][1] = min(int(revision), end)
            if c['command'] == 'setGoal':
                out.append([int(revision), None, c['goal']])
    if out and out[-1][1] is None:
        out[-1][1] = end
    return out


def asked(session, hand, begin, goal):
    """(the wanted displacement or velocity, whether a turn is wanted) of one order; (None, ...) when it is no movement."""
    row = max(begin - 1, 0)
    c = session.trace.columns
    if goal['kind'] == 'steer':
        return np.asarray(goal.get('velocityMmPerSecond') or (0., 0., 0.), float), False       # a steer never turns; its degrees are a speed limit
    if goal['kind'] == 'move':
        pose = goal['pose']
        turn = 2 * math.degrees(math.acos(min(1., abs(float(np.dot(unit(pose['quaternion']), unit(c['quaternion'][row, hand])))))))
        return np.asarray(pose['position'], float) - c['position'][row, hand], turn > .5
    return None, False


def feeds(session, target, first, last, line):
    """The unpowered attempts of the aspirator at a target in ticks (first, last].

    One begins at the first order that sends it forward (within 45 degrees of the line to the target) and ends at an order that
    sends it back or aside, at an exchange or release, at power, or with the window. An attempt that never moved counts."""
    c, tools = session.trace.columns, np.array(session.trace.tools)
    line, k, out = unit(line), list(session.a.targets).index(target.name), []
    for hand in (0, 1):
        cusa = (tools[c['instrument'][:, hand]] == 'cusa') & c['inserted'][:, hand]
        begin, pushing, wanted = None, None, None

        def close(end, why, hand=hand):
            nonlocal begin
            if begin is not None and end > begin:
                out.append(feed(session, target, k, hand, begin, end, line, pushing, wanted, why))
            begin = None
        for start, stop, goal in orders(session, hand):
            if start >= last or stop <= first:
                continue
            way, _ = asked(session, hand, start, goal)
            size = 0. if way is None else float(np.linalg.norm(way))
            start = max(start, first)
            if way is None and goal['kind'] != 'apply':
                close(start, goal['kind'])
            elif goal['kind'] == 'apply' or goal.get('apply'):
                close(start, 'power')
            elif size > 1e-6:
                if way @ line >= math.cos(math.radians(45)) * size:
                    if begin is None and cusa[start] and not c['active'][start, hand]:
                        begin, pushing, wanted = start, np.zeros(len(cusa), bool), way / size
                    if begin is not None:
                        pushing[start:min(stop, last)] = True
                else:
                    close(start, 'withdrawal' if way @ line < 0 else 'redirection')
            if begin is not None:       # power or an exchange inside an order
                other = np.flatnonzero(c['active'][begin:min(stop, last), hand] | ~cusa[begin:min(stop, last)])
                if len(other):
                    close(begin + int(other[0]), 'power' if c['active'][begin + int(other[0]), hand] else 'exchange')
        close(last, 'end of the window')
    return sorted(out, key=lambda f: f['ticks'][0])


def feed(session, target, k, hand, begin, end, line, pushing, wanted, ended):
    """One attempt over ticks (begin, end]: the line asked for and kept, reach on it and off it, and the stop."""
    c, clock, span = session.trace.columns, session.clock, slice(begin, end)
    p, q = c['position'][span, hand], c['quaternion'][span, hand]
    axis = np.array([matrix(x)[:, 2] for x in q])
    angle = np.degrees(np.arccos(np.clip(axis @ line, -1, 1)))
    d = p - target.point
    along = d @ line
    aside = np.linalg.norm(d - along[:, None] * line, axis=1)
    on = (angle <= 5.) & (aside <= 1.)
    gap = c['gap'][span, hand, k]
    near = int(np.nanargmin(gap)) if np.isfinite(gap).any() else None
    got = reach_runs(session, hand, k, begin, end)
    straight = [r[2] for r in got if on[r[0] - begin:r[1] - begin].all()]
    row = dict(hand=('left', 'right')[hand], ticks=[int(begin) + 1, int(end)], activeSeconds=float(clock.spent(begin, end).sum()), endedBy=ended, gapErrorMm=.01,
               askedOffLineDeg=float(math.degrees(math.acos(min(1., float(wanted @ line))))), advancedMm=float(max(along.max() - along[0], 0.)),
               axisOffDeg=[float(angle.min()), float(angle.max())], asideMm=[float(aside.min()), float(aside.max())], aligned=bool(on[0]), straight=bool(on.all()),
               shortOfPlaceMm=float(-along.max()), minGapMm=float(gap[near]) if near is not None else None, minGapTick=int(c['tick'][begin + near]) if near is not None else None,
               reached=said(straight), reachedTick=next((int(c['tick'][r[0]]) for r in got if r[2]), None),
               reachedOffTheLine=said(r[2] for r in got if not on[r[0] - begin:r[1] - begin].all()))
    if not on[0]:
        row.update(reached=None, reason='failed alignment: the tool was not on the line when the feed began, so reach on that line was not tried')
    elif near is None:
        row.update(reached=None, reason='no sample of the target was still attached')
    row['stop'] = stop(session, hand, begin, end, along, line, pushing)
    return row


def stop(session, hand, begin, end, along, line, pushing):
    """The first half active second in which the tool was sent forward, gained no more than 0.25 mm and was pressed back all along."""
    c, when = session.trace.columns, np.r_[0., np.cumsum(session.clock.spent(begin, end))]
    back = -np.stack([c[f][begin:end, hand] @ line for f in ('contactN', 'softN')]).astype(float)
    back = np.nan_to_num(back).max(0)       # one reaction at a time: the total may hold the soft one already
    for i in range(end - begin):
        j = int(np.searchsorted(when, when[i] + STOP_S - 1e-9))
        if j > end - begin:
            break
        window = slice(i, j)
        if pushing[begin + i:begin + j].all() and along[window].max() - along[i] <= .25 and (back[window] >= HOLD_N).all():
            return dict(stop_row(session, hand, begin + i, begin + j - 1, float(back[window].max())), afterSeconds=float(when[j]))
    return None


def stop_row(session, hand, a, b, force):
    """What the engine says held a hand over rows a..b, and what the independent distance finds in the last of them. Where the
    two do not name one part on one kind of thing the pair is UNKNOWN, and both answers stand."""
    from resectionlab.surgical_state_stream import STOP_BODIES
    c = session.trace.columns
    codes, ends = c['stopBodies'][a:b + 1, hand], ('tip', 'shaft', 'tip', 'shaft')
    seen = {f'{ends[k]} on {STOP_BODIES[int(v)]}': int((codes[:, k] == v).sum()) for k in range(4) for v in np.unique(codes[:, k]) if v > 0}
    last = [(ends[k], STOP_BODIES[int(v)]) for k, v in enumerate(codes[-1]) if v > 0]
    tick = int(c['tick'][b])
    state = session.state(tick)
    tool = next((t for t in state.instruments if t.slot == ('left', 'right')[hand]), None)
    row = checked(solid_contacts(state, tool) if tool else {})
    stiff = c['stiffN'][b, hand]
    agree = not last and not (row['limiting'] and row['limitingIsStiff']) or bool(last) and any(same_thing(part, what, t) for part, what in last for t in row['touching'])
    return dict(fromTick=int(c['tick'][a]), tick=tick, opposingN=force, stiffForceN=float(stiff) if np.isfinite(stiff) else None, engineTicks=seen, engineAtTick=[f'{p} on {w}' for p, w in last],
                **{**row, 'limiting': row['limiting'] if agree else 'UNKNOWN: the engine and the distance name different things', 'nearestByDistance': row['limiting']})


def same_thing(part, what, contact):
    """Whether the engine's stop (part, body) and one touching row of ``checked`` are one contact. The engine's tip is the first
    millimetres of the tool, so its parts are compared as working end or not only where the names differ."""
    names = dict(bone=('Bone', 'Skull', 'Diploe'), dura=('Dura',), foldedDura=('folded Dura',), foldedScalp=('folded Scalp', 'folded Subcutaneous', 'folded Other'), vein=('Vein',), artery=('Artery',),
                 vessel=('Vessel',), scalp=('Scalp', 'Subcutaneous', 'Other head'), looseBody=('loose',), tissue=('Cerebral', 'Deep', 'Cerebellum', 'Brainstem', 'Tumour'))
    of = contact['what']
    if what in ('otherInstrument', 'placedInstrument'):
        return of.split()[0] in contact['tools'] and part == contact['part']
    return any(of.startswith(n) for n in names.get(what, ())) and (part == contact['part'] or {part, contact['part']} == {'shaft', 'handle'})


def checked(found, soft=('Cerebral cortex', 'Cerebral white matter', 'Deep gray matter', 'Cerebellum', 'Brainstem', 'Tumour rim')):
    """``solid_contacts`` as rows, nearest first, and the pair that limits the tool: the nearest thing it touches among
    what does not give way (bone, dura, vessels, scalp, another tool), or else the nearest tissue it touches. By distance
    alone: near is not pressed, so a stop is named only together with the engine's force (``stop_row``)."""
    rows = [dict(what=w, part=p, gapMm=g, pointRasMm=at, centreGapMm=m, centrePointRasMm=there, yields=w in soft)
            for (w, p), (g, at, m, there) in sorted(found.items(), key=lambda x: (x[1][2], x[0]))]
    touching = [r for r in rows if r['centreGapMm'] <= TOUCH_MM]
    first = [r for r in touching if not r['yields']] or touching
    tied = [f"{r['part']} on {r['what']}" for r in first if r['centreGapMm'] - first[0]['centreGapMm'] < .05]
    return dict(independent=rows[:12], limiting=('mixed: ' if len(tied) > 1 else '') + ', '.join(tied) if tied else None, limitingIsStiff=bool(first) and not first[0]['yields'],
                touching=[dict(what=r['what'], part=r['part'], tools=('cusa', 'brain_retractor', 'frazier_suction')) for r in touching])


def hold_rows(session):
    """Every span in which a hand holds tissue with the blade: load, pose, and what it moved against the state before entry."""
    c, trace_ = session.trace.columns, session.trace
    out = []
    for hand in (0, 1):
        tool = np.array([trace_.tools[i] for i in c['instrument'][:, hand]])
        held = np.array([bool(trace_.tools[i]) for i in c['holding'][:, hand]]) & (tool == BLADE) & c['inserted'][:, hand]
        for a, b in runs(held):
            if session.clock.spent(a, b).sum() < REACH_S - 1e-9:
                continue
            entry = a
            while entry > 0 and tool[entry - 1] == BLADE and c['inserted'][entry - 1, hand]:
                entry -= 1
            load = np.linalg.norm(c['softN'][a:b, hand], axis=1)
            out.append(dict(hand=('left', 'right')[hand], released=b < len(held), ticks=[int(c['tick'][a]), int(c['tick'][b - 1])], enteredTick=int(c['tick'][entry]),
                            loadN=dict(median=float(np.median(load)), min=float(load.min()), max=float(load.max()), first=float(load[0]), last=float(load[-1])),
                            bladeMovedMm=float(np.linalg.norm(c['position'][a:b, hand] - c['position'][a, hand], axis=1).max())))
    return out


def retraction(session, hold):
    """How far the tissue near the held blade lies from where it lay before the blade came in, at the middle of the hold."""
    tick = (hold['ticks'][0] + hold['ticks'][1]) // 2
    now, before = session.state(tick), session.state(max(hold['enteredTick'] - 1, 0))
    tool = next((t for t in now.instruments if t.name == BLADE and t.slot in (hold['hand'], 'placed')), None)
    if tool is None:
        return dict(tick=tick, reason='the blade is not in this state')
    slots = now.near(*tool.world(np.array([[0., 0., 0.], [0., 0., -6.]])), 5., (7, 8, 9, 10, 11, 12))
    slot, sub = now.samples(slots[now.owner[slots] == 0])
    points = now.posed(slot, sub)
    q = tool.local(points)
    near = (tool.gap(q) <= 1.) & (q[:, 2] > -6.)
    out = dict(tick=tick, againstTick=before.tick, tissueWithinMm=1., samples=int(near.sum()), resolutionMm=.25, **checked(solid_contacts(now, tool)))
    if near.any():
        moved = np.linalg.norm(points[near] - before.posed(slot[near], sub[near]), axis=1)
        out.update(movedMm=dict(median=float(np.median(moved)), max=float(moved.max())))
    return out


def engaged(session, hand, first, last, name=BLADE):
    """Rows in (first, last] in which ``hand``'s blade really holds tissue: left in place or gripping, in the head, loaded."""
    c, tools, span = session.trace.columns, np.array(session.trace.tools), slice(first, last)
    return (tools[c['instrument'][span, hand]] == name) & c['inserted'][span, hand] & (tools[c['holding'][span, hand]] != '') & (np.linalg.norm(c['softN'][span, hand], axis=1) >= HOLD_N)


def unstopped(session, first, last):
    """Rows in which the engine names nothing stiff and no other instrument against either tool. A stop named without a force
    counts as a stop: how hard it is, the record does not say."""
    c, span = session.trace.columns, slice(first, last)
    return ~((np.nan_to_num(c['stopN'][span]) > 0) | (np.nan_to_num(c['stiffN'][span]) > 0) | (c['stopBodies'][span] != 0).any(2)).any(1)


def dwell(session, target, hand, view, first, last, allowed):
    """Rows (first, last] of ``hand``'s aspirator on the target, and the 5 degree bin of its axis in each: signed yaw and pitch
    about the view, four half-bin offsets. Returns {offset: [(bin, from, to)]} of stays of 0.25 active seconds and the rows."""
    c, spent, span = session.trace.columns, session.clock.spent(first, last), slice(first, last)
    k = list(session.a.targets).index(target.name)
    good = np.zeros(last - first, bool)
    for a, b, v in reach_runs(session, hand, k, first, last):
        good[a - first:b - first] = v is True
    good &= allowed & c['inserted'][span, hand]
    axis = np.array([matrix(q)[:, 2] for q in c['quaternion'][span, hand]]).reshape(-1, 3)
    angles = np.degrees(np.stack([np.arctan2(axis @ view.r, axis @ view.f), np.arctan2(axis @ view.u, axis @ view.f)], 1))
    out = {}
    for shift in ((0, 0), (2.5, 0), (0, 2.5), (2.5, 2.5)):
        cells, stays = np.floor((angles + 2.5 + shift) / 5.).astype(int), []
        for a, b in runs(good):
            cut = [a, *(a + 1 + np.flatnonzero((cells[a + 1:b] != cells[a:b - 1]).any(1))).tolist(), b]
            stays += [(','.join(map(str, cells[i] * 5)), first + i, first + j) for i, j in zip(cut, cut[1:]) if spent[i:j].sum() >= REACH_S - 1e-9]
        out[f'{shift[0]},{shift[1]}'] = stays
    return out, good


def room(session, target, view, spans, held):
    """Directions of the aspirator reached at the target in ``spans`` of ticks: beside a hand that really holds tissue with a
    loaded blade, or (``held`` False) alone. Only stays of 0.25 active seconds in one bin by one hand count, also as seconds."""
    c, tools, clock = session.trace.columns, np.array(session.trace.tools), session.clock
    near, tried, shares, lost = 0., 0., {}, 0.
    k = list(session.a.targets).index(target.name)
    for first, last in spans:
        spent, span = clock.spent(first, last), slice(first, last)
        for hand in (0, 1):
            cutter = (tools[c['instrument'][span, hand]] == 'cusa') & c['inserted'][span, hand]
            if held:
                beside = engaged(session, 1 - hand, first, last)
            else:
                beside = ~((tools[c['instrument'][span, 1 - hand]] == BLADE) & c['inserted'][span, 1 - hand]) & ~c['active'][span, hand]
            free = unstopped(session, first, last)
            tried += float(spent[cutter & beside].sum())
            near += float(spent[cutter & beside & (np.nan_to_num(c['gap'][span, hand, k], nan=99.) <= 2.)].sum())
            lost += float(spent[dwell(session, target, hand, view, first, last, cutter & beside & ~free)[1]].sum())
            for offset, stays in dwell(session, target, hand, view, first, last, cutter & beside & free)[0].items():
                each = shares.setdefault(offset, {})
                for key, a, b in stays:
                    each[key] = each.get(key, 0.) + float(clock.spent(a, b).sum())
    base = shares.get('0,0', {})
    counts = [len(v) for v in shares.values()] or [0]
    return dict(directions=len(base) if near else None, range=[min(counts), max(counts)] if near else None, binsYawPitchDeg=base, qualifyingSeconds=sum(base.values()),
                secondsOnTargetAgainstAStop=lost, opportunitySeconds=tried, secondsWithin2mm=near, attempted=near > 0,
                **({} if near else {'reason': 'the aspirator was never within 2 mm of the target under these conditions: not tried'}))


def bins_between(solo, held):
    """Bins the blade cost and gave, against the unpowered recheck alone; unequal time to look for them is said beside it."""
    a, b = set(solo['binsYawPitchDeg']), set(held['binsYawPitchDeg'])
    return dict(lost=sorted(a - b), gained=sorted(b - a), kept=sorted(a & b), soloSeconds=solo['opportunitySeconds'], heldSeconds=held['opportunitySeconds'],
                comparable=solo['directions'] is not None and held['directions'] is not None)


def bed(session, state, start, camera, chosen, axis, start_position):
    """The bed of the hole as the driver's rule reads it, on engine geometry: cut faces more than 2 mm behind the uncut
    surface along the same line of sight, the retractor masked, in the driver's own window of the working view."""
    C, F, U = (np.asarray(camera[k], float) for k in ('position', 'forward', 'up'))
    rect = camera['rect']
    k = (rect[3] - rect[1]) / 2 / math.tan(math.radians(camera['fov'] / 2))
    middle = ((rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2)
    surface_point = np.asarray(start_position, float) + 4. * np.asarray(axis)
    scale = k / float((surface_point - C) @ F)
    mx, my = chosen['x'], chosen['y'] - 4 * scale
    step = max(3, round(.55 * scale))
    q = 2. if scale < 25 else 2.8
    view = View(C, F, U, 14.5 * step, q, scale=k, principal=(mx - middle[0], middle[1] - my))
    half = 14.5 * step / scale * math.sqrt(2) + 2.
    reach_from = C + (view.r * view.principal[0] + view.u * view.principal[1]) / k * (float((surface_point - C) @ F))
    out = {}
    shots = {}
    for key, s in (('start', start), ('now', state)):
        # the cone of sight at the field, as a cylinder round its middle ray
        v = View(C, F, U, 14.5 * step, q, scale=k, principal=view.principal)
        line = unit(reach_from + float((surface_point - C) @ F) * F - C)
        target = C + line * float(np.linalg.norm(surface_point - C))
        slots = s.near(target - 45. * line, target + 25. * line, half)
        corners, slot, sub, cut = surface(s, slots)
        depth, face, _ = raster(v, corners)
        is_cut = np.zeros(len(face), bool)
        is_cut[face >= 0] = (cut & ~np.isin(s.owner[slot], s.flaps))[face[face >= 0]]      # the edge of a flap is no bed
        masked = {}
        origins, direction = v.lattice()
        for tool in s.instruments:
            masked[tool.name] = tool.rays(origins, direction) < depth
        shots[key] = depth, is_cut, masked
    (was, _, _), (now, is_cut, masked) = shots['start'], shots['now']
    stretch = np.linalg.norm(view.lattice()[1], axis=1)      # depth along the ray, as the driver measures it
    with np.errstate(invalid='ignore'):
        deep = is_cut & np.isfinite(was) & np.isfinite(now) & ((now - was) * stretch > 2.)
    pixel = (q / scale) ** 2
    blade = masked.get(BLADE, np.zeros(len(deep), bool))
    every = np.any(list(masked.values()), 0) if masked else np.zeros(len(deep), bool)
    grid = max(1, int(round(step / q)))
    coarse = [float((deep & ~blade).reshape(view.side, view.side)[a::grid, b::grid].sum() * (grid * q / scale) ** 2) for a in range(grid) for b in range(grid)]
    out.update(engineMm2=float((deep & ~blade).sum() * pixel), engineUnderToolsMm2=float((deep & ~every).sum() * pixel), pixelMm=q / scale,
               driverGridMm=step / scale, engineOnDriverGridMm2=[min(coarse), max(coarse)])
    return out


def app_beds(session):
    """The app's own readings of the bed, each with the last state the page had received at that page time."""
    path = Path(session.live_path).with_name('session-trace.json') if session.live_path else None
    rows = (session.live or {}).get('bedInView') or []
    if not rows or path is None or not path.exists():
        return []
    raw = json.loads(path.read_text())['poses']
    at, tick = np.array([p[0] for p in raw], float), np.array([p[2] or 0 for p in raw])
    return [dict(label=r['label'], tick=int(tick[max(0, np.searchsorted(at, r['at'], side='right') - 1)]), appMm2=float(r['bedMm2'])) for r in rows]


def material(session, state, target):
    """The six classes of a target's original samples, each by its identity, checked against the grid's own bits."""
    part = state.partition(session.ledger)
    code, present = part.of(target.key)
    counts = {c: int((code == i).sum()) for i, c in enumerate(CLASSES)}
    wrong = part.recount(state.slot[target.cells], target.masks)
    out = dict(original=len(code), samples=counts, mm3={k: v / 64. for k, v in counts.items()}, fraction={k: v / len(code) for k, v in counts.items()},
               presentInGrid=int(present.sum()), balance=sum(counts.values()) == len(code) and not any(wrong.values()), recount=wrong,
               classOfSample=''.join('ALDSTU'[c] for c in code))
    mine = np.isin(part.keys, target.key) & (part.fates == CLASSES.index('unresolved'))
    out['unresolvedCauses'] = {part.ledger.causes[c]: int(n) for c, n in zip(*np.unique(part.causes[mine], return_counts=True))}
    out['residual'] = {}
    for name, codes in (('inside', (0, 1)), ('attached', (0,)), ('loose', (1,)), ('inTransit', (4,))):
        here = np.flatnonzero(present & np.isin(code, codes))
        row = dict(samples=len(here), mm3=len(here) / 64., fraction=len(here) / len(code))
        if len(here):
            p = state.posed(state.slot[target.cell[here]], target.sub[here])
            row.update(centreRasMm=p.mean(0), lowRasMm=p.min(0), highRasMm=p.max(0), movedMm=float(np.linalg.norm(p - target.rest[here], axis=1).mean()),
                       farthestFromPlaceMm=float(np.linalg.norm(p - target.point, axis=1).max()))
        out['residual'][name] = row
    return out


def whole_lesion(session, state, label=12):
    """The same six classes for every sample of the whole original lesion: its own panel, never pooled with a target."""
    a, part = session.a, state.partition(session.ledger)
    mine = np.flatnonzero(a.labels[a.cells] == label)
    rest = np.asarray(state.world.grid.rest_mask(a.cells[mine]), np.uint64)
    counts = {c: int(n) for c, n in zip(CLASSES, part.label(label))}
    wrong, original = part.recount(mine, rest), int(popcount(rest).sum())
    return dict(original=original, samples=counts, mm3={k: v / 64. for k, v in counts.items()}, fraction={k: v / max(original, 1) for k, v in counts.items()},
                balance=sum(counts.values()) == original and not any(wrong.values()), recount=wrong, goneBeforeTheRecording=int(part.before(a.labels[a.cells] == label).sum()))


COLUMNS_OF_MATERIAL = dict(attachedInside='attached inside', looseInside='loose inside', inTransit='in the jaws or across the rim', deliveredOutside='outside', aspiratedOut='aspirated', unresolved='unresolved')


def by_tissue(session, state):
    """Where the matter of every tissue is, by identity: each sample the recording began with in one class. What was gone before
    it began stands apart. A piece that came apart without being made a body is looked for only in the followed regions
    (``Anatomy.followed``); elsewhere what no body owns reads as attached, and the row says so."""
    a, part = session.a, state.partition(session.ledger)
    of, rest, rows = a.labels[a.cells], np.asarray(state.world.grid.rest_mask(a.cells), np.uint64), {}
    for label in np.unique(of).tolist():
        mine = of == label
        slots = np.flatnonzero(mine)
        counts, gone = part.label(label), int(part.before(mine).sum())
        counts[CLASSES.index('unresolved')] -= gone
        wrong, whole = part.recount(slots, rest[slots]), int(popcount(rest[slots]).sum()) - gone
        lost = (part.fates == CLASSES.index('unresolved')) & (a.labels[part.keys // 64] == label)
        rows[a.names[label]] = dict(label=label, samplesAtTheStart=whole, goneBeforeTheRecording=gone, samples={k: int(n) for k, n in zip(CLASSES, counts)},
                                    mm3={k: int(n) / 64. for k, n in zip(CLASSES, counts)}, balance=int(counts.sum()) == whole and not any(wrong.values()), recount=wrong,
                                    unresolvedCauses={part.ledger.causes[c]: int(n) for c, n in zip(*np.unique(part.causes[lost], return_counts=True))},
                                    loosePiecesLookedFor=bool(np.isin(a.group[slots], list(a.followed)).all()))
    return dict(tick=int(state.tick), tissues=rows, balance=all(r['balance'] for r in rows.values()), pieces=sorted(part.pieces, key=lambda r: -r['samples']))


def carried(session):
    """Every time matter left by a tool that carries, in order: a piece held, by whom and from when to when, and whether all of it
    was outside when it was let go; and every extraction, which the engine grants only a whole piece past one side of all
    that is left of the head, and which takes it off the grid: it cannot come back."""
    c, a, out = session.trace.columns, session.a, []
    for hand, side in enumerate(('left', 'right')):
        body = c['heldBody'][:, hand]
        cut = np.r_[0, np.flatnonzero(np.diff(body)) + 1, len(body)]
        for i, j in zip(cut, cut[1:]):
            if i < j and body[i] > 0:
                known_ = session.trace.bodies.get(int(body[i])) or {}
                out.append(dict(hand=side, instrument=session.trace.tools[c['instrument'][i, hand]], body=int(body[i]), ticks=[int(c['tick'][i]), int(c['tick'][j - 1])], stillHeld=bool(j == len(body)),
                                wholeOutsideWhenLetGo=None if j == len(body) else {1: True, 0: False}.get(int(c['heldOutside'][j - 1, hand])),
                                mm3ByTissue={a.names[int(l)]: n / 64. for l, n in (known_.get('byLabel') or {}).items()}))
    loss = session.losses[session.losses[:, 2] == LAWS.index('extract')]
    for tick, hand in sorted({(int(t), int(h)) for t, h in loss[:, :2]}):
        rows = loss[(loss[:, 0] == tick) & (loss[:, 1] == hand)]
        out.append(dict(hand=('left', 'right')[hand], extractedAtTick=tick, mm3ByTissue={a.names[int(l)]: int(n) / 64. for l, n in rows[:, 3:]}))
    return sorted(out, key=lambda r: r.get('extractedAtTick') or r['ticks'][0])


def material_table(args):
    """The material of a session at chosen ticks, tissue by tissue, with no t0, view or comparison: a raw ledger."""
    case = json.loads(Path(args.case).read_text())
    session = Session(args.recording, args.trace, case)
    end = int(session.trace.columns['tick'][-1])
    out = dict(schema='resectionlab.session-material.v1', source=session.trace.meta['source'], provenance=session.provenance(), columns=COLUMNS_OF_MATERIAL, moments=[], carried=carried(session),
               undecidedTicks=[int(t) for t in session.ledger.undecided], what='original samples by identity; a raw ledger of one recording, not a score')
    session.walk(sorted({min(t, end) for t in args.at}) or [0, end], lambda state: out['moments'].append(by_tissue(session, state)))
    write(args.out, out)
    for m in out['moments']:
        print(f"\ntick {m['tick']}, mm3{'' if m['balance'] else ' - DOES NOT ADD UP'}\n| tissue | " + ' | '.join(COLUMNS_OF_MATERIAL.values()) + ' | at the start |\n' + '| --- ' * (len(COLUMNS_OF_MATERIAL) + 2) + '|')
        for name, r in m['tissues'].items():
            if any(n for k, n in r['samples'].items() if k != 'attachedInside') or r['label'] in (7, 8, 12):
                print(f'| {name} | ' + ' | '.join(f"{r['mm3'][k]:.6g}" for k in COLUMNS_OF_MATERIAL) + f" | {r['samplesAtTheStart'] / 64.:.6g} |")
    return 0 if all(m['balance'] for m in out['moments']) else 1


def moment(session, state, start, route, case, live, clock, fine=True):
    """Every score of one state."""
    a = session.a
    row = dict(tick=int(state.tick), activeSeconds=clock.seconds(state.tick), targets={}, hands=[])
    for name, target in a.targets.items():
        row['targets'][name] = dict(material=material(session, state, target),
                                    views={k: visibility(state, target, v, case.get('diskRadiusMm', 3.), session.ledger, fine) for k, v in views_of(session, target, route).items()})
    i = session.trace.at(state.tick)
    c = session.trace.columns
    for tool in state.instruments:
        hand = {'left': 0, 'right': 1}.get(tool.slot)
        entry = dict(hand=tool.slot, instrument=tool.name, tipRasMm=tool.position, **checked(solid_contacts(state, tool)))
        if hand is not None and state.tick:
            entry.update(softN=float(np.linalg.norm(c['softN'][i, hand])), stopN=float(c['stopN'][i, hand]), stiffForceN=float(c['stiffN'][i, hand]),
                         stopBodies=c['stopBodies'][i, hand])
        row['hands'].append(entry)
    camera = (live or {}).get('holdCamera')
    sites = (live or {}).get('sites') or []
    chosen = next((s['chosen'] for s in sites if 'chosen' in s), None)
    pose = next((s['A0'] for s in sites if 'A0' in s), None)
    if camera and chosen and pose:
        row['bed'] = bed(session, state, start, camera, chosen, matrix(pose['quaternion'])[:, 2], pose['position'])
    else:
        row['bed'] = dict(engineMm2=None, reason='the session record has no working camera')
    return row


def score(args):
    case = json.loads(Path(args.case).read_text())
    session = Session(args.recording, args.trace, case, args.session)
    a, c, live = session.a, session.trace.columns, session.live
    clock = session.clock = Clock(session)
    route = case.get('routes', {}).get(args.route) if args.route else None
    if args.route and route is None:
        raise SystemExit(f'the case has no route {args.route}')
    start = session.state(0)
    end = int(c['tick'][-1])
    t0, windows, after = args.t0_tick, case.get('windowsActiveSeconds', {}), 0.
    parent = None
    if args.start_of:           # a repeat that began at a state another session was scored at
        path, _, name = args.start_of.rpartition('=')
        parent = json.loads(Path(path).read_text())
        if session.provenance()['startSha256'] != (parent['moments'].get(name) or {}).get('stateSha256'):
            raise SystemExit(f'this recording does not begin at the state {name} of {path}')
        t0, after = 0, {'t0': 0., **case.get('momentsActiveSeconds', {})}[name]
    at = {}
    reserved = {'t0', 'beforeLoad', 'underLoad', 'onRelease', 'inspection', *case.get('momentsActiveSeconds', {})}
    for m in args.moment:
        name, _, tick = m.partition('=')
        if name in reserved:
            raise SystemExit(f'{name} is set by the schedule, not by hand')
        at[name] = clock.tick(float(tick[:-1])) if tick.endswith('s') else int(tick)
        if at[name] is None:
            raise SystemExit(f'{name}: the record knows no state at that time')
    if t0 is not None:
        base = None if clock.seconds(t0) is None else clock.seconds(t0) - after
        if base is None:
            raise SystemExit('the record does not know when the t0 tick was done')
        if not after:
            at['t0'] = t0
        for name, second in case.get('momentsActiveSeconds', {}).items():
            if clock.tick(base + second) is not None:       # a time the session did not reach has no state
                at[name] = clock.tick(base + second)
        if args.equal_total is not None and clock.tick(args.equal_total) is not None:
            at['equalTotalTime'] = clock.tick(args.equal_total)
    limit = at.get('equalEffort', end)        # nothing after it enters a comparison
    out_holds = hold_rows(session)
    if out_holds:
        span = [known(clock, base + s, end) for s in windows[case['decisiveWindow']]['seconds']] if t0 is not None and case.get('decisiveWindow') in windows else [0, end]
        inside = [(max(h['ticks'][0], span[0] + 1), min(h['ticks'][1], span[1]), h) for h in out_holds if h['ticks'][0] <= span[1] and h['ticks'][1] > span[0]]
        if inside:
            a_, b_, h = max(inside, key=lambda x: x[1] - x[0])          # the longest hold inside the window, cut to it
            at.update(beforeLoad=max(h['enteredTick'] - 1, 0), underLoad=(a_ + b_) // 2)
            h['chosen'] = [a_, b_]
            let_go = clock.tick(clock.seconds(h['ticks'][1]) + 1.) if h['released'] and clock.seconds(h['ticks'][1]) is not None else None
            if let_go is not None and (t0 is None or let_go <= limit):
                at['onRelease'] = let_go             # one second after it was really let go; without that there is no such moment
    at.setdefault('inspection', end)
    apps = app_beds(session)
    out = dict(schema='resectionlab.session-score.v1', route=args.route, t0Tick=t0, endTick=end, source=dict(
        **session.trace.meta['source'], scorerSha256=sha(__file__), scoringNativeSha256=sha(session.binary)), replay=session.trace.meta['replay'],
        resets=session.trace.meta['resets'], stress=session.stress, provenance=session.provenance(), clock=dict(how=clock.how, notComparable=clock.why, rateHz=clock.rate, pauses=clock.pauses, lastKnownTick=int(clock.known[-1]), endSeconds=clock.seconds(end)), moments={}, notes=[])
    if session.stress:
        out['notes'].append(STRESS + 'brain stiffness scaled, the recorded commands driven again (open loop: no one reacts to what differs)')
    if out['resets']:
        out['notes'].append('the session was reset: a comparison across the reset is not valid')

    get = session.state
    for name, tick in sorted(at.items(), key=lambda x: x[1]):
        began = time.time()
        state = get(tick)
        row = moment(session, state, start, route, case, live, clock, fine=not args.quick)
        row['wholeLesion'], row['material'] = whole_lesion(session, state), by_tissue(session, state)
        row['lossBefore'], row['exitsBefore'], row['stateSha256'] = session.lost(0, tick), exits(session, 0, tick), state_sha(state)
        out['moments'][name] = row
        print(name, tick, f'{time.time() - began:.1f} s', flush=True)
    out['bedReadings'] = []
    for r in apps:
        row = dict(r)
        if live.get('holdCamera'):
            sites = live['sites']
            chosen, pose = next(s['chosen'] for s in sites if 'chosen' in s), next(s['A0'] for s in sites if 'A0' in s)
            row.update(bed(session, get(min(r['tick'], end)), start, live['holdCamera'], chosen, matrix(pose['quaternion'])[:, 2], pose['position']))
            row['appMinusEngineMm2'] = row['appMm2'] - row['engineMm2']
        out['bedReadings'].append(row)
    if route and t0 is not None:
        out['opening'] = opening_report(session, get(t0), route, clock, t0)
        review = json.loads(Path(args.t0_review).read_text()) if args.t0_review else None
        out['t0'] = parent['t0'] if parent else check_t0(session, t0, unit(route['inwardNormal'] if 'inwardNormal' in route else -np.asarray(route['outwardNormal'], float)), np.asarray(route['boneCentreRasMm'], float), review)
    out['holds'] = out_holds
    for h in out['holds']:
        h['tissue'] = retraction(session, h)
    if route and t0 is not None:
        out['windows'], solo = {}, None
        for name, w in windows.items():
            target = a.targets[w['target']]
            first, last = (known(clock, base + s, end) for s in w['seconds'])
            if first >= last:
                out['windows'][name] = dict(target=w['target'], complete=False, reason='the session ended before this window')
                continue
            line = target.point - np.asarray(route['boneCentreRasMm'], float)
            entry = dict(target=w['target'], ticks=[first, last], complete=clock.tick(base + w['seconds'][1]) is not None, removed=session.lost(first, last), exits=exits(session, first, last), **hand_time(session, first, last))
            if w.get('feeds'):
                entry['feeds'] = feeds(session, target, first, last, line)
                entry['firstFeed'] = entry['feeds'][0] if entry['feeds'] else None
            if w.get('room') == 'solo':         # the straight unpowered recheck, not the whole minute of access work
                spans = [(f['ticks'][0] - 1, f['ticks'][1]) for f in entry.get('feeds', []) if f['straight']]
                entry['room'] = solo = room(session, target, route_view(target, route['boneCentreRasMm'], 1., 1.), spans, False)
            elif w.get('room'):
                entry['roomByTarget'], entry['pairedWorkByTarget'] = {}, {}
                for name_, t in a.targets.items():
                    view = route_view(t, route['boneCentreRasMm'], 1., 1.)
                    entry['roomByTarget'][name_] = room(session, t, view, [(first, last)], True)
                    entry['pairedWorkByTarget'][name_] = paired_work(session, t, view, first, last)
                entry['room'], entry['pairedWork'] = entry['roomByTarget'][w['target']], entry['pairedWorkByTarget'][w['target']]
                if solo:
                    entry['againstSolo'] = bins_between(solo, entry['room'])
            out['windows'][name] = entry
        if args.series is not None:
            began = time.time()
            out['series'] = series(session, route, case, clock, t0, args.series or int(case.get('equalActiveSeconds', 300)), not args.quick)
            print('series', len(out['series']), 'seconds in', f'{time.time() - began:.0f} s', flush=True)
            out['newlyExposed'] = {name: {view: newly_exposed(out['series'], name, view) for view in views_of(session, t, route)} for name, t in a.targets.items()}
    if 'equalEffort' in at and t0 is not None:
        ran = at['equalEffort'] - t0
        out['clock']['afterT0'] = dict(ticks=ran, nominalTicks=int(case.get('equalActiveSeconds', 300) * clock.rate),
                                       activeSeconds=clock.seconds(at['equalEffort']) - base, simulatedSeconds=ran / clock.rate, stateMayBeLateByTicks=clock.slack(at['equalEffort']))
    out['reach'] = reach_summary(session, t0 or 0, limit)
    if t0 is not None:
        out['netExit'] = {name: net_exit(session, t, t0, limit) for name, t in a.targets.items()}
        out['startedAt'] = dict(moment=args.start_of.rpartition('=')[2], secondsAfterT0=after) if parent else None
        ends = at.get('equalEffort')
        out['clock']['equalEffortEndsAtSecond'] = clock.seconds(ends) if ends is not None else None
        out['clock']['equalTotalSeconds'] = args.equal_total
    if limit < end:
        out['engineeringTake'] = dict(what='the whole recording, past the 300 s: it decides nothing about them', ticks=[limit, end], reach=reach_summary(session, limit, end), exits=exits(session, limit, end))
    out['notComparable'] = ineligible(session, out, case, args.quick)
    out['scores'] = flat_scores(out, case)
    write(args.out, out)
    return 0


def state_sha(state):
    return 'sha256:' + hashlib.sha256(bytes(state.world.snapshot())).hexdigest()


def exits(session, first, last):
    """What became of every sample that left the grid in ticks (first, last], by tissue: {tissue: {class: samples, mm3: ...}}."""
    g, out = session.ledger, {}
    here = (g.tick > first) & (g.tick <= last)
    label = session.a.labels[g.key[here] // 64]
    for l in np.unique(label):
        n = np.bincount(g.fate[here][label == l], minlength=len(CLASSES))
        out[session.a.names[int(l)]] = dict({CLASSES[k]: int(v) for k, v in enumerate(n) if v}, mm3=float(n.sum() / 64.))
    return out


def net_exit(session, target, first, last):
    """Change in delivered plus aspirated samples of a target over the comparison, its rate, and when nothing was left inside.
    The range is over the states that may have been the last completed one at either end."""
    g, clock = session.ledger, session.clock
    mine = np.isin(g.key, target.key)

    def out(tick):
        carried = 0
        code, _ = session.classes(tick, target.key)
        carried = int(np.isin(code, (CLASSES.index('deliveredOutside'), CLASSES.index('aspiratedOut'))).sum())
        return carried
    starts, ends = ([out(t) for t in {tick, min(tick + (clock.slack(tick) or 0), int(session.trace.columns['tick'][-1]))}] for tick in (first, last))
    n, seconds = out(last) - out(first), float(clock.spent(first, last).sum())
    gone = np.sort(g.tick[mine & (g.tick <= last)])
    return dict(samples=n, range=[min(ends) - max(starts), max(ends) - min(starts)], mm3=n / 64., fraction=n / len(target.key), mm3PerMinute=n / 64. / seconds * 60. if seconds else None,
                exhaustedTick=int(gone[-1]) if len(gone) == len(target.key) else None, exhaustedAfterSeconds=float(clock.spent(first, int(gone[-1])).sum()) if len(gone) == len(target.key) and gone[-1] > first else None)


def known(clock, seconds, end):
    """The tick at that second, or the last one of the session when it ended before."""
    tick = clock.tick(seconds)
    return end if tick is None else tick


def hand_time(session, first, last):
    """Active seconds in which a tool ran, and in which a hand held something, in ticks (first, last]: windows that meet share none."""
    c, spent, span = session.trace.columns, session.clock.spent(first, last), slice(first, last)
    return dict(activeSeconds=float(spent.sum()), poweredSeconds=float(spent[c['active'][span].any(1)].sum()), heldSeconds=float(spent[(c['holding'][span] > 0).any(1)].sum()))


def newly_exposed(rows, target, view='route', first=60, last=180):
    """The largest count of a target's samples in sight that lasts two whole seconds: the smaller of each pair, then the most.
    Its range is that rule on the least and on the most each second might show. A second that is missing, or in which the
    view is not known, leaves it unknown: the most seen beside it is only a floor."""
    seen = {r['second']: r[target][view] for r in rows if view in r[target]}
    whole = all(k in seen and seen[k]['known'] for k in range(first, last + 1))

    def most(of):
        return max((min(of(seen[k]), of(seen[k + 1])) for k in range(first, last) if k in seen and k + 1 in seen), default=None)
    value = most(lambda v: v['visibleSamples'])
    if not whole:
        return dict(samples=None, range=None, seenAtLeast=value, reason='some second from 60 to 180 s is missing or its view is not known')
    return dict(samples=value, range=[most(lambda v: v['range']['visibleSamples'][k]) for k in (0, 1)])


def driven(session, hand, first, last):
    """Rows (first, last] in which a person's own order was moving or turning the hand and its commanded pose changed."""
    c, out = session.trace.columns, np.zeros(last - first, bool)
    for start, stop, goal in orders(session, hand):
        if stop <= first or start >= last or goal.get('internal'):
            continue
        way, turn = asked(session, hand, start, goal)
        if way is not None and (np.linalg.norm(way) > 1e-6 or turn):
            out[max(start, first) - first:min(stop, last) - first] = True
    p, q = (np.asarray(c[f][max(first - 1, 0):last, hand], float) for f in ('command', 'commandTurn'))
    if not first:
        p, q = np.concatenate([p[:1], p]), np.concatenate([q[:1], q])
    return out & ((np.linalg.norm(np.diff(p, axis=0), axis=1) > 1e-6) | (np.abs((q[1:] * q[:-1]).sum(1)) < 1 - 1e-12))


def moved(session, hand, a, b):
    """Farthest a tool got in rows a..b-1 from where it was at the first: mm and degrees, as it really went."""
    p, q = session.trace.columns['position'][a:b, hand], session.trace.columns['quaternion'][a:b, hand]
    return dict(mm=float(np.linalg.norm(p - p[0], axis=1).max()), deg=float(np.degrees(2 * np.arccos(np.clip(np.abs(q @ q[0]), 0, 1))).max()))


def paired_work(session, target, view, first, last):
    """Live paired work: within one unbroken loaded hold, a stay on the target in one bin with no stop on either tool, the
    aspirator running in it and a target sample aspirated, delivered or newly come apart in it, while in the same hold both
    hands were moved at one time by their own orders and both tools really went 0.5 mm or 5 degrees in that time."""
    c, tools, clock = session.trace.columns, np.array(session.trace.tools), session.clock
    free, ledger, out = unstopped(session, first, last), session.ledger, []
    gone = np.isin(ledger.key, target.key) & np.isin(ledger.fate, [CLASSES.index(x) for x in ('aspiratedOut', 'deliveredOutside')])
    tried = False
    for hand in (0, 1):
        blade = 1 - hand
        cutter = (tools[c['instrument'][first:last, hand]] == 'cusa') & c['inserted'][first:last, hand]
        both = driven(session, blade, first, last) & driven(session, hand, first, last)
        for a, b in runs(engaged(session, blade, first, last)):
            a, b = a + first, b + first
            if clock.spent(a, b).sum() < REACH_S - 1e-9:
                continue
            stays = dwell(session, target, hand, view, a, b, (cutter & free)[a - first:b - first])[0]['0,0']
            work = []
            for key, x, y in stays:
                out_ = sorted(ledger.tick[gone & (ledger.tick > x) & (ledger.tick <= y)].tolist())
                here = target.key[session.attached(x, target.key)]
                apart = here[~session.attached(y, here)]
                apart = apart[~np.isin(apart, ledger.key[ledger.until(y)])]
                if c['active'][x:y, hand].any() and (len(out_) or len(apart)):
                    work.append(dict(ticks=[x + 1, y], binYawPitchDeg=key, samplesOut=len(out_), samplesComeApart=len(apart), poweredSeconds=float(clock.spent(x, y)[c['active'][x:y, hand]].sum())))
            together = [dict(ticks=[x + a + 1, y + a], blade=moved(session, blade, x + a, y + a), cutter=moved(session, hand, x + a, y + a)) for x, y in runs(both[a - first:b - first])]
            enough = [t for t in together if all(t[k]['mm'] >= .5 or t[k]['deg'] >= 5. for k in ('blade', 'cutter'))]
            load = np.linalg.norm(c['softN'][:, blade], axis=1)
            side = [float((c['position'][i, blade] - target.point) @ view.r) for i in (a, b - 1)]
            tried |= bool((cutter[a - first:b - first] & c['active'][a:b, hand]).any())
            codes = c['stopBodies'][a:b, blade, 1]
            out.append(dict(ticks=[a + 1, b], blade=('left', 'right')[blade], live=bool(work and enough), work=work, movedTogether=together,
                            loadN=dict(before=float(load[a - 1]) if a else None, first=float(load[a]), last=float(load[b - 1]), after=float(load[b]) if b < len(load) else None),
                            bladeSideMm=side, bladeMoved=moved(session, blade, a, b), endedWith='the window' if b == last else 'the load or the hold',
                            bladeShaftStopTicks={int(v): int((codes == v).sum()) for v in np.unique(codes) if v}))
    return dict(live=any(o['live'] for o in out) if tried else None, bouts=out, **({} if tried else {'reason': 'no aspirator ran beside a loaded hold: not tried'}))


def reach_runs(session, hand, k, first, last):
    """Runs of rows in (first, last] in which the working face lay within 0.25 mm of a target sample still attached, for 0.25
    active seconds: (from, to, verdict). True: the engine shows the face pressing on the target in every one of them and the
    tool did not run past it. None: near, but that is not shown, so it is not known. A sample that had come loose does not count."""
    c, spent = session.trace.columns, session.clock.spent(first, last)
    span = slice(first, last)
    gap = np.nan_to_num(c['gap'][span, hand, k], nan=9.)
    good = (gap <= REACH_MM) & (np.nan_to_num(c['touchN'][span, hand, k]) > 0) & (np.nan_to_num(c['centreGap'][span, hand, k], nan=-9.) >= -TOUCH_MM)
    out = []
    for flags, says in ((good, True), (gap <= REACH_MM, None)):
        for a, b in runs(flags):
            if spent[a:b].sum() < REACH_S - 1e-9 or (says is None and any(x < first + b and y > first + a for x, y, _ in out)):
                continue
            target = list(session.a.targets.values())[k]
            for i in sorted({a, (a + b) // 2, b - 1}):
                sample = int(c['gapSample'][first + i, hand, k])
                if not session.attached(int(c['tick'][first + i]), target.key[[sample]])[0]:
                    break
            else:
                out.append((first + a, first + b, says))
    return sorted(out)


def said(verdicts):
    """True if one is, None if any is unknown, else False."""
    verdicts = list(verdicts)
    return True if any(v is True for v in verdicts) else None if any(v is None for v in verdicts) else False


def reach_summary(session, first, last):
    c = session.trace.columns
    out = {}
    for k, name in enumerate(session.a.targets):
        gap = c['gap'][first:last, :, k]
        if not np.isfinite(gap).any():
            out[name] = dict(minGapMm=None, reached=None, reason='no aspirator was in the head while any of it was attached')
            continue
        i, hand = np.unravel_index(np.nanargmin(gap), gap.shape)
        held = sorted(r for h in (0, 1) for r in reach_runs(session, h, k, first, last))
        out[name] = dict(minGapMm=float(gap[i, hand]), tick=int(c['tick'][first + i]), reached=said(r[2] for r in held),
                         secondsReached=float(sum(session.clock.spent(a, b).sum() for a, b, v in held if v)),
                         secondsNearButNoContactShown=float(sum(session.clock.spent(a, b).sum() for a, b, v in held if v is None)),
                         firstReachedTick=next((int(c['tick'][a]) for a, _, v in held if v), None), gapErrorMm=.01)
    return out


def views_of(session, target, route):
    """{name: view} in which a target is read: down its route, and the one view common to all routes."""
    a = session.a
    common = lambda half, step: View(target.point, -a.axes[:, 2], a.axes[:, 1], half, step, name='common')  # noqa: E731
    return {**({'route': lambda half, step: route_view(target, route['boneCentreRasMm'], half, step)} if route else {}), 'common': common}


def series(session, route, case, clock, t0, seconds, fine=True):
    """Each target in both views at every whole active second after t0, by the same lattices and rules as at the scheduled
    moments, with the tools that were in the head. The views are carried from second to second (``Canvas``)."""
    at, rows, kept = {}, [], {}
    for second in range(0, seconds + 1):
        tick = clock.tick(clock.seconds(t0) + second)
        if tick is None:
            break
        at.setdefault(tick, []).append(second)

    def see(state):
        row = dict(tick=state.tick, activeSeconds=clock.seconds(state.tick), stateMayBeLateByTicks=clock.slack(state.tick), tools={t.slot: t.name for t in state.instruments})
        for name, target in session.a.targets.items():
            row[name] = {}
            for view, look in views_of(session, target, route).items():
                v = visibility(state, target, look, case.get('diskRadiusMm', 3.), session.ledger, fine, kept)
                row[name][view] = {k: v[k] for k in ('visibleSamples', 'visibleFraction', 'exposedMm2', 'cortexFirst', 'range', 'inSight', 'known', 'unknown', 'firstInDisk')}
                row[name][view]['byLattice'] = {k: [r['visibleSamples'], r['exposedMm2'], r['cortexFirst']] for k, r in v['variants'].items()}
        rows.extend(dict(second=second, **row) for second in at[state.tick])
    session.walk(at, see)
    return rows


def opening_report(session, state, route, clock, t0):
    line = unit(route['inwardNormal'] if 'inwardNormal' in route else -np.asarray(route['outwardNormal'], float))
    centre = np.asarray(route['boneCentreRasMm'], float)
    out = dict(openingActiveSeconds=clock.seconds(t0), priorLoss=session.lost(0, t0))
    whole = State(state.world, session.a, {}, rest=True)
    for name, labels in (('bone', (4, 5)), ('dura', (6,)), ('scalp', (1, 2, 3))):
        out[name] = opening(state, whole, centre, line, labels, half=60. if name == 'scalp' else 40.)
    b = out['bone']
    if b.get('centreRasMm') is not None:
        d = np.asarray(b['centreRasMm']) - centre
        out['bone'].update(centreFromProposedMm=float(np.linalg.norm(d)), normalFromProposedDeg=float(np.degrees(np.arccos(np.clip(np.asarray(b['inwardNormal']) @ line, -1, 1)))))
        if route.get('boneOutlineRasMm') is not None:
            out['bone']['contourFromProposed'] = contour_distance(b['rimRasMm'], route['boneOutlineRasMm'])
    freed = {}
    for k, body in session.trace.bodies.items():
        if body['tick'] <= t0 and not body['entered']:
            freed[k] = dict(tick=body['tick'], byLabel={session.a.names[int(l)]: n / 64. for l, n in body['byLabel'].items()})
    out['freedPiecesMm3'] = freed
    out['laid'] = laid(state)
    return out


def laid(state):
    """Where the layers opened lie in this state. Every freed piece: how far and how much it has turned from its place in the
    image. Every folded flap: its middle and box, its hinge (its cells beside attached ones of the same tissue, uncut) and
    its cut seam (its cells beside a cell of that tissue cut empty), each where it is now."""
    a, out = state.a, dict(pieces={}, flaps={})
    volume = popcount(state.mask) / 64.
    for b, (centre, position, turn) in state.pose.items():
        mine = state.owner == b
        if volume[mine].sum() >= 1.:
            out['pieces'][b] = dict(mm3=float(volume[mine].sum()), tissue=a.names[int(np.bincount(a.labels[a.cells[mine]], volume[mine]).argmax())], centreRasMm=state.centre[mine & (state.mask != 0)].mean(0),
                                    movedMm=float(np.linalg.norm(position - centre)), turnedDeg=float(np.degrees(np.arccos(np.clip((np.trace(turn) - 1) / 2, -1, 1)))))
    rest = np.asarray(state.world.grid.rest_mask(a.cells), np.uint64)
    for b in state.flaps:
        mine = np.flatnonzero((state.owner == b) & (state.mask != 0))
        hinge, seam = np.zeros(len(mine), bool), np.zeros(len(mine), bool)
        for axis, side in FACES:
            inside = (a.ijk[mine, axis] + side >= 0) & (a.ijk[mine, axis] + side < a.shape[axis])
            there = np.where(inside, a.slot[np.where(inside, a.cells[mine] + side * a.strides[axis], 0)], -1)
            same = (there >= 0) & (a.group[there] == a.group[mine]) & (state.owner[there] != b)
            hinge |= same & (state.mask[there] != 0) & (state.owner[there] == 0)
            seam |= same & (state.mask[there] == 0) & (rest[there] != 0)
        where = lambda k: dict(cells=int(k.sum()), centreRasMm=state.centre[mine[k]].mean(0), lowRasMm=state.centre[mine[k]].min(0), highRasMm=state.centre[mine[k]].max(0)) if k.any() else dict(cells=0)  # noqa: E731
        out['flaps'][b] = dict(tissue=sorted({a.names[int(k)] for k in np.unique(a.labels[a.cells[mine]])}), mm3=float(volume[mine].sum()), **where(np.ones(len(mine), bool)),
                               hinge=where(hinge), seam=where(seam), placedBy='the start: the engine publishes the place, nothing here checks it independently')
    return out


def in_sight(whole, centre, line):
    """For a state, the mm2 of what lies under the dura first met from outside where the dura lay over it: seen through an open
    dural edge."""
    view = View(centre, line, [0., 1., 0.] if abs(line[1]) < .9 else [0., 0., 1.], 35., .25)
    dura, under = (Hits(whole, Canvas(view, 51., 40., labels, flaps=False), tools=False).depth for labels in ((6,), ANATOMY))
    canvas = Canvas(view, 51., 40.)
    return lambda state: float((np.isin(Hits(state, canvas, tools=False).label, ANATOMY) & (dura < under)).sum() * .0625)


def check_t0(session, t0, line, centre, review=None):
    """Whether ``t0`` is the first state of an active second in which anatomy stays in sight through an open dural edge, from an
    intact head and before any work on the brain, and a reviewed frame names it. Returns every reason why it is not."""
    clock, ledger, why = session.clock, session.ledger, []
    if not session.provenance()['intactStart']:
        why.append('the recording does not begin with an intact head')
    early = ledger.until(t0) & np.isin(session.a.labels[ledger.key // 64], ANATOMY)
    if early.any():
        why.append(f'{int(early.sum())} samples of brain, tumour or vessel left before t0')
    if review is None:
        why.append('no reviewed frame names this t0')
    elif review.get('episodeId') != session.command.get('episodeId') or review.get('t0Tick') != t0 or not review.get('frameSha256') or not review.get('reviewer'):
        why.append('the frame review is of another session or tick, or names no frame or reviewer')
    if why and why[0].startswith('the recording'):
        return dict(verified=False, reasons=why, openMm2={})      # nothing before it can be checked
    later = clock.tick(clock.seconds(t0) + 1.)
    j = session.trace.journal
    dura = j['tick'][session.a.labels[j['cell']] == 6]
    if later is None or not len(dura):
        return dict(verified=False, reasons=why + ['the session ends within a second of t0' if later is None else 'the dura was never cut'], openMm2={})
    ticks = sorted({*range(int(dura.min()), t0, 20), t0 - 1, *range(t0, later, 5), later, *(int(t) for t in np.unique(dura) if t0 <= t <= later)} - {-1})
    seen, open_ = [], {}

    def see(state):
        if not seen:
            seen.append(in_sight(State(state.world, session.a, {}, rest=True), centre, line))
        open_[state.tick] = seen[0](state)
    session.walk(ticks, see)
    if any(not v for t, v in open_.items() if t >= t0):
        why.append('no anatomy stays in sight through an open dural edge for the second after t0')
    before = [t for t in ticks if t < t0]
    if before and open_[before[-1]]:
        why.append('anatomy was in sight already one tick before t0')
    for a, b in runs(np.array([open_[t] > 0 for t in before], bool)):
        if clock.seconds(before[b - 1]) - clock.seconds(before[a]) >= 1.:
            why.append(f'anatomy was in sight for a second from tick {before[a]}')
            break
    return dict(verified=not why, reasons=why, openMm2=open_)


def ineligible(session, out, case, quick):
    """Every reason why this session's scores after t0 may not be compared. Empty: they may."""
    why = [f't0 is not verified: {r}' for r in (out.get('t0') or {}).get('reasons', ['none was given'])]
    why += [f'the active time is not known: {r}' for r in session.clock.why]
    if session.stress:
        why.append('the brain was made softer or stiffer: a stress test')
    if session.trace.meta['resets']:
        why.append('the session was reset')
    if 'equalEffort' not in out['moments']:
        short = (out.get('startedAt') or {}).get('moment') not in (None, 't0') and (out.get('windows') or {}).get(case.get('decisiveWindow'), {}).get('complete')
        why += [] if short else ['the session has no state at 300 active seconds after t0']
        last = out['endTick']
    else:
        last = out['moments']['equalEffort']['tick']
    late = {k: session.clock.slack(m['tick']) for k, m in out['moments'].items() if k in case.get('momentsActiveSeconds', {})}
    why += [f'{k}: the last completed state is known to {n} ticks, not to one' for k, n in late.items() if n is None or n > 1]
    if any(t <= last for t in session.ledger.undecided):
        why.append(f'{sum(t <= last for t in session.ledger.undecided)} ticks in which it is not known which samples the tool took')
    why += [f'{k}: the classes of {name} do not add up' for k, m in out['moments'].items() for name, t in m['targets'].items() if not t['material']['balance']]
    why += [f'{k}: the classes of the whole lesion do not add up' for k, m in out['moments'].items() if not m['wholeLesion']['balance']]
    if quick:
        why.append('scored with --quick, an exploratory reading')
    return why


def flat_scores(out, case):
    """The comparable scores of a session: value, unit, floor, measurement range and how each was obtained. A row whose range is
    None is a raw observation. ``part`` says which repeats bear on it; ``target`` whose earlier loss would spoil it."""
    rows, withheld = [], out.get('notComparable')

    def add(name, value, unit_, floor, spread=None, how='', part='full', target=None, event=False, primary=False):
        # a score is a number after a verified t0 over known active time, or it is not measured: the raw readings stay above
        rows.append(dict(score=name, value=None if withheld else value, unit=unit_, floor=floor, range=None if withheld else spread, how=how, part=part, target=target,
                         event=event, primary=primary, **({'withheld': withheld} if withheld else {})))
    disk = math.pi * float(case.get('diskRadiusMm', 3.)) ** 2
    decisive = case.get('decisiveWindow')
    scheduled = {'t0', 'equalTotalTime', 'beforeLoad', 'underLoad', 'onRelease', *case.get('momentsActiveSeconds', {})}
    for name, row in out['moments'].items():
        if name not in scheduled:
            continue        # a hand-picked or last state belongs to one take
        part = 'decisive' if name in ('beforeLoad', 'underLoad', 'onRelease', '180 s') else 'total' if name == 'equalTotalTime' else 'full'
        for target, t in row['targets'].items():
            for view, v in t['views'].items():
                where = f'{target} {name} {view} view: '
                ok = v['known']
                add(where + 'visible original samples', v['visibleSamples'] if ok else None, 'samples', 1., v['range']['visibleSamples'] if ok else None, 'first hit of parallel rays on moved quarter-mm samples', part, target)
                add(where + 'exposed area', v['exposedMm2'] if ok else None, 'mm2', .0625, v['range']['exposedMm2'] if ok else None, 'rays that meet it first, times pitch squared', part, target)
                add(where + 'cortex-first share of the 3 mm disk', v['cortexFirst'] if ok else None, 'share', .0625 / disk, v['range']['cortexFirst'] if ok else None, 'first label met', part)
            left = t['material']['residual']['inside']['samples']
            add(f'{target} {name}: residual inside', left, 'samples', 1., [left] * 2 if t['material']['balance'] else None, 'attached or loose inside, by identity', part, target)
    for target, x in (out.get('netExit') or {}).items():
        mine = [m['targets'][target]['material'] for n, m in out['moments'].items() if n in ('t0', 'equalEffort')]
        clean = len(mine) == 2 and all(m['balance'] and not m['samples']['unresolved'] and not m['samples']['inTransit'] for m in mine)
        note = 'delivered plus aspirated, by identity' + ('' if clean else '; not clean: transit or unresolved samples at an end')
        add(f'{target}: net material out, t0 to equal effort', x['samples'], 'samples', 1., x['range'] if clean else None, note, 'full', target, primary=target == 'M')
        seconds = (out['clock'].get('afterT0') or {}).get('activeSeconds')
        per = 60. / 64. / seconds if seconds else None
        add(f'{target}: rate of net material out', x['mm3PerMinute'], 'mm3/min', per or 0., [v * per for v in x['range']] if clean and per else None, note, 'full', target)
    for target, views in (out.get('newlyExposed') or {}).items():
        for view, x in views.items():
            add(f'{target} {view} view: newly in sight for 2 s, 60 to 180 s', x['samples'], 'samples', 1., x['range'], 'the smaller of two whole seconds, then the most', 'full', target)
    for name, w in (out.get('windows') or {}).items():
        part, target = 'decisive' if name == decisive else 'full', w['target']
        if not w.get('complete'):
            continue
        f = w.get('firstFeed')
        if f:
            slack = f['gapErrorMm']
            add(f'{name}: smallest gap of the first feed', f['minGapMm'], 'mm', .25, None if f['minGapMm'] is None else [max(f['minGapMm'] - slack, 0.), f['minGapMm']], 'working face to the nearest attached original sample, every tick', part, target)
            add(f'{name}: the first feed reached it on its line', f['reached'], 'event', 0., None, 'gap 0.25 mm or less for 0.25 s with a force on it at the face', part, target, event=True)
            add(f'{name}: the first feed was stopped', f['stop'] is not None, 'event', 0., None, 'half a second forward with no progress against an opposing force', part, event=True)
            if f['stop']:
                add(f'{name}: seconds to the stop', f['stop']['afterSeconds'], 's', 1 / 40, [f['stop']['afterSeconds'] - 1 / 40, f['stop']['afterSeconds'] + 1 / 40], 'active seconds of the feed', part)
            add(f'{name}: travel of the first feed', f['advancedMm'], 'mm', .25, None, 'along the line', part)
            add(f'{name}: axis off the line, first feed', f['axisOffDeg'][1], 'deg', 5., None, 'largest', part)
        r = w.get('room')
        if r:
            add(f'{name}: directions reached', r['directions'], 'bins', 1., r['range'], '5 degree bins held 0.25 s on the target', part, target)
            add(f'{name}: seconds on the target in those directions', r['qualifyingSeconds'] if r['attempted'] else None, 's', .25, None, 'stays of 0.25 s only', part, target)
        for t, work in (w.get('pairedWorkByTarget') or {}).items():
            add(f'{name}: live paired work at {t}', work['live'], 'event', 0., None, 'see paired_work', part, t, event=True)
        for tissue, n in (w.get('exits') or {}).items():
            add(f'{name}: {tissue} gone', sum(v for k, v in n.items() if k != 'mm3'), 'samples', 1., None, 'every way of leaving the grid', part)
    if out.get('opening'):
        o = out['opening']
        add('opening: active seconds to t0', o['openingActiveSeconds'], 's', .25, None, out['clock']['how'])
        add('opening: material lost before t0', o['priorLoss']['totalMm3'], 'mm3', 1 / 64, None, 'grid ledger by tick')
        for layer in ('bone', 'dura', 'scalp'):
            ok = not o[layer].get('clipped')
            add(f'opening: {layer} area at the rim', o[layer]['areaMm2'] if ok else None, 'mm2', .0625, None, 'the outer face gone round what a ray passes, along the rim normal')
            add(f'opening: {layer} area clear through', o[layer]['clearMm2'] if ok else None, 'mm2', .0625, None, 'rays that pass the whole layer')
        for what, unit_, floor in (('centreFromProposedMm', 'mm', 1.), ('normalFromProposedDeg', 'deg', 5.), ('maxChordMm', 'mm', 1.)):
            if o['bone'].get(what) is not None:
                add(f'opening: bone {what}', o['bone'][what], unit_, floor, None, 'the rim made, against the proposed one')
        if o['bone'].get('contourFromProposed'):
            add('opening: bone rim from the proposed outline', o['bone']['contourFromProposed']['meanMm'], 'mm', 1., None, 'mean of both ways')
    for h in out['holds']:
        if h.get('chosen'):         # the hold the decisive window is judged by; others are in ``holds``
            add('decisive hold: median load', h['loadN']['median'], 'N', .001, None, 'soft reaction, every tick', 'decisive')
            add('decisive hold: blade travel', h['bladeMovedMm'], 'mm', .25, None, 'from where the hold began', 'decisive')
            tissue = (h.get('tissue') or {}).get('movedMm')
            add('decisive hold: tissue moved, median', tissue['median'] if tissue else None, 'mm', .25, None, 'within 1 mm of the blade, against before it came in', 'decisive')
    return rows


# --- compare ----------------------------------------------------------------------------------------------------------------
def width(r):
    return None if r is None or any(x is None for x in r) else abs(r[1] - r[0])


def verdict(floor, pairs, ranges, shorts=((), ()), event=False):
    """The protocol's rule for one quantity. ``pairs``: (A, B) of the first attempt and then of every repeat, in the order they
    ran; ``ranges``: the measurement range of each of those values, in the same shape; ``shorts``: values of the decisive
    minute repeated alone, which widen the spread.

    A difference stands only when in EVERY pair it is strictly larger than the floor, than the largest spread within a route
    and than both routes' largest measurement ranges added, always with one sign. An event stands only when it happened in
    every run of one route and in none of the other."""
    a, b = [p[0] for p in pairs], [p[1] for p in pairs]
    if a[0] is None or b[0] is None:
        return dict(verdict='NOT MEASURED', difference=None)
    if event:
        out = dict(difference=None, a=a, b=b)
        if len(pairs) < 2:
            return dict(out, verdict='RAW OBSERVATION ONLY', reason='no repeats of both routes')
        if None in a + b + list(shorts[0]) + list(shorts[1]):
            return dict(out, verdict='INCONCLUSIVE', reason='not known in every run')
        a, b = {*a, *shorts[0]}, {*b, *shorts[1]}
        if a == b and len(a) == 1:
            return dict(out, verdict='SAME IN EVERY RUN')
        return dict(out, verdict='ONLY IN A' if a == {True} and b == {False} else 'ONLY IN B' if b == {True} and a == {False} else 'INCONCLUSIVE', reason='it did not go one way in every run' if len(a) > 1 or len(b) > 1 else '')
    out = dict(difference=b[0] - a[0], differences=[None if None in p else p[1] - p[0] for p in pairs], floor=floor)
    if len(pairs) < 2:
        return dict(out, verdict='RAW OBSERVATION ONLY', reason='no repeats of both routes', threshold=None)
    wide = [[width(r) for r in side] for side in zip(*ranges)]
    if None in a + b + list(shorts[0]) + list(shorts[1]):
        return dict(out, verdict='INCONCLUSIVE', reason='not measured in every repeat', threshold=None)
    if None in wide[0] + wide[1]:
        return dict(out, verdict='RAW OBSERVATION ONLY', reason='no measurement range in every run', threshold=None)
    out['measurement'] = max(wide[0]) + max(wide[1])
    out['repeatSpread'] = max(max(v) - min(v) for v in (a + list(shorts[0]), b + list(shorts[1])))
    out['threshold'] = max(floor, out['repeatSpread'], out['measurement'])
    if len({np.sign(d) for d in out['differences']}) > 1:
        return dict(out, verdict='INCONCLUSIVE', reason='the sign changes between repeats')
    if min(abs(d) for d in out['differences']) <= out['threshold']:
        return dict(out, verdict='INCONCLUSIVE', reason='not every ordered difference is larger than what the measure can tell apart')
    return dict(out, verdict='B LARGER' if out['difference'] > 0 else 'A LARGER', reason='every ordered difference is larger than the floor, the repeats and the measurement ranges')


def refusals(a, b, ra, rb, sa, sb):
    """Why these scores are not one valid comparison of two routes with a repeat in the other order. A repeat is another
    recording: the same file, session, command log or state history twice is one run, however often it is given."""
    runs_ = [('A', a), ('B', b), *((f'repeat {k + 1} of A', r) for k, r in enumerate(ra)), *((f'repeat {k + 1} of B', r) for k, r in enumerate(rb)),
             *((f'short repeat {k + 1} of A', r) for k, r in enumerate(sa)), *((f'short repeat {k + 1} of B', r) for k, r in enumerate(sb))]
    why = [f'{name}: {w}' for name, r in runs_ for w in r.get('notComparable') or ([] if 'notComparable' in r else ['an old score without its own checks'])]
    who = [(name, r.get('provenance') or {}) for name, r in runs_]
    for field, what in (('recordingSha256', 'recording'), ('episodeId', 'session'), ('logSha256', 'command log'), ('finalDigest', 'final state')):
        seen = {}
        for name, x in who:
            if x.get(field) is None:
                why.append(f'{name} does not say which {what} it is of')
            elif x[field] in seen:
                why.append(f'{name} is of the same {what} as {seen[x[field]]}: not a repeat')
            else:
                seen[x[field]] = name
    for field, what in (('scorerSha256', 'scorer'), ('caseSha256', 'case'), ('nativeSha256', 'engine build')):
        if len({r['source'].get(field) for _, r in runs_}) > 1:
            why.append(f'the runs differ in the {what}')
    for field, what in (('sceneDigest', 'scene'), ('traceSchema', 'trace'), ('controller', 'controller or window')):
        values = [json.dumps(x.get(field), sort_keys=True) for _, x in who]
        if len(set(values)) > 1 or 'null' in values:
            why.append(f'the runs differ in the {what}, or do not say it')
    if a.get('route') == b.get('route') or a.get('route') is None or b.get('route') is None:
        why.append('A and B are not two named routes')
    why += [f'{name} is of route {r.get("route")}' for name, r in runs_ if r.get('route') != (a if name.endswith('A') else b).get('route')]
    if (a.get('provenance') or {}).get('startSha256') != (b.get('provenance') or {}).get('startSha256'):
        why.append('A and B did not start from the same state')
    began = lambda r: (r.get('provenance') or {}).get('startedAt') or ''  # noqa: E731
    if not began(a) < began(b):
        why.append('A was not run before B')
    if ra or rb:
        if len(ra) != len(rb):
            why.append(f'{len(ra)} repeats of A and {len(rb)} of B: they are not pairs')
        for k, (x, y) in enumerate(zip(ra, rb)):
            if not began(b) < began(y) < began(x):
                why.append(f'repeat {k + 1} was not run after the first pair, B before A')
        for name, r, first, moment_ in [*((f'repeat {k + 1} of A', r, a, 't0') for k, r in enumerate(ra)), *((f'repeat {k + 1} of B', r, b, 't0') for k, r in enumerate(rb)),
                                        *((f'short repeat {k + 1} of A', r, a, '120 s') for k, r in enumerate(sa)), *((f'short repeat {k + 1} of B', r, b, '120 s') for k, r in enumerate(sb))]:
            start = ((first.get('moments') or {}).get(moment_) or {}).get('stateSha256')
            if start is None or (r.get('provenance') or {}).get('startSha256') != start:
                why.append(f'{name} did not start from the state its route was in at {moment_}')
    return why


def controls(a, b, chord, mechanics, band):
    """(what is missing or invalid among the controls, the control pairs that a verdict must not flip in)."""
    why, pairs = [], []
    chords = [((r.get('opening') or {}).get('bone') or {}).get('maxChordMm') for r in (a, chord or {})]
    if chord is None:
        why.append('no attempt at B with a rim as wide as A\'s')
    elif None in chords or abs(chords[0] - chords[1]) > 1.:
        why.append(f'the chord control made a rim of {chords[1]} mm against {chords[0]} mm: not within 1 mm')
    elif chord.get('notComparable'):
        why.append('the chord control is not comparable: ' + '; '.join(chord['notComparable'][:2]))
    else:
        pairs.append(('chord', a, chord))
    young = lambda r: (r.get('provenance') or {}).get('brainYoungPa')  # noqa: E731
    for scale in (.5, 2.):
        two = []
        for route in (a, b):
            base = young(route)
            two.append(next((r for r in mechanics if r.get('route') == route.get('route') and base and young(r) and np.allclose(np.array(young(r)) / np.array(base), scale, rtol=1e-9)
                             and not r.get('notComparable') and r['provenance'].get('sceneButStiffnessSha256') == route['provenance'].get('sceneButStiffnessSha256')), None))
        if None in two:
            why.append(f'no valid A and B with the brain {scale:g} times as stiff')
        elif any('120 s' not in r['moments'] for r in (a, b, *two)):
            why.append(f'the runs with the brain {scale:g} times as stiff cannot be compared at 120 s')
        else:
            pairs.append((f'brain {scale:g} times as stiff', *two))
    if band is None or band.get('trace') != (a.get('source') or {}).get('recordingSha256') or not band.get('firstFeed'):
        why.append('no re-scoring of the first feed of A with the estimated vein moved and left out')
    return why, pairs


def compare(args):
    load = lambda p: json.loads(Path(p).read_text())  # noqa: E731
    a, b = load(args.a), load(args.b)
    ra, rb, sa, sb, mechanics = ([load(p) for p in x] for x in (args.repeat_a, args.repeat_b, args.short_a, args.short_b, args.mechanics))
    given = bool(ra or rb)
    why = refusals(a, b, ra, rb, sa, sb)
    missing, flips = controls(a, b, load(args.chord) if args.chord else None, mechanics, load(args.band) if args.band else None)
    index = lambda r: {s['score']: s for s in r['scores']}  # noqa: E731
    of = {id(r): index(r) for r in (a, b, *ra, *rb, *sa, *sb, *(x for _, *two in flips for x in two))}
    value = lambda r, name: of[id(r)].get(name, {}).get('value')  # noqa: E731
    before = {t: [((r['moments'].get('t0') or {}).get('targets') or {}).get(t, {}).get('material', {}).get('samples') for r in (a, b, *ra, *rb)] for t in ('M', 'S')}
    total = [r.get('clock', {}).get(k) for r in (a, b) for k in ('equalTotalSeconds', 'equalEffortEndsAtSecond')]
    rows = []
    for name in dict.fromkeys([*of[id(a)], *of[id(b)]]):
        one = of[id(a)].get(name) or of[id(b)][name]
        pairs = [(value(x, name), value(y, name)) for x, y in zip([a, *ra], [b, *rb])]
        ranges = [tuple(of[id(r)].get(name, {}).get('range') for r in two) for two in zip([a, *ra], [b, *rb])]
        short = ([value(r, name) for r in sa], [value(r, name) for r in sb]) if one['part'] == 'decisive' else ((), ())
        judged = verdict(one['floor'], pairs, ranges, short, one['event'])
        stop_ = list(why) if judged['verdict'] != 'NOT MEASURED' else []
        if given:
            stop_ += missing
            if one['part'] == 'decisive' and not (sa and sb):
                stop_.append('the decisive minute was not repeated from the 120 s states')
        lost = before.get(one['target'] or '')
        if lost and (None in lost or any(x[k] != lost[0][k] for x in lost for k in ('deliveredOutside', 'aspiratedOut')) or any(x[k] for x in lost for k in ('unresolved', 'inTransit'))):
            stop_.append(f'{one["target"]} was not equally whole at t0 on both routes')
        if one['part'] == 'total' and (None in total or total[0] != total[2] or total[0] != min(total[1], total[3])):
            stop_.append('not both scored at the earlier of the two ends')
        for what, x, y in flips:
            p, q = value(x, name), value(y, name)
            if judged['verdict'] in ('A LARGER', 'B LARGER') and (p is None or q is None or np.sign(q - p) != np.sign(judged['difference'])):
                stop_.append(f'it does not go the same way with the control: {what}')
            if judged['verdict'].startswith('ONLY') and (p, q) != (pairs[0][0], pairs[0][1]):
                stop_.append(f'it does not go the same way with the control: {what}')
        if stop_ and (given or judged['verdict'] != 'RAW OBSERVATION ONLY'):
            judged.update(verdict='NOT MEASURED' if judged['verdict'] == 'NOT MEASURED' else 'INCONCLUSIVE', reason='; '.join(dict.fromkeys(stop_)))
        rows.append(dict(score=name, unit=one['unit'], primary=one['primary'], **{'a': pairs[0][0], 'b': pairs[0][1], **{k: v for k, v in judged.items() if k not in 'ab'}},
                         withheld=sorted({w for r in (a, b) for w in of[id(r)].get(name, {}).get('withheld', [])})))
    stands = [r for r in rows if r['verdict'] in ('A LARGER', 'B LARGER', 'ONLY IN A', 'ONLY IN B')]
    overall = (f'{len(stands)} of {len(rows)} scores differ by more than can be told apart, in both orders and with every control; the rest say why not' if stands else
               'INCONCLUSIVE' + ('' if given else ': raw observations of these complete attempts only, no repeatable winner and no cause'))
    write(args.out, dict(schema='resectionlab.session-comparison.v2', a=args.a, b=args.b, repeatsA=args.repeat_a, repeatsB=args.repeat_b, shortA=args.short_a, shortB=args.short_b,
                         reasons=why, controlsMissing=missing, overall=overall, rows=rows))
    show = lambda v: '-' if v is None else str(v) if isinstance(v, bool) else f'{v:.7g}'  # noqa: E731
    print(f'{overall}\n' + '\n'.join(f'- {w}' for w in dict.fromkeys(why + (missing if given else []))) + '\n| Score | A | B | B - A | Smallest difference it can tell | Verdict |\n| --- | --- | --- | --- | --- | --- |')
    for r in rows:
        print(f'| {r["score"]} ({r["unit"]}) | {show(r["a"])} | {show(r["b"])} | {show(r["difference"])} | {show(r.get("threshold"))} | {r["verdict"]} |')
    return 0


# --- stress tests of the model -------------------------------------------------------------------------------------------------
STRESS = 'a stress test of this model, not evidence about a patient: '


def shifted_band(state, tool, band, shifts, reach=1.5):
    """What a posed tool meets, for each of ``shifts``, with every attached sample of label ``band`` moved from rest by it (mm) as a
    rigid whole, or left out where it is None."""
    a, out = state.a, {}
    others = solid_contacts(state, tool, reach, without=band)
    row, sub = np.nonzero(bits_of(state.mask * ((a.labels[a.cells] == band) & (state.owner == 0))))
    rest = a.rest(a.cells[row], sub)
    for name, shift in shifts.items():
        found = out[name] = dict(others)
        if shift is None:
            continue
        points = rest + np.asarray(shift, float)
        middle = tool.gap(tool.local(points))
        close = middle <= reach + 2 * HALF
        points, middle = points[close], middle[close]
        gaps, parts = cube_gaps(tool, points, np.linalg.qr(a.axes)[0])
        for part in ('tip', 'shaft', 'handle'):
            here = np.flatnonzero((parts == part) & (gaps <= reach))
            if len(here):
                i, j = here[gaps[here].argmin()], here[middle[here].argmin()]
                found[(a.names[band] + ' (estimated band)', part)] = (float(gaps[i]), points[i].tolist(), float(middle[j]), points[j].tolist())
    return out


def through(a, label, start, end, shift):
    """Millimetres of the straight line ``start`` to ``end`` inside the imaged cells of ``label`` moved by ``shift``."""
    p, q = ((np.asarray(x, float) - shift) @ a.inverse[:3, :3].T + a.inverse[:3, 3] for x in (start, end))
    cuts = [np.zeros(1), np.ones(1)]
    for k in range(3):
        if abs(q[k] - p[k]) > 1e-12:
            planes = np.arange(math.ceil(min(p[k], q[k]) - .5), math.floor(max(p[k], q[k]) + .5) + 1) + .5
            cuts.append((planes - p[k]) / (q[k] - p[k]))
    cuts = np.unique(np.clip(np.concatenate(cuts), 0., 1.))
    cell = np.rint(p + ((cuts[1:] + cuts[:-1]) / 2)[:, None] * (q - p)).astype(int)
    inside = ((cell >= 0) & (cell < np.array(a.shape))).all(1)
    slot = np.where(inside, a.slot[np.where(inside, np.clip(cell, 0, np.array(a.shape) - 1) @ a.strides, 0)], -1)
    return float((np.diff(cuts) * ((slot >= 0) & (a.labels[a.cells[slot]] == label))).sum() * np.linalg.norm(np.subtract(end, start)))


def onsets(rows, first_tick):
    """From (tick, what the tool meets) at every pose of a feed: when each stiff thing was first touched, and with what else."""
    seen = {}
    for tick, found in rows:
        for r in checked(found)['touching']:
            seen.setdefault((r['what'], r['part']), tick)
    stiff = sorted((tick, f'{part} on {what}') for (what, part), tick in seen.items() if not any(s in what.lower() for s in ('cortex', 'white', 'gray', 'grey', 'tumour', 'cerebellum', 'brainstem')))
    first = stiff[0][0] if stiff else None
    return dict(firstStiffTick=first, firstStiff=[what for tick, what in stiff if tick == first], laterStiff=[[tick, what] for tick, what in stiff if tick != first],
                touchedFromTheStart=first == first_tick if stiff else None)


def stress_band(args):
    """The estimated vessel band moved or left out, everything else as recorded: what the poses of a feed would then meet, tick
    by tick, one state at a time."""
    case = json.loads(Path(args.case).read_text())
    session = Session(args.recording, args.trace, case)
    a, band, reach = session.a, int(case.get('bandLabel', 13)), 1.5
    feed_, side, target, route, own = None, args.hand, None, None, session.trace.meta['source']['recordingSha256']
    if args.score:
        parent = json.loads(Path(args.score).read_text())
        if parent['source']['recordingSha256'] != own:
            raise SystemExit(f'{args.score} is the score of another recording')
        windows = sorted((w['seconds'][0], name) for name, w in case.get('windowsActiveSeconds', {}).items() if w.get('feeds'))
        feed_ = (parent.get('windows') or {}).get(windows[0][1], {}).get('firstFeed') if windows else None
        if feed_ is None:
            raise SystemExit(f'{args.score} has no first feed')
        side, target, route = feed_['hand'], a.targets[case['windowsActiveSeconds'][windows[0][1]]['target']], case['routes'][parent['route']]
    first, last = feed_['ticks'] if feed_ else args.ticks or (None, None)
    if first is None:
        raise SystemExit('name the score whose first feed is meant, or --ticks FIRST LAST')
    shifts = {'as recorded': [0., 0., 0.], 'absent': None, **{k: v for k, v in case['bandShiftsRasMm'].items() if v is not None}}
    rows, places = {k: [] for k in shifts}, []
    start = np.asarray(route['boneCentreRasMm'], float) if route else None

    def see(state):
        tool = next((t for t in state.instruments if t.slot == side), None)
        if tool is None:
            return
        for name, found in shifted_band(state, tool, band, shifts, reach).items():
            rows[name].append((state.tick, found))
        if route:
            line, d = unit(target.point - start), tool.position - target.point
            places.append((state.tick, float(d @ line), float(np.linalg.norm(d - (d @ line) * line)), float(np.degrees(np.arccos(np.clip(tool.turn[:, 2] @ line, -1, 1))))))
    session.walk(range(first, last + 1), see)
    out = dict(schema='resectionlab.stress-band.v2', trace=own, route=parent['route'] if feed_ else None, firstFeed=feed_ is not None and len(rows['absent']) == last - first + 1,
               what=STRESS + 'the labelled vein is an estimate; it is moved as a rigid whole at the recorded poses and nothing is simulated again', ticks=[first, last], hand=side,
               poses=len(rows['absent']), nearestSearchedMm=reach, variants={},
               limit='only poses the tool took are scored: nothing is said about how far it would have gone; the dynamic effect is UNKNOWN')
    at = {tick: dict(alongLineMm=along, asideMm=aside, axisOffDeg=off) for tick, along, aside, off in places}
    for name, shift in shifts.items():
        got = onsets(rows[name], first)
        near = min(((v[2], tick, k[1]) for tick, f in rows[name] for k, v in f.items() if 'estimated band' in k[0]), default=None)
        out['variants'][name] = dict(shiftRasMm=shift, straightLineInsideBandMm=(0. if shift is None else through(a, band, start, target.point, np.asarray(shift, float))) if route else None, **got,
                                     placeAtFirstStiff=at.get(got['firstStiffTick']), bandClosestCentreGapMm=near[0] if near else None, bandClosestTick=near[1] if near else None, bandClosestPart=near[2] if near else None,
                                     **({} if near or shift is None else {'bandFartherThanMm': reach}), atLastPose=checked(rows[name][-1][1])['independent'] if rows[name] else None)
    base = out['variants']['as recorded']
    for v in out['variants'].values():
        v['sameFirstStiffAsRecorded'] = (v['firstStiffTick'], v['firstStiff']) == (base['firstStiffTick'], base['firstStiff'])
    write(args.out, out)
    for k, v in out['variants'].items():
        print(k, v['firstStiffTick'], v['firstStiff'], v['bandClosestCentreGapMm'])
    return 0


def stress_order(args):
    """The same short manoeuvre of two sessions, each from its own saved state, second first and then first second: whether the
    engine reproduces it in either order, and nothing more. No repeat of a comparison: no one acts anew."""
    import native_tick_trace as replay
    runs_, out = {}, dict(schema='resectionlab.stress-order.v1', order=['second', 'first', 'first', 'second'], what=STRESS +
                          'the recorded commands driven again, open loop. It shows whether the order of running changes the engine, not whether '
                          'an operator would do the same again: that needs a new session from the same saved state')
    for name, spec in (('first', args.first), ('second', args.second)):
        folder, begin, end = spec.rsplit(':', 2)
        t = Trace(folder)
        runs_[name] = (t, *t.snapshot(int(begin)), int(end))
        if runs_[name][1] != int(begin):
            raise SystemExit(f'{folder} has no saved state at tick {begin}; the nearest before it is {runs_[name][1]}')
        t.snapshot(int(end), exact=True)        # without the recorded end there is nothing to reproduce
    out['results'] = []
    for name in out['order']:
        t, begin, data, end = runs_[name]
        got = {}

        def observe(world, now, _result, got=got, end=end):
            got.update(tick=now, state=world.snapshot() if now >= end else None)
            return now >= end
        replay.replay_once(t.meta['source']['recording'], detail=False, start=(begin, data), observe=observe)
        digest = hashlib.sha256(got['state']).hexdigest()
        out['results'].append(dict(session=name, trace=str(t.folder), ticks=[begin, got['tick']], startSha256=hashlib.sha256(data).hexdigest(), endSha256=digest,
                                   equalsRecordedState=digest == hashlib.sha256(t.snapshot(end, exact=True)[1]).hexdigest()))
    out['sameInEveryOrder'] = all(len({r['endSha256'] for r in out['results'] if r['session'] == n}) == 1 for n in runs_)
    write(args.out, out)
    print(json.dumps(out['results'], indent=1), out['sameInEveryOrder'])
    return 0 if out['sameInEveryOrder'] and all(r['equalsRecordedState'] for r in out['results']) else 1


def factor(text):
    value = float(text)
    if not (math.isfinite(value) and value > 0):
        raise argparse.ArgumentTypeError('a stiffness factor is a finite number above zero')
    return value


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    s = p.add_subparsers(dest='command', required=True)

    def common(name, handler, *trace_too):
        q = s.add_parser(name)
        q.add_argument('recording'); q.add_argument('trace'); q.add_argument('--case', required=True)
        q.set_defaults(handler=handler)
        return q
    q = common('trace', trace)
    q.add_argument('--every', type=int, default=40); q.add_argument('--at', type=int, nargs='*', default=[]); q.add_argument('--max-seconds', type=float, default=420.); q.add_argument('--workers', type=int, default=4)
    q.add_argument('--stiffness', type=factor, help='stress test: scale the brain stiffness and drive the recorded commands again')
    q = common('score', score)
    q.add_argument('--out', required=True); q.add_argument('--route'); q.add_argument('--session'); q.add_argument('--t0-tick', type=int)
    q.add_argument('--t0-review', metavar='JSON', help='{episodeId, t0Tick, frameSha256, reviewer}: the reviewed frame that shows t0')
    q.add_argument('--start-of', metavar='SCORE.json=MOMENT', help='this recording began at that saved state: t0, or 120 s for the decisive minute alone')
    q.add_argument('--equal-total', type=float, metavar='SECONDS', help='also score the state at this active second of the session: the earlier t0 + 300 s of the two routes')
    q.add_argument('--moment', nargs='*', default=[]); q.add_argument('--series', type=int, nargs='?', const=0, metavar='SECONDS', help='every whole active second after t0, 300 of them or this many'); q.add_argument('--quick', action='store_true')
    q = common('material', material_table)
    q.add_argument('--at', type=int, nargs='*', default=[], metavar='TICK', help='the start and the end without any'); q.add_argument('--out', required=True)
    q = common('stress-band', stress_band)
    q.add_argument('--score', help='the score of this recording: its first feed is taken, as the protocol asks'); q.add_argument('--ticks', type=int, nargs=2, help='or any poses: then it is no control')
    q.add_argument('--hand', default='right', choices=('left', 'right')); q.add_argument('--out', required=True)
    q = s.add_parser('stress-order')
    q.add_argument('--first', required=True); q.add_argument('--second', required=True); q.add_argument('--out', required=True)
    q.set_defaults(handler=stress_order)
    q = s.add_parser('compare')
    q.add_argument('a'); q.add_argument('b'); q.add_argument('--out', required=True); q.add_argument('--repeat-a', nargs='*', default=[]); q.add_argument('--repeat-b', nargs='*', default=[])
    q.add_argument('--short-a', nargs='*', default=[], help='the decisive minute again, from the 120 s state of A'); q.add_argument('--short-b', nargs='*', default=[])
    q.add_argument('--chord', help='the score of the one attempt at B with a rim as wide as A\'s'); q.add_argument('--mechanics', nargs='*', default=[], help='scores of A and B with the brain half and twice as stiff')
    q.add_argument('--band', help='the result of stress-band on the first feed of A')
    q.set_defaults(handler=compare)
    args = p.parse_args(argv)
    return args.handler(args)


if __name__ == '__main__':
    raise SystemExit(main())
