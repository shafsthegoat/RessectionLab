"""Local JSONL sidecar for Electron. No GUI imports, sockets, or arbitrary code.

Electron's main process owns file dialogs and grants only chosen paths. Binary
descriptors are internal to that process; the renderer receives opaque asset
IDs. Every geometry operation names a cached immutable case version.
"""

from __future__ import annotations

if __name__ == '__main__':
    # -m must use the same request classes as the bridge helpers, workers and
    # packaged entry point. Do not create a second runtime under __main__.
    from resectionlab.desktop_bridge import main
    raise SystemExit(main())

from .data_policy import DataPolicyError, LEGACY_OPERATION_EXCLUSIONS, historical_only

import argparse
import builtins
from collections import OrderedDict
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field, replace
import hashlib
import hmac
import json
import logging
import math
import os
from pathlib import Path
import shutil
import sys
import tempfile
import threading
import time
from types import ModuleType, FunctionType, BuiltinFunctionType, MappingProxyType
import uuid
from typing import Any, Callable

import numpy as np

from .core import CaseData, freeze_json, thaw_json
from .geometry import AccessWindow, GENERIC_TOOLS
from .native_resection import NATIVE_GENERIC_TOOLS
from .imaging import create_synthetic_case, inspect_nifti, load_case, load_nifti_case, read_case_artifacts, save_case
from .planning import SearchConfig, generate_candidate_routes
from .rehearsal_bridge import OPERATIONS as REHEARSAL_OPERATIONS
from .rehearsal_timing import RehearsalTimingMonitor, RequestTiming, monotonic_ns

PROTOCOL_VERSION = 1
MAX_REQUEST_BYTES = 1024 * 1024
MAX_ARRAY_BYTES = 512 * 1024 * 1024
MAX_CASE_BYTES = 1024 * 1024 * 1024
# Full-head models exceed the former32-layer inventory. Keep the1GiB byte cap;
#80 remains below the renderer's128-layer and bundle's256-array limits.
MAX_COMPARTMENTS = 80
MAX_WORKSPACE_BYTES = 512 * 1024
MAX_PENDING = 8
# Absolute bound on a progress-renewed replay admission (matches surgical-timeout.cjs).
ADMISSION_CEILING_SECONDS = 24 * 3600
MAX_PRIOR_PROPOSALS = 16
MAX_AXIS_INSPECTION_VOXELS = 16_000_000
MAX_AXIS_INSPECTION_METADATA_BYTES = 256 * 1024
MAX_AXIS_INSPECTION_RESULT_BYTES = 2 * 1024 * 1024
OPERATIONS = frozenset({'anatomyInspectIntake','anatomyImportBatch','anatomyDiffusionBaseline','anatomyCtaArterialCoverage','anatomyPrepare','anatomySavePackage','anatomySaveView','anatomyComponents','anatomyAttachedVesselReview','anatomyVesselGapReview','anatomyGraph','anatomyCreate','anatomyReconstruct','anatomyPlan','anatomyRemoval','anatomySection','anatomyLocalAlignment','anatomyOpen','anatomyView','anatomyEdit','anatomySample','anatomyRegister','anatomyImport','anatomyExport',"ping", "surgicalLiveLoop", "liveInput", "surgicalLiveDebrief", "surgicalEpisode", "episodeInput", "executeDevelopmentEpisode", "executePersistentPassiveEpisode", "executePublicSurfaceContactEpisode", "publicContactFamilyAvailability", "executePublicContactFamilyEpisode", "inspectDevelopmentEpisodeComparison", "evaluateDevelopmentEpisodeVascular", "loadCase", "importNifti", "importDisplaySeries", "importDiagnosticLayer", "importStructuralEvidence", "importPriorProposals", "saveCase", "generateRoutes", "generateNativeRoutes", "inspectRefinement", "inspectAxisPlanning", "inspectObservedLandmarkUpdate", "cancel", "inspectEvidence", "operativeSourceSurfaces", "createSyntheticCase", "nativeTraining", "trainPatient", "listRuns", "replayTraining", "evaluateCandidate", "exportCandidate", "shutdown"})
from .surgical_bridge import OPERATIONS as SURGICAL_OPERATIONS
OPERATIONS = OPERATIONS | REHEARSAL_OPERATIONS | SURGICAL_OPERATIONS | {'sandboxWorkingSite'}
MAX_RUN_JSON_BYTES = 32 * 1024 * 1024
TRANSFER_SUPERVISOR_SHA256 = "5491f528bada7a0ca569f0254c0659144b40bce95b4a6daa9552ae17c0bf43bd"
RESEARCH_TOOLS = GENERIC_TOOLS + NATIVE_GENERIC_TOOLS
RUN_INTEGRITY_FILES = {"checkpointSha256": "checkpoint.pt", "contractSha256": "contract.json",
                       "nativeRequestSha256": "native-request.json", "reportSha256": "native-refinement.json",
                       "functionalFreezeSha256": "native-functional-freeze.json",
                       "functionalReportSha256": "native-functional-events.json"}


class BridgeError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _string(value: Any, name: str, *, maximum: int = 4096) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > maximum or "\x00" in value:
        raise BridgeError("INVALID_ARGUMENT", f"{name} must be a nonempty bounded string")
    return value


def _keys(args: dict, allowed: set[str]) -> None:
    extra = set(args) - allowed
    if extra:
        raise BridgeError("INVALID_ARGUMENT", "Unsupported argument(s): " + ", ".join(sorted(extra)))


SANDBOX_SITE_REACH_MM = 12.
SANDBOX_SITE_RADII_MM = (0., 2., 4., 6., 8., 10., SANDBOX_SITE_REACH_MM)
SANDBOX_SITE_STANDOFF_MM = 4.
# Native episodes also look for sites above the point along the corridor's axis (the point may lie on a cavity floor): heights of the anchors, mm.
SANDBOX_SITE_NATIVE_LIFTS_MM = (0., 4., 8., 12., 16.)
# With another instrument standing in the opening, the approach leans away from its tip by this much (the engine tests' hold axis, `holdAxis`):
# measured on the prepared start with the CUSA at its stand-off, parallel shafts 6 and 10 mm apart were refused TOOL_COLLISION, 10-25 degrees away admitted.
SANDBOX_SITE_TILT_AWAY_DEG = 15.
SANDBOX_SURFACE_SOURCE = ('the pointed place on the surface the native world holds there (physics_clearance.choose_surface: material grid samples and '
                          'tools in the field now; no registered site is offered)')
SANDBOX_SITE_SOURCE = ('registered pia within the dural opening (surgical_patch_centre.registered_sites on the open session\'s scene; '
                       'rest positions, brain shift not applied: the tip stops at contact)')


def _sandbox_point(value: Any, name: str) -> np.ndarray:
    if not isinstance(value, (list, tuple)) or len(value) != 3 or not all(
            isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in value):
        raise BridgeError("INVALID_ARGUMENT", f"{name} must be three finite numbers")
    return np.asarray(value, float)


def _approach_axis(site: np.ndarray, outward: np.ndarray, avoid: np.ndarray | None) -> np.ndarray:
    """The outward axis, leaning ``SANDBOX_SITE_TILT_AWAY_DEG`` away from ``avoid`` when another instrument is in the opening."""
    if avoid is None:
        return outward
    away = site - avoid
    away = away - (away @ outward) * outward
    if np.linalg.norm(away) < 1e-6:
        return outward
    axis = outward + np.tan(np.radians(SANDBOX_SITE_TILT_AWAY_DEG)) * away / np.linalg.norm(away)
    return axis / np.linalg.norm(axis)


def choose_working_site(candidates: list, point: np.ndarray, avoid: np.ndarray | None, separation: float) -> dict | None:
    """The registered site nearest ``point`` that is at least ``separation`` from ``avoid``, a site with no vessel
    estimate on its axis before one with. ``candidates``: dicts with ``site`` (RAS mm) and ``veins`` (voxel count)."""
    usable = [c for c in candidates if avoid is None or np.linalg.norm(c['site'] - avoid) >= separation]
    if not usable:
        return None
    return min(usable, key=lambda c: (c['veins'] > 0, float(np.linalg.norm(c['site'] - point))))


def _scalar_working_sites(scene, point, outward, e1, e2, vessel_xyz, lifts, native):
    from . import physics_clearance, surgical_patch_centre as centre

    found, seen = [], set()
    for lift in lifts:
        for radius in SANDBOX_SITE_RADII_MM:
            for degrees in ((0,) if radius == 0. else range(0, 360, 30)):
                physics_clearance.check_bring()
                direction = np.cos(np.radians(degrees)) * e1 + np.sin(np.radians(degrees)) * e2
                anchor = point + lift * outward + radius * direction
                hit = next(centre.registered_sites(scene, {"corticalContactRasMm": anchor.tolist()}), None)
                if hit is None:
                    continue
                site = np.asarray(hit[0], float)
                key = tuple(np.round(site, 1))
                offset = site - point
                reach = np.linalg.norm(offset - (offset @ outward) * outward) if native else np.linalg.norm(offset)
                if key in seen or reach > SANDBOX_SITE_REACH_MM:
                    continue
                seen.add(key)
                rel = vessel_xyz - site
                height = rel @ outward
                lateral = np.linalg.norm(rel - np.outer(height, outward), axis=1)
                found.append({"site": site, "normal": np.asarray(hit[1], float),
                              "veins": int(np.sum((lateral < 4.5) & (height > -1.) & (height < 40.)))})
    return found


def _surface_working_site(native_clearance: Any, point: np.ndarray, outward: Any, args: dict, otherwise: dict) -> dict:
    """The pointed place as the working point (``physics_clearance.choose_surface``, asked of the native episode), or ``otherwise`` (the refusal the
    registered sites gave) when the query is unavailable. A surface answer is the ``site`` shape of the registered one."""
    roll = args.get("rollQuaternion")
    if roll is not None and (not isinstance(roll, (list, tuple)) or len(roll) != 4
                             or not all(isinstance(v, (int, float)) and math.isfinite(v) for v in roll)):
        raise BridgeError("INVALID_ARGUMENT", "rollQuaternion must be four finite numbers")
    axis = np.asarray(outward, float) if outward is not None else None
    answer = native_clearance([], point, axis, args["slot"], roll, surface=True, press=not bool(args.get("noPress")))
    if answer is None:
        return otherwise
    if answer["status"] == "refused":
        # Both refused: the pointed place's reason, and the registered sites' when they were asked and had one.
        if otherwise.get("code") == "NO_CLEAR_APPROACH":
            return {**answer, "reason": f"{answer['reason']}; also, {otherwise['reason']}"}
        return answer
    approach = -np.asarray(answer["axis"], float)
    site = np.asarray(answer["site"], float)
    # A way that meets soft tissue ends where the tool first touches it: its stand-off is that much farther back (``touchBackMm``), so the hand stops at the touch, never at its cap.
    # A bone rim can instead require a slightly longer, independently swept stand-off along the bore.
    stand = SANDBOX_SITE_STANDOFF_MM + float(answer.get("touchBackMm") or 0.) + float(answer.get("boreBackMm") or 0.)
    return {"status": "site", "siteRasMm": site.tolist(), "outwardRasUnit": (axis if axis is not None else np.asarray(answer["normal"], float)).tolist(),
            "approachRasUnit": approach.tolist(), "normalRasUnit": answer["normal"],
            "standoffRasMm": (site + approach * stand).tolist(), "standoffMm": stand, "touchBackMm": float(answer.get("touchBackMm") or 0.),
            "distanceFromPointMm": float(np.linalg.norm(site - point)), "veinEstimateVoxels": 0,
            "source": SANDBOX_SURFACE_SOURCE, "surface": answer["surface"], "rule": answer["rule"], "snappedMm": answer.get("snappedMm", 0.), "wasInside": bool(answer.get("wasInside")), "yielding": list(answer.get("yields") or []),
            "clearance": answer["clearance"], "routeViaExterior": bool(answer.get("viaExterior")),
            **({"bore": answer["bore"]} if "bore" in answer else {})}


def sandbox_working_site(session: Any, args: dict, native_clearance: Any = None) -> dict:
    """The Sandbox's one question to the engine: where can a tool work on the exposed cortex?

    Read-only. It reads the open practice session's scene (labels, regions and the declared registered pia: immutable
    for the life of a session) and one string of the dura body's state; it never touches the engine's writer, the
    numerical worker or the episode mailbox, so a running episode is neither stopped nor slowed beyond this thread's
    own work. The answer is the registered pial site (``surgical_patch_centre.registered_sites``) nearest ``pointRasMm``
    within ``SANDBOX_SITE_REACH_MM`` and at least ``minSeparationMm`` from ``avoidRasMm``, with the corridor's own
    outward axis, the approach axis (the outward axis, leaning ``SANDBOX_SITE_TILT_AWAY_DEG`` away from ``avoidRasMm``
    when given) and the stand-off point on the approach axis. A refusal is named, never a guess: the caller keeps its own rule.

    On a native episode (``native_clearance``: ``NativeEpisodeRunner.working_site``) the choice among the registered sites is the
    world's own: the nearest site from which the asking hand's tool has a clear approach given every other tool in the field now
    (``physics_clearance``), the corridor's own axis first; there is no fixed separation from the other tool's tip, and when no
    site near the point has a clear approach the refusal ``NO_CLEAR_APPROACH`` says what is in the way.
    With ``stroke`` the native query starts at the hand in the restored world and returns the clear inward
    feed and first actionable depth, or ``NO_CLEAR_STROKE``. Neither query posts a world goal.

    Where no registered site is offered (no registered pia, the dura not open, no site within reach, or no clear way to any), a native query
    with a ``slot`` takes the pointed place itself as the working point whatever surface the world holds there (``physics_clearance.choose_surface``):
    the answer is a ``site`` that names its ``surface`` (region or instrument), its normal and the ``rule`` of its approach axis, or ``NO_CLEAR_APPROACH``
    saying which obstacle is in the way. Registered sites within reach are always preferred, so their answers are unchanged.
    """
    from . import reference_paths, surgical_pial_boundary as pial
    from .surgical_exposure_geometry import PROPERTY as EXPOSURE
    _keys(args, {"caseHash", "pointRasMm", "avoidRasMm", "minSeparationMm", "slot", "rollQuaternion", "stroke", "touching", "noPress"})
    identity = _string(args.get("caseHash"), "caseHash", maximum=128)
    point = _sandbox_point(args.get("pointRasMm"), "pointRasMm")
    avoid = _sandbox_point(args["avoidRasMm"], "avoidRasMm") if args.get("avoidRasMm") is not None else None
    separation = float(args.get("minSeparationMm", 6. if avoid is not None else 0.))
    if not math.isfinite(separation) or not 0. <= separation <= 100.:
        raise BridgeError("INVALID_ARGUMENT", "minSeparationMm must be between 0 and 100")

    def refused(code: str, reason: str) -> dict:
        return {"status": "refused", "code": code, "reason": reason}

    cached = getattr(session, "surgical_sessions", {}).get(identity)
    if cached is None:
        return refused("NO_OPEN_SESSION", "no practice session is open for this case")
    engine = cached[1]
    scene = engine.scene
    exposure = scene.properties.get(EXPOSURE) or {}
    dura = (exposure.get("bodies") or {}).get("dura") or {}
    outward = dura.get("outward")
    if args.get("touching"):
        # What the hand's tool touches now (the card of a hand stopped at contact names it): native episodes only.
        asked = args["touching"]
        if asked is not True:
            axis = asked.get("freedomAxis") if isinstance(asked, dict) and set(asked) == {"freedomAxis"} else None
            if not (isinstance(axis, (list, tuple)) and len(axis) == 3 and math.hypot(*(v if isinstance(v, (int, float)) and not isinstance(v, bool)
                                                                                         else math.nan for v in axis)) > 1e-6):
                raise BridgeError("INVALID_ARGUMENT", "touching is true or {freedomAxis: three finite numbers, not all zero}")
        if native_clearance is None or args.get("slot") not in ("left", "right"):
            return refused("NO_NATIVE_HAND", "the native hand is unavailable")
        return native_clearance([], point, None, args["slot"], None, touching=args["touching"]) or refused("NO_NATIVE_HAND", "the native hand is unavailable")
    surfaced = native_clearance is not None and args.get("slot") in ("left", "right")
    if pial.PROPERTY not in scene.properties or not dura.get("cells") or outward is None:
        refusal = refused("NO_REGISTERED_PIA", "this start declares no registered pia under a dural opening")
        return _surface_working_site(native_clearance, point, outward, args, refusal) if surfaced else refusal
    status = ((engine.state.get(EXPOSURE) or {}).get("bodies") or {}).get("dura", {}).get("status")
    if status in ("attached", "incised", "closed", "seated"):
        refusal = refused("CORTEX_NOT_EXPOSED", f"the dura is {status}: the cortex is not exposed")
        return _surface_working_site(native_clearance, point, outward, args, refusal) if surfaced else refusal
    outward = np.asarray(outward, float)
    outward /= np.linalg.norm(outward)
    axes = np.asarray(scene.affine, float)[:3, :3]
    e1 = np.cross(outward, [0., 0., 1.])
    e1 = e1 / np.linalg.norm(e1) if np.linalg.norm(e1) > 1e-6 else axes[:, 0] / np.linalg.norm(axes[:, 0])
    e2 = np.cross(outward, e1)
    vessel_xyz = getattr(scene, "_sandbox_vessel_xyz", None)
    if vessel_xyz is None:
        vessel = [r["id"] for r in scene.regions if r.get("material") == "vessel"]
        vessel_xyz = scene.points(np.flatnonzero(np.isin(scene.labels.ravel(), vessel))) if vessel else np.zeros((0, 3))
        scene._sandbox_vessel_xyz = vessel_xyz
    # A point on a cavity floor can lie well below its registered site. Native queries lift the
    # anchors along the corridor and measure reach across it. Only the static search is indexed.
    native = native_clearance is not None
    lifts = SANDBOX_SITE_NATIVE_LIFTS_MM if native else (0.,)
    found = None
    if native and not reference_paths.use_reference('sandbox-working-sites'):
        from .physics_sites import indexed_sites
        found = indexed_sites(scene, point, outward, e1, e2, vessel_xyz, dura["cells"], lifts, SANDBOX_SITE_RADII_MM)
    if found is None:
        found = _scalar_working_sites(scene, point, outward, e1, e2, vessel_xyz, lifts, native)
    if native_clearance is not None and found and args.get("slot") in ("left", "right"):
        roll = args.get("rollQuaternion")
        if roll is not None and (not isinstance(roll, (list, tuple)) or len(roll) != 4
                                 or not all(isinstance(v, (int, float)) and math.isfinite(v) for v in roll)):
            raise BridgeError("INVALID_ARGUMENT", "rollQuaternion must be four finite numbers")
        answer = native_clearance(found, point, outward, args["slot"], roll)
        if answer is not None:
            if answer["status"] == "refused":
                # No clear way to any registered site: the pointed place itself may have one (or says what is in the way).
                return _surface_working_site(native_clearance, point, outward, args, answer)
            site = np.asarray(answer["site"], float)
            approach = -np.asarray(answer["axis"], float)
            return {"status": "site", "siteRasMm": site.tolist(), "outwardRasUnit": outward.tolist(),
                    "approachRasUnit": approach.tolist(), "normalRasUnit": answer["normal"],
                    "standoffRasMm": (site + approach * SANDBOX_SITE_STANDOFF_MM).tolist(), "standoffMm": SANDBOX_SITE_STANDOFF_MM,
                    "distanceFromPointMm": float(np.linalg.norm(site - point)), "veinEstimateVoxels": answer["veins"],
                    "source": SANDBOX_SITE_SOURCE, "clearance": answer["clearance"], "routeViaExterior": bool(answer.get("viaExterior"))}
    chosen = choose_working_site(found, point, avoid, separation)
    if chosen is None and surfaced:
        return _surface_working_site(native_clearance, point, outward, args,
                                     refused("NO_SITE_NEAR", f"no registered pia within {SANDBOX_SITE_REACH_MM:g} mm of the point"))
    if chosen is None:
        return refused("NO_SITE_NEAR", f"no registered pia within {SANDBOX_SITE_REACH_MM:g} mm of the point"
                       + (f" that is {separation:g} mm from the other instrument" if avoid is not None else ""))
    site = chosen["site"]
    approach = _approach_axis(site, outward, avoid)
    return {"status": "site", "siteRasMm": site.tolist(), "outwardRasUnit": outward.tolist(), "approachRasUnit": approach.tolist(),
            "normalRasUnit": chosen["normal"].tolist(),
            "standoffRasMm": (site + approach * SANDBOX_SITE_STANDOFF_MM).tolist(), "standoffMm": SANDBOX_SITE_STANDOFF_MM,
            "distanceFromPointMm": float(np.linalg.norm(site - point)), "veinEstimateVoxels": chosen["veins"],
            "source": SANDBOX_SITE_SOURCE}


_BUDGET_JSON_MODULE = json
_BUDGET_ENCODER_MODULE = json.encoder
_BUDGET_ENCODER = json.JSONEncoder
_BUDGET_ENCODER_FUNCTIONS = tuple((owner, name, getattr(owner, name, None),
    getattr(getattr(owner, name, None), '__code__', None),
    getattr(getattr(owner, name, None), '__defaults__', None),
    getattr(getattr(owner, name, None), '__kwdefaults__', None))
    for owner, names in ((_BUDGET_ENCODER, ('__init__', 'default', 'iterencode')),
                         (_BUDGET_ENCODER_MODULE, ('_make_iterencode',))) for name in names)
