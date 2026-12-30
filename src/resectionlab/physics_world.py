"""Thin helpers around the optional resident native physics world (``resectionlab._physics_cpp``).

The world, its tick thread and every law it runs are C++ (``src/resectionlab/physics/``); this module only finds the
extension, checks it against its build receipt and converts a Python engine's scene and hands into its inputs. There
is no Python fallback of the world: when the extension is absent or does not match its receipt, ``available()`` is
False: Rehearse keeps using the Python engine (``SurgicalEngine``) and a Sandbox start is refused. Build it with
``python -m resectionlab.build_physics_native``.
"""
from __future__ import annotations

import copy
import hashlib
from importlib import import_module
from importlib.util import find_spec
import json
import math
import os
from pathlib import Path
import threading

import numpy as np

MODULE = 'resectionlab._physics_cpp'
STALE_SOURCES = 'RESECTIONLAB_PHYSICS_STALE_SOURCES'   # '1': accept a build older than the sources (development)
_lock = threading.Lock()
_state = {}


def _digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _load():
    """(module, reason): the extension when its receipt matches the binary, the sources and the recipe."""
    specification = find_spec(MODULE)
    if specification is None or specification.origin is None:
        return None, 'not built'
    binary = Path(specification.origin).resolve()
    from . import build_physics_native as recipe
    try:
        build = json.loads(binary.with_name(recipe.RECEIPT).read_text())
    except (OSError, ValueError):
        return None, 'no build receipt'
    if (build.get('schema') != recipe.SCHEMA or build.get('module') != MODULE or build.get('binaryName') != binary.name
            or build.get('binarySha256') != _digest(binary) or build.get('flags') != list(recipe.FLAGS)
            # PyInstaller's module __file__ can name bytecode. The captured raw
            # recipe sits beside the extension both in source and in the bundle.
            or not (binary.parent / 'build_physics_native.py').is_file()
            or build.get('recipeSha256') != _digest(binary.parent / 'build_physics_native.py')
            or build.get('physicsObjectsPythonSymbols') != 0):
        return None, 'binary does not match its build receipt'
    if not (binary.parent / recipe.SOURCE_DIR).is_dir():
        return None, 'missing physics sources'
    if build.get('sources') != recipe.source_digests(binary.parent) and os.environ.get(STALE_SOURCES) != '1':
        # Development only: several implementers edit physics/ in one checkout, so the sources can be ahead of the
        # last build while another process still wants the built world. Never set in the app or in a gate run.
        return None, 'sources changed since the build'
    try:
        return import_module(MODULE), None
    except ImportError as error:
        return None, f'import failed: {error}'


def module():
    """The qualified extension module, or None."""
    if 'module' not in _state:
        with _lock:
            if 'module' not in _state:
                _state['module'], _state['reason'] = _load()
    return _state['module']


def available():
    return module() is not None


def unavailable_reason():
    """Why the extension is not available (None when it is)."""
    module()
    return _state.get('reason')


def receipt():
    """The build receipt of the qualified extension, or None."""
    native = module()
    if native is None:
        return None
    from . import build_physics_native as recipe
    return json.loads(Path(native.__file__).with_name(recipe.RECEIPT).read_text())


def _required():
    native = module()
    if native is None:
        raise RuntimeError(f'PHYSICS_WORLD_UNAVAILABLE: {unavailable_reason()}')
    return native


def tool_shape_input(index, assembly=2, default_aperture=2.):
    """Freeze the two endpoint evaluations of the selected operative profile as affine local-mm parts."""
    from . import surgical_tool_profiles as profiles

    parts = []
    moving = False
    for closed, opened in zip(*(profiles.assembly_segments(index, x, assembly) for x in (0., 12.)), strict=True):
        a, b, radius, role, form = closed
        if closed[2:] != opened[2:]:
            raise ValueError('PHYSICS_SCENE_INVALID: non-affine tool part')
        moving |= closed[:2] != opened[:2]
        parts.append(dict(a0=a, a1=(np.subtract(opened[0], a) / 12.).tolist(),
                          b0=b, b1=(np.subtract(opened[1], b) / 12.).tolist(), radius=radius, role=role, form=form))
    shape = dict(profileId=profiles.PROFILE_IDS[index - 1], parts=parts,
                 distalCount=len(profiles.profile_segments(index, 0.)), minAperture=0.,
                 maxAperture=12. if moving else 0., defaultAperture=default_aperture if moving else 0.)
    if index == profiles.PROFILE_INDEX['frazier_suction']:
        mouth = profiles.frazier_suction_mouth()
        shape['suctionMouth'] = dict(start=mouth.start, end=mouth.end, innerRadius=mouth.inner_radius_mm,
                                     outerRadius=mouth.outer_radius_mm, openBore=True)
    return shape


# The declared wedge of a sharp-edged instrument (cutting.hpp, law 1): edge radius and included angle. Measured blades
# are 1-12 um at the edge and about 25 deg (manifest amendment ``cuttingModeEvidenceDec14``, bladeGeometry).
ASSUMED_BLADE = 'assumed-research'
BLADE_WEDGE = {
    'edgeRadiusMm': (.01, 'assumed-research: 10 um, the B2 fixture edge radius; measured blades 1 um (Swann-Morton No. 16, '
                                    'McCarthy 2010) to 12 um (No. 11 tip, thesis abstract); No. 10 and 15 NOT MEASURED'),
    'edgeIncludedAngleDeg': (25., 'verified-from-source: wedge angle 25 deg of a Swann-Morton No. 16 blade (McCarthy '
                                  '2010), the measured blade nearest the scalpel profile'),
}
SHARP_FORMS = ('blade-heel', 'blade-point', 'scissor-edge')
BLADE_FORMS = ('blade-heel', 'blade-point')
# Blade revision 2 (opt-in, ``RESECTIONLAB_NATIVE_BLADE=2``): the scalpel's blade as thin as a blade. The profile's bevels are
# .42 and .48 mm in radius, a slab almost 1 mm thick, and what an edge severs is as wide as the edge's own body.
BLADE_2 = {
    'radiusMm': (.19, ASSUMED_BLADE + ': half of .38 mm, the usual thickness of a surgical blade blank; the maker\'s drawing of a '
                      'No. 10 or No. 22 blade NOT READ'),
    'couplingStiffnessNPerMm': (4., ASSUMED_BLADE + ': a firm grip on a knife; the general instrument has 2 N/mm. NOT MEASURED'),
    'couplingForceCapN': (20., ASSUMED_BLADE + ' (range 10-40 N): the most a hand puts on a scalpel before it gives way; the '
                               'general instrument has 10 N. No measured force of a scalp incision was found (2026-12-27)'),
}
# How firmly the hand holds a blade of revision 2 or 3 (opt-in, ``RESECTIONLAB_NATIVE_BLADE_HOLD=2``). With 4 N/mm the hand leads the blade by 2 to
# 3 mm before scalp gives way, and the stretched grip draws the blade on, cutting, for a second after the hand has stopped. This is no claim that a
# scalpel is held 28 times more firmly than a dissector: 2 N/mm for every other tool (P2a, 2026-12-14) and 4 for the blade (2026-12-27) were both
# assumed, and at 2 N/mm a tool trails its hand by half a millimetre per newton. The number is the hand's in general, tried on the blade alone so far.
FIRM_BLADE_HOLD = {
    'couplingStiffnessNPerMm': (56., ASSUMED_BLADE + ': the 8 to 15 N of the recorded scalp strokes over less than .35 mm. Stiffer than a '
                                'relaxed grip: it stands for a surgeon who watches the tool and corrects the hand. NOT MEASURED'),
}
def blade_stroke():
    """The law a drawn scalpel follows (opt-in, ``RESECTIONLAB_NATIVE_BLADE_STROKE`` 2 through 5, physics/hands.hpp STROKE); 0 where none is
    declared: the page then steers the scalpel like any other tool. Under 2 a blade turns to the line asked for as it travels. Under 3 a blade more than 20 degrees across the line asked for is first rolled to it at 240 degrees a second. Both numbers are ASSUMED, not measured on a
    surgeon's fingers. Under 4 it is also drawn at the depth the hand gives it; 2 and 3 lean on it with 4 N or more, so it goes down until bone
    stops it. Law 5 lets the hand yield on a rise and ends blocked, released strokes across the flat.
    The scene keeps it with the blade (``strokeRevision``), the episode's start tells the page, and the page writes it into each goal, so a
    recording keeps the law it was made with."""
    value = os.environ.get('RESECTIONLAB_NATIVE_BLADE_STROKE')
    if value is None:
        return 0
    if value not in ('2', '3', '4', '5'):
        raise ValueError('RESECTIONLAB_NATIVE_BLADE_STROKE must be 2, 3, 4 or 5')
    return int(value)


# F6c: the closing force of a scissor's jaws (cutting.hpp, closing jaws: a step is taken while its cost is at most the
# grip times the edges' travel). Declared on every instrument with scissor edges; without it the law takes 1 N.
SHARP_CAPACITY = {
    'gripForceCapN': (2., 'ASSUMED (range 1-5 N): the closing force a surgeon applies through micro-scissor jaws is NOT '
                          'MEASURED (no primary source found, searched 2026-12-20). For scale, instrument-tissue force maxima '
                          'in cadaver microneurosurgery were 1.33 N in sharp arachnoid dissection without injury and 2.49 N '
                          'with injury, 2.04 and 4.28 N in blunt dissection (Marcus et al. 2014, Int J Med Robot 10:251-256, '
                          'doi:10.1002/rcs.1568, Table 2): tip forces of a teleoperated instrument, not jaw closing forces. '
                          'Declared for every scissor instrument (dural and micro): on dura and membrane (Gc 17 N/mm, ASSUMED) '
                          'closing scissors remove nothing at 1 or 2 N; on scalp-class Gc 2.79 the micro-scissors take 2 '
                          'sub-samples of a 1 mm sheet at 2 N, none at 1 N (F6e)'),
}


# Rated speed and continuous motor limits, not measurements of a particular drive. Straight equivalent
# flutes, phase averaged. Head radius and flute length come from the operative assembly in millimetres.
ROTARY_DRIVES = {
    form: {key: (value, 'assumed-research: regulated spindle, equivalent straight edges, P4a')
           for key, value in dict(rotaryRevision=2, spindleRpm=rpm, motorPowerW=power,
                                  stallTorqueNmm=torque, fluteCount=z, heatFraction=.5).items()}
    for form, rpm, power, torque, z in [('fluted-burr', 60000., 60., 30., 2),
                                        ('side-cutter', 60000., 60., 30., 2)]
}
# Q3 (rotary revision 2, physics/rotary.cpp): the radius profile of the cutting end and the drill point. Both operative
# rotary forms are burrs: a round end (no conical point) and no chisel edge. A twist drill would declare its point angle
# and the projected area of its web; none is in the operative catalogue.
for _form in ROTARY_DRIVES:
    ROTARY_DRIVES[_form].update({
        'pointAngleDeg': (0., 'geometry: round (ball) end, the force follows the envelope normal; no conical point'),
        'pointAreaMm2': (0., 'geometry: a burr has no chisel edge, so no indentation thrust at its apex'),
    })


def _hand_hold(entry):
    """Declare hand tracking at scene creation, after any tool-specific coupling."""
    roll = os.environ.get('RESECTIONLAB_NATIVE_HAND_ROLL', '1')
    if roll not in ('1', '2'):
        raise ValueError('RESECTIONLAB_NATIVE_HAND_ROLL must be 1 or 2')
    if roll == '2':
        entry['handRollRevision'] = 2
    revision = os.environ.get('RESECTIONLAB_NATIVE_HAND_HOLD', '1')
    if revision not in ('1', '2'):
        raise ValueError('RESECTIONLAB_NATIVE_HAND_HOLD must be 1 or 2')
    if revision == '2':
        # ASSUMED. The same tracking spring follows the hand on every tool. At
        # 56 N/mm the 8–15 N in the scalp fixture cost .14–.27 mm of travel.
        # Preserve each tool's axial limit and the old rigid interface law.
        entry.setdefault('couplingForceCapN', 10.)
        entry.update(handHoldRevision=2, interfaceStiffnessNPerMm=entry.get('couplingStiffnessNPerMm', 2.),
                     couplingStiffnessNPerMm=56.)
    return entry


def revision_of(name):
    """Read the opt-in law (default 1) for ``RESECTIONLAB_NATIVE_<name>``."""
    value = os.environ.get('RESECTIONLAB_NATIVE_' + name, '1')
    if name == 'BLADE':
        if value not in ('1', '2', '3'):
            raise ValueError('RESECTIONLAB_NATIVE_BLADE must be 1, 2 or 3')
    elif name in ('SCALP_LAW', 'SCRAPE'):
        if value not in ('1', '2', '3'):
            raise ValueError(f'RESECTIONLAB_NATIVE_{name} must be 1, 2 or 3')
    elif value not in ('1', '2'):
        raise ValueError(f'RESECTIONLAB_NATIVE_{name} must be 1 or 2')
    return int(value)


