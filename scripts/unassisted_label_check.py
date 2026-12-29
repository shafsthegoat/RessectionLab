#!/usr/bin/env python3
"""Does the Sandbox's unassisted display show the lesion label anywhere? One field, drawn with different lesion masks.

    .venv/bin/python scripts/unassisted_label_check.py START OUTPUT --plan STILLS.json [--edits EDITS.json] [--masks same,emptied,shifted] [--display unassisted]

Opens START hidden once with its own lesion mask and once with each of the others (`desktop/tests/lesion-relabel`: the engine keeps the true labels, only the
arrays sent to the window change), takes the stills of the plan (`verify-live-practice.cjs --stills-plan`) and compares the operating field pixel for pixel, without the corner
readout that shows the running clock (its words have their own test, desktop/tests/field-display.test.mjs). `same` repeats the first run: what differs there is left out too. `--edits` clears tissue at the start (RESECTIONLAB_NATIVE_START_EDITS): use one file for the opened dura and one with a cut into
the lesion. Exit 1 if any other pixel of a still differs. With --display assisted the difference is expected (the control). Local, no upload."""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

ROOT = Path(__file__).resolve().parents[1]
LIMIT_S = 120   # a start opens and takes its stills in about 40 s; a window that refuses the case waits for ever


def without_readouts(shape, boxes, margin=8):
    """The corner readout with the running clock, wherever one of the runs drew it: its digits differ with the second a still was taken in."""
    out = np.zeros(shape[:2], bool)
    for x0, y0, x1, y1 in filter(None, boxes):
        if not (.9 * out.shape[1] < x1 <= out.shape[1] and .9 * out.shape[0] < y1 <= out.shape[0]):
            raise ValueError(f'The clock stands in the lower right corner of the field, and this still puts it at {[x0, y0, x1, y1]} of {out.shape[1]} x {out.shape[0]}')
        out[max(y0 - margin, 0):y1 + margin, max(x0 - margin, 0):x1 + margin] = True
    return out


def restless(images):
    """Pixels that repeats of one run do not share (a moving glint), with a margin of 24 pixels: nothing is claimed there."""
    first, still = np.asarray(images[0], int)[..., :3], None
    for image in images[1:]:
        moved = (np.asarray(image, int)[..., :3] != first).any(axis=2)
        still = moved if still is None else still | moved
    return np.zeros(first.shape[:2], bool) if still is None or not still.any() else ndimage.binary_dilation(still, structure=np.ones((3, 3)), iterations=24)


def difference(a, b, ignore=None):
    """Pixels that differ at all, by more than 14 of 255 in a channel, the largest step and the box of the larger ones, outside `ignore`."""
    a, b = np.asarray(a, int)[..., :3], np.asarray(b, int)[..., :3]
    if a.shape != b.shape:
        raise ValueError(f'The stills have different sizes: {a.shape} and {b.shape}')
    step = np.abs(a - b).max(axis=2)
    if ignore is not None:
        step[ignore] = 0
    y, x = np.nonzero(step > 14)
    return {'pixels': int(step.size), 'any': int((step > 0).sum()), 'over14': len(x), 'largest': int(step.max()),
            'box': [int(x.min()), int(y.min()), int(x.max()), int(y.max())] if len(x) else None}


def run(start, folder, plan, edits, mask, display):
    env = {**os.environ, 'RESECTIONLAB_SANDBOX_START': str(start), 'RESSECTIONLAB_SOURCE_SURFACE_DIRS': str(start.parent),
           'RESSECTIONLAB_REHEARSAL_TIMING': '1', 'RESSECTIONLAB_REQUIRE_WARM_OPEN': '1', 'RESSECTIONLAB_STATE_STREAM': '1'}
    for name in ('ELECTRON_RUN_AS_NODE', 'RESECTIONLAB_SANDBOX_WORLD', 'RESECTIONLAB_REFERENCE_PATHS', 'RESECTIONLAB_NATIVE_START_EDITS'):
        env.pop(name, None)
    if edits:
        env['RESECTIONLAB_NATIVE_START_EDITS'] = Path(edits).read_text()
    folder.mkdir(parents=True)
    command = [str(ROOT / 'desktop/node_modules/.bin/electron'), 'desktop/electron/verify-live-practice.cjs', str(start), str(folder / 'movie'), '--sandbox',
               '--field-display', display, '--stepping', 'r3-40', '--size', '1440x900', '--stills', '--stills-plan', str(plan), '--scratch', str(folder)]
    if mask not in ('own', 'same'):
        command += ['--lesion-mask', mask]
    with open(folder / 'run.log', 'w') as log:
        try:
            code = subprocess.run(command, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT, timeout=LIMIT_S).returncode
        except subprocess.TimeoutExpired:
            raise SystemExit(f'{mask}: the window had not finished after {LIMIT_S} s, see {folder / "run.log"}') from None
    if code:
        raise SystemExit(f'{mask}: the window ended with exit {code}, see {folder / "run.log"}')
    if mask not in ('own', 'same'):
        receipt = folder / 'movie/lesion-mask.json'
        if not receipt.is_file() or not json.loads(receipt.read_text())['labelEntriesChanged']:
            raise SystemExit(f'{mask}: no other lesion mask reached the window')


def fields(folder):
    rows = json.loads((folder / 'movie/live.json').read_text())['sandboxStills']
    return {row['name']: (Image.open(folder / 'movie' / row['field']).convert('RGB'), row['readout']) for row in rows}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('start', type=Path)
    p.add_argument('output', type=Path)
    p.add_argument('--plan', type=Path, required=True)
    p.add_argument('--edits', type=Path)
    p.add_argument('--masks', default='same,emptied,shifted')
    p.add_argument('--display', choices=('unassisted', 'assisted'), default='unassisted')
    args = p.parse_args()
    start, masks = args.start.resolve(), args.masks.split(',')
    for mask in ('own', *masks):
        run(start, args.output / mask, args.plan.resolve(), args.edits, mask, args.display)
    taken = {mask: fields(args.output / mask) for mask in ('own', *masks)}
    rows, unread = {}, {}
    for name, (image, _) in taken['own'].items():
        readouts = without_readouts(np.asarray(image).shape, [by[name][1] for by in taken.values()])
        ignore = readouts | restless([np.where(readouts[..., None], 0, np.asarray(taken[mask][name][0])) for mask in ('own', *masks) if mask in ('own', 'same')])
        unread[name] = round(float(ignore.mean()), 4)
        rows[name] = {mask: difference(image, taken[mask][name][0], ignore) for mask in masks if mask != 'same'}
    control = args.display == 'assisted'
    passed = {name: any(d['any'] for d in by.values()) if control else not any(d['any'] for d in by.values()) for name, by in rows.items()}
    if max(unread.values(), default=0) > .05:
        raise SystemExit(f'Repeats of the same run differ over too much of the field to say anything: {unread}')
    (args.output / 'result.json').write_text(json.dumps({'start': str(start), 'display': args.display, 'edits': args.edits and str(args.edits),
                                                         'passed': passed, 'shareNotCompared': unread, 'differences': rows}, indent=1))
    for name, by in rows.items():
        print('PASS' if passed[name] else 'FAIL', name, json.dumps(by))
    return 0 if all(passed.values()) else 1


if __name__ == '__main__':
    sys.exit(main())
