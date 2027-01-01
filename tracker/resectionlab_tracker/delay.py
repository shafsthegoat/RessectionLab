"""How long a picture on this screen takes to become a tracked position.

The page moves a printed-size pen marker between two still ones along a known timed path. The tracking
camera looks at the screen. This module finds the time shift that best lays the detections on the path.

The shift starts at the page's animation frame and ends at the camera's own time stamp of the picture. It
holds the page's drawing, the window server, the display and half the exposure. The camera's transport and
the detection come after the stamp and are listed beside it. The hand model, pen filter and the engine
are in neither. A camera in step with the display cannot average over its phase, which leaves the shift
uncertain by half a display frame, 8 ms at 60 Hz.
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import threading
import time

import cv2 as cv
import numpy as np

from .pens import DICTIONARY, Pens

MOVING, LEFT, RIGHT = 0, 10, 13
ROOT = Path(__file__).resolve().parents[2]
TRIALS = 3


def place(quads):
    """The moving marker's place between the still ones, 0 to 1, whatever the camera's position or shake."""
    moving, left, right = (quads[i].reshape(4, 2).mean(axis=0) for i in (MOVING, LEFT, RIGHT))
    line = right - left
    return float((moving - left) @ line / (line @ line))


def shift(path, seen):
    """Best delay in ms, with the residual in parts of the path. ``path`` is (ms, x) per drawn frame, held until the next."""
    path, seen = np.asarray(path, float), np.asarray(seen, float)
    period = np.median(np.diff(path[:, 0]))
    seen = seen[(seen[:, 0] > path[0, 0] + 500) & (seen[:, 0] < path[-1, 0])]
    if len(seen) < 100 or np.ptp(path[:, 1]) <= 0:
        raise ValueError('The camera did not see all three markers for long enough')

    def left_over(delay):
        # Averaged over the capture phase, a held picture lies half a frame behind the line through its updates.
        x = np.interp(seen[:, 0] - delay - period / 2, path[:, 0], path[:, 1])
        # Perspective bends the scale a little. It cannot imitate a delay, because the path runs both ways.
        fit = np.column_stack((np.ones_like(x), x, x * x))
        return float(np.sqrt(np.mean((seen[:, 1] - fit @ np.linalg.lstsq(fit, seen[:, 1], rcond=None)[0]) ** 2)))

    grid = np.arange(-50., 451., 2.)
    values = np.array([left_over(d) for d in grid])
    i = int(values.argmin())
    if i in (0, len(grid) - 1) or values[i] > .25 * np.std(seen[:, 1]):
        raise ValueError('No delay explains what the camera saw')
    fine = np.arange(grid[i] - 2, grid[i] + 2.01, .1)
    values = np.array([left_over(d) for d in fine])
    return float(fine[values.argmin()]), float(values.min())


def report(path, seen):
    trials = []
    for n in range(TRIALS):
        rows = [r for r in seen if r[2] == n]
        delay, error = shift([p[:2] for p in path if p[2] == n], [r[:2] for r in rows])
        trials.append(dict(delayMs=delay, residual=error, frames=len(rows),
                           stampToFoundMs=float(np.median([r[3] for r in rows]))))
    delays = [t['delayMs'] for t in trials]
    return dict(schema='resectionlab.screen-delay.v1', trials=trials, medianMs=float(np.median(delays)),
                spreadMs=max(delays) - min(delays), repeatable=max(delays) - min(delays) <= 8,
                includes='page frame, window server, display and half the exposure, to the camera time stamp',
                leavesOut='camera transport, hand model, pen filter, tracker output, engine and anatomy drawing')


def marker(number, pixels):
    """With the white border that a printed cube face has."""
    return cv.copyMakeBorder(cv.aruco.generateImageMarker(DICTIONARY, number, pixels), *(4 * [pixels // 5]),
                             cv.BORDER_CONSTANT, value=255)


def measure(camera, out, electron, hidden=False):
    out.mkdir(parents=True)
    for number in (MOVING, LEFT, RIGHT):
        cv.imwrite(str(out / f'{number}.png'), marker(number, 240))
    page = subprocess.Popen([electron, str(ROOT / 'desktop/electron/marker-delay.cjs'), str(out), *(['--hidden'] if hidden else [])],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    pens, rows, path, trial, last = Pens(), [], [], None, 0

    def listen():
        nonlocal trial
        for line in page.stdout:
            if line.startswith('{'):
                event = json.loads(line)
                trial = event.get('trial', trial)
                path.extend([*p, event['trial']] for p in event.get('path', ()))
    thread = threading.Thread(target=listen, daemon=True)
    thread.start()
    try:
        while page.poll() is None:
            frame = camera.latest()
            if frame is None:
                time.sleep(.001)
                continue
            at, bgr = frame
            quads = pens.markers(cv.cvtColor(bgr, cv.COLOR_BGR2GRAY), at)
            found = time.time_ns() / 1e6
            whole = all(i in quads for i in (MOVING, LEFT, RIGHT))
            if whole and trial is not None:
                rows.append([at, place(quads), trial, found - at])
            if found - last > 100:
                last = found
                try:
                    page.stdin.write(f'{int(whole)}\n')
                    page.stdin.flush()
                except OSError:
                    break
    finally:
        if page.poll() is None:
            page.terminate()
        page.wait()
        thread.join(5)
    (out / 'seen.json').write_text(json.dumps(dict(path=path, seen=rows)))
    result = report(path, rows)
    (out / 'delay.json').write_text(json.dumps(result, indent=2) + '\n')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('out', type=Path, help='a new private folder')
    parser.add_argument('--camera', required=True)
    args = parser.parse_args()
    from .capture import Camera
    try:
        with Camera(args.camera) as camera:
            result = measure(camera, args.out, str(ROOT / 'desktop/node_modules/.bin/electron'))
    except ValueError as exc:
        print(exc)
        return 1
    print(f"Screen to camera stamp {result['medianMs']:.1f} ms, trials {[round(t['delayMs'], 1) for t in result['trials']]}")
    return 0 if result['repeatable'] else 1


if __name__ == '__main__':
    sys.exit(main())