def _instrument_input(engine, name, tool):
    entry = {'id': str(name), **tool}
    if revision_of('BRING_PATH') == 2:
        entry['bringPathRevision'] = 2      # over soft tissue instead of through it (physics_clearance.way_over)
    if getattr(engine, '_operative', False):
        from . import surgical_cusa_flat_tip as flat

        # This resolves the operative revision, navigation alias and removal-field override in one place.
        params = engine.parameters({'instrument': name, 'parameters': {}})
        entry.update(CLOSURE_DEVICES.get(tool['effect'], {}))
        entry.update({key: value for key, (value, _) in STAY_DEVICES.get(name, {}).items()})
        if name in STAY_DEVICES and _stay_declared() >= 2:
            entry['stayBiteRevision'] = 2.
        if name in STAY_DEVICES and _stay_declared() >= 3:
            entry['stayTransferRevision'] = 2.
        if tool['effect'] in ('dissect', 'elevate'):
            entry['bluntSeparation'] = 1.
            plane = os.environ.get('RESECTIONLAB_NATIVE_EPIDURAL_PLANE', '1')
            if plane not in ('1', '2'):
                raise ValueError('RESECTIONLAB_NATIVE_EPIDURAL_PLANE must be 1 or 2')
            if plane == '2':
                if os.environ.get('RESECTIONLAB_NATIVE_PEEL') not in ('2', '3'):
                    raise ValueError('RESECTIONLAB_NATIVE_EPIDURAL_PLANE=2 needs PEEL=2 or 3')
                entry.update(bondReleaseRevision=2, bondReleaseClass=1 + INTERFACE_CLASSES.index('dura'))
        if tool['effect'] in ('probe', 'navigate'):
            entry['readoutRadiusMm'] = params['radiusMm']
            entry['mappingReadout'] = float(tool['effect'] == 'probe')
            # Sensing electrodes are not powered coagulators.
            entry['electrodePowerW'] = 0.
        index = params['operativeToolProfileV1']
        if name == 'navigation_pointer' and os.environ.get('RESECTIONLAB_NATIVE_POINTER') == '2':
            # The native scene freezes both the revision and the actual
            # assembly. Loading a recorded scene never consults the switch.
            from .surgical_tool_profiles import PROFILE_INDEX, NAVIGATION_BALL_RADIUS_MM
            index = PROFILE_INDEX[name]
            entry.update(pointerGeometryRevision=2, radiusMm=NAVIGATION_BALL_RADIUS_MM,
                         readoutRadiusMm=NAVIGATION_BALL_RADIUS_MM)
        if os.environ.get('RESECTIONLAB_NATIVE_FOOTPLATE') == '2':
            from .surgical_tool_profiles import PROFILE_INDEX
            if index == PROFILE_INDEX['craniotome_router']:
                index = PROFILE_INDEX['craniotome_dura_guard']
                entry['footplateRevision'] = 2
        shape = tool_shape_input(index, params.get('operativeToolAssemblyRevision', 1), params['jawOpeningMm'])
        if index == flat.profile_index():
            shape['flatTube'] = dict(start=(0., 0., -flat.exact_length(engine)), end=(0., 0., 0.),
                                     innerRadius=flat.inner_radius(engine), outerRadius=flat.outer_radius(engine),
                                     openBore=flat.open_bore(engine))
        entry['toolShape'] = shape
        cups = os.environ.get('RESECTIONLAB_NATIVE_CUP_SEAT')
        if sum(p['form'] == 'gripping-cup' for p in shape['parts']) == 2:
            if cups in ('2', '3'):
                entry['cupSeatRevision'] = int(cups)
            if os.environ.get('RESECTIONLAB_NATIVE_CUP_RELEASE') == '2':
                entry['cupReleaseRevision'] = 2
        # ASSUMED existing grasp defaults for the whole patch. No measured
        # jaw stiffness or clinical force limit is implied by this choice.
        if os.environ.get('RESECTIONLAB_NATIVE_APERTURE') == '2' and shape['maxAperture'] > 0:
            blunt = {'electrode', 'serrated-jaw', 'gripping-cup', 'fine-jaw', 'clip-seat',
                     'dressing-jaw', 'needle-jaw'}
            if sum(part['form'] in blunt for part in shape['parts']) == 2:
                entry.setdefault('gripForceCapN', 1.)
                entry.setdefault('gripStiffnessNPerMm', .1)
                entry['apertureRevision'] = 2
        for part in shape['parts']:
            drive = ROTARY_DRIVES.get(part['form'])
            if drive:
                entry.update({key: value for key, (value, _) in drive.items()})
                if os.environ.get('RESECTIONLAB_NATIVE_ROTARY') == '3':
                    entry['rotaryRevision'] = 3
                if os.environ.get('RESECTIONLAB_NATIVE_ROTARY_UNLOAD') == '2':
                    entry['rotaryUnloadRevision'] = 2
                if os.environ.get('RESECTIONLAB_NATIVE_ROTARY_CONTACT') == '2':
                    entry.update(rotaryRevision=3, rotaryUnloadRevision=2, rotaryContactRevision=2)
        if 'flatTube' in shape:
            entry.update(ultrasonic_numbers(engine))
        if revision_of('BONE_SURFACE') == 2:
            entry['boneSurfaceRevision'] = 2
        if os.environ.get('RESECTIONLAB_NATIVE_BURR_FACE') == '2':
            burr = next((p for p in shape['parts'] if p['form'] == 'fluted-burr'), None)
            if burr:
                # The same diameter and axial extent as the ball. Use the existing
                # closed cylinder for the working envelope, with no lumen or clutch.
                r = burr['radius']
                burr.update(a0=(0., 0., -r), b0=(0., 0., r))
                shape['flatTube'] = dict(start=burr['a0'], end=burr['b0'], outerRadius=r,
                                         innerRadius=.1, openBore=False)
                entry.update(rotaryRevision=3, rotaryUnloadRevision=2, rotaryContactRevision=2, burrFaceRevision=2)
        shoe = os.environ.get('RESECTIONLAB_NATIVE_SHOE_LEAD', '1')
        if shoe not in ('1', '2'):
            raise ValueError('RESECTIONLAB_NATIVE_SHOE_LEAD must be 1 or 2')
        if shoe == '2' and os.environ.get('RESECTIONLAB_NATIVE_ROUTER_SHOE') != '2':
            raise ValueError('RESECTIONLAB_NATIVE_SHOE_LEAD=2 needs ROUTER_SHOE=2')
        if os.environ.get('RESECTIONLAB_NATIVE_ROUTER_SHOE') == '2':
            flute = next((p for p in shape['parts'] if p['form'] == 'side-cutter'), None)
            if flute:
                # Assumed dimensions in mm. The closed cylinder replaces only the working
                # capsule for contact. The blunt shoe is tangent to its distal face and
                # its original nose is flush with the leading edge. The post trails along +X.
                entry.update(rotaryRevision=3, rotaryUnloadRevision=2, routerShoeRevision=2)
                shape['flatTube'] = dict(start=flute['a0'], end=flute['b0'], outerRadius=flute['radius'],
                                         innerRadius=.1, openBore=False)
                r, x, lead = .27, 1.15, 0.
                if shoe == '2':
                    # Rotatable duraguard US4071030A describes forward projection.
                    # No scale. Dimension assumed as one sample of the 1 mm fixture.
                    lead = .25
                    entry.update(shoeLeadRevision=2, assumedShoeLeadMm=lead, assumedShoeThicknessMm=2. * r)
                for part in shape['parts']:
                    if part['form'] == 'guard-post':
                        part.update(a0=(x, 0., flute['a0'][2]), b0=(x, 0., r), radius=r)
                    elif part['form'] == 'guard-foot':
                        part.update(a0=(x, 0., r), b0=(r - flute['radius'] - lead, 0., r), radius=r)
        if entry.get('rotaryRevision') == 3 and os.environ.get('RESECTIONLAB_NATIVE_ROTARY_PUNCTURE') == '2':
            entry['rotaryPunctureRevision'] = 2
        if any(part['form'] in SHARP_FORMS for part in shape['parts']):
            entry.update({key: value for key, (value, _) in BLADE_WEDGE.items()})
            blade = revision_of('BLADE')
            if blade >= 2 and any(part['form'] in BLADE_FORMS for part in shape['parts']):
                entry['bladeRevision'] = blade
                for part in shape['parts']:
                    if part['form'] in BLADE_FORMS:
                        part['radius'] = BLADE_2['radiusMm'][0]
                entry.update({key: value for key, (value, _) in BLADE_2.items() if key != 'radiusMm'})
            if revision_of('EDGE_BALANCE') == 2:
                entry['edgeBalanceRevision'] = 2
            if blade_stroke() and any(part['form'] in BLADE_FORMS for part in shape['parts']):
                entry['strokeRevision'] = blade_stroke()
        if any(part['form'] == 'scissor-edge' for part in shape['parts']):
            entry.update({key: value for key, (value, _) in SHARP_CAPACITY.items()})
            closing = os.environ.get('RESECTIONLAB_NATIVE_CLOSING_EDGE', '1')
            if closing not in ('1', '2', '3'):
                raise ValueError('RESECTIONLAB_NATIVE_CLOSING_EDGE must be 1, 2 or 3')
            if closing != '1':
                entry['closingEdgeRevision'] = int(closing)
        # Keep the interface spring set by the tool before either hand override.
        _hand_hold(entry)
        if 'bladeRevision' in entry and revision_of('BLADE_HOLD') == 2:
            entry.update({key: value for key, (value, _) in FIRM_BLADE_HOLD.items()})
        return entry
    return entry


def bone_punch_input():
    # Assumed capacity. The catalogue opening is the unloaded travel,
    # not a strength rating or a measured maximum bone thickness.
    from .surgical_tools import BONE_PUNCH
    from .surgical_tool_profiles import bone_punch_assembly
    entry = dict(BONE_PUNCH, toolShape=bone_punch_assembly(), biteRevision=1,
                 biteThicknessMm=1.5, biteForceN=80., biteShearRatio=.4)
    if os.environ.get('RESECTIONLAB_NATIVE_SHOE_LEAD') == '2':
        entry.update(punchDimensionsRevision=2, fk948bCatalogueWidthMm=1., fk948bCatalogueOpeningMm=8.,
                     assumedFootThicknessMm=1., assumedFootReachMm=1.35, assumedPostRadiusMm=.35,
                     assumedRamAxisOffsetMm=.85, otherDimensionsAssumed=1)
    return _hand_hold(entry)


def scene_from_engine(engine, *, material=True, cache=None, soft=True):
    """The native ``Scene`` of a Python engine: its labels, affine, label table and instrument catalogue (copies).

    With ``material`` and a removal field in the engine, the scene also carries the material grid's inputs
    (``material_input``; ``cache`` names a directory for its scene-static pia table). With ``soft`` and the grid, it
    also carries the soft-tissue regions and the registered pial vertices (``soft_input``)."""
    return _required().Scene(*scene_inputs(engine, material=material, cache=cache, soft=soft))


def scene_inputs(engine, *, material=True, cache=None, soft=True):
    """The positional arguments of ``native.Scene`` that ``scene_from_engine`` builds (plain Python and numpy values:
    a recorded native session keeps them to rebuild the same scene without the engine)."""
    scene = engine.scene
    cutting = cutting_properties(engine)
    density = density_properties(engine)
    regions = [{'id': int(region['id']), 'material': str(region['material']),
                **{key: value for key, value in region.items() if key not in ('id', 'material')},
                **cutting.get(int(region['id']), {}), **density.get(int(region['id']), {})}
               for region in scene.regions]
    table = instrument_table(engine)
    if table is not engine.tools:
        engine = copy.copy(engine)   # the caller's engine keeps its own tray
        engine.tools = table
    instruments = [_instrument_input(engine, name, tool) for name, tool in table.items()]
    if getattr(engine, '_operative', False) and os.environ.get('RESECTIONLAB_NATIVE_BONE_PUNCH') == '1':
        instruments.append(bone_punch_input())
    grid = material_input(engine, cache=cache) if material else None
    tissue = soft_input(engine) if soft and grid is not None else None
    from .surgical_position import describe_position
    position = engine.state.get('patientPosition')
    gravity = None if position is None else describe_position(position)['gravityRasMPerS2']
    fluid = fluid_input(engine) if grid is not None else None
    return (np.ascontiguousarray(scene.labels, dtype=np.uint16), np.ascontiguousarray(scene.affine, dtype=np.float64),
            regions, instruments, grid, tissue, gravity, fluid)


