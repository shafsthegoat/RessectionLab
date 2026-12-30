import pytest

from resectionlab_tracker.pinch import Pinch


def landmarks(gap):
    points = [[0, 0, 0] for _ in range(21)]
    points[9] = [0, 100, 0]
    points[4] = [0, 0, gap]
    return points


def test_pinch_dwell_and_hysteresis_use_acquisition_time_and_scaled_gap():
    pinch = Pinch()

    def observe(at, gap):
        return pinch.observe(at, landmarks(gap), scale=3, maximum=12)

    assert observe(0, 24) is None
    assert observe(79, 24) is None
    assert observe(80, 25) is None
    assert observe(100, 24) is None
    assert observe(180, 24) == 8
    assert observe(200, 6) == 2
    assert observe(220, 12) is None
    assert observe(240, 40) is None
    assert observe(260, 41) is None
    assert observe(340, 41) is None
    assert observe(409, 41) is None
    assert observe(410, 40) is None
    assert observe(430, 41) is None
    assert observe(510, 41) is None
    assert observe(580, 41) == 12
    assert not pinch.engaged
    assert observe(600, 42) is None


@pytest.mark.parametrize("missing", [None, [], [[0, 0, 0]] * 21, landmarks(float("nan"))])
def test_loss_discards_widening_and_requires_new_sustained_pinch(missing):
    pinch = Pinch()
    assert pinch.observe(0, landmarks(5), 2, 8) is None
    assert pinch.observe(80, landmarks(5), 2, 8) == 2.5
    assert pinch.observe(100, landmarks(50), 2, 8) is None
    assert pinch.observe(140, missing, 2, 8) is None
    assert pinch.observe(220, landmarks(50), 2, 8) is None
    assert pinch.observe(300, landmarks(50), 2, 8) is None
    assert pinch.observe(310, landmarks(5), 2, 8) is None
    assert pinch.observe(390, landmarks(5), 2, 8) == 2.5


def test_unobserved_intervals_cannot_complete_a_dwell():
    pinch = Pinch()
    assert pinch.observe(0, landmarks(0), 1, 8) is None
    assert pinch.observe(101, landmarks(0), 1, 8) is None
    assert pinch.observe(181, landmarks(0), 1, 8) == 0
    assert pinch.observe(200, landmarks(50), 1, 8) is None
    assert pinch.observe(300, landmarks(50), 1, 8) is None
    assert pinch.observe(401, landmarks(50), 1, 8) is None
