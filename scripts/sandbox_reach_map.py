#!/usr/bin/env python3
"""Compare two straight tool directions on a prepared Sandbox start. All geometry is RAS+ mm."""
from __future__ import annotations

import argparse
from itertools import combinations
import json
import os
from pathlib import Path
import sys
from time import perf_counter

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.sandbox_prepared import PACKAGES, check_package, prepared_start
from resectionlab.reach_outline import layers_from, prepared_outline, survey_axes
from resectionlab.sandbox_reach import PreparedReach, reach_map
from resectionlab.surface_agreement import unit


def write(path, value):
    with path.open('x') as stream:
        json.dump(value, stream, allow_nan=False, separators=(',', ':'))
        stream.write('\n')


def variant_name(receipt, index):
    variant = receipt['variants'][index]
    ids = variant['structures']
    if not ids:
        return 'Nominal'
    label = receipt['structures'][ids[0]-1]['name'] if len(ids) == 1 else 'All estimates'
    return f"{label} {variant['mm']:+g} mm"


def table(receipt):
    c = receipt['comparison']
    a, b = receipt['directions']
    if c['reversalVariants']:
        which = ', '.join(variant_name(receipt, i) for i in c['reversalVariants'])
        lead = f"**{receipt['headline']}** The order changes at {which}."
    else:
        lead = f"**{receipt['headline']}**"
    target = receipt['targets']
    lines = [lead, '', f"{receipt['start']['start']} · {receipt['instrument']} · "
             f"{len(target['ras']):,} modelled points at least {target['spacingMm']:g} mm apart. "
             f"{target['retainedSamples'].count(0)} point cells have no retained target sample.",
             '', receipt['scope'], '',
             '| Model | Both | A only | B only | Neither | UNKNOWN |',
             '|---|---:|---:|---:|---:|---:|']
    for i, row in enumerate(c['byVariant']):
        lines.append(f"| {variant_name(receipt, i)} | {row['both']} | {row['aOnly']} | "
                     f"{row['bOnly']} | {row['neither']} | {row['unknown']} |")
    lines += ['', '| Direction in RAS+ | Reaches all variants | Blocked in all | Sensitive | UNKNOWN | Only this one in all |',
              '|---|---:|---:|---:|---:|---:|']
    for d, name in [(a, 'A'), (b, 'B')]:
        n = d['counts']
        xyz = ', '.join(f'{v:+.4f}' for v in d['axis'])
        lines.append(f"| {name} ({xyz}) | {n['reachable']} | {n['blocked']} | {n['sensitive']} | "
                     f"{n['unknown']} | {len(c['always'+name+'Only'])} |")
    lines += ['', f"At {c['sensitive']} places at least one direction changes. "
              'An exclusive count is retained only at the same places in every variant.',
              '', 'The named obstacles in this model are', '']
    for region in receipt['structures']:
        extra = ' · assumed flap pose' if region['posed'] else ''
        if region.get('support') == 'UNKNOWN':
            extra += ' · retained support UNKNOWN'
        if 'cellsByOffset' in region:
            lost = [delta for delta, count in zip(receipt['offsetsMm'], region['cellsByOffset']) if not count]
            if lost:
                extra += ' · label erased at ' + ', '.join(f'{v:+g} mm' for v in lost)
        lines.append(f"- {region['name']} · {region['provenance']}{extra}")
    lines += ['', receipt['variation'], 'A modelled intercept or gap does not establish patient anatomy.',
              '', 'Timings in seconds include all requested vessel variants.', '']
    for part, seconds in receipt['timingSeconds'].items():
        lines.append(f'- {part} · {seconds:.3f}')
    return '\n'.join(lines)+'\n'


def registered_check(grid, scene, outline, layers, roll, info, output):
    """Check the historical standing split before running the full zero-allowance sweep."""
    measured = PreparedReach(grid, scene, outline, layers, sizes=(), standing=True)
    directions = survey_axes(outline.info['corridor'])
    receipt = reach_map(measured, 'cusa', directions, roll=roll, start=info)
    reaches = np.array([d['limits'][0] for d in receipt['directions']]) == 0
    straight, any_direction = int(reaches[0].sum()), int(reaches.any(axis=0).sum())
    split = [straight, any_direction-straight, reaches.shape[1]-any_direction]
    receipt['straightLeanedNone'] = split
    write(output/'standing.json', receipt)
    print('December 25 standing split', split, flush=True)
    if split != [327, 827, 348]:
        raise ValueError('Standing result changed. See standing.json before comparing approaches.')