# --- unit P2b: the cutting family's parameters (physics/cutting.hpp) ---------------------------------------------------
# Per tissue class: (value, provenance). Gc in N/mm (= kJ/m^2), wedge resistance and strengths in MPa. Evidence levels
# follow manifests/physics-reference-cases-v1.json; anything not verified there is assumed-research. A class without
# a value is never cut by that law (missing evidence is not zero resistance).
ASSUMED = 'assumed-research'
# Assumed-research device loads and geometry; replace with paired pull-out, jaw
# force/footprint and wet-pad mass measurements. None is patient evidence.
CLOSURE_DEVICES = {
    'fixate': dict(plateStrengthN=10., plateReachMm=3.),
    'approximate': dict(threadStrengthN=1., threadStiffnessNPerMm=.1, biteReachMm=2.),
    'apply_clip': dict(clipForceN=.2, clipRadiusMm=1.),
    'place_dressing': dict(padRadiusMm=.95, padThicknessMm=.4, padMassKg=1.e-6),
}
# The lines that hold a flap open (physics/stay.hpp), opt-in: ``RESECTIONLAB_NATIVE_STAY=1`` adds their instruments to the scene.
# 2 also lets a bite fill itself with the tissue nearest the tip (``stayBiteRevision``), so what it holds does not hang on the roughness of the scan.
# 3 also gives a hand that takes an instrument off its arm the pull it had there (``stayTransferRevision``).
# 4 also records the initial rest length law on new bites (physics_episode.py).
# (value, provenance); forces in N, lengths in mm.
STAY_ENV = 'RESECTIONLAB_NATIVE_STAY'
STAY_DEVICES = {
    'scalp_hook': {
        'stayStiffnessN': (63.8, 'unverified-secondary: pull of a scalp retraction hook on 200 mm of elastic tubing, 63.8 N per '
                                 'unit strain (Quintana et al. 2025, J Neurol Surg B 86 S01, doi:10.1055/s-0045-1803346, as '
                                 'quoted by a search summary; the unit of strain is our reading)'),
        'stayPullN': (12., ASSUMED + ': inside the 6 to 13 N that the same line gives at 10 to 20 % stretch'),
        'stayStrengthN': (40., ASSUMED + ': elastic tubing does not break in use'),
        'stayBiteRadiusMm': (3., ASSUMED + ': the tissue a scalp hook gathers'),
        'stayMassKg': (.002, ASSUMED + ': a small steel hook'),
        'holdingForceN': (45., ASSUMED + ': the line is clipped to a bar on the head frame, which does not slip before the line '
                                         'breaks; the 5 N of a hand instrument on its arm let every flap spring back'),
    },
    'stay_suture': {
        'stayStiffnessN': (50., ASSUMED + ': 4-0 thread, 0.15 to 0.2 mm across, about 2 GPa'),
        'stayPullN': (2., ASSUMED + ': no measured pull of a dural stay suture was found'),
        'stayStrengthN': (5.9, 'verified-from-source: least average knot-pull strength of 4-0 class I nonabsorbable suture, '
                               '0.60 kgf (USP 35)'),
        'stayBiteRadiusMm': (1., ASSUMED + ': a bite about 1 mm from the edge'),
        'holdingForceN': (8., ASSUMED + ': the thread is clamped to the drape, which holds more than the thread'),
    },
}
# The pull a whole bite (half a ball of ``stayBiteRadiusMm``, stay.hpp) holds in each layer before it tears out (N). Neither is measured.
STAY_PURCHASE = {
    'scalp': (20., ASSUMED + ': more than the 6 to 13 N that hooks are used at'),
    'dura': (5., ASSUMED + ': below the roughly 10 N at which a stitch 2 mm from the edge would shear two strips of 0.7 mm dura '
                           'at its 7 MPa tensile strength'),
}


def _stay_declared():
    value = os.environ.get(STAY_ENV, '0')
    if value not in ('0', '1', '2', '3', '4'):
        raise ValueError(f'{STAY_ENV} must be 0, 1, 2, 3 or 4')
    return int(value)


def instrument_table(engine):
    """The engine's instruments, with those of the stay law where it is declared."""
    from .surgical_tools import RETAINING_TOOLS
    return {**engine.tools, **RETAINING_TOOLS} if _stay_declared() and getattr(engine, '_operative', False) else engine.tools


# Ordered pair: the first label supplies the one-sample opening, the second stays intact.
# Replace by work per detached area from hydrated, rate-matched peel coupons (subtract
# bending and friction). No separate periosteum in the host: scalp is the tied layer.
INTERFACE_ENERGY_N_PER_MM = {
    ('scalp', 'bone'): (.1, ASSUMED + ': pericranial interface proxy'),
    ('dura', 'bone'): (.05, ASSUMED + ': inner table'),
    ('membrane', 'brain'): (.002, ASSUMED + ': arachnoid plane'),
    ('membrane', 'dura'): (.002, ASSUMED + ': arachnoid plane'),
    ('tumour', 'brain'): (.001, ASSUMED + ': label interface only'),
}
INTERFACE_CLASSES = ('scalp', 'bone', 'dura', 'membrane', 'brain', 'tumour')
# Scalp law revision 2 (opt-in, ``RESECTIONLAB_NATIVE_SCALP_LAW=2``). Its three parts:
# * 22.5 MPa is the steep end of a tension curve that starts soft; bent, as a reflected flap is, the layer works at its soft
#   start. One linear modulus still stands for that curve.
# * Skin is tough, the fat and galea under it are less so.
# * Where the start names them, the two inner layers are told apart: pericranium is held to the bone and stays on it, and the
#   loose areolar tissue between it and the galea is where a scalp flap comes away. The names are read, never guessed.
SCALP_LAYERS = (('areolar', 'loose areolar tissue'), ('pericranium', 'pericranium'))
SCALP_LAW_2 = {
    'youngPa': (4.4e6, 'derived: initial modulus 3 mu of the Ogden fit to human scalp in tension at 15-100 /s, mu 1.48 MPa, '
                       'alpha 8.1 (Trotta and Ni Annaidh 2019, J Mech Behav Biomed Mater 100:103381, Table 6); slower loading '
                       'is softer still, NOT MEASURED for human scalp there; ASSUMED for this patient'),
    'tensileTearStrain': (.26, 'verified-from-source: stretch at failure of human scalp 1.22 to 1.37, median 1.26 (the same '
                               'paper, Table 2)'),
    'tiedLabels': ('bone', ASSUMED + ': tied to the pericranium where the start names it and to bone elsewhere'),
}
SCALP_LAW_2_TOUGHNESS = {
    'subcutaneous': (.94, ASSUMED + ': by thickness, .5 mm of galea at the skin value 2.79 and 3.5 mm of fat at .24 of it, the '
                                    'ratio of adipose tissue to dermis in tearing, 4.1 to 17 kJ/m^2 (Comley and Fleck 2010, '
                                    'porcine); no blade measurement of either'),
    'areolar': (.67, ASSUMED + ': the fat value above'),
    'pericranium': (2.79, ASSUMED + ': the skin value; NOT MEASURED'),
}
# Scalp law revision 3 (opt-in, ``RESECTIONLAB_NATIVE_SCALP_LAW=3``) is revision 2 with a stiffness of their own for the soft layers
# under the skin, with a viscosity, and with necks of a cut that part at any slant. Under 2 the whole thickness bends as one plate of skin.
# The skin keeps the 4.4 MPa of revision 2, which was measured on whole scalp.
SCALP_LAW_3_YOUNG_PA = {
    'subcutaneous': (.56e6, 'derived, by thickness: .5 mm of galea in 4 mm, the split SCALP_LAW_2_TOUGHNESS uses, the rest fat. Fat is '
                            '1.6 +/- .8 kPa at small and 11.7 +/- 6.4 kPa at large strain (human subcutaneous, uniaxial tension; Alkhouli '
                            '2013, doi 10.1152/ajpendo.00111.2013, abstract) and adds nothing. Galea ' + ASSUMED + ' at the skin value 4.4 MPa: '
                            'no measurement of it alone was found; range .28 to 1.1 MPa for a galea half to twice as stiff'),
    'areolar': (.25e6, ASSUMED + ': loose tissue is far softer (rat subcutaneous 2.75 to 4.77 kPa in tension; Iatridis 2003, doi 10.1080/03008200390244069, abstract), but the '
                                 'bond under this layer already carries its give, 1 mm at failure. Softer than .23 MPa the layer would pass the tear strain '
                                 'before that bond bears its .06 MPa and come apart at less than AREOLAR_PEEL_N_PER_MM; range .23 to .5 MPa'),
}
SCALP_LAW_3_VISCOSITY_S = (
    .1, ASSUMED + ' (range .03 to .3 s): shear viscosity over shear modulus, so a flap that is let go comes back in a few tenths of a second. '
        'Skin has no one such time: its damping over its stiffness is 1 to 2 ms at 10 to 60 Hz and a few micrometres (human forearm in '
        'vivo; Boyer 2007, abstract), while pulled skin relaxes over .31 to 1.9 s (mouse, abstract); no measurement of a released flap')
# Opt-in, ``RESECTIONLAB_NATIVE_SCRAPE=2``: a pressed elevator strips the pericranium off the bone where it is moved.
SCRAPE = {'scrapeNPerMm': (.3, ASSUMED + ' (range .1-1): N per mm of edge; no peel test of human calvarial periosteum was found'),
          'scrapePressN': (2., ASSUMED + ': under this press the elevator glides on the layer; NOT MEASURED')}
AREOLAR_PEEL_N_PER_MM = (.03, ASSUMED + ' (range .01-.1): loose areolar tissue parts under a finger; NOT MEASURED')


def scalp_layer(region):
    """The scalp layer a region's own name declares under scalp law 2, or None."""
    name = str(region.get('name', '')).lower()
    if revision_of('SCALP_LAW') < 2:
        return None
    return next((layer for layer, word in SCALP_LAYERS if name.startswith(word)),
                'subcutaneous' if name.startswith('subcutaneous') else None)
# The edge law's numbers per class (cutting.hpp, law 1): Gc in N/mm (= kJ/m^2) matched to the mode of the measurement
# (blade or wire cutting, not tearing), and H, the indentation hardness of the wedge term H x t (MPa). For soft tissue the
# opening of a cut is elastic and recoverable, so no plastic work is done on the flanks: H is 0 by declaration. Owner
# decision of 2026-12-14 on the amendment ``cuttingModeEvidenceDec14``.
SOFT_TISSUE_NO_PLASTIC_WEDGE = ('declared 0: the opening of a cut in soft tissue is elastic and recoverable, so the '
                                'wedge does no plastic work on the flanks (the modulus is not a hardness)')
