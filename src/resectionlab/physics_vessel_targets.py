"""Where a user can make a vessel bleed (read only; F6d).

The wet field bleeds a wound by its class pressure less the posture's height above the heart (``fluid.hpp``, section 3):
an arterial or UNKNOWN segment bleeds when that pressure is above zero, a venous one above the heart does not.
``candidates`` lists the cells of bleed-capable segments near a point, nearest first, with what covers each along the
corridor's outward axis up to open space (the materials and their thickness): what a user would cut through to reach
the vessel. It reads the scene's labels and the fluid inputs the native world is built from; it changes nothing.
The hidden session's bleeding step asks it (``python -m resectionlab.physics_vessel_targets PACKAGE``) before it starts.
"""
from __future__ import annotations

import json
import math

import numpy as np

MMHG_PA = 133.322387415


def class_pressure_mmhg(kind, numbers, down, gravity_magnitude=9.80665):
    """The wet field's vessel pressure of a segment class at the site (mmHg), as fluid.cpp ``vessel_pressure`` computes it:
    arterial or UNKNOWN (kind 0 or 1) at the arterial pressure, venous (2) at the venous, less rho g h with h the site's
    SIGNED height above the heart along the gravity direction ``down`` (a site below the heart raises the pressure)."""
    mmhg = numbers['venousPressureMmHg'] if kind == 2 else numbers['arterialPressureMmHg']
    heart_to_site = np.array([numbers.get(f'heartToSite{a}Mm', 0.) for a in 'XYZ'], float)
    down = np.asarray(down, float)
    norm = float(np.linalg.norm(down))
    height_m = -float(heart_to_site @ (down / norm)) * 1e-3 if norm > 0. else 0.
    return mmhg - numbers['bloodDensityKgPerM3'] * gravity_magnitude * height_m / MMHG_PA


def candidates(labels, affine, regions, segments, numbers, point, outward, down, *, radius=25., limit=12, step=.5,
               gravity=9.80665, opened=()):
    """Bleed-capable vessel cells within ``radius`` mm of ``point``: dicts with the cell, its RAS centre, the segment and
    class, the pressure at the site, the distance, ``cover``: the materials (region names) crossed going outward from the
    cell to the first unlabelled cell, with the length sampled in each (mm, in steps of ``step`` from the cell centre), and
    ``coverMm`` the distance from the cell's face to that first unlabelled sample, and ``blockedAbove``: a vessel or bone
    farther up the same column, beyond that open space, that a tool coming down the column meets (name and distance), or
    None. Sorted: columns that reach open space, unblocked, by cover, then distance. Sorted by cover then
    distance."""
    labels = np.asarray(labels)
    shape = labels.shape
    opened = set(int(c) for c in opened)
    affine = np.asarray(affine, float)
    inverse = np.linalg.inv(affine)
    point, outward = np.asarray(point, float), np.asarray(outward, float) / np.linalg.norm(outward)
    half = .5 * float(np.linalg.norm(affine[:3, :3], axis=0).min())
    names = {int(r['id']): str(r.get('name') or r.get('material')) for r in regions}
    materials = {int(r['id']): str(r.get('material', '')) for r in regions}
    out = []
    for segment in segments:
        pressure = class_pressure_mmhg(int(segment['kind']), numbers, down, gravity)
        if not pressure > 0.:
            continue
        cells = np.asarray(segment['cells'], np.int64)
        ijk = np.stack([cells // (shape[1] * shape[2]), (cells // shape[2]) % shape[1], cells % shape[2]], -1)
        ras = ijk @ affine[:3, :3].T + affine[:3, 3]
        distance = np.linalg.norm(ras - point, axis=1)
        for i in np.flatnonzero(distance <= radius):
            cover, k, gap, above = [], 1, None, None
            own = names.get(int(labels[tuple(ijk[i])]))
            while k * step < 60.:
                v = np.rint(inverse @ [*(ras[i] + outward * k * step), 1.])[:3].astype(int)
                if (v < 0).any() or (v >= shape).any():
                    break
                label = int(labels[tuple(v)])
                if label and (int(v[0]) * shape[1] + int(v[1])) * shape[2] + int(v[2]) in opened:
                    label = 0
                if gap is None:
                    if label == 0:
                        gap = k
                    else:
                        name = names.get(label, str(label))
                        if cover and cover[-1][0] == name:
                            cover[-1][1] += step
                        elif name != own or cover:
                            cover.append([name, step])
                elif label != 0 and above is None and materials.get(label) in ('vessel', 'bone'):
                    # Beyond the open space over the vessel: a vessel or bone the tool's shaft meets coming down the column.
                    above = [names.get(label, str(label)), round(k * step, 2)]
                k += 1
            out.append({'cell': int(cells[i]), 'rasMm': [round(float(x), 3) for x in ras[i]], 'segment': str(segment['id']),
                        'kind': int(segment['kind']), 'pressureMmHg': round(pressure, 2),
                        'distanceMm': round(float(distance[i]), 2), 'cover': [[n, round(t, 2)] for n, t in cover],
                        # from the vessel cell's face (half a cell out) to the first unlabelled sample
                        'coverMm': round(max(0., (gap or k) * step - half), 2), 'reachesOpen': gap is not None,
                        'blockedAbove': above})
    out.sort(key=lambda r: (not r['reachesOpen'], r['blockedAbove'] is not None, r['coverMm'], r['distanceMm']))
    return out[:limit]


def for_package(package, point=None):
    """``candidates`` on a prepared start: the registered site's posed pia (beside the package) unless ``point`` is given,
    the corridor's axis (the registered stand-off from the pia), the scene the native world is built from."""
    import tempfile
    from pathlib import Path
    from . import physics_world
    from .desktop_bridge import BridgeSession, _Request
    from .surgical_exposure_geometry import PROPERTY as EXPOSURE
    session = BridgeSession(Path(tempfile.mkdtemp()))
    try:
        ident = session.execute('loadCase', {'path': str(Path(package).resolve())}, _Request('t'), lambda *a, **k: None)['caseHash']
        session.execute('surgicalRehearsal', {'caseHash': ident, 'command': 'resumeSavedState', 'practiceHistory': 'selected'},
                        _Request('t'), lambda *a, **k: None)
        engine = session.surgical_sessions[ident][1]
        site = json.loads((Path(package).parent / 'registered-site.json').read_text())
        if point is None:
            point = site['posedPiaRasMm']
        # The column a tool comes down: the corridor's axis (the registered stand-off from the posed pia), else the dural
        # opening's outward axis.
        outward = (np.asarray(site['cusaStandoffRasMm'], float) - np.asarray(site['posedPiaRasMm'], float)
                   if 'cusaStandoffRasMm' in site else engine.scene.properties[EXPOSURE]['bodies']['dura']['outward'])
        fluid = physics_world.fluid_input(engine)
        position = engine.state.get('patientPosition')
        if position is not None:
            from .surgical_position import describe_position
            down = np.asarray(describe_position(position)['gravityRasMPerS2'], float)
        else:
            down = np.zeros(3)   # no posture: no gravity, no height term (as the world)
        return candidates(engine.scene.labels, engine.scene.affine, engine.scene.regions, fluid['segments'], fluid['numbers'],
                          point, outward, down, opened=[*(engine.state.get('removed') or ()),
                                                  *(c for cells in physics_world.moved_body_cells(engine).values() for c in cells)])
    finally:
        session.close()


if __name__ == '__main__':
    import sys
    point = [float(x) for x in sys.argv[2].split(',')] if len(sys.argv) > 2 else None
    print(json.dumps(for_package(sys.argv[1], point)))
