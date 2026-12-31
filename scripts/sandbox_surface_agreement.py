#!/usr/bin/env python3
"""Run G19 through the real hidden app on local prepared starts. All points are RAS+ mm."""
from __future__ import annotations

import argparse
import gc
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.sandbox_prepared import DRIVER, ELECTRON, PACKAGES, SURFACES, check_package, digest, hidden_access, open_field
from resectionlab import surface_agreement as check

SIZES = ('1050x720', '1440x900')

def registered_sites(name):
    straight, angled = [.204, -.232, -.951], [-.742, -.083, -.665]
    return [
        dict(site='C1', ras=[-.8169, 20.3941, 95.8241], directions=dict(S=straight, A=angled)),
        # On both preparations the 45 mm tilted station is inside scalp.
        dict(site='P2', ras=[17.4, 17.4, 89.3], travelMm=220, directions=dict(S=straight, tilt=[.646, -.734, -.207])),
        dict(site='P3', ras=[4.4895, 13.1985, 97.2408], directions=dict(S=straight, tilt=[-.9509, .0398, -.3068], A=angled)),
        dict(site='M', ras=[.012349334364772702, 21.314878573898284, 95.97031790103192],
             travelMm=220 if name == 'dec13' else 45, directions=dict(S=straight, A=angled)),
        dict(site='D', ras=[13.2, 9.5, 91.7], directions=dict(S=straight, A=angled)),
        dict(site='V', ras=[16.03877107251934, 7.6411949742316665, 93.2899852561881],
             directions=dict(S=straight, A=angled)),
    ]


def read_sites(path):
    rows = json.loads(path.read_text())
    if not isinstance(rows, list) or not rows:
        raise ValueError('Expected a nonempty list of sites')
    names = {'all'}
    for row in rows:
        if (not isinstance(row, dict) or not isinstance(row.get('site'), str) or not row['site'].strip()
                or row['site'] in names or 'ras' not in row or not isinstance(row.get('directions'), dict)
                or not row['directions'] or not all(key.strip() for key in row['directions'])):
            raise ValueError('Each site needs a unique site name, ras and a map of named directions')
        names.add(row['site'])
        for v in row['directions'].values():
            check.unit(v)
    return rows


def write(path, data):
    with path.open('x') as stream:
        json.dump(data, stream, allow_nan=False, separators=(',', ':'))
        stream.write('\n')


def microscope(package, assets, size, flags, path, options):
    live = hidden_access('agreement', package, assets, size, flags, path, options)
    access = live.get('sandboxAccess') or {}
    if live.get('scene') != 'source surfaces' or not access.get('passed') or 'agreement' not in access:
        raise ValueError(f'No completed source-surface comparison. See {log.name}')
    return access['agreement']


def results(grid, rays, ways, sites, view, output):
    camera, reprojection = check.camera_rays(view)
    pixels = check.compare(grid, camera)
    measured = check.compare(grid, [dict(r, hit=h) for r, h in zip(rays, view['registered'], strict=True)])
    write(output / 'camera.json', pixels)
    write(output / 'registered.json', measured)
    summary = check.summarize(pixels, measured, sites, ways)
    summary.update(projectionErrorMm=reprojection, pixels=len(camera), missedPicks=sum(r['ras'] is None for r in camera))
    write(output / 'summary.json', summary)
    return summary


def render(result):
    def fmt(x):
        return '—' if x is None else f'{x:.2f}'

    def witness(w):
        if not w:
            return '—'
        return f"{w['part']} · {w['name']} ({w['shortMm']:.2f} mm)" + (' · already inside' if w['initialOverlap'] else '')

    table = ['|Site|Tissue|Physical|Drawn|Within 1 mm|% physical|% drawn|Signed median mm|Absolute p95 mm|Result|',
             '|---|---|---:|---:|---:|---:|---:|---:|---:|---|']
    for row in result['camera']:
        table.append('|' + '|'.join([row['area'], row['material'], str(row['physical']), str(row['drawn']), str(row['within1']),
                                     *[fmt(row[k]) for k in ('ofPhysical', 'ofDrawn', 'medianMm', 'absP95Mm')], row['verdict']]) + '|')
    table += ['', '|Site|Axis|First solid sample|Grid front|Drawn|Difference mm|Disk / 49|Engine touch|Engine block|Result|Reason|',
              '|---|---|---|---|---|---:|---:|---|---|---|---|']
    for row in result['directions']:
        ray = row['rays'].get('first', {})
        table.append('|' + '|'.join([row['site'], row['angle'], witness(row['rigid']['first']), ray.get('front', '—'),
                                     ray.get('drawn', '—'), fmt(ray.get('delta')), str(row['faceMatches']),
                                     row['native'].get('refused') or witness(row['native']['first']),
                                     witness(row['native']['block']), row['verdict'], ' · '.join(row['reasons'])]) + '|')
    return '\n'.join(table)