_BUDGET_ASCII_ENCODER = json.encoder.encode_basestring_ascii
_BUDGET_BUILTINS = tuple((name, getattr(builtins, name)) for name in
    ('bool', 'dict', 'float', 'int', 'isinstance', 'list', 'str', 'tuple', 'id', 'len',
     'iter', 'next', 'max', 'set', 'type', 'ValueError', 'RuntimeError', 'OverflowError'))
_BUDGET_TYPE_ANCHORS = (('bool', True.__class__), ('dict', {}.__class__),
    ('float', (0.).__class__), ('int', (0).__class__), ('list', [].__class__),
    ('str', ''.__class__), ('tuple', ().__class__), ('type', True.__class__.__class__))
_BUDGET_INIT_DEFAULTS = {'skipkeys': False, 'ensure_ascii': True,
    'check_circular': True, 'allow_nan': True, 'sort_keys': False,
    'indent': None, 'separators': None, 'default': None}


def _stock_budget_encoder() -> bool:
    """The shortcut proves stock ASCII JSON only; custom encoders still run."""
    try:
        encoder = _BUDGET_ENCODER
        if (json is not _BUDGET_JSON_MODULE or type(json) is not ModuleType
                or json.encoder is not _BUDGET_ENCODER_MODULE
                or type(json.encoder) is not ModuleType
                or json.JSONEncoder is not encoder or json.encoder.JSONEncoder is not encoder
                or type(encoder) is not type or encoder.__bases__ != (object,)
                or encoder.__module__ != 'json.encoder' or encoder.__name__ != 'JSONEncoder'
                or encoder.__new__ is not object.__new__
                or encoder.__getattribute__ is not object.__getattribute__
                or encoder.__setattr__ is not object.__setattr__):
            return False
        # Leave the original recursive encoder responsible for errors in a
        # constrained caller stack. This shortcut is for ordinary bridge calls.
        if sys.getrecursionlimit() < 512:
            return False
        frame = sys._getframe()
        for _ in range(64):
            if frame is None:
                break
            frame = frame.f_back
        if frame is not None:
            return False
        del frame
        filename = json.encoder.__file__
        for owner, name, function, code, defaults, kwdefaults in _BUDGET_ENCODER_FUNCTIONS:
            if (type(function) is not FunctionType or code is None
                    or code.co_filename != filename or function.__module__ != 'json.encoder'
                    or getattr(owner, name) is not function or function.__code__ is not code
                    or function.__defaults__ is not defaults or function.__kwdefaults__ is not kwdefaults):
                return False
        defaults = encoder.__init__.__kwdefaults__
        if (type(defaults) is not dict or len(defaults) != len(_BUDGET_INIT_DEFAULTS)
                or any(type(key) is not str for key in defaults)
                or any(key not in defaults or defaults[key] is not value
                       for key, value in _BUDGET_INIT_DEFAULTS.items())):
            return False
        if (encoder.__init__.__defaults__ is not None
                or encoder.default.__defaults__ is not None or encoder.default.__kwdefaults__ is not None
                or type(encoder.iterencode.__defaults__) is not tuple
                or len(encoder.iterencode.__defaults__) != 1
                or encoder.iterencode.__defaults__[0] is not False or encoder.iterencode.__kwdefaults__ is not None
                or json.encoder._make_iterencode.__kwdefaults__ is not None):
            return False
        expected_make = (ValueError, dict, float, id, int, isinstance, list, str, tuple, int.__repr__)
        make_defaults = json.encoder._make_iterencode.__defaults__
        if (type(make_defaults) is not tuple or len(make_defaults) != len(expected_make)
                or any(actual is not expected for actual, expected in zip(make_defaults, expected_make))
                or any(getattr(builtins, name) is not expected for name, expected in _BUDGET_TYPE_ANCHORS)):
            return False
        # Only the ordinary CPython scalar hook is qualified here. Other
        # runtimes and pre-import custom hooks retain the streaming path.
        import _json
        if (type(_BUDGET_ASCII_ENCODER) is not BuiltinFunctionType
                or _BUDGET_ASCII_ENCODER.__module__ != '_json'
                or _BUDGET_ASCII_ENCODER.__name__ != 'encode_basestring_ascii'
                or _json.encode_basestring_ascii is not _BUDGET_ASCII_ENCODER
                or json.encoder.encode_basestring_ascii is not _BUDGET_ASCII_ENCODER
                or type(json.encoder.INFINITY) is not float or json.encoder.INFINITY != 1e309):
            return False
        return all(getattr(json.encoder, name, original) is original
                   and getattr(builtins, name) is original for name, original in _BUDGET_BUILTINS)
    except (AttributeError, ImportError, TypeError):
        return False


def _require_json_budget(value: Any, limit: int, code: str, message: str, *, _builtin_fast=False) -> None:
    """Bound a new inspection payload without assembling a second full JSON string."""
    if _builtin_fast and _stock_budget_encoder():
        from .json_budget import builtin_json_fits
        if builtin_json_fits(value, limit):
            return
    size = 0
    for chunk in json.JSONEncoder(separators=(",", ":"), allow_nan=False).iterencode(value):
        size += len(chunk.encode("utf-8"))
        if size > limit:
            raise BridgeError(code, message)


def _require_development_vascular_result(result: dict, episode: dict) -> None:
    """Allow only scalar contact summaries plus the already public history."""
    def need(ok):
        if not ok:
            raise BridgeError("VASCULAR_RESULT_MISMATCH", "Encounter result differs from the selected episode or scalar contract")
    keys = {"schema", "status", "evaluationId", "episodeId", "caseHash", "sourceHash", "decisionModelHash",
            "strategySeal", "physicalHistoryHash", "physicalHistoryCanonicalJson", "actionIds", "referenceBindingHash",
            "perAction", "shaft", "tip", "wholeTool", "removedOverlap", "clinicalInjuryProbability", "scope", "patientAdmission"}
    need(isinstance(result, dict) and set(result) == keys)
    need(result["schema"] == "generated-shared-vascular-encounter-v1"
         and result["status"] == "evaluated_generated_vascular_reference"
         and result["scope"] == "generated_geometry_annotation_contact_only"
         and result["patientAdmission"] is False and result["clinicalInjuryProbability"] is None
         and result["removedOverlap"] == {"status": "not_evaluated_by_contact_kernel", "outcomes": None})
    for key in ("caseHash", "episodeId", "sourceHash", "decisionModelHash"):
        need(result[key] == episode[key])
    need(result["strategySeal"] == episode["planning"]["strategySeal"])
    history = episode["history"]
    history_canonical = json.dumps(history, sort_keys=True, separators=(",", ":"), allow_nan=False)
    need(result["physicalHistoryCanonicalJson"] == history_canonical
         and result["physicalHistoryHash"] == "sha256:" + hashlib.sha256(history_canonical.encode()).hexdigest()
         and result["actionIds"] == [row["action_id"] for row in history])
    for key in ("evaluationId", "referenceBindingHash"):
        value = result[key]
        need(isinstance(value, str) and len(value) == 71 and value.startswith("sha256:")
             and all(char in "0123456789abcdef" for char in value[7:]))
    count_keys = {"touched_reference_cells", "positive_reference_cells", "unknown_reference_cells", "outside_reference_fov",
                  "annotated_positive_encounter", "annotation_coverage_complete_for_sweep", "positive_cell_volume_upper_bound_mm3",
                  "unknown_in_grid_cell_volume_mm3", "biological_vessel_free", "clinical_injury_probability"}
    def contact(value):
        need(isinstance(value, dict) and set(value) == count_keys)
        for key in ("touched_reference_cells", "positive_reference_cells", "unknown_reference_cells"):
            need(type(value[key]) is int and value[key] >= 0)
        need(value["positive_reference_cells"] + value["unknown_reference_cells"] <= value["touched_reference_cells"])
        for key in ("outside_reference_fov", "annotation_coverage_complete_for_sweep"):
            need(type(value[key]) is bool)
        expected_encounter = (True if value["positive_reference_cells"] else None
                              if value["unknown_reference_cells"] or value["outside_reference_fov"] else False)
        need(value["annotated_positive_encounter"] is expected_encounter
             and value["annotation_coverage_complete_for_sweep"] is
                 (not value["unknown_reference_cells"] and not value["outside_reference_fov"]))
        for key in ("positive_cell_volume_upper_bound_mm3", "unknown_in_grid_cell_volume_mm3"):
            need(type(value[key]) in (int, float) and math.isfinite(value[key]) and value[key] >= 0)
        need(value["biological_vessel_free"] is None and value["clinical_injury_probability"] is None)
    for part in ("shaft", "tip", "wholeTool"):
        contact(result[part])
    need(isinstance(result["perAction"], list) and len(result["perAction"]) == len(history))
    for index, (row, action) in enumerate(zip(result["perAction"], history)):
        need(isinstance(row, dict) and set(row) == {"actionIndex", "actionId", "interactionMode", "sweepCount", "shaft", "tip", "wholeTool"})
        need(type(row["actionIndex"]) is int and row["actionIndex"] == index
             and row["actionId"] == action["action_id"] and row["interactionMode"] == action["interaction_mode"]
             and type(row["sweepCount"]) is int and row["sweepCount"] >= 0)
        if action["action_id"] == "STOP":
            need(row["sweepCount"] == 0 and all(row[part] is None for part in ("shaft", "tip", "wholeTool")))
        else:
            need(row["sweepCount"] == 1)
            for part in ("shaft", "tip", "wholeTool"):
                contact(row[part])


def _require_axis_output_binding(binding: dict, *, case: CaseData, access: AccessWindow,
                                 preset: dict, expected_binding: str | None) -> None:
    """Join a returned report to server inputs, not merely to its own hashes."""
    from .critical_evidence import resolve_critical_evidence
    expected_critical = resolve_critical_evidence(case).planning_binding
    if binding.get("critical_evidence") != expected_critical:
        raise BridgeError("AXIS_SOURCE_BINDING_MISMATCH", "Returned critical evidence differs from this case")
    requested = {"center_mm": access.center_mm.tolist(), "normal_inward": access.normal_inward.tolist(),
                 "radius_mm": access.radius_mm, "window_id": access.window_id}
    canonical_affine = (np.diag([-1., -1., 1., 1.]) @ case.affine
                        if case.frame == "LPS+" else case.affine)
    if (binding.get("case_id") != case.case_id or binding.get("source_frame") != case.frame
            or binding.get("geometry_frame") != "RAS+" or binding.get("source_shape") != list(case.mri.shape)
            or binding.get("native_affine_ras_mm") != canonical_affine.tolist()
            or binding.get("requested_access_ras") != requested
            or any(binding.get(key) != value for key, value in preset.items())):
        raise BridgeError("AXIS_SOURCE_BINDING_MISMATCH", "Returned inspection does not match the source, window or declared preset")
    native_access = binding.get("access")
    if (not isinstance(native_access, dict) or set(native_access) != set(requested)
            or any(native_access[key] != requested[key] for key in ("center_mm", "radius_mm", "window_id"))):
        raise BridgeError("AXIS_SOURCE_BINDING_MISMATCH", "Returned native access differs from the requested window")
    try:
        normal = np.asarray(native_access["normal_inward"], dtype=float)
    except (TypeError, ValueError) as error:
        raise BridgeError("AXIS_SOURCE_BINDING_MISMATCH", "Returned native access has an invalid direction") from error
    if normal.shape != (3,) or not np.isfinite(normal).all():
        raise BridgeError("AXIS_SOURCE_BINDING_MISMATCH", "Returned native access has an invalid direction")
    difference = float(np.max(np.abs(normal - access.normal_inward)))
    tolerance = float(4 * np.finfo(np.float64).eps) if case.frame == "LPS+" else 0.
    expected_conversion = {
        "source_frame": case.frame, "normal_absolute_tolerance": tolerance,
        "normal_maximum_absolute_difference": difference,
        "policy": "LPS unit-direction renormalization roundoff only; center/radius/id exact",
    }
    if difference > tolerance or binding.get("access_conversion") != expected_conversion:
        raise BridgeError("AXIS_SOURCE_BINDING_MISMATCH", "Returned native direction exceeds the declared normalization contract")
    if expected_binding is not None and binding.get("binding_hash") != expected_binding:
        raise BridgeError("AXIS_BINDING_CHANGED", "Returned inspection differs from the requested prior binding")


def _path(value: Any, *, kind: str, output: bool = False) -> Path:
    path = Path(_string(value, "path")).expanduser()
    if not path.is_absolute():
        raise BridgeError("INVALID_PATH", "File-dialog paths must be absolute")
    if path.is_symlink():
        raise BridgeError("INVALID_PATH", "Select the original file rather than a symbolic link")
    path = path.resolve()
    endings = {"case": (".ressectionlab", ".rslab"), "json": (".json",), "NIfTI": (".nii", ".nii.gz")}[kind]
    if not any(path.name.lower().endswith(suffix) for suffix in endings):
        raise BridgeError("UNSUPPORTED_FILE_TYPE", f"Expected a {kind} file")
    if not output and (not path.is_file() or path.stat().st_size > MAX_CASE_BYTES):
        raise BridgeError("INVALID_PATH", "Selected file is missing, nonregular, or too large")
    if output and (not path.parent.is_dir() or (path.exists() and not path.is_file())):
        raise BridgeError("INVALID_PATH", "Save location must have an existing directory")
    return path


def _directory(value: Any) -> Path:
    path = Path(_string(value, "directory")).expanduser()
    if not path.is_absolute() or path.is_symlink() or not path.is_dir():
        raise BridgeError("INVALID_PATH", "Select an existing original directory with the native file dialog")
    return path.resolve()


def _practice_save_identity(destination: Path, episodes: Mapping):
    """An existing practice save may be replaced only by its own episode."""
    try:
        status = destination.stat()
    except FileNotFoundError:
        return None
    try:
        saved = read_case_artifacts(destination).get("surgical_toolbox", {})
        same_episode = saved.get("practiceEpisodes") == thaw_json(episodes)
    except (OSError, ValueError, AttributeError):
        same_episode = False
    if not same_episode:
        raise BridgeError("PRACTICE_SAVE_AS", "Choose a new filename for this practice episode. The selected file belongs to another workspace.")
    return status


class BinaryTransfers:
    """Only generated numeric snapshots live here; source paths are never exposed."""

    def __init__(self, parent: Path):
        parent = Path(parent)
        if parent.is_symlink():
            raise BridgeError("INVALID_TRANSFER_DIR", "Transfer directory cannot be a symbolic link")
        parent.mkdir(parents=True, exist_ok=True)
        self.root = Path(tempfile.mkdtemp(prefix="bridge-", dir=parent.resolve()))
        self._entries: dict[tuple, dict] = {}

    def array(self, value: np.ndarray, dtype: str) -> dict:
        converted = np.ascontiguousarray(value, dtype=np.dtype(dtype).newbyteorder("<"))
        if converted.nbytes > MAX_ARRAY_BYTES:
            raise BridgeError("ARRAY_SIZE_LIMIT", "Array exceeds the local desktop transfer limit")
        content = memoryview(converted.reshape(-1)).cast("B")
        digest = hashlib.sha256(content).hexdigest()
        key = (digest, converted.dtype.name, converted.shape)
        if key not in self._entries:
            destination = self.root / (digest + ".bin")
            if not destination.exists():
                with destination.open("xb") as output:
                    output.write(content)
                if os.name != 'nt':  # Windows cannot delete a read-only file
                    destination.chmod(0o400)
            self._entries[key] = {
                "path": str(destination), "dtype": converted.dtype.name,
                "shape": list(converted.shape), "byteOrder": "little", "order": "C",
                "sha256": digest, "byteLength": converted.nbytes,
            }
        return dict(self._entries[key])

    def prune(self, retained: set[str]) -> None:
        for key, descriptor in list(self._entries.items()):
            if descriptor["path"] not in retained:
                Path(descriptor["path"]).unlink(missing_ok=True)
                self._entries.pop(key)

    def close(self) -> None:
        def vanished(_operation, _path, error):
            # On macOS ExFAT, removing a data file can remove its AppleDouble
            # companion too. rmtree may already have listed that companion.
            if not isinstance(error, FileNotFoundError):
                raise error
        shutil.rmtree(self.root, onexc=vanished)


@dataclass
class _CaseEntry:
    case: CaseData
    descriptor: dict
    artifacts: Any
    routes: Any = None
    display_series: dict[str, dict] = field(default_factory=dict)
    display_sources: dict[str, Any] = field(default_factory=dict)
    # Original source bytes are retained only by the local engine, never renderer input.
    originals: tuple[Any, ...] = ()
    # Latest diagnostic only: two live transfer paths, never workspace/planning data.
    diagnostic_transfer_paths: tuple[str, ...] = ()
    imaging_state: dict | None = None
    episode: dict | None = None
    episode_selection: dict | None = None
    workspace_hash: str | None = None
    # Live-only sealed pair. Never serialized into a workspace or returned to
    # the renderer; imported episodes have no comparison capability.
    comparison_pair: Any = None
    comparison_actor_episode_id: str | None = None
    # The public-goal episode is intentionally transient until v2 workspace
    # replay admission exists. Save refuses this current case explicitly.
    public_surface_contact_active: bool = False
    surgical_environment_dirty: bool = False


@dataclass
class _Request:
    request_id: str
    cancelled: threading.Event = field(default_factory=threading.Event)
    terminal: bool = False
    timer: threading.Timer | None = None
    # (stall window seconds, monotonic ceiling) for progress-renewed replay admission.
    renewal: tuple[float, float] | None = None
    committing: bool = False
    lock: threading.Lock = field(default_factory=threading.Lock)
    _native_stop: Any = field(default=None, init=False, repr=False, compare=False)
    rehearsal_timing: RequestTiming | None = field(default=None, init=False, repr=False, compare=False)

    def __post_init__(self):
        if type(self) is _Request and _Request.check is _NATIVE_REQUEST_CHECK[0] and _Request.check.__code__ is _NATIVE_REQUEST_CHECK[1]:
            from . import native_backend
            if native_backend.cpp_enabled():
                from .surgical_native_control import NativeCheck
                self._native_stop = native_backend._module.SimulationStopToken()
                self.check = NativeCheck(self.check, self._native_stop)

    def check(self) -> None:
        if self.cancelled.is_set():
            raise BridgeError("CANCELLED", "Operation was cancelled")

    def begin_commit(self) -> None:
        with self.lock:
            self.check()
            self.committing = True

    def cancel(self) -> bool:
        return self._cancel(first_only=False)

    def cancel_first(self) -> bool:
        """Claim cancellation only if this request is neither cancelled nor committing."""
        return self._cancel(first_only=True)

    def _cancel(self, *, first_only: bool) -> bool:
        with self.lock:
            if self.committing or (first_only and self.cancelled.is_set()):
                return False
            self.cancelled.set()
            if self._native_stop is not None:
                self._native_stop.cancel()
            return True


_NATIVE_REQUEST_CHECK = (_Request.check, _Request.check.__code__)
_REQUEST_EVENT_CHECK = (threading.Event.is_set, threading.Event.is_set.__code__)
_GRIP_MOVE_FENCE_METHODS = tuple((name, method, method.__code__) for name, method in (
    ('begin_commit', _Request.begin_commit), ('cancel_first', _Request.cancel_first), ('_cancel', _Request._cancel)))
_GRIP_MOVE_LOCK_TYPE = type(threading.Lock())
_GRIP_MOVE_EVENT_SET = (threading.Event.set, threading.Event.set.__code__)


def _stock_request_cancellation(check, *, expected_request=None):
    """Recognize the production cancellation callback, including its native wrapper."""
    from types import MethodType
    from .surgical_native_control import NativeCheck, _STOCK_NATIVE_CHECK_CALL

    wrapper = check if type(check) is NativeCheck else None
    if wrapper is not None:
        if (NativeCheck.__getattribute__ is not object.__getattribute__ or
                NativeCheck.__call__ is not _STOCK_NATIVE_CHECK_CALL[0] or
                NativeCheck.__call__.__code__ is not _STOCK_NATIVE_CHECK_CALL[1]):
            return False
        check = wrapper._check
    if (type(check) is not MethodType or type(check.__self__) is not _Request or
            _Request.__getattribute__ is not object.__getattribute__ or
            check.__func__ is not _NATIVE_REQUEST_CHECK[0] or
            check.__func__.__code__ is not _NATIVE_REQUEST_CHECK[1]):
        return False
    request = check.__self__
    if expected_request is not None and request is not expected_request:
        return False
    if wrapper is not None and (wrapper._token is not request._native_stop or wrapper._deadline is not None):
        return False
    event = request.cancelled
    if (type(event) is not threading.Event or threading.Event.__getattribute__ is not object.__getattribute__ or
            type(event._flag) is not bool):
        return False
    is_set = event.is_set
    return (type(is_set) is MethodType and is_set.__self__ is event and
            is_set.__func__ is _REQUEST_EVENT_CHECK[0] and is_set.__func__.__code__ is _REQUEST_EVENT_CHECK[1])


def _stock_grip_move_request(request):
    """A neutral release may interrupt only the ordinary fence on this exact request."""
    from types import MethodType

    if (type(request) is not _Request or type(request.lock) is not _GRIP_MOVE_LOCK_TYPE
            or not _stock_request_cancellation(request.check, expected_request=request)):
        return False
    for name, function, code in _GRIP_MOVE_FENCE_METHODS:
        bound = getattr(request, name)
        if (type(bound) is not MethodType or bound.__self__ is not request or bound.__func__ is not function
                or bound.__func__.__code__ is not code):
            return False
    event = request.cancelled
    mark_cancelled = event.set
    return (type(mark_cancelled) is MethodType and mark_cancelled.__self__ is event
            and mark_cancelled.__func__ is _GRIP_MOVE_EVENT_SET[0]
            and mark_cancelled.__func__.__code__ is _GRIP_MOVE_EVENT_SET[1])