CUTTING_PARAMETERS = {
    'bone': {
        'cuttingToughnessNPerMm': (3.4, 'verified-from-source: work of fracture 3.4 kJ/m^2, male femoral cortical bone '
                                        'at 35 y (Zioupos 1998, abstract; B2 grounding); femur is a proxy for skull'),
        'wedgeResistanceMPa': (413.3, 'verified-from-source: human cranial nanoindentation hardness HIT 413.329 +/- '
                                      '96.639 MPa at 77 y (Wang 2022, Table 2; 450.403 +/- 74.097 MPa at 51 y; adult '
                                      'means 398-450 MPa as read), the lower of the two adult means; one skull per age'),
    },
    'scalp': {
        'cuttingToughnessNPerMm': (2.79, 'verified-from-source (abstract only): skin resistance to fracture 2.79 +/- '
                                         '0.55 kJ/m^2, 8 samples, single sharp blade cutting skin under tension (Doran, '
                                         'McCormack, Macey 2004); species not stated (chicken skin per a secondary '
                                         'description, unverified-secondary); blade-cutting mode, matched to the edge law'),
        'wedgeResistanceMPa': (0., SOFT_TISSUE_NO_PLASTIC_WEDGE),
        'punctureStrengthMPa': (3.2, 'verified-from-source: native scalp UTS 3.2 MPa (Zwirner 2020, A3) used as the '
                                     'puncture pressure'),
    },
    'dura': {
        'cuttingToughnessNPerMm': (17., ASSUMED + ': dura cutting toughness NOT MEASURED (none found, searched '
                                        '2026-12-14); the dermis trouser-tear value (Comley 2010, a tearing mode) stands '
                                        'in for a collagenous membrane'),
        'wedgeResistanceMPa': (0., SOFT_TISSUE_NO_PLASTIC_WEDGE),
        'punctureStrengthMPa': (7., 'verified-from-source: dura tensile strength 7 MPa (Zwirner 2019, A2a) used as the '
                                    'puncture pressure'),
    },
    'brain': {
        'cuttingToughnessNPerMm': (.001, 'verified-from-source (preprint text; authors extrapolation): intrinsic '
                                         'toughness 0.1-1 J/m^2 of porcine brain by wire cutting (Terzano 2021); 1 J/m^2, '
                                         'the upper end of the estimate; wire, not blade, cutting'),
        'wedgeResistanceMPa': (0., SOFT_TISSUE_NO_PLASTIC_WEDGE),
        'punctureStrengthMPa': (.01, ASSUMED + ': brain puncture pressure NOT MEASURED (A1d); 10 kPa, the order of '
                                     'brain failure stress'),
        'bluntRevision': (2., ASSUMED + ': that blunt pressure injures brain without removing it; the pressure at which '
                              'pia opens under a blunt tool is NOT MEASURED. Bracket: a 2.5 mm sphere moves through '
                              'human cortex at 8 +/- 2 g (about 16 kPa; Howard 1999, abstract), ovine pia-arachnoid '
                              'fails at 2.7 +/- 0.8 MPa in tension. Retraction injury is ischaemic, from about 3 kPa over '
                              'minutes (animal, secondary), and has no agreed safe value (Roca and Ramorino 2023)'),
    },
    'vessel': {
        'cuttingToughnessNPerMm': (17., ASSUMED + ': vessel-wall cutting toughness NOT MEASURED (none found, searched '
                                        '2026-12-14); dermis trouser-tear stand-in (Comley 2010, a tearing mode)'),
        'wedgeResistanceMPa': (0., SOFT_TISSUE_NO_PLASTIC_WEDGE),
        'punctureStrengthMPa': (1., ASSUMED + ': vessel-wall puncture pressure NOT MEASURED; bracket: tensile strength of '
                                    'bridging veins 3.33 +/- 1.52 MPa along the vessel (Lee and Haut 1989, as tabulated in '
                                    'a bridging-vein review of KU Leuven), cortical arteries about four times weaker round '
                                    'the vessel than along it (Monson 2001, dissertation, preliminary there)'),
        'vesselWall': (1., 'material class vessel'),
        # F6c (cutting.hpp, vesselCutRevision 1): the edge law prices a vessel cell as a thin-walled tube, the wall's
        # cutting toughness times its share pi d t / A of the raster section; cuttingToughnessNPerMm above is then unused.
        'vesselCutRevision': (1., 'F6c: a vessel-wall label is a thin-walled tube within its cells: severing it cuts the '
                                  'wall section pi d t (d the segment calibre, t its wall), not the solid voxel'),
        'vesselWallCuttingToughnessNPerMm': (2.79, ASSUMED + ': blade (cutting-mode) toughness of the vessel wall NOT '
                                                  'MEASURED: no primary value opened (searched 2026-12-20; guillotine '
                                                  'blade tests exist for atherosclerotic plaque, Barrett 2016 Acta '
                                                  'Biomater 43:88-100 and Cunnane 2016 Acta Biomater 31:264-275, values '
                                                  'not in the abstracts). Taken equal to the skin cutting-mode value of '
                                                  'this table (Doran 2004, 2.79 kJ/m^2); range 0.5-17 N/mm, 17 being the '
                                                  'dermis tearing mode used before (tearing of collagenous membranes is '
                                                  'higher still: bovine pericardium initiation 13-16 kJ/m^2, Tang et al. '
                                                  '2025, Sci Adv 11:eadw0808, a tearing mode with fibre bridging that a '
                                                  'sharp edge does not engage)'),
        'wallThicknessRatio': (.1, ASSUMED + ': wall thickness over calibre of cerebral arteries and cortical veins NOT '
                                   'MEASURED in an opened primary source (Monson et al. 2003, J Biomech Eng 125:288-294, and '
                                   '2005, J Biomech 38:737-744, tested surgical cortical arteries and veins; dimensions not '
                                   'in the abstracts); range 0.05-0.2, one ratio for every vessel label (cortical veins are '
                                   'thinner-walled than arteries)'),
    },
}
# cutting.hpp section 3, on every soft label: past its strength over the tool's section, or its tear strain, a blunt or
# placed tool overloads tissue (recorded as injury) and clears none. Removing it made a retracted corridor out of deleted
# cortex, and the first touch of a blade (0.7 N on two sub-samples) opened dura that a pencil-point needle opens at 0.66-1 N.
CUTTING_PARAMETERS['dura']['bluntRevision'] = (2., ASSUMED + ': blunt pressure over 7 MPa of the tool\'s section is recorded, '
    'not opened. Check, not fitted: 25-27 G pencil-point needles open porcine dura at 0.66-1.0 N (Utsumi 2021, case A2b), '
    '3-8 MPa over the needle\'s section')
CUTTING_PARAMETERS['scalp']['bluntRevision'] = (2., ASSUMED + ': as dura, at the scalp strength above')
CUTTING_PARAMETERS['vessel']['bluntRevision'] = (2., ASSUMED + ': as dura, at the wall strength above; a vessel that a blunt '
    'tool would crush or burst is recorded as overloaded and does not bleed (NOT MODELLED)')
CUTTING_PARAMETERS['tumour'] = CUTTING_PARAMETERS['brain']
CUTTING_PARAMETERS['membrane'] = CUTTING_PARAMETERS['dura']

# Q3, rotary revision 2 (manifest amendment ``q3BoneDec14``; P4a's revision-1 values in ROTARY_REVISION_1 below).
# D2 (Ein-Afshar 2020, Fig. 3, 900 rpm, two-flute bits: 2.5 mm with 70 deg point and 25 deg helix, 3.2 mm with 80 and
# 35 deg): F = A_bit + Kf f_rev R sin(kappa), kappa half the point angle, fitted by least squares on the relative errors
# of the 12 readings (the gate is relative). Fitted separately the bits give 1088 and 1202 MPa; a free chip exponent
# gives 0.88 (absolute) or 1.27 (relative weights), so p = 1. A_bit is each bit's point (chisel) thrust: 149.9 and
# 10.4 N, i.e. 0.363 and 0.025 mm^2 at the indentation hardness below. No D1 data in the fit.
CUTTING_PARAMETERS['bone'].update({
    'specificCuttingEnergyJPerMm3': (.45421, ASSUMED + ': bovine peak-work proxy from 10.1155/2020/8817422, '
                                           'Table 2 and abstract, transferred to cortical tables'),
    'feedCoefficientMPa': (1169.1058, ASSUMED + ': fitted on D2 only (bovine, 12 approximate graph readings; SE 93 MPa): '
                                      'normal edge force per unit uncut chip area, projected on the feed by the '
                                      'cutting profile (revision 2)'),
    'chipExponent': (1., ASSUMED + ': D2 resolves no size effect between 17 and 100 um per tooth (free exponent '
                         '0.88-1.27 by weighting); below about 25 um orthogonal bone cutting shows one (Zawadzki 2022, '
                         'verified) that is not represented'),
    'indentationHardnessMPa': (413.3, 'verified-from-source: human cranial nanoindentation hardness HIT 413.3 MPa at '
                                      '77 y (Wang 2022, as wedgeResistanceMPa); the drill point\'s indentation pressure '
                                      '(revision 2); used for bovine D2 as a stand-in, only H x area is identified there'),
    'bendingStrengthMPa': (98., ASSUMED + ': A4b median at 2.5 m/s, extrapolated to quasi-static failure'),
    # B1 (December 20), thermal.hpp LIQUID COOLING: bone in contact with liquid of the fluid family (irrigant, blood, CSF)
    # loses heat at the irrigating tool's own assumed rate (Thermal::WET, 2 /s). The coupling is the change, not the number.
    'liquidCoolingPerS': (2., ASSUMED + ': the irrigating tool\'s cooling rate (thermal WET) applied to bone wetted by liquid'),
})
# P4a's rotary revision 1 (D2 least squares of F = R z 0.05 Kf (f_z / 0.05)^p, RMS 71 N, -55 to +117 % by reading,
# the diameter trend reversed). Not used by any scene this builder makes; a recorded scene keeps its own numbers.
ROTARY_REVISION_1 = {'feedCoefficientMPa': 1282.46, 'chipExponent': .569765}
CUTTING_PARAMETERS['diploe'] = dict(CUTTING_PARAMETERS['bone'])
for _key in ('specificCuttingEnergyJPerMm3', 'feedCoefficientMPa', 'bendingStrengthMPa', 'indentationHardnessMPa'):
    CUTTING_PARAMETERS['diploe'][_key] = (CUTTING_PARAMETERS['bone'][_key][0] * .2,
                                           ASSUMED + ': porous layer, one fifth of cortical proxy')
for _cls in ('brain', 'scalp', 'dura', 'vessel'):
    CUTTING_PARAMETERS[_cls].update({
        'specificCuttingEnergyJPerMm3': (.005, ASSUMED + ': soft rotary laceration work'),
        'feedCoefficientMPa': (10., ASSUMED + ': soft rotary thrust coefficient'),
        'chipExponent': (1., ASSUMED + ': linear soft rotary response'),
    })

# The other values of the manifest amendment of 2026-12-14 (``cuttingModeEvidenceDec14``) and the values they replaced.
# Same (value, provenance) form; NOT read by ``cutting_properties`` or the native law. Gc in N/mm (= kJ/m^2), hardness in MPa. Dura and vessel have no verified cutting-mode value (NOT MEASURED).
CUTTING_MODE_ALTERNATIVES = {
    'scalp': {
        'cuttingToughnessNPerMm_tearingMode': (17., 'verified-from-source: porcine dermis toughness 17 kJ/m^2 by trouser '
                                                    'tear (Comley 2010, abstract; B2 grounding); a TEARING mode (Mode III), '
                                                    'the edge law default until 2026-12-14'),
        'cuttingToughnessNPerMm_cuttingMode': (2.79, 'verified-from-source (abstract only): skin resistance to fracture '
                                                     '2.79 +/- 0.55 kJ/m^2, 8 samples, single sharp blade cutting skin under '
                                                     'tension (Doran, McCormack, Macey 2004); species, site and rate not read '
                                                     '(chicken skin per a secondary description, unverified-secondary)'),
    },
    'brain': {
        'cuttingToughnessNPerMm_cuttingMode': (.0001, 'verified-from-source (preprint text; authors extrapolation): intrinsic '
                                                      'toughness 0.1-1 J/m^2 (0.0001-0.001 N/mm) of porcine brain by wire '
                                                      'cutting, 0.05-0.5 mm wires at 5 mm/s, 19 C (Terzano 2021); value is the '
                                                      'low end of the range, apparent toughness is higher at speed'),
    },
    'bone': {
        'wedgeResistanceMPa_strengthProxy': (170., 'verified-from-source: fracture strength 170 MPa at 35 y (Zioupos '
                                                   '1998); the wedge term until 2026-12-14'),
        'wedgeResistanceMPa_indentationHardness': (413.3, 'verified-from-source: human cranial nanoindentation hardness HIT '
                                                          '450.403 +/- 74.097 MPa at 51 y and 413.329 +/- 96.639 MPa at 77 y, '
                                                          '20 mN, one skull per age (Wang 2022, Table 2); value is the 77 y '
                                                          'mean, the lower of the two adult means'),
    },
}
ULTRASONIC_PROVENANCE = {
    'ultrasonicBaseRateMm3PerSecond': 'cusaV4 baseRateMm3PerSecond, assumed-research',
    'aspirationCapacityMm3PerSecond': 'cusaV4 aspirationCapacityMm3PerSecond, assumed-research',
    'defaultAmplitude': 'cusaV4 defaultAmplitude, assumed-research',
    'defaultAspiration': 'cusaV4 defaultAspiration, assumed-research',
    'ultrasonicStrokeMm': 'removal declaration tipStrokeMm (sourced: up to 0.355 mm at 23 kHz, Integra CUSA Excel)',
    'suctionDrawMm': 'removal declaration suctionDrawMm, assumed-research',
    'fragmentationRelativeRate': 'cusaV4 relativeRate by tissue kind (assumed-research); spared kinds 0',
}


def _brain_labels(engine):
    try:
        return {label for region in soft_input(engine)['regions'] if region['name'] == 'brain'
                for label in region['labels']}
    except (IndexError, KeyError, AttributeError, ValueError):
        return set()


def cutting_class(region, brain_labels=()):
    """The cutting parameter class of a scene region (Python only: the native law sees numbers)."""
    material, name = str(region['material']), str(region.get('name', '')).lower()
    if material == 'bone':
        return 'bone'
    if material == 'vessel':
        return 'vessel'
    if material in ('dura', 'membrane'):
        return 'dura' if material == 'dura' or 'dura' in name else 'membrane'
    if material == 'tumor':
        return 'tumour'
    if material in ('soft_tissue', 'brain'):
        return 'brain' if int(region['id']) in brain_labels or material == 'brain' else 'scalp'
    return None


