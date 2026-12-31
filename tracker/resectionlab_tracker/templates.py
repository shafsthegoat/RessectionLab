"""Write vector calibration targets on A4 or US Letter at 100% physical size."""

import argparse
from pathlib import Path

import cv2 as cv
import numpy as np

from . import pens, targets

PAPER_MM = {"a4": (210, 297), "letter": (215.9, 279.4)}


class Sheet:
    def __init__(self, width, height):
        self.items = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}mm" height="{height}mm" viewBox="0 0 {width} {height}">',
            f'<rect width="{width}" height="{height}" fill="white"/>',
        ]

    def text(self, x, y, label):
        self.items.append(f'<text x="{x}" y="{y}" font-family="sans-serif" font-size="3.5">{label}</text>')

    def line(self, x1, y1, x2, y2, fold=False):
        path = f'M{x1} {y1}L{x2} {y2}'
        if fold:
            # Explicit dashes survive SVG-to-PDF converters that ignore stroke-dasharray.
            dx, dy = (x2-x1)/20, (y2-y1)/20
            path = ''.join(f'M{x1+i*dx} {y1+i*dy}l{dx} {dy}' for i in range(0, 20, 2))
        self.items.append(f'<path d="{path}" stroke="#222" stroke-width=".2"/>')

    def square(self, x, y, side):
        self.items.append(f'<rect x="{x}" y="{y}" width="{side}" height="{side}"/>')

    def marker(self, dictionary, marker_id, x, y, size):
        n = dictionary.markerSize + 2
        grid = cv.aruco.generateImageMarker(dictionary, int(marker_id), n)
        path = ''.join(f'M{col} {row}h1v1h-1z' for row, col in zip(*np.where(grid == 0)))
        self.items.append(f'<path d="{path}" transform="translate({x} {y}) scale({size/n})"/>')

    def ruler(self, x, y):
        self.text(x-15, y+1, "50 mm")
        self.line(x, y, x+50, y)
        for end in (x, x+50):
            self.line(end, y-2, end, y+2)

    def write(self, path):
        svg = '\n'.join([*self.items, '</svg>']) + '\n'
        if path.suffix == '.pdf':
            import pymupdf
            with pymupdf.open(stream=svg.encode(), filetype='svg') as document:
                path.write_bytes(document.convert_to_pdf())
        else:
            path.write_text(svg, encoding='utf-8')


def board(paper='a4'):
    height, width = PAPER_MM[paper]
    page = Sheet(width, height)
    x, y = (width - targets.WIDTH) / 2, (height - targets.HEIGHT) / 2
    if paper == 'letter':
        page.text(x, 16, "FAR     US Letter landscape     Print at 100% (Actual size). Check one square is 35 mm.")
        page.ruler(width-x-50, 15.5)
    else:
        page.text(x, 11, "FAR     ChArUco 7 × 5     Print at 100% on A4. Measure one square (35 mm) before calibrating.")
    for row in range(targets.BOARD_SIZE[1]):
        for col in range(targets.BOARD_SIZE[0]):
            if (row + col) % 2 == 0:
                page.square(x + col * targets.SQUARE_MM, y + row * targets.SQUARE_MM, targets.SQUARE_MM)
    for marker_id, corners in zip(targets.BOARD.getIds(), targets.BOARD.getObjPoints()):
        mx, my, _ = corners[0]
        page.marker(targets.DICTIONARY, marker_id, x + mx, y + my, targets.MARKER_MM)
    for px, py, _ in targets.VOLUME:
        page.items.append(f'<path d="M{x+px-1.8} {y+targets.HEIGHT-py}h3.6m-1.8 -1.8v3.6" stroke="white" stroke-width=".4"/>')
    page.text(x, height-14, "NEAR     Place this edge closest to you. Keep the sheet flat. White crosses mark the 200 × 150 mm work area.")
    return page


