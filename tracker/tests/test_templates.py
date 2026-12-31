import sys
import xml.etree.ElementTree as xml

import cv2 as cv
import numpy as np
import pytest

from resectionlab_tracker import pens, targets, templates


@pytest.mark.parametrize("flags, width, height", [
    ([], 210, 297),
    (["--paper", "letter"], 215.9, 279.4),
])
def test_svg_paper_and_physical_targets(tmp_path, monkeypatch, flags, width, height):
    monkeypatch.setattr(sys, "argv", ["templates", *flags, str(tmp_path)])
    templates.main()
    board = xml.parse(tmp_path / "board.svg").getroot()
    cubes = xml.parse(tmp_path / "pens.svg").getroot()
    for page, w, h in [(board, height, width), (cubes, width, height)]:
        assert page.get("width") == f"{w}mm"
        assert page.get("height") == f"{h}mm"
        assert page.get("viewBox") == f"0 0 {w} {h}"
        if flags:
            assert "50 mm" in "".join(page.itertext())
    assert len(board.findall("{*}rect[@width='35']")) == 18
    assert len(board.findall("{*}path[@stroke='white']")) == 4
    assert len(cubes.findall("{*}circle")) == 2
    assert sum(p.get("d").count("M") == 10 for p in cubes.findall("{*}path")
               if p.get("stroke")) == 24  # Five face joints and seven tabs per cube.


def test_letter_pdfs_preserve_scale_orientation_and_marker_ids(tmp_path, monkeypatch):
    pdf = pytest.importorskip("pymupdf", reason="Optional PDF export needs PyMuPDF")
    monkeypatch.setattr(sys, "argv", ["templates", "--paper", "letter", "--pdf", str(tmp_path)])
    templates.main()
    mm = 25.4 / 72
    dpi = 300
    for name, size in [("01-Desk-board-Letter.pdf", (792, 612)), ("02-Pen-cubes-Letter.pdf", (612, 792))]:
        with pdf.open(tmp_path / name) as doc:
            assert len(doc) == 1
            page = doc[0]
            assert (page.rect.width, page.rect.height) == size
            assert not page.get_images()
            paths = page.get_drawings()
            strokes = [p for p in paths if p["type"] in ("s", "fs")]
            assert any(abs(p["rect"].width * mm - 50) < .001 for p in strokes)
            pixmap = page.get_pixmap(dpi=dpi, colorspace=pdf.csGRAY)
            image = np.frombuffer(pixmap.samples, np.uint8).reshape(pixmap.height, pixmap.width)
            x, y, w, h = cv.boundingRect(cv.findNonZero(255-image))
            assert min(x, y, pixmap.width-x-w, pixmap.height-y-h) >= dpi/2

            if name.startswith("01"):
                _, ids, _, markers = cv.aruco.CharucoDetector(targets.BOARD).detectBoard(image)
                assert sorted(ids.ravel()) == list(range(24))
                assert sorted(markers.ravel()) == list(range(17))
                crosses = [np.mean(line[1:3], axis=0) * mm
                           for p in strokes if p["color"] == (1., 1., 1.) for line in p["items"]]
                expected = targets.VOLUME[:, :2] * [1, -1] + [17.2, 20.45 + targets.HEIGHT]
                np.testing.assert_allclose(crosses, np.repeat(expected, 2, axis=0), atol=.001)
                marker_size, marker_count = targets.MARKER_MM, len(markers)
            else:
                _, ids, _ = cv.aruco.ArucoDetector(pens.DICTIONARY).detectMarkers(image)
                assert sorted(ids.ravel()) == [0, 1, 2, 3, 4, 10, 11, 12, 13, 14]
                assert sum(len(p["items"]) == 10 for p in strokes) == 24
                marker_size, marker_count = pens.MARKER_MM, len(ids)
            assert sum(abs(p["rect"].width * mm - marker_size) < .001 and
                       abs(p["rect"].height * mm - marker_size) < .001 for p in paths) == marker_count