def run(name, package, assets, sites, sizes, output):
    output.mkdir()
    print(f'Reopening {name}', flush=True)
    grid, scene, world, flags, info = open_field(name, package)
    before = world.snapshot()
    rays, ways = check.register(grid, scene, world, sites)
    if world.snapshot() != before:
        raise ValueError('Agreement probes changed the diagnostic world')
    del world, scene, before
    grid.__dict__.pop('_index', None)
    gc.collect()
    options = output / 'options.json'
    write(options, dict(rays=[dict(origin=r['origin'], direction=r['direction']) for r in rays]))
    write(output / 'start.json', dict(info, flags=flags, sites=sites, surfaces=digest(assets / SURFACES),
                                      binary=digest(next((ROOT / 'src/resectionlab').glob('_physics_cpp*.so'))),
                                      desktop=digest(ROOT / 'desktop/dist/index.html'), driver=digest(DRIVER.with_name('live-surface-agreement.cjs'))))
    reports = {}
    for size in sizes:
        print(f'Probing {name} at {size}', flush=True)
        folder = output / size
        folder.mkdir()
        view = microscope(package, assets, size, flags, folder, options)
        report = results(grid, rays, ways, sites, view, folder)
        reports[size] = report['verdict']
        print(f"{name} {size} {reports[size]}", flush=True)
        text = f"# {name} {size} · {reports[size]}\n\n" + (
            'Assisted working view, RAS+ mm. Camera rows use the whole field or the neighbourhood within 25 mm. '
            'G19 needs 30 hits in each denominator and 90% within 1 mm in each. Generic vessel picks cannot confirm vein identity. '
            'A separate row reports that evidence. Tissue labels describe the model only. Patient accuracy is UNKNOWN.\n\n'
            'The CUSA approaches from the axial air station. Distances in parentheses give the remaining travel. '
            'Tilt axes test the final heading alone, without reproducing the earlier turn in place. '
            'The 49 disk rays measure the front only. The continuous solid and native way query each need an agreeing '
            'first witness. A hard sample can lie behind it. See camera.json and registered.json for each ray.\n\n')
        (folder / 'table.md').write_text(text + render(report) + '\n')
        print(render(report), flush=True)
        write(folder / 'view.json', dict(field=view['field'], camera=view['camera']))
    return reports


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True, help='New private folder for diagnostics and captures')
    parser.add_argument('--start', choices=['both', *PACKAGES, 'saved'], default='both')
    parser.add_argument('--package', type=Path, help='Override one start location or choose a saved practice')
    parser.add_argument('--assets', type=Path, help='Directory containing the matching source surfaces')
    parser.add_argument('--sites', type=Path, help='JSON list with site, ras and directions per site')
    parser.add_argument('--size', choices=['both', *SIZES], default='both')
    args = parser.parse_args(argv)
    if args.start == 'both' and (args.package or args.assets):
        parser.error('Select one --start when specifying --package or --assets')
    if args.start == 'saved' and not (args.package and args.sites):
        parser.error('--start saved needs --package and --sites in that scan frame')
    try:
        fixtures, missing = {}, []
        for name in (PACKAGES if args.start == 'both' else [args.start]):
            package = (args.package or PACKAGES[name]).resolve()
            assets = (args.assets or package.parent).resolve()
            if not (assets / SURFACES).is_file() and name in PACKAGES and not args.assets:
                assets = PACKAGES[name].parent
            try:
                check_package(name, package)
                if not (assets / SURFACES).is_file():
                    raise ValueError(f'Missing local {name} surfaces at {assets / SURFACES}. Supply --assets.')
                fixtures[name] = (package, assets)
            except ValueError as e:
                missing.append(str(e))
        if missing:
            raise ValueError('\n'.join(missing))
        sites = read_sites(args.sites) if args.sites else None
        if not ELECTRON.exists() or not (ROOT / 'desktop/dist/index.html').is_file():
            raise ValueError('Install desktop dependencies and run pnpm --dir desktop build')
        output = args.output.resolve()
        output.mkdir(parents=True)
        sizes = SIZES if args.size == 'both' else [args.size]
        data = {name: run(name, p, a, sites or registered_sites(name), sizes, output / name)
                for name, (p, a) in fixtures.items()}
        outcome = check.worst(s for run_data in data.values() for s in run_data.values())
        write(output / 'agreement.json', dict(verdict=outcome, results=data))
        return {'PASS': 0, 'FAIL': 1, 'UNVERIFIED': 3}[outcome]
    except (ValueError, OSError, StopIteration) as e:
        parser.error(str(e) or 'Build the native module with python -m resectionlab.build_physics_native')


if __name__ == '__main__':
    for key in tuple(os.environ):
        if key.startswith(('RESECTIONLAB_', 'RESSECTIONLAB_')):
            del os.environ[key]
    sys.exit(main())
