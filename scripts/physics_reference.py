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
    .venv/bin/python scripts/physics_reference.py --steering-check BEFORE.json AFTER.json --out DIR

Results: ``testcases/outputs/sandbox-20261214/q1/results.json`` and ``results.md`` (git-ignored); the Markdown table
is also printed. Heavy runs are sequential and use two solver workers.
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import math
import os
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
BRAIN_LAW = 'linear-corotational'
PROBE_CONTACT_REVISION = 3
SOLVER_REVISION = 1
MESH_CONTACT = False
PROGRESS = False
T0 = time.time()
PASS, FAIL, NM, NR, NG = 'PASS', 'FAIL', 'NOT MEASURED', 'NOT RUN', 'NOT GATEABLE'
EMPTY_GRID = {'subSamplesPerAxis': 4, 'bandMm': 2., 'pialDistanceQuantumMm': 0., 'law': 'none',
              'declarationJson': '{}', 'piaCells': np.zeros(0, np.int64), 'piaValues': np.zeros((0, 64), np.int8),
              'startEmptied': np.zeros(0, np.int64), 'startCells': np.zeros(0, np.int64),
              'startMasks': np.zeros(0, np.uint64), 'startRemovedByLabel': {}}


def native():
    if not physics_world.available():
        raise SystemExit(f'native physics world unavailable: {physics_world.unavailable_reason()}')
    return physics_world.module()


def stale_sources():
    """The physics source files that differ from the build receipt (numbers taken with
    RESECTIONLAB_PHYSICS_STALE_SOURCES=1 come from the binary built before those edits)."""
    from resectionlab import build_physics_native as recipe
    receipt = physics_world.receipt() or {}
    built = receipt.get('sources') or {}
    binary = Path(physics_world.module().__file__).parent
    now = recipe.source_digests(binary)
    return sorted(k for k in set(built) | set(now) if built.get(k) != now.get(k))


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
    if BRAIN_LAW == physics_world.OGDEN_ELASTIC:
        law.update(poissonRatio=physics_world.ELASTIC_NU, prony=[])
        return law, dict(v4.PROVENANCE, poissonRatio='assumed grid, selected on A1a only',
                         prony='none, Budday 2017 third-cycle elastic mean')
    return law, v4.PROVENANCE


REGION_CLASS = {'CR': 'white', 'CC': 'white', 'BG': 'grey', 'C': 'grey'}   # the law's two brain classes


def ogden_values(site='C', nu=.495):
    mu, alpha = physics_world.ogden_parameters(site, BRAIN_LAW if BRAIN_LAW == physics_world.OGDEN_ELASTIC else 'ogden-1')
    return 2000. * (1. + nu) * mu, alpha


def block_checks(key):
    """Stability, independent rate transfer and a relaxation hold, separate from the frozen cases."""
    law, _ = brain_law()
    rows = []
    site = 'CR' if key == 'STABILITY' else 'C'
    young, alpha = ogden_values(site)
    if key == 'STABILITY':
        trials = [(mode, peak, h, rate, rate) for mode, peak in (
            ('compression', -.30), ('tension', .30), ('shear', .50)) for h in (2, 1) for rate in (40, 80)]
    elif key == 'TRANSFER':
        # Homogeneous frictionless axial response, no inertia. Thirty increments at each published rate.
        trials = [('compression', -.3, 5, 100 * speed, 30) for speed in (30, 60, 90)]
    else:
        trials = [('shear', .05, 2, 40, 1)]
    for mode, peak, h, rate, steps in trials:
        world, L = cube_world(4 // h if key == 'STABILITY' else 1, h, young, law['poissonRatio'],
                              law['prony'], rate, alpha)
        soft = world.soft
        if key == 'TRANSFER':
            for axis in range(3):
                soft.set_dirichlet('brain', axis + 10, *face(L, axis, 0), (0.,) * 3, 1 << axis)
        else:
            soft.set_dirichlet('brain', 1, *face(L, 2, 0), (0.,) * 3)
        bad = invalid = backtracks = cg = newton = 0
        curve = []
        for i in range(1, steps + 1 + (800 if key == 'HOLD' else 0)):
            move = L * peak * min(i / steps, 1.)
            value = (move, 0., 0.) if mode == 'shear' else (0., 0., move)
            soft.set_dirichlet('brain', 2, *face(L, 2, 1), value, 4 if key == 'TRANSFER' else 7)
            world.tick()
            rep = soft.report('brain')
            bad += not rep['converged']
            invalid += rep['invalidTrials']
            backtracks += rep['backtracks']
            cg += rep['totalIterations']
            newton += rep['rotationIterations']
            curve.append(1000. * rep['dirichlet'][2][0 if mode == 'shear' else 2] / L**2)
        row = dict(mode=mode, hMm=h, rateHz=rate, ticks=i, peakStrain=peak, unconvergedTicks=bad,
                   invalidTrials=invalid, backtracks=backtracks, newton=newton, cg=cg, nominalKPa=curve,
                   lastResidual=rep['residual'])
        if key == 'TRANSFER':
            mean, sd = [(8.83, 1.94), (12.8, 3.10), (16., 1.41)][len(rows)]
            row.update(ratePerS=rate / 100., meanKPa=mean, sdKPa=sd, errorPercent=pct(-min(curve), mean))
        if key == 'HOLD':
            mu, exponent = physics_world.OGDEN_1[site]
            lam = (peak + math.sqrt(peak**2 + 4.)) / 2.
            tau = 2 * mu / exponent * (lam**exponent - lam**-exponent) / math.sqrt(peak**2 + 4.)
            ticks = np.arange(1, len(curve) + 1)
            exact = tau * (1 + sum(r * np.exp(-ticks / (rate * t)) for r, t in law['prony']))
            discrete = tau * (1 + sum(r * (t / (t + 1 / rate))**ticks for r, t in law['prony']))
            row.update(maxContinuousErrorPercent=float(np.max(abs(curve / exact - 1)) * 100),
                       maxDiscreteErrorPercent=float(np.max(abs(curve / discrete - 1)) * 100))
        rows.append(row)
    bad = sum(r['unconvergedTicks'] for r in rows)
    return record(key, metric='unconverged ticks', value=bad, gate='0' if key == 'STABILITY' else None,
                  referenceEvidence={'STABILITY': 'numerical', 'TRANSFER': 'Rashid 2012 Fig. 5, porcine, transfer only',
                                     'HOLD': 'assumed Prony branches'}[key],
                  status=(FAIL if bad else PASS) if key == 'STABILITY' else NG, rows=rows, converged=not bad,
                  reason='Ogden ' + site + ' block, ' + str(sum(r['ticks'] for r in rows)) + ' ticks')


def cube_world(n, h, young, nu, prony, rate, alpha=None):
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
    if alpha is not None:
        soft['regions'][0].update(materialLaw='ogden-1', ogdenAlpha=[alpha])
        if BRAIN_LAW == physics_world.OGDEN_ELASTIC:
            soft['regions'][0]['provenanceJson'] = json.dumps({'brainLaw': BRAIN_LAW})
    if SOLVER_REVISION in (5, 6):
        soft['solverRevision'] = SOLVER_REVISION
    scene = nat.Scene(labels, affine, [{'id': 1, 'material': 'soft_tissue'}], [], EMPTY_GRID, soft)
    world = nat.World(scene, None, rate)
    if SOLVER_REVISION == 4:
        select_solver(world)
    world.soft.set_parameters({'workers': WORKERS, 'lawRevision': 2})
    L = n * h
    world.soft.declare('brain', (L / 2,) * 3, (L / 2 + 1.,) * 3)
    return world, L


def face(L, axis, side):
    centre, half = [L / 2.] * 3, [L / 2. + 1e-6] * 3
    centre[axis], half[axis] = side * L, 1e-6
    return centre, half


def a1_curve(mode, young, *, h=1., rate=40., scale=1., cycles=3, ideal=False, alpha=None):
    """Three load-unload cycles of the bonded 5 mm cube at 2 mm/min (the manifest's fixture) through the soft family;
    returns the third cycle's loading, unloading and 'elastic' (their mean) nominal stress in kPa against strain (or
    amount of shear), and the solver's convergence. ``ideal``: the homogeneous field instead of the bonded plates
    (rollers for compression/tension, every boundary node prescribed for shear): a diagnostic, not the fixture."""
    case = CASES['A1a']
    law, _ = brain_law()
    H = float(re.match(r'(\d+)', case['geometry']['specimen_mm'])[1])
    speed = float(re.match(r'([\d.]+) mm/min', case['loading']['rate'])[1]) / 60.
    n = int(round(H / h))
    world, L = cube_world(n, h, young * scale, law['poissonRatio'], law['prony'], rate, alpha)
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
    legs, bad, worst, corrections = [], 0, 0., 0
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
                corrections += r['rotationIterations']
                if ideal and not r['converged']:
                    # Rollback can discard the reactions. Do not supply a
                    # synthetic zero or score a partial diagnostic curve.
                    force = None
                elif nodes is not None:
                    react = r['dirichlet']
                    force = sum(react[100000 + int(k)][0] for k, p in zip(nodes, rest) if p[2] > L - 1e-9)
                else:
                    force = r['dirichlet'][2][0 if mode == 'shear' else 2]
                xs.append(x)
                ys.append(None if force is None else force / (L * L) * 1e3)     # N / mm^2 = MPa -> kPa (nominal: reference area)
            last = (xs[-1], ys[-1])
            if cycle == cycles - 1:
                legs.append((np.asarray(xs), np.asarray(ys)))
    return {'loading': legs[0], 'unloading': legs[1], 'unconvergedTicks': bad,
            'maxResidual': worst, 'rotationIterations': corrections, 'elements': n ** 3, 'ticksPerLeg': steps}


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
    alpha = None
    if BRAIN_LAW in ('ogden-1', physics_world.OGDEN_ELASTIC):
        young, alpha = ogden_values(region, law['poissonRatio'])
        provenance = {**provenance, f'youngsModulusPa.{cls}': 'derived: simultaneous Table 7, E = 2 mu (1 + nu)'}
        if BRAIN_LAW == physics_world.OGDEN_ELASTIC and region == 'CR':
            provenance[f'youngsModulusPa.{cls}'] += f', CR mu scaled ×{physics_world.ELASTIC_CR_SCALE} on A1a only'
    checks = []
    xs, ref = (np.array(v) for v in zip(*case['reference']['points']))
    limit = case['tolerance']['nrmse_percent_max']

    def evaluate(**kw):
        c = a1_curve(mode, young, alpha=alpha, **kw)
        checks.append({k: v for k, v in c.items() if k not in ('loading', 'unloading')})
        if PROGRESS:
            print(key, kw, checks[-1], file=sys.stderr, flush=True)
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
    diagnostic = a1_curve(mode, young, ideal=True, alpha=alpha)
    ideal = None if diagnostic['unconvergedTicks'] else a1_elastic_at(diagnostic, xs)[0]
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
                           'loadingKPa': load.round(6).tolist(), 'idealHomogeneousElasticKPa': None if ideal is None else ideal.round(6).tolist(),
                           'peakErrorPercent': round(pct(peak_sim, peak_ref), 2),
                           'idealNrmsePercent': None if ideal is None else round(nrmse(ideal, ref), 2),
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
                             'maxResidual': base['maxResidual'], 'softLawRevision': 2, 'rotationIterations': base['rotationIterations']},
                 refinement=refinement(f'elastic stress at strain {xs[np.argmax(np.abs(ref))]:g}', runs) if not fast else None,
                 parameters=[{'name': f'youngsModulusPa.{cls}', 'value': young, 'evidence': provenance[f'youngsModulusPa.{cls}']},
                             {'name': 'poissonRatio', 'value': law['poissonRatio'], 'evidence': provenance['poissonRatio']},
                             {'name': 'prony', 'value': law['prony'], 'evidence': provenance['prony']}],
                 dispersion=dispersion, seconds=round(time.time() - t0, 1),
                 converged=base['unconvergedTicks'] == 0)
    out.update(materialLaw=BRAIN_LAW, solverChecks=checks)
    if ideal is None:
        out['idealDiagnostic'] = dict(status=FAIL, unconvergedTicks=diagnostic['unconvergedTicks'],
                                      maxResidual=diagnostic['maxResidual'])
    if alpha is not None:
        out['parameters'].append({'name': 'ogdenAlpha', 'value': alpha, 'evidence': 'Budday 2017 Table 7 simultaneous'})
        out['converged'] = all(c['unconvergedTicks'] == 0 for c in checks)
        out['gate'] = 'NRMSE and peak <= 20%, refinement <= 5%, all ticks converged'
        if (not out['converged'] or abs(pct(peak_sim, peak_ref)) > g['peak'] or
                (not fast and out['refinement']['status'] != PASS)):
            out['status'] = FAIL
        elif fast and out['status'] == PASS:
            out['status'] = 'PARTIAL'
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
# Group A2a, A3: tensile constituents (the soft family's dura and scalp layer regions)
# =====================================================================================================================