class BridgeSession:
    def __init__(self, transfer_dir: Path, *, max_cases: int = 2, run_dir: Path | None = None,
                 observed_source_root: Path | None = None):
        if not isinstance(max_cases, int) or not 1 <= max_cases <= 4:
            raise ValueError("max_cases must be between one and four")
        self.transfers = BinaryTransfers(transfer_dir)
        self.max_cases = max_cases
        self.cases: OrderedDict[str, _CaseEntry] = OrderedDict()
        self.replay_transfers: OrderedDict[tuple, dict] = OrderedDict()
        self.run_reports: OrderedDict[str, Any] = OrderedDict()
        self.observed_source_root = observed_source_root
        self.observed_replay = None
        self.run_dir = None
        self._run_key = None
        if run_dir is not None:
            run_dir = Path(run_dir)
            if run_dir.is_symlink():
                raise BridgeError("INVALID_RUN_DIR", "Run directory cannot be a symbolic link")
            run_dir.mkdir(parents=True, exist_ok=True)
            self.run_dir = run_dir.resolve()
            key_path = self.run_dir / ".bridge-integrity-key"
            if key_path.is_symlink():
                raise BridgeError("INVALID_RUN_DIR", "Run integrity key cannot be a symbolic link")
            if not key_path.exists():
                descriptor = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(descriptor, "wb") as output:
                    output.write(os.urandom(32))
            if key_path.stat().st_size != 32:
                raise BridgeError("INVALID_RUN_DIR", "Run integrity key is invalid")
            self._run_key = key_path.read_bytes()
            if len(self._run_key) != 32:
                raise BridgeError("INVALID_RUN_DIR", "Run integrity key is invalid")
        self.surgical_cache_root = ((self.run_dir or self.transfers.root) / "surgical-cache"
                                    if getattr(sys, "frozen", False) else None)

    def _get_case(self, value: Any) -> _CaseEntry:
        case_hash = _string(value, "caseHash", maximum=128)
        if case_hash not in self.cases:
            raise BridgeError("CASE_VERSION_UNAVAILABLE", "Case version is stale or no longer cached; reopen the case")
        self.cases.move_to_end(case_hash)
        entry = self.cases[case_hash]
        if entry.case.semantic_hash != case_hash:
            raise BridgeError("CASE_VERSION_MISMATCH", "Cached case has changed")
        return entry

    @staticmethod
    def _case_array_bytes(case: CaseData) -> int:
        arrays = [case.mri, case.affine, *case.compartments.values(), *case.source_compartments.values(),
                  *case.vascular_probabilities.values()]
        arrays.extend(item.mask for item in case.structural_evidence.values())
        for item in case.critical_evidence.values():
            arrays.extend((item.mask, item.annotation_coverage, item.affine_ras_mm))
        if case.brain_mask is not None:
            arrays.append(case.brain_mask)
        for item in case.prior_proposals.values():
            arrays.extend((item.data, item.sampling_coverage, item.affine_ras_mm,
                           item.source_prior_affine_ras_mm, item.mni_ras_to_patient_ras_mm))
        if case.functional_evidence is not None:
            evidence = case.functional_evidence
            arrays.extend(value for value in (evidence.motor, evidence.language,
                evidence.motor_coverage, evidence.language_coverage, evidence.affine_ras_mm)
                if value is not None)
        return sum(array.nbytes for array in arrays)

    def _prior_descriptor(self, item: Any) -> dict:
        manifest = item.to_manifest()
        return {"proposalId": item.proposal_id, "mapId": item.map_id,
                "component": item.component, "mapKind": item.map_kind,
                "title": item.metadata.get("title", item.map_id.replace("_", " ")),
                "provenance": "prior", "reviewStatus": "alignment_review_required",
                "viewOnly": True, "planningEligible": False, "patientSpecificFunction": False,
                "clinicalDeficitProbability": None, "clinicalRiskReason": "no_validated_clinical_outcome_model",
                "frame": "RAS+", "spatialUnits": "mm", "valueUnits": "unitless",
                "affine": item.affine_ras_mm.tolist(), "shape": list(item.data.shape),
                "data": self.transfers.array(item.data, "float32"),
                "samplingCoverage": self.transfers.array(item.sampling_coverage, "uint8"),
                "samplingCoverageFraction": manifest["sampling_coverage_fraction"],
                "coverageMeaning": manifest["coverage_meaning"], "interpolation": item.interpolation,
                "evidenceHash": manifest["evidence_hash"], "registrationHash": item.registration_hash,
                "sourceImageHash": item.source_image_hash, "sourceFrameHash": item.source_frame_hash,
                "sourcePlanningHash": item.source_case_planning_hash,
                "registrationCaseHash": item.registration_case_hash,
                "source": item.source.to_dict(), "metadata": thaw_json(item.metadata),
                "provenanceRecord": manifest}

    def _workspace_fields(self, case: CaseData, saved: dict | None) -> dict:
        if saved is None:return {}
        from .workspace_imaging import display_descriptor
        try:
            sources={source.identity(case):source for source in saved['sources']}
            return {'display_sources':sources,'display_series':{key:display_descriptor(self,case,source) for key,source in sources.items()},
                    'imaging_state':saved['imagingState'],'episode':saved['episode'],
                    'episode_selection':saved['selection'],'workspace_hash':saved['sessionHash'],
                    'originals':tuple(saved.get('originals', ()))}
        except Exception:
            self.prune_transfers()
            raise

    @staticmethod
    def _workspace_payload(entry: _CaseEntry) -> dict:
        if not (entry.display_sources or entry.episode or entry.imaging_state):return {}
        from .workspace_bundle import session_descriptor
        return {'workspaceSession':session_descriptor(entry)}

    def _install_case(self, case: CaseData, artifacts: dict, request: _Request, *, workspace=None,
                      transient_public_contact: bool = False) -> dict:
        request.check()
        if transient_public_contact and workspace is not None:
            raise BridgeError("INVALID_ARGUMENT", "A transient contact episode cannot import workspace replay")
        if case.mri.size * 4 > MAX_ARRAY_BYTES:
            raise BridgeError("ARRAY_SIZE_LIMIT", "Selected MRI is too large for this desktop view")
        if len(case.compartments) > MAX_COMPARTMENTS:
            raise BridgeError("LAYER_COUNT_LIMIT", f"At most {MAX_COMPARTMENTS} primary segmentation layers are supported")
        if (len(case.structural_evidence) > 8 or len(case.critical_evidence) > 3
                or len(case.prior_proposals) > MAX_PRIOR_PROPOSALS or self._case_array_bytes(case) > MAX_CASE_BYTES):
            raise BridgeError("CASE_SIZE_LIMIT", "Expanded case arrays exceed the desktop cache limit")
        restored=self._workspace_fields(case,workspace)
        if case.semantic_hash in self.cases:
            if transient_public_contact:
                entry=replace(self.cases[case.semantic_hash],artifacts=freeze_json(artifacts),
                    episode=None,episode_selection=None,workspace_hash=None,
                    diagnostic_transfer_paths=(),
                    comparison_pair=None,comparison_actor_episode_id=None,
                    public_surface_contact_active=True, surgical_environment_dirty=False)
                extra={}
            else:
                entry=replace(self.cases[case.semantic_hash],artifacts=freeze_json(artifacts),
                    diagnostic_transfer_paths=(),
                    comparison_pair=None,comparison_actor_episode_id=None,
                    public_surface_contact_active=False, surgical_environment_dirty=False, **restored)
                extra=self._workspace_payload(entry)
            request.begin_commit()
            self.cases[case.semantic_hash]=entry
            self.cases.move_to_end(case.semantic_hash)
            self.source_surface_transfer_paths = ()
            self.prune_transfers()
            return {**entry.descriptor,"artifacts":self._display_artifacts(entry),**extra}
        # Native voxels stay unchanged. The affine explicitly declares RAS or
        # LPS physical coordinates; renderers must respect that declaration.
        from .structural_evidence import planning_brain_support
        from .critical_evidence import resolve_critical_evidence
        critical = resolve_critical_evidence(case)
        brain_support = {"usableForResearchSimulation": False, "reviewStatus": "unassessed",
                         "corticalAccessPermitted": False}
        if case.brain_mask is not None:
            try:
                _, support = planning_brain_support(case)
                brain_support.update(usableForResearchSimulation=True, reviewStatus=support["review_status"], provenance=support)
            except ValueError as error:
                brain_support.update(reviewStatus="supplied_unverified", reason=str(error))
        from .anatomy_qa import mask_quality
        vessel_surfaces = {}
        if case.vascular_probabilities:
            from .surgical_vessel_surface import GEOMETRY_PROPERTY, TUBE_GEOMETRY, case_tube_model, case_wall_geometry
            from .vascular_surface_lighting import score_lighting_normals
            from .vessel_tubes import tag_volume
            for name, scores in case.vascular_probabilities.items():
                if name not in case.compartments:
                    continue
                request.check()
                mask = case.compartments[name]
                tubes = case_tube_model(case, name) if case.metadata.get(GEOMETRY_PROPERTY) == TUBE_GEOMETRY else None
                mesh = case_wall_geometry(case, name, cancelled=request.cancelled.is_set, tube_model=tubes)
                if mesh is not None and len(mesh[1]):
                    positions, indices, normals, source_cells = mesh
                    # Tube walls carry field normals; the score lighting describes crossing walls.
                    lighting = None if tubes is not None else score_lighting_normals(
                        scores, mask, positions, normals, source_cells, case.affine, check=request.check)
                    request.check()
                    vessel_surfaces[name] = {"positions": self.transfers.array(positions, "float32"),
                        "indices": self.transfers.array(indices, "uint32"),
                        "normals": self.transfers.array(normals, "float32"),
                        "sourceCells": self.transfers.array(source_cells, "uint32")}
                    if lighting is not None:
                        vessel_surfaces[name]["scoreLighting"] = self.transfers.array(lighting, "float32")
                    if tubes is not None:
                        origin, values = tag_volume(tubes, check=request.check)
                        tags = np.zeros(mask.shape, np.float32)
                        tags[tuple(slice(o, o + n) for o, n in zip(origin, values.shape))] = values
                        vessel_surfaces[name]["vesselTags"] = self.transfers.array(tags, "float32")
                        # One display class per vertex from its owning edge: 1 vein, 0 artery or unclassified.
                        world = positions @ case.affine[:3, :3].T + case.affine[:3, 3]
                        owners = tubes.evaluate(world, reach=4 * float(np.max(case.spacing_mm)), raw=True)[1]
                        veins = np.array([kind == "vein" for kind in tubes.edge_class] + [False])[owners]
                        vessel_surfaces[name]["vesselClasses"] = self.transfers.array(veins, "uint8")
        descriptor = {
            "caseId": case.case_id, "caseHash": case.semantic_hash, "planningHash": case.planning_hash,
            "revision": case.revision, "frame": case.frame, "physicalUnits": "mm",
            "affine": case.affine.tolist(), "shape": list(case.mri.shape), "spacingMm": list(case.spacing_mm),
            "mri": self.transfers.array(case.mri, "float32"),
            "intensityRange": [float(case.mri.min()), float(case.mri.max())],
            "compartments": [{"name": name, "qa": mask_quality(mask, case.semantic_hash+":"+name), "volumeMm3": float(np.count_nonzero(mask) * case.voxel_volume_mm3),
                              "array": self.transfers.array(mask, "uint8"),
                              "sourceArray": self.transfers.array(case.source_compartments.get(name, mask), "uint8"),
                              **({"vesselSurface": vessel_surfaces[name]} if name in vessel_surfaces else {})}
                             for name, mask in case.compartments.items()],
            "brainMask": None if case.brain_mask is None else self.transfers.array(case.brain_mask, "uint8"),
            "brainSupport": brain_support,
            "structuralEvidence": [{"evidenceId": item.evidence_id, "kind": "whole_brain_envelope",
                "provenance": item.provenance, "reviewStatus": item.review_status,
                "reviewRequired": item.review is None, "corticalAccessPermitted": False,
                "sourceHash": item.source_image_hash, "sourceFrameHash": item.source_frame_hash,
                "sourceFileHash": item.source_file_sha256, "maskHash": item.mask_hash,
                "modelHash": item.model_sha256, "runHash": item.run_sha256,
                "evidenceHash": item.evidence_hash, "method": item.method,
                "array": self.transfers.array(item.mask, "uint8"), "metadata": thaw_json(item.metadata),
                "review": None if item.review is None else item.review.to_manifest()}
                for item in case.structural_evidence.values()],
            "priorProposals": [self._prior_descriptor(item) for _, item in sorted(case.prior_proposals.items())],
            "functionalEvidence": (None if case.functional_evidence is None
                                   else case.functional_evidence.to_manifest()),
            "criticalEvidence": thaw_json(critical.receipt),
            "unknowns": list(case.unknowns), "metadata": thaw_json(case.metadata),
            "context": None if case.context is None else case.context.planning_view(),
            "planningAsOf": None if case.context is None else case.context.planning_as_of.isoformat(),
            "sourceRefs": [source.to_dict() for source in case.source_refs],
            "clinicalDeficitProbability": None, "clinicalRiskReason": "no_validated_clinical_outcome_model",
            "clinicalUseStatus": "research_only",
        }
        entry = _CaseEntry(case, descriptor, freeze_json(artifacts),**restored)
        entry.public_surface_contact_active = transient_public_contact
        extra={} if transient_public_contact else self._workspace_payload(entry)
        request.begin_commit()
        self.cases[case.semantic_hash] = entry
        while len(self.cases) > self.max_cases:
            self.cases.popitem(last=False)
        self.source_surface_transfer_paths = ()
        self.prune_transfers()
        return {**descriptor, "artifacts": self._display_artifacts(entry),**extra}

    def prune_transfers(self) -> None:
        """Discard generated arrays belonging to failed or cancelled imports."""
        retained = set(getattr(self, 'anatomy_transfer_paths', ()))
        retained.update(getattr(self, 'anatomy_vessel_field_paths', ()))
        # Source-surface arrays of the last reply, released at the next case install.
        retained.update(getattr(self, 'source_surface_transfer_paths', ()))
        inspection = getattr(self, 'native_wall_source', None)
        if inspection:
            retained.update(inspection.transfer_paths)
        for cached in self.cases.values():
            from .workspace_imaging import retained_paths
            retained.update(retained_paths(cached.display_series))
            retained.update(cached.diagnostic_transfer_paths)
            retained.add(cached.descriptor["mri"]["path"])
            if cached.descriptor["brainMask"]:
                retained.add(cached.descriptor["brainMask"]["path"])
            for compartment in cached.descriptor["compartments"]:
                retained.update((compartment["array"]["path"], compartment["sourceArray"]["path"]))
                retained.update(array["path"] for array in compartment.get("vesselSurface", {}).values())
            for proposal in cached.descriptor["structuralEvidence"]:
                retained.add(proposal["array"]["path"])
            for proposal in cached.descriptor["priorProposals"]:
                retained.update((proposal["data"]["path"], proposal["samplingCoverage"]["path"]))
        for key, descriptor in list(self.replay_transfers.items()):
            if key[0] in self.cases:
                retained.add(descriptor["path"])
            else:
                self.replay_transfers.pop(key)
        self.transfers.prune(retained)

    @staticmethod
    def _display_artifacts(entry: _CaseEntry) -> dict:
        toolbox = entry.artifacts.get('surgical_toolbox')
        if isinstance(toolbox, Mapping) and 'practiceEpisodes' in toolbox:
            # A navigation hint only. The first inspect restores the complete
            # native history and verifies the parent before displaying a child.
            result = {key: thaw_json(value) for key, value in entry.artifacts.items()
                      if key not in ('surgical_toolbox', 'surgical_prior_scenes')}
            branch = toolbox.get('branchId')
            result['surgical_toolbox'] = {'schema': 'resectionlab.surgical-toolbox-display.v1',
                'requiresReplayVerification': True, 'practiceEpisodeId': branch,
                'branchId': branch, 'position': toolbox.get('position')}
        elif isinstance(toolbox, Mapping) and toolbox.get('fullCase'):
            # The renderer only needs navigation metadata before admission.
            # Keep full actions/checkpoints privately for verified replay and
            # native round-trip, rather than copying them through JSONL twice.
            result = {key: thaw_json(value) for key,value in entry.artifacts.items()
                      if key not in ('surgical_toolbox', 'surgical_prior_scenes')}
            result['surgical_toolbox'] = {
                'schema': 'resectionlab.surgical-toolbox-display.v1',
                'requiresReplayVerification': True,
                'archivePreviewAvailable': True,
                'branchId': toolbox.get('branchId'), 'position': toolbox.get('position'),
                'branches': {key: {} for key in toolbox.get('branches', {})}
                            if isinstance(toolbox.get('branches'), Mapping) else {},
                'fullCase': {key: {field: value.get(field) for field in ('schema', 'scenario', 'status')}
                             for key,value in toolbox['fullCase'].items() if isinstance(value, Mapping)}
                            if isinstance(toolbox['fullCase'], Mapping) else {},
            }
        else:
            result = thaw_json(entry.artifacts)
        workspace = result.get("workspace", {})
        if workspace and workspace.get("case_hash") != entry.case.semantic_hash:
            result.pop("workspace", None)
            result["withheldWorkspaceReason"] = "saved_workspace_case_version_mismatch"
        elif workspace:
            routes = workspace.get("routes", [])
            if not isinstance(routes, list) or any(not isinstance(item, dict) or item.get("case_hash") != entry.case.semantic_hash for item in routes):
                workspace.pop("routes", None)
                result["withheldRoutesReason"] = "saved_route_case_version_mismatch"
            elif routes and entry.routes is not None and routes == thaw_json(entry.routes)["candidates"]:
                result["savedRouteValidation"] = "matches_current_session_evaluation"
                result["searchModels"] = thaw_json(entry.routes).get("search_models", [])
            elif routes:
                # Bundle artifacts are not covered by the imaging identity.
                # Preserve them privately for round-trip, but do not let a
                # matching case hash certify arbitrary imported metrics.
                workspace.pop("routes", None)
                result["savedRouteCount"] = len(routes)
                result["withheldRoutesReason"] = "saved_routes_require_current_evaluation"
            for key in ("training_report", "selection_replay"):
                if workspace.pop(key, None) is not None:
                    result["withheldTrainingReason"] = "saved_training_requires_current_validation"
        result.pop("route_search", None)
        source_reference = result.pop("preparedRehearsalSource", None)
        if source_reference:
            result["preparedStudyScan"] = source_reference["scanLabel"]
        return result

    @staticmethod
    def _json_bytes(value: Any) -> bytes:
        return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()

    def _run_path(self, run_id: Any) -> Path:
        if self.run_dir is None:
            raise BridgeError("RUN_STORAGE_REQUIRED", "Configure a persistent local run directory before training")
        run_id = _string(run_id, "runId", maximum=36)
        try:
            if str(uuid.UUID(run_id)) != run_id:
                raise ValueError("Noncanonical run identifier")
        except ValueError as error:
            raise BridgeError("INVALID_RUN_ID", "Run ID must be issued by this desktop installation") from error
        directory = self.run_dir / run_id
        if directory.is_symlink() or directory.resolve().parent != self.run_dir:
            raise BridgeError("INVALID_RUN_ID", "Run directory has changed")
        return directory

    def _write_run(self, directory: Path, manifest: dict) -> None:
        # Local keyed integrity binds a run to the installation that created it.
        # It is not a clinical signature and never authenticates imported files.
        record = dict(manifest)
        record.pop("integrity", None)
        record["integrity"] = hmac.new(self._run_key, self._json_bytes(record), hashlib.sha256).hexdigest()
        temporary = directory / ".bridge-run.tmp"
        if temporary.is_symlink() or (directory / "bridge-run.json").is_symlink():
            raise BridgeError("INVALID_RUN_ID", "Run metadata path has changed")
        temporary.write_bytes(self._json_bytes(record))
        os.replace(temporary, directory / "bridge-run.json")

    def _read_run(self, case: CaseData, run_id: Any) -> tuple[Path, dict]:
        directory = self._run_path(run_id)
        path = directory / "bridge-run.json"
        if not directory.is_dir() or path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_WORKSPACE_BYTES:
            raise BridgeError("RUN_UNAVAILABLE", "Run is missing or its metadata is invalid")
        # Numerical writers use several fixed filenames. Never resume into a
        # directory containing redirected files, even if its manifest is valid.
        if any(child.is_symlink() for child in directory.rglob("*")):
            raise BridgeError("INVALID_RUN_ID", "Run files cannot be symbolic links")
        record = json.loads(path.read_bytes())
        integrity = record.pop("integrity", None)
        expected = hmac.new(self._run_key, self._json_bytes(record), hashlib.sha256).hexdigest()
        if not isinstance(integrity, str) or not hmac.compare_digest(integrity, expected):
            raise BridgeError("RUN_INTEGRITY_FAILED", "Saved run metadata changed outside this desktop")
        if record.get("runId") != run_id or record.get("schema") != 1:
            raise BridgeError("RUN_INTEGRITY_FAILED", "Saved run identity is invalid")
        if record.get("caseHash") != case.semantic_hash or record.get("planningHash") != case.planning_hash:
            raise BridgeError("CASE_VERSION_MISMATCH", "Training run belongs to another case version")
        if not self._persisted_run_matches(directory, record):
            raise BridgeError("RUN_INTEGRITY_FAILED", "Saved run artifacts changed outside this desktop")
        return directory, record

    @staticmethod
    def _persisted_run_matches(directory: Path, manifest: dict) -> bool:
        for key, name in RUN_INTEGRITY_FILES.items():
            if manifest.get(key) is not None:
                path = directory / name
                if (path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_RUN_JSON_BYTES
                        or hashlib.sha256(path.read_bytes()).hexdigest() != manifest[key]):
                    return False
        return True

    @staticmethod
    def _run_options(config: dict, case: CaseData) -> dict:
        from .critical_evidence import resolve_critical_evidence
        critical = resolve_critical_evidence(case)
        if (critical.planning_binding is not None or "criticalEvidenceHash" in config) and config.get("criticalEvidenceHash") != critical.fingerprint:
            raise BridgeError("EVIDENCE_VERSION_MISMATCH", "Critical evidence differs from the frozen route")
        access = None if config.get("access") is None else AccessWindow(**config["access"])
        ids = config.get("toolIds")
        tools = None if ids is None else tuple(tool for tool in RESEARCH_TOOLS if tool.tool_id in ids)
        if ids is not None and len(tools) != len(ids):
            raise BridgeError("TOOL_UNAVAILABLE", "Frozen run references an unknown research tool")
        result = {"access": access, "tools": tools, "selected_entry_mm": config.get("selectedEntryMm"),
                  "selected_target_mm": config.get("selectedTargetMm")}
        if critical.hard_exclusion is not None:
            result.update(hard_exclusion=critical.hard_exclusion, hard_exclusion_provenance=critical.fingerprint)
        evidence = case.functional_evidence
        if evidence is not None:
            from .worlds import content_hash
            evidence.assert_matches(case)
            if (config.get("functionalEvidenceHash") != evidence.fingerprint
                    or config.get("worldGeneratorHash") != evidence.uncertainty.fingerprint
                    or content_hash(config.get("worldGenerator")) != evidence.uncertainty.fingerprint):
                raise BridgeError("EVIDENCE_VERSION_MISMATCH", "Run evidence or uncertainty differs from the current case")
            result["world_generator"] = evidence.uncertainty
        elif any(key in config for key in ("functionalEvidenceHash", "worldGeneratorHash", "worldGenerator")):
            raise BridgeError("EVIDENCE_VERSION_MISMATCH", "Run requires functional evidence absent from this case")
        return result

    @staticmethod
    def _route_config(entry: _CaseEntry, route_id: Any) -> dict:
        from .critical_evidence import resolve_critical_evidence
        critical = resolve_critical_evidence(entry.case)
        config = {"routeId": route_id, "access": None, "toolIds": None,
                  "selectedEntryMm": None, "selectedTargetMm": None, "coordinateFrame": "RAS+",
                  "scope": "default_native_candidate_search", "optimizationChoiceScope": "finite_native_candidate_actions"}
        if critical.planning_binding is not None:
            config["criticalEvidenceHash"] = critical.fingerprint
        if entry.case.functional_evidence is not None:
            evidence = entry.case.functional_evidence
            evidence.assert_matches(entry.case)
            config.update(functionalEvidenceHash=evidence.fingerprint,
                worldGenerator=evidence.uncertainty.to_dict(), worldGeneratorHash=evidence.uncertainty.fingerprint)
        if route_id is None:
            return config
        route_id = _string(route_id, "routeId", maximum=128)
        candidates = [] if entry.routes is None else thaw_json(entry.routes)["candidates"]
        route = next((item for item in candidates if item["route_id"] == route_id), None)
        if route is None or route["geometry"].get("feasible") is not True:
            raise BridgeError("ROUTE_UNAVAILABLE", "Choose a feasible route evaluated for this case in the current session")
        tool = next((item for item in RESEARCH_TOOLS if item.tool_id == route["tool"]["tool_id"]), None)
        if tool is None or route["tool"] != asdict(tool):
            raise BridgeError("TOOL_UNAVAILABLE", "Selected route has an unsupported or changed tool definition")
        conversion = np.array([-1., -1., 1.]) if entry.case.frame == "LPS+" else np.ones(3)
        access = dict(route["window"])
        for key in ("center_mm", "normal_inward"):
            access[key] = (np.asarray(access[key]) * conversion).tolist()
        config.update(access=access, toolIds=[tool.tool_id],
            selectedEntryMm=(np.asarray(route["entry_mm"]) * conversion).tolist(),
            selectedTargetMm=(np.asarray(route["target_mm"]) * conversion).tolist(),
            routePlanningModelHash=route["planning_model_hash"], scope="exact_selected_research_route",
            optimizationChoiceScope="STOP_or_declared_native_stroke")
        return config

    @staticmethod
    def _merge_search_records(prior: dict | None, current: dict) -> dict:
        """Keep separate frozen models and Pareto cohorts in one comparison list."""
        def receipt(record):
            return {**{key: value for key, value in record.items() if key != "candidates"},
                    "candidate_ids": [item["route_id"] for item in record["candidates"]]}
        records = [] if prior is None else prior.get("search_models", [receipt(prior)])
        records = [item for item in records if item["planning_model_hash"] != current["planning_model_hash"]]
        records.append(receipt(current))
        candidates = {} if prior is None else {item["route_id"]: item for item in prior["candidates"]}
        candidates.update((item["route_id"], item) for item in current["candidates"])
        return {**current, "candidates": list(candidates.values()), "search_models": records,
                "combined_models": len(records) > 1,
                "planning_model_hash": records[0]["planning_model_hash"] if len(records) == 1 else None,
                "planning_model_hashes": [item["planning_model_hash"] for item in records],
                "elapsed_seconds": sum(item["elapsed_seconds"] for item in records),
                "requested_candidates": sum(item["requested_candidates"] for item in records),
                "access_support": current["access_support"] if len(records) == 1 else {},
                "optimizer_version": current["optimizer_version"] if len(records) == 1 else "multiple_explicit_search_models",
                "assumptions": list(dict.fromkeys(statement for item in records for statement in item["assumptions"]))}

    def _inspect_axis_planning(self, args: dict, request: _Request, progress: Callable) -> dict:
        """Read-only expansion of one cached window; never install new route IDs."""
        _keys(args, {"caseHash", "planningHash", "routeId", "routePlanningModelHash", "toolIds",
                     "acknowledgeNeighboringColumns", "acknowledgeEstimatedSupport", "expectedBindingHash"})
        entry = self._get_case(args.get("caseHash"))
        planning_hash = _string(args.get("planningHash"), "planningHash", maximum=128)
        if planning_hash != entry.case.planning_hash:
            raise BridgeError("CASE_VERSION_MISMATCH", "Planning identity changed; inspect the current case")
        route_id = _string(args.get("routeId"), "routeId", maximum=128)
        route_model = _string(args.get("routePlanningModelHash"), "routePlanningModelHash", maximum=128)
        config = self._route_config(entry, route_id)
        route = next(item for item in thaw_json(entry.routes)["candidates"] if item["route_id"] == route_id)
        if route.get("case_hash") != args["caseHash"] or config.get("routePlanningModelHash") != route_model:
            raise BridgeError("ROUTE_VERSION_MISMATCH", "Selected route belongs to another case or planning model")
        selected = args.get("toolIds")
        known = {tool.tool_id for tool in NATIVE_GENERIC_TOOLS}
        if (not isinstance(selected, list) or not 1 <= len(selected) <= len(known)
                or any(not isinstance(item, str) or item not in known for item in selected)
                or len(selected) != len(set(selected))):
            raise BridgeError("INVALID_ARGUMENT", "Choose one or two distinct declared native research instruments")
        if args.get("acknowledgeNeighboringColumns") is not True:
            raise BridgeError("AXIS_ACKNOWLEDGEMENT_REQUIRED", "Explicitly acknowledge neighboring entries and endpoints")
        if type(args.get("acknowledgeEstimatedSupport")) is not bool:
            raise BridgeError("INVALID_ARGUMENT", "acknowledgeEstimatedSupport must be an explicit boolean")
        expected_binding = None
        if "expectedBindingHash" in args:
            expected_binding = _string(args["expectedBindingHash"], "expectedBindingHash", maximum=71)
            if (len(expected_binding) != 71 or not expected_binding.startswith("sha256:")
                    or any(character not in "0123456789abcdef" for character in expected_binding[7:])):
                raise BridgeError("INVALID_ARGUMENT", "expectedBindingHash must be a canonical SHA-256 identity")
        if (entry.case.mri.size > MAX_AXIS_INSPECTION_VOXELS
                or self._case_array_bytes(entry.case) > MAX_CASE_BYTES):
            raise BridgeError("AXIS_INPUT_SIZE_LIMIT", "Source grid exceeds the read-only inspection input limit")
        _require_json_budget({"metadata": thaw_json(entry.case.metadata), "unknowns": entry.case.unknowns,
            "structuralEvidence": [item.to_manifest() for item in entry.case.structural_evidence.values()]},
            MAX_AXIS_INSPECTION_METADATA_BYTES, "AXIS_METADATA_SIZE_LIMIT",
            "Source support/provenance exceeds the inspection metadata limit")
        request.check()
        tools = tuple(tool for tool in NATIVE_GENERIC_TOOLS if tool.tool_id in selected)
        anchor = config["access"]  # Exact current-session route window, converted into RAS+.
        access = AccessWindow(**anchor)
        normalization_delta = float(np.max(np.abs(access.normal_inward - anchor["normal_inward"])))
        normalization_atol = float(4 * np.finfo(np.float64).eps)
        if (normalization_delta > normalization_atol
                or not np.array_equal(access.center_mm, anchor["center_mm"])
                or access.radius_mm != anchor["radius_mm"] or access.window_id != anchor["window_id"]):
            raise BridgeError("ROUTE_VERSION_MISMATCH", "Cached window changed beyond unit-normal roundoff")
        from .native_axis_refinement import inspect_axis_planning
        from .native_proposals import AxisColumnProposalConfig
        from .simulation import RewardSpec
        from .worlds import WorldGeneratorConfig, content_hash
        reward, world_generator, proposal = RewardSpec(), WorldGeneratorConfig(), AxisColumnProposalConfig()
        evidence = entry.case.functional_evidence
        if evidence is not None:
            evidence.assert_matches(entry.case)
            world_generator = evidence.uncertainty
        preset = json.loads(json.dumps({"input_profile": "RAW", "max_steps": 3,
            "neighboring_columns_acknowledged": True,
            "world_role": None, "world_partitions_created": False,
            "population_priors_used": evidence is not None,
            "max_tip_step_mm": .25, "partial_contact_weight": .05,
            "max_actions": proposal.max_primary_rays + 1,
            "proposal_rule": asdict(proposal), "proposal_rule_hash": proposal.fingerprint,
            "reward": asdict(reward), "world_generator": world_generator.to_dict(),
            "world_generator_hash": world_generator.fingerprint}, allow_nan=False))
        if evidence is not None:
            preset["functional_evidence"] = json.loads(json.dumps(evidence.to_manifest(), allow_nan=False))
        progress(0., "Inspecting neighboring paths within the selected window; no tissue is removed")
        try:
            snapshot = inspect_axis_planning(entry.case, access_ras=access, tools=tools,
                acknowledge_neighboring_columns=True,
                acknowledge_estimated_support=args["acknowledgeEstimatedSupport"],
                expected_case_hash=args["caseHash"], expected_planning_hash=planning_hash,
                reward=reward, world_generator=world_generator, proposal_config=proposal, max_steps=3,
                partial_contact_weight=.05, max_tip_step_mm=.25,
                expected_binding_hash=expected_binding, cancelled=request.cancelled.is_set)
        except InterruptedError as error:
            raise BridgeError("CANCELLED", "Inspection cancelled; no inventory published") from error
        except ValueError as error:
            message = str(error)
            code = ("AXIS_ACCESS_UNSUPPORTED" if message.startswith("UNSUPPORTED_") else
                    "AXIS_SUPPORT_ACKNOWLEDGEMENT_REQUIRED" if "estimated-support acknowledgement" in message else
                    "AXIS_SUPPORT_UNAVAILABLE" if "BRAIN_MASK_" in message or "Reviewed brain support" in message else
                    "AXIS_BINDING_CHANGED" if "Stale axis inspection binding" in message else
                    "CASE_VERSION_MISMATCH" if "Stale source" in message else "AXIS_INSPECTION_REJECTED")
            raise BridgeError(code, message) from error
        except RuntimeError as error:
            raise BridgeError("AXIS_INSPECTION_INTEGRITY_FAILED", str(error)) from error
        report = snapshot.to_dict()
        binding, inventory = report.get("binding", {}), report.get("inventory", {})
        _require_axis_output_binding(binding, case=entry.case, access=access,
                                     preset=preset, expected_binding=expected_binding)
        actions = report.get("actions", [])
        batch = inventory.get("batch", {})
        accounting = report.get("accounting", {})
        ids = [action.get("action_id") for action in actions]
        if (report.get("version") != "native-axis-inspection-v1" or report.get("role") != "inspection"
                or report.get("inventory_complete") is not True or inventory.get("status") != "complete"
                or batch.get("unsupported_reason") is not None
                or report.get("status") not in {"ready", "no_actionable_moves"}
                or ids != ["STOP", *inventory.get("certified_action_ids", [])]
                or len(set(ids)) != len(ids) or report.get("legal_non_stop_actions") != len(ids) - 1
                or (report["status"] == "ready") != (len(ids) > 1)
                or batch.get("slot_count") != 13 * len(tools)
                or len(batch.get("ledger", [])) != batch.get("slot_count")
                or len(inventory.get("attempts", [])) > 52
                or any(row.get("status") != "complete" for row in inventory.get("attempts", []))
                or binding.get("case_hash") != args["caseHash"] or binding.get("planning_hash") != planning_hash
                or binding.get("tools") != [asdict(tool) for tool in tools]
                or report.get("candidate_eligible") is not False or report.get("removal_authorized") is not False
                or report.get("clinical_deficit_probability", "missing") is not None
                or any(type(accounting.get(key)) is not int or accounting[key] != 0 for key in
                       ("gradient_steps", "executed_transitions", "native_commits"))
                or type(accounting.get("simulated_removed_volume_mm3")) not in {int, float}
                or accounting["simulated_removed_volume_mm3"] != 0.
                or report.get("inspection_hash") != content_hash({k: v for k, v in report.items() if k != "inspection_hash"})
                or binding.get("binding_hash") != content_hash({k: v for k, v in binding.items() if k != "binding_hash"})):
            raise BridgeError("AXIS_INCOMPLETE_INSPECTION", "Inspection is incomplete or violates its read-only contract")
        request.check()
        if self._get_case(args["caseHash"]) is not entry or self._route_config(entry, route_id) != config:
            raise BridgeError("ROUTE_VERSION_MISMATCH", "Selected source window changed during inspection")
        result = {"schemaVersion": 1, "caseHash": args["caseHash"], "planningHash": planning_hash,
            "routeId": route_id, "routePlanningModelHash": route_model,
            "accessSource": "selected_route_window_only", "anchorWindowRas": anchor,
            "anchorWindowNormalization": {"normalAbsoluteTolerance": normalization_atol,
                                           "normalMaximumDifference": normalization_delta},
            "requestedToolIds": [tool.tool_id for tool in tools], "inspection": report}
        _require_json_budget(result, MAX_AXIS_INSPECTION_RESULT_BYTES, "AXIS_RESULT_SIZE_LIMIT",
                             "Complete inspection exceeds the response limit; no partial inventory published")
        request.check()
        progress(1., "Complete initial path inventory inspected; no actions executed")
        request.check()
        return result

    @staticmethod
    def _report_summary(manifest: dict, report: dict | None = None) -> dict:
        summary = {key: manifest[key] for key in ("runId", "caseHash", "planningHash", "createdAt", "status", "config")}
        summary["clinicalDeficitProbability"] = None
        summary["clinicalRiskReason"] = "no_validated_clinical_outcome_model"
        summary["evaluationSealed"] = manifest.get("evaluationSealed", False)
        summary["functionalEvaluationStatus"] = manifest.get("functionalEvaluationStatus", "not_evaluated")
        if manifest.get("lastResumeAttempt") is not None:
            summary["lastResumeAttempt"] = manifest["lastResumeAttempt"]
        if report is not None:
            training = {key: value for key, value in report.items() if key not in {"replay", "output_dir", "native_certificate"}}
            replay = report.get("replay")
            if replay is not None:
                training["replay"] = {key: replay[key] for key in ("role", "case_hash", "decision_model_hash", "checkpoint_hash", "artifact_hash", "shape", "affine", "final_evaluation", "scope")}
                training["replay"].update(stepCount=len(replay["metrics"]["history"]),
                    metrics={key: value for key, value in replay["metrics"].items() if key != "history"},
                    native_certificate=replay["native_certificate"])
                if replay.get("functional_assessment") is not None:
                    training["replay"]["functional_assessment"] = replay["functional_assessment"]
            else:
                training["replay"] = None
            summary["training"] = training
        return summary

    def _saved_report(self, case: CaseData, run_id: str, request: _Request) -> tuple[Path, dict, dict]:
        directory, manifest = self._read_run(case, run_id)
        path = directory / "native-refinement.json"
        if not path.is_file() or path.stat().st_size > MAX_RUN_JSON_BYTES:
            raise BridgeError("REPLAY_UNAVAILABLE", "This run has no completed selection report")
        contents = path.read_bytes()
        if hashlib.sha256(contents).hexdigest() != manifest.get("reportSha256"):
            raise BridgeError("RUN_INTEGRITY_FAILED", "Saved training report changed after completion")
        if run_id in self.run_reports:
            self.run_reports.move_to_end(run_id)
            report = thaw_json(self.run_reports[run_id])
            self._require_selected_replay(directory, report)
            return directory, manifest, report
        report = json.loads(contents)
        if report.get("case_hash") != case.semantic_hash or report.get("final_evaluation") is not False:
            raise BridgeError("CASE_VERSION_MISMATCH", "Saved report has an invalid case or partition")
        replay = report.get("replay")
        if replay is not None:
            self._require_selected_replay(directory, report)
            from .native_refinement import recheck_native_replay
            from .learning import load_policy, policy_hash
            request.check()
            if policy_hash(load_policy(directory / "checkpoint.pt")) != replay.get("checkpoint_hash"):
                raise BridgeError("RUN_INTEGRITY_FAILED", "Selected replay does not match the saved policy")
            report["replay"] = recheck_native_replay(case, replay, cancelled=request.cancelled.is_set,
                                                    **self._run_options(manifest["config"], case))
        self.run_reports[run_id] = freeze_json(json.loads(self._json_bytes(report)))
        while len(self.run_reports) > 4:
            self.run_reports.popitem(last=False)
        return directory, manifest, report

    @staticmethod
    def _require_selected_replay(directory: Path, report: dict) -> None:
        if report.get("replay") is None:
            return
        from .native_refinement import require_completed_selection_replay
        try:
            contract = json.loads((directory / "contract.json").read_text())
            require_completed_selection_replay(report, contract)
        except (ValueError, OSError, TypeError) as error:
            raise BridgeError("REPLAY_UNAVAILABLE", "This checkpoint has no completed matching selection panel") from error

    @historical_only("RECORDED_EXPERIENCE_REQUIRED")
    def _train_patient(self, args: dict, request: _Request, progress: Callable) -> dict:
        _keys(args, {"caseHash", "budgetSeconds", "seed", "routeId", "resumeRunId"})
        entry = self._get_case(args.get("caseHash"))
        if self.run_dir is None:
            raise BridgeError("RUN_STORAGE_REQUIRED", "Configure a persistent local run directory before training")
        budget, seed = args.get("budgetSeconds", 30), args.get("seed", 0)
        if type(budget) not in (int, float) or not math.isfinite(budget) or not 5 <= budget <= 120:
            raise BridgeError("INVALID_ARGUMENT", "Training budget must be between 5 and 120 seconds")
        if type(seed) is not int or not 0 <= seed < 2 ** 31:
            raise BridgeError("INVALID_ARGUMENT", "seed must be a nonnegative 31-bit integer")
        resume = args.get("resumeRunId") is not None
        if resume:
            directory, manifest = self._read_run(entry.case, args["resumeRunId"])
            if manifest.get("evaluationSealed") or (directory / "native-functional-freeze.json").exists():
                raise BridgeError("RUN_EVALUATION_SEALED", "Independent evaluation has sealed this candidate. Resume its evaluation or inspect the frozen result; optimizer training cannot resume after evaluation worlds are revealed.")
            if manifest.get("checkpointSha256") is None or manifest.get("contractSha256") is None:
                raise BridgeError("RUN_NOT_RESUMABLE", "Run ended before a checkpoint could be integrity-checked; start a new run")
            for name in ("budgetSeconds", "seed", "routeId"):
                if name in args and args[name] != manifest["config"].get(name):
                    raise BridgeError("RESUME_CONTRACT_CHANGED", "Resume retains the original budget, seed, and access geometry")
        else:
            if sum(child.is_dir() for child in self.run_dir.iterdir()) >= 256:
                raise BridgeError("RUN_STORAGE_LIMIT", "Local run limit reached; archive old runs before starting another")
            config = {"budgetSeconds": float(budget), "seed": seed, **self._route_config(entry, args.get("routeId"))}
            run_id = str(uuid.uuid4())
            directory = self._run_path(run_id)
            directory.mkdir(mode=0o700)
            manifest = {"schema": 1, "runId": run_id, "caseHash": entry.case.semantic_hash,
                        "planningHash": entry.case.planning_hash, "createdAt": time.time(), "status": "preparing", "config": config}
        original_manifest = dict(manifest)
        config = manifest["config"]
        manifest["status"] = "running"
        manifest.pop("reportSha256", None)
        manifest.pop("replayStatus", None)
        self.run_reports.pop(manifest["runId"], None)
        self._write_run(directory, manifest)
        def training_progress(snapshot: dict) -> None:
            # The learner emits progress after atomically saving a checkpoint.
            # Sign that exact checkpoint so an interrupted process can resume
            # only from counters, optimizer state and weights we actually saw.
            manifest["checkpointSha256"] = hashlib.sha256((directory / "checkpoint.pt").read_bytes()).hexdigest()
            manifest["contractSha256"] = hashlib.sha256((directory / "contract.json").read_bytes()).hexdigest()
            manifest["nativeRequestSha256"] = hashlib.sha256((directory / "native-request.json").read_bytes()).hexdigest()
            self._write_run(directory, manifest)
            if not request.cancelled.is_set():
                fraction = min(.9, float(snapshot.get("elapsed_seconds", 0)) / config["budgetSeconds"])
                progress(fraction, "Updating and selecting patient-specific policy", {"runId": manifest["runId"], "phase": "training", "metrics": snapshot})
        try:
            progress(0., "Preparing native patient simulation", {"runId": manifest["runId"], "phase": "preparing"})
            from .native_refinement import run_native_refinement
            report = run_native_refinement(entry.case, directory, budget_seconds=config["budgetSeconds"], seed=config["seed"],
                resume=resume, cancelled=request.cancelled.is_set, progress=training_progress,
                **self._run_options(config, entry.case))
            manifest["status"] = "cancelled" if request.cancelled.is_set() else report["status"]
            report_path = directory / "native-refinement.json"
            report_bytes = report_path.read_bytes()
            report = json.loads(report_bytes)
            self._require_selected_replay(directory, report)
            manifest["reportSha256"] = hashlib.sha256(report_bytes).hexdigest()
            if report["status"] != "no_actionable_moves":
                manifest["checkpointSha256"] = hashlib.sha256((directory / "checkpoint.pt").read_bytes()).hexdigest()
                manifest["contractSha256"] = hashlib.sha256((directory / "contract.json").read_bytes()).hexdigest()
            manifest["nativeRequestSha256"] = hashlib.sha256((directory / "native-request.json").read_bytes()).hexdigest()
            manifest["replayStatus"] = report.get("replay_status")
            self._write_run(directory, manifest)
            request.begin_commit()
            self.run_reports[manifest["runId"]] = freeze_json(report)
            while len(self.run_reports) > 4:
                self.run_reports.popitem(last=False)
            return self._report_summary(manifest, report)
        except Exception as error:
            if resume and self._persisted_run_matches(directory, original_manifest):
                original_manifest["lastResumeAttempt"] = {"status": "cancelled" if request.cancelled.is_set() else "failed",
                    "reason": str(error)[:1000], "at": time.time()}
                self._write_run(directory, original_manifest)
                raise
            manifest["status"] = "cancelled" if request.cancelled.is_set() else "failed"
            manifest["failure"] = str(error)[:1000]
            checkpoint = directory / "checkpoint.pt"
            if checkpoint.is_file() and not checkpoint.is_symlink() and checkpoint.stat().st_size <= MAX_RUN_JSON_BYTES:
                manifest["checkpointSha256"] = hashlib.sha256(checkpoint.read_bytes()).hexdigest()
            contract = directory / "contract.json"
            if contract.is_file() and not contract.is_symlink() and contract.stat().st_size <= MAX_RUN_JSON_BYTES:
                manifest["contractSha256"] = hashlib.sha256(contract.read_bytes()).hexdigest()
            native_request = directory / "native-request.json"
            if native_request.is_file() and not native_request.is_symlink() and native_request.stat().st_size <= MAX_RUN_JSON_BYTES:
                manifest["nativeRequestSha256"] = hashlib.sha256(native_request.read_bytes()).hexdigest()
            self._write_run(directory, manifest)
            raise

    def execute(self, operation: str, args: dict, request: _Request, progress: Callable[[float, str], None]) -> Any:
        if (self.__dict__.get('surgical_pending_commit') is not None or self.__dict__.get('surgical_live_view') is not None
                or self.__dict__.get('surgical_step_identity') is not None):
            # A deferred interactive practice step is written to the archive before anything else reads it, and
            # any request other than another step drops the live view base and the reused step identity.
            from .surgical_bridge import flush_before
            flush_before(self, operation, args)
        if operation.startswith('anatomy'):
            from .anatomy_bridge import dispatch
            return dispatch(self, operation, args, request, progress)
        request.check()
        if operation in SURGICAL_OPERATIONS:
            from .surgical_bridge import dispatch
            return dispatch(self, operation, args, request, progress)
        if operation in REHEARSAL_OPERATIONS:
            from .rehearsal_bridge import dispatch
            return dispatch(self, operation, args, request, progress)
        if operation in {'generateRoutes','generateNativeRoutes','inspectRefinement','inspectAxisPlanning',
                         'trainPatient','nativeTraining','evaluateCandidate','replayTraining','exportCandidate'}:
            entry = self.cases.get(args.get('caseHash'))
            if entry is not None and ('nativeStudyReplay' in entry.artifacts or
                    'practiceEpisodes' in (entry.artifacts.get('surgical_toolbox') or {})):
                raise BridgeError('STUDY_REPLAY_ONLY', 'Use the recorded branch for this study. New planning requires a qualified source.')
            if entry is not None and entry.case.metadata.get('anatomy_workbench_only'):
                raise BridgeError('ANATOMY_ONLY_CASE', 'This case is an anatomical inspection workspace. Its layers are not surgical targets or validated simulation anatomy.')
        if operation in LEGACY_OPERATION_EXCLUSIONS:
            raise DataPolicyError(LEGACY_OPERATION_EXCLUSIONS[operation], operation)
        if operation == "inspectObservedLandmarkUpdate":
            from .observed_landmark_replay import ObservedLandmarkReplay, STUDY_ID
            action = args.get("action")
            fields = {"open": {"action", "studyId"},
                      "advance": {"action", "studyId", "expectedStateHash", "phase", "landmarkId"},
                      "reopen": {"action", "studyId", "expectedStateHash", "snapshot"}}
            if not isinstance(action, str) or action not in fields or set(args) != fields[action] or args.get("studyId") != STUDY_ID:
                raise BridgeError("INVALID_ARGUMENT", "Use the fixed observation study and exact open, advance or reopen fields")
            _require_json_budget(args, 16 * 1024, "REQUEST_SIZE_LIMIT", "Observation request exceeds 16 KiB")
            current = self.observed_replay
            if action != "open":
                expected = None if current is None else current.frame()["stateHash"]
                if args["expectedStateHash"] != expected:
                    raise BridgeError("OBSERVED_STATE_STALE", "Observation state changed; retrieve the current frame before updating")
                if action == "advance" and current is None:
                    raise BridgeError("OBSERVED_STATE_UNAVAILABLE", "Open the observation study before advancing")
            # Every operation rechecks the one pinned field, even when cached.
            loaded = ObservedLandmarkReplay.load(self.observed_source_root)
            candidate = loaded if current is None else loaded.reopen(current.snapshot())
            if action == "advance":
                candidate = candidate.advance(args["phase"], args["landmarkId"])
            elif action == "reopen":
                candidate = loaded.reopen(args["snapshot"])
            result = candidate.frame()
            _require_json_budget(result, 32 * 1024, "RESULT_SIZE_LIMIT", "Observation result exceeds 32 KiB")
            request.begin_commit()
            self.observed_replay = candidate
            return result
        if operation == "evaluateDevelopmentEpisodeVascular":
            # Read-only post-seal inspection of a backend-owned generated episode.
            # Renderer arguments never carry an episode, reference or output path.
            if set(args) != {"caseHash", "episodeId"}:
                raise BridgeError("INVALID_ARGUMENT", "Name the current case and generated episode only")
            entry = self._get_case(args["caseHash"])
            episode_id = _string(args["episodeId"], "episodeId", maximum=80)
            envelope = entry.episode
            if envelope is None:
                raise BridgeError("EPISODE_UNAVAILABLE", "Execute or reopen a checked generated episode first")
            if not isinstance(envelope, dict) or set(envelope) != {"episode", "episodeCanonicalJson"}:
                raise BridgeError("EPISODE_BINDING_MISMATCH", "Stored episode envelope is malformed")
            _require_json_budget(envelope, 2 * 1024 * 1024, "EPISODE_SIZE_LIMIT", "Stored episode exceeds 2 MiB")
            episode = envelope["episode"]
            if not isinstance(episode, dict) or episode.get("episodeId") != episode_id:
                raise BridgeError("EPISODE_VERSION_MISMATCH", "Episode changed; select its current version")
            canonical = json.dumps({key: value for key, value in episode.items() if key != "episodeId"},
                                   sort_keys=True, separators=(",", ":"), allow_nan=False)
            if (canonical != envelope["episodeCanonicalJson"]
                    or "sha256:" + hashlib.sha256(canonical.encode()).hexdigest() != episode_id
                    or episode.get("caseHash") != entry.case.semantic_hash
                    or episode.get("evidenceKind") != "generated_software_fixture"
                    or episode.get("patientAdmission") is not False
                    or episode.get("clinicalValidation") is not False):
                raise BridgeError("EPISODE_BINDING_MISMATCH", "Stored generated episode identity changed")
            # The evaluator replays this exact sealed history before reference access.
            # Its fixed wrapper owns the generated-only private reference factory.
            expected_envelope = json.loads(json.dumps(envelope, allow_nan=False))
            from .shared_vascular_evaluation import evaluate_development_episode_vascular
            progress(0.1, "Checking the sealed generated history before reference evaluation")
            request.check()
            with tempfile.TemporaryDirectory(prefix="resectionlab-generated-vascular-") as directory:
                evaluation = evaluate_development_episode_vascular(
                    episode=json.loads(json.dumps(expected_envelope["episode"], allow_nan=False)),
                    output_directory=Path(directory).resolve() / "evaluation", cancelled=request.cancelled.is_set)
                request.check()
                if (self.cases.get(args["caseHash"]) is not entry or entry.episode != expected_envelope
                        or entry.case.semantic_hash != args["caseHash"]):
                    raise BridgeError("EPISODE_VERSION_MISMATCH", "Episode changed during reference evaluation")
                _require_development_vascular_result(evaluation, expected_envelope["episode"])
                evaluation_canonical = json.dumps({key: value for key, value in evaluation.items() if key != "evaluationId"},
                                                  sort_keys=True, separators=(",", ":"), allow_nan=False)
                if "sha256:" + hashlib.sha256(evaluation_canonical.encode()).hexdigest() != evaluation["evaluationId"]:
                    raise BridgeError("VASCULAR_RESULT_MISMATCH", "Encounter result identity changed")
                result = {"caseHash": entry.case.semantic_hash, "evaluation": evaluation,
                          "evaluationCanonicalJson": evaluation_canonical}
                _require_json_budget(result, 512 * 1024, "VASCULAR_RESULT_SIZE_LIMIT", "Encounter result exceeds 512 KiB")
            # UI result is transient. The evaluator's direct API accepts a fresh
            # retained evidence directory for root's reproducible experiments.
            request.check()
            return result
        if operation == "inspectDevelopmentEpisodeComparison":
            # Read-only companion of the current live RL256 run. The renderer
            # supplies only two identities, never actions, pair bytes or paths.
            if set(args) != {"caseHash", "episodeId"}:
                raise BridgeError("INVALID_ARGUMENT", "Name the current generated actor episode only")
            entry = self._get_case(args["caseHash"])
            episode_id = _string(args["episodeId"], "episodeId", maximum=80)
            envelope = entry.episode
            frozen_pair = entry.comparison_pair
            if (envelope is None or frozen_pair is None or
                    entry.comparison_actor_episode_id != episode_id):
                raise BridgeError("COMPARISON_UNAVAILABLE", "A live matched pair is unavailable after reopen or case change")
            if not isinstance(envelope, dict) or set(envelope) != {"episode", "episodeCanonicalJson"}:
                raise BridgeError("EPISODE_BINDING_MISMATCH", "Stored actor episode is malformed")
            actor_episode = envelope["episode"]
            canonical = json.dumps({key: value for key, value in actor_episode.items() if key != "episodeId"},
                                   sort_keys=True, separators=(",", ":"), allow_nan=False)
            if (actor_episode.get("episodeId") != episode_id or canonical != envelope["episodeCanonicalJson"] or
                    "sha256:" + hashlib.sha256(canonical.encode()).hexdigest() != episode_id or
                    actor_episode.get("caseHash") != entry.case.semantic_hash or
                    actor_episode.get("selector") != "RL256_ASPIRATION_TRANSFER"):
                raise BridgeError("EPISODE_BINDING_MISMATCH", "Stored actor identity changed")
            _require_json_budget(envelope, 2 * 1024 * 1024, "EPISODE_SIZE_LIMIT", "Stored episode exceeds 2 MiB")
            expected_envelope = json.loads(json.dumps(envelope, allow_nan=False))
            pair = thaw_json(frozen_pair)
            from .shared_transfer_comparison import execute_transfer_search_companion_from_pair
            progress(0.1, "Replaying the matched projected SEARCH branch")
            request.check()
            case, companion = execute_transfer_search_companion_from_pair(
                pair, expected_envelope["episode"], cancelled=request.cancelled.is_set)
            request.check()
            if (self.cases.get(args["caseHash"]) is not entry or
                    entry.episode != expected_envelope or entry.comparison_pair is not frozen_pair or
                    entry.comparison_actor_episode_id != episode_id or
                    case.semantic_hash != entry.case.semantic_hash):
                raise BridgeError("EPISODE_VERSION_MISMATCH", "Actor or matched pair changed during inspection")
            actor = expected_envelope["episode"]
            projected_actor = pair["actor"]["projection_trace"][0]["projected_observation_hash"]
            projected_search = pair["search"]["projection_trace"][0]["projected_observation_hash"]
            if (projected_actor != projected_search or
                    companion["initialStateId"] != actor["initialStateId"] or
                    companion["sourceHash"] != actor["sourceHash"] or
                    companion["decisionModelHash"] != actor["decisionModelHash"] or
                    companion["tools"] != actor["tools"] or companion["access"] != actor["access"] or
                    companion["planning"]["pairSeal"] != pair["seal"] or
                    companion["planning"]["matchedActorEpisodeId"] != episode_id or
                    companion["planning"]["projectionHash"] != pair["projection_hash"] or
                    companion["planning"]["learnedPolicyExecuted"] is not False):
                raise BridgeError("COMPARISON_BINDING_MISMATCH", "Matched SEARCH changed source or action inventory")
            companion_canonical = json.dumps({key: value for key, value in companion.items() if key != "episodeId"},
                                             sort_keys=True, separators=(",", ":"), allow_nan=False)
            if "sha256:" + hashlib.sha256(companion_canonical.encode()).hexdigest() != companion["episodeId"]:
                raise BridgeError("COMPARISON_BINDING_MISMATCH", "Matched SEARCH episode identity changed")
            result = {"caseHash": entry.case.semantic_hash, "actorEpisodeId": episode_id,
                "actorStrategySeal": actor["planning"]["strategySeal"], "pairSeal": pair["seal"],
                "projectionHash": pair["projection_hash"],
                "initialProjectedObservationHash": projected_actor,
                "companion": {"episode": companion, "episodeCanonicalJson": companion_canonical}}
            _require_json_budget(result, 2 * 1024 * 1024, "COMPARISON_RESULT_SIZE_LIMIT",
                                 "Matched SEARCH result exceeds 2 MiB")
            return result
        if operation == "publicContactFamilyAvailability":
            if args:
                raise BridgeError("INVALID_ARGUMENT", "The generated contact-family catalog takes no arguments")
            from .contact_family_desktop_bridge import public_contact_family_availability
            return public_contact_family_availability()
        if operation == "executePublicContactFamilyEpisode":
            from .public_contact_family import FAMILY_VERSION as CONTACT_FAMILY_VERSION
            if (set(args) != {"fixture", "layoutId", "goalId", "selector"} or
                    args.get("fixture") != CONTACT_FAMILY_VERSION or
                    type(args.get("layoutId")) is not str or
                    args.get("goalId") not in ("surface", "deep") or
                    args.get("selector") not in ("STOP", "SEARCH", "IL", "RL", "IL_TRAIN_REFIT")):
                raise BridgeError("INVALID_ARGUMENT", "Choose a fixed generated family layout, goal and method")
            from .contact_family_desktop_bridge import execute_public_contact_family_episode
            from .contact_family_desktop_release import ContactReleaseUnavailable
            progress(0.1, "Executing the generated family public goal")
            parent = self.run_dir if self.run_dir is not None else self.transfers.root
            attempts = parent / "generated-contact-family-attempts"
            attempts.mkdir(parents=True, exist_ok=True)
            try:
                response = execute_public_contact_family_episode(attempts_root=attempts,
                    layout_id=args["layoutId"], goal_id=args["goalId"],
                    selector=args["selector"], cancelled=request.cancelled.is_set)
            except ContactReleaseUnavailable as error:
                raise BridgeError("CONTACT_LEARNED_UNAVAILABLE", str(error)) from error
            request.check()
            case, episode = response["case"], response["episode"]
            if (episode.get("schema") != "resectionlab.shared-native-contact-learning-episode.v3" or
                    episode.get("taskKind") != "generated_family_public_retained_surface_contact" or
                    episode.get("fixture") != args["fixture"] or
                    episode.get("layoutId") != args["layoutId"] or
                    episode.get("publicGoal", {}).get("goalId") != args["goalId"] or
                    episode.get("selector") != ("IL" if args["selector"] == "IL_TRAIN_REFIT" else args["selector"]) or
                    (args["selector"] == "IL_TRAIN_REFIT" and (response.get("policyVariant") != "IL_TRAIN_REFIT" or episode.get("splitRole") != "TRAIN")) or
                    (args["selector"] != "IL_TRAIN_REFIT" and "policyVariant" in response) or
                    episode.get("splitRole") not in ("TRAIN", "SELECT") or
                    episode.get("caseHash") != case.semantic_hash or
                    episode.get("patientAdmission") is not False or
                    episode.get("clinicalValidation") is not False):
                raise BridgeError("EPISODE_BINDING_MISMATCH", "Contact-family case or role changed")
            _require_json_budget(episode, 2 * 1024 * 1024, "EPISODE_SIZE_LIMIT",
                                 "Generated family episode exceeds 2 MiB")
            progress(0.9, "Publishing checked generated family replay")
            installed = self._install_case(case, {}, request, transient_public_contact=True)
            entry = self.cases[case.semantic_hash]
            if (entry.episode is not None or entry.comparison_pair is not None or
                    entry.episode_selection is not None or not entry.public_surface_contact_active or
                    "workspaceSession" in installed):
                raise BridgeError("EPISODE_BINDING_MISMATCH", "An old episode survived the family install")
            public = {"case": installed, "episode": episode,
                      "episodeCanonicalJson": response["episodeCanonicalJson"]}
            if "executionProvenance" in response:
                public["executionProvenance"] = response["executionProvenance"]
            if "policyVariant" in response:
                public["policyVariant"] = response["policyVariant"]
            return public
        if operation == "executePersistentPassiveEpisode":
            if (set(args) != {"fixture", "paired"} or
                    args.get("fixture") != "generated-persistent-passive-v1" or
                    args.get("paired") is not True):
                raise BridgeError("INVALID_ARGUMENT", "Choose the fixed paired generated passive episode")
            from .passive_desktop_transport import execute_persistent_passive_episode
            progress(0.1, "Executing the fixed generated passive tool episode")
            response = execute_persistent_passive_episode(
                paired=True, inspection_status="unresolved", cancelled=request.cancelled.is_set)
            request.check()
            case, episode = response["case"], response["episode"]
            if (episode.get("schema") != "resectionlab.generated-persistent-passive-episode.v1" or
                    episode.get("sourceHash") != response["sourceBinding"]["sourceHash"] or
                    episode.get("decisionModelHash") != response["sourceBinding"]["decisionModelHash"] or
                    response["sourceBinding"]["caseHash"] != case.semantic_hash or
                    episode.get("actions") != ["PASSIVE_MOVE", "ACQUIRE_GENERATED_STATUS",
                                               "PASSIVE_WITHDRAW", "PASSIVE_WITHDRAW_STATIONARY", "STOP"]):
                raise BridgeError("EPISODE_BINDING_MISMATCH", "Passive replay differs from the fixed source")
            _require_json_budget(episode, 2 * 1024 * 1024, "EPISODE_SIZE_LIMIT",
                                 "Generated passive episode exceeds 2 MiB")
            installed = self._install_case(case, {}, request)
            entry = self.cases[case.semantic_hash]
            entry.episode = json.loads(json.dumps({key: response[key] for key in
                ("episode", "episodeCanonicalJson", "sourceBinding")}, allow_nan=False))
            entry.episode_selection = {"episodeId": episode["episodeId"],
                                       "frameIndex": 0, "visible": True}
            return {"case": installed, **{key: response[key] for key in
                    ("episode", "episodeCanonicalJson", "sourceBinding")}}
        if operation == "executePublicSurfaceContactEpisode":
            # A distinct generated public goal on the same native engine and
            # frame exporter. Do not admit an old aspiration checkpoint here.
            if (set(args) != {"fixture", "goalId", "selector"} or
                    args.get("fixture") != "generated-public-surface-contact-v1" or
                    args.get("goalId") not in ("near", "costly") or
                    args.get("selector") not in ("scripted", "SEARCH")):
                raise BridgeError("INVALID_ARGUMENT", "Choose the fixed public goal and scripted or SEARCH")
            from .surface_contact_episode import execute_surface_contact_episode, episode_envelope
            progress(0.1, "Executing the generated public contact objective")
            case, episode = execute_surface_contact_episode(
                selector=args["selector"], goal_id=args["goalId"], cancelled=request.cancelled.is_set)
            request.check()
            if (episode.get("schema") != "resectionlab.shared-native-development-episode.v2" or
                    episode.get("taskKind") != "public_retained_surface_contact" or
                    episode.get("fixture") != args["fixture"] or
                    episode.get("selector") != args["selector"] or
                    episode.get("publicGoal", {}).get("goalId") != args["goalId"] or
                    episode.get("caseHash") != case.semantic_hash or
                    episode.get("patientAdmission") is not False or
                    episode.get("clinicalValidation") is not False or
                    episode.get("evidenceKind") != "generated_software_fixture" or
                    episode.get("planning", {}).get("learnedPolicyExecuted") is not False or
                    episode.get("planning", {}).get("referenceScoringPerformed") is not False or
                    episode.get("taskContract", {}).get("learnedPolicySupported") is not False):
                raise BridgeError("EPISODE_BINDING_MISMATCH", "Public contact objective or native case changed")
            _require_json_budget(episode, 2 * 1024 * 1024, "EPISODE_SIZE_LIMIT",
                                 "Generated contact episode exceeds 2 MiB")
            envelope = episode_envelope(episode)
            progress(0.9, "Publishing checked public goal and native replay")
            installed = self._install_case(case, {}, request, transient_public_contact=True)
            entry = self.cases[case.semantic_hash]
            if (entry.episode is not None or entry.comparison_pair is not None or
                    entry.episode_selection is not None or not entry.public_surface_contact_active or
                    "workspaceSession" in installed):
                raise BridgeError("EPISODE_BINDING_MISMATCH", "An old episode survived the public goal install")
            return {"case": installed, **envelope}
        if operation == "executeDevelopmentEpisode":
            # Explicitly authorized generated development path. The legacy
            # createSyntheticCase policy exclusion remains unchanged above.
            _keys(args, {"fixture", "selector"})
            if (set(args) != {"fixture", "selector"} or args.get("fixture") != "generated-sequential-v1"
                    or args.get("selector") not in ("scripted", "SEARCH", "RL256_ASPIRATION_TRANSFER")):
                raise BridgeError("INVALID_ARGUMENT", "Choose the fixed generated episode and selector")
            from .development_episode import execute_development_episode
            progress(0.1, "Executing the generated multistep software fixture")
            authorship = None
            comparison_pair = None
            if args["selector"] == "RL256_ASPIRATION_TRANSFER":
                supervisor_path = Path(__file__).with_name("legacy_transfer_supervisor.py")
                if (supervisor_path.is_symlink() or not supervisor_path.is_file() or
                        supervisor_path.stat().st_size > 128 * 1024):
                    raise BridgeError("EPISODE_SOURCE_MISMATCH", "Bound trained-transfer controller changed")
                with supervisor_path.open("rb") as source:
                    supervisor_bytes = source.read(128 * 1024 + 1)
                if hashlib.sha256(supervisor_bytes).hexdigest() != TRANSFER_SUPERVISOR_SHA256:
                    raise BridgeError("EPISODE_SOURCE_MISMATCH", "Bound trained-transfer controller changed")
                # Execute the checked source bytes directly; a prior valid .pyc
                # must not substitute different controller code after hashing.
                supervisor = ModuleType("fixed_reviewed_transfer_supervisor")
                supervisor.__file__ = str(supervisor_path)
                exec(compile(supervisor_bytes, str(supervisor_path), "exec"), supervisor.__dict__)
                run_attempt = supervisor.run_attempt
                from .legacy_transfer_episode import execute_transfer_episode_from_pair, transfer_authorship
                parent = self.run_dir if self.run_dir is not None else self.transfers.root
                attempts = parent / "generated-transfer-attempts"
                attempts.mkdir(parents=True, exist_ok=True)
                result = run_attempt(attempts / ("rl256-" + uuid.uuid4().hex),
                                     cancelled=request.cancelled.is_set)
                request.check()
                case, episode = execute_transfer_episode_from_pair(result["pair"],
                    cancelled=request.cancelled.is_set)
                if (episode != result["episode"] or case.semantic_hash != result["caseHash"] or
                        result["episodeAuthorship"] != transfer_authorship(episode, live_backend_run=True)):
                    raise BridgeError("EPISODE_BINDING_MISMATCH", "Owned actor result differs from native replay")
                authorship = result["episodeAuthorship"]
                comparison_pair = freeze_json(result["pair"])
            else:
                case, episode = execute_development_episode(selector=args["selector"], cancelled=request.cancelled.is_set)
            request.check()
            if (episode.get("caseHash") != case.semantic_hash or episode.get("patientAdmission") is not False
                    or episode.get("clinicalValidation") is not False or episode.get("evidenceKind") != "generated_software_fixture"):
                raise BridgeError("EPISODE_BINDING_MISMATCH", "Generated episode differs from its display case")
            _require_json_budget(episode, 2 * 1024 * 1024, "EPISODE_SIZE_LIMIT", "Generated episode exceeds 2 MiB")
            progress(0.9, "Publishing checked native history and source-grid transfers")
            canonical = json.dumps({key: value for key, value in episode.items() if key != "episodeId"},
                                   sort_keys=True, separators=(",", ":"), allow_nan=False)
            if "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest() != episode.get("episodeId"):
                raise BridgeError("EPISODE_DIGEST_MISMATCH", "Generated episode identity changed before publication")
            installed=self._install_case(case, {}, request)
            entry=self.cases[case.semantic_hash]
            entry.episode=json.loads(json.dumps({'episode':episode,'episodeCanonicalJson':canonical}))
            entry.episode_selection={'episodeId':episode['episodeId'],'frameIndex':0,'visible':True}
            entry.comparison_pair=comparison_pair
            entry.comparison_actor_episode_id=episode['episodeId'] if comparison_pair is not None else None
            if entry.imaging_state is not None:
                entry.imaging_state={**entry.imaging_state,'selectedSeriesId':None}
            entry.workspace_hash=None
            response={"case": {**installed,**self._workspace_payload(entry)}, "episode": episode, "episodeCanonicalJson": canonical}
            if authorship is not None:
                response["episodeAuthorship"]=authorship
            return response
        if operation == "createSyntheticCase":
            _keys(args, {"shape"})
            shape = args.get("shape", [64, 64, 64])
            if not isinstance(shape, list) or len(shape) != 3 or any(type(item) is not int or not 24 <= item <= 128 for item in shape):
                raise BridgeError("INVALID_ARGUMENT", "Synthetic shape needs three integers between 24 and 128")
            progress(0.1, "Creating the synthetic geometry fixture")
            return self._install_case(create_synthetic_case(tuple(shape)), {}, request)
        if operation == "loadCase":
            _keys(args, {"path", "preparedRehearsalSource"})
            path = _path(args.get("path"), kind="case")
            progress(0.1, "Checking saved imaging and source versions")
            from .workspace_bundle import load_workspace
            case,artifacts,saved=load_workspace(path,cancelled=request.cancelled.is_set)
            request.check()
            from .anatomy_preparation import PREPARED_SOURCE, prepared_source_location, recover_prepared_source
            reference = args.get(PREPARED_SOURCE, artifacts.get(PREPARED_SOURCE))
            location = prepared_source_location(reference)
            if location is None or not location[0].is_dir():
                try:
                    nearby = recover_prepared_source(case, path)
                except (ValueError, OSError):
                    nearby = None
                if nearby is not None and (location is None or nearby["sha256"] == reference["sha256"]):
                    reference = nearby
            if prepared_source_location(reference) is not None:
                artifacts[PREPARED_SOURCE] = reference
            else:
                artifacts.pop(PREPARED_SOURCE, None)
            if 'nativeStudyReplay' in artifacts:
                from .surgical_study_replay import validate_saved_binding
                validate_saved_binding(case, artifacts)
            if saved is None:
                saved={'sources':[],'imagingState':None,'episode':None,'selection':None,'sessionHash':None}
            return self._install_case(case, artifacts, request,workspace=saved)
        if operation == "importDiagnosticLayer":
            from .workspace_diagnostic import import_diagnostic_layer
            return import_diagnostic_layer(self, args, request, progress)
        if operation == "importDisplaySeries":
            from .workspace_imaging import import_display_series
            return import_display_series(self, args, request, progress)
        if operation == "importNifti":
            _keys(args, {"structuralPath", "tumorMaskPath", "brainMaskPath", "caseId", "labelMap"})
            structural = _path(args.get("structuralPath"), kind="NIfTI")
            tumor = None if args.get("tumorMaskPath") is None else _path(args["tumorMaskPath"], kind="NIfTI")
            brain = None if args.get("brainMaskPath") is None else _path(args["brainMaskPath"], kind="NIfTI")
            case_id = None if args.get("caseId") is None else _string(args["caseId"], "caseId", maximum=256)
            label_map = args.get("labelMap")
            if label_map is not None:
                if not isinstance(label_map, dict) or len(label_map) > 32:
                    raise BridgeError("INVALID_ARGUMENT", "labelMap must have at most 32 labels")
                label_map = {int(_string(key, "label number", maximum=8)): _string(name, "label name", maximum=100) for key, name in label_map.items()}
            # Inspect declared dimensions before any scaled voxel allocation.
            for selected_path in (structural, tumor, brain):
                if selected_path is not None:
                    qc = inspect_nifti(selected_path)
                    count = math.prod(qc["shape"])
                    if count * 4 > MAX_ARRAY_BYTES:
                        raise BridgeError("ARRAY_SIZE_LIMIT", "NIfTI dimensions exceed the desktop import limit")
            if tumor is not None:
                import nibabel as nib
                annotation = nib.load(tumor)
                unique = set()
                for z in range(0, annotation.shape[2], 8):
                    request.check()
                    block = np.asarray(annotation.dataobj[:, :, z:z + 8])
                    if not np.all(np.isfinite(block)) or np.any(block < 0) or np.any(block != np.floor(block)):
                        raise BridgeError("INVALID_ANNOTATION", "Target annotation must contain finite nonnegative integer labels")
                    unique.update(np.unique(block).tolist())
                    if sum(value > 0 for value in unique) > 32:
                        raise BridgeError("LABEL_COUNT_LIMIT", "Annotation has more than 32 labels or fractional values; use a reviewed annotation importer")
                count = math.prod(annotation.shape)
                if count * (4 + 2 * sum(value > 0 for value in unique) + (2 if brain else 0)) > MAX_CASE_BYTES:
                    raise BridgeError("CASE_SIZE_LIMIT", "Expanded target masks exceed the desktop cache limit")
            progress(0.1, "Validating NIfTI coordinates and supplied annotations")
            case = load_nifti_case(structural, tumor, case_id=case_id, brain_mask_path=brain, label_map=label_map)
            from .workspace_bundle import OriginalFile,view_state
            originals=tuple(OriginalFile.from_path(path,role=role) for path,role in
                            ((structural,'imaging'),(tumor,'annotation'),(brain,'annotation')) if path is not None)
            return self._install_case(case, {}, request,workspace={
                'sources':[],'imagingState':view_state(case,[]),'episode':None,'selection':None,
                'sessionHash':None,'originals':originals})
        if operation == "inspectEvidence":
            _keys(args, {"caseHash"})
            case = self._get_case(args.get("caseHash")).case
            from .critical_evidence import resolve_critical_evidence
            return {"caseHash": case.semantic_hash, "sourceRefs": [source.to_dict() for source in case.source_refs],
                    "metadata": thaw_json(case.metadata), "unknowns": list(case.unknowns),
                    "patientContext": None if case.context is None else case.context.planning_view(),
                    "structuralEvidence": [item.to_manifest() for item in case.structural_evidence.values()],
                    "criticalEvidence": thaw_json(resolve_critical_evidence(case).receipt),
                    "priorProposals": [item.to_manifest() for _, item in sorted(case.prior_proposals.items())],
                    "clinicalDeficitProbability": None, "clinicalRiskReason": "no_validated_clinical_outcome_model"}
        if operation == "operativeSourceSurfaces":
            # Read-only display surfaces of this exact case version (surgical_source_surfaces); never an engine input.
            _keys(args, {"caseHash", "casePath", "assetPath", "rebuild"})
            entry = self._get_case(args.get("caseHash"))
            paths = {key: Path(_string(args[key], key)).expanduser() for key in ("casePath", "assetPath")
                     if args.get(key) is not None}
            if any(not path.is_absolute() for path in paths.values()):
                raise BridgeError("INVALID_PATH", "File paths must be absolute")
            from .surgical_source_surfaces import bridge_result
            from .anatomy_preparation import PREPARED_SOURCE, prepared_surface_asset
            reference = entry.artifacts.get(PREPARED_SOURCE)
            if reference is not None:
                try:
                    asset = prepared_surface_asset(thaw_json(reference), case_hash=entry.case.semantic_hash,
                                                   rebuild=args.get("rebuild") is True,
                                                   check=request.check, progress=progress)
                except (ValueError, OSError, RuntimeError):
                    asset = None
                result = (bridge_result(entry.case, encode=self.transfers.array, asset_path=asset, check=request.check)
                          if asset is not None else {"caseHash": entry.case.semantic_hash, "status": "unavailable",
                                                     "code": "PREPARED_SURFACES_MISSING",
                                                     "reason": "The saved operative surfaces could not be restored."})
                if result["status"] == "unavailable":
                    result["canRebuild"] = True
            else:
                result = bridge_result(entry.case, encode=self.transfers.array, case_path=paths.get("casePath"),
                                       asset_path=paths.get("assetPath"), check=request.check)
            if reference is None and result.get("code") == "ASSET_NOT_FOUND" and "assetPath" not in paths:
                # A saved state copied away from its asset: try the declared asset folders. The asset is
                # admitted only if it was built for this exact case (read_asset checks case and host hashes).
                for folder in _source_surface_dirs():
                    found = bridge_result(entry.case, encode=self.transfers.array, asset_path=folder / "operative-source-surfaces.npz",
                                          check=request.check)
                    if found.get("status") == "available":
                        result = {**found, "assetFolder": str(folder)}
                        break
            # The renderer reads these arrays after the reply: keep them until the next case install.
            self.source_surface_transfer_paths = tuple(array["path"] for array in (result.get("arrays") or {}).values())
            return result
        if operation == "importStructuralEvidence":
            _keys(args, {"caseHash", "sourceImagePath", "maskPath", "reportPath", "variant"})
            entry = self._get_case(args.get("caseHash"))
            if len(entry.case.structural_evidence) >= 8:
                raise BridgeError("CASE_SIZE_LIMIT", "Structural proposal limit reached")
            source = _path(args.get("sourceImagePath"), kind="NIfTI")
            mask = _path(args.get("maskPath"), kind="NIfTI")
            report = _path(args.get("reportPath"), kind="json")
            if report.stat().st_size > MAX_RUN_JSON_BYTES:
                raise BridgeError("REPORT_SIZE_LIMIT", "Structural extraction report is too large")
            if args.get("variant") not in {"nocsf", "main"}:
                raise BridgeError("INVALID_ARGUMENT", "Select the recorded main or nocsf model variant")
            for selected in (source, mask):
                if math.prod(inspect_nifti(selected)["shape"]) * 4 > MAX_ARRAY_BYTES:
                    raise BridgeError("ARRAY_SIZE_LIMIT", "Structural extraction grid exceeds the desktop limit")
            from .imaging import import_brain_extraction_evidence
            progress(.1, "Checking extraction source, model, output hashes and native frame")
            case = import_brain_extraction_evidence(entry.case, source_image_path=source, mask_path=mask,
                                                    report_path=report, variant=args["variant"])
            return self._install_case(case, thaw_json(entry.artifacts), request)
        if operation == "importPriorProposals":
            _keys(args, {"caseHash", "registrationDirectory", "sourceCacheDirectory", "priorManifestPath",
                         "sourceImagePath", "registrationImagePath", "lesionPath"})
            entry = self._get_case(args.get("caseHash"))
            directory = _directory(args.get("registrationDirectory"))
            cache = _directory(args.get("sourceCacheDirectory"))
            manifest = _path(args.get("priorManifestPath"), kind="json")
            source = _path(args.get("sourceImagePath"), kind="NIfTI")
            registration_image = _path(args.get("registrationImagePath"), kind="NIfTI")
            lesion = _path(args.get("lesionPath"), kind="NIfTI")
            inventory = _path(str(directory / "functional_overlay_inventory.json"), kind="json")
            report = _path(str(directory / "registration_comparison.json"), kind="json")
            if any(path.stat().st_size > 16 * 1024**2 for path in (inventory, report, manifest)):
                raise BridgeError("REPORT_SIZE_LIMIT", "Prior proposal metadata exceeds the local import limit")
            layers = json.loads(inventory.read_text())
            if not isinstance(layers, list) or not 0 < len(layers) <= MAX_PRIOR_PROPOSALS:
                raise BridgeError("CASE_SIZE_LIMIT", "Prior proposal inventory exceeds the desktop layer limit")
            # Reserve the whole requested collection before any resampling. This
            # conservative bound includes already cached alternative proposals.
            if (len(entry.case.prior_proposals) + len(layers) > MAX_PRIOR_PROPOSALS
                    or self._case_array_bytes(entry.case) + len(layers) * (entry.case.mri.size * 5 + 384) > MAX_CASE_BYTES):
                raise BridgeError("CASE_SIZE_LIMIT", "Registered prior arrays exceed the desktop cache limit")
            for selected in (source, registration_image, lesion):
                if math.prod(inspect_nifti(selected)["shape"]) * 4 > MAX_ARRAY_BYTES:
                    raise BridgeError("ARRAY_SIZE_LIMIT", "Prior registration source grid exceeds the desktop limit")
            request.check()
            from .prior_proposals import import_registered_prior_proposals
            progress(.1, "Verifying saved population maps, source anatomy, transforms and atlas coverage")
            case = import_registered_prior_proposals(entry.case, registration_directory=directory,
                source_cache_directory=cache, prior_manifest_path=manifest, source_image_path=source,
                registration_image_path=registration_image, lesion_path=lesion,
                cancelled=request.cancelled.is_set)
            return self._install_case(case, thaw_json(entry.artifacts), request)
        if operation == "generateRoutes":
            _keys(args, {"caseHash", "toolIds", "allowEstimatedSupport", "config"})
            entry = self._get_case(args.get("caseHash"))
            selected = args.get("toolIds", [tool.tool_id for tool in GENERIC_TOOLS])
            if not isinstance(selected, list) or not selected or len(selected) != len(set(selected)) or any(item not in {tool.tool_id for tool in GENERIC_TOOLS} for item in selected):
                raise BridgeError("INVALID_ARGUMENT", "toolIds must select distinct known generic instruments")
            config_data = args.get("config", {})
            if not isinstance(config_data, dict):
                raise BridgeError("INVALID_ARGUMENT", "config must be an object")
            _keys(config_data, {"targetsPerCompartment", "maxWindows"})
            targets, windows = config_data.get("targetsPerCompartment", 3), config_data.get("maxWindows", 3)
            if type(targets) is not int or not 1 <= targets <= 5 or type(windows) is not int or not 1 <= windows <= 3:
                raise BridgeError("INVALID_ARGUMENT", "Route search bounds exceeded")
            if len(entry.case.compartments) * targets * windows * len(selected) > 180:
                raise BridgeError("BUDGET_EXCEEDED", "Route request exceeds the desktop candidate budget")
            support = None
            provenance = None
            if entry.case.brain_mask is None:
                if args.get("allowEstimatedSupport") is not True:
                    raise BridgeError("ACCESS_SUPPORT_REQUIRED", "Review estimated intracranial support or supply a brain mask before generating routes")
                if entry.case.metadata.get("allow_nonzero_mri_access_support") is False or entry.case.metadata.get("structural_coverage") == "full_head":
                    raise BridgeError("FULL_HEAD_SUPPORT_NOT_CORTEX", "Full-head MRI cannot define cortical access; supply a reviewed cerebral mask")
                support = np.isfinite(entry.case.mri) & (entry.case.mri != 0)
                provenance = {"source": entry.case.semantic_hash, "method": "finite_nonzero_structural_MRI_support_v1", "evidence_type": "estimated"}
            result = generate_candidate_routes(entry.case, tools=tuple(tool for tool in GENERIC_TOOLS if tool.tool_id in selected),
                       config=SearchConfig(targets_per_compartment=targets, max_windows=windows),
                       support_mask=support, support_provenance=provenance, cancel=request.cancelled.is_set,
                       progress=lambda done, total: progress(done / max(total, 1), f"Checking complete instruments: {done}/{total}"))
            request.check()
            if result.cancelled:
                raise BridgeError("CANCELLED", "Route generation was cancelled")
            record = result.to_dict()
            request.begin_commit()
            entry.routes = freeze_json(record)
            return record
        if operation == "generateNativeRoutes":
            _keys(args, {"caseHash"})
            entry = self._get_case(args.get("caseHash"))
            from .native_routes import generate_native_axis_routes
            result = generate_native_axis_routes(entry.case, cancel=request.cancelled.is_set,
                progress=lambda done, total: progress(done / max(total, 1), f"Checking separate native research approaches: {done}/{total}"))
            request.check()
            if result.cancelled:
                raise BridgeError("CANCELLED", "Native research route generation was cancelled")
            record = self._merge_search_records(None if entry.routes is None else thaw_json(entry.routes), result.to_dict())
            request.begin_commit()
            entry.routes = freeze_json(record)
            return record
        if operation == "inspectRefinement":
            _keys(args, {"caseHash", "routeId"})
            entry = self._get_case(args.get("caseHash"))
            route_id = _string(args.get("routeId"), "routeId", maximum=128)
            config = self._route_config(entry, route_id)
            from .native_refinement import inspect_native_refinement
            progress(0., "Checking initial cutting actions for the selected entry, target and instrument")
            readiness = inspect_native_refinement(entry.case, cancelled=request.cancelled.is_set,
                                                 **self._run_options(config, entry.case))
            request.check()
            return {**readiness, "caseHash": entry.case.semantic_hash, "routeId": route_id,
                    "optimizationChoiceScope": config["optimizationChoiceScope"],
                    "frozenRoute": config, "clinicalDeficitProbability": None,
                    "clinicalRiskReason": "no_validated_clinical_outcome_model"}
        if operation == "inspectAxisPlanning":
            return self._inspect_axis_planning(args, request, progress)
        if operation == "saveCase":
            _keys(args, {"caseHash", "path", "workspace", "overwrite", "forFrozenExecution"})
            entry = self._get_case(args.get("caseHash"))
            toolbox = entry.artifacts.get("surgical_toolbox", {})
            practice = toolbox.get("practiceEpisodes") if isinstance(toolbox, Mapping) else None
            if args.get("forFrozenExecution") and ('nativeStudyReplay' in entry.artifacts or practice):
                raise BridgeError('STUDY_REPLAY_ONLY', 'Recordings and manual practice episodes cannot start a frozen policy.')
            if entry.public_surface_contact_active:
                raise BridgeError("CONTACT_EPISODE_TRANSIENT",
                                  "The current public contact episode cannot yet be saved as a workspace")
            destination = _path(args.get("path"), kind="case", output=True)
            if destination.exists() and args.get("overwrite") is not True:
                raise BridgeError("DESTINATION_EXISTS", "Save destination already exists; the native dialog must confirm replacement")
            existing_save = _practice_save_identity(destination, practice) if practice else None
            workspace = args.get("workspace", {})
            if not isinstance(workspace, dict) or len(json.dumps(workspace, allow_nan=False).encode()) > MAX_WORKSPACE_BYTES:
                raise BridgeError("INVALID_ARGUMENT", "Workspace must be a bounded JSON object")
            if set(workspace)&{'routes','training_report','selection_replay','episode','episodeCanonicalJson','workspaceSession','displaySeries','evidenceInventory','patient_rehearsal'}:
                raise BridgeError("INVALID_ARGUMENT", "Evaluator/source records cannot be supplied by the renderer")
            from .workspace_bundle import save_workspace,view_state,replay_state
            workspace=dict(workspace)
            if 'rehearsalView' in workspace:
                from .rehearsal_bridge import checked_saved_view
                workspace['rehearsalView'] = checked_saved_view(self, entry, workspace['rehearsalView'])
            imaging=view_state(entry.case,list(entry.display_sources.values()),workspace.pop('imaging',entry.imaging_state))
            selection=replay_state(entry.episode,workspace.pop('episodeReplay',entry.episode_selection))
            original_artifacts = entry.artifacts
            artifacts = thaw_json(original_artifacts)
            prior_workspace = artifacts.get("workspace", {})
            if prior_workspace.get("case_hash") != entry.case.semantic_hash:
                prior_workspace = {}
            prior_workspace.update(workspace)
            prior_workspace["case_hash"] = entry.case.semantic_hash
            if entry.routes is not None:
                prior_workspace["routes"] = thaw_json(entry.routes)["candidates"]
                artifacts["route_search"] = thaw_json(entry.routes)
            artifacts["workspace"] = prior_workspace
            updated = {**original_artifacts, "workspace": freeze_json(prior_workspace)}
            new_routes = entry.routes is not None and entry.routes is not original_artifacts.get("route_search")
            if entry.routes is not None:
                updated["route_search"] = entry.routes
            saved_artifacts = MappingProxyType(updated)
            request.check()
            progress(0.2, "Saving imaging, source versions, and evaluated routes")
            with tempfile.TemporaryDirectory(prefix=".resection-save-", dir=destination.parent) as temporary:
                staged=Path(temporary)/'case.ressectionlab'
                workspace_hash=save_workspace(entry.case,staged,sources=entry.display_sources.values(),
                    imaging=imaging,episode=entry.episode,selection=selection,artifacts=artifacts,
                    originals=entry.originals)
                if entry.artifacts is not original_artifacts or self.cases.get(entry.case.semantic_hash) is not entry:
                    raise BridgeError("WORKSPACE_CHANGED", "The open workspace changed while the save was staged.")
                request.begin_commit()
                if practice and existing_save is None:
                    # Reserve a new name after staging. A concurrent save cannot
                    # turn a new child filename into an overwrite of its parent.
                    try:
                        with destination.open("xb"):
                            pass
                    except FileExistsError as error:
                        raise BridgeError("PRACTICE_SAVE_AS", "The filename was taken while saving. Choose another filename.") from error
                    try:
                        os.replace(staged, destination)
                    except OSError:
                        destination.unlink(missing_ok=True)
                        raise
                else:
                    if existing_save is not None:
                        now = destination.stat()
                        if not os.path.samestat(now, existing_save) or now.st_mtime_ns != existing_save.st_mtime_ns:
                            raise BridgeError("PRACTICE_SAVE_AS", "The selected workspace changed while saving. Choose another filename.")
                    os.replace(staged, destination)
            # Only presentation and route-search metadata were written. Keep
            # the exact immutable simulation archive that the live owner read.
            owners = getattr(self, 'surgical_sessions', {})
            key = entry.case.semantic_hash
            admitted = owners.get(key)
            if (not new_routes and admitted is not None and len(admitted) == 5
                    and admitted[0] is None and admitted[3] is original_artifacts):
                owners[key] = (*admitted[:3], saved_artifacts, admitted[4])
            entry.artifacts = saved_artifacts
            entry.imaging_state=imaging
            entry.episode_selection=selection;entry.workspace_hash=workspace_hash
            entry.surgical_environment_dirty = False
            published = None
            if isinstance(saved_artifacts.get("surgical_toolbox"), Mapping):
                # A saved checkpoint of a captured live engine becomes a warm, verified-cache entry.
                from .surgical_bridge import publish_saved_checkpoint
                published = publish_saved_checkpoint(self, thaw_json(saved_artifacts["surgical_toolbox"]))
            return {"caseHash":entry.case.semantic_hash,"path":str(destination),"saved":True,"sessionHash":workspace_hash,
                    **({"verifiedCachePublication": published} if published is not None else {})}
        if operation in {"nativeTraining", "trainPatient"}:
            return self._train_patient(args, request, progress)
        if operation == "listRuns":
            _keys(args, {"caseHash"})
            case = self._get_case(args.get("caseHash")).case
            runs = []
            if self.run_dir is not None:
                for directory in self.run_dir.iterdir():
                    request.check()
                    if not directory.is_dir() or directory.name.startswith("."):
                        continue
                    try:
                        _, manifest = self._read_run(case, directory.name)
                    except (BridgeError, ValueError, OSError):
                        continue
                    summary = self._report_summary(manifest)
                    summary["hasCheckpoint"] = (directory / "checkpoint.pt").is_file()
                    summary["hasAcceptedReplay"] = manifest.get("replayStatus") == "accepted_independent_geometry"
                    if summary["hasAcceptedReplay"]:
                        try:
                            retained = json.loads((directory / "native-refinement.json").read_text())
                            self._require_selected_replay(directory, retained)
                            summary["hasAcceptedReplay"] = retained.get("replay") is not None
                        except (BridgeError, ValueError, OSError):
                            summary["hasAcceptedReplay"] = False
                    runs.append(summary)
            return {"caseHash": case.semantic_hash, "runs": sorted(runs, key=lambda value: value["createdAt"], reverse=True)}
        if operation in {"replayTraining", "evaluateCandidate", "exportCandidate"}:
            allowed = ({"caseHash", "runId", "step"} if operation == "replayTraining" else
                       {"caseHash", "runId"} if operation == "evaluateCandidate" else
                       {"caseHash", "runId", "path", "overwrite"})
            _keys(args, allowed)
            case = self._get_case(args.get("caseHash")).case
            directory, manifest, report = self._saved_report(case, args.get("runId"), request)
            replay = report.get("replay")
            if replay is None or report.get("replay_status") != "accepted_independent_geometry":
                raise BridgeError("REPLAY_UNAVAILABLE", "Run has no independently accepted native selection replay")
            from .native_refinement import native_replay_mask, validate_native_replay
            validate_native_replay(case, replay)
            if operation == "evaluateCandidate":
                if case.functional_evidence is None:
                    raise BridgeError("FUNCTIONAL_EVIDENCE_UNAVAILABLE", "Select source-bound functional evidence before evaluating sensitivity; structural-only planning remains unassessed.")
                from .native_refinement import evaluate_native_refinement_candidate
                def sealed(_seal):
                    manifest["evaluationSealed"] = True
                    manifest["functionalEvaluationStatus"] = "sealed_pending_evaluation"
                    manifest["functionalFreezeSha256"] = hashlib.sha256(
                        (directory / "native-functional-freeze.json").read_bytes()).hexdigest()
                    self._write_run(directory, manifest)
                progress(0., "Sealing the selected sequence before independent functional sensitivity evaluation")
                try:
                    report = evaluate_native_refinement_candidate(case, directory, replay,
                        cancelled=request.cancelled.is_set, on_seal=sealed,
                        **self._run_options(manifest["config"], case))
                except Exception as error:
                    self.run_reports.pop(manifest["runId"], None)
                    if manifest.get("evaluationSealed"):
                        manifest["functionalEvaluationStatus"] = (
                            "sealed_interrupted" if isinstance(error, InterruptedError) or request.cancelled.is_set()
                            else "sealed_failed")
                        self._write_run(directory, manifest)
                    if isinstance(error, InterruptedError):
                        raise BridgeError("CANCELLED", str(error)) from error
                    raise
                manifest["reportSha256"] = hashlib.sha256((directory / "native-refinement.json").read_bytes()).hexdigest()
                manifest["functionalReportSha256"] = hashlib.sha256((directory / "native-functional-events.json").read_bytes()).hexdigest()
                manifest["functionalEvaluationStatus"] = "complete"
                self._write_run(directory, manifest)
                self.run_reports[manifest["runId"]] = freeze_json(json.loads(self._json_bytes(report)))
                return {**self._report_summary(manifest, report),
                        "functionalAssessment": report["replay"]["functional_assessment"]}
            if operation == "exportCandidate":
                destination = _path(args.get("path"), kind="json", output=True)
                if destination.exists() and args.get("overwrite") is not True:
                    raise BridgeError("DESTINATION_EXISTS", "The native dialog must confirm replacement")
                payload = {"schema": "ressectionlab.native-selection-candidate.v1", "run": self._report_summary(manifest, report),
                           "candidate": replay, "clinical_deficit_probability": None,
                           "clinical_risk_reason": "no_validated_clinical_outcome_model", "final_evaluation": False}
                with tempfile.TemporaryDirectory(prefix=".resection-export-", dir=destination.parent) as temporary:
                    staged = Path(temporary) / "candidate.json"
                    staged.write_bytes(self._json_bytes(payload))
                    request.begin_commit()
                    os.replace(staged, destination)
                return {"runId": manifest["runId"], "caseHash": case.semantic_hash, "path": str(destination), "exported": True}
            history = replay["metrics"]["history"]
            step = args.get("step", len(history))
            if type(step) is not int or not 0 <= step <= len(history):
                raise BridgeError("INVALID_ARGUMENT", "Replay step is outside the certified history")
            removed = native_replay_mask(replay, step)
            request.check()
            descriptor = self.transfers.array(removed, "uint8")
            request.begin_commit()
            key = (case.semantic_hash, manifest["runId"], step)
            self.replay_transfers[key] = descriptor
            self.replay_transfers.move_to_end(key)
            while len(self.replay_transfers) > 4:
                self.replay_transfers.popitem(last=False)
            target = np.zeros(case.mri.shape, bool)
            for mask in case.compartments.values():
                target |= mask
            volume = case.voxel_volume_mm3
            return {"runId": manifest["runId"], "caseHash": case.semantic_hash, "step": step,
                    "stepCount": len(history), "role": "selection", "finalEvaluation": False,
                    "frame": "RAS+", "affine": replay["affine"], "removedMask": descriptor,
                    "simulatedRemovedTargetVolumeMm3": float(np.count_nonzero(removed & target) * volume),
                    "simulatedRemovedNormalVolumeMm3": float(np.count_nonzero(removed & ~target) * volume),
                    "modeledResidualTargetVolumeMm3": float(np.count_nonzero(target & ~removed) * volume),
                    "clinicalDeficitProbability": None, "clinicalRiskReason": "no_validated_clinical_outcome_model",
                    "functionalAssessment": replay.get("functional_assessment"),
                    "functionalAssessmentScope": "entire_frozen_sequence_not_current_replay_prefix" if replay.get("functional_assessment") else None,
                    "training": self._report_summary(manifest, report)["training"]}
        raise BridgeError("UNSUPPORTED_OPERATION", "Unknown sidecar operation")

    def close(self) -> None:
        # An episode its client never stopped runs on that client's thread; left running it keeps the process alive.
        for runner in list(self.__dict__.get('surgical_episode_runners', {}).values()):
            if runner.thread is not threading.current_thread():
                runner.stop('Session closing')
                runner.wait_finished(30.)
        self.cases.clear()
        self.__dict__.pop('surgical_prefix_session', None)
        self.observed_replay = None
        self.transfers.close()


