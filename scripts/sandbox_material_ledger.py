#!/usr/bin/env python3
"""Reconcile the material of a trusted native Sandbox recording after a take."""
import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import pickle
import struct
import subprocess
import sys
import time

import numpy as np
from scipy import ndimage
from scipy.spatial.transform import Rotation

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from resectionlab import physics_world

STATES = ("attachedInside", "looseInside", "inTransit", "extractedOutside", "aspiratedOut", "unresolved")
ATTACHED, LOOSE, TRANSIT, EXTRACTED, ASPIRATED, UNRESOLVED = range(len(STATES))
LOOSE_BODY = 1 << 20
BYTE_COUNTS = np.array([i.bit_count() for i in range(256)], dtype=np.uint8)
SUB = (np.array(np.unravel_index(np.arange(64), (4, 4, 4))).T + .5) / 4 - .5
BITS = np.left_shift(np.uint64(1), np.arange(64, dtype=np.uint64))


class Archive:
    """Read the small, versioned families that the Python API only exposes in part."""

    def __init__(self, data):
        self.data, self.at = memoryview(data), 0

    def take(self, size):
        end = self.at + size
        if end > len(self.data):
            raise ValueError("truncated native archive")
        data = self.data[self.at:end]
        self.at = end
        return data

    def number(self, fmt="Q"):
        return struct.unpack("<" + fmt, self.take(struct.calcsize("<" + fmt)))[0]

    def string(self):
        return bytes(self.take(self.number())).decode()

    def section(self):
        name = self.string()
        version = self.number("I")
        return name, (version, self.take(self.number()))

    def rows(self, dtype):
        dtype = np.dtype(dtype)
        return np.frombuffer(self.take(dtype.itemsize * self.number()), dtype=dtype)


def families(data):
    a = Archive(data)
    if bytes(a.take(8)) != b"RLPHYS\x00\x01" or a.number("I") != 1:
        raise ValueError("unsupported native world archive")
    for name in ("world", "clock", "hands"):
        if a.section()[0] != name:
            raise ValueError("unexpected native archive layout")
    name, (_, payload) = a.section()
    if name != "families":
        raise ValueError("missing native archive families")
    a = Archive(payload)
    return dict(a.section() for _ in range(a.number()))


def grid_inventory(entry):
    version, data = entry
    if version not in (1, 2, 3, 4, 5):   # 5 adds the links a blade parted, after these rows
        raise ValueError(f"unsupported materialGrid archive version {version}")
    a = Archive(data)
    edits = a.rows([("cell", "<i8"), ("mask", "<u8")])
    a.take(a.number() * 8)  # emptied-cell order
    cleared = a.rows([("label", "<u4"), ("samples", "<u8")])
    rows = a.rows([("cell", "<i8"), ("body", "<u4")])
    return edits, {int(label): int(n) for label, n in cleared}, rows


def prepared_centres(entry, cells):
    """Read complete legacy positioned-cell geometry, when archived."""
    if entry is None or entry[0] not in (13, 14, 15, 16, 17) or not len(cells):
        return {}
    data = entry[1]
    count_at = len(data) - 8 - 32 * len(cells)
    if count_at < 0 or struct.unpack_from("<Q", data, count_at)[0] != len(cells):
        return {}
    rows = np.frombuffer(data[count_at + 8:], dtype=[("xyz", "<f8", 3), ("cell", "<i8")])
    if set(rows["cell"]) != set(cells) or not np.isfinite(rows["xyz"]).all():
        return {}
    return {int(cell): point for cell, point in zip(rows["cell"], rows["xyz"])}


def attachment_inventory(entry):
    if entry is None:
        return np.empty(0, dtype=np.int64), [], {}
    version, data = entry
    if version not in (1, 2, 3, 4, 5):
        raise ValueError(f"unsupported attach archive version {version}")
    a = Archive(data)
    a.take(4)
    deferred = a.rows("<i8")
    if version < 5:
        return deferred, [], {}
    a.take(a.number() * 78)  # detachment records in archive revision 5
    # Attach::save_as writes two counted uint32 label lists between the
    # revisions under support 6, even when neither list has any entries.
    support = a.number("I")
    if support == 6:
        a.rows("<u4")  # vesselLabels
        a.rows("<u4")  # tiedLabels
    elif not 1 <= support <= 5:
        raise ValueError(f"unsupported attach support revision {support}")
    separation = a.number("I")
    if not 2 <= separation <= 4:
        raise ValueError(f"unsupported attach separation revision {separation}")
    amounts = [("label", "<u4"), ("samples", "<i8")]
    crumbs = []
    for _ in range(a.number()):
        cell = a.number("q")
        crumbs.extend((cell, int(label), int(n)) for label, n in a.rows(amounts))
    aspirated = {int(label): int(n) for label, n in a.rows(amounts)}
    return deferred, crumbs, aspirated



def rigid_inventory(entry):
    """The rigid family's source identities and poses, independent of the grid API."""
    if entry is None:
        return {}, {}
    version, data = entry
    if version not in (4, 5, 6, 7, 8):
        raise ValueError(f"unsupported rigid archive version {version}")
    a = Archive(data)
    if version >= 8:
        a.take(4)
    if version >= 5:
        for _ in range(2):
            a.string()
            a.take(56)
    a.take(12)   # substeps and deepest contact
    a.take(a.number() * 57)
    a.take(a.number() * 212)
    bodies, poses = {}, {}
    for _ in range(a.number()):
        body = a.number("I")
        if version >= 5:
            a.string()
            a.take(32)
        a.take(1)  # motion type
        asleep = bool(a.number("B"))
        a.take(2 if version >= 6 else 1)
        cells = a.rows([("cell", "<i8"), ("mask", "<u8")])
        bodies[body] = {int(c): int(m) for c, m in cells}
        a.take(8)   # quiet seconds
        if a.number("B"):
            a.take(24)
        a.take(96)   # mass, restitution, friction and inertia
        pose = struct.unpack("<7d", a.take(56))
        poses[body] = {"position": pose[:3], "quaternion": pose[3:], "asleep": asleep, "sourceCells": len(cells)}
        a.take(96)   # velocity, momentum and two loads
        if a.number("B"):
            a.take(56)
        for _ in range(a.number()):
            a.take(120 if a.number("B") == 1 else 56)
    if a.at != len(a.data):
        raise ValueError("unexpected rigid archive tail")
    return bodies, poses


def counts(masks):
    masks = np.ascontiguousarray(masks, dtype=np.uint64)
    return BYTE_COUNTS[masks.view(np.uint8)].reshape(-1, 8).sum(axis=1).astype(np.int64)


def totals(labels, amounts, size):
    # Integral at native grid sizes and with the fixed 64-sample cell.
    return np.bincount(labels, weights=amounts, minlength=size).astype(np.int64)