def cutting_properties(engine):
    """{label: numbers} of the cutting family: the class parameters above, the brain wedge resistance from the declared
    Hex8 modulus, and the CUSA tissue kind's relative rate and kind index where ``cusaV4`` is declared."""
    from . import surgical_cusa_v4 as cusa
    from . import surgical_tissue_mechanics_v4 as v4
    scene = engine.scene
    brain = _brain_labels(engine)
    mechanics = (getattr(engine, 'state', None) or {}).get(v4.FIELD) or {}
    law = {**v4._LAW, **(mechanics.get('material') or {})}
    profile = cusa.profile(engine) if cusa.PROPERTY in getattr(scene, 'properties', {}) else None
    kinds = cusa.FRAGMENTABLE + cusa.SPARED
    out = {}
    for region in scene.regions:
        label = int(region['id'])
        cls = cutting_class(region, brain)
        # Only explicit source labels identify cancellous tissue. Never infer layers from a planned cut.
        if cls == 'bone' and any(word in str(region.get('name', '')).lower() for word in ('diplo', 'cancellous')):
            cls = 'diploe'
        numbers = {}
        interface = 'bone' if cls == 'diploe' else cls
        if interface in INTERFACE_CLASSES:
            numbers['interfaceClass'] = 1 + INTERFACE_CLASSES.index(interface)
            if interface == 'bone':
                numbers['platePurchase'] = 1.
            if interface == 'scalp':
                numbers['clipPurchase'] = 1.
            if interface in ('scalp', 'dura', 'membrane'):
                numbers['threadPurchase'] = 1.
            if _stay_declared() and interface in STAY_PURCHASE:
                numbers['stayPurchaseN'] = STAY_PURCHASE[interface][0]
            for (layer, support), (energy, _) in INTERFACE_ENERGY_N_PER_MM.items():
                if layer == interface:
                    numbers[f'peelNPerMm{1 + INTERFACE_CLASSES.index(support)}'] = energy
        for key, (value, _) in CUTTING_PARAMETERS.get(cls, {}).items():
            if value is None and key == 'wedgeResistanceMPa':
                value = float(law['youngsModulusPa'][v4.tissue_class(region)] * law['modulusScale']) * 1e-6
            numbers[key] = float(value)
        if 'bluntRevision' in numbers and revision_of('INDENTATION') == 2:
            numbers['indentationRevision'] = 2.   # only a load-bearing contact row selects an element for indentation
        if cls == 'scalp' and revision_of('BONE_SURFACE') == 2:
            numbers['outsideBone'] = 1.   # which face of the skull is its outer one (bone_surface.hpp)
        layer = scalp_layer(region) if cls == 'scalp' else None
        if layer:
            numbers['cuttingToughnessNPerMm'] = SCALP_LAW_2_TOUGHNESS[layer][0]
        if layer == 'pericranium':
            # The support a flap comes away from, and thin cover of the bone for whatever slides on it.
            numbers.update(interfaceClass=float(1 + len(INTERFACE_CLASSES)), boneCover=1.)
            numbers.pop('clipPurchase', None)
            scrape = revision_of('SCRAPE')
            if scrape >= 2:
                numbers.update({key: value for key, (value, _) in SCRAPE.items()})
                if scrape == 3:
                    numbers['scrapeRevision'] = 3.
        elif cls == 'scalp' and revision_of('SCALP_LAW') >= 2:
            numbers[f'peelNPerMm{1 + len(INTERFACE_CLASSES)}'] = AREOLAR_PEEL_N_PER_MM[0]
            numbers['necksTear'] = revision_of('SCALP_LAW') - 1.   # the threads a cut leaves part when pulled (soft.hpp NECKS)
        if cls == 'scalp' and revision_of('SCALP_LAW') >= 2:
            numbers['tipOverloads'] = 1.   # an elevator parts the layers at their interfaces; pressed on skin it bruises
        if profile is not None:
            kind = cusa._region_kind(profile, region)
            if kind is not None:
                numbers['fragmentationKind'] = float(kinds.index(kind))
                numbers['fragmentationRelativeRate'] = float(profile['relativeRate'].get(kind, 0.))
        if numbers:
            out[label] = numbers
    return out


def ultrasonic_numbers(engine):
    """The ultrasonic face's numbers of the flat CUSA tube (cusaV4 profile and the removal declaration)."""
    from . import surgical_cusa_flat_tip as flat
    from . import surgical_cusa_v4 as cusa
    if cusa.PROPERTY not in getattr(engine.scene, 'properties', {}):
        return {}
    profile = cusa.profile(engine)
    declaration = flat.declaration(engine)
    return {'ultrasonicBaseRateMm3PerSecond': float(profile['baseRateMm3PerSecond']),
            'aspirationCapacityMm3PerSecond': float(profile['aspirationCapacityMm3PerSecond']),
            'defaultAmplitude': float(profile['defaultAmplitude']),
            'defaultAspiration': float(profile['defaultAspiration']),
            'ultrasonicStrokeMm': float(declaration['tipStrokeMm']),
            'suctionDrawMm': float(declaration['suctionDrawMm']),
            # F2: the rinse around the tip reaches the fluid ledger (physics/fluid_instruments.hpp). Declared with vesselRevision.
            **({'coaxialIrrigationMlPerMin': float(profile['defaultIrrigationMlPerMinute'])} if vessel_revision() else {})}


# --- unit P3a: weight (physics/soft.hpp WEIGHT, physics/rigid.hpp) ----------------------------------------------------
# Density per cutting class, kg/m^3: (value, provenance). 'posture:tissue' and 'posture:fluid' read the start's posture
# record (``patientPosition.tissueDensityKgPerM3`` and ``fluidDensityKgPerM3``, defaults 1040 and 1060 there); a start
# without a posture has no gravity, and its labels get no density (no weight, no inertia: the quasi-static law).
DENSITY_PARAMETERS = {
    'brain': ('posture:tissue', 'patientPosition.tissueDensityKgPerM3 of the start (soft tissue, 1040 by default; '
                                'surgical_position, unmeasured research posture)'),
    'scalp': ('posture:tissue', 'patientPosition.tissueDensityKgPerM3 of the start (soft tissue)'),
    'dura': ('posture:tissue', 'patientPosition.tissueDensityKgPerM3 of the start (soft tissue)'),
    'vessel': ('posture:fluid', 'patientPosition.fluidDensityKgPerM3 of the start (blood-filled vessel, 1060 by default)'),
    'bone': (1920., ASSUMED + ': cortical bone 1.92 g/cm^3 (ICRU Report 44 tissue composition, as recalled, not re-read); '
                    'diploe gets the same value (its lower cancellous density NOT MEASURED here)'),
}
DENSITY_PARAMETERS['tumour'] = DENSITY_PARAMETERS['brain']
DENSITY_PARAMETERS['membrane'] = DENSITY_PARAMETERS['dura']
# The brain floats in cerebrospinal fluid: its region is immersed at the start (soft.hpp WEIGHT, buoyancy).
CSF_DENSITY = (1000.59, 'verified-from-secondary: mean CSF density 1.00059 +/- 0.00020 g/ml at 37 C, 131 surgical '
                        'patients (Lui, Polis, Cicutti 1998, Can J Anaesth 45:297, abstract as quoted by a search '
                        'summary; 1.00054 g/ml in Schiffer 1999, Br J Anaesth 83:943); the brief\'s 1007 kg/m^3 is not '
                        'supported by these measurements')


def density_properties(engine):
    """{label: {'densityKgPerM3': value}} from the start's posture and DENSITY_PARAMETERS ({} without a posture)."""
    position = (getattr(engine, 'state', None) or {}).get('patientPosition')
    if position is None:
        return {}
    brain = _brain_labels(engine)
    posture = {'posture:tissue': float(position.get('tissueDensityKgPerM3', 1040.)),
               'posture:fluid': float(position.get('fluidDensityKgPerM3', 1060.))}
    out = {}
    for region in engine.scene.regions:
        entry = DENSITY_PARAMETERS.get(cutting_class(region, brain))
        if entry is not None:
            value = entry[0]
            out[int(region['id'])] = {'densityKgPerM3': float(posture.get(value, value))}
    return out


SOFT_MATERIALS = ('soft_tissue', 'brain', 'tumor')     # the Python Hex8's soft classes (surgical_tissue_mechanics_v3)
SLIDING_MATERIALS = ('bone', 'dura')


# Budday et al. Acta Biomaterialia 2017, Table 7 p.333, protocol 1 simultaneous
# fit to cycle-three elastic averages. W = 2 mu/alpha² (sum lambda_bar^alpha - 3).
# Units here are kPa. No SD of the simultaneous parameters was reported.
OGDEN_1 = {'C': (1.43, -19.), 'CR': (.66, -24.3), 'BG': (.70, -18.7), 'CC': (.35, -25.3)}
# Elastic cycle-average variant. Only CR is calibrated (bonded A1a, 1 mm).
# The existing native Ogden kernel already supports an empty memory vector.
OGDEN_ELASTIC = 'ogden-elastic-1'
ELASTIC_NU = .49
ELASTIC_CR_SCALE = .7192866084977152
BRAIN_LAW_ENV = 'RESECTIONLAB_NATIVE_BRAIN_LAW'
CONTACT_ENV = 'RESECTIONLAB_NATIVE_CONTACT'
SOFT_SOLVER_ENV = 'RESECTIONLAB_NATIVE_SOFT_SOLVER'   # S8: '2' declares the soft family's solver revision 2


def ogden_parameters(site, brain_law):
    mu, alpha = OGDEN_1[site]
    if brain_law == OGDEN_ELASTIC:
        return (mu * ELASTIC_CR_SCALE if site == 'CR' else mu), alpha
    if brain_law != 'ogden-1':
        raise ValueError('unknown Ogden brain law')
    return mu, alpha


def ogden_brain(region, labels, *, brain_law='ogden-1'):
    """Return an opt-in scene input. Only exact anatomical names override the existing grey/white classification."""
    from .surgical_tissue_mechanics_v4 import tissue_class
    if brain_law == OGDEN_ELASTIC:
        region = dict(region, poissonRatio=ELASTIC_NU, prony=[])
    by_id = {row['id']: row for row in labels}
    young, alpha, evidence = [], [], []
    for label in region['labels']:
        row = by_id[label]
        name = row.get('name', '').lower()
        cls = tissue_class({**row, 'name': name})
        sites = {'cerebral cortex': 'C', 'cortex': 'C', 'corona radiata': 'CR',
                 'basal ganglia': 'BG', 'corpus callosum': 'CC'}
        site = sites.get(name, 'CR' if cls == 'white' else 'C') if cls != 'tumour' else 'C'
        mu, exponent = ogden_parameters(site, brain_law)
        if cls == 'tumour':
            mu *= 1038. / 866.  # assumed transfer of the v4 indentation modulus ratio
        young.append(2000. * (1. + region['poissonRatio']) * mu)
        alpha.append(exponent)
        evidence.append({'label': label, 'fit': site, 'muKPa': mu, 'alpha': exponent,
                         'mapping': 'anatomical name' if name in sites and cls != 'tumour' else
                         'assumed-research: cortex times 1038/866' if cls == 'tumour' else
                         'assumed-research: ' + cls + ' proxy'})
    provenance = {'materialLaw': 'ogden-1', 'parameters': evidence,
                  'source': 'Budday Acta Biomater 2017 Table 7 simultaneous fit, verified-from-source',
                  'prony': 'assumed-research, retained from scene', 'baseProvenance': region.get('provenanceJson')}
    if brain_law == OGDEN_ELASTIC:
        # The scene digest binds this declaration as well as the actual native
        # constants. Keep ogden-1 provenance byte-for-byte on its own path.
        provenance.update(brainLaw=brain_law, crScale=ELASTIC_CR_SCALE,
                          source='Budday 2017 Table 7 simultaneous, CR scale and common nu calibrated on A1a only',
                          poissonRatio=ELASTIC_NU, prony='none, third-cycle elastic mean only')
    return dict(region, materialLaw='ogden-1', youngPa=young, ogdenAlpha=alpha,
                provenanceJson=json.dumps(provenance, sort_keys=True))