def cubes(paper='a4'):
    width, height = PAPER_MM[paper]
    page = Sheet(width, height)
    side = pens.CUBE_MM
    if paper == 'letter':
        # Each net spans three faces across. A 10 mm gap leaves 12.95 mm margins.
        margin = (width - 6*side - 10) / 2
        page.text(margin, 21, "Pen cubes     US Letter portrait     Print at 100% (Actual size) on plain paper.")
        page.text(margin, 29, "Check each face is 30 mm wide and each black marker is 22 mm wide.")
        page.text(margin, 37, "Cut around the solid outline. Fold the dashed lines away from the printed side.")
        page.text(margin, 45, "Tuck the tabs inside. Tape the seams shut. Keep the black markers uncovered.")
        page.text(margin, 53, "Make a small hole at the dot. Insert the back of the pen and tape it in place.")
        page.ruler((width-50)/2, 231)
    else:
        page.text(13, 10, "Pen cubes     Print at 100% on A4. Check a 30 mm face and a 22 mm black square.")
        page.text(13, 16, "Cut solid lines. Fold dashed lines away from you. Glue tabs inside. Fit pen through blank face.")
    for pen, base in pens.PEN_IDS.items():
        if paper == 'letter':
            x, y = (margin if pen == "A" else width-margin-3*side), 74
            page.text(x+side, y-6, f"Pen {pen}   IDs {base}–{base+4}")
            page.text(x+1.5*side-1, y+3.5*side-7, pen)
        else:
            x, y = (60, 25 if pen == "A" else 158)
            page.text(15, y + 30, f"Pen {pen}")
            page.text(15, y + 37, f"IDs {base}–{base+4}")
        pad = (side - pens.MARKER_MM) / 2
        for j, ((col, row), _, _) in enumerate(pens.FACES):
            page.marker(pens.DICTIONARY, base + j, x + col*side + pad, y + row*side + pad, pens.MARKER_MM)
        # Seven tabs close the four side joints and the three open base edges.
        cells = {cell for cell, _, _ in pens.FACES} | {(1, 3)}
        for col, row in sorted(cells):
            cx, cy = x + (col+.5)*side, y + (row+.5)*side
            for dx, dy in [(1, 0), (0, 1), (-1, 0), (0, -1)]:
                joint = (col+dx, row+dy) in cells
                if joint and (dx < 0 or dy < 0):
                    continue
                tab = not joint and (row == 3 or (col != 1 and dy != 0))
                a, b = cx + (dx+dy)*side/2, cy + (dy-dx)*side/2
                c, d = cx + (dx-dy)*side/2, cy + (dy+dx)*side/2
                page.line(a, b, c, d, joint or tab)
                if tab:
                    u, v = a+5*dx-3*dy, b+5*dy+3*dx
                    w, z = c+5*dx+3*dy, d+5*dy-3*dx
                    page.line(a, b, u, v)
                    page.line(u, v, w, z)
                    page.line(w, z, c, d)
        page.items.append(f'<circle cx="{x+1.5*side}" cy="{y+3.5*side}" r=".5"/>')
    return page


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--paper", choices=PAPER_MM, default="a4")
    parser.add_argument("--pdf", action="store_true", help="Export vector PDFs instead of SVGs (requires PyMuPDF)")
    args = parser.parse_args()
    args.directory.mkdir(parents=True, exist_ok=True)
    names = ("board.svg", "pens.svg")
    if args.pdf:
        paper = args.paper.capitalize()
        names = (f"01-Desk-board-{paper}.pdf", f"02-Pen-cubes-{paper}.pdf")
    for sheet, name in zip((board(args.paper), cubes(args.paper)), names):
        try:
            sheet.write(args.directory / name)
        except ModuleNotFoundError as exc:
            if exc.name != "pymupdf":
                raise
            parser.error("--pdf needs PyMuPDF. Omit --pdf for vector SVGs.")


if __name__ == "__main__":
    main()