def layer_region(layer, label=1, **override):
    """The scene builder's soft region of ``layer`` ('scalp' or 'dura', physics_world.LAYER_PARAMETERS) for one
    label, with its cutting numbers (physics_world.CUTTING_PARAMETERS)."""
    table, common = physics_world.LAYER_PARAMETERS[layer], physics_world.LAYER_COMMON
    region = {'name': layer, 'labels': [label], 'youngPa': [float(table['youngPa'][0])],
              'poissonRatio': float(table['poissonRatio'][0]), 'prony': list(table['prony'][0]),
              'robinCoefficient': common['robinCoefficient'][0], 'slidingPenaltyRatio': common['slidingPenaltyRatio'][0],
              'slidingLabels': [], 'cellsPerElement': 1, 'contusionStrain': common['contusionStrain'][0],
              'contusionDoseStrainSeconds': 1., 'tensileTearStrain': float(table['tensileTearStrain'][0])}
    region.update(override)
    numbers = {k: float(v) for k, (v, _) in physics_world.CUTTING_PARAMETERS[layer].items()}
    return region, numbers


def strip_test(layer, *, h, rate=40., thickness, width=4., length=10., stretch):
    """A rectangular gauge strip (the dog-bone's dimensions were not extracted) clamped at both ends; one clamp moved
    at the manifest's 20 mm/min to ``stretch`` nominal strain. Strain as by DIC: the relative displacement of two
    mid-gauge material points (L/4 and 3L/4 on the axis). Returns the curve and the failure ledger."""
    nat = native()
    n = [max(1, int(round(v / h))) for v in (length, width, thickness)]
    dims = [c * h for c in n]
    margin = 2
    labels = np.zeros([c + 2 * margin for c in n], np.uint16)
    labels[margin:margin + n[0], margin:margin + n[1], margin:margin + n[2]] = 1
    affine = np.eye(4) * h
    affine[3, 3] = 1.
    affine[:3, 3] = (.5 - margin) * h
    region, numbers = layer_region(layer)
    scene = nat.Scene(labels, affine, [{'id': 1, 'material': 'soft_tissue', **numbers}], [], EMPTY_GRID,
                      {'regions': [region]})
    world = nat.World(scene, None, rate)
    if SOLVER_REVISION == 4:
        select_solver(world)
    soft = world.soft
    soft.set_parameters({'workers': WORKERS, 'maxElements': 40000, 'lawRevision': 3})
    centre = [d / 2 for d in dims]
    soft.declare(layer, centre, [d / 2 + 1. for d in dims])
    speed = float(re.search(r'crosshead ([\d.]+) mm/min', CASES['A2a']['loading']['rate'])[1]) / 60.
    steps = int(round(stretch * dims[0] / speed * rate))
    fixed = ([0., centre[1], centre[2]], [1e-6, dims[1] / 2 + 1e-6, dims[2] / 2 + 1e-6])
    moving = ([dims[0], centre[1], centre[2]], fixed[1])
    soft.set_dirichlet(layer, 1, *fixed, (0., 0., 0.))
    gauge = np.array([[dims[0] / 4, centre[1], centre[2]], [3 * dims[0] / 4, centre[1], centre[2]]])
    rows, bad, onset, corrections, bending = [], 0, None, 0, 0.
    first = stop = None
    for i in range(1, steps + 1):
        u = stretch * dims[0] * i / steps
        soft.set_dirichlet(layer, 2, *moving, (u, 0., 0.))
        world.tick()
        r = soft.report(layer)
        bad += not r['converged']
        corrections += r['rotationIterations']
        if r.get('fallback'):
            # The held state has no accepted reaction for this trial.
            # Keep the measured prefix and fail the run, never record
            # a zero force here as evidence of mechanical separation.
            stop = {'tick': i, 'residual': r['residual'], 'rounds': r['rounds'],
                    'rotationIterations': r['rotationIterations'], 'afterTear': first is not None}
            break
        d = soft.displacement_at(layer, gauge)
        dic = float((d[1][0] - d[0][0]) / (gauge[1][0] - gauge[0][0]))
        rows.append((u / dims[0], dic, r['dirichlet'][2][0] / (dims[1] * dims[2])))
        if first is None:
            # Symmetric thinning is physical. Measure flexure in the intact gauge only.
            nodes = soft.nodes(layer)
            mid = np.isclose(nodes['rest'][:, 2], centre[2])
            bending = max(bending, float(np.abs(nodes['u'][mid, 2]).max(initial=0.)))
            if onset is None and bending > .05 * dims[2]:
                onset = u / dims[0]
            if world.cutting.ledger()['lacerated']:
                first = {'tick': i, 'principalStrain': float(soft.strains(layer)['tensile'].max()),
                         'gaugeStrain': dic, 'cells': len(world.cutting.ledger()['lacerated'])}
        elif abs(rows[-1][2]) <= 1e-6 * max(row[2] for row in rows):
            break  # mechanically separated
    ledger = world.cutting.ledger()
    return {'rows': np.array(rows), 'dims': dims, 'elements': int(np.prod(n)), 'unconvergedTicks': bad,
            'lacerated': len(ledger['lacerated']), 'region': region, 'numbers': numbers, 'steps': len(rows), 'first': first,
            'outOfPlaneOnsetStrain': onset, 'rotationIterations': corrections, 'maxMidplaneMm': bending, 'stop': stop}