def check_pairs(prepared, instrument, roll, info, output):
    """Explore the registered 25 headings in fixed order, without selecting a preferred direction."""
    started = perf_counter()
    axes = survey_axes(prepared.outline.info['corridor'])
    counts, unknown = [], []
    for axis in axes.values():
        observations = prepared.measure(instrument, axis, roll=roll)
        limits = np.asarray(observations['limits'], float)
        counts.append((limits == 0).sum(1))
        unknown.append((~np.isfinite(limits)).sum(1))
    reversals, incomplete = [], []
    for i, j in combinations(range(len(axes)), 2):
        if unknown[i].any() or unknown[j].any():
            incomplete.append([i, j])
            continue
        difference = counts[i]-counts[j]
        if difference.min() < 0 < difference.max():
            reversals.append([i, j])
    elapsed = perf_counter()-started
    pairs = len(axes)*(len(axes)-1)//2
    print(f'{len(reversals)} of {pairs} heading pairs reversed. {len(incomplete)} UNKNOWN.')
    summary = dict(schema='sandbox-reach-pairs-v1', start=info, instrument=instrument, frame='RAS+ mm',
                   source='reach.json', scope='Exploratory sweep on the same targets, structures and variants as source.',
                   headings=[dict(name=name, axis=axis.tolist()) for name, axis in axes.items()],
                   pairs=pairs, reversals=reversals, incomplete=incomplete,
                   encoding='Unordered pairs of zero-based heading indices. Counts by heading then by variant.',
                   reaches=np.asarray(counts).tolist(), unknown=np.asarray(unknown).tolist(), seconds=elapsed)
    write(output/'pairs.json', summary)
    if reversals:
        i, j = reversals[0]
        pair = {name: axes[name] for name in (list(axes)[i], list(axes)[j])}
        example = reach_map(prepared, instrument, pair, roll=roll, start=info)
        example['timingSeconds'] = {'All 25 directions from prepared envelopes': elapsed}
        write(output/'first-reversal.json', example)
        (output/'first-reversal.md').write_text(table(example))
    return summary


def measure(args, package):
    origin = perf_counter()
    grid, scene, world, _, info, engine = prepared_start(args.start, package, args.instrument)
    opened = perf_counter()
    output = args.output.resolve()
    output.mkdir(parents=True)
    layers = layers_from(engine.scene.properties)
    roll = next(h['quaternion'] for h in world.hands() if h['slot'] == 'right')
    if args.survey:
        registered_check(grid, scene, prepared_outline(grid, engine), layers, roll, info, output)
    t0 = perf_counter()
    outline = prepared_outline(grid, engine, spacing_mm=args.spacing_mm, axis=args.corridor)
    prepared = PreparedReach(grid, scene, outline, layers, sizes=args.sizes_mm)
    a = unit(args.a) if args.a is not None else outline.info['corridor']
    b = unit(args.b) if args.b is not None else [-.742, -.083, -.665]
    t1 = perf_counter()
    prepared.measure(args.instrument, a, roll=roll)
    t2 = perf_counter()
    prepared.measure(args.instrument, b, roll=roll)
    t3 = perf_counter()
    receipt = reach_map(prepared, args.instrument, {'A': a, 'B': b}, roll=roll, start=info)
    t4 = perf_counter()
    receipt['timingSeconds'] = {'Open package and restore field': opened-origin,
                                'Sample outline and build envelopes': t1-t0,
                                'Direction A': t2-t1, 'Direction B': t3-t2,
                                'Compare cached results': t4-t3, 'One direction from restored field': t2-t0}
    write(output/'reach.json', receipt)
    report = table(receipt)
    (output/'table.md').write_text(report)
    print(report)
    if args.check_pairs:
        check_pairs(prepared, args.instrument, roll, info, output)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path, help='New private folder for reach.json and table.md')
    parser.add_argument('--start', choices=[*PACKAGES, 'saved'], default='dec13')
    parser.add_argument('--package', type=Path)
    parser.add_argument('--instrument', default='cusa')
    parser.add_argument('--survey', action='store_true', help='First verify the 25-direction CUSA standing study on dec13')
    parser.add_argument('--check-pairs', action='store_true',
                        help='Also check all 300 heading pairs from the 25-direction grid for reversals')
    parser.add_argument('--spacing-mm', type=float, default=3.)
    parser.add_argument('--sizes-mm', nargs='+', type=float, default=[1., 2.], help='Positive offsets, tested in both signs')
    for flag, help_text in [('a', 'A inward axis, defaults to corridor'), ('b', 'B inward axis, defaults to the December lean'),
                            ('corridor', 'Outline sampling axis, defaults to the inward working-grid normal')]:
        parser.add_argument('--'+flag, nargs=3, type=float, metavar=('R', 'A', 'S'), help=help_text)
    args = parser.parse_args(argv)
    if args.start == 'saved' and not (args.package and args.b):
        parser.error('--start saved needs --package and --b in that scan frame')
    if args.survey and (args.start != 'dec13' or args.instrument != 'cusa'):
        parser.error('--survey needs --start dec13 and --instrument cusa')
    if args.output.exists():
        parser.error('Use a new output folder')
    try:
        package = (args.package or PACKAGES[args.start]).resolve()
        check_package(args.start, package)
        measure(args, package)
        return 0
    except (ValueError, OSError, StopIteration) as e:
        parser.error(str(e) or 'No registered instrument in this prepared start')


if __name__ == '__main__':
    for key in tuple(os.environ):
        if key.startswith(('RESECTIONLAB_', 'RESSECTIONLAB_')):
            del os.environ[key]
    sys.exit(main())
