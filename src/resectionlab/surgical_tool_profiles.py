"""Fixed distal instrument profiles for the generated operative-exposure scene.

All coordinates are local mm; +Z points towards tissue. The two native contact
roles are deliberately separate from the render forms: guards and insulated
limbs obstruct motion, while only the exposed blades/tips produce contacts.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json

# Stable explicit indices are replay data. Never derive them from a dictionary's order.
PROFILE_IDS = (
    'cranial_drill', 'cusa', 'brain_retractor', 'scalpel', 'periosteal_elevator',
    'craniotome', 'dural_scissors', 'dissector', 'frazier_suction', 'bipolar_forceps',
    'micro_scissors', 'tumor_forceps', 'bone_flap_holder', 'irrigation', 'cortical_probe',
    'subcortical_probe', 'membrane_forceps', 'raney_clip_applier', 'dressing_forceps',
    'needle_driver', 'fixation_driver',
    # Anatomy-scale distal profiles, appended for instrument geometry revision 3.
    'scalpel_long_blade', 'craniotome_router',
    # Flat-faced CUSA tube, selected only by the removal field's cusaTipRevision 2.
    'cusa_flat_tip',
    # Native pointer geometry revision 2. Preserve all recorded profile indices.
    'navigation_pointer',
    # Craniotome with a dura guard, selected only by a scene's ``footplateRevision`` 2.
    'craniotome_dura_guard',
)
PROFILE_INDEX = {name: index for index, name in enumerate(PROFILE_IDS, 1)}
# Medtronic Navigation 9732296 long pointer, 2.5 mm ball diameter.
# https://accessgudid.nlm.nih.gov/devices/00885074416922
# The shaft, handle and tracking reference remain research assumptions.
NAVIGATION_BALL_RADIUS_MM = 1.25
# Instrument geometry revision 3 keeps every revision 2 device except these two,
# whose distal working lengths reach through real scalp and skull thickness.
REVISION_3_PROFILES = {'scalpel': 'scalpel_long_blade', 'craniotome': 'craniotome_router'}
# Instruments that are a hook or needle in another instrument's jaws have that instrument's body.
CARRIED_BY = {'scalp_hook': 'needle_driver', 'stay_suture': 'needle_driver'}
# assumed-research: a No. 10/No. 22 class blade presents roughly 20-30 mm of
# cutting edge. 22 mm is assigned so the full scalp (up to 11 mm on the 1 mm
# host grid) lies on the edge with the shaft outside the tissue.
LONG_BLADE_EDGE_MM = 22.
# assumed-research: footed craniotome routers carry a side-cutting flute long
# enough for the full calvarial thickness. 14 mm is assigned to clear the
# 3-10 mm host skull with the guard post inside the cut trough.
ROUTER_FLUTE_MM = 14.
# assumed-research outer radius of the flat CUSA tube (2 mm outer diameter);
# published neurosurgical microtip bores are 1.14-1.9 mm (FDA GUDID). The exact
# body is the solid cylinder r <= this radius, z <= 0 with a flat face at z = 0
# (surgical_cusa_flat_tip). The capsules below lie inside that cylinder.
CUSA_FLAT_TIP_RADIUS_MM = 1.
# Distal length of the flat tube tested exactly (translation exact, rotation
# bounded); the shaft capsule starts behind it so its conservative swept
# inflation never grazes the walls of the tube's own cut.
CUSA_FLAT_TIP_EXACT_LENGTH_MM = 12.


# The dura guard of ``craniotome_dura_guard`` (mm, assumed-research; no maker's drawing was found). A plate wider than
# the 1.5 mm cutter closes its end, so what the plate pushes aside cannot reach the flute, and the nose falls away from
# the bone ahead of the cut. US 6506199 describes a footplate at 100-135 degrees to its stem: the nose here is at 129.
# US 4340060 describes a narrow leading tip that parts the dura and a wider heel that depresses it. The whole guard is
# 3.3 mm long, so it enters through the 4 mm burr's own hole.
GUARD_POST_MM = (1.15, .26)          # offset behind the cutter's axis, radius
GUARD_PLATE_MM = (.24, .5, .32)      # depth of its centre plane, half width between edge centres, edge radius
GUARD_NOSE_MM = (-.55, -1.55, .8)    # where the nose starts and ends ahead of the axis, its fall


def operative_profile(instrument, revision):
    """Profile index of one operative instrument under an instrument geometry revision."""
    instrument = CARRIED_BY.get(instrument, instrument)
    name = REVISION_3_PROFILES.get(instrument, instrument) if revision == 3 else instrument
    return PROFILE_INDEX[name]


def profile_segments(index, aperture_mm):
    """Return (local A, local B, radius, contact role, render form) capsules.

    Each endpoint is affine in aperture. Interpolation at the middle aperture
    with a quarter aperture-change inflation encloses the entire jaw sweep.
    """
    if type(index) is not int or not 1 <= index <= len(PROFILE_IDS):
        raise ValueError('UNKNOWN_OPERATIVE_TOOL_PROFILE')
    name = PROFILE_IDS[index-1]
    half = aperture_mm/2
    parts = []
    def part(a, b, radius, form, role='working'):
        parts.append((tuple(a), tuple(b), radius, role, form))
    def shaft(end, radius=.5):
        part((0,0,-40), (0,0,end), radius, 'shaft', 'shaft')
    def axial(start, end, radius, form, role='working'):
        part((0,0,start), (0,0,end), radius, form, role)

    if name == 'cranial_drill':
        shaft(-4, .9)
        axial(-4,-1.7,.8,'chuck','shaft')
        axial(0,0,2.,'fluted-burr')
    elif name == 'craniotome':
        shaft(-5, .85)
        axial(-5,0,.75,'side-cutter')
        part((1.55,0,-5),(1.55,0,.7),.34,'guard-post','shaft')
        part((1.55,0,.7),(-.55,0,.7),.36,'guard-foot','shaft')
    elif name == 'craniotome_router':
        # The revision 1 cutter, post and foot, with the flute and post lengthened.
        flute = -ROUTER_FLUTE_MM
        shaft(flute, .85)
        axial(flute,0,.75,'side-cutter')
        part((1.55,0,flute),(1.55,0,.7),.34,'guard-post','shaft')
        part((1.55,0,.7),(-.55,0,.7),.36,'guard-foot','shaft')
    elif name == 'craniotome_dura_guard':
        flute = -ROUTER_FLUTE_MM
        (behind, post), (deep, half_width, edge), (start, end, fall) = GUARD_POST_MM, GUARD_PLATE_MM, GUARD_NOSE_MM
        shaft(flute, .85)
        axial(flute,0,.75,'side-cutter')
        part((behind,0,flute),(behind,0,deep),post,'guard-post','shaft')
        part((behind,0,deep),(start,0,deep),edge,'guard-foot','shaft')
        part((start,0,deep),(end,0,deep+fall),edge,'guard-foot','shaft')
        for side in (-1,1):
            part((.5,side*half_width,deep),(start,side*half_width,deep),edge,'guard-foot','shaft')
            part((start,side*half_width,deep),(end+.3,side*.5*half_width,deep+.75*fall),edge,'guard-foot','shaft')
    elif name == 'scalpel_long_blade':
        # The revision 1 bevel pair scaled along the edge; the belly keeps its offset.
        heel = -LONG_BLADE_EDGE_MM
        joint = heel*2.4/5.8
        shaft(heel)
        part((0,0,heel),(-.55,0,joint),.48,'blade-heel')
        part((-.55,0,joint),(0,0,0),.42,'blade-point')
    elif name == 'cusa':
        shaft(0)
        axial(0,0,1.5,'aspiration-lumen')
    elif name == 'cusa_flat_tip':
        # Inner capsules of the flat tube; the hemispherical ends never pass the face.
        radius = CUSA_FLAT_TIP_RADIUS_MM
        shaft(-CUSA_FLAT_TIP_EXACT_LENGTH_MM, radius)
        axial(-radius,-radius,radius,'flat-annular-tip')
    elif name in ('frazier_suction','irrigation'):
        radius=1.5 if name=='frazier_suction' else .55
        shaft(-4,radius)
        axial(-4,0,radius,'suction-lumen' if name=='frazier_suction' else 'irrigation-nozzle')
    elif name == 'scalpel':
        shaft(-5.8)
        # Two joined bevels provide a continuous cutting edge in the local X/Z plane.
        part((0,0,-5.8),(-.55,0,-2.4),.48,'blade-heel')
        part((-.55,0,-2.4),(0,0,0),.42,'blade-point')
    elif name in ('dural_scissors','micro_scissors'):
        length=5. if name=='dural_scissors' else 3.5
        shaft(-length)
        axial(-length,-length,.52,'pivot','shaft')
        for side in (-1,1):
            part((0,side*.09,-length),(side*half,side*.09,0),.3,'scissor-edge')
        if name=='dural_scissors':
            part((-half,-.09,0),(-half,-.09,0),.38,'blunt-toe')
    elif name in ('brain_retractor','periosteal_elevator'):
        broad=name=='brain_retractor'
        width, length=(6.,5.) if broad else (3.,3.)
        shaft(-length)
        # Each strip encloses a longitudinal slice through the thin paddle.
        strips=6 if broad else 3
        for i in range(strips):
            x=width*((i+.5)/strips-.5)
            part((x,0,-length),(x,0,0),.54,'paddle-strip')
    elif name in ('dissector','subcortical_probe','fixation_driver'):
        shaft(-3)
        end=(.6,0,0) if name=='dissector' else (0,0,0)
        form={'dissector':'blunt-hook','subcortical_probe':'probe-tip','fixation_driver':'driver-bit'}[name]
        part((0,0,-3),end,.48,form)
    elif name=='navigation_pointer':
        # The distal pole is the tracked point
        # (local origin), one radius beyond the centre of the ball.
        r = NAVIGATION_BALL_RADIUS_MM
        shaft(-r)
        axial(-r, -r, r, 'probe-tip')
    elif name=='cortical_probe':
        shaft(-4)
        for side in (-1,1):
            part((0,0,-4),(side*.68,0,-1),.24,'insulated-arm','shaft')
            part((side*.68,0,-1),(side*.68,0,0),.32,'electrode')
    else:
        shaft(-8)
        tip_radius, form={
            'bipolar_forceps':(.25,'electrode'),
            'tumor_forceps':(.35,'serrated-jaw'),
            'bone_flap_holder':(.54,'gripping-cup'),
            'membrane_forceps':(.28,'fine-jaw'),
            'raney_clip_applier':(.55,'clip-seat'),
            'dressing_forceps':(.36,'dressing-jaw'),
            'needle_driver':(.32,'needle-jaw'),
        }[name]
        for side in (-1,1):
            part((0,0,-8),(side*(.8+half*.5),0,-3),.38,
                 'insulated-arm' if name=='bipolar_forceps' else 'forceps-arm','shaft')
            part((side*(.8+half*.5),0,-3),(side*half,0,0),tip_radius,form)
    return tuple(parts)


def profile_geometry_hash(index):
    """Bind the complete piecewise rigid geometry and its linear aperture law."""
    endpoints = [profile_segments(index, jaw) for jaw in (0.,12.)]
    contract = ['operative-distal-segments-mm-v1', PROFILE_IDS[index-1], [0.,12.], endpoints]
    return 'sha256:'+sha256(json.dumps(contract,separators=(',',':'),allow_nan=False).encode()).hexdigest()

# Total outer axial extent and the depth of the shaft-to-handle junction in mm.
# Sources and dimensional assumptions are identified in the surgical toolbox API.
# Radius bounds the transverse grip body (individual arms in a paired spring grip).
ASSEMBLIES = {
    'cranial_drill':(172.,70.,9.,'motor'),
    'craniotome':(172.,70.,9.,'motor'),
    'cusa':(194.,80.,10.,'ultrasonic'),
    'frazier_suction':(180.,100.,4.,'suction'),
    'irrigation':(155.,75.,3.2,'suction'),
    'scalpel':(143.,43.,4.2,'flat'),
    'brain_retractor':(185.,82.,4.2,'flat'),
    'periosteal_elevator':(165.,65.,4.3,'flat'),
    'dissector':(175.,76.,3.,'pencil'),
    'cortical_probe':(165.,72.,3.8,'pencil'),
    'navigation_pointer':(165.,72.,3.8,'pencil'),
    'subcortical_probe':(165.,72.,3.8,'pencil'),
    'fixation_driver':(136.,48.,6.5,'driver'),
    'bipolar_forceps':(195.,75.,2.1,'spring'),
    'tumor_forceps':(160.,62.,1.8,'spring'),
    'bone_flap_holder':(165.,65.,2.5,'ring'),
    'membrane_forceps':(150.,60.,1.6,'spring'),
    'raney_clip_applier':(165.,55.,2.6,'ring'),
    'dressing_forceps':(155.,62.,1.8,'spring'),
    'needle_driver':(180.,65.,2.1,'spring'),
    'dural_scissors':(170.,65.,2.1,'ring'),
    'micro_scissors':(155.,62.,1.7,'spring'),
    # Revision 3 distal profiles mount on the unchanged handle and handpiece.
    'scalpel_long_blade':(143.,43.,4.2,'flat'),
    'craniotome_router':(172.,70.,9.,'motor'),
    'craniotome_dura_guard':(172.,70.,9.,'motor'),
    # The flat tube mounts on the unchanged ultrasonic handpiece.
    'cusa_flat_tip':(194.,80.,10.,'ultrasonic'),
}


def proximal_segments(index):
    name = PROFILE_IDS[index-1]
    length, neck, radius, style = ASSEMBLIES[name]
    shaft_radius = profile_segments(index, 0.)[0][2]
    result = []
    def member(a, b, r, form):
        result.append((a,b,r,'shaft',form))
    member((0,0,-40),(0,0,-neck),shaft_radius,'proximal-shank')
    if style in ('spring','ring'):
        width = 4. if style=='spring' else 8.5
        if style=='ring':
            pivot = length-29
            for sign in (-1,1):
                member((0,0,-neck),(sign*width,0,-pivot),radius,'lever-arm')
                # A filled capsule encloses each transverse finger loop and
                # its central void; collision remains deliberately conservative.
                member((sign*width,0,-pivot),(sign*width,0,-length+7.5),7.5,'finger-loop')
        else:
            for sign in (-1,1):
                bend=(sign*width,0,-(neck+length)/2)
                member((0,0,-neck),bend,radius,'spring-grip')
                member(bend,(0,0,-length+radius),radius,'spring-grip')
    elif style=='suction':
        # Slight bend and a thickened proximal valve/hose connector. Tubing
        # starts after the terminal socket and is outside this rigid body.
        bend=(5.,0.,-neck-13)
        member((0,0,-neck),bend,shaft_radius,'angled-neck')
        member(bend,(5.,0.,-length+radius),radius,'valve-grip')
    else:
        form={'motor':'motor-handpiece','ultrasonic':'ultrasonic-handpiece',
              'flat':'flat-handle','pencil':'pencil-grip','driver':'driver-grip'}[style]
        member((0,0,-neck),(0,0,-length+radius),radius,form)
    return tuple(result)


def assembly_segments(index, aperture_mm, revision):
    distal=profile_segments(index,aperture_mm)
    if revision==1:
        return distal
    if revision!=2:
        raise ValueError('UNKNOWN_OPERATIVE_ASSEMBLY_REVISION')
    return distal+proximal_segments(index)


@dataclass(frozen=True)
class SuctionMouth:
    """Finite local research cannula, separate from the conservative capsule."""

    start: tuple
    end: tuple
    inner_radius_mm: float
    outer_radius_mm: float


def frazier_suction_mouth():
    """Stock Frazier aperture used by opted-in acquisition and display."""
    parts = profile_segments(PROFILE_INDEX['frazier_suction'], 0.)
    (a, b, radius, _, _), = (part for part in parts if part[4] == 'suction-lumen')
    # The hollow stock research profile is inside the native guard envelope.
    outer = .94 * radius
    return SuctionMouth(a, b, .68 * outer, outer)


def assembly_geometry_hash(index):
    endpoints=[assembly_segments(index,jaw,2) for jaw in (0.,12.)]
    contract=['operative-full-device-segments-mm-v2',PROFILE_IDS[index-1],[0.,12.],endpoints]
    return 'sha256:'+sha256(json.dumps(contract,separators=(',',':'),allow_nan=False).encode()).hexdigest()


def bone_punch_assembly():
    """Opt-in native profile, outside the numbered operative geometry revisions.

    FK948B catalogue width and opening. All other dimensions are assumptions.
    The rod slides axially above a fixed shoe. Its end advances by changing
    aperture and its rear stays inside the fixed head. Local +X is the bite.
    """
    parts = []

    def member(a, b, radius, form, *, working=False, slides=False):
        parts.append(dict(a0=a, b0=b, a1=(0., 0., 0.), b1=(0., 0., -1. if slides else 0.),
                          radius=radius, role='working' if working else 'shaft', form=form))

    member((0., 0., -40.), (0., 0., -11.), .85, 'shaft')
    member((0., 0., -11.), (0., 0., .5), .35, 'guard-post')
    member((0., 0., .5), (.85, 0., .5), .5, 'guard-foot', working=True)
    member((.85, 0., -11.), (.85, 0., -.5), .5, 'blunt-toe', working=True, slides=True)
    member((0., 0., -40.), (0., 0., -140.), .85, 'proximal-shank')
    member((0., 0., -140.), (-10., 0., -188.), 3., 'lever-arm')
    member((0., 0., -140.), (11., 0., -183.), 3., 'lever-arm')
    return dict(profileId='bone_punch', parts=parts, distalCount=4, minAperture=0.,
                maxAperture=8., defaultAperture=8.)