def tensile_case(key, layer, fast=False):
    case = CASES[key]
    g = gates()
    ref = case['reference']['values']
    E_ref = ref['elasticModulus_MPa'][0]
    S_key = 'tensileStrength_MPa' if 'tensileStrength_MPa' in ref else 'ultimateTensileStrength_MPa'
    S_ref, eps_ref = ref[S_key][0], ref['strainAtMaxForce_percent'][0] / 100.
    thickness = (float(re.search(r'thickness ([\d.]+)', case['geometry']['specimen'])[1])
                 if 'thickness ' in case['geometry']['specimen'] and layer == 'dura' else 2.)
    base_h = thickness / 2
    t0 = time.time()

    stopped = {}

    def measure(name, h, rate=40.):
        r = strip_test(layer, h=h, rate=rate, thickness=thickness, stretch=2 * eps_ref)
        if r['stop']:
            stopped[name] = r['stop']
        rows = r['rows']
        if len(rows) < 2 or np.count_nonzero((rows[:, 1] >= .01) & (rows[:, 1] <= .05)) < 2:
            return r, None
        intact = rows[:r['first']['tick']] if r['first'] else rows
        lin = (intact[:, 1] >= .01) & (intact[:, 1] <= .05)
        modulus = float(np.polyfit(intact[lin, 1], intact[lin, 2], 1)[0])
        _, strain, strength = rows[np.argmax(rows[:, 2])]
        return r, {'modulusMPa': modulus, 'strengthMPa': float(strength), 'strainAtPeak': float(strain)}

    r, metrics = measure('baseline', base_h)
    runs = {'baseline': metrics}
    valid = not r['unconvergedTicks'] and r['first'] is not None and r['outOfPlaneOnsetStrain'] is None
    if not fast:
        for name, (hh, rate) in {'dt/2': (base_h, 80.), 'h/2': (base_h / 2, 40.), 'both': (base_h / 2, 80.)}.items():
            rr, runs[name] = measure(name, hh, rate)
            valid &= not rr['unconvergedTicks'] and rr['first'] is not None and rr['outOfPlaneOnsetStrain'] is None
    if any(m is None for m in runs.values()):
        return record(key, status=FAIL, reason='Insufficient converged strip data for the modulus.',
                      response={'stopped': stopped, 'runs': runs}, converged=False)
    studies = {k: refinement(k, {name: m[k] for name, m in runs.items()}) for k in metrics}
    worst = {name: max(v['changePercent'][name] for v in studies.values()) for name in runs if name != 'baseline'}
    refined = all(v <= g['refine'] for v in worst.values())
    errors = {key: pct(metrics[key], ref_value) for key, ref_value in
              [('modulusMPa', E_ref), ('strengthMPa', S_ref), ('strainAtPeak', eps_ref)]}
    status = PASS if valid and refined and max(map(abs, errors.values())) <= g['peak'] else FAIL
    reason = (f'calibration, modulus {metrics["modulusMPa"]:.2f} MPa vs {E_ref}, '
              f'peak stress {metrics["strengthMPa"]:.3f} MPa vs {S_ref} ({errors["strengthMPa"]:+.2f} %), '
              f'DIC strain at peak {metrics["strainAtPeak"]:.2%} vs {eps_ref:.2%}. '
              f'First tear {r["first"]}. Converged intact gauge and subsequent tear in each run: {valid}.')
    if stopped:
        reason += f' Incomplete curves (metrics on accepted prefix only): {stopped}.'
    rows = r['rows']
    return record(key, metric='maximum absolute error in modulus, peak stress and DIC strain at peak (%)',
                  value=round(max(map(abs, errors.values())), 3),
                  gate=f'<= {g["peak"]} %, refinement <= {g["refine"]} %', status=status, reason=reason,
                  response={**metrics, 'errorPercent': errors, 'firstTear': r['first'], 'stopped': stopped,
                            'failed': r['first'] is not None, 'laceratedCells': r['lacerated'],
                            'finalStressMPa': float(rows[-1, 2]),
                            'curve': {'nominalStrain': rows[::max(1, len(rows) // 20), 0].round(4).tolist(),
                                      'dicStrain': rows[::max(1, len(rows) // 20), 1].round(4).tolist(),
                                      'stressMPa': rows[::max(1, len(rows) // 20), 2].round(4).tolist()},
                            'outOfPlaneOnsetStrain': r['outOfPlaneOnsetStrain'], 'maxMidplaneMm': r['maxMidplaneMm'],
                            'rotationIterations': r['rotationIterations']},
                  reference={'elasticModulus_MPa': ref['elasticModulus_MPa'], S_key: ref[S_key],
                             'strainAtMaxForce_percent': ref['strainAtMaxForce_percent']},
                  resolution={'softLawRevision': 3, 'element_mm': base_h, 'elements': r['elements'], 'dt_s': 1 / 40.,
                              'specimen_mm': r['dims'], 'specimenNote': 'rectangular gauge strip (dog-bone not extracted); '
                              + ('thickness from the manifest' if layer == 'dura' else 'thickness 2 mm fixture choice'),
                              'unconvergedTicks': r['unconvergedTicks']},
                  refinement={'keyOutput': 'worst of modulus, peak stress and strain at peak', 'runs': runs,
                              'changePercent': worst, 'studies': studies, 'status': PASS if refined else FAIL,
                              'limitPercent': g['refine']} if not fast else None,
                  parameters=[{'name': k, 'value': v[0], 'evidence': v[1]} for k, v in
                              physics_world.LAYER_PARAMETERS[layer].items() if k in ('youngPa', 'poissonRatio',
                                                                                      'tensileTearStrain')],
                  dispersion=f'modulus SD {ref["elasticModulus_MPa"][1]} MPa, strength SD {ref[S_key][1]} MPa '
                             f'({case["tolerance"].get("applies_to", "")})',
                  seconds=round(time.time() - t0, 1), converged=not stopped and r['unconvergedTicks'] == 0,
                  diagnosis=None)


# =====================================================================================================================
# Force-depth fixtures (A2b, A1d, A5): a rigid probe driven at a constant rate through contact, puncture and tear
# =====================================================================================================================

def probe_tool(kind, radius, *, stiffness=20., cap=200.):
    """A rigid probe on a stiff driver (20 N/mm, cap 200 N: B2's fixture driver) so that the command depth is
    imposed: 'flat' a flat-ended closed cylinder, 'round' a sphere-ended capsule."""
    import test_physics_contact as C
    shape = C.punch(radius) if kind == 'flat' else C.sphere(radius)
    return dict(id='probe', toolShape=shape, couplingStiffnessNPerMm=stiffness, couplingForceCapN=cap)


def brain_region(labels, **override):
    law, _ = brain_law()
    region = {'name': 'brain', 'labels': list(labels), 'youngPa': [law['youngsModulusPa']['grey'] * law['modulusScale']] * len(labels),
              'poissonRatio': law['poissonRatio'], 'prony': [list(x) for x in law['prony']],
              'robinCoefficient': law['robinCoefficient'], 'slidingPenaltyRatio': law['slidingPenaltyRatio'],
              'slidingLabels': [], 'cellsPerElement': 1, 'contusionStrain': law['contusionStrain'],
              'contusionDoseStrainSeconds': law['contusionDoseStrainSeconds'],
              'tensileTearStrain': law['tensileTearStrain']}
    if BRAIN_LAW == 'ogden-1' and override.get('name', 'brain') == 'brain':
        young, alpha = ogden_values()
        region.update(materialLaw=BRAIN_LAW, youngPa=[young] * len(labels), ogdenAlpha=[alpha] * len(labels))
    region.update(override)
    return region


def numbers_of(cls, **override):
    out = {k: float(v) for k, (v, _) in physics_world.CUTTING_PARAMETERS[cls].items()}
    out.update(override)
    return out


def column_scene(layers, *, lateral, h, tools, soft_regions, extra=None, more_labels=()):
    """Layers top to bottom [(label, thickness mm, region dict for the label table)]; the top surface at z = 0, the
    column centred on x = y = 0; RAS = voxel centre. ``extra(labels, h)`` may edit the label volume."""
    nat = native()
    counts = [max(1, int(round(t / h))) for _, t, _ in layers]
    nxy = int(round(lateral / h))
    margin = 3
    nz = sum(counts)
    labels = np.zeros((nxy + 2 * margin, nxy + 2 * margin, nz + 2 * margin), np.uint16)
    k = margin + nz
    tops = {}
    for (label, _, _), c in zip(layers, counts):
        labels[margin:margin + nxy, margin:margin + nxy, k - c:k] = label
        tops[label] = (-(margin + nz - k) * h, -(margin + nz - k + c) * h)   # (top z, bottom z) in mm
        k -= c
    if extra is not None:
        extra(labels, h, margin, nxy, nz)
    affine = np.eye(4) * h
    affine[3, 3] = 1.
    affine[:3, 3] = [(.5 - margin - nxy / 2) * h, (.5 - margin - nxy / 2) * h, (.5 - margin - nz) * h]
    table = []
    seen = set()
    for label, _, entry in layers:
        if label not in seen:
            table.append({'id': label, **entry})
            seen.add(label)
    table.extend(more_labels)
    scene = nat.Scene(labels, affine, table, list(tools), EMPTY_GRID, {'regions': soft_regions})
    return scene, tops, [c * h for c in counts]


def vessel_hold():
    """Retraction and a neighbouring grid cut. The vessel is a static excluded label, with no wall claim."""
    def vessel(labels, h, margin, nxy, nz):
        labels[margin + 3, margin:margin+nxy, margin + nz - 1] = 2

    scene, _, _ = column_scene([(1, 8., {'material': 'soft_tissue'})], lateral=8., h=1., tools=[],
                               soft_regions=[brain_region([1], cellsPerElement=2)], extra=vessel,
                               more_labels=[{'id': 2, 'material': 'vessel', 'vesselWall': 1.}])
    world = native().World(scene)
    soft = world.soft
    soft.set_parameters({'lawRevision': 4, 'workers': WORKERS})
    soft.declare('brain', (0., 0., -4.), (5.,) * 3)
    # The three-cell margin offsets this two-cell lattice by 1 mm.
    # Pin its bottom nodes, since the material face lies between planes.
    soft.sync(world)
    base = float(soft.nodes('brain')['rest'][:, 2].min())
    soft.set_dirichlet('brain', 2, (0., 0., base), (5., 5., .01), (0.,) * 3)
    trace, bad, invalid = [], 0, 0
    for tick in range(1, 81):
        if tick == 41:
            before = world.grid.removed_sub_samples
            world.grid.clear_solid({'kind': 'box', 'centre': [.5, 0., -1.], 'half': [.13, 2., 1.],
                                    'axes': np.eye(3).tolist()}, None)
            removed = world.grid.removed_sub_samples - before
        soft.set_hold('brain', 1, (1.5, 0., -.5), (1.5 + .5 * min(1., tick / 20.), 0., -.5), .01)
        world.tick()
        rep = soft.report('brain')
        trace.append(float(np.linalg.norm(rep['holds'][1])))
        bad += not rep['converged']
        invalid += rep['invalidTrials']
    return record('VESSEL', metric='unconverged ticks', value=bad, gate='0', referenceEvidence='static vessel label',
                  status=PASS if not bad and removed and rep['fixedDofs'] and trace[39] > 0 else FAIL,
                  fixedDofs=rep['fixedDofs'], baseMm=base, reactionN=trace,
                  removedSubSamples=removed, invalidTrials=invalid, converged=not bad,
                  reason='Loaded hold beside an excluded vessel cell row, then a sub-cell cut at tick 41')


def layer_series(young, compression, *, restore=False):
    """Two 4 x 4 x 2 mm blocks in series. Zero Poisson ratio isolates normal compliance."""
    regions = [brain_region([label], name=name, youngPa=[modulus], poissonRatio=0., prony=[],
                            slidingLabels=[3 - label], tensileTearStrain=0.)
               for label, name, modulus in ((1, 'top', young), (2, 'base', 1000.))]
    scene, _, _ = column_scene([(label, 2., {'material': 'soft_tissue'}) for label in (1, 2)],
                               lateral=4., h=1., tools=[], soft_regions=regions)
    world = native().World(scene)
    if SOLVER_REVISION == 4:
        select_solver(world)
    world.soft.set_parameters({'lawRevision': 4})
    for name, z, u in [('top', 0., -compression), ('base', -4., 0.)]:
        world.soft.declare(name, (0., 0., -2.), (3., 3., 3.))
        world.soft.set_dirichlet(name, 1, (0., 0., z), (3., 3., .001), (0., 0., u))
    if restore:
        snap = world.snapshot()
        world.tick()
        digest = world.digest()
        world = native().World(scene)
        world.restore(snap)
        world.soft.set_parameters({'workers': 3, 'permuteTasks': True})
    world.tick()
    if restore:
        assert world.digest() == digest
    a, b = (world.soft.report(name) for name in ('top', 'base'))
    expected = 16e-6 * max(compression, 0.) / (2. / young + 2. / 1000.)
    return {'topPa': young, 'compressionMm': compression, 'analyticN': expected,
            'transmittedN': a['layerForceN'], 'topReactionN': -a['dirichlet'][1][2],
            'baseReactionN': b['dirichlet'][1][2], 'converged': a['converged'] and b['converged'],
            **{k: a[k] for k in ('layerRows', 'layerIterations', 'layerPenetrationMm', 'layerResidualMm')}}


def select_solver(world):
    if SOLVER_REVISION != 1 and world.soft is not None:
        world.set_solver_revision(SOLVER_REVISION)


def select_probe_contact(world):
    select_solver(world)
    if MESH_CONTACT:
        world.set_contact_revision(4, 3)
    else:
        world.contact.set_parameters({'lawRevision': PROBE_CONTACT_REVISION})


def drive_probe(scene, *, speed, depth, rate=40., start=1., retract=False, region_half=None, declare=None,
                pin=None, regions=(), interface=None):
    """Advance the probe's command straight down at ``speed`` mm/s from ``start`` mm above the surface to ``depth``
    mm below it (then back out when ``retract``): per tick the tip depth, the hand force along the probe, the soft
    reaction and the cutting family's law and laceration count."""
    import test_physics_contact as C
    nat = native()
    world = nat.World(scene, C.hands(right=('probe', (0., 0., start))), rate)
    world.soft.set_parameters({'workers': WORKERS, 'maxElements': 60000, 'lawRevision': 4 if interface is not None else 3})
    select_probe_contact(world)
    if region_half is None:
        world.contact.set_parameters({'autoRegion': False})
    else:
        world.contact.set_parameters({'regionHalfMm': tuple(region_half)})
    for name, centre, half in (declare or ()):
        world.soft.declare(name, centre, half)
    for name, row, centre, half, mask in (pin or ()):
        world.soft.set_dirichlet(name, row, centre, half, (0., 0., 0.), mask)
    legs = [(-speed, int(round((depth + start) / speed * rate)))]
    if retract:
        legs.append((speed, int(round((depth + start) / speed * rate))))
    trace, bad = [], 0
    for v, ticks in legs:
        world.set_goal({'kind': 'steer', 'slot': 'right', 'velocityMmPerSecond': [0., 0., float(v)]})
        for _ in range(ticks):
            world.tick()
            hand = world.contact.hand('right')
            cut = world.cutting.hand('right')
            reports = [world.soft.report(name) for name in regions]
            bad += any(not r['converged'] for r in reports)
            if interface is not None:
                sheet, brain = reports[-2:]
                for key in ('layerRows', 'layerForceN', 'layerResidualMm', 'layerPenetrationMm'):
                    interface[key] = max(interface.get(key, 0), sheet[key])
                if any(brain['contactForces']) and not any(sheet['contactForces']):
                    interface.setdefault('brainOnlyMm', -hand['position'][2])
            if PROGRESS and len(trace) % 40 == 0:
                print(f'  [probe] tick {len(trace)} tip {-hand["position"][2]:.2f} mm force '
                      f'{-hand["forceN"][2]:.4f} N elements '
                      f'{[world.soft.report(n)["elements"] for n in regions]} {time.time() - T0:.1f} s',
                      file=sys.stderr, flush=True)
            trace.append((-hand['position'][2], max(-hand['forceN'][2], -hand['softForceN'][2]), -hand['softForceN'][2],
                          len(world.cutting.ledger()['lacerated']), cut['law'] or '', hand['limited']))
    return world, trace, bad


def events(trace, tops):
    """Contact, first rupture and the force there, per layer (by the tip depth at the event)."""
    out = []
    contact = next((i for i, r in enumerate(trace) if r[1] > 1e-6), None)
    previous = 0
    for i, r in enumerate(trace):
        if r[3] > previous:
            layer = next((lab for lab, (top, bottom) in tops.items() if -bottom >= r[0] - 1e-9 >= -top - 1e-9), None)
            out.append({'tick': i, 'depthMm': round(r[0], 4), 'forceN': round(max(x[1] for x in trace[max(0, i - 2):i + 1]), 5),
                        'law': r[4], 'cells': r[3] - previous, 'layer': layer})
            previous = r[3]
    return contact, out


Q5_EVIDENCE = next(a for a in MANIFEST['amendments'] if a.get('id') == 'q5EvidenceDec15')


def a2b_case(fast=False):
    case = CASES['A2b']
    t0 = time.time()
    thickness = float(re.search(r'thickness ([\d.]+)', CASES['A2a']['geometry']['specimen'])[1])
    gauges = {'27G': .413 / 2, '25G': .514 / 2}       # outer radii (mm) of the named gauges (ISO 9626 nominal ODs)
    speed = float(re.search(r'([\d.]+) mm/min', case['loading']['rate'])[1]) / 60.
    opening, lateral = 10., 16.

    def run(radius, h, rate=40., layer='dura'):
        region, numbers = layer_region(layer, label=1, slidingLabels=[2])
        numbers['bluntRevision'] = 0.  # a needle penetrates: the rule for blunt tools (cutting.hpp section 3) is not its law
        backing = 8 * thickness
        brain = brain_region([3], cellsPerElement=2, slidingLabels=[1, 2])

        def hole(labels, hh, margin, nxy, nz):
            c = margin + nxy / 2
            i, j = np.meshgrid(np.arange(labels.shape[0]), np.arange(labels.shape[1]), indexing='ij')
            outside = ((i + .5 - c) ** 2 + (j + .5 - c) ** 2) * hh * hh > (opening / 2) ** 2
            under = labels[:, :, margin:margin + round(backing / hh)]
            under[outside & (under[:, :, 0] == 3)] = 2

        scene, tops, dims = column_scene([(1, thickness, {'material': 'soft_tissue', **numbers}),
                                          (3, backing, {'material': 'soft_tissue', **numbers_of('brain', bluntRevision=0.)})],
                                         lateral=lateral, h=h, tools=[probe_tool('round', radius)],
                                         soft_regions=[region, brain], extra=hole,
                                         more_labels=[{'id': 2, 'material': 'bone'}])
        half = round(lateral / h) * h / 2
        rim = [(layer, 10 + i, c, hw, 7) for i, (c, hw) in enumerate((
            ((-half, 0., -thickness / 2), (1e-6, half + 1e-6, thickness)), ((half, 0., -thickness / 2), (1e-6, half + 1e-6, thickness)),
            ((0., -half, -thickness / 2), (half + 1e-6, 1e-6, thickness)), ((0., half, -thickness / 2), (half + 1e-6, 1e-6, thickness))))]
        interface = {}
        rim.append(('brain', 20, (0., 0., -thickness - backing), (half, half, h + 1e-6), 7))
        world, trace, bad = drive_probe(scene, speed=speed, depth=4., rate=rate, start=.5,
                                        declare=[(layer, (0., 0., -thickness / 2), (half + .5, half + .5, thickness)),
                                                 ('brain', (0., 0., -thickness - backing / 2), (half, half, backing))],
                                        pin=rim, regions=[layer, 'brain'], interface=interface)
        contact, ev = events(trace, tops)
        first = ev[0] if ev else None
        peak = max(r[1] for r in trace[:first['tick'] + 1]) if first else max(r[1] for r in trace)
        through = interface.get('brainOnlyMm') if first else None
        return {'trace': trace, 'events': ev, 'first': first, 'peakBeforeRuptureN': peak, 'unconvergedTicks': bad,
                'brainOnlyMm': through, 'interface': interface, 'peakN': max(r[1] for r in trace),
                'elements': world.soft.report(layer)['elements']}

    rows = {}
    for gauge, radius in gauges.items():
        rows[gauge] = run(radius, thickness / 2)
    base = rows['27G']
    runs = {'baseline': None if base['unconvergedTicks'] else base['peakN']}
    first_cell = {'baseline': base['peakBeforeRuptureN']}
    if not fast:
        for name, (hh, rate) in {'dt/2': (thickness / 2, 80.), 'h/2': (thickness / 4, 40.)}.items():
            rows[name] = r = run(gauges['27G'], hh, rate)
            runs[name] = None if r['unconvergedTicks'] else r['peakN']
            first_cell[name] = r['peakBeforeRuptureN']
    swap = run(gauges['27G'], thickness / 2, layer='scalp')
    valid = not swap['unconvergedTicks'] and all(not r['unconvergedTicks'] for r in rows.values())
    ref = case['reference']['values']
    summary = {g: {'peakBeforeFirstRuptureN': round(r['peakBeforeRuptureN'], 5), 'peakN': round(r['peakN'], 5),
                   'brainOnlyMm': r['brainOnlyMm'], 'interface': r['interface'],
                   'firstRupture': r['first'], 'ruptures': len(r['events']), 'unconvergedTicks': r['unconvergedTicks'],
                   'forceDepth': [[round(x[0], 3), round(x[1], 5)] for x in r['trace'][::2]]} for g, r in rows.items()}
    return record('A2b', metric='peak force over the 4 mm insertion (NOT GATED)', value=round(base['peakN'], 4),
                  gate='<= 20 % per needle (ineligible)', status=NM,
                  reason=(f'Fig. 2 gives seven porcine spinal peak means and SDs. Exact tip dimensions are missing. '
                          f'Blunt round tips of the 27G and 25G outer radii on a '
                          f'{thickness} mm human-parameter dura (E 70 MPa, puncture 7 MPa, tear 0.11) pinned over a '
                          f'{opening:g} mm opening filled with deformable brain. All solves converged: {valid}. '
                          f'Peaks from failed runs are diagnostic only. Peak over the full stroke '
                          f'27G {rows["27G"]["peakN"]:.3f} N, 25G {rows["25G"]["peakN"]:.3f} N. '
                          f'First rupture peaks {rows["27G"]["peakBeforeRuptureN"]:.3f} and '
                          f'{rows["25G"]["peakBeforeRuptureN"]:.3f} N. Scalp parameter swap {swap["peakN"]:.3f} N. '
                          f'Porcine material parameters and the support aperture are also unknown.'),
                  response=summary, reference={**ref, 'perNeedle': Q5_EVIDENCE['A2b']},
                  seriesCheck=[layer_series(e, d) for e, d in [(1000., .1), (70e6, .1), (70e6, -.1)]],
                  resolution={'softLawRevision': 4, 'contactLawRevision': PROBE_CONTACT_REVISION,
                              'element_mm': thickness / 2, 'elementsThroughThickness': 2, 'elements': base['elements'],
                              'dt_s': 1 / 40., 'subSample_mm': thickness / 8, 'speed_mm_s': round(speed, 4),
                              'brainElement_mm': thickness, 'backingDepthMm': 8 * thickness,
                              'note': 'Assumed aperture and base-fixed brain backing. brainOnlyMm is the first '
                                      'brain reaction without a sheet reaction, not proof of through-puncture.'},
                  refinement=refinement('peak over 4 mm insertion (27G)', runs,
                                        note=f'first single-cell puncture force {first_cell}') if not fast else None,
                  parameters=[{'name': 'dura ' + k, 'value': v[0], 'evidence': v[1]} for k, v in
                              physics_world.LAYER_PARAMETERS['dura'].items() if k in ('youngPa', 'tensileTearStrain')]
                  + [{'name': 'dura punctureStrengthMPa', 'value': physics_world.CUTTING_PARAMETERS['dura']['punctureStrengthMPa'][0],
                      'evidence': physics_world.CUTTING_PARAMETERS['dura']['punctureStrengthMPa'][1]}],
                  dispersion='Fig. 2 PDM peak SD in N for each needle in reference.perNeedle.peaks',
                  seconds=round(time.time() - t0, 1), converged=valid,
                  swapScalpParameters={'unconvergedTicks': swap['unconvergedTicks'],
                                       'peakN': round(swap['peakN'], 5), 'peakBeforeFirstRuptureN': round(swap['peakBeforeRuptureN'], 5),
                                       'firstRupture': swap['first']})


def piecewise_constant(trace, lo, hi):
    """Within the tip depths (lo, hi]: the share of loaded ticks whose force equals the previous tick's to 1e-9 N, and
    the number of distinct force values (a plateau constant would make the share near 1)."""
    f = [r[1] for r in trace if lo < r[0] <= hi and r[1] > 1e-9]
    if len(f) < 3:
        return {'loadedTicks': len(f), 'repeatShare': None, 'distinct': len(set(np.round(f, 9)))}
    repeats = sum(abs(a - b) <= 1e-9 for a, b in zip(f, f[1:]))
    return {'loadedTicks': len(f), 'repeatShare': round(repeats / (len(f) - 1), 3),
            'distinct': len(set(np.round(f, 9)))}


def a1d_case(fast=False):
    case = CASES['A1d']
    geo = case['geometry']
    block = [float(v) for v in re.findall(r'[\d.]+', geo['block_mm'])[:3]]
    diameter = float(re.search(r'([\d.]+) mm diameter', geo['tool'])[1])
    depth = float(geo['depth_mm'])
    speeds = case['loading']['rate']
    speeds = [float(v) for v in re.findall(r'([\d.]+)(?:,| and| mm/s)', speeds.split('insertion')[0])]
    t0 = time.time()

    def run(speed, *, h=.5, rate=40., scale=1., d=diameter, retract=True):
        region = brain_region([1])
        region['youngPa'][0] *= scale
        scene, tops, dims = column_scene([(1, block[2], {'material': 'soft_tissue', **numbers_of('brain', bluntRevision=0.)})],
                                         lateral=block[0], h=h, tools=[probe_tool('flat', d / 2)],
                                         soft_regions=[region])
        world, trace, bad = drive_probe(scene, speed=speed, depth=depth, rate=rate, start=.5, retract=retract,
                                        region_half=(4., 4., 4.), regions=['brain'])
        n_in = int(round((depth + .5) / speed * rate))
        insertion, retraction = trace[:n_in], trace[n_in:]
        contact, ev = events(insertion, tops)
        first = ev[0] if ev else None
        return {'peakInsertionN': max(r[1] for r in insertion),
                'firstRupture': first, 'ruptures': len(ev),
                'forceAtFirstRuptureN': first['forceN'] if first else None,
                'retractionMinN': min((r[1] for r in retraction), default=None),
                'retractionMaxAbsN': max((abs(r[1]) for r in retraction), default=None),
                'plateau': piecewise_constant(insertion, 0., depth),
                'unconvergedTicks': bad, 'elements': world.soft.report('brain')['elements'],
                'curve': [[round(r[0], 3), round(r[1], 6)] for r in trace[::max(1, len(trace) // 80)]]}

    by_speed = {v: run(v) for v in (speeds if not fast else [2.])}
    mid = by_speed[2.]
    sensitivity = {'E x0.8': run(2., scale=.8, retract=False),
                   'E x1.2': run(2., scale=1.2, retract=False),
                   'diameter x2': run(2., d=2 * diameter, retract=False)}
    sens = {key: r['peakInsertionN'] for key, r in sensitivity.items()}
    mesh = {'baseline': mid}
    if not fast:
        mesh['dt/2'] = run(2., rate=80., retract=False)
        mesh['h/2'] = run(2., h=.25, retract=False)
    runs = {key: None if r['unconvergedTicks'] else r['peakInsertionN'] for key, r in mesh.items()}
    bad = {key: r['unconvergedTicks'] for key, r in {**sensitivity, **mesh}.items()}
    valid = not any(bad.values()) and all(r['unconvergedTicks'] == 0 for r in by_speed.values())
    monotonic = sens['E x0.8'] < mid['peakInsertionN'] < sens['E x1.2'] and sens['diameter x2'] > mid['peakInsertionN']
    retraction_ok = all(r['retractionMaxAbsN'] is not None and r['retractionMaxAbsN'] <= r['peakInsertionN']
                        for r in by_speed.values())
    present = valid and all(r['firstRupture'] is not None for r in by_speed.values())
    return record('A1d', metric='force-depth of a flat 1 mm needle in a cortex block (qualitative; NOT GATED)',
                  value=round(mid['peakInsertionN'], 6), gate='none (reference NOT MEASURED)', status=NM,
                  reason=(f'reference NOT MEASURED (no human brain puncture force-depth with stated geometry). '
                          f'All runs converged: {valid}. Responses present and material-specific: {present and monotonic}. '
                          f'First rupture at '
                          + ', '.join(f'{v:g} mm/s {r["forceAtFirstRuptureN"]} N / {r["firstRupture"]["depthMm"] if r["firstRupture"] else None} mm'
                                      for v, r in by_speed.items())
                          + '; peak ' + ', '.join(f'{v:g} mm/s {r["peakInsertionN"]:.5f} N' for v, r in by_speed.items())
                          + '; '
                          f'monotonic in E +/-20 % and diameter: {monotonic}. Retraction bounded by peak: {retraction_ok}. '
                          f'the largest pull is ' + ', '.join(f'{v:g} mm/s {-min(0., r["retractionMinN"] or 0.):.5f} N'
                                                            for v, r in by_speed.items())
                          + ' (frictionless, non-adhesive contact: the Casanova friction stress is not represented)'),
                  response={'bySpeed': {f'{v:g} mm/s': r for v, r in by_speed.items()}, 'sensitivity': sens,
                            'unconvergedTicks': bad,
                            'rawPeakN': {key: r['peakInsertionN'] for key, r in mesh.items()},
                            'responsesPresentAndMaterialSpecific': bool(present and monotonic)},
                  reference=case['reference'],
                  resolution={'softLawRevision': 3, 'contactLawRevision': PROBE_CONTACT_REVISION,
                              'element_mm': .5, 'dt_s': 1 / 40., 'activeBoxHalf_mm': 4.,
                              'manifestBaseline': 'tip element edge <= needle radius / 4 = 0.125 mm: NOT REACHED '
                                                  '(0.5 mm baseline, 0.25 mm refined; 0.125 mm would need about '
                                                  '260,000 elements in the box)'},
                  refinement=refinement('peak insertion force at 2 mm/s', runs) if not fast else None,
                  parameters=[{'name': 'brain punctureStrengthMPa', 'value': numbers_of('brain')['punctureStrengthMPa'],
                               'evidence': physics_world.CUTTING_PARAMETERS['brain']['punctureStrengthMPa'][1]},
                              {'name': 'brain youngPa (grey)', 'value': brain_region([1])['youngPa'][0],
                               'evidence': ('derived from Table 7 cortex' if BRAIN_LAW == 'ogden-1'
                                            else brain_law()[1]['youngsModulusPa.grey'])}],
                  dispersion='NOT MEASURED', seconds=round(time.time() - t0, 1),
                  converged=valid)


STACK_CLASS = {'scalp skin': 'scalp', 'subcutis': 'scalp', 'tabula externa': 'bone', 'diploe': 'diploe',
               'tabula interna': 'bone', 'dura': 'dura', 'brain': 'brain'}


def a5_layers():
    out = []
    for i, layer in enumerate(CASES['A5']['geometry']['layers_mm'], 1):
        cls = next(c for k, c in STACK_CLASS.items() if k in layer['layer'])
        out.append((i, float(layer['thickness']), cls, layer['layer']))
    return out


def a5_run(*, h=.5, lateral=20., depth=25., speed=1., rate=40., overrides=None, drop=(), retract=False):
    """The layered stack under the frozen flat 2 mm probe. ``overrides`` {class: {param: value}} changes a class's soft
    or cutting numbers (attribution and swap runs); ``drop`` removes layers by class."""
    overrides = overrides or {}
    layers = [l for l in a5_layers() if l[2] not in drop]
    by_class = {}
    for label, _, cls, _ in layers:
        by_class.setdefault(cls, []).append(label)
    bone = sorted(by_class.get('bone', []) + by_class.get('diploe', []))
    regions = []
    if 'scalp' in by_class:
        r, _ = layer_region('scalp', tiedLabels=bone, tiedPenaltyRatio=physics_world.LAYER_COMMON['tiedPenaltyRatio'][0])
        r.update(labels=by_class['scalp'], youngPa=[r['youngPa'][0]] * len(by_class['scalp']))
        r.update({k: v for k, v in overrides.get('scalp', {}).items() if k in r})
        if 'youngPa' in overrides.get('scalp', {}):
            r['youngPa'] = [overrides['scalp']['youngPa']] * len(by_class['scalp'])
        regions.append(r)
    if 'dura' in by_class:
        r, _ = layer_region('dura', label=by_class['dura'][0], tiedLabels=bone,
                            tiedPenaltyRatio=physics_world.LAYER_COMMON['tiedPenaltyRatio'][0])
        r.update({k: v for k, v in overrides.get('dura', {}).items() if k in r})
        if 'youngPa' in overrides.get('dura', {}):
            r['youngPa'] = [overrides['dura']['youngPa']]
        regions.append(r)
    if 'brain' in by_class:
        regions.append(brain_region(by_class['brain'], slidingLabels=sorted(bone + by_class.get('dura', []))))
    table = []
    for label, t, cls, _ in layers:
        numbers = numbers_of(cls, **{k: v for k, v in overrides.get(cls, {}).items()
                                     if k in physics_world.CUTTING_PARAMETERS[cls]})
        material = {'bone': 'bone', 'diploe': 'bone'}.get(cls, 'soft_tissue')
        table.append((label, t, {'material': material, **numbers}))
    scene, tops, dims = column_scene(table, lateral=lateral, h=h, tools=[probe_tool('flat', 1.)], soft_regions=regions)
    # Keep both sides of the dura/brain interface active even when the outer table stops the tool.
    interface = {}
    declarations = []
    for r in regions:
        top = tops[r['labels'][0]][0]
        centre = top - (3. if r['name'] in ('scalp', 'brain') else 0.)
        declarations.append((r['name'], (0., 0., centre), (4., 4., 4.)))
    world, trace, bad = drive_probe(scene, speed=speed, depth=depth, rate=rate, start=.5, retract=retract,
                                    declare=declarations, regions=[r['name'] for r in regions], interface=interface)
    n_in = int(round((depth + .5) / speed * rate))
    contact, ev = events(trace[:n_in], tops)
    names = {label: cls for label, _, cls, _ in layers}
    per_layer = {}
    for label, (top, bottom) in tops.items():
        seg = [r for r in trace[:n_in] if -top < r[0] <= -bottom]
        per_layer[f'{label}:{names[label]}'] = {
            'topMm': round(-top, 3), 'bottomMm': round(-bottom, 3), 'reached': bool(seg),
            'peakN': round(max((r[1] for r in seg), default=0.), 5),
            'ruptures': [e for e in ev if e['layer'] == label],
            'driverCapped': any(r[5] for r in seg), 'plateau': piecewise_constant(trace[:n_in], -top, -bottom)}
    stop = max(r[0] for r in trace[:n_in])
    return {'interface': interface, 'perLayer': per_layer, 'events': ev, 'deepestTipMm': round(stop, 3), 'unconvergedTicks': bad, 'trace': trace,
            'capped': any(r[5] for r in trace), 'curve': [[round(r[0], 3), round(r[1], 4)] for r in trace[::10]]}


def a5_case(fast=False):
    t0 = time.time()
    # Repeat Q1's abbreviated stroke. Determine the deepest reached layer from this run.
    base = a5_run(depth=9.)
    scalp_e = physics_world.LAYER_PARAMETERS['scalp']['youngPa'][0]
    dura = physics_world.LAYER_PARAMETERS['dura']
    variants = {}
    if not fast:
        variants['scalp E x0.8'] = a5_run(depth=9., overrides={'scalp': {'youngPa': .8 * scalp_e}})
        variants['scalp E x1.2'] = a5_run(depth=9., overrides={'scalp': {'youngPa': 1.2 * scalp_e}})
        variants['scalp removed'] = a5_run(depth=9., drop=('scalp',))
        variants['scalp given the dura parameters'] = a5_run(depth=9., overrides={'scalp': {
            'youngPa': dura['youngPa'][0], 'tensileTearStrain': dura['tensileTearStrain'][0],
            **{k: v for k, (v, _) in physics_world.CUTTING_PARAMETERS['dura'].items()}}})

    def scalp_signature(r):
        """Mean and peak reaction while the tip is in the scalp (0.2 to 5 mm, past the first-contact punctures), the
        scalp rupture count, the deepest tip and the bone reaction."""
        seg = [x for x in r['trace'] if .2 < x[0] <= 5.]
        scalp = [e for e in r['events'] if e['layer'] in (1, 2)]
        return {'scalpMeanN': round(float(np.mean([x[1] for x in seg])), 4) if seg else None,
                'scalpPeakN': round(max((x[1] for x in seg), default=0.), 4), 'scalpRuptures': len(scalp),
                'deepestTipMm': r['deepestTipMm'],
                'unconvergedTicks': r['unconvergedTicks'],
                'bonePeakN': next((x['peakN'] for k2, x in r['perLayer'].items()
                                   if k2.endswith(':bone') and x['reached']), None)}

    attribution = {k: scalp_signature(v) for k, v in variants.items()}
    attribution['baseline'] = scalp_signature(base)
    scalp_plateau = [v['plateau'] for k, v in base['perLayer'].items() if 'scalp' in k]
    reached = [k for k, v in base['perLayer'].items() if v['reached']]
    a = attribution
    valid = all(x['unconvergedTicks'] == 0 for x in a.values())
    common = (valid and not fast and a['scalp removed']['scalpRuptures'] == 0
              and a['scalp given the dura parameters']['deepestTipMm'] != a['baseline']['deepestTipMm']
              and all(x['plateau']['repeatShare'] in (None, 0.) for x in base['perLayer'].values()))
    # The manifest's attribution check: the layer's event force moves with its modulus, the other layers' do not.
    bone = all(a[k]['bonePeakN'] is not None for k in ('scalp E x0.8', 'baseline', 'scalp E x1.2') if k in a)
    by_event = bool(common and bone and a['scalp E x0.8']['scalpPeakN'] < a['baseline']['scalpPeakN'] < a['scalp E x1.2']['scalpPeakN']
                    and abs(a['scalp E x0.8']['bonePeakN'] - a['baseline']['bonePeakN']) <= .01 * a['baseline']['bonePeakN']
                    and abs(a['scalp E x1.2']['bonePeakN'] - a['baseline']['bonePeakN']) <= .01 * a['baseline']['bonePeakN'])
    by_mean = bool(common and all(a[key]['scalpMeanN'] is not None for key in ('scalp E x0.8', 'baseline', 'scalp E x1.2'))
                   and a['scalp E x0.8']['scalpMeanN'] < a['baseline']['scalpMeanN'] < a['scalp E x1.2']['scalpMeanN'])
    specific = by_event
    return record('A5', metric='layered stack force-depth: events per layer (qualitative; NOT GATED)',
                  value=base['deepestTipMm'], gate='none (reference NOT MEASURED)', status=NM,
                  reason=(f'reference NOT MEASURED. The frozen non-rotating flat 2 mm probe at 1 mm/s reached '
                          f'{reached}; deepest tip {base["deepestTipMm"]} mm; driver cap reached: {base["capped"]} '
                          f'(commanded 9 mm of the frozen 25 mm). Unconverged baseline ticks: {base["unconvergedTicks"]}. '
                          f'All runs converged: {valid}. Material specificity by scalp event and unchanged bone peak: '
                          f'{specific}. Specificity by mean scalp force: {by_mean}. Events grouped by tip depth. '
                          f'The dura and brain are active. Peak interface force {base["interface"]["layerForceN"]:.6g} N.'),
                  response={'baseline': {k: v for k, v in base.items() if k != 'trace'}, 'attribution': attribution,
                            'scalpPlateau': scalp_plateau,
                            'responsesPresentAndMaterialSpecific': bool(specific),
                            'materialSpecificByEventForce': by_event, 'materialSpecificByMeanReaction': by_mean},
                  reference=CASES['A5']['reference'],
                  resolution={'softLawRevision': 4, 'contactLawRevision': PROBE_CONTACT_REVISION,
                              'element_mm': .5, 'lateral_mm': 20., 'lateralNote': '20 x 20 mm instead of the '
                              'manifest\'s 60 x 60 mm (cost); the active box (half 4 mm) ends in the Robin far field',
                              'dt_s': 1 / 40., 'layersMm': [max(1, int(round(t / .5))) * .5 for _, t, _, _ in a5_layers()], 'meshNote': '0.34 mm cells (dura and interna two cells) were too slow for this run (over 10 min for 9 mm)'},
                  refinement={'keyOutput': 'scalp first rupture force', 'status': NR,
                              'note': 'not run: the qualitative stack has no gate; the constituent refinement is in '
                                      'A2a, A3, A2b and A1d'},
                  dispersion='NOT MEASURED', seconds=round(time.time() - t0, 1), converged=valid)


# =====================================================================================================================
# Group A4: skull three-point bending (the bone is rigid until a bending-strength rule breaks it)
# =====================================================================================================================

def a4_cases(fast=False):
    a4a, a4b = Q5_EVIDENCE['A4a'], CASES['A4b']
    sigma, why = physics_world.CUTTING_PARAMETERS['bone']['bendingStrengthMPa']
    out = [record('A4a', metric='maximum force and energy in three-point bending', value=None, gate='<= 20 %',
                  status=NM, reason=a4a['status'], reference=a4a, referenceEvidence=a4a['evidence'],
                  refinement={'keyOutput': 'none', 'status': 'NOT APPLICABLE', 'note': 'nothing to refine'},
                  dispersion=a4a['statistics'], converged=None)]
    geometry = a4b['geometry']
    span = float(re.search(r'span ([\d.]+) mm', geometry['tool'])[1])
    t = float(re.search(r'temporal median ([\d.]+) mm', geometry['specimen'])[1])
    per_width = 2. * sigma * t * t / (3. * span)          # F = 2 sigma b t^2 / (3 S): sigma = M c / I at mid-span
    ref = a4b['reference']['values']['Fmax_N_2.5mps_temporal']
    width = Q5_EVIDENCE['A4b']['width_mm']
    load = per_width * width
    error = pct(load, ref['median'])
    out.append(record('A4b', metric='failure load of the bending-strength rule against the median Fmax',
                      value=None, gate='<= 20 %', status=NM,
                      reason=(f'Consistency only: {load:.2f} N ({error:+.2f}% vs temporal median {ref["median"]} N). '
                              f'The {sigma:g} MPa strength comes from A4b itself at 2.5 m/s. Temporal thickness '
                              f'{t} mm pools all rates. Rigid bone has no elastic bending response.'),
                      response={'ruleFailureLoadNPerMmWidth': round(per_width, 2),
                                'consistencyOnly': {'loadN': load, 'signedErrorPercent': error}},
                      reference={'widthMm': width, 'spanMm': span, 'pooledTemporalThicknessMm': t,
                                 'Fmax_N_2.5mps_temporal': ref,
                                 'bendingStrength_MPa': a4b['reference']['values']['bendingStrength_MPa_at_2.5_3.0_3.5mps']},
                      refinement={'keyOutput': 'closed form', 'status': 'NOT APPLICABLE',
                                  'note': 'the rule is evaluated in closed form for the specimen; no world run'},
                      parameters=[{'name': 'bendingStrengthMPa', 'value': sigma, 'evidence': why}],
                      dispersion=f'IQR {ref["IQR"]} N ({a4b["tolerance"]["note"]})', converged=None))
    return out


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
        options = {}
        if BRAIN_LAW == 'ogden-1':
            young, alpha = ogden_values()
            options.update(young=young, alpha=alpha)
        scene = C.scene_of(size, spacing=spacing, cpe=cpe, tools=[tool], **options)
        top = 32.  # the face quadrature integrates on exposed faces, half a sample above Q1's centres
        centre = np.array([24., 24., top])
        world = nat.World(scene, C.hands(right=('tool', centre + [0., 0., 1.])))
        select_probe_contact(world)
        world.contact.set_parameters({'autoRegion': False, 'penaltyCoefficient': coefficient})
        world.soft.set_parameters({'maxElements': 40000, 'workers': WORKERS, 'lawRevision': 2})
        world.soft.declare('brain', centre, (half, half, half))
        C.place(world, 'right', centre - [0., 0., d])
        previous, n, settled = None, 0, False
        corrections = bad = 0
        for n in range(1, 61):
            world.tick()
            report = world.soft.report('brain')
            corrections += report['rotationIterations']
            bad += not report['converged']
            force = world.contact.hand('right')['softForceN'][2]
            if previous is not None and abs(force - previous) < 1e-3 * abs(force):
                settled = True
                break
            previous = force
        report = world.soft.report('brain')
        depth = top - world.contact.hand('right')['position'][2]
        analytic = (2. * a * C.e_star() * depth if kind == 'flat'
                    else 4. / 3. * C.e_star() * math.sqrt(a) * depth ** 1.5)
        if options:
            analytic *= options['young'] / C.E
        return dict(kind=kind, h=h, d=d, forceN=force, analyticN=analytic, errorPercent=pct(force, analytic),
                    ticks=n, elements=report['elements'], converged=bool(report['converged']), settled=settled,
                    residual=report['residual'], rotationIterations=corrections, unconvergedTicks=bad,
                    activeRows=report['activeContacts'], mergedRows=world.contact.hand('right')['mergedRows'],
                    minUzMm=float(world.soft.nodes('brain')['u'][:, 2].min()))

    hs = (2., 1.) if fast else (2., 1., .5)
    for kind in ('flat', 'sphere'):
        for d in (.25, .5, 1.):
            for h in hs:
                rows.append(run(kind, d, h))
    table = {}
    for r in rows:
        table.setdefault((r['kind'], r['d']), {})[r['h']] = r['forceN']
    valid = {(r['kind'], r['d'], r['h']): r['settled'] and r['converged'] and not r['unconvergedTicks']
             for r in rows}
    changes = []
    for (kind, d), by in table.items():
        for a_, b_ in ((2., 1.), (1., .5)):
            if a_ in by and b_ in by:
                changes.append({'kind': kind, 'depthMm': d, 'from_mm': a_, 'to_mm': b_,
                                'settled': valid[kind, d, a_] and valid[kind, d, b_],
                                'changePercent': change(by[a_], by[b_])})
    limit = gates()['refine']
    passing = {}
    for c in changes:
        passing.setdefault(c['to_mm'], []).append(c['settled'] and c['changePercent'] <= limit)
    return {'id': 'IND', 'caseId': 'contact-analytic-indentation (tests/test_physics_contact.py, not a manifest case)',
            'group': 'verification', 'role': 'numerical verification', 'referenceEvidence': 'analytic-exact',
            'metric': 'force error against the analytic flat punch (F = 2 a E* d) and Hertz (4/3 E* sqrt(R) d^1.5); '
                      'change under h -> h/2',
            'rows': rows,
            'refinementChanges': changes,
            'status': PASS if all(all(v) for v in passing.values()) else FAIL,
            'unsettled': [f'{r["kind"]} d {r["d"]} h {r["h"]}' for r in rows if not r['settled']],
            'reason': 'force not settled to 0.1 % within 60 ticks (not a result): '
                      + (', '.join(f'{r["kind"]} d {r["d"]} mm h {r["h"]} mm' for r in rows if not r['settled']) or 'none')
                      + '; refinement gate per pair of meshes (2 -> 1 mm, 1 -> 0.5 mm): ' + ', '.join(
                f'{to:g} mm {"PASS" if all(v) else "FAIL"}' for to, v in sorted(passing.items(), reverse=True)),
            'resolution': {'softLawRevision': 2, 'contactLawRevision': PROBE_CONTACT_REVISION,
                           'punchRadius_mm': a, 'activeBoxHalf_mm': half, 'dt_s': 1 / 40., 'penaltyCoefficient': 25.,
                           'solverTolerance': 1e-9 if MESH_CONTACT else 1e-8, 'quasiStatic': 'elastic law without Prony: dt does not enter'},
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
# Group B: cutting (tests/test_physics_cutting.py)
# =====================================================================================================================

def bridge_run(spacing, rate, *, strain=.02, clamped=False, precut_only=False):
    """The prescribed B1 ramp and holds, with instantaneous cuts through the material grid."""
    import test_physics_cutting as cut
    case = CASES['B1']
    scene = cut.b1_scene(case['material']['E_Pa'], spacing=spacing)
    world = native().World(scene, cut.hands(right=('blade', (7., 1., 30.), cut.ACROSS)), rate)
    select_solver(world)
    if MESH_CONTACT:
        world.set_contact_revision(4)
    world.contact.set_parameters({'autoRegion': False})
    soft = world.soft
    soft.set_parameters({'maxElements': 60000, 'workers': WORKERS, 'lawRevision': 4})
    soft.declare('strip', (7., 3., 1.), (8., 4., 2.))
    for row, x in ((1, 2.), (2, 12.)):
        if not clamped:
            soft.set_dirichlet('strip', row + 2, (x, 3., 1.), (.01, 3.5, .01), (0., 0., 0.), 4)
            for offset, y in [(4, 1.), (6, 5.)]:
                soft.set_dirichlet('strip', row + offset, (x, y, 1.), (.01, .01, .01), (0., 0., 0.), 2)
    soft.set_dirichlet('strip', 1, (2., 3., 1.), (.01, 3.5, 1.5), (0., 0., 0.), 7 if clamped else 1)

    def step():
        world.tick()
        return soft.report('strip')['dirichlet'][2][0]

    ticks = int(rate)
    ramp = 1 if precut_only else ticks
    for i in range(ramp):
        soft.set_dirichlet('strip', 2, (12., 3., 1.), (.01, 3.5, 1.5),
                           (10. * strain * (i + 1) / ramp, 0., 0.), 7 if clamped else 1)
        step()
    pre = [step() for _ in range(2 if precut_only else ticks)][-1]
    if precut_only:
        return pct(pre, case['material']['E_Pa'] * 1e-6 * 8. * strain)
    after = []
    for y in (1., 5.):
        world.grid.clear_solid({'kind': 'box', 'centre': [7., y, 1.], 'half': [.13, 1.1, 1.1],
                                'axes': np.eye(3).tolist()}, None)
        after.append([step() for _ in range(ticks)])
    one, both = after
    ref = case['reference']['values']
    errors = [abs(pct(pre, ref['F_pre_cut_two_bridges_N'])), abs(pct(one[-1], ref['F_after_bridge1_cut_N']))]
    return {'preN': pre, 'retainedN': one[-1], 'severedN': both[-1], 'firstThreeN': both[:3],
            'peakTransmissionFromStepThreePercent': 100. * max(map(abs, both[2:])) / pre,
            'maxAnalyticErrorPercent': max(errors), 'converged': not soft.report('strip')['unconvergedTicks']}


def free_bar(strain, spacing):
    """One 2 x 2 x 10 mm bridge alone (no end blocks) under B1's own face constraints: the analytic error."""
    nat = native()
    E = CASES['B1']['material']['E_Pa']
    n = [int(round(v / spacing)) for v in (10., 2., 2.)]
    margin = 2
    labels = np.zeros([c + 2 * margin for c in n], np.uint16)
    labels[margin:margin + n[0], margin:margin + n[1], margin:margin + n[2]] = 1
    affine = np.eye(4) * spacing
    affine[3, 3] = 1.
    affine[:3, 3] = (.5 - margin) * spacing
    soft = {'regions': [{'name': 'strip', 'labels': [1], 'youngPa': [E], 'poissonRatio': .495, 'prony': [],
                         'cellsPerElement': 1, 'slidingLabels': [], 'tensileTearStrain': 0.}]}
    world = nat.World(nat.Scene(labels, affine, [{'id': 1, 'material': 'soft_tissue'}], [], EMPTY_GRID, soft))
    select_solver(world)
    if MESH_CONTACT:
        world.set_contact_revision(4)
    s = world.soft
    s.declare('strip', (5., 1., 1.), (6., 2., 2.))
    for row, x, u in ((1, 0., 0.), (2, 10., 10. * strain)):
        s.set_dirichlet('strip', row, (x, 1., 1.), (1e-6, 1.01, 1.01), (u, 0., 0.), 1)
        s.set_dirichlet('strip', row + 2, (x, 1., 1.), (1e-6, 1.01, 1e-6), (0., 0., 0.), 4)
        s.set_dirichlet('strip', row + 4, (x, 1., 1.), (1e-6, 1e-6, 1e-6), (0., 0., 0.), 2)
    world.tick()
    return pct(s.report('strip')['dirichlet'][2][0], E * 1e-6 * 4. * strain)


def b_cases(fast=False):
    import test_physics_cutting as CUT
    out = []
    case = CASES['B1']
    t0 = time.time()
    ok, text, why = unit(CUT.test_b1_retained_bridge_carries_load_and_severed_attachment_transmits_nothing, 4 if MESH_CONTACT else 1, SOLVER_REVISION)
    study = {f'strain {strain:g}, h {h:g} mm': bridge_run(h, 40, strain=strain, precut_only=True)
             for strain in (.002, .01, .02) for h in (.5, .25)}
    study['fully clamped, strain 0.02, h 0.5 mm'] = bridge_run(.5, 40, clamped=True, precut_only=True)
    study['free bar, strain 0.02, h 0.5 mm'] = free_bar(.02, .5)
    runs = {'baseline': bridge_run(.5, 40)}
    if not fast:
        for key, h, rate in [('h/2', .25, 40), ('dt/2', .5, 80), ('both', .25, 80)]:
            runs[key] = bridge_run(h, rate)
    base = runs['baseline']
    # The zero-load target has no relative change. Gate its residual against the pre-cut load at each resolution.
    changes = {k: max(change(base[field], r[field]) for field in ('preN', 'retainedN'))
               for k, r in runs.items() if k != 'baseline'}
    converged = all(r['converged'] for r in runs.values())
    stable = all(v <= gates()['refine'] for v in changes.values())
    passed = ok and converged and stable and all(
        r['maxAnalyticErrorPercent'] <= gates()['analytic'] and
        r['peakTransmissionFromStepThreePercent'] <= case['tolerance']['severed_transmission_percent_max']
        for r in runs.values())
    out.append(record('B1', metric='maximum analytic load error (%) before and after cut 1',
                      value=base['maxAnalyticErrorPercent'], gate='<= 1 %, transmission <= 1 % by step 3',
                      status=PASS if passed else FAIL,
                      reason=(f'Rigid grips with free transverse contraction. Pre-cut {base["preN"]:.6g} N, '
                              f'retained {base["retainedN"]:.6g} N, maximum transmitted from step 3 '
                              f'{base["peakTransmissionFromStepThreePercent"]:.6g} %. Blade integration check {ok}.'),
                      response={'runs': runs, 'controlErrorsPercent': study, 'unitAssertionsHold': ok, 'failure': why},
                      reference=case['reference']['values'], resolution={'element_mm': .5, 'dt_s': 1 / 40.},
                      refinement={'keyOutput': 'maximum change of pre-cut and retained forces',
                                  'changePercent': changes, 'status': PASS if stable else FAIL} if not fast else None,
                      parameters=[{'name': 'E_Pa', 'value': case['material']['E_Pa'], 'evidence': 'fixture (A3 modulus)'}],
                      dispersion='none (analytic)', seconds=round(time.time() - t0, 1), converged=converged))
    # B2: the unit's two interpretations and two scalp toughness values (gate lines printed by the unit).
    t0 = time.time()
    ok, text, why = unit(CUT.test_b2_two_interpretations_two_scalp_toughness_values, 4 if MESH_CONTACT else 1, SOLVER_REVISION)
    gates_b2 = re.findall(r'\[P2b2 B2 gate\] (\S+) (.+?): (.+?) (PASS|FAIL)', text)
    rows = [{'interpretation': g[0], 'subject': g[1], 'check': g[2], 'status': g[3]} for g in gates_b2]
    refine = {}
    if not fast:
        for name, kw in (('baseline', {}), ('dt/2', {'rate': 80.}), ('h/2', {'spacing': .5})):
            refine[name] = b2_key(**kw)
    common = dict(resolution={'cell_mm': 1., 'subSample_mm': .25, 'dt_s': 1 / 40.},
                  parameters=[{'name': f'{c} {k}', 'value': v[0], 'evidence': v[1]} for c in ('bone', 'scalp')
                              for k, v in physics_world.CUTTING_PARAMETERS[c].items()
                              if k in ('cuttingToughnessNPerMm', 'wedgeResistanceMPa')],
                  dispersion='scalp Gc 2.79 +/- 0.55 N/mm (Doran 2004, abstract)', converged=True)
    for tag, hows, text in (('(a)', ('30', '45'), 'the scalpel drawn along its plane at 30 and 45 deg'),
                            ('(b)', ('wedge',), 'the literal 5 mm wedge across the width')):
        mine = [r for r in rows if r['interpretation'] in hows]
        passed = ok and all(any(r['interpretation'] == how and r['subject'] == subject and r['status'] == PASS
                                for r in mine) for how in hows for subject in ('bone', 'scalp Gc 2.79'))
        out.append(record('B2', id=f'B2 {tag}', metric=f'B2 {text}: bone never through at 0.1-5 N; scalp control '
                                                      f'(Gc 2.79) through at 5 N', value=None,
                          gate='bone never through, soft through at 5 N' if tag == '(a)' else 'non-gating wedge variant',
                          status=PASS if passed else FAIL, gating=tag == '(a)',
                          reason='; '.join(f'{r["interpretation"]} {r["subject"]}: {r["status"]}' for r in mine)
                          + ('' if tag == '(a)' else '. Dragged across its own plane the wedge plows: only a push cuts, '
                             'about 15 N (Gc x the 5.5 mm outline) at Gc 2.79')
                          + '. The tearing-mode Gc 17 control fails in every interpretation (sensitivity, not the default)',
                          response={'gates': mine, 'unitAssertionsHold': ok,
                                    'refinementRuns': refine if tag == '(a)' else None},
                          refinement=({'keyOutput': '(a) 45 deg at 5 N: bone kerf depth and soft through-cut',
                                       'runs': refine,
                                       'status': PASS if len({(v['boneThrough'], v['softThrough'], v['boneKerfMm'], v['softKerfMm'])
                                                              for v in refine.values()}) == 1 else FAIL,
                                       'note': 'binary outcome and kerf depths compared across dt/2 and h/2'}
                                      if refine and tag == '(a)' else
                                      {'keyOutput': 'through-cut', 'status': NR,
                                       'note': 'run for interpretation (a) only'} if tag == '(b)' else None),
                          seconds=round(time.time() - t0, 1), **common))
    return out


def b2_key(*, rate=40., spacing=1.):
    """B2 interpretation (a) at 45 deg and 5 N on the bone and on the scalp control (Gc 2.79) at a chosen rate and
    cell size: the through-cut flags and kerf depths."""
    import test_physics_cutting as CUT
    nat = native()
    out = {}
    for name, numbers in (('bone', CUT.params('bone')), ('soft', CUT.params('scalp'))):
        tool, q = CUT.scalpel_entry(), CUT.scalpel_pose(45)
        world = nat.World(CUT.coupon_scene(numbers, tools=[tool], spacing=spacing), CUT.hands(right=('scalpel', (1., 5., 2.6), q)),
                          rate)
        select_solver(world)
        if MESH_CONTACT:
            world.set_contact_revision(4)
        for i in range(int(20. * world.rate_hz)):
            p = np.asarray(world.contact.hand('right')['position'])
            CUT.drive(world, 'right', (1. + (i + 1) / world.rate_hz, 5., p[2] - 5. / CUT.K_DRIVE))
            world.tick()
        size = (20., 10., 2.)
        depth, through = CUT.column_depth(world, size, spacing=spacing,
                                          plate=int(round(2 / spacing)), margin=3)
        out[f'{name}Through'] = through
        out[f'{name}KerfMm'] = round(depth, 3)
    return out


def sampled_b2(material, revision, *, stress):
    """B2(a) at 45 degrees, direct pose samples every tick. The stress stroke replaces the frozen 1 mm/s
    feed with the revision's cap. The spring requests 5 N normal load, actual contact forces are measured."""
    import test_physics_cutting as CUT
    cap, angular = {1: (15., 60.), 2: (60., 240.)}[revision]
    feed = cap if stress else 1.
    start, q, tool = (1., 5., 2.6), CUT.scalpel_pose(45), CUT.scalpel_entry()
    scene = CUT.coupon_scene(CUT.params(material), tools=[tool])
    world = native().World(scene, CUT.hands(right=('scalpel', start, q)), 40.)
    params = dict(poseSampleRevision=2, poseSampleAxes=1)
    if revision == 2:
        params['steeringRevision'] = 2
    # Before the first tick the contact cache has no pose. Use the actual start for feedback.
    position = command = start
    trace = []
    for seq in range(1, math.ceil(20. * world.rate_hz / feed) + 1):
        target = (1. + min(20., seq * feed / world.rate_hz), 5., position[2] - 5. / CUT.K_DRIVE)
        world.set_goal(dict(kind='move', slot='right', pose=CUT.pose(target, q), speedMmPerSecond=cap,
                            angularDegPerSecond=angular, parameters=dict(params, poseSampleSeq=seq)))
        world.tick()
        hand = world.contact.hand('right')
        position = hand['position']
        previous, command = command, world.hands()[1]['commandPosition']
        trace.append((*position, *hand['forceN'], hand['deepestStiffMm'], math.dist(previous, command) * world.rate_hz))
    depth, through = CUT.column_depth(world, (20., 10., 2.))
    work = world.cutting.hand('right')['workTotalNmm']
    samples = np.asarray(trace)
    if not np.isfinite(samples).all() or not math.isfinite(work):
        raise ValueError(f'nonfinite sampled B2 response for {material}, steering revision {revision}')
    peak = float(np.linalg.norm(samples[:, 3:6], axis=1).max())
    tip_steps = np.diff(samples[:, :3], axis=0, prepend=[start])
    tip_speed = float(np.linalg.norm(tip_steps, axis=1).max() * world.rate_hz)
    deepest, speed = map(float, samples[:, 6:].max(axis=0))
    # P2a stiff contact limit. The high-speed stroke is outside the manifest's through-cut test.
    checks = dict(contact=0. < peak <= tool['couplingForceCapN'] + 1.e-9, penetration=deepest <= .1,
                  speed=math.isclose(speed, cap) if stress else speed <= cap + 1.e-9)
    if material == 'bone' or not stress:
        checks['throughCut'] = through == (material == 'scalp')
    return dict(feedMmPerSecond=feed, ticks=len(trace), peakCommandMmPerSecond=speed,
                peakTipMmPerSecond=tip_speed, travelMm=position[0] - start[0],
                peakForceN=peak, peakNormalN=float(np.abs(samples[:, 5]).max()), deepestStiffMm=deepest,
                workNmm=work, kerfMm=depth, through=through, checks=checks), trace


def compare_reference_rows(before, after):
    """Compare every recorded field except wall time. Preserve failed and unmeasured rows."""
    def rows(payload):
        out = {row['id']: row for row in payload['results']}
        if not out or len(out) != len(payload['results']):
            raise ValueError('expected nonempty reference results with unique IDs')
        return out

    old, new = rows(before), rows(after)
    changes = {}
    for key in sorted(old.keys() | new.keys()):
        a, b = old.get(key, {}), new.get(key, {})
        fields = sorted(k for k in (a.keys() | b.keys()) - {'seconds'} if k not in a or k not in b or a[k] != b[k])
        if fields:
            changes[key] = fields
    return dict(changedFields=changes, before={k: r['status'] for k, r in old.items()},
                after={k: r['status'] for k, r in new.items()},
                missingCases=sorted(CASES.keys() - {k.split()[0] for k in old.keys() & new.keys()}))


def steering_check(paths, out):
    """Compare the ordinary reference runs across builds, then exercise both sampled revisions on this build."""
    before, after = (json.loads(path.read_text()) for path in paths)
    for key in ('schema', 'manifest', 'manifestFrozen', 'gates', 'fast', 'brainLaw', 'probeContactRevision',
                'solverRevision', 'sheetRevision', 'couplingRevision', 'cuttingContactRevision'):
        if key not in before or before[key] != after.get(key):
            raise ValueError(f'incompatible reference results for {key}')
    if after['manifestFrozen'] != MANIFEST['frozen'] or after['gates'] != gates():
        raise ValueError('reference results differ from the current manifest or gates')
    native()
    if not before.get('build') or not after.get('build') or after['build'] != physics_world.receipt()['binarySha256']:
        raise ValueError('expected two build receipts with the current native build second')
    comparison = compare_reference_rows(before, after)
    summary = dict(schema='resectionlab.physics-steering-check.v1', builds=[before['build'], after['build']],
                   staleSources=[before['staleSources'], after['staleSources']], fast=after['fast'],
                   reference=comparison, sampledB2={})
    ok = not comparison['changedFields']
    for material in ('bone', 'scalp'):
        runs, slow_runs = {}, []
        for revision in (1, 2):
            slow, trace = sampled_b2(material, revision, stress=False)
            stress, _ = sampled_b2(material, revision, stress=True)
            runs[f'revision{revision}'] = dict(slow=slow, stress=stress)
            slow_runs.append((slow, trace))
            ok &= all(slow['checks'].values()) and all(stress['checks'].values())
        runs['slowIdentical'] = slow_runs[0] == slow_runs[1]
        ok &= runs['slowIdentical']
        summary['sampledB2'][material] = runs
    summary['selectedChecksPassed'] = ok
    out.mkdir(parents=True, exist_ok=True)
    text = json.dumps(summary, indent=2, allow_nan=False)
    (out / 'steering-check.json').write_text(text + '\n')
    print(text)
    if not ok:
        raise SystemExit(1)
    return summary


# =====================================================================================================================
# Group D: bone drilling (tests/test_physics_bone.py)
# =====================================================================================================================

def d1_case(fast=False):
    import test_physics_bone as BONE
    case = CASES['D1']
    lo, hi = case['tolerance']['mean_peak_axial_force_N']
    t0 = time.time()
    matrix = {}
    plan = [('baseline', .25, 40)] + ([] if fast else [('dt/2', .25, 80), ('h/2', .125, 40), ('both', .125, 80)])
    for name, mm, hz in plan:
        trace = BONE.d1(mm, hz, 5.30)
        peaks = trace[:, 1:4].max(axis=0)
        matrix[name] = {'pitch_mm': mm, 'hz': hz, 'peakThrustN': round(float(peaks[0]), 4),
                        'peakTorqueNmm': round(float(peaks[1]), 5), 'workJ': round(float(peaks[2]), 5),
                        'breakouts': int((trace[:, 4] > 0).sum())}
    peak = matrix['baseline']['peakThrustN']
    reference = float(case['reference']['value'])
    status = PASS if lo <= peak <= hi else FAIL
    runs = {k: v['peakThrustN'] for k, v in matrix.items()}
    return [record('D1', metric='peak axial (thrust) force against the mean maximum insertion force',
                   value=round(pct(peak, reference), 1), gate=f'{lo}-{hi} N (+/- 20 % of {reference} N)', status=status,
                   reason=f'peak {peak} N against {reference} N ({pct(peak, reference):+.1f} %); held out, second '
                          f'evaluation (rotary revision 2, frozen on D2 before this run; the first, revision 1, gave '
                          f'11.50 N, +539 %); no refit',
                   response={'matrix': matrix}, reference=case['reference'],
                   resolution={'gridPitch_mm': .25, 'subSamples': 4, 'hz': 40, 'feed_mm_s': 1.},
                   refinement=refinement('peak thrust (N)', runs, note='work and torque in response.matrix; breakout '
                                         'count is not resolved (changes with the pitch)') if not fast else None,
                   parameters=[{'name': k, 'value': v[0], 'evidence': v[1]} for k, v in
                               physics_world.CUTTING_PARAMETERS['bone'].items()
                               if k in ('feedCoefficientMPa', 'chipExponent', 'specificCuttingEnergyJPerMm3',
                                        'indentationHardnessMPa')] +
                              [{'name': k, 'value': v[0], 'evidence': v[1]} for k, v in
                               physics_world.ROTARY_DRIVES['fluted-burr'].items()],
                   dispersion=case['tolerance']['experimentalUncertainty'],
                   seconds=round(time.time() - t0, 1), converged=True)]


def d2_case(fast=False):
    """D2 is the calibration source of the bone thrust law (bovine, approximate graph readings): rotary revision 2 fitted
    on it (closed form, the unit's fit) and the same law run through the world with each bit's geometry numbers, one
    plunge per reading; the error of the world's maximum thrust at each reading."""
    import test_physics_bone as BONE
    t0 = time.time()
    ok, text, why = unit(BONE.test_calibration_reproduction)
    x, closed = BONE.d2_fit()
    bone = physics_world.CUTTING_PARAMETERS['bone']
    errors, sims = [], {}
    for diameter in (2.5, 3.2):
        for feed, measured in zip(BONE.D2_FEEDS, BONE.D2_READINGS[diameter]):
            sim = BONE.d2_world(diameter, float(feed))
            sims[f'{diameter} mm, {feed:g} mm/s'] = round(float(sim), 2)
            errors.append(round(float(pct(sim, measured)), 1))
    worst = max(abs(e) for e in errors)
    misses = [k for k, e in zip(sims, errors) if abs(e) > gates()['peak']]
    return [record('D2', metric='maximum thrust of the calibrated law through the world at the 12 approximate readings '
                                '(calibration)',
                   value=worst, gate='<= 20 % (peak force) at every reading', status=PASS if not misses else FAIL,
                   reason=(f'calibration case, rotary revision 2: point thrust {x[0]:.1f} N (2.5 mm bit) and {x[1]:.1f} N '
                           f'(3.2 mm), Kf {x[2]:.1f} MPa, p 1, fitted on the relative errors of the readings (unit '
                           f'reproduction {"holds" if ok else "FAILS: " + str(why)}); world errors by reading {errors} %; '
                           f'outside 20 %: {misses or "none"} (the 3.2 mm series steps from 75 to 210 N between 1 and '
                           f'2 mm/s, which no law at most linear in feed follows)'),
                   response={'worldMaxThrustN': sims, 'errorsPercent': errors,
                             'closedFormErrorsPercent': [round(float(e), 1) for e in closed]},
                   reference={'feed_mm_s': BONE.D2_FEEDS.tolist(),
                              **{f'approxThrustN_{d}mm': BONE.D2_READINGS[d].tolist() for d in (2.5, 3.2)}},
                   resolution={'gridPitch_mm': .5, 'subSamples': 4, 'hz': 40},
                   refinement={'keyOutput': 'maximum thrust', 'status': 'NOT RUN',
                               'note': 'the world reproduces the closed form within 0.8 % at every reading'},
                   parameters=[{'name': k, 'value': bone[k][0], 'evidence': bone[k][1]}
                               for k in ('feedCoefficientMPa', 'chipExponent', 'indentationHardnessMPa')],
                   dispersion='readings off graphs (nearest 5 N), no error bars digitised; the paper reports 0.5 vs 1 '
                              'and 2 vs 2.5 mm/s as not significantly different',
                   seconds=round(time.time() - t0, 1), converged=True)]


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
    ok, text, why = unit(F.test_e4a_calibration)
    cal = re.findall(r'\[E4a calibration\] (\S+) \(([\d.]+) mm\): ([\d.]+) mmHg against ([\d.]+) \+/- ([\d.]+) mmHg: '
                     r'error ([+-][\d.]+) %', text)
    e4a = CASES['E4a']
    strength = physics_world.FLUID_PARAMETERS['sealStrengthNPerMm']
    if cal:
        errors = [float(r[5]) for r in cal]
        out.append(record('E4a', metric='burst pressure at full dose against the three 35 N calibre groups (calibration)',
                          value=max(abs(e) for e in errors), gate=f'<= {gates()["peak"]} % per group',
                          status=PASS if ok else FAIL,
                          reason=('calibration case: one seal strength fitted on the three groups (Q3; the first '
                                  'calibration took the 1-6 mm group alone, exact by construction); ' +
                                  '; '.join(f'{r[0]} ({r[1]} mm) {float(r[2]):.1f} against {r[3]} +/- {r[4]} mmHg '
                                            f'({r[5]} %)' for r in cal)),
                          response={r[0]: float(r[2]) for r in cal}, reference={r[0]: float(r[3]) for r in cal},
                          resolution={'dt_s': 1 / 40., 'cell_mm': 1.},
                          refinement={'keyOutput': 'burst pressure', 'status': 'NOT APPLICABLE',
                                      'note': 'Laplace burst P = S phi / r of the declared calibre: closed form of the '
                                              'seal share, no discretisation'},
                          parameters=[{'name': 'sealStrengthNPerMm', 'value': strength[0], 'evidence': strength[1]}],
                          dispersion=str({g: e4a['reference']['values'][g]['35N'] for g in e4a['reference']['values']}),
                          seconds=round(time.time() - t0, 1), converged=True))
    ok, text, why = unit(F.test_e4b_held_out)
    held = re.findall(r'\[E4b held out, second evaluation\] (\S+) \(([\d.]+) mm\): ([\d.]+) mmHg against ([\d.]+) '
                      r'mmHg: error ([+-][\d.]+) %', text)
    if held:
        errors = [float(r[4]) for r in held]
        out.append(record('E4b', metric='burst pressure error by calibre group (held out, second evaluation)',
                          value=max(abs(e) for e in errors), gate='none: SD not reported (comparison only)',
                          status=NG,
                          reason=('comparison only (Table 1 omits group SDs. The EBVS means rise and then '
                                  'fall with calibre, which no monotone calibre law follows): ' +
                                  '; '.join(f'{r[0]} ({r[1]} mm) {float(r[2]):.1f} against {r[3]} mmHg ({r[4]} %)'
                                            for r in held) + '; first evaluation +138, -72, -74 %'),
                          response={r[0]: float(r[2]) for r in held}, reference={r[0]: float(r[3]) for r in held},
                          resolution={'dt_s': 1 / 40., 'cell_mm': 1.},
                          refinement={'keyOutput': 'burst pressure', 'status': 'NOT APPLICABLE',
                                      'note': 'closed-form Laplace burst of the declared calibre'},
                          dispersion=Q5_EVIDENCE['E4b']['dispersion'],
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
runner('A2a')(lambda fast: [tensile_case('A2a', 'dura', fast)])
runner('A3')(lambda fast: [tensile_case('A3', 'scalp', fast)])
runner('A2b', slow=True)(lambda fast: [a2b_case(fast)])
runner('A1d', slow=True)(lambda fast: [a1d_case(fast)])
runner('A5', slow=True)(lambda fast: [a5_case(fast)])
runner('A4a', 'A4b')(a4_cases)
runner('IND', slow=True)(lambda fast: [indentation_block(fast)])
runner('B1', 'B2', slow=True)(b_cases)
runner('C1', 'C2', 'C3', 'C4')(c_cases)
runner('D1', slow=True)(d1_case)
runner('D2')(d2_case)
runner('E1', 'E2', 'E3', 'E4a', 'E4b')(e_cases)


def run(keys=None, fast=False, log=print):
    results, done = [], set()
    if keys is not None:
        if 'VESSEL' in keys:
            results.append(vessel_hold())
        for k in ('STABILITY', 'TRANSFER', 'HOLD'):
            if k in keys:
                results.append(block_checks(k))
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
    parser.add_argument('--steering-check', nargs=2, type=Path, metavar=('BEFORE', 'AFTER'),
                        help='compare two existing reference JSON files and check sampled B2 at both steering caps')
    parser.add_argument('--cases', help='comma-separated case keys (A1a, B1, C3, IND, ...)')
    parser.add_argument('--fast', action='store_true', help='no refinement runs; skip the slow cases')
    parser.add_argument('--out', default=str(OUT), help='output directory')
    parser.add_argument('--merge', action='store_true',
                        help='assemble results.json / results.md from the per-selection files in --out (newest wins)')
    parser.add_argument('--progress', action='store_true', help='print probe progress to stderr')
    parser.add_argument('--calibration', action='store_true', help='also the labelled A1a calibration line')
    parser.add_argument('--sheet-revision', type=int, choices=(1, 2),
                        default=int(os.environ.get('RESECTIONLAB_NATIVE_SHEET') or 1),
                        help='elastic dura and scalp, 1 for the original element, 2 for incompatible modes')
    parser.add_argument('--coupling-revision', type=int, choices=(1, 2, 3),
                        default=int(os.environ.get('RESECTIONLAB_NATIVE_COUPLING') or 1),
                        help='brain and dura interface, 1 unilateral, 2 staggered, 3 joint with tensile release')
    parser.add_argument('--solver-revision', type=int, choices=(1, 3, 4, 5, 6), default=1,
                        help='recorded solver (1), linear factor solvers (3 and 4) or Ogden A1 solvers (5 and 6)')
    parser.add_argument('--field-revision', type=int, choices=(0, 1), default=0,
                        help='the whole-field layer under the brain (1); needs the linear law and solver 1')
    parser.add_argument('--strand-revision', type=int, choices=(0, 1), default=0,
                        help='slivers between cuts as exact blocks of the smoother (1); needs the linear law and solver 1')
    parser.add_argument('--contact-revision', type=int, choices=(3, 4), default=3,
                        help='Q2 probe surface (3) or mesh pressure on each original fixture surface (4)')
    parser.add_argument('--brain-law', choices=('linear-corotational', 'ogden-1', physics_world.OGDEN_ELASTIC, 'both'), default='linear-corotational')
    args = parser.parse_args(argv)
    if args.steering_check:
        return steering_check(args.steering_check, Path(args.out))
    global PROGRESS, BRAIN_LAW, PROBE_CONTACT_REVISION, MESH_CONTACT, SOLVER_REVISION
    SOLVER_REVISION = args.solver_revision
    if args.field_revision:
        if SOLVER_REVISION != 1 or args.brain_law != 'linear-corotational':
            parser.error('field 1 uses the linear constitutive family with solver 1')
        args.out = str(Path(args.out) / 'field-1')
    if args.strand_revision:
        if SOLVER_REVISION != 1 or args.brain_law != 'linear-corotational':
            parser.error('strands 1 use the linear constitutive family with solver 1')
        args.out = str(Path(args.out) / 'strands-1')
    if args.sheet_revision == 2:
        if SOLVER_REVISION != 1 or args.brain_law != 'linear-corotational':
            parser.error('sheet 2 uses the linear constitutive family with solver 1')
        args.out = str(Path(args.out) / 'sheet-2')
    if args.coupling_revision >= 2:
        if SOLVER_REVISION != 1 or args.brain_law != 'linear-corotational':
            parser.error(f'coupling {args.coupling_revision} uses the linear constitutive family with solver 1')
        args.out = str(Path(args.out) / f'coupling-{args.coupling_revision}')
    if SOLVER_REVISION in (5, 6):
        if args.brain_law != physics_world.OGDEN_ELASTIC:
            parser.error(f'solver {SOLVER_REVISION} probes require --brain-law ogden-elastic-1')
        args.out = str(Path(args.out) / f'solver-{SOLVER_REVISION}')
    if SOLVER_REVISION == 3:
        if args.brain_law != 'linear-corotational' or (not args.merge and
                (not args.cases or set(args.cases.split(',')) - {'A1d', 'A2b', 'A5', 'B1', 'B2', 'IND'})):
            parser.error('solver 3 requires linear contact cases A1d, A2b, A5, B1, B2 or IND')
        args.out = str(Path(args.out) / 'solver-3')
    if SOLVER_REVISION == 4:
        if args.brain_law != 'linear-corotational':
            parser.error('solver 4 requires the linear law')
        args.out = str(Path(args.out) / 'solver-4')
    PROBE_CONTACT_REVISION = args.contact_revision
    MESH_CONTACT = PROBE_CONTACT_REVISION == 4
    if args.brain_law == 'both':
        if not args.cases:
            parser.error('select cases to compare')
        return [main(['--contact-revision', str(args.contact_revision), '--brain-law', law, '--cases', args.cases, '--out', args.out] +
                     (['--fast'] if args.fast else []) + (['--progress'] if args.progress else []))
                for law in ('linear-corotational', 'ogden-1')]
    BRAIN_LAW = args.brain_law
    if MESH_CONTACT:
        args.out = str(Path(args.out) / 'contact-4')
    if BRAIN_LAW in ('ogden-1', physics_world.OGDEN_ELASTIC):
        args.out = str(Path(args.out) / BRAIN_LAW)
        if not args.merge and not args.cases:
            parser.error(f'select brain cases explicitly for {BRAIN_LAW}')
    print('Brain law', BRAIN_LAW)
    PROGRESS = args.progress
    if args.merge:
        return merge(Path(args.out))
    native()
    keys = set(args.cases.split(',')) if args.cases else None
    if keys and BRAIN_LAW == physics_world.OGDEN_ELASTIC and keys - {'A1a', 'A1b', 'A1c'}:
        parser.error('ogden-elastic-1 supports A1a, A1b and A1c')
    if keys and BRAIN_LAW == 'ogden-1' and keys - {'A1a', 'A1b', 'A1c', 'A1d', 'A2b', 'A5', 'IND', 'STABILITY', 'TRANSFER', 'HOLD', 'VESSEL'}:
        parser.error('unsupported Ogden case')
    if keys and BRAIN_LAW != 'ogden-1' and keys & {'STABILITY', 'TRANSFER', 'HOLD'}:
        parser.error('these additional checks require --brain-law ogden-1')
    # Several frozen cases call the test fixtures' world constructors.
    # Select the same native law for all of them and restore the caller's environment.
    selected = {'RESECTIONLAB_NATIVE_SHEET': args.sheet_revision, 'RESECTIONLAB_NATIVE_COUPLING': args.coupling_revision,
                'RESECTIONLAB_NATIVE_STRANDS': args.strand_revision, 'RESECTIONLAB_NATIVE_FIELD': args.field_revision}
    previous = {env: os.environ.get(env) for env in selected}
    try:
        os.environ.update({env: str(value) for env, value in selected.items()})
        results = run(keys, args.fast)
    finally:
        for env, value in previous.items():
            if value is None:
                os.environ.pop(env, None)
            else:
                os.environ[env] = value
    payload = {'schema': 'resectionlab.physics-reference-results.v1', 'manifest': str(MANIFEST_PATH.relative_to(ROOT)),
               'manifestFrozen': MANIFEST['frozen'], 'build': (physics_world.receipt() or {}).get('binarySha256'),
               'staleSources': stale_sources(),
               'brainLaw': BRAIN_LAW, 'probeContactRevision': PROBE_CONTACT_REVISION, 'solverRevision': SOLVER_REVISION,
               'strandRevision': args.strand_revision, 'fieldRevision': args.field_revision,
               'sheetRevision': args.sheet_revision, 'couplingRevision': args.coupling_revision,
               'cuttingContactRevision': 4 if MESH_CONTACT else 1, 'fast': args.fast, 'gates': gates(), 'results': results}
    if BRAIN_LAW == 'linear-corotational' and (args.calibration or (keys is None and not args.fast)):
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


def merge(out):
    """One table from the per-selection result files (each case's newest record; manifest order)."""
    records, calibration, stale, builds = {}, None, set(), set()
    for f in sorted(out.glob('results-*.json'), key=lambda f: f.stat().st_mtime):
        payload = json.loads(f.read_text())
        builds.add(payload.get('build'))
        stale.update(payload.get('staleSources') or [])
        for r in payload['results']:
            records[r['id']] = {**r, 'file': f.name}
        calibration = payload.get('a1Calibration') or calibration
    results = [records[i] for k in RUNNERS for i in sorted(records) if i == k or i.startswith(k + ' ')]
    payload = {'schema': 'resectionlab.physics-reference-results.v1', 'manifest': str(MANIFEST_PATH.relative_to(ROOT)),
               'manifestFrozen': MANIFEST['frozen'], 'builds': sorted(b for b in builds if b),
               'staleSources': sorted(stale), 'gates': gates(), 'results': results, 'a1Calibration': calibration}
    (out / 'results.json').write_text(json.dumps(payload, indent=1, default=float))
    table = markdown(results)
    (out / 'results.md').write_text(table + '\n')
    print(table)
    return payload


if __name__ == '__main__':
    main()