class BridgeRuntime:
    """One numerical worker; cancellation, timeouts and ping never wait on it."""

    def __init__(self, transfer_dir: Path, emit: Callable[..., None], *, max_cases: int = 2, run_dir: Path | None = None,
                 observed_source_root: Path | None = None, prefix_worker: dict | None = None,
                 rehearsal_timing: RehearsalTimingMonitor | None = None, stream_fd: int | None = None):
        # The binary live state stream (surgical_state_stream): frames are written by their own thread.
        self.stream = None
        if stream_fd is not None:
            from .surgical_state_stream import StreamWriter
            self.stream = StreamWriter(stream_fd)
        self.session = BridgeSession(transfer_dir, max_cases=max_cases, run_dir=run_dir,
                                     observed_source_root=observed_source_root)
        if prefix_worker is not None:
            from .surgical_prefix_worker import PrefixWorkerSession
            try:
                self.session = PrefixWorkerSession(self.session, **prefix_worker)
            except BaseException:
                self.session.close()
                raise
        self.run_dir = self.session.run_dir
        self.emit = emit
        self._rehearsal_timing = rehearsal_timing
        self._lock = threading.RLock()
        self._requests: dict[str, _Request] = {}
        self._seen: set[str] = set()
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="resection-numeric")
        self._closed = False
        # The live loop queued or running on the numerical worker (surgical_live_loop), if any.
        self._live_loop = None
        # The persistent revision-3 episode queued or running on the numerical worker (surgical_live_loop.EpisodeRunner).
        self._episode = None
        # Privileged summaries of operator-projected live loops, released once by surgicalLiveDebrief (newest 8).
        self._live_debriefs: dict[str, dict] = {}

    def _terminal(self, request: _Request, event: str, **payload: Any) -> None:
        with self._lock:
            if request.terminal:
                return
            request.terminal = True
            if request.timer:
                request.timer.cancel()
            message = {"id": request.request_id, "event": event, **payload}
            if request.rehearsal_timing is not None:
                self.emit(message, timing=request.rehearsal_timing)
            else:
                self.emit(message)

    def submit(self, message: Any) -> None:
        request_id = message.get("id") if isinstance(message, dict) else None
        try:
            if not isinstance(message, dict):
                raise BridgeError("INVALID_REQUEST", "Request must be an object")
            _keys(message, {"id", "op", "args", "timeoutMs"})
            request_id = _string(request_id, "id", maximum=128)
            operation = _string(message.get("op"), "op", maximum=64)
            if operation not in OPERATIONS:
                raise BridgeError("UNSUPPORTED_OPERATION", "Unknown sidecar operation")
            args = message.get("args", {})
            if not isinstance(args, dict):
                raise BridgeError("INVALID_ARGUMENT", "args must be an object")
            timeout = message.get("timeoutMs", 120000)
            replay_admission = (operation == 'surgicalRehearsal' and args.get('command') in
                                {'inspect', 'seek', 'seekFrame', 'selectBranch', 'undo', 'redo', 'selectScene'})
            preparation_comparison = operation == 'surgicalRehearsal' and args.get('command') == 'generatePreparations'
            surface_rebuild = operation == 'operativeSourceSurfaces' and args.get('rebuild') is True
            maximum_timeout = 3600000 if operation in ('surgicalLiveLoop', 'surgicalEpisode') else 1800000 if operation == 'anatomyReconstruct' or surface_rebuild else 3600000 if replay_admission or operation == "anatomyPrepare" and args.get("action") in {"run", "rehearsalRun", "rehearsalExplore"} else 600000 if preparation_comparison else 300000
            if type(timeout) is not int or not 100 <= timeout <= maximum_timeout:
                raise BridgeError("INVALID_ARGUMENT", f"timeoutMs must be an integer between 100 and {maximum_timeout}")
            if len(json.dumps(message, allow_nan=False).encode()) > MAX_REQUEST_BYTES:
                raise BridgeError("REQUEST_SIZE_LIMIT", "Request exceeds 1 MiB")
            copied_args = thaw_json(freeze_json(args))
            with self._lock:
                if self._closed:
                    raise BridgeError("SHUTDOWN", "Bridge is shutting down")
                if request_id in self._seen:
                    self.emit({"id": None, "rejectedRequestId": request_id, "event": "error", "error": {"code": "DUPLICATE_REQUEST_ID", "message": "Request IDs cannot be reused"}})
                    return
                # A running episode sends dozens of mailbox commands a second (unit acknowledgements, hand goals), each
                # answered at once with nothing pending. Their ids are not kept: kept, they would reach this limit
                # within the hour, and the bridge would then refuse every request.
                if operation not in ("episodeInput", "liveInput"):
                    if len(self._seen) >= 100000:
                        raise BridgeError("SESSION_LIMIT", "Restart the local bridge after 100000 requests")
                    self._seen.add(request_id)
                if operation == "ping":
                    _keys(args, set())
                    from .native_backend import backend_identity
                    from .surgical_bridge import cache_directories
                    import platform
                    self.emit({"id": request_id, "event": "result", "result": {"protocolVersion": PROTOCOL_VERSION,
                               "operations": sorted(OPERATIONS), "tools": [asdict(tool) for tool in GENERIC_TOOLS],
                               "nativeResearchTools": [asdict(tool) for tool in NATIVE_GENERIC_TOOLS],
                               "numericalBackend": backend_identity(),
                               "cacheDirectories": cache_directories(self.session),
                               "runtime": {"executable": sys.executable, "architecture": platform.machine(),
                                           "frozen": bool(getattr(sys, "frozen", False)),
                                           "cacheRoot": str(self.session.surgical_cache_root) if self.session.surgical_cache_root else None,
                                           "modulePath": str(Path(__file__).resolve())}}})
                    return
                if operation == "liveInput":
                    # Live loop input, acknowledgement or stop: only the loop's mailbox is touched, never the engine.
                    _keys(args, {"loopId", "seq", "intent", "release", "ack", "stop"})
                    loop = self._live_loop
                    accepted = False
                    if loop is not None and loop.loop_id == args.get("loopId"):
                        intent = None if args.get("release") is True else args["intent"] if "intent" in args else ...
                        ack = args.get("ack")
                        if ack is not None and (not isinstance(ack, str) or len(ack) > 128):
                            raise BridgeError("INVALID_ARGUMENT", "Invalid live acknowledgement")
                        stop = args.get("stop")
                        accepted = loop.post(seq=args.get("seq"), intent=intent, ack=ack,
                                             stop=None if stop is None else _string(stop, "stop", maximum=200))
                    self.emit({"id": request_id, "event": "result", "result": {"loopId": args.get("loopId"), "accepted": accepted}})
                    return
                if operation == "episodeInput":
                    # Persistent-episode commands (surgical_live_loop.EPISODE_COMMANDS): only the episode's mailbox is
                    # touched, never the engine; the episode applies them on its own thread between ticks.
                    _keys(args, {"episodeId", "command", "goal", "slot", "revision", "path", "reason", "fields", "inputEpochMs"})
                    episode_id = _string(args.get("episodeId"), "episodeId", maximum=128)
                    runner = self._episode
                    sequence, answered = False, []

                    def answer(sequence):
                        # inputSeq: the mailbox sequence the command was assigned; the episode's goal events and the
                        # POSE/FIELD frame headers carry the newest one it applied.
                        answered.append(sequence)
                        self.emit({"id": request_id, "event": "result",
                                   "result": {"episodeId": episode_id, "accepted": sequence is not False,
                                              "inputSeq": None if sequence is False else sequence}})

                    if runner is not None and runner.episode_id == episode_id:
                        payload = {key: value for key, value in args.items() if key not in ("episodeId", "command")}
                        if "inputEpochMs" in payload and (getattr(runner, "engine", None) != "native" or
                                                          args.get("command") not in ("setGoal", "cancelGoal")):
                            raise BridgeError("INVALID_ARGUMENT", "inputEpochMs requires a native goal or cancellation")
                        goal = args.get("goal")
                        try:
                            if getattr(runner, "engine", None) == "native" and isinstance(goal, dict) and "stroke" in goal:
                                # A powered press waits for tick boundaries while the world chooses its end: not under
                                # this lock, which the publisher's events take. It is answered as soon as it has its
                                # sequence, ahead of its own events.
                                self._lock.release()
                                try:
                                    sequence = runner.post(args.get("command"), admitted=answer, **payload)
                                finally:
                                    self._lock.acquire()
                            else:
                                sequence = runner.post(args.get("command"), **payload)
                        except ValueError as exc:
                            raise BridgeError("INVALID_ARGUMENT", str(exc)) from None
                    if not answered:
                        answer(sequence)
                    return
                if operation == "sandboxWorkingSite":
                    # Capture the hand generation here, before Escape or a later key can overtake the worker.
                    slot = copied_args.get("slot")
                    watch = getattr(self._episode, "bring_interrupted", None)
                    interrupted = watch(slot) if watch and slot in ("left", "right") and not copied_args.get("touching") else None
                    def answer(session=self.session, args=copied_args, request_id=request_id, episode=self._episode):
                        try:
                            # A native episode answers from its own world (physics_episode.NativeEpisodeRunner.working_site).
                            clearance = getattr(episode, "working_site", None) if getattr(episode, "engine", None) == "native" else None
                            def search():
                                return sandbox_working_site(session, args, clearance)

                            if interrupted is not None:
                                from .physics_clearance import bounded_bring
                                result = bounded_bring(search, interrupted)
                            else:
                                result = search()
                            self.emit({"id": request_id, "event": "result", "result": result})
                        except BridgeError as exc:
                            self.emit({"id": request_id, "event": "error", "error": {"code": exc.code, "message": str(exc)}})
                        except Exception as exc:  # a failed query is a refusal, never a stopped sidecar
                            self.emit({"id": request_id, "event": "result", "result": {"status": "refused", "code": "QUERY_FAILED", "reason": str(exc)[:200]}})
                    threading.Thread(target=answer, name="sandbox-working-site", daemon=True).start()
                    return
                if operation == "surgicalLiveDebrief":
                    # The privileged summary of an operator-projected live loop, released once on explicit request
                    # (docs/rl-observation-gap.md); the engine is not touched.
                    _keys(args, {"loopId"})
                    loop_id = _string(args.get("loopId"), "loopId", maximum=128)
                    with self._lock:
                        debrief = self._live_debriefs.pop(loop_id, None)
                    if debrief is None:
                        raise BridgeError("NOT_FOUND", "No debrief is held for this live loop")
                    self.emit({"id": request_id, "event": "result", "result": {"loopId": loop_id, "debrief": debrief}})
                    return
                if operation == "cancel":
                    _keys(args, {"requestId"})
                    target_id = _string(args.get("requestId"), "requestId", maximum=128)
                    # The desktop cancels whatever outlives its budget: only the loop's or episode's own id ends it.
                    if self._live_loop is not None and self._live_loop.loop_id == target_id:
                        self._live_loop.stop("Superseded by cancel")
                    if self._episode is not None and self._episode.episode_id == target_id:
                        self._episode.stop("Superseded by cancel")
                    target = self._requests.get(target_id)
                    active = target is not None and not target.terminal
                    if active:
                        active = target.cancel()
                        if active:
                            self._terminal(target, "cancelled")
                    self.emit({"id": request_id, "event": "result", "result": {"requestId": target_id, "cancelled": active}})
                    return
                if operation == "shutdown":
                    _keys(args, set())
                    if self._live_loop is not None:
                        self._live_loop.stop("Superseded by shutdown")
                    if self._episode is not None:
                        self._episode.stop("Superseded by shutdown")
                    for target in self._requests.values():
                        if not target.terminal:
                            if target.cancel():
                                self._terminal(target, "cancelled")
                    self._closed = True
                    self.emit({"id": request_id, "event": "result", "result": {"shutdown": True}})
                    return
                if len(self._requests) >= MAX_PENDING:
                    raise BridgeError("BUSY", "Too many queued numerical jobs")
                request = _Request(request_id)
                if self._rehearsal_timing is not None:
                    request.rehearsal_timing = RequestTiming.for_operation(request_id, operation, copied_args)
                if operation == "surgicalLiveLoop":
                    from .surgical_live_loop import LiveLoop
                    _keys(copied_args, {"caseHash", "expectedStateId", "expectedEpisodeId", "viewBase", "practiceHistory", "pialPositionRanges",
                                        "quantumSeconds", "maxSeconds", "intent", "seq", "realTime", "script",
                                        "displayIntervalSeconds", "stateStream", "projection"})
                    if "projection" in copied_args and copied_args["projection"] != "operator":
                        raise BridgeError("INVALID_ARGUMENT", "The live-loop projection must be 'operator'")
                    if "stateStream" in copied_args and (copied_args["stateStream"] is not True or self.stream is None):
                        raise BridgeError("INVALID_ARGUMENT", "The binary state stream is unavailable")
                    if copied_args.get("practiceHistory") != "selected" or not isinstance(copied_args.get("expectedEpisodeId"), str):
                        raise BridgeError("INVALID_ARGUMENT", "A live loop runs on an indexed practice episode")
                    if "pialPositionRanges" in copied_args and type(copied_args["pialPositionRanges"]) is not bool:
                        raise BridgeError("INVALID_ARGUMENT", "Invalid pial position range capability")
                    loop = LiveLoop(request_id, quantum=copied_args.get("quantumSeconds", 0.05),
                                    max_seconds=copied_args.get("maxSeconds", 8.0), intent=copied_args.get("intent"),
                                    seq=copied_args.get("seq", 0), real_time=copied_args.get("realTime", True) is not False,
                                    script=copied_args.get("script"),
                                    display_interval=copied_args.get("displayIntervalSeconds", 0.2))
                if operation == "surgicalEpisode":
                    from .surgical_live_loop import EpisodeRunner
                    _keys(copied_args, {"caseHash", "expectedStateId", "expectedEpisodeId", "practiceHistory", "realTime",
                                        "maxWallSeconds", "stateStream", "sandbox", "cavityWall", "poseLaneVersion"})
                    sandbox = copied_args.pop("sandbox", False)
                    if "poseLaneVersion" in copied_args and (type(copied_args["poseLaneVersion"]) is not int or
                                                              copied_args["poseLaneVersion"] != 1):
                        raise BridgeError("INVALID_ARGUMENT", "unsupported pose lane")
                    if type(sandbox) is not bool or type(copied_args.get("cavityWall", False)) is not bool:
                        raise BridgeError("INVALID_ARGUMENT", "sandbox and cavityWall must be booleans")
                    if "stateStream" in copied_args and (copied_args["stateStream"] is not True or self.stream is None):
                        raise BridgeError("INVALID_ARGUMENT", "The binary state stream is unavailable")
                    if copied_args.get("practiceHistory") != "selected" or not isinstance(copied_args.get("expectedEpisodeId"), str):
                        raise BridgeError("INVALID_ARGUMENT", "A persistent episode runs on an indexed practice episode")
                    if "realTime" in copied_args and type(copied_args["realTime"]) is not bool:
                        raise BridgeError("INVALID_ARGUMENT", "realTime must be a boolean")
                    # The very same practice state can be opened in Rehearse. Only Sandbox opts into this choice.
                    from . import physics_world
                    from .physics_episode import NativeEpisodeRunner, selected
                    native = sandbox and selected()
                    if native and not physics_world.available():
                        raise BridgeError("PHYSICS_WORLD_UNAVAILABLE",
                                          f"The Sandbox's native physics is unavailable ({physics_world.unavailable_reason()}). "
                                          "Rebuild it with `python -m resectionlab.build_physics_native`, or select the "
                                          "Python engine explicitly with RESECTIONLAB_SANDBOX_WORLD=python.")
                    try:
                        episode_runner = (NativeEpisodeRunner if native else EpisodeRunner)(
                            request_id, real_time=copied_args.get("realTime", True),
                            max_wall_seconds=copied_args.get("maxWallSeconds", 3600.))
                    except ValueError as exc:
                        raise BridgeError("INVALID_ARGUMENT", str(exc)) from None
                # Admitted (a refusal above leaves them running). This job needs the numerical worker they hold, so the
                # live loop stops first and the episode commits what ran: the engine never has two writers.
                if self._live_loop is not None:
                    self._live_loop.stop("Superseded by " + operation)
                if self._episode is not None:
                    # A reset of the practice endpoint names its own reason (and saves nothing).
                    resets = operation == "surgicalRehearsal" and args.get("command") == "resetPractice"
                    self._episode.stop("reset" if resets else "Superseded by " + operation)
                self._requests[request_id] = request
                if replay_admission:
                    # Replay admission: timeoutMs is a stall window renewed by progress.
                    request.renewal = (timeout / 1000, time.monotonic() + ADMISSION_CEILING_SECONDS)
                request.timer = threading.Timer(timeout / 1000, self._timeout, args=(request,))
                request.timer.daemon = True
                request.timer.start()
                self.emit({"id": request_id, "event": "started"})
                if request.rehearsal_timing is not None:
                    request.rehearsal_timing.queued_ns = monotonic_ns()
                if operation == "surgicalEpisode":
                    from .surgical_live_loop import runtime_episode_job
                    self._episode = episode_runner
                    self._executor.submit(runtime_episode_job, self, episode_runner, copied_args, request)
                elif operation == "surgicalLiveLoop":
                    self._live_loop = loop
                    self._executor.submit(self._work_live, loop, copied_args, request)
                else:
                    self._executor.submit(self._work, operation, copied_args, request)
        except Exception as exc:
            self.emit({"id": request_id if isinstance(request_id, str) else None, "event": "error",
                       "error": {"code": getattr(exc, "code", "INVALID_REQUEST"), "message": str(exc)}})

    def _timeout(self, request: _Request) -> None:
        loop = self._live_loop
        if loop is not None and loop.loop_id == request.request_id:
            loop.stop("Time budget reached")
        episode = self._episode
        if episode is not None and episode.episode_id == request.request_id:
            episode.stop("Time budget reached")
        if request.cancel():
            self._terminal(request, "error", error={"code": "TIMEOUT", "message": "Operation exceeded its declared time budget"})

    def _work_live(self, loop, args: dict, request: _Request) -> None:
        """Run one live loop (surgical_live_loop) on the numerical worker; its shown states are ``live`` events."""
        def emit_live(payload: dict) -> None:
            with self._lock:
                if not request.terminal:
                    self.emit({"id": request.request_id, "event": "live", "live": payload})

        writer = self.stream if args.get("stateStream") is True else None
        timing = request.rehearsal_timing
        if timing is not None:
            timing.add('queue', monotonic_ns() - timing.queued_ns)

        def emit_binary(kind: int, job) -> None:
            # Never blocks the simulation: the writer thread encodes and writes (surgical_state_stream).
            if writer.failure is not None:
                raise BridgeError("STREAM_FAILED", "The binary state stream failed: " + str(writer.failure))
            if not request.terminal:
                writer.put(kind, job)
        try:
            if request.cancelled.is_set():
                raise BridgeError("CANCELLED", "Operation was cancelled")
            run_kwargs = {"emit_binary": emit_binary} if writer is not None else {}
            if timing is None:
                summary = loop.run(self.session, args, lambda index: _Request(f"{request.request_id}:{index}"), emit_live,
                                   **run_kwargs)
            else:
                # The live-tick stage split (rehearsal_timing.LIVE_STAGES): totals on the timing line, and the
                # per-quantum and per-shown-state split in the summary rows (``stagesMs``).
                loop.stage_sampler = lambda: timing.durations
                with self._rehearsal_timing.sample(timing):
                    started_ns = monotonic_ns()
                    try:
                        summary = loop.run(self.session, args, lambda index: _Request(f"{request.request_id}:{index}"),
                                           emit_live, **run_kwargs)
                    finally:
                        timing.add('dispatch', monotonic_ns() - started_ns)
            if writer is not None:
                # The terminal result follows every frame of this loop on the other pipe.
                writer.flush()
                summary["stateStream"]["writer"] = _stream_stats(writer)
            if args.get("projection") == "operator":
                from .surgical_live_loop import operator_summary
                with self._lock:
                    self._live_debriefs[request.request_id] = summary
                    while len(self._live_debriefs) > 8:
                        self._live_debriefs.pop(next(iter(self._live_debriefs)))
                summary = {**operator_summary(summary), "debrief": "surgicalLiveDebrief"}
            self._terminal(request, "result", result=summary)
        except Exception as exc:
            if request.cancelled.is_set() or getattr(exc, "code", None) == "CANCELLED":
                self._terminal(request, "cancelled")
            else:
                self._terminal(request, "error", error={"code": getattr(exc, "code", "OPERATION_FAILED"), "message": str(exc)})
        finally:
            if timing is not None:
                timing.write(sys.stderr)
            self.session.prune_transfers()
            with self._lock:
                if self._live_loop is loop:
                    self._live_loop = None
                self._requests.pop(request.request_id, None)

    def _work(self, operation: str, args: dict, request: _Request) -> None:
        timing = request.rehearsal_timing
        if timing is not None:
            timing.add('queue', monotonic_ns() - timing.queued_ns)

        def progress(fraction: float, message: str, details: dict | None = None) -> None:
            with self._lock:
                if not request.terminal and not request.cancelled.is_set():
                    if request.renewal is not None:
                        # An advancing replay renews its stall window up to the ceiling.
                        window, ceiling = request.renewal
                        if request.timer:
                            request.timer.cancel()
                        request.timer = threading.Timer(max(0., min(window, ceiling - time.monotonic())),
                                                        self._timeout, args=(request,))
                        request.timer.daemon = True
                        request.timer.start()
                    self.emit({"id": request.request_id, "event": "progress", "progress": {"fraction": float(fraction), "message": message, **(details or {})}})
        try:
            if timing is None:
                result = self.session.execute(operation, args, request, progress)
                request.check()
            else:
                with self._rehearsal_timing.sample(timing):
                    started_ns = monotonic_ns()
                    try:
                        result = self.session.execute(operation, args, request, progress)
                        request.check()
                    finally:
                        timing.add('dispatch', monotonic_ns() - started_ns)
            self._terminal(request, "result", result=result)
        except Exception as exc:
            if request.cancelled.is_set() or getattr(exc, "code", None) == "CANCELLED":
                self._terminal(request, "cancelled")
            else:
                self._terminal(request, "error", error={"code": getattr(exc, "code", "OPERATION_FAILED"), "message": str(exc)})
        finally:
            if timing is not None:
                timing.write(sys.stderr)
            self.session.prune_transfers()
            with self._lock:
                self._requests.pop(request.request_id, None)

    def wait_idle(self, timeout: float = 30) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            with self._lock:
                if not self._requests:
                    return True
            time.sleep(0.005)
        return False

    def close(self) -> None:
        with self._lock:
            self._closed = True
            if self._episode is not None:
                # A persistent episode only ends on a stop: it commits what ran before the worker shuts down.
                self._episode.stop("Bridge closing")
            for request in self._requests.values():
                if request.cancel():
                    self._terminal(request, "cancelled")
        self._executor.shutdown(wait=True, cancel_futures=False)
        if self.stream is not None:
            self.stream.close()
        self.session.close()


