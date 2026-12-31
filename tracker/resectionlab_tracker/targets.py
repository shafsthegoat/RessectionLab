"""Shared metric definitions for the calibration targets and desk frame."""

import cv2 as cv
import numpy as np

BOARD_SIZE = (7, 5)
SQUARE_MM = 35
MARKER_MM = 26
DICTIONARY = cv.aruco.getPredefinedDictionary(cv.aruco.DICT_5X5_100)
BOARD = cv.aruco.CharucoBoard(BOARD_SIZE, SQUARE_MM, MARKER_MM, DICTIONARY)
WIDTH, HEIGHT = (n * SQUARE_MM for n in BOARD_SIZE)
# Desk origin is the near-left outer corner. Near is the edge labelled NEAR.
CORNERS = np.array([[0, 0, 0], [WIDTH, 0, 0], [WIDTH, HEIGHT, 0], [0, HEIGHT, 0]], float)
VOLUME = (CORNERS - [WIDTH / 2, HEIGHT / 2, 0]) * [200 / WIDTH, 150 / HEIGHT, 1] + [WIDTH / 2, HEIGHT / 2, 0]
LABELS = ("near left", "near right", "far right", "far left")