def soft_input(engine):
    """The soft-tissue scene inputs of a Python engine: the brain region and the registered pial vertices.

    Brain labels: the soft and tumour labels of the registered pial boundary's regions (``sourcePialBoundaryV1``),
    so scalp and other extracranial soft tissue never join the brain's system; without that record, every soft
    label. Moduli, Poisson ratio, Prony terms, support constants and strain thresholds: the start's declared Hex8
    material (``tissueMechanicsV3.material``), else revision 4's law; grey, white and tumour by region name as revision
    4 classifies them. Sliding labels: bone and dura (the material class, or a membrane named dura: the Python patch
    tests the class only, so a dura labelled 'membrane' gets no sliding support there). Pial vertices: the motion
    vertices of the registered pial surface with their float32 rest voxel coordinates.
    """
    from . import surgical_pial_boundary as pial
    from . import surgical_tissue_mechanics_v4 as v4
    scene = engine.scene
    by_label = {int(region['id']): region for region in scene.regions}
    record = engine.state.get('sourcePialBoundaryV1')
    soft = sorted(label for label, region in by_label.items() if region['material'] in SOFT_MATERIALS)
    if isinstance(record, dict) and record.get('regions'):
        soft = sorted(set(soft) & {int(label) for label in record['regions']})
    mechanics = engine.state.get(v4.FIELD) or {}
    law = {**v4._LAW, **(mechanics.get('material') or {})}
    declaration = mechanics.get('declaration') or {}
    young = [float(law['youngsModulusPa'][v4.tissue_class(by_label[label])] * law['modulusScale']) for label in soft]
    sliding = sorted(label for label, region in by_label.items()
                     if region['material'] in SLIDING_MATERIALS
                     or (region['material'] == 'membrane' and 'dura' in str(region.get('name', '')).lower()))
    provenance = {**v4.PROVENANCE, 'slidingLabels': 'bone and dura labels (class bone or dura, or a membrane named dura)',
                  'brainLabels': 'soft and tumour labels of the registered pial boundary regions',
                  'immersionDensityKgPerM3': CSF_DENSITY[1]}
    regions = [{'name': 'brain', 'labels': soft, 'youngPa': young, 'poissonRatio': float(law['poissonRatio']),
                'prony': [[float(r), float(t)] for r, t in law['prony']],
                'robinCoefficient': float(law['robinCoefficient']),
                'slidingPenaltyRatio': float(law['slidingPenaltyRatio']), 'slidingLabels': sliding,
                'cellsPerElement': int(declaration.get('cellsPerElement', 2)),
                'contusionStrain': float(law['contusionStrain']),
                'contusionDoseStrainSeconds': float(law['contusionDoseStrainSeconds']),
                'tensileTearStrain': float(law['tensileTearStrain']),
                'immersionDensityKgPerM3': CSF_DENSITY[0],
                'provenanceJson': json.dumps(provenance, sort_keys=True)}] if soft else []
    material_law = os.environ.get(BRAIN_LAW_ENV, 'linear-corotational')
    if material_law not in ('linear-corotational', 'ogden-1', OGDEN_ELASTIC):
        raise ValueError(f'{BRAIN_LAW_ENV} must be linear-corotational, ogden-1 or {OGDEN_ELASTIC}')
    if regions and material_law != 'linear-corotational':
        regions[0] = ogden_brain(regions[0], scene.regions, brain_law=material_law)
    out = {'regions': regions + layer_regions(engine, set(soft))}
    contact = os.environ.get(CONTACT_ENV, '1')
    if contact not in ('1', '4'):
        raise ValueError(f'{CONTACT_ENV} must be 1 or 4')
    if contact == '4':
        out['contactRevision'] = 4
    solver = os.environ.get(SOFT_SOLVER_ENV, '1')
    if solver not in ('1', '2', '3', '4', '5', '6'):
        raise ValueError(f'{SOFT_SOLVER_ENV} must be 1, 2, 3, 4, 5 or 6')
    if solver != '1':   # absent for revision 1, so earlier scenes keep their digest
        out['solverRevision'] = int(solver)
    if revision_of('SCALP_LAW') >= 2:
        out['failureRevision'] = 8   # each wall of a corner of the bone bears its own load, so a flap held over it comes to rest
    try:
        surface = pial._surface(scene)
    except (AttributeError, KeyError, ValueError):
        surface = None
    if surface is not None:
        vertices = np.asarray(surface.motion_vertices, np.int64)
        out['pialVertices'] = vertices.astype(np.uint32)
        out['pialIjk'] = np.ascontiguousarray(surface.ijk[vertices], dtype=np.float32)
    return out


# --- unit P3a stage 2: scalp and dura as deformable layers (physics/soft.hpp, one region each) -------------------------
# (value, provenance). Equilibrium moduli from the manifest's verified tension cases; everything else assumed-research.
LAYER_PARAMETERS = {
    'scalp': {
        'youngPa': (22.5e6, 'verified-from-source: native scalp elastic modulus 22.5 +/- 5.1 MPa in uniaxial tension '
                            '(Zwirner 2020, manifest case A3); no layer-resolved values (skin, subcutis, galea NOT '
                            'MEASURED), so every scalp label takes it'),
        'poissonRatio': (.45, ASSUMED + ': nearly incompressible soft tissue; scalp Poisson ratio NOT MEASURED'),
        'prony': ([], ASSUMED + ': no viscoelastic term (elastic layer); scalp relaxation NOT MEASURED here'),
        'tensileTearStrain': (.183, 'verified-from-source: strain at maximum force 18.3 +/- 3.4 % (Zwirner 2020, A3)'),
        'cellsPerElement': (2, 'element edge of two source cells (the scalp is 4 to 8 cells thick on PTNT_9458)'),
        'tiedLabels': ('bone', ASSUMED + ': tied to the pericranium and bone until the bone across is cut away or moves '
                               'with a body (the subgaleal plane is not represented; elevation NOT MODELLED)'),
    },
    'dura': {
        'youngPa': (70e6, 'verified-from-source: temporal dura elastic modulus 70 +/- 44 MPa in uniaxial tension '
                          '(Zwirner 2019, manifest case A2a)'),
        'poissonRatio': (.45, ASSUMED + ': dura Poisson ratio NOT MEASURED'),
        'prony': ([], ASSUMED + ': no viscoelastic term (elastic layer); dura relaxation NOT MEASURED here'),
        'tensileTearStrain': (.11, 'verified-from-source: strain at maximum force 11 +/- 3 % (Zwirner 2019, A2a; the '
                                   'paper also quotes 15 %)'),
        'cellsPerElement': (1, 'element edge of one source cell: the dura label is one cell thick (0.68 mm measured, '
                               'A2a)'),
        'tiedLabels': ('bone', ASSUMED + ': tied to the inner table everywhere it touches bone; the real attachment '
                               '(firm at sutures, separable elsewhere) is UNKNOWN for this patient'),
    },
}
LAYER_COMMON = {
    'robinCoefficient': (1.5, 'the brain region\'s far-field constant (revision 4), assumed-research for a layer'),
    'slidingPenaltyRatio': (100., 'the brain region\'s support penalty ratio, assumed-research'),
    'tiedPenaltyRatio': (100., ASSUMED + ': the support penalty ratio of the sliding support, applied to all components'),
    'contusionStrain': (1e9, 'not applicable: no contusion evidence for scalp or dura (NOT MEASURED); ledger off'),
}


def layer_regions(engine, brain=()):
    """The scalp and dura soft regions (``LAYER_PARAMETERS``): scalp labels are the soft-tissue labels outside the
    brain, dura the dura class (a membrane named dura). Neither is immersed: they carry their full weight in air."""
    scene = engine.scene
    by_class = {}
    for region in scene.regions:
        by_class.setdefault(cutting_class(region, brain), []).append(int(region['id']))
    bone = sorted(by_class.get('bone', []))
    out = []
    for name, classes in (('scalp', ('scalp',)), ('dura', ('dura',))):
        labels = sorted(label for cls in classes for label in by_class.get(cls, []))
        table, tied, law2 = LAYER_PARAMETERS[name], bone, name == 'scalp' and revision_of('SCALP_LAW') >= 2
        if law2:
            table = {**table, **SCALP_LAW_2}
            held = {int(region['id']) for region in scene.regions if scalp_layer(region) == 'pericranium'}
            labels, tied = [label for label in labels if label not in held], sorted({*bone, *held})
        if not labels:
            continue
        provenance = {key: text for key, (_, text) in {**table, **LAYER_COMMON}.items()}
        young = [float(table['youngPa'][0])] * len(labels)
        if law2 and revision_of('SCALP_LAW') == 3:
            layers = {int(region['id']): scalp_layer(region) for region in scene.regions}
            young = [SCALP_LAW_3_YOUNG_PA[layers[label]][0] if layers.get(label) in SCALP_LAW_3_YOUNG_PA else value for label, value in zip(labels, young)]
            provenance.update({f'youngPa.{layer}': text for layer, (_, text) in SCALP_LAW_3_YOUNG_PA.items()},
                              viscositySeconds=SCALP_LAW_3_VISCOSITY_S[1])
        out.append({'name': name, 'labels': labels, 'youngPa': young,
                    'poissonRatio': float(table['poissonRatio'][0]), 'prony': list(table['prony'][0]),
                    'robinCoefficient': LAYER_COMMON['robinCoefficient'][0],
                    'slidingPenaltyRatio': LAYER_COMMON['slidingPenaltyRatio'][0], 'slidingLabels': [],
                    'tiedPenaltyRatio': LAYER_COMMON['tiedPenaltyRatio'][0], 'tiedLabels': tied,
                    'cellsPerElement': int(table['cellsPerElement'][0]),
                    'contusionStrain': LAYER_COMMON['contusionStrain'][0], 'contusionDoseStrainSeconds': 1.,
                    'tensileTearStrain': float(table['tensileTearStrain'][0]), 'immersionDensityKgPerM3': 0.,
                    **({'drawnElements': True} if law2 else {}),
                    **({'viscositySeconds': SCALP_LAW_3_VISCOSITY_S[0]} if law2 and revision_of('SCALP_LAW') == 3 else {}),
                    'provenanceJson': json.dumps(provenance, sort_keys=True)})
        peel = os.environ.get('RESECTIONLAB_NATIVE_PEEL', '1')
        if peel not in ('1', '2', '3'):
            raise ValueError('RESECTIONLAB_NATIVE_PEEL must be 1, 2 or 3')
        if bone and peel in ('2', '3'):
            energy, provenance['peelEnergyNPerMm'] = (
                AREOLAR_PEEL_N_PER_MM if tied != bone else INTERFACE_ENERGY_N_PER_MM[name, 'bone'])
            provenance['peelStiffnessNPerMm3'] = ASSUMED + ': linear spring, 1 mm separation at failure'
            stiffness = 2. * energy
            if peel == '3' and name == 'dura':
                # Parameter revision of the same cohesive spring. The native scene
                # archives both its numeric stiffness and this provenance.
                opening = .125
                stiffness = 2. * energy / opening ** 2
                provenance.update(peelOpeningRevision=3, peelOpeningMm=opening,
                                  peelStiffnessNPerMm3=ASSUMED + ': RMS failure opening of half a 0.25 mm sample. '
                                  'PMID 484154 reports adhesion force per width, no critical stretch.')
            out[-1].update(peelRevision=2, peelEnergyNPerMm=energy, peelStiffnessNPerMm3=stiffness,
                           provenanceJson=json.dumps(provenance, sort_keys=True))
    return out


MATERIAL_TABLE_RECIPE = 1
MATERIAL_CACHE = 'RESECTIONLAB_PHYSICS_MATERIAL_CACHE'   # a directory for the scene-static pia table (optional)
_material_tables = {}


def _closest_batched(p, triangles):
    """``surgical_material_boundary._closest_points_reference`` with one triangle set per point: the same
    elementwise operations in the same order, so the same bits. p (m, 3), triangles (m, k, 3, 3) -> (m, k, 3)."""
    a, b, c = triangles[:, :, 0, :], triangles[:, :, 1, :], triangles[:, :, 2, :]
    p = p[:, None, :]
    ab, ac, ap = b - a, c - a, p - a
    d1, d2 = np.sum(ab * ap, -1), np.sum(ac * ap, -1)
    bp = p - b
    d3, d4 = np.sum(ab * bp, -1), np.sum(ac * bp, -1)
    cp = p - c
    d5, d6 = np.sum(ab * cp, -1), np.sum(ac * cp, -1)
    va, vb, vc = d3 * d6 - d5 * d4, d5 * d2 - d1 * d6, d1 * d4 - d3 * d2
    shape = a.shape
    result, done = np.empty(shape), np.zeros(shape[:2], bool)

    def put(mask, value):
        nonlocal done
        mask = mask & ~done
        if mask.any():
            result[mask] = np.broadcast_to(value, shape)[mask]
            done |= mask
    put((d1 <= 0) & (d2 <= 0), a)
    put((d3 >= 0) & (d4 <= d3), b)
    with np.errstate(divide='ignore', invalid='ignore'):
        v = np.where(d1 - d3 != 0, d1 / (d1 - d3), 0.)
        put((vc <= 0) & (d1 >= 0) & (d3 <= 0), a + v[..., None] * ab)
        put((d6 >= 0) & (d5 <= d6), c)
        w = np.where(d2 - d6 != 0, d2 / (d2 - d6), 0.)
        put((vb <= 0) & (d2 >= 0) & (d6 <= 0), a + w[..., None] * ac)
        w2 = np.where((d4 - d3) + (d5 - d6) != 0, (d4 - d3) / ((d4 - d3) + (d5 - d6)), 0.)
        put((va <= 0) & ((d4 - d3) >= 0) & ((d5 - d6) >= 0), b + w2[..., None] * (c - b))
        denominator = va + vb + vc
        safe = np.where(denominator != 0, denominator, 1.)
        v2, w3 = vb / safe, vc / safe
        put(np.ones(shape[:2], bool), a + ab * v2[..., None] + ac * w3[..., None])
    return result