class Geometry:
    def __init__(self, labels, affine, bone_labels, head=None, *, inside_rule=1, skin_labels=()):
        self.labels = labels
        self.affine = affine
        self.inverse = np.linalg.inv(affine)
        self.bone = np.isin(labels, bone_labels)
        self.skin = frozenset(skin_labels)
        self.filled_air = None
        if head is None:
            occupied = labels != 0
            # Preserve the supplied cells and close only small gaps in the prepared
            # outer envelope. Padding keeps border anatomy in the closed mask.
            closed = ndimage.binary_closing(np.pad(occupied, 4), iterations=4)[4:-4, 4:-4, 4:-4]
            head = Volume(ndimage.binary_fill_holes(occupied | closed), affine)
            if inside_rule == 2 and self.skin:
                exterior = ~ndimage.binary_fill_holes(occupied)
                self.filled_air = Volume(head.mask & exterior, affine)
        self.head = head

    def index(self, points):
        voxel = points @ self.inverse[:3, :3].T + self.inverse[:3, 3]
        return np.floor(voxel + (.5 + 1e-10)).astype(np.int64)

    def ras(self, cells, sub=None):
        voxel = np.column_stack(np.unravel_index(cells, self.labels.shape)).astype(float)
        if sub is not None:
            voxel += SUB[sub]
        return voxel @ self.affine[:3, :3].T + self.affine[:3, 3]

    def overlap(self, points, grid):
        ijk = self.index(points)
        valid = np.all((ijk >= 0) & (ijk < self.labels.shape), axis=1)
        out = np.zeros(len(points), bool)
        out[valid] = self.bone[tuple(ijk[valid].T)]
        if out.any():
            cells = np.ravel_multi_index(ijk[out].T, self.labels.shape)
            unique, inverse = np.unique(cells, return_inverse=True)
            fixed = (grid.mask(unique) != 0) & np.array([grid.owner(int(c)) == 0 for c in unique])
            out[out] = fixed[inverse]
        return out

    def _skin_first(self, start, end, masks):
        """Visit each crossed retained subcell in order, using the full inverse affine."""
        a, b = ((np.array([start, end]) @ self.inverse[:3, :3].T + self.inverse[:3, 3]) + .5) * 4
        cuts = [0., 1.]
        for x, y in zip(a, b):
            if abs(x-y) < 1.e-12:
                if abs(x-round(x)) < 1.e-10:  # ambiguous path along a subcell face
                    return False
                continue
            planes = np.arange(np.floor(min(x, y))+1, np.ceil(max(x, y)))
            cuts.extend((planes-x)/(y-x))
        cuts = np.sort(cuts)
        mid = ((cuts[1:]+cuts[:-1])*.5)[np.diff(cuts) > 1.e-11]
        ijk = np.floor(a + mid[:, None]*(b-a)).astype(np.int64)
        cells = np.ravel_multi_index((ijk//4).T, self.labels.shape)
        subs = np.ravel_multi_index((ijk % 4).T, (4, 4, 4))
        for cell, sub in zip(cells, subs):
            if masks.get(cell, 0) & (1 << int(sub)):
                return self.labels.flat[cell] in self.skin
        return False

    def _above_skin(self, points, grid):
        """Only stationary material can establish the skin and underlying vault.

        A missing witness leaves the original score intact. Bound the search
        in RAS mm, then include every cell that can contain a candidate.
        """
        from scipy.spatial import cKDTree

        reach = 16.
        ijk = points @ self.inverse[:3, :3].T + self.inverse[:3, 3]
        margin = reach*np.linalg.norm(self.inverse[:3, :3], axis=1) + .5
        lo = np.maximum(0, np.floor(ijk.min(0)-margin).astype(int))
        hi = np.minimum(self.labels.shape, np.ceil(ijk.max(0)+margin).astype(int)+1)
        local = self.labels[tuple(map(slice, lo, hi))]
        cells = np.ravel_multi_index((np.argwhere(local)+lo).T, self.labels.shape)
        bits = grid.mask(cells)
        fixed = np.fromiter((grid.owner(int(c)) == 0 for c in cells), bool, len(cells))
        keep = fixed & (bits != 0)
        cells, bits = cells[keep], bits[keep]
        masks = dict(zip(cells, map(int, bits)))
        is_bone = self.bone.ravel()[cells]
        if not is_bone.any() or not np.isin(self.labels.ravel()[cells], list(self.skin)).any():
            return np.zeros(len(points), bool)

        # A retained sample is at most one cell radius from its centre.
        # Expand subcells only where they can beat the nearest occupied
        # cell, separately for bone and for all stationary material.
        cell_centres = self.ras(cells)
        diameter = np.linalg.norm(self.affine[:3, :3], axis=0).sum()
        expand = np.zeros(len(cells), bool)
        for indices in (np.arange(len(cells)), np.flatnonzero(is_bone)):
            tree = cKDTree(cell_centres[indices])
            dist, _ = tree.query(points)
            for point, limit in zip(points, dist):
                expand[indices[tree.query_ball_point(point, limit+diameter)]] = True
        row, sub = np.nonzero(bits[expand, None] & BITS)
        source = cells[expand][row]
        centres = self.ras(source, sub)
        labels = self.labels.ravel()[source]
        vault = centres[self.bone.ravel()[source]]
        tissue, bone = cKDTree(centres), cKDTree(vault)
        d, _ = tissue.query(points)
        b, _ = bone.query(points)
        # Require agreement at tied distances, independent of tree order.
        return np.array([
            db < reach and
            all(labels[i] in self.skin for i in tissue.query_ball_point(p, dt+1.e-9)) and
            all(self._skin_first(p, vault[i], masks) for i in bone.query_ball_point(p, db+1.e-9))
            for p, dt, db in zip(points, d, b)
        ], dtype=bool)

    def rigid_inside(self, points, grid, bone):
        inside = self.head.contains(points) | bone
        if self.filled_air is not None:
            candidates = np.flatnonzero(inside & ~bone & self.filled_air.contains(points))
            if len(candidates):
                # Process spatial neighbours together even for a large fragment.
                blocks = np.floor(points[candidates]/8)
                _, group = np.unique(blocks, axis=0, return_inverse=True)
                for key in np.unique(group):
                    rows = candidates[group.ravel() == key]
                    inside[rows] = ~self._above_skin(points[rows], grid)
        return inside


class Volume:
    def __init__(self, mask, affine):
        affine = np.asarray(affine, dtype=float)
        if mask.ndim != 3 or affine.shape != (4, 4) or not np.isfinite(affine).all():
            raise ValueError("geometry requires a 3-D mask and finite 4x4 RAS mm affine")
        if not np.array_equal(affine[3], [0, 0, 0, 1]):
            raise ValueError("geometry requires an affine homogeneous frame")
        if not np.isfinite(mask).all() or np.any((mask != 0) & (mask != 1)):
            raise ValueError("geometry must be a binary mask")
        self.mask = mask.astype(bool, copy=False)
        self.affine, self.inverse = affine, np.linalg.inv(affine)

    @classmethod
    def load(cls, path):
        if path.suffix == ".npz":
            with np.load(path) as data:
                return cls(data["mask"], data["affine"])
        import nibabel as nib
        image = nib.load(path)
        if image.header.get_xyzt_units()[0] != "mm" or not (image.header["sform_code"] or image.header["qform_code"]):
            raise ValueError(f"{path}: declare a NIfTI RAS affine and spatial units in mm")
        return cls(np.asanyarray(image.dataobj), image.affine)

    def contains(self, points, outside=False):
        voxel = points @ self.inverse[:3, :3].T + self.inverse[:3, 3]
        shifted = voxel + (.5 + 1e-10)
        valid = np.isfinite(shifted).all(axis=1) & np.all((shifted >= 0) & (shifted < self.mask.shape), axis=1)
        ijk = np.floor(shifted[valid]).astype(np.int64)
        result = np.full(len(points), outside, dtype=bool)
        result[valid] = self.mask[tuple(ijk.T)]
        return result


@dataclass
class Body:
    cells: np.ndarray
    sub: np.ndarray
    points: np.ndarray

    @classmethod
    def build(cls, identities, geometry, density):
        source = np.array(list(identities), dtype=np.int64)
        row, sub = np.nonzero(np.asarray(list(identities.values()), np.uint64)[:, None] & BITS)
        cells = source[row]
        rest = geometry.ras(cells, sub)
        weights = density[geometry.labels.ravel()[cells]]
        if np.any(weights <= 0):
            raise ValueError("a rigid material sample has no declared density")
        return cls(cells, sub, rest - np.average(rest, axis=0, weights=weights))

    def classify(self, state, geometry, grid, held, recount=False):
        # Avoid crediting a straddling body until completely outside and at rest.
        if recount:
            # Rotate archived source samples via the quaternion vector identity.
            # The primary path uses SciPy's matrix implementation.
            q = np.asarray(state["quaternion"])
            q = q / np.linalg.norm(q)
            points = self.points + 2 * np.cross(q[:3], np.cross(q[:3], self.points) + q[3] * self.points)
        else:
            points = Rotation.from_quat(state["quaternion"]).apply(self.points)
        points += state["position"]
        bone = geometry.overlap(points, grid)
        inside = geometry.rigid_inside(points, grid, bone)
        if held:
            place = np.full(len(points), TRANSIT, dtype=np.uint8)
        elif state["asleep"] and not inside.any():
            place = np.full(len(points), EXTRACTED, dtype=np.uint8)
        else:
            place = np.where(inside, LOOSE, UNRESOLVED).astype(np.uint8)
        return place, bone, inside


def physical_outcomes(result, hands, cut_hands, delta):
    """Use physical effects only when independently supported by native counters."""
    by_tool = defaultdict(Counter)
    labels = Counter()
    for hand in hands:
        slot = hand["slot"]
        cut = cut_hands[slot]
        if cut["law"] != "fragmentation" or not cut["removedSubSamples"]:
            continue
        outcomes = [o for o in result["outcomes"] if o["slot"] == slot and o["effect"] == "fragmentation"
                    and o.get("removedByLabel")]
        if len(outcomes) != 1:
            return {}
        amounts = Counter(outcomes[0]["removedByLabel"])
        if sum(amounts.values()) != cut["removedSubSamples"]:
            return {}
        labels.update(amounts)
        by_tool[hand["instrument"]].update(amounts)
    if any(n > delta[label] for label, n in labels.items()):
        return {}
    # In a mixed mechanism tick a slot may lack a detailed outcome. The
    # cumulative suction flag separately bounds the total credited.
    return by_tool


def remove_delta(now, before):
    delta = Counter(now)
    delta.subtract(before)
    if any(n < 0 for n in delta.values()):
        raise ValueError("a native cumulative material counter went backwards")
    return +delta


def note_aspiration(credited, delta, by_tool, suction, candidate=None):
    observed = Counter()
    for amounts in by_tool.values():
        observed.update(amounts)
    if sum(observed.values()) == suction:
        for tool, amounts in by_tool.items():
            credited[tool].update(amounts)
        return observed
    # Single mechanism confirms label attribution even without a physical
    # outcome for this tick. Tool identity may still be unavailable.
    if suction and sum(delta.values()) == suction:
        credited[candidate or "UNKNOWN instrument"].update(delta)
        return delta
    return Counter()


class Ledger:
    def __init__(self, world, geometry, density, regions, *, start_loose=None):
        self.geometry, self.density = geometry, density
        self.lab = geometry.labels.ravel()
        self.size = int(self.lab.max()) + 1
        self.regions = regions
        self.source = np.flatnonzero(self.lab)
        self.start = np.zeros(self.lab.size, dtype=np.uint64)
        for cells in np.array_split(self.source, max(1, len(self.source) // 200_000)):
            self.start[cells] = world.grid.mask(cells)
        self.original = totals(self.lab[self.source], counts(self.start[self.source]), self.size)
        self.cut = self.cutting(world)
        self.removed_at_start = Counter(world.grid.removed_by_label())
        start_crumbs, old_aspiration = self.crumbs(world)
        self.start_crumb_source_unknown = Counter()
        for _, label, n in start_crumbs:
            self.original[label] += n
            self.start_crumb_source_unknown[label] += n
        self.previous_cut = self.cut
        self.baseline_crumb_aspiration = self.previous_crumb_aspiration = Counter(old_aspiration)
        self.removed = world.grid.removed_sub_samples
        self.aspirated, self.known_aspirated = defaultdict(Counter), {}
        self.rows, self.body_cache, self.pose_cache = {}, {}, {}
        self.previous_lost = {}
        archive = families(world.snapshot())
        soft_version, soft_archive = archive.get("soft", (0, None))
        if soft_version == 18:
            soft_version = struct.unpack_from("<I", soft_archive)[0]
        if soft_version == 16:
            raise ValueError("free deformable components require native source masks and poses absent from this scorer")
        _, self.archived_cleared, base_owners = grid_inventory(archive["materialGrid"])
        self.prepared = prepared_centres(archive.get("contact"), base_owners["cell"][base_owners["body"] < LOOSE_BODY])
        self.prepared_cache = None
        self.start_loose = start_loose
        if start_loose is None:
            occupied = self.start != 0
            occupied[base_owners["cell"]] = False
            components, n = ndimage.label(occupied.reshape(geometry.labels.shape))
            sizes = np.bincount(components.ravel())
            sizes[0] = 0
            self.islands = np.flatnonzero((components.ravel() != 0) & (components.ravel() != sizes.argmax())) if n > 1 else np.array([], dtype=np.int64)
        else:
            # Keep a sample identity through adoption. A small unsupported
            # part of one cell may share it with a supported part.
            self.start_loose = {int(c): int(self.start[c]) & mask for c, mask in start_loose.items()}
            for c, body in base_owners:
                if body >= LOOSE_BODY:
                    self.start_loose[int(c)] = int(self.start[c])
                else:
                    self.start_loose.pop(int(c), None)  # prepared exposure
            self.islands = np.fromiter(self.start_loose, dtype=np.int64)
            self.island_masks = np.fromiter(self.start_loose.values(), dtype=np.uint64)
            self.loose_at_start = totals(self.lab[self.islands], counts(self.island_masks), self.size)
            for label, n in self.start_crumb_source_unknown.items():
                self.loose_at_start[label] += n
        self.baseline_cut_aspiration = self.cut["removedByFlag"].get("suction", 0)

    @staticmethod
    def cutting(world):
        if world.cutting is None:
            return {"removedByLabel": {}, "removedByFlag": {}, "lacerated": {}, "vesselCut": None}
        return world.cutting.ledger()

    @staticmethod
    def crumbs(world):
        return world.attach.crumbs() if world.attach is not None else ([], {})

    def update(self, world, result, publication, hands):
        for row in publication:
            if row["name"] != "bodyCellsV1":
                continue
            if row["full"]:
                self.rows.clear()
            for cell in row["deleted"]:
                self.rows.pop(int(cell), None)
            for cell, (body, lo, hi) in zip(row["keys"], row["rows"]):
                self.rows[int(cell)] = int(body), int(lo) | (int(hi) << 32)

        if world.grid.removed_sub_samples == self.removed:
            # Suction can take an existing crumb without changing the grid.
            self.add_crumb_suction(world, hands)
            return
        cut = self.cutting(world)
        delta = remove_delta(cut["removedByLabel"], self.previous_cut["removedByLabel"])
        suction = cut["removedByFlag"].get("suction", 0) - self.previous_cut["removedByFlag"].get("suction", 0)
        cut_hands = {h["slot"]: world.cutting.hand(h["slot"]) for h in hands} if world.cutting else {}
        observed = physical_outcomes(result, hands, cut_hands, delta) if suction else {}
        tool_candidates = [h["instrument"] for h in hands if cut_hands.get(h["slot"], {}).get("law") == "fragmentation"
                           and cut_hands[h["slot"]]["removedSubSamples"] == suction]
        tool = tool_candidates[0] if len(tool_candidates) == 1 else None
        credit = note_aspiration(self.aspirated, delta, observed, suction, tool)
        cells, masks = world.grid.edited()
        lost = self.start[cells] & ~masks
        recent = {int(c): int(m) & ~self.previous_lost.get(int(c), 0) for c, m in zip(cells, lost)}
        self.previous_lost.update((int(c), int(m)) for c, m in zip(cells, lost) if m)
        by_label = Counter()
        for cell, mask in recent.items():
            if mask:
                by_label[int(self.lab[cell])] += mask.bit_count()
        for cell, mask in recent.items():
            if mask and by_label[int(self.lab[cell])] == credit[int(self.lab[cell])]:
                self.known_aspirated[cell] = self.known_aspirated.get(cell, 0) | mask
        self.previous_cut, self.removed = cut, world.grid.removed_sub_samples
        self.add_crumb_suction(world, hands)

    def add_crumb_suction(self, world, hands):
        _, amounts = self.crumbs(world)
        delta = remove_delta(amounts, self.previous_crumb_aspiration)
        if delta:
            # The archive records no slot for crumb aspiration. A sole
            # inserted mouth is sufficient to assign the observed uptake.
            candidates = [h["instrument"] for h in hands if h["inserted"] and
                          (world.tool_shape(h["slot"]).get("suctionMouth") or
                           world.tool_shape(h["slot"]).get("flatTube"))]
            tool = candidates[0] if len(candidates) == 1 else "UNKNOWN instrument"
            self.aspirated[tool].update(delta)
        self.previous_crumb_aspiration = Counter(amounts)

    def interpret_bodies(self, world, bodies, held, archived_poses=None):
        recount = archived_poses is not None
        placement = {}
        details = {}
        for body, identities in bodies.items():
            signature = tuple(identities.items())
            cached = self.body_cache.get(signature)
            if cached is None:
                if not any(identities.values()):
                    continue
                cached = self.body_cache[signature] = Body.build(identities, self.geometry, self.density)
            try:
                state = archived_poses[body] if recount else world.rigid.state(body)
            except (ValueError, RuntimeError, IndexError, KeyError):
                placement[body] = {c: {UNRESOLVED: m} for c, m in identities.items()}
                details[body] = {"missingPose": True, "samples": sum(m.bit_count() for m in identities.values())}
                continue
            pose = (signature, tuple(state["position"]), tuple(state["quaternion"]), state["asleep"],
                    held.get(body), world.grid.revision)
            cache_key = (body, recount)
            last = self.pose_cache.get(cache_key)
            if last and last[0] == pose:
                placement[body], details[body] = last[1:]
                continue
            place, bone, inside = cached.classify(state, self.geometry, world.grid, body in held, recount=recount)
            cell_placement = defaultdict(dict)
            for c, s, p in zip(cached.cells.tolist(), cached.sub.tolist(), place.tolist()):
                cell_placement[c][p] = cell_placement[c].get(p, 0) | (1 << s)
            label = self.lab[cached.cells]
            detail = {
                "samples": len(place), "heldBy": held.get(body), "atRest": state["asleep"],
                "positionRasMm": state["position"], "insideSamples": int(inside.sum()),
                "insideBoneCells": {STATES[p]: dict(Counter(map(int, label[(place == p) & bone])))
                                    for p in np.unique(place[bone])},
                "samplesByState": {STATES[p]: dict(Counter(map(int, label[place == p]))) for p in np.unique(place)},
                "sourceCells": state["sourceCells"],
            }
            placement[body], details[body] = cell_placement, detail
            self.pose_cache[cache_key] = (pose, cell_placement, detail)
        return placement, details

    def score(self, world, tick, hands, full=False):
        issues = []
        edited, masks = world.grid.edited()
        lost = self.start[edited] & ~masks
        for c, m in zip(edited[masks & ~self.start[edited] != 0], masks[masks & ~self.start[edited] != 0]):
            issues.append({"unexpectedSampleBits": int(m) & ~int(self.start[c]), "cell": int(c), "label": int(self.lab[c])})
        lost_total = totals(self.lab[edited], counts(lost), self.size)
        engine_removed = remove_delta(world.grid.removed_by_label(), self.removed_at_start)
        for label in set(engine_removed) | set(np.flatnonzero(lost_total)):
            if engine_removed[label] != lost_total[label]:
                issues.append({"label": int(label), "place": "cleared grid",
                               "gridSamples": int(lost_total[label]), "nativeSamples": engine_removed[label]})

        archive = families(world.snapshot())
        source_edits, archived_cleared, owner_rows = grid_inventory(archive["materialGrid"])
        if not (np.array_equal(edited, source_edits["cell"]) and np.array_equal(masks, source_edits["mask"])):
            compare_identities({0: dict(zip(edited.tolist(), masks.tolist()))},
                               {0: dict(zip(source_edits["cell"].tolist(), source_edits["mask"].tolist()))},
                               self.lab, issues, "archived grid edits")
        archive_loss = remove_delta(archived_cleared, self.archived_cleared)
        for label in set(engine_removed) | set(archive_loss):
            if engine_removed[label] != archive_loss[label]:
                issues.append({"label": label, "place": "archived grid counter",
                               "gridSamples": engine_removed[label], "archiveSamples": archive_loss[label]})
        archived, archived_poses = rigid_inventory(archive.get("rigid"))
        low_rigid = [b for b, cells in archived.items() if b < LOOSE_BODY and cells]
        prepared_rows = (owner_rows["body"] < LOOSE_BODY) & ~np.isin(owner_rows["body"], low_rigid)
        owners = {int(c): int(b) for c, b in owner_rows[~prepared_rows]}
        grid_bodies = defaultdict(dict)
        for cell, (body, mask) in self.rows.items():
            grid_bodies[body][cell] = mask
        # The baseline archive predates its first publication.
        if tick == 0:
            for cell, owner in owners.items():
                if owner >= LOOSE_BODY:
                    grid_bodies[owner][cell] = int(self.start[cell])
        owned_cells = np.array(sorted(owners), dtype=np.int64)
        if owned_cells.size and (owned_cells[0] < 0 or owned_cells[-1] >= self.start.size):
            raise ValueError("native grid owner outside source array")
        owned_masks = dict(zip(owned_cells.tolist(), world.grid.mask(owned_cells).tolist()))
        primary = defaultdict(dict)
        for cell, owner in owners.items():
            primary[owner][cell] = owned_masks[cell]
        compare_identities(primary, archived, self.lab, issues, "rigid source list")
        compare_identities({b: c for b, c in primary.items() if b >= LOOSE_BODY},
                           grid_bodies, self.lab, issues, "published body cells")
        # A rigid source cell can occur only once, even across body ids.
        rigid_owner = {}
        for body, cells in archived.items():
            for cell in cells:
                if cell in rigid_owner:
                    issues.append({"cell": cell, "label": int(self.lab[cell]), "place": "duplicate body"})
                rigid_owner[cell] = body
        held = {h["heldBody"]: f'{h["slot"]}:{h["instrument"]}' for h in hands if h["heldBody"]}
        if world.grasp is not None:
            for h in hands:
                body = world.grasp.hand(h["slot"])["body"]
                if body:
                    held[body] = f'{h["slot"]}:{h["instrument"]}'

        body_place, details = self.interpret_bodies(world, primary, held)
        second_place, _ = self.interpret_bodies(world, archived, held, archived_poses=archived_poses)
        row = np.zeros((len(STATES), self.size), dtype=np.int64)
        start_source_totals = self.original.copy()
        for label, n in self.start_crumb_source_unknown.items():
            start_source_totals[label] -= n
        row[ATTACHED] = start_source_totals - lost_total
        map_bits = defaultdict(dict)
        for body in body_place.keys() | second_place.keys():
            cell_places = body_place.get(body, {})
            for cell, places in cell_places.items():
                label = self.lab[cell]
                for place, mask in places.items():
                    row[ATTACHED, label] -= mask.bit_count()
                    row[place, label] += mask.bit_count()
                    if full:
                        map_bits[cell][place] = mask
            for cell in set(cell_places) | set(second_place.get(body, {})):
                other = second_place.get(body, {}).get(cell, {})
                current = cell_places.get(cell, {})
                for place in current.keys() | other.keys():
                    if current.get(place, 0) != other.get(place, 0):
                        issues.append({"label": int(self.lab[cell]), "cell": cell, "body": body, "place": STATES[place],
                                       "gridOnlyBits": current.get(place, 0) & ~other.get(place, 0),
                                       "rigidOnlyBits": other.get(place, 0) & ~current.get(place, 0)})
        deferred_source, archived_crumbs, archived_crumb_asp = attachment_inventory(archive.get("attach"))
        deferred = np.setdiff1d(np.asarray(deferred_source, dtype=np.int64), owner_rows["cell"])
        excluded = np.concatenate((owner_rows["cell"], deferred))
        static = ~np.isin(self.islands, excluded)
        islands = self.islands[static]
        masks = world.grid.mask(islands)
        if self.start_loose is not None:
            masks = masks & self.island_masks[static]
        island_amounts = totals(self.lab[islands], counts(masks), self.size)
        row[ATTACHED] -= island_amounts
        row[LOOSE] += island_amounts
        deferred_masks = world.grid.mask(deferred)
        deferred_amounts = totals(self.lab[deferred], counts(deferred_masks), self.size)
        row[ATTACHED] -= deferred_amounts
        row[UNRESOLVED] += deferred_amounts
        if full:
            for cell, mask in zip(deferred.tolist(), deferred_masks.tolist()):
                map_bits[cell][UNRESOLVED] = mask

        prepared_table, prepared_samples_unknown, prepared_places = self.prepared_state(
            world.grid, owner_rows[prepared_rows], held)
        row += prepared_table
        if full:
            map_bits.update(prepared_places)

        crumb_rows, taken = self.crumbs(world)
        for place, first, second in (("loose crumbs", Counter({(c, l): n for c, l, n in crumb_rows}),
                                      Counter({(c, l): n for c, l, n in archived_crumbs})),
                                     ("aspirated crumbs", Counter({(None, l): n for l, n in taken.items()}),
                                      Counter({(None, l): n for l, n in archived_crumb_asp.items()}))):
            for cell, label in first.keys() | second.keys():
                if first[cell, label] != second[cell, label]:
                    issues.append({"label": label, "cell": cell, "place": place,
                                   "liveSamples": first[cell, label], "archiveSamples": second[cell, label]})
        crumb_places = []
        for cell, label, n in crumb_rows:
            idx = np.array(np.unravel_index(cell, self.geometry.labels.shape))
            points = self.geometry.ras(np.full(64, cell), np.arange(64))
            inside = self.geometry.head.contains(points)
            on_grid_edge = np.any((idx == 0) | (idx == np.array(self.geometry.labels.shape) - 1))
            place = (LOOSE if inside.all() else EXTRACTED if not inside.any() and not on_grid_edge else UNRESOLVED)
            row[place, label] += n
            crumb_places.append({"landingCell": cell, "label": label, "samples": n, "place": STATES[place]})
        for amounts in self.aspirated.values():
            for label, n in amounts.items():
                row[ASPIRATED, label] += n
        cleared_unknown = self.original - row.sum(axis=0)
        for label in np.flatnonzero(cleared_unknown < 0):
            issues.append({"label": int(label), "place": "cleared grid attribution",
                           "overassignedSamples": int(-cleared_unknown[label])})
        row[UNRESOLVED] += cleared_unknown
        if np.any(row < 0):
            issues.append({"place": "negative balance", "samplesByStateAndLabel": row.tolist()})
        # Independent partition of retained identities, reading the rigid list
        # and the material grid rather than deriving attached as a remainder.
        archived_cells = source_edits["cell"]
        retained = start_source_totals - totals(self.lab[archived_cells], counts(self.start[archived_cells] & ~source_edits["mask"]), self.size)
        if full:
            retained = np.zeros(self.size, dtype=np.int64)
            for cells in np.array_split(self.source, max(1, len(self.source) // 200_000)):
                retained += totals(self.lab[cells], counts(world.grid.mask(cells)), self.size)
        second_attached = retained.copy()
        for body, identities in archived.items():
            for cell, mask in identities.items():
                second_attached[self.lab[cell]] -= mask.bit_count()
        second_attached += prepared_table[ATTACHED] - island_amounts - deferred_amounts
        for label in np.flatnonzero(second_attached != row[ATTACHED]):
            issues.append({"label": int(label), "place": STATES[ATTACHED],
                           "gridSamples": int(row[ATTACHED, label]), "recountSamples": int(second_attached[label])})
        mechanisms = self.cutting(world)["removedByFlag"]
        expected_asp = (mechanisms.get("suction", 0) - self.baseline_cut_aspiration
                        + sum(remove_delta(taken, self.baseline_crumb_aspiration).values()))
        if row[ASPIRATED].sum() != expected_asp:
            issues.append({"place": STATES[ASPIRATED], "attributedSamples": int(row[ASPIRATED].sum()),
                           "nativeSamples": expected_asp})
        result = {"tick": tick, "worldTick": world.ticks, "rows": row, "issues": issues, "bodies": details,
                  "crumbBins": len(crumb_rows), "crumbSamples": sum(n for _, _, n in crumb_rows),
                  "crumbs": crumb_places,
                  "preparedWithoutPoseSamples": prepared_samples_unknown,
                  "deferredCellSamples": int(deferred_amounts.sum()),
                  "clearedUnresolvedByLabel": cleared_unknown, "preparedSampleRows": prepared_table,
                  "startIslandSamplesStillInGrid": int(island_amounts.sum()),
                  "aspiratedByInstrument": {tool: dict(n) for tool, n in self.aspirated.items()}}
        if self.start_loose is not None:
            # Physical destinations stay in rows, including old pieces. Only
            # material which began supported can be charged to the take.
            outside = np.zeros(self.size, dtype=np.int64)
            for cells in body_place.values():
                for c, places in cells.items():
                    outside[self.lab[c]] += (places.get(EXTRACTED, 0) & self.start_loose.get(c, 0)).bit_count()
            removed = np.zeros_like(outside)
            aspirated = np.zeros_like(outside)
            for c, m in zip(edited.tolist(), lost.tolist()):
                old = m & self.start_loose.get(c, 0)
                removed[self.lab[c]] += old.bit_count()
                aspirated[self.lab[c]] += (old & self.known_aspirated.get(c, 0)).bit_count()
            result["initialLooseExitSamples"] = outside + aspirated
            result["initialLooseClearedSamples"] = removed - aspirated
            # Legacy crumb bins carry a landing cell, never a source id.
            # Do not charge an unidentified exit to either population.
            unknown = row[ASPIRATED].copy()
            for c, mask in self.known_aspirated.items():
                unknown[self.lab[c]] -= mask.bit_count()
            for _, label, n in crumb_rows:
                unknown[label] += n
            ambiguous = set(np.flatnonzero((removed > aspirated) & (unknown > 0)))
            ambiguous.update(self.start_crumb_source_unknown)
            result["unknownStartAttributionLabels"] = sorted(ambiguous)
        if full:
            result["maps"] = self.maps(world, map_bits, edited, lost)
            result["injuries"] = self.injuries(world)
        return result

    def prepared_state(self, grid, rows, held):
        all_masks = grid.mask(rows["cell"])
        key = (rows.tobytes(), tuple(sorted(set(held) & set(rows["body"]))), all_masks.tobytes())
        if self.prepared_cache and self.prepared_cache[0] == key:
            return self.prepared_cache[1]
        amounts = np.zeros((len(STATES), self.size), np.int64)
        unknown = 0
        placement = {}
        for body in np.unique(rows["body"]):
            selected_rows = rows["body"] == body
            cells = rows["cell"][selected_rows]
            masks = all_masks[selected_rows]
            base = totals(self.lab[cells], counts(masks), self.size)
            amounts[ATTACHED] -= base
            if body in held or not all(c in self.prepared for c in cells):
                place = TRANSIT if body in held else UNRESOLVED
                amounts[place] += base
                unknown += int(base.sum()) if place == UNRESOLVED else 0
                placement.update({int(c): {place: int(m)} for c, m in zip(cells, masks)})
                continue
            row, sub = np.nonzero(masks[:, None] & BITS)
            centres = np.array([self.prepared[c] for c in cells])
            points = centres[row] + SUB[sub] @ self.geometry.affine[:3, :3].T
            inside = self.geometry.head.contains(points)
            places = np.where(inside, LOOSE, UNRESOLVED) if inside.any() else np.full(len(sub), EXTRACTED)
            sample_labels = self.lab[cells[row]]
            for place in np.unique(places):
                amounts[place] += np.bincount(sample_labels[places == place], minlength=self.size)
            # A whole placed cell has the same classification for all its
            # samples; split only the cells that cross the exterior boundary.
            for place in np.unique(places):
                mask_by_cell = np.zeros(len(cells), np.uint64)
                selected = places == place
                np.bitwise_or.at(mask_by_cell, row[selected], BITS[sub[selected]])
                for cell, mask in zip(cells.tolist(), mask_by_cell.tolist()):
                    if mask:
                        placement.setdefault(cell, {})[int(place)] = mask
        state = amounts, unknown, placement
        self.prepared_cache = key, state
        return state

    def maps(self, world, moved, edited, lost):
        # Retained and uncertain source masks, indexed by the original
        # non-background cells. Crumb landing bins have no source linkage.
        retained = world.grid.mask(self.source)
        uncertain = np.zeros_like(retained)
        for cell, places in moved.items():
            i = np.searchsorted(self.source, cell)
            excluded = places.get(EXTRACTED, 0) | places.get(UNRESOLVED, 0)
            retained[i] &= ~np.uint64(excluded)
            uncertain[i] |= np.uint64(places.get(UNRESOLVED, 0))
        candidate = np.array([m & ~self.known_aspirated.get(c, 0)
                              for c, m in zip(edited.tolist(), lost.tolist())], np.uint64)
        pos = candidate != 0
        uncertain[np.searchsorted(self.source, edited[pos])] |= candidate[pos]
        return retained, uncertain

    def injuries(self, world):
        cut = self.cutting(world)
        wounds = world.fluid.wounds() if world.fluid is not None else None
        damage = world.fluid.damage() if world.fluid is not None else None
        soft = {region: world.soft.exposure(region) for region in world.soft.regions} if world.soft is not None else None
        new_causes = {c: cause & ~self.cut["lacerated"].get(c, 0) for c, cause in cut["lacerated"].items()
                      if cause & ~self.cut["lacerated"].get(c, 0)}
        by_label = defaultdict(Counter)
        for cell, flags in new_causes.items():
            while flags:
                bit = flags & -flags
                by_label[int(self.lab[cell])][bit] += 1
                flags ^= bit
        return {"materialCellCauseBits": cut["lacerated"], "newCauseBitsByLabelCellCounts": by_label,
                "vesselCutCells": cut["vesselCut"], "wounds": wounds, "thermalDoseByCell": damage,
                "softExposure": soft, "graspTears": world.grasp.tears if world.grasp is not None else None,
                "scope": "Native cutting, grasp, fluid and soft exposure records. Unpublished injury mechanisms are UNKNOWN."}


def compare_identities(first, second, labels, issues, place):
    for body in first.keys() | second.keys():
        left, right = first.get(body, {}), second.get(body, {})
        for cell in left.keys() | right.keys():
            a, b = left.get(cell, 0), right.get(cell, 0)
            if a != b or (cell in left) != (cell in right):
                issues.append({"label": int(labels[cell]), "place": place, "body": body, "cell": cell,
                               "gridOnlyBits": a & ~b, "otherOnlyBits": b & ~a})


def collateral_net_loss(first, last, volume, lesion):
    """Non-lesion material no longer in place between two checkpoints, per label (mm3): carried out, aspirated, or
    cleared from the grid with no observed exit (drill dust, punch bites, other cuts). The last part is also in the
    unresolved row; it is returned by itself so a reader can separate confirmed exits from unobserved ones."""
    unseen = (np.asarray(last["clearedUnresolvedByLabel"]) - np.asarray(first["clearedUnresolvedByLabel"])) * volume
    exits = (last["rows"][EXTRACTED] + last["rows"][ASPIRATED]
             - first["rows"][EXTRACTED] - first["rows"][ASPIRATED]) * volume
    if "initialLooseExitSamples" in first:
        exits -= (last["initialLooseExitSamples"] - first["initialLooseExitSamples"]) * volume
        unseen -= (last["initialLooseClearedSamples"] - first["initialLooseClearedSamples"]) * volume
    unknown = set(first.get("unknownStartAttributionLabels", ())) | set(last.get("unknownStartAttributionLabels", ()))
    return tuple({i: None if i in unknown else n for i, n in enumerate(amounts) if i and i not in lesion}
                 for amounts in (exits + unseen, unseen))


def json_default(value):
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, np.generic):
        return value.item()
    raise TypeError(type(value).__name__)


def write_maps(output, ledger, tick, maps):
    retained, uncertain = maps
    g = ledger.geometry
    source = ledger.source
    original = ledger.start[source]
    labels = ledger.lab[source]
    results = {}

    def region_counts(bits, region):
        if region is None:
            return counts(bits)
        if region.mask.shape == g.labels.shape and np.array_equal(region.affine, g.affine):
            return counts(bits) * region.mask.ravel()[source]
        selected = np.zeros(len(source), np.uint8)
        blocks = np.array_split(np.flatnonzero(bits), max(1, len(source) // 8192))
        for block in blocks:
            row, sub = np.nonzero(bits[block, None] & BITS)
            indices = block[row]
            within = region.contains(g.ras(source[indices], sub))
            np.add.at(selected, indices[within], 1)
        return selected

    for name, region in {"whole": None, **ledger.regions}.items():
        if name != "whole" and region is None:
            continue
        original_n = region_counts(original, region)
        retained_n, uncertain_n = region_counts(retained, region), region_counts(uncertain, region)
        results[name] = {k: totals(labels, n, ledger.size) for k, n in
                         (("original", original_n), ("knownResidual", retained_n), ("uncertainSource", uncertain_n))}
        output_arrays = {}
        for key, amounts in (("known_residual_samples", retained_n), ("uncertain_source_samples", uncertain_n)):
            data = np.zeros(ledger.lab.size, dtype=np.uint8)
            data[source] = amounts
            output_arrays[key] = data.reshape(g.labels.shape)
        np.savez_compressed(output / f"{tick:08d}-{name}.npz", affine=g.affine,
                            source_labels=g.labels, **output_arrays)
    return results


def read_recording(recording):
    if not (recording / "recording.json").is_file():
        candidates = list(recording.glob("*/recording.json"))
        if len(candidates) != 1:
            raise ValueError("give one recording directory or a parent containing exactly one native recording")
        recording = candidates[0].parent
    meta = json.loads((recording / "recording.json").read_text())
    with (recording / "scene.pkl").open("rb") as stream:
        inputs = pickle.load(stream)  # Trusted local native recording only.
    return recording, meta, inputs


def recording_scene(native, inputs, meta):
    """The take scorer can also select a historical library via --engine."""
    if hasattr(native.Scene, "profile_digest"):
        from resectionlab import simulation_profile
        return simulation_profile.replay_scene(native, inputs, meta)
    if "simulationProfile" in meta or "profiledSceneDigest" in meta or len(inputs) > 8:
        raise ValueError("this native library predates simulation profiles")
    scene = native.Scene(*inputs)
    if scene.digest != meta["sceneDigest"]:
        raise ValueError("the recorded scene digest differs")
    return scene


def environment():
    return {name: subprocess.check_output(command, text=True).strip() for name, command in
            (("load", ["uptime"]), ("swap", ["sysctl", "vm.swapusage"]))}


def run(args):
    started = time.monotonic()
    before = environment()
    recording, meta, inputs = read_recording(args.recording)
    log = defaultdict(list)
    for tick, seq, command in meta["log"]:
        log[int(tick)].append((seq, command))
    if any(c["command"] == "reset" for commands in log.values() for _, c in commands):
        raise ValueError("a reset starts a new material inventory; score each take from its own recording")
    native = physics_world.module()
    if native is None:
        raise ValueError(f"native world unavailable: {physics_world.unavailable_reason()}")
    scene = recording_scene(native, inputs, meta)
    baseline = (recording / "baseline.bin").read_bytes()
    final = (recording / "final.bin").read_bytes()
    end = int(meta["revision"])
    marks = {0: ["baseline"]}
    marks.setdefault(end, []).append("final")
    for spec in args.phase:
        name, tick = spec.rsplit("=", 1)
        tick = int(tick)
        if not 0 <= tick <= end or not name:
            raise ValueError(f"invalid phase tick: {spec}")
        marks.setdefault(tick, []).append(name)

    rate = float(meta["rateHz"])
    world = native.World(scene, meta["hands"], rate)
    omitted_rigid = families(final).get("rigid", (0, None))[0]
    world.restore(baseline, omitted_rigid=omitted_rigid if omitted_rigid in (4, 5, 6, 7) else 0)
    if world.soft is not None:
        world.soft.set_parameters({"workers": args.workers})
    if world.grid is None:
        raise ValueError("recording has no native material grid")
    labels, affine, table = inputs[:3]
    density = np.zeros(int(labels.max()) + 1)
    for entry in table:
        if entry["id"] < len(density):
            density[entry["id"]] = entry.get("densityKgPerM3") or 0
    skin = sorted(e["id"] for e in table if str(e.get("name", "")).casefold() == "scalp skin"
                  and e["material"] == "soft_tissue")
    geometry = Geometry(labels, affine, [e["id"] for e in table if e["material"] == "bone"],
                        Volume.load(args.head) if args.head else None, inside_rule=args.inside_rule, skin_labels=skin)
    regions = {name: Volume.load(path) if path else None for name, path in
               (("target", args.target), ("predeclared-residual", args.residual))}
    start_loose = None
    if getattr(args, "start_rule", 1) == 2:
        # Inventory a private copy. Even older recordings need folded
        # exposure owners excluded. Never change the replay declaration.
        inventory = native.World(scene, meta["hands"], rate)
        inventory.restore(baseline, omitted_rigid=omitted_rigid if omitted_rigid in (4, 5, 6, 7) else 0)
        if inventory.attach is None or not hasattr(inventory.attach, "start_islands"):
            raise ValueError("native start inventory unavailable, use --start-rule 1 for the legacy report")
        support = max(5, inventory.attach.parameters["supportRevision"])
        if support == 5:
            inventory.attach.set_parameters({"supportRevision": support})
        start_loose = {c: mask for c, _, mask in inventory.attach.start_islands(inventory)}
        del inventory
    ledger = Ledger(world, geometry, density, regions, start_loose=start_loose)
    volume = abs(float(np.linalg.det(affine[:3, :3]))) / 64
    lesion = args.lesion_label or [e["id"] for e in table if
                                   any(term in e.get("name", "").lower() for term in ("tumour", "tumor", "lesion"))]
    if not lesion or any(l <= 0 or l >= ledger.size or not ledger.original[l] for l in lesion):
        raise ValueError("declare lesion labels with --lesion-label ID")
    lesion = sorted(set(lesion))
    publication = native.Publication()
    args.out.mkdir(parents=True, exist_ok=True)
    result_path = args.out / "ledger.json"
    if result_path.exists() or (args.out / "every-tick.jsonl").exists() or list(args.out.glob("*-whole.npz")):
        raise ValueError(f"choose a fresh output directory: {args.out}")
    report = {
        "recording": str(recording), "sceneDigest": scene.digest, "recordedDigest": meta["finalDigest"],
        "nativeLibrarySha256": hashlib.sha256(Path(native.__file__).read_bytes()).hexdigest(),
        "simulationProfile": meta.get("simulationProfile"),
        "replayDeclarations": {k: v for k, v in os.environ.items() if k in (
            "RESECTIONLAB_REFERENCE_PATHS", "RESECTIONLAB_PHYSICS_STALE_SOURCES")},
        "workers": args.workers, "rateHz": rate, "affine": affine, "sampleMm3": volume,
        "insideRuleRevision": args.inside_rule,
        "exteriorSkinLabels": skin if geometry.filled_air is not None else [],
        "headRule": str(args.head) if args.head else "Frozen scene label envelope, six-neighbour closing by four grid cells and filling enclosed voids.",
        "geometries": {name: {"file": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()} if path else None
                       for name, path in (("target", args.target), ("predeclared-residual", args.residual), ("head", args.head))},
        "labels": {e["id"]: e["name"] for e in table}, "lesionLabels": lesion, "originalSamples": ledger.original,
        "wholeStartingLesionMm3": float(ledger.original[lesion].sum() * volume),
        "baselineCrumbSamplesWithoutSource": ledger.start_crumb_source_unknown,
        "states": STATES, "rowAxes": ["state", "labelId"], "checkpoints": [], "environmentStart": before,
        "activityRule": "A tick with an inserted instrument powered or changing pose, or a recorded physical tool effect. A hold at rest is excluded.",
        "slowdownRule": "Compare net lesion removal in the two equal native-time halves, each divided by its own active minutes.",
        "wholeSceneLesionCellVolumeMm3": int(np.isin(labels, lesion).sum()) * volume * 64,
        "mapCoordinates": "Source material in the start's RAS+ frame. Uncertain source is an upper bound, not additional volume.",
        "boneOverlapRule": "Centres in scene bone-labelled cells with retained native samples and no grid owner.",
        "sceneCellSpacingMm": np.linalg.norm(affine[:3, :3], axis=0),
        "sampleSpacingMm": np.linalg.norm(affine[:3, :3], axis=0) / 4,
        "headCellSpacingMm": np.linalg.norm(geometry.head.affine[:3, :3], axis=0),
    }
    if start_loose is not None:
        report.update(startRuleRevision=2, inventorySupportRevision=support,
                      looseAtStartMm3ByLabel={i: n * volume for i, n in enumerate(ledger.loose_at_start) if i})
    previous_hands = world.hands()
    active_ticks = [0]
    tick_times = []
    full = True
    snapshots = {}
    unknown_rates = False
    timing_points = {end // 2}
    calls = 0
    issue_ticks = 0
    scoring_time = 0.0
    with (args.out / "every-tick.jsonl").open("w") if args.every_tick else open(os.devnull, "w") as stream:
        for tick in range(end + 1):
            if tick and tick % 1000 == 0:
                print(f"{tick}/{end} native ticks replayed", flush=True)
            if tick in marks or tick in timing_points or args.every_tick:
                began = time.monotonic()
                checkpoint = tick in marks
                scored = ledger.score(world, tick, previous_hands, full=checkpoint)
                row = scored["rows"]
                issue_ticks += bool(scored["issues"])
                net = int(row[[EXTRACTED, ASPIRATED]][:, lesion].sum())
                if start_loose is not None:
                    net -= int(scored["initialLooseExitSamples"][lesion].sum())
                    unknown_rates |= bool(set(lesion).intersection(scored["unknownStartAttributionLabels"]))
                snapshots[tick] = net
                if checkpoint:
                    maps = scored.pop("maps")
                    scored["regionsSamples"] = write_maps(args.out, ledger, tick, maps)
                    scored["regionsMm3"] = {name: {k: n * volume for k, n in r.items()}
                                             for name, r in scored["regionsSamples"].items()}
                    scored["phases"] = marks[tick]
                    scored["rowsMm3"] = row * volume
                    scored["aspiratedMm3ByInstrument"] = {tool: {label: n * volume for label, n in by_label.items()}
                                                         for tool, by_label in scored["aspiratedByInstrument"].items()}
                    scored["noResidualLesionSamplesAtTick"] = (
                        not scored["issues"] and row[[ATTACHED, LOOSE, TRANSIT, UNRESOLVED]][:, lesion].sum() == 0
                    )
                    report["checkpoints"].append(scored)
                if args.every_tick:
                    stream.write(json.dumps({k: scored[k] for k in
                                             ("tick", "worldTick", "rows", "issues", "crumbSamples", "aspiratedByInstrument")},
                                            default=json_default) + "\n")
                calls += 1
                scoring_time += time.monotonic() - began
            for seq, command in log[tick]:
                name = command["command"]
                if name == "setGoal":
                    world.set_goal(command["goal"], seq)
                elif name == "cancelGoal":
                    world.cancel_goal(command["slot"], seq, command.get("reason", ""))
                elif name == "stop" and tick != end:
                    raise ValueError("recorded stop precedes the final revision")
                elif name not in ("start", "stop", "pause", "resume"):
                    raise ValueError(f"unknown replay control {name}")
            if tick == end:
                break
            result, ms = world.tick_timed(publication, tick + 1, full)
            full = False
            hands = world.hands()
            moving = any(h["inserted"] and (h["active"] or
                         any(h[k] != previous_hands[i][k] for k in ("position", "quaternion")))
                         for i, h in enumerate(hands))
            worked = any(o.get("removedSubSamples") or o.get("liquidChanged") or o.get("electricalJ")
                         for o in result["outcomes"])
            active_ticks.append(active_ticks[-1] + int(moving or worked))
            tick_times.append(ms["tickMs"])
            ledger.update(world, result, publication.take(), hands)
            previous_hands = hands
    digest = world.digest()
    report.update(replayDigest=digest, digestMatches=digest == meta["finalDigest"],
                  finalBytesMatch=world.snapshot() == final, ticksScored=calls, ticksWithDisagreements=issue_ticks,
                  scoringSeconds=scoring_time, nativeTickSeconds=sum(tick_times) / 1000)
    report["completeModelledLesionRemoval"] = bool(report["digestMatches"] and not issue_ticks and
                                                   report["checkpoints"][-1]["noResidualLesionSamplesAtTick"])
    report["collateralNetLossMm3"], report["collateralUnobservedExitMm3"] = collateral_net_loss(
        report["checkpoints"][0], report["checkpoints"][-1], volume, lesion)
    report["phaseRemovalRates"] = []
    for left, right in zip(sorted(marks), sorted(marks)[1:]):
        active_minutes = (active_ticks[right] - active_ticks[left]) / (rate * 60)
        net_mm3 = (snapshots[right] - snapshots[left]) * volume
        report["phaseRemovalRates"].append({"fromTick": left, "throughTick": right, "activeMinutes": active_minutes,
                                            "netMm3": net_mm3, "mm3PerActiveMinute": net_mm3 / active_minutes if active_minutes else None})
    split = end // 2
    early = (snapshots[split] - snapshots[0]) * volume
    late = (snapshots[end] - snapshots[split]) * volume
    early_minutes = active_ticks[split] / (rate * 60)
    late_minutes = (active_ticks[end] - active_ticks[split]) / (rate * 60)
    early_rate = early / early_minutes if early_minutes else None
    late_rate = late / late_minutes if late_minutes else None
    report["activeHalfRates"] = {"splitTick": split, "earlyActiveMinutes": early_minutes,
                                 "lateActiveMinutes": late_minutes, "earlyMm3PerActiveMinute": early_rate,
                                 "lateMm3PerActiveMinute": late_rate,
                                 "fractionalSlowdown": 1 - late_rate / early_rate if early_rate and late_rate is not None else None}
    if unknown_rates:
        report["phaseRemovalRates"] = report["activeHalfRates"] = None
    report["injuryCauseBits"] = {1: "edge", 2: "fragmentation", 4: "puncture", 8: "tear", 16: "rotary",
                                 32: "break", 64: "coagulation", 128: "separation", 256: "overload"}
    report["wallSeconds"] = time.monotonic() - started
    report["environmentEnd"] = environment()
    result_path.write_text(json.dumps(report, default=json_default, indent=2) + "\n")
    print(f"{result_path}: {end} ticks, digest match {report['digestMatches']}, {issue_ticks} ticks with disagreements, "
          f"{report['wallSeconds']:.1f} seconds", flush=True)
    return int(not report["digestMatches"] or bool(issue_ticks))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("recording", type=Path, help="trusted local native recording directory")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--phase", action="append", default=[], metavar="NAME=TICK")
    parser.add_argument("--every-tick", action="store_true")
    parser.add_argument("--inside-rule", type=int, choices=(1, 2), default=1,
                        help="1: frozen envelope (default). 2: also test exterior air over retained scalp skin.")
    parser.add_argument("--start-rule", type=int, choices=(1, 2), default=2,
                        help="1: legacy occupancy report. 2: separate native loose-at-start samples (default).")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--lesion-label", action="append", type=int)
    for name in ("head", "target", "residual"):
        parser.add_argument(f"--{name}", type=Path, help="binary NIfTI or NPZ mask in RAS mm")
    args = parser.parse_args()
    try:
        return run(args)
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    sys.exit(main())