def _stream_stats(writer) -> dict:
    """Bytes and encode/write milliseconds per frame kind since the last report (surgical_state_stream)."""
    rows, writer.stats = writer.stats, []
    report = {}
    for kind, name in ((1, "pose"), (2, "field"), (3, "end")):
        chosen = [row for row in rows if row["kind"] == kind]
        if chosen:
            report[name] = {"frames": len(chosen), "bytes": [row["bytes"] for row in chosen],
                            "encodeMs": [round(row["encodeMs"], 3) for row in chosen],
                            "writeMs": [round(row["writeMs"], 3) for row in chosen]}
    return report


def _source_surface_dirs() -> list[Path]:
    """Folders named in RESSECTIONLAB_SOURCE_SURFACE_DIRS (os.pathsep-separated absolute paths)."""
    folders = []
    for item in os.environ.get("RESSECTIONLAB_SOURCE_SURFACE_DIRS", "").split(os.pathsep):
        folder = Path(item).expanduser() if item.strip() else None
        if folder is not None and folder.is_absolute() and folder.is_dir():
            folders.append(folder)
    return folders


def _count_physical_updates(timings) -> None:
    """Hidden timing only: also time engine substeps and stepping-revision-2 world ticks per request.

    Their call counts give physical updates per wall second (``calls.engineSubstep``, ``calls.worldTick``);
    free-flight motion substeps of revision 2 run no ``_substep`` and are not counted here.
    """
    from .surgical_engine import SurgicalEngine
    from . import surgical_world_clock
    events = timings.monitor.events
    for stage, function in (('engineSubstep', SurgicalEngine._substep), ('worldTick', surgical_world_clock.world_tick)):
        timings.stages[function.__code__] = stage
        timings.monitor.set_local_events(timings.tool, function.__code__, events.PY_START | events.PY_RETURN)