def _far_status(tab, centres, candidates):
    """``_Table._compute``'s status of cells whose candidate set is only their 16 nearest centroids (no centroid
    within the clip reach): every such cell is farther than the clip limit, so it is UNKNOWN (untrusted nearest),
    EXTERIOR (outside the pia: no material) or FAR (full)."""
    from . import surgical_material_boundary as boundary
    status = np.empty(len(centres), np.int64)
    for start in range(0, len(centres), 20000):
        points, chosen = centres[start:start + 20000], candidates[start:start + 20000]
        closest = _closest_batched(points, tab.triangles[chosen])
        difference = points[:, None, :] - closest
        distances = np.sqrt(np.sum(difference * difference, axis=2))
        rows = np.arange(len(points))
        nearest = np.argmin(distances, axis=1)
        best = distances[rows, nearest]
        ties = distances <= best[:, None] + 1e-7
        direction = np.einsum('mk,mkj->mj', ties.astype(float), tab.normals[chosen])
        outward = np.einsum('mj,mj->m', difference[rows, nearest], direction)
        trusted = ~np.any((distances <= best[:, None] + .02) & ~tab.surface.trusted[chosen], axis=1)
        status[start:start + 20000] = np.where(~trusted, boundary.UNKNOWN,
                                               np.where(outward > 0., boundary.EXTERIOR, boundary.FAR))
    return status


def _pia_rows_reference(engine, tab):
    """(cells, int8 values (m, 64)) of every labelled cell whose pia distance row is not all +127, as the engine's
    per-scene table ``surgical_material_boundary._Table`` gives them. Cells whose candidate triangles include one
    within the clip reach are evaluated by the table itself; the others (no centroid within reach, so no material
    is clipped and only the side matters) by ``_far_status``, the same arithmetic batched."""
    from . import surgical_material_boundary as boundary
    labels = engine.scene.labels.ravel()
    pial = np.flatnonzero(np.isin(labels, tab.regions))
    if not len(pial):
        return np.empty(0, np.int64), np.empty((0, 64), np.int8)
    index = np.column_stack(np.unravel_index(pial, engine.scene.shape)).astype(float)
    centres = index @ tab.affine[:3, :3].T + tab.affine[:3, 3]
    reach = tab.half_diagonal + max(tab.h, tab.clamp) + tab.surface.extent
    tree = tab.surface.tree
    first, _ = tree.query(centres, k=1)
    near = first <= reach
    cells, values = [], []
    if near.any():
        _, _, rows = tab.info(pial[near].tolist())
        keep = np.any(rows != 127, axis=1)
        cells.append(pial[near][keep])
        values.append(rows[keep])
    if (~near).any():
        _, nearest = tree.query(centres[~near], k=min(16, tree.n))
        status = _far_status(tab, centres[~near], np.sort(nearest.reshape(-1, min(16, tree.n)), axis=1))
        exterior = pial[~near][status == boundary.EXTERIOR]
        cells.append(exterior)
        values.append(np.full((len(exterior), 64), -127, np.int8))
    cells, values = np.concatenate(cells), np.concatenate(values)
    order = np.argsort(cells)
    return cells[order].astype(np.int64), np.ascontiguousarray(values[order], dtype=np.int8)


def _pia_rows(engine, tab, workers=4):
    """Pass the registered rest triangles and their source support to the scene builder once."""
    tree = tab.surface.tree
    return _required().pia_table(engine.scene.labels, tab.affine, tab.regions.tolist(), tab.triangles,
                                 tab.surface.trusted, tree.indices, tree.leafsize, tab.orientation, tab.surface.extent,
                                 tab.half_diagonal + max(tab.h, tab.clamp), tab.clamp, tab.quantum, workers)


def material_input(engine, *, cache=None, reference=False):
    """The material grid's scene inputs of a Python engine with a removal field (None without one).

    Rest material: the native pia-clipped-v1 table, else full labelled cells. ``reference=True`` or
    ``RESECTIONLAB_REFERENCE_PATHS=pia-table`` selects the Python builder. Only that builder writes the
    reference files, which both paths can read. ``cache=False`` bypasses both memory and disk caches.
    Time zero: the field's partly taken cells, the engine's ``removed`` list (in its order) and the field's
    sub-samples removed per label. Refused: another sub-sample count than 4 (by the native scene) and the
    front laws pia-clipped-v2/-v3 and the label boundary, whose uncut distances the native grid does not hold.
    """
    from . import reference_paths
    from . import surgical_material_boundary as boundary
    from . import surgical_removal_field as rf

    field = rf.state(engine)
    if field is None:
        return None
    declaration = field['declaration']
    law = declaration.get('materialBoundary')
    if law not in (None, boundary.LAW) or declaration.get('labelBoundary') is not None:
        raise ValueError(f'PHYSICS_MATERIAL_UNSUPPORTED: material boundary {law} is not held by the native grid')
    n = int(declaration['subSamplesPerAxis'])
    record = field.get('materialBoundaryV1') or {}
    metadata = {'schema': boundary.VIEW_SCHEMA, 'sceneId': engine.scene.identity, 'wordBits': rf.WORD_BITS,
                'bitOrder': rf.BIT_ORDER, 'pialDistanceEncoding': 'int8, value*q mm, positive inside material; clamp +-127',
                'pialDigests': record.get('pialDigests'), 'declaration': copy.deepcopy(declaration)}
    cells, values, quantum = np.empty(0, np.int64), np.empty((0, 64), np.int8), 0.
    if law == boundary.LAW and n == 4:
        tab = boundary.table(engine)
        quantum = float(tab.quantum)
        key = hashlib.sha256(json.dumps([MATERIAL_TABLE_RECIPE, engine.scene.identity, record.get('pialDigests'),
                                         record.get('workingGridDigest'), law, n], sort_keys=True).encode()).hexdigest()
        reference = reference or reference_paths.use_reference('pia-table')
        held = None if reference or cache is False else _material_tables.get(key)
        folder = os.environ.get(MATERIAL_CACHE) if cache is None else cache
        path = Path(folder) / f'material-table-{key[:24]}.npz' if folder else None
        if held is None and path is not None and path.exists():
            with np.load(path) as stored:
                held = stored['cells'], stored['values']
        if held is None:
            held = _pia_rows_reference(engine, tab) if reference else _pia_rows(engine, tab)
            if reference and path is not None:
                path.parent.mkdir(parents=True, exist_ok=True)
                partial = path.with_suffix('.partial.npz')
                np.savez(partial, cells=held[0], values=held[1])
                partial.replace(path)
        if cache is not False and not reference:
            _material_tables[key] = held
            while len(_material_tables) > 2:
                _material_tables.pop(next(iter(_material_tables)))
        cells, values = held
    start = sorted(int(c) for c in field['cells'])
    masks = []
    for cell in start:
        words = [int(w) for w in field['cells'][str(cell)]]
        masks.append(words[0] | (words[1] << 32) if len(words) == 2 else 0)
    return {'subSamplesPerAxis': n, 'bandMm': float(declaration.get('bandMm', 2.)), 'pialDistanceQuantumMm': quantum,
            'law': law or 'none', 'declarationJson': json.dumps(metadata, sort_keys=True),
            'piaCells': cells, 'piaValues': values,
            'startEmptied': np.asarray([int(c) for c in engine.state['removed']], np.int64),
            'startCells': np.asarray(start, np.int64), 'startMasks': np.asarray(masks, np.uint64),
            'startRemovedByLabel': {int(k): int(v) for k, v in field['removedByLabel'].items() if v}}


def moved_body_cells(engine):
    """{body id: ascending cells} of the operative exposure bodies the engine has moved off their rest pose (a folded
    dura or scalp flap, a parked bone flap): material the native grid holds where it lay, owned by the body
    (``MaterialGrid.set_owner``), so the soft tissue takes no support from it. Body ids are 1 + the body's index in
    the scene's exposure declaration; {} without one."""
    from . import surgical_exposure_geometry as exposure
    declared = engine.scene.properties.get(exposure.PROPERTY, {}).get('bodies', {})
    bodies = (engine.state.get(exposure.PROPERTY) or {}).get('bodies', {})
    out = {}
    for index, name in enumerate(declared):
        if name in bodies and not exposure._at_rest(bodies[name]):
            out[index + 1] = np.unique(np.asarray(declared[name].get('cells', ()), np.int64))
    return out


def hands_from_engine(engine):
    """The initial hands of a native world from a Python engine's ``state['slots']``."""
    hands = {}
    for slot in ('left', 'right'):
        state = engine.state['slots'][slot]
        hands[slot] = {'instrument': str(state['instrument']),
                       'position': [float(v) for v in state['position']],
                       'quaternion': [float(v) for v in state['quaternion']],
                       'inserted': bool(state.get('inserted')), 'active': bool(state.get('active')),
                       'parameters': {str(k): float(v) for k, v in (state.get('parameters') or {}).items()
                                      if type(v) in (int, float)}}
    return hands


