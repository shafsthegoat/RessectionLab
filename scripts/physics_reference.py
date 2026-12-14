"""One reference qualification run of the resident native physics world (unit Q1).

Reads the frozen cases A to E of ``manifests/physics-reference-cases-v1.json``, runs every case the native world
(``resectionlab._physics_cpp``) can express through its public binding, and writes, case by case: the simulated
response, the reference, the manifest's metric, the gate status (PASS, FAIL, NOT MEASURED or NOT RUN, with the
reason), the numerical resolution, the change of the key output under a finer time step and a finer spatial
resolution, the parameters with their evidence level and the experimental dispersion (reported beside the error,
never folded into the tolerance). Calibration and held-out roles come from the manifest's ``split``; nothing is
fitted here except the separately labelled A1a calibration line, which changes no default.

Groups B to E reuse the fixtures of their unit tests (``tests/test_physics_*.py``); group A and the contact family's
analytic indentation block are built here.

    .venv/bin/python scripts/physics_reference.py                # every case, refinement included
    .venv/bin/python scripts/physics_reference.py --fast         # no refinement runs, no slow cases
    .venv/bin/python scripts/physics_reference.py --cases A1a,C1 # selected cases

Results: ``testcases/outputs/sandbox-20261214/q1/results.json`` and ``results.md`` (git-ignored); the Markdown table
is also printed. Heavy runs are sequential and use two solver workers.
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import math
import re
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
sys.path.insert(0, str(ROOT / 'tests'))

from resectionlab import physics_world  # noqa: E402

MANIFEST_PATH = ROOT / 'manifests/physics-reference-cases-v1.json'
MANIFEST = json.loads(MANIFEST_PATH.read_text())
CASES = {case['id'].split('-')[0]: case for case in MANIFEST['cases']}
OUT = ROOT / 'testcases/outputs/sandbox-20261214/q1'
WORKERS = 2
PASS, FAIL, NM, NR = 'PASS', 'FAIL', 'NOT MEASURED', 'NOT RUN'
EMPTY_GRID = {'subSamplesPerAxis': 4, 'bandMm': 2., 'pialDistanceQuantumMm': 0., 'law': 'none',
              'declarationJson': '{}', 'piaCells': np.zeros(0, np.int64), 'piaValues': np.zeros((0, 64), np.int8),
              'startEmptied': np.zeros(0, np.int64), 'startCells': np.zeros(0, np.int64),
              'startMasks': np.zeros(0, np.uint64), 'startRemovedByLabel': {}}


def native():
    if not physics_world.available():
        raise SystemExit(f'native physics world unavailable: {physics_world.unavailable_reason()}')
    return physics_world.module()


def gates():
    d = MANIFEST['gateDefinitions']
    return {'response': d['responseNRMSE']['limit_percent'], 'peak': d['peakWork']['limit_percent'],
            'refine': d['resolutionInvariance']['limit_percent'], 'analytic': d['analyticError_percent'],
            'fluid': d['fluidBalanceResidual_percent']}


def pct(value, reference):
    return 100. * (value - reference) / abs(reference)


def change(a, b):
    """|b - a| / |a| in percent (None when either is missing)."""
    if a is None or b is None or a == 0:
        return None
    return 100. * abs(b - a) / abs(a)


def nrmse(sim, ref):
    """RMS(sim - ref) over the reference abscissa divided by the reference peak (max |y|), in percent."""
    sim, ref = np.asarray(sim, float), np.asarray(ref, float)
    return 100. * float(np.sqrt(np.mean((sim - ref) ** 2)) / np.max(np.abs(ref)))


def unit(fn, *args, **kwargs):
    """Run one unit-test function as a library call: (assertions held, captured stdout, assertion text)."""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        try:
            fn(*args, **kwargs)
            ok, why = True, None
        except AssertionError as error:   # the unit's own gate assertion
            ok, why = False, str(error) or 'assertion failed'
    return ok, buf.getvalue(), why


def floats(pattern, text):
    return [tuple(float(x) for x in m) if isinstance(m, tuple) else float(m) for m in re.findall(pattern, text)]


def record(key, **fields):
    case = CASES[key] if key in CASES else None
    out = {'id': key, 'caseId': case['id'] if case else key,
           'group': case['group'] if case else fields.pop('group', 'verification'),
           'role': case['split']['role'] if case else 'numerical verification',
           'referenceEvidence': case['evidence'] if case else 'analytic-exact',
           'status': NR, 'reason': '', 'metric': None, 'value': None, 'gate': None, 'refinement': None}
    out.update(fields)
    return out


def refinement(key_output, runs, note=None):
    """runs: {'baseline': v, 'dt/2': v, 'h/2': v, 'both': v} (None: not run). Change of each refined run against the
    baseline and the 5 % gate."""
    limit = gates()['refine']
    base = runs.get('baseline')
    changes = {k: change(base, v) for k, v in runs.items() if k != 'baseline'}
    measured = [c for c in changes.values() if c is not None]
    full = all(runs.get(k) is not None for k in ('dt/2', 'h/2'))
    status = (FAIL if measured and max(measured) > limit else PASS if full else
              'PARTIAL' if measured else NR)
    if status == 'PARTIAL' and measured and max(measured) <= limit:
        status = 'PARTIAL (measured runs within 5 %)'
    return {'keyOutput': key_output, 'runs': runs, 'changePercent': changes, 'limitPercent': limit,
            'status': status, 'note': note}


# =====================================================================================================================
# Group A1: brain cubes (Budday 2017), the soft family's brain law
# =====================================================================================================================

def brain_law():
    from resectionlab import surgical_tissue_mechanics_v4 as v4
    law = {**v4._LAW}
    return law, v4.PROVENANCE


REGION_CLASS = {'CR': 'white', 'CC': 'white', 'BG': 'grey', 'C': 'grey'}   # the law's two brain classes


def cube_world(n, h, young, nu, prony, rate):
    """A cube of n^3 one-cell elements of edge h (label 1, soft region 'brain') spanning [0, n h]^3 mm."""
    nat = native()
    margin = 2
    shape = (n + 2 * margin,) * 3
    labels = np.zeros(shape, np.uint16)
    labels[margin:margin + n, margin:margin + n, margin:margin + n] = 1
    affine = np.eye(4) * h
    affine[3, 3] = 1.
    affine[:3, 3] = (.5 - margin) * h
    soft = {'regions': [{'name': 'brain', 'labels': [1], 'youngPa': [float(young)], 'poissonRatio': float(nu),
                         'prony': [list(p) for p in prony], 'cellsPerElement': 1, 'slidingLabels': []}]}
    scene = nat.Scene(labels, affine, [{'id': 1, 'material': 'soft_tissue'}], [], EMPTY_GRID, soft)
    world = nat.World(scene, None, rate)
    world.soft.set_parameters({'workers': WORKERS})
    L = n * h
    world.soft.declare('brain', (L / 2,) * 3, (L / 2 + 1.,) * 3)
    return world, L


def face(L, axis, side):
    centre, half = [L / 2.] * 3, [L / 2. + 1e-6] * 3
    centre[axis], half[axis] = side * L, 1e-6
    return centre, half


def a1_curve(mode, young, *, h=1., rate=40., scale=1., cycles=3, ideal=False):
    """Three load-unload cycles of the bonded 5 mm cube at 2 mm/min (the manifest's fixture) through the soft family;
    returns the third cycle's loading, unloading and 'elastic' (their mean) nominal stress in kPa against strain (or
    amount of shear), and the solver's convergence. ``ideal``: the homogeneous field instead of the bonded plates
    (rollers for compression/tension, every boundary node prescribed for shear): a diagnostic, not the fixture."""
    case = CASES['A1a']
    law, _ = brain_law()
    H = float(re.match(r'(\d+)', case['geometry']['specimen_mm'])[1])
    speed = float(re.match(r'([\d.]+) mm/min', case['loading']['rate'])[1]) / 60.
    n = int(round(H / h))
    world, L = cube_world(n, h, young * scale, law['poissonRatio'], law['prony'], rate)
    soft = world.soft
    peak = {'compression': -.1, 'tension': .1, 'shear': .2}[mode]
    if not ideal or mode != 'shear':
        if ideal:   # rollers on x = 0, y = 0, z = 0
            for i, (axis, mask) in enumerate(((0, 1), (1, 2), (2, 4))):
                soft.set_dirichlet('brain', 10 + i, *face(L, axis, 0), (0., 0., 0.), mask)
        else:
            soft.set_dirichlet('brain', 1, *face(L, 2, 0), (0., 0., 0.))
    nodes = None
    if ideal and mode == 'shear':
        soft.sync(world)
        rest = soft.nodes('brain')['rest']
        nodes = np.flatnonzero(np.any((rest < 1e-9) | (rest > L - 1e-9), axis=1))
        rest = rest[nodes]
    steps = int(round(abs(peak) * H / speed * rate))
    legs, bad, worst = [], 0, 0.
    last = (0., 0.)                               # (abscissa, stress) where the previous leg ended
    for cycle in range(cycles):
        for leg in (0, 1):
            xs, ys = [last[0]], [last[1]]
            for i in range(1, steps + 1):
                x = peak * (i / steps if leg == 0 else 1. - i / steps)
                if nodes is not None:
                    for k, p in zip(nodes, rest):
                        soft.set_dirichlet('brain', 100000 + int(k), p, (1e-6,) * 3, (x * p[2], 0., 0.))
                elif mode == 'shear':
                    soft.set_dirichlet('brain', 2, *face(L, 2, 1), (x * H, 0., 0.))
                else:
                    soft.set_dirichlet('brain', 2, *face(L, 2, 1), (0., 0., x * H), 4 if ideal else 7)
                world.tick()
                r = soft.report('brain')
                bad += not r['converged']
                worst = max(worst, r['residual'])
                if nodes is not None:
                    react = r['dirichlet']
                    force = sum(react[100000 + int(k)][0] for k, p in zip(nodes, rest) if p[2] > L - 1e-9)
                else:
                    force = r['dirichlet'][2][0 if mode == 'shear' else 2]
                xs.append(x)
                ys.append(force / (L * L) * 1e3)     # N / mm^2 = MPa -> kPa (nominal: reference area)
            last = (xs[-1], ys[-1])
            if cycle == cycles - 1:
                legs.append((np.asarray(xs), np.asarray(ys)))
    return {'loading': legs[0], 'unloading': legs[1], 'unconvergedTicks': bad,
            'maxResidual': worst, 'elements': n ** 3, 'ticksPerLeg': steps}


def a1_elastic_at(curve, xs):
    """The 'elastic' curve of the manifest (mean of the loading and unloading paths) and the loading path at xs."""
    xs = np.asarray(xs, float)
    sign = 1. if curve['loading'][0][-1] > 0 else -1.

    def at(x, y):
        order = np.argsort(sign * x)
        return np.interp(sign * xs, (sign * x)[order], y[order])

    load, unload = at(*curve['loading']), at(*curve['unloading'])
    return .5 * (load + unload), load


def a1_case(key, fast=False):
    case = CASES[key]
    g = gates()
    mode = case['loading']['mode']
    region = case['reference']['regionUsed']
    law, provenance = brain_law()
    cls = REGION_CLASS[region]
    young = law['youngsModulusPa'][cls] * law['modulusScale']
    xs, ref = (np.array(v) for v in zip(*case['reference']['points']))
    limit = case['tolerance']['nrmse_percent_max']

    def evaluate(**kw):
        c = a1_curve(mode, young, **kw)
        elastic, load = a1_elastic_at(c, xs)
        return c, elastic, load

    t0 = time.time()
    base, elastic, load = evaluate()
    err = nrmse(elastic, ref)
    peak_ref = ref[np.argmax(np.abs(ref))]
    peak_sim = elastic[np.argmax(np.abs(ref))]
    runs = {'baseline': float(peak_sim)}
    if not fast:
        runs['dt/2'] = float(evaluate(rate=80.)[1][np.argmax(np.abs(ref))])
        runs['h/2'] = float(evaluate(h=.5)[1][np.argmax(np.abs(ref))])
        runs['both'] = float(evaluate(h=.5, rate=80.)[1][np.argmax(np.abs(ref))])
    ideal = a1_elastic_at(a1_curve(mode, young, ideal=True), xs)[0]
    # The linear small-strain response of the homogeneous field at the law's equilibrium modulus (no Prony): the
    # tangent the reference curve is compared against at small strain.
    mu = young / (2 * (1 + law['poissonRatio'])) * 1e-3     # kPa
    tangent_ref = float(np.polyfit(xs[np.abs(xs) <= .021], ref[np.abs(xs) <= .021], 1)[0])
    status = PASS if err <= limit else FAIL
    dispersion = case['tolerance']['experimentalUncertainty']
    out = record(key, metric='response NRMSE (normalised by the reference peak), third-cycle elastic curve',
                 value=round(err, 2), gate=f'<= {limit} %', status=status,
                 reason=(f'{case["split"]["role"]}: {mode} of the {region} fit (law class {cls}, E {young:g} Pa); '
                         f'peak {peak_sim:.4f} kPa against {peak_ref:.4f} kPa ({pct(peak_sim, peak_ref):+.1f} %)'),
                 response={'strain': xs.tolist(), 'elasticKPa': elastic.round(6).tolist(),
                           'loadingKPa': load.round(6).tolist(), 'idealHomogeneousElasticKPa': ideal.round(6).tolist(),
                           'peakErrorPercent': round(pct(peak_sim, peak_ref), 2),
                           'idealNrmsePercent': round(nrmse(ideal, ref), 2),
                           'tangentAtSmallStrainKPa': {'reference': round(tangent_ref, 4),
                                                       'lawEquilibriumYoungKPa': round(3 * mu * (1 + law['poissonRatio']) / 1.5, 4),
                                                       'simulated': round(float(np.polyfit(xs[np.abs(xs) <= .021], elastic[np.abs(xs) <= .021], 1)[0]), 4)}},
                 reference={'pointsKPa': ref.tolist(), 'region': region,
                            'ogden': case['material']['simultaneousFit_protocol1_Table7'][region],
                            'derivation': 'verified 2026-12-14 against dW/dlambda (uniaxial) and dW/dgamma (shear) of '
                                          'the quoted W; see the manifest amendment q1Dec14'},
                 resolution={'element_mm': 1., 'elements': base['elements'], 'dt_s': 1 / 40.,
                             'solverTolerance': 1e-8, 'loadingRate': '2 mm/min crosshead', 'ticksPerLeg': base['ticksPerLeg'],
                             'cycles': 3, 'unconvergedTicks': base['unconvergedTicks'],
                             'maxResidual': base['maxResidual']},
                 refinement=refinement(f'elastic stress at strain {xs[np.argmax(np.abs(ref))]:g}', runs) if not fast else None,
                 parameters=[{'name': f'youngsModulusPa.{cls}', 'value': young, 'evidence': provenance[f'youngsModulusPa.{cls}']},
                             {'name': 'poissonRatio', 'value': law['poissonRatio'], 'evidence': provenance['poissonRatio']},
                             {'name': 'prony', 'value': law['prony'], 'evidence': provenance['prony']}],
                 dispersion=dispersion, seconds=round(time.time() - t0, 1),
                 converged=base['unconvergedTicks'] == 0)
    if 'inside experimental scatter' in case['metric'].get('experimentalUncertaintyRule', '') and status == FAIL:
        out['scatterNote'] = ('the reference is a fit; inter-specimen SD of mu is 30-45 % of the mean; the error is '
                              'reported beside it, the gate is not widened')
    return out


def a1_calibration():
    """Separate, labelled line: the existing law's single modulus scale chosen on A1a (least squares on the elastic
    curve; the response is linear in the modulus under prescribed displacements), applied unchanged to A1b and A1c.
    No default is changed."""
    law, _ = brain_law()
    out = {}
    curves = {}
    for key in ('A1a', 'A1b', 'A1c'):
        case = CASES[key]
        cls = REGION_CLASS[case['reference']['regionUsed']]
        young = law['youngsModulusPa'][cls] * law['modulusScale']
        xs, ref = (np.array(v) for v in zip(*case['reference']['points']))
        curves[key] = (case, young, xs, ref)
    case, young, xs, ref = curves['A1a']
    elastic = a1_elastic_at(a1_curve(case['loading']['mode'], young), xs)[0]
    scale = float(np.dot(elastic, ref) / np.dot(elastic, elastic))
    for key, (case, young, xs, ref) in curves.items():
        sim = a1_elastic_at(a1_curve(case['loading']['mode'], young, scale=scale), xs)[0]
        out[key] = {'nrmsePercent': round(nrmse(sim, ref), 2),
                    'peakErrorPercent': round(pct(sim[np.argmax(np.abs(ref))], ref[np.argmax(np.abs(ref))]), 2),
                    'role': case['split']['role']}
    return {'label': 'CALIBRATION OF THE EXISTING LAW ON A1a ONLY (modulusScale); NOT a default, the lead decides',
            'modulusScale': round(scale, 4), 'equilibriumYoungPa': {c: round(law['youngsModulusPa'][c] * scale, 1)
                                                                   for c in ('grey', 'white')},
            'results': out}


# =====================================================================================================================
# Numerical verification: the contact family's analytic indentation (every force-depth result depends on it)
# =====================================================================================================================

def indentation_block(fast=False):
    import test_physics_contact as C
    nat = native()
    rows = []
    a, half = 2., 10.

    def run(kind, d, h, coefficient=25.):
        spacing, cpe = (1., 2) if h == 2. else (h, 1)    # 2 mm elements are two 1 mm cells (the Sandbox's)
        size = tuple(int(round(v / spacing)) for v in (48., 48., 32.))
        tool = dict(id='tool', toolShape=C.punch(a) if kind == 'flat' else C.sphere(a))
        scene = C.scene_of(size, spacing=spacing, cpe=cpe, tools=[tool])
        top = 32. - spacing / 8.                 # the outermost sub-sample centres
        centre = np.array([24., 24., top])
        world = nat.World(scene, C.hands(right=('tool', centre + [0., 0., 1.])))
        world.contact.set_parameters({'autoRegion': False, 'penaltyCoefficient': coefficient})
        world.soft.set_parameters({'maxElements': 40000, 'workers': WORKERS})
        world.soft.declare('brain', centre, (half, half, half))
        C.place(world, 'right', centre - [0., 0., d])
        previous, n = None, 0
        for n in range(1, 61):
            world.tick()
            force = world.contact.hand('right')['softForceN'][2]
            if previous is not None and abs(force - previous) < 1e-3 * abs(force):
                break
            previous = force
        report = world.soft.report('brain')
        depth = top - world.contact.hand('right')['position'][2]
        analytic = (2. * a * C.e_star() * depth if kind == 'flat'
                    else 4. / 3. * C.e_star() * math.sqrt(a) * depth ** 1.5)
        return dict(kind=kind, h=h, d=d, forceN=force, analyticN=analytic, errorPercent=pct(force, analytic),
                    ticks=n, elements=report['elements'], converged=bool(report['converged']),
                    residual=report['residual'])

    hs = (2., 1.) if fast else (2., 1., .5)
    for kind in ('flat', 'sphere'):
        for d in (.25, .5, 1.):
            for h in hs:
                rows.append(run(kind, d, h))
    table = {}
    for r in rows:
        table.setdefault((r['kind'], r['d']), {})[r['h']] = r['forceN']
    changes = []
    for (kind, d), by in table.items():
        for a_, b_ in ((2., 1.), (1., .5)):
            if a_ in by and b_ in by:
                changes.append({'kind': kind, 'depthMm': d, 'from_mm': a_, 'to_mm': b_,
                                'changePercent': round(change(by[a_], by[b_]), 2)})
    limit = gates()['refine']
    passing = {}
    for c in changes:
        passing.setdefault(c['to_mm'], []).append(c['changePercent'] <= limit)
    return {'id': 'IND', 'caseId': 'contact-analytic-indentation (tests/test_physics_contact.py, not a manifest case)',
            'group': 'verification', 'role': 'numerical verification', 'referenceEvidence': 'analytic-exact',
            'metric': 'force error against the analytic flat punch (F = 2 a E* d) and Hertz (4/3 E* sqrt(R) d^1.5); '
                      'change under h -> h/2',
            'rows': [{k: (round(v, 5) if isinstance(v, float) else v) for k, v in r.items()} for r in rows],
            'refinementChanges': changes,
            'status': PASS if all(c['changePercent'] <= limit for c in changes) else FAIL,
            'reason': 'refinement gate per pair of meshes (2 -> 1 mm, 1 -> 0.5 mm): ' + ', '.join(
                f'{to:g} mm {"PASS" if all(v) else "FAIL"}' for to, v in sorted(passing.items(), reverse=True)),
            'resolution': {'punchRadius_mm': a, 'activeBoxHalf_mm': half, 'dt_s': 1 / 40., 'penaltyCoefficient': 25.,
                           'solverTolerance': 1e-8, 'quasiStatic': 'elastic law without Prony: dt does not enter'},
            'gate': f'<= {limit} % change h -> h/2', 'value': max(c['changePercent'] for c in changes)}


# =====================================================================================================================
# Group C: rigid bodies (tests/test_physics_rigid.py)
# =====================================================================================================================

def c_cases(fast=False):
    import test_physics_rigid as R
    analytic = gates()['analytic']
    out = []
    spec = {'C1': (R.test_free_fall, R.C1, r'C1 ([\d.]+) ms\s+position ([\deE.+-]+)%\s+speed ([\deE.+-]+)%',
                   'max error of position and speed at 0.1 s over two postures'),
            'C2': (R.test_hinged_plate, R.C1, r'C2 ([\d.]+) ms\s+torque ([\deE.+-]+)%\s+acceleration ([\deE.+-]+)%',
                   'max error of hinge torque and released angular acceleration'),
            'C3': (R.test_collision, R.C3, r'C3 ([\d.]+) ms\s+velocity ([\deE.+-]+)%\s+momentum ([\deE.+-]+)%',
                   'max error of post-impact velocity, momentum and energy (e 0, 0.5, 1)'),
            'C4': (R.test_thin_plate, R.C4, r'C4 ([\d.]+) ms\s+crossing (\d+)\s+depth ([\deE.+-]+) mm',
                   'tunnelling events and deepest penetration at 0.1, 1 and 5 m/s')}
    for key, (fn, sweep_case, pattern, metric) in spec.items():
        case = CASES[key]
        results = {}
        ok_all, why = True, None
        t0 = time.time()
        for dt in sweep_case['loading']['dtSweep_s']:
            ok, text, error = unit(fn, dt)
            ok_all &= ok
            why = why or error
            m = re.search(pattern, text)
            results[dt] = [float(v) for v in m.groups()[1:]] if m else None
        dts = sorted(results, reverse=True)
        if key == 'C4':
            value = max(v[1] for v in results.values())
            crossings = sum(v[0] for v in results.values())
            gate = f'0 crossings, penetration <= {case["tolerance"]["penetration_mm_max"]} mm'
        else:
            value = max(max(v) for v in results.values())
            gate = f'<= {analytic} %'
        # The swept time steps are the refinement; the key output's change is bounded by the errors' difference.
        runs = {f'dt {dt * 1e3:g} ms': v for dt, v in results.items()}
        out.append(record(key, metric=metric, value=value, gate=gate, status=PASS if ok_all else FAIL,
                          reason=(why or f'unit assertions hold at every dt of the frozen sweep '
                                         f'{[d * 1e3 for d in dts]} ms'),
                          response=runs,
                          resolution={'dtSweep_s': dts, 'geometry': 'exact primitives (sphere, box, plane)'},
                          refinement={'keyOutput': 'analytic error at each frozen dt',
                                      'runs': runs, 'status': PASS if ok_all else FAIL,
                                      'note': 'time: the frozen dt sweep (each within the analytic gate, so the key '
                                              'output changes by less than the sum of two errors). Space: NOT '
                                              'APPLICABLE, rigid bodies are exact primitives with no mesh.'},
                          parameters=[{'name': 'g', 'value': case['loading'].get('g_m_per_s2', 9.80665),
                                       'evidence': 'analytic-exact'}],
                          dispersion='none (analytic)', seconds=round(time.time() - t0, 1), converged=True))
        if key == 'C4':
            out[-1]['response']['crossings'] = crossings
    return out


# =====================================================================================================================
# Group E: fluid (tests/test_physics_fluid.py)
# =====================================================================================================================

def e_cases(fast=False):
    import test_physics_fluid as F
    out = []
    # E1 (h = 25, 12.5, 5 ms in the unit) and a finer spatial cavity (0.5 mm cells) here.
    t0 = time.time()
    ok, text, why = unit(F.test_e1_conservation_fixture_exactly_as_frozen)
    rows = floats(r'\[E1 h=([\d.]+) ms\] in ([\d.]+) mL, aspirated ([\d.]+) mL, spilled ([\d.]+) mL, final ([\d.]+) '
                  r'mL, residual ([\deE.+-]+) %', text)
    residual = max(r[5] for r in rows) if rows else None
    finals = {f'h {r[0]:g} ms': r[4] for r in rows}
    out.append(record('E1', metric='fluid balance residual (% of handled volume), no negative cell',
                      value=residual, gate=f'<= {gates()["fluid"]} %', status=PASS if ok else FAIL,
                      reason=why or 'residual 0 quanta at every substep; 10 in, 3 aspirated, 2 spilled, 5 final',
                      response={'byStep': [dict(zip(('h_ms', 'in_mL', 'aspirated_mL', 'spilled_mL', 'final_mL',
                                                     'residualPercent'), r)) for r in rows]},
                      resolution={'cell_mm': 1., 'subSamples': 4, 'substeps_ms': [r[0] for r in rows]},
                      refinement=refinement('final volume (mL)', {'baseline': finals.get('h 25 ms'),
                                                                   'dt/2': finals.get('h 12.5 ms'),
                                                                   'dt/5': finals.get('h 5 ms'), 'h/2': None},
                                            note='space NOT RUN: the ledger is integer quanta of each cell\'s open '
                                                 'sub-samples, exact at any cell size; the unit fixture is fixed at 1 mm'),
                      parameters=[{'name': p, 'value': v[0], 'evidence': v[1]} for p, v in
                                  list(physics_world.FLUID_PARAMETERS.items())[:3]],
                      dispersion='none (analytic)', seconds=round(time.time() - t0, 1), converged=True))
    for key, fn, pattern, what in (
            ('E2', F.test_e2_bleeding_reproduces_the_analytic_pressure_flow_law,
             r'\[E2 r ([\d.]+) mm, ([\d.]+) mmHg\] law ([\d.]+) mm\^3/s, bled ([\d.]+) mm\^3/s, reference ([\d.]+): '
             r'error ([\d.]+) % \(bled ([\d.]+) %', 'max error of the law and of the bled volume over the frozen points'),
            ('E3', F.test_e3_suction_flow_reproduces_the_analytic_pressure_flow_law,
             r'\[E3 bore ([\d.]+) mm, ([\d.]+) mmHg\] law ([\d.]+) mL/s, drawn ([\d.]+) mL/s, reference ([\d.]+) mL/s: '
             r'error ([\d.]+) % \(drawn ([\d.]+) %', 'max error of the law and of the drawn volume over the frozen points')):
        t0 = time.time()
        ok, text, why = unit(fn)
        rows = floats(pattern, text)
        value = max(max(r[5], r[6]) for r in rows) if rows else None
        out.append(record(key, metric=what, value=value, gate=f'<= {gates()["analytic"]} % (analytic)',
                          status=PASS if ok else FAIL,
                          reason=(why or 'analytic Hagen-Poiseuille plus entrance law reproduced; the measured '
                                         '(in vivo / device) response is NOT MEASURED'),
                          response={'points': [list(r) for r in rows]},
                          resolution={'cell_mm': 1., 'dt_s': 1 / 40., 'substeps': 1},
                          refinement={'keyOutput': 'flow', 'status': 'NOT APPLICABLE',
                                      'note': 'a law evaluated per substep from the opening and pressure: no '
                                              'discretisation error to refine (the bled/drawn volume over one tick '
                                              'is the check above)'},
                          dispersion='none (analytic)', seconds=round(time.time() - t0, 1), converged=True,
                          notMeasured=CASES[key]['reference'].get('measured', 'measured response NOT MEASURED')))
    t0 = time.time()
    ok, text, why = unit(F.test_e4a_calibration_and_the_held_out_e4b)
    cal = floats(r'\[E4a calibration\].*?at full dose ([\d.]+) mmHg against ([\d.]+) mmHg', text)
    held = re.findall(r'\[E4b held out, run once\] (\S+) \(([\d.]+) mm\): ([\d.]+) mmHg against ([\d.]+) mmHg: '
                      r'error ([\d.]+) %', text)
    e4a = CASES['E4a']
    if cal:
        sim, target = cal[0]
        out.append(record('E4a', metric='burst pressure at full dose against the 1-6 mm, 35 N mean (calibration)',
                          value=round(abs(pct(sim, target)), 2), gate=f'<= {gates()["peak"]} %',
                          status=PASS if abs(pct(sim, target)) <= gates()['peak'] else FAIL,
                          reason='calibration case: the seal strength was chosen on it (manifest amendment wetFieldDec14)',
                          response={'burstMmHg': sim}, reference={'burstMmHg': target},
                          resolution={'dt_s': 1 / 40., 'cell_mm': 1.},
                          refinement={'keyOutput': 'burst pressure', 'status': 'NOT APPLICABLE',
                                      'note': 'Laplace burst P = S phi / r of the declared calibre: closed form of the '
                                              'seal share, no discretisation'},
                          parameters=[{'name': 'sealStrengthNPerMm', 'value': physics_world.FLUID_PARAMETERS[
                              'sealStrengthNPerMm'][0], 'evidence': 'calibrated on E4a'}],
                          dispersion=str(e4a['reference']['values']['d_1_6mm']), seconds=round(time.time() - t0, 1),
                          converged=True))
    if held:
        errors = [float(r[4]) for r in held]
        out.append(record('E4b', metric='burst pressure error by calibre group (held out, run once after freeze)',
                          value=max(errors), gate=f'<= {gates()["peak"]} %',
                          status=FAIL if max(errors) > gates()['peak'] else PASS,
                          reason='; '.join(f'{r[0]} ({r[1]} mm) {float(r[2]):.1f} against {r[3]} mmHg '
                                           f'({float(r[4]):.0f} %)' for r in held),
                          response={r[0]: float(r[2]) for r in held}, reference={r[0]: float(r[3]) for r in held},
                          resolution={'dt_s': 1 / 40., 'cell_mm': 1.},
                          refinement={'keyOutput': 'burst pressure', 'status': 'NOT APPLICABLE',
                                      'note': 'closed-form Laplace burst of the declared calibre'},
                          dispersion=CASES['E4b']['tolerance'].get('note', 'standard deviations NOT READ'),
                          seconds=0., converged=True))
    return out


# =====================================================================================================================
# The table
# =====================================================================================================================

def fmt(v, digits=3):
    if v is None:
        return '—'
    if isinstance(v, float):
        return f'{v:.{digits}g}'
    return str(v)


def refinement_text(r):
    if not r:
        return '—'
    parts = [f'{k} {fmt(v, 2)} %' for k, v in (r.get('changePercent') or {}).items() if v is not None]
    return f'{r["status"]}' + (f' ({", ".join(parts)})' if parts else '')


def markdown(results):
    lines = ['| Case | Role | Metric | Value | Gate | Status | Refinement | Reference evidence |',
             '| --- | --- | --- | ---: | --- | --- | --- | --- |']
    for r in results:
        value = r.get('value')
        lines.append(f'| {r["id"]} | {r["role"]} | {r["metric"]} | {fmt(value)} | {r.get("gate") or "—"} | '
                     f'**{r["status"]}** | {refinement_text(r.get("refinement"))} | {r["referenceEvidence"]} |')
    counts = {}
    for r in results:
        counts[r['status']] = counts.get(r['status'], 0) + 1
    lines.append('')
    lines.append('Counts: ' + ', '.join(f'{k} {v}' for k, v in sorted(counts.items())))
    return '\n'.join(lines)


RUNNERS = {}


def runner(*keys, slow=False):
    def wrap(fn):
        for key in keys:
            RUNNERS[key] = (fn, slow)
        return fn
    return wrap


runner('A1a')(lambda fast: [a1_case('A1a', fast)])
runner('A1b')(lambda fast: [a1_case('A1b', fast)])
runner('A1c')(lambda fast: [a1_case('A1c', fast)])
runner('IND', slow=True)(lambda fast: [indentation_block(fast)])
runner('C1', 'C2', 'C3', 'C4')(c_cases)
runner('E1', 'E2', 'E3', 'E4a', 'E4b')(e_cases)


def run(keys=None, fast=False, log=print):
    results, done = [], set()
    order = [k for k in RUNNERS if keys is None or k in keys]
    for key in order:
        fn, slow = RUNNERS[key]
        if fn in done or (fast and slow and keys is None):
            continue
        done.add(fn)
        t0 = time.time()
        produced = fn(fast)
        log(f'[q1] {", ".join(r["id"] for r in produced)}: '
            f'{", ".join(r["status"] for r in produced)} ({time.time() - t0:.1f} s)')
        results.extend(r for r in produced if keys is None or r['id'] in keys or key in keys)
    return results


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--cases', help='comma-separated case keys (A1a, B1, C3, IND, ...)')
    parser.add_argument('--fast', action='store_true', help='no refinement runs; skip the slow cases')
    parser.add_argument('--out', default=str(OUT), help='output directory')
    parser.add_argument('--calibration', action='store_true', help='also the labelled A1a calibration line')
    args = parser.parse_args(argv)
    native()
    keys = set(args.cases.split(',')) if args.cases else None
    results = run(keys, args.fast)
    payload = {'schema': 'resectionlab.physics-reference-results.v1', 'manifest': str(MANIFEST_PATH.relative_to(ROOT)),
               'manifestFrozen': MANIFEST['frozen'], 'build': (physics_world.receipt() or {}).get('binarySha256'),
               'staleSources': __import__('os').environ.get(physics_world.STALE_SOURCES) == '1',
               'fast': args.fast, 'gates': gates(), 'results': results}
    if args.calibration or (keys is None and not args.fast):
        payload['a1Calibration'] = a1_calibration()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    name = 'results' if keys is None else 'results-' + '-'.join(sorted(keys))
    (out / f'{name}.json').write_text(json.dumps(payload, indent=1, default=float))
    table = markdown(results)
    (out / f'{name}.md').write_text(table + '\n')
    print(table)
    if 'a1Calibration' in payload:
        print(json.dumps(payload['a1Calibration'], indent=1))
    return payload


if __name__ == '__main__':
    main()
