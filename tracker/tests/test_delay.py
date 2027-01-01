"""The screen-to-camera delay, recovered from pictures whose delay is known."""
import re
from pathlib import Path

import cv2 as cv
import numpy as np
import pytest

from resectionlab_tracker import delay
from resectionlab_tracker.pens import Pens


def route(t):
    source = (Path(delay.ROOT) / 'desktop/electron/marker-delay.cjs').read_text().split('const legs = ')[1].split(';')[0]
    legs = [tuple(map(float, leg.split(','))) for leg in re.findall(r'\[([\d.]+,[\d.]+,[\d.]+)\]', source)]
    assert len(legs) == 8
    at, start = t % sum(a + b for a, b, _ in legs), 0.
    for rest, move, to in legs:
        if at < rest:
            return start
        at -= rest
        if at < move:
            return start + (to - start) * at / move
        at, start = at - move, to


def watched(lag, fps=60., exposure=8., noise=.0004, seed=1, seconds=20):
    """A 60 Hz screen that holds each picture, and a camera that averages over its exposure."""
    rng = np.random.default_rng(seed)
    drawn = np.array([(i * 1000 / 60, route(i / 60)) for i in range(60 * seconds)])

    def held(at):
        return drawn[np.clip(np.searchsorted(drawn[:, 0], at - lag, 'right') - 1, 0, None), 1]
    stamps = np.arange(40., 1000 * seconds, 1000 / fps) + rng.uniform(-.8, .8, int(np.ceil((1000 * seconds - 40) / (1000 / fps))))
    x = np.mean([held(stamps + d) for d in np.linspace(0, exposure, 9)], axis=0)
    return drawn, np.column_stack((stamps, .2 + .6 * x + .03 * x * x + rng.normal(0, noise, len(x))))


@pytest.mark.parametrize('lag', [25., 61., 140.])
@pytest.mark.parametrize('fps', [59.94, 29.97])
def test_a_known_delay_is_found_within_two_ms(lag, fps):
    drawn, seen = watched(lag, fps)
    # A stamp at the start of an 8 ms exposure lies 4 ms before the middle of what it saw.
    assert delay.shift(drawn, seen)[0] == pytest.approx(lag - 4., abs=2.)


def test_a_camera_that_saw_something_else_gives_no_number():
    drawn, seen = watched(40.)
    with pytest.raises(ValueError, match='long enough'):
        delay.shift(drawn, seen[:50])
    seen[:, 1] = np.random.default_rng(2).uniform(.2, .8, len(seen))
    with pytest.raises(ValueError, match='No delay'):
        delay.shift(drawn, seen)


def test_trials_that_disagree_are_not_called_repeatable():
    path, rows = [], []
    for n, lag in enumerate((40., 42., 70.)):
        drawn, seen = watched(lag, seed=n)
        path += [[*p, n] for p in drawn]
        rows += [[*s, n, 20.] for s in seen]
    result = delay.report(path, rows)
    assert not result['repeatable'] and result['medianMs'] == pytest.approx(38., abs=2)


def test_place_comes_from_the_detector_and_survives_a_tilted_camera():
    for x in (.3, .55):
        screen = np.full((900, 1440), 255, np.uint8)
        for number, centre in ((delay.LEFT, 120), (delay.RIGHT, 1320), (delay.MOVING, 120 + 1200 * x)):
            face = delay.marker(number, 110)
            left = round(centre) - face.shape[1] // 2
            screen[450 - face.shape[0] // 2:][:face.shape[0], left:left + face.shape[1]] = face
        corners = np.float32([[0, 0], [1440, 0], [1440, 900], [0, 900]])
        view = np.float32([[150, 60], [1800, 120], [1760, 1000], [190, 1040]])
        seen = cv.warpPerspective(screen, cv.getPerspectiveTransform(corners, view), (1920, 1080), borderValue=90)
        quads = Pens().markers(cv.GaussianBlur(seen, (0, 0), 1.), 0)
        assert delay.place(quads) == pytest.approx(x, abs=.03)     # the tilt itself moves it by .02, and the fit allows for that