def main() -> int:
    from multiprocessing import freeze_support
    freeze_support()  # A packaged sidecar can spawn the isolated episode view builder.
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--transfer-dir", required=True, type=Path)
    parser.add_argument("--run-dir", type=Path, help="Persistent local checkpoint directory supplied by Electron main")
    parser.add_argument("--observed-source-root", type=Path, help="Trusted source root supplied by Electron main; never a renderer argument")
    parser.add_argument("--prefix-worker-role", choices=("producer", "consumer"), help="Trusted read-only prefix role supplied by Electron main")
    parser.add_argument("--prefix-worker-source", type=Path)
    parser.add_argument("--prefix-worker-sha256")
    parser.add_argument("--prefix-worker-branch")
    parser.add_argument("--rehearsal-timing", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--stream-fd", type=int, help="Inherited binary pipe for live state-stream frames (Electron main)")
    args = parser.parse_args()
    prefix_arguments = (args.prefix_worker_role, args.prefix_worker_source,
                        args.prefix_worker_sha256, args.prefix_worker_branch)
    if any(value is not None for value in prefix_arguments) and any(value is None for value in prefix_arguments):
        parser.error("The trusted prefix worker role requires its complete source, digest and branch binding")
    prefix_worker = None if args.prefix_worker_role is None else {
        'role': args.prefix_worker_role, 'source_path': args.prefix_worker_source,
        'source_sha256': args.prefix_worker_sha256, 'branch_id': args.prefix_worker_branch}
    logging.basicConfig(stream=sys.stderr, level=logging.WARNING)
    protocol_output = sys.stdout
    if os.name == "nt":
        protocol_output.reconfigure(newline="\n")   # LF replies: a response is the bytes its timing receipt counts
    # Imported numerical libraries may print diagnostics; reserve stdout for
    # the wire protocol and route all incidental prints to stderr.
    sys.stdout = sys.stderr
    output_lock = threading.Lock()
    def emit(event: dict, *, timing: RequestTiming | None = None) -> None:
        started_ns = monotonic_ns() if timing is not None else 0
        encoded = json.dumps(event, separators=(",", ":"), allow_nan=False)
        serialized_ns = monotonic_ns() if timing is not None else 0
        with output_lock:
            locked_ns = monotonic_ns() if timing is not None else 0
            protocol_output.write(encoded + "\n")
            protocol_output.flush()
        if timing is not None:
            # ensure_ascii is the wire encoder default, so each character is one byte.
            timing.record_response(event, len(encoded) + 1, started_ns, serialized_ns,
                                   locked_ns, monotonic_ns())
    timings = RehearsalTimingMonitor(live=True) if args.rehearsal_timing else None
    if timings is not None:
        _count_physical_updates(timings)
    runtime = None
    try:
        runtime = BridgeRuntime(args.transfer_dir, emit, run_dir=args.run_dir,
                               observed_source_root=args.observed_source_root, prefix_worker=prefix_worker,
                               rehearsal_timing=timings, stream_fd=args.stream_fd)
        while not runtime._closed:
            line = sys.stdin.buffer.readline(MAX_REQUEST_BYTES + 1)
            if not line:
                break
            if len(line) > MAX_REQUEST_BYTES:
                emit({"id": None, "event": "error", "error": {"code": "REQUEST_SIZE_LIMIT", "message": "Request exceeds 1 MiB"}})
                # Resynchronise at the next line; never parse a truncated tail.
                while line and not line.endswith(b"\n"):
                    line = sys.stdin.buffer.readline(MAX_REQUEST_BYTES + 1)
                continue
            try:
                request = json.loads(line, parse_constant=lambda value: (_ for _ in ()).throw(ValueError("Nonfinite JSON is forbidden")))
            except (ValueError, UnicodeDecodeError, RecursionError) as exc:
                emit({"id": None, "event": "error", "error": {"code": "INVALID_JSON", "message": str(exc)}})
                continue
            runtime.submit(request)
    finally:
        try:
            if runtime is not None:
                runtime.close()
        finally:
            if timings is not None:
                timings.close()
    return 0