# --- unit P5a: the wet field's parameters (physics/fluid.hpp) ----------------------------------------------------------
# (value, provenance). Evidence levels follow manifests/physics-reference-cases-v1.json (amendment ``wetFieldDec14``).
# The class pressures and the heart-to-site height come from the start when it declares them (its vesselBleedingV1
# parameters and patientPosition), keeping their own provenance; the values here are the declared fallbacks.
# Q3 (manifest amendment ``q3SealDec14``): relative least squares of S / r_i against the three E4a group means at 35 N
# (mbar -> N/mm^2: x 1e-4): S = sum a_i / sum a_i^2, a_i = 1 / (r_i P_i). The fit is in tests/test_physics_fluid.py.
SEAL_STRENGTH_N_PER_MM = .0530847
FLUID_PARAMETERS = {
    'solidDisplacementRevision': (1., 'F4: exclude posed solids at sub-sample centres, including open tube walls'),
    'bloodDensityKgPerM3': (1060., 'fixture constant of E2/E3 (manifest), not verified in this task'),
    'bloodViscosityPaS': (.0035, 'fixture constant of E2/E3 (manifest; Newtonian, outside the Pries 1994 microvessel '
                                 'regime)'),
    'irrigantDensityKgPerM3': (1005., ASSUMED + ': 0.9 % saline about 1.005 g/mL, not verified in this task'),
    'irrigantViscosityPaS': (.00069, 'unverified-secondary: water at 37 C about 0.69 mPa s (standard property tables, '
                                     'recalled, not re-read); isotonic saline taken equal'),
    'csfDensityKgPerM3': (CSF_DENSITY[0], CSF_DENSITY[1]),
    'csfViscosityPaS': (.00069, ASSUMED + ': cerebrospinal fluid taken as water at 37 C; NOT MEASURED here'),
    'arterialPressureMmHg': (90., ASSUMED + ': mean arterial pressure at heart level (the start\'s vesselBleedingV1 '
                                  'meanArterialPressureMmHg when it has one); pial arterial pressure NOT MEASURED'),
    'venousPressureMmHg': (10., ASSUMED + ': cortical venous pressure at heart level (the start\'s vesselBleedingV1 '
                                'corticalVenousPressureMmHg when it has one)'),
    'heartToSiteXMm': (0., 'posture: the site above the heart along gravity (patientPosition '
                           'siteHeightAboveHeartEstimateMm, unmeasured research posture); 0 without a posture'),
    'heartToSiteYMm': (0., 'posture (as heartToSiteXMm)'),
    'heartToSiteZMm': (0., 'posture (as heartToSiteXMm)'),
    'entranceLossK': (1., 'declared entrance kinetic loss of E2 (manifest)'),
    'regionMarginMm': (8., ASSUMED + ': the tracked liquid region reaches 8 mm past every edit'),
    'retainedFilmMm': (.05, ASSUMED + ': a wetting film thinner than 50 um is held on its floor by surface tension and '
                            'does not spread, and a contact line advances onto a dry cell only from a film at least '
                            'twice that thick (film retention and pinning on tissue NOT MEASURED)'),
    'frontCfl': (1., 'numerical: a front enters at most one dry cell per substep; the substep follows the largest '
                     'velocity of the implicit solve (h <= CFL L / v)'),
    'maxSubsteps': (16., 'numerical: substep bound per tick'),
    'maxFallSweeps': (32., 'numerical: bound on the explicit fall-routing sweeps per substep (each moves a quantum at '
                           'most one cell)'),
    'woundJoinMm': (2., ASSUMED + ': cut cells of one segment within 2 mm of an open wound widen it'),
    'clotHalfTimeS': (0., 'off: no sourced time law of clot formation in a surgical wound (NOT MEASURED)'),
    'electrodePowerW': (5., ASSUMED + ': delivered bipolar power; generator settings and tissue impedance NOT MEASURED'),
    'electrodeMaxGapMm': (3., ASSUMED + ': electrode tips this close with tissue between them pass current'),
    'desiccationC': (100., 'analytic: water boils at 100 C at 1 atm; dried tissue takes no current (declared)'),
    'arrheniusFrequencyPerS': (7.39e39, 'unverified-secondary: tissue coagulation rate coefficient widely quoted for '
                                        'protein denaturation (recalled, source not opened in this task)'),
    'arrheniusActivationJPerMol': (2.577e5, 'unverified-secondary: activation energy paired with '
                                            'arrheniusFrequencyPerS (recalled, not opened)'),
    'sealStrengthNPerMm': (SEAL_STRENGTH_N_PER_MM, 'calibrated on E4a only (Kirschbaum 2016, 35 N, all three calibre '
                                                   'groups at their mid calibres 3.5, 9.5 and 15 mm, least squares on '
                                                   'the relative errors of Laplace P = S / r: +4.4, +3.4, -8.9 %; group '
                                                   'values 0.0508-0.0583, SE about 3 %; 0.0474 with 1/r-weighted '
                                                   'calibres); E4b held out'),
    'irrigationMaxMlPerMin': (10., ASSUMED + ': full irrigation flow of an instrument without its own number'),
    # F6 (fluid.hpp section 3): a wound bleeds at the flow its supply delivers. Method after Boisvert et al. 2013 (IEEE
    # Trans Biomed Eng 60:1013-1022, abstract read: pressures and flows on the MRA vessel graph completed with virtual
    # vessels from the principle of minimum work); steady and lumped here.
    'bleedingSupplyRevision': (2., 'F6e: the wounds of a vessel are one resistance network: one unseen tree per inlet '
                                   '(a connected group of face cells), the proximal one fully, the others retrogradely; '
                                   'revision 1 below gave every wound and stump a whole tree. F6: '
                                   'vessel leaves the scene, in series with the declared tree beyond the graph and '
                                   'the E2 orifice; a fragment with no cell on the face of the scene (connectivity '
                                   'UNKNOWN) is fed through that tree alone; an unfed stump bleeds nothing (ASSUMED no '
                                   'collateral)'),
    'supplyPathRevision': (1., 'F6f: the network\'s centreline paths counted in integer nanometres per step, a tie between '
                               'inlets going to the lower inlet group, so each cell\'s (path, inlet) label is unique; the '
                               'labels are kept between updates and repaired from the cells a wound removes (reference path '
                               'fluid-supply-rebuild: the same bytes). 0, the scene default: F6e\'s paths in floating point '
                               'rebuilt for the whole segment on every change (kept for its recordings)'),
    # F7 (fluid.hpp section 1): the solve revision is a numerical declaration of the same law: its error is stated against the present
    # law in docs/rehearsal-performance.md (F7). 0 on a scene without it, so every earlier recording and archive replays on the law it
    # was made under (reference path fluid-cold-start). ``fluidSteadyRevision`` (the carried pool) is NOT declared here: it is opt-in
    # (scene number, ``set_steady_revision`` or RESECTIONLAB_FLUID_REVISIONS) until its entry test is accepted as a default.
    'fluidSolveRevision': (1., 'F7: each pass of the pressure solve starts from the better of the level and the previous '
                               'substep\'s heads, and the cells the last substep had to switch to conduits are switched '
                               'from the start (kept only if the solved head reaches their ceiling): the same systems solved '
                               'to the same residual tolerance in fewer iterations'),
    'supplyReferenceFlowMlPerMin': (35., 'veins and UNKNOWN vessels take this ARTERIAL reference tree too (ASSUMED: no '
                                         'venous cut-flow source opened); verified (paper): median cut flow of the superficial temporal artery, distal '
                                         'end cut, measured "with no resistance" by a microvascular flow meter: 35.0 '
                                         'mL/min, IQR 21.0-48.8, range 6-98, n = 257 (Eun IS, Park IS 2024, J Korean '
                                         'Neurosurg Soc 67:158-165, PMC10924909); IQR -40/+39 %'),
    'supplyReferenceCalibreMm': (1.8, 'verified (paper): median STA diameter 1.8 mm (0.7-3.0), micro-gauge, same series '
                                      '(Eun and Park 2024)'),
    'supplyReferencePressureMmHg': (90., ASSUMED + ': driving pressure of the reference cut flow (the series reports no '
                                         'blood pressure); 70-105 mmHg moves the tree resistance -22/+17 %'),
    'supplyRetrogradeFraction': (.5, ASSUMED + ': a distal stump (an inlet group other than the proximal one) is fed '
                                     'retrogradely or through collaterals at this fraction of an unseen tree\'s '
                                     'conductance; no source opened; range 0 (no supply) to 1 (a second proximal feeder)'),
    'floorCalibreLowFraction': (.5, ASSUMED + ': a calibre at the grid floor is UNKNOWN below it; the low end of its range '
                                    'is half the floor (a vessel thin enough to mark a voxel only by partial volume)'),
    'floorCalibreHighFraction': (2., 'the scene\'s calibre estimator (surgical_vessel_bleeding.CALIBRE_ESTIMATOR, local '
                                     'thickness): a vessel not resolved at the grid is thinner than two voxels'),
    'supplyCalibreExponent': (3., ASSUMED + ': the cut flow of the unseen tree scales as d^3 (Murray 1926: flow '
                                  'proportional to d^3 in a minimum-work tree, as in Boisvert 2013); Eun 2024 diameter '
                                  'groups rise less steeply, so with exponent 1 a 1 mm vessel would deliver 3.2 times '
                                  'more (uncertainty)'),
}
# Vessels that deform (physics/vessels.hpp). Opt-in: ``RESECTIONLAB_NATIVE_VESSELS=1`` declares ``vesselRevision`` 1 in a new scene.
# Without it a scene, its digest and its recordings are what they were.
VESSELS_ENV = 'RESECTIONLAB_NATIVE_VESSELS'
VESSEL_PARAMETERS = {
    'vesselRevision': (1., 'F2: vessels are chains of 2 mm steps with a wall, a bed and stumps (physics/vessels.hpp)'),
    'veinModulusMPa': (6.43, 'verified (review table): human bridging vein, Monson, 6.43 +- 3.44 MPa; range of the review 6.4-30.7 '
                             '(Famaey et al., Structural and mechanical characterisation of bridging veins, Table 3)'),
    'veinWallMm': (.05, 'verified (review table): bridging vein wall 0.05 +- 0.02 mm (Lee); range 0.03-0.12 (Famaey Table 1); at most '
                        'a quarter of the calibre'),
    'arteryModulusMPa': (25.7, 'derived: cerebral arteries bear about twice the stress of veins at half the stretch at failure '
                               '(Monson 2003, PMID 12751292, abstract), so four times the vein\'s modulus'),
    'arteryWallRatio': (.1, ASSUMED + ': wall over calibre of a pial artery'),
    'wallPoissonRatio': (.45, ASSUMED + ': nearly incompressible wall'),
    'tearStretchVein': (1.51, 'verified (abstract): ultimate stretch of human parasagittal bridging veins 1.51 +- 0.24, independent of '
                              'rate (Lee and Haut 1989, PMID 2808439)'),
    'tearStretchEntry': (1.25, 'verified (review table): specimens that include the junction with the sinus part at 25 +- 8 % (Delye '
                               '2006, PMID 17311180); 29.8 +- 13.3 % in Monea 2014 (PMID 24463477)'),
    'tearStretchArtery': (1.25, 'derived: half the vein\'s strain at failure (Monson 2003, PMID 12751292, abstract)'),
    'vesselBedNPerMm3': (.0126, ASSUMED + ': the pia-arachnoid normal traction modulus of soft.hpp (Benko 2021, PMID 34020233) taken '
                                'for a vessel\'s bed, all round its touching area'),
    'sinusCalibreMm': (3.5, ASSUMED + ': a venous label this wide or wider is a dural sinus: held by dura and bone, rigid'),
    'venousReferenceFlowMlPerMin': (232., 'verified (abstract): superior sagittal sinus flow 232 +- 75 mL/min in 20 healthy adults (de '
                                          'Boorder 2004, PMID 15131315); NOT MEASURED in this patient'),
    'venousReferenceCalibreMm': (6.2, 'the calibre that flow is taken for: this patient\'s sinus is up to 6.2 mm wide on the scan'),
    'venousCalibreExponent': (3.5, ASSUMED + ': Q proportional to d^n through that sinus and 1.1 cm/s in 0.6-2 mm cortical veins (Driver '
                                   '2020, PMC7214844); a 2.4 mm vein carries 8 mL/min, plausible range 3 (velocity alone) to 13.5 (n = 3)'),
    'venousStumpRiseMmHg': (9.5, 'verified (abstract): rise of the pressure upstream of an occluded cortical vein, mean over 29 '
                                 'hemispheres of dogs, groups 5.5, 7.7, 11.2 and 16.4 mmHg (Yoshimoto 1997, PMID 9120634); human NOT MEASURED'),
    'sinusOutletDropMmHg': (2., ASSUMED + ': pressure from the site to the unseen outflow of the sinus at its normal flow; it limits what '
                                'runs back out of an opened sinus'),
}


def vessel_revision():
    value = os.environ.get(VESSELS_ENV, '0')
    if value not in ('0', '1'):
        raise ValueError(f'{VESSELS_ENV} must be 0 or 1')
    return int(value)


VESSEL_KINDS = {'artery': 1, 'vein': 2, 'sinus': 2}


def fluid_input(engine):
    """The wet field's scene inputs (``FluidSceneInput``): the start's vessel segments (vesselBleedingV1: connected
    vessel-label components with a class and a nominal calibre), its vessel labels and their class by region name,
    and FLUID_PARAMETERS with the start's own class pressures and posture height where it declares them."""
    scene = engine.scene
    numbers = {key: float(value) for key, (value, _) in FLUID_PARAMETERS.items()}
    provenance = {key: text for key, (_, text) in FLUID_PARAMETERS.items()}
    profile = scene.properties.get('vesselBleedingV1') or {}
    params = profile.get('parameters') or {}
    for mine, theirs in (('arterialPressureMmHg', 'meanArterialPressureMmHg'),
                         ('venousPressureMmHg', 'corticalVenousPressureMmHg')):
        if theirs in params:
            numbers[mine] = float(params[theirs])
            provenance[mine] = f'start vesselBleedingV1.{theirs} ({(profile.get("sources") or {}).get(theirs, ASSUMED)})'
    position = engine.state.get('patientPosition')
    if position is not None:
        from .surgical_position import describe_position
        described = describe_position(position)
        g = np.asarray(described['gravityRasMPerS2'], float)
        up = -g / np.linalg.norm(g)
        height = float(described['siteHeightAboveHeartEstimateMm'])
        for axis, value in zip('XYZ', up * height):
            numbers[f'heartToSite{axis}Mm'] = float(value)
    spacing = np.linalg.norm(np.asarray(scene.affine, float)[:3, :3], axis=0)
    voxel = float(abs(np.linalg.det(np.asarray(scene.affine, float)[:3, :3])))
    traced = {}
    if vessel_revision():
        numbers.update({key: float(value) for key, (value, _) in VESSEL_PARAMETERS.items()})
        provenance.update({key: text for key, (_, text) in VESSEL_PARAMETERS.items()})
        # A vein traced on the patient's scan brings its own calibre (the median over its stations).
        for branch in (scene.properties.get('corticalVeinEstimateV1') or {}).get('branches', ()):
            traced[str(branch['name'])] = float(np.median(branch['diameterMm']))
            provenance[f'calibre:{branch["name"]}'] = 'measured on this patient\'s contrast scan by one reader, unreviewed (corticalVeinEstimateV1)'
    names = {int(region['id']): str(region.get('name', '')) for region in scene.regions}
    flat = np.asarray(scene.labels).reshape(-1) if traced else None
    segments = []
    for row in profile.get('segments') or ():
        cells = np.unique(np.concatenate([np.arange(start, start + count, dtype=np.int64)
                                          for start, count in row['runs']]))
        calibre = float((row.get('calibreMm') or {}).get('medialMedian') or spacing.min())
        if traced:
            calibre = traced.get(names.get(int(flat[cells[0]]), ''), calibre)
        segments.append({'id': str(row['id']), 'kind': VESSEL_KINDS.get(row.get('kind'), 0), 'calibreMm': calibre,
                         'lengthMm': max(calibre, len(cells) * voxel / (math.pi * calibre ** 2 / 4.)), 'cells': cells})
    labels = {}
    for region in scene.regions:
        if region.get('material') == 'vessel':
            name = str(region.get('name', '')).lower()
            labels[int(region['id'])] = next((k for word, k in VESSEL_KINDS.items() if word in name), 0)
    floor = float(spacing.min())
    floored = sum(1 for row in segments if row['calibreMm'] <= floor * (1. + 1e-9))
    provenance['segmentCalibre'] = (f'UNKNOWN for {floored} of {len(segments)} segments: their calibre is the grid floor '
                                    f'({floor:g} mm; medialMedian or spacing.min()), range floorCalibreLowFraction to '
                                    f'floorCalibreHighFraction of it; the wound reports its flow at both ends')
    return {'segments': segments, 'vesselLabels': labels, 'numbers': numbers,
            'provenanceJson': json.dumps(provenance, sort_keys=True)}
