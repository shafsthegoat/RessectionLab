# Rehearsal performance · Opening the skull from the intact head (B1, December 20)

Part of [Rehearsal performance](../rehearsal-performance.md).

### Opening the skull from the intact head (B1, December 20)

**Driver correction on December 27.** Earlier `--steps o` trials used the newest engine pose for feedback and
could pick a surface behind a tool. Treat their results as development diagnostics. For this programme the
driver now reads the displayed instrument in the last drawn frame and the hand card. It withdraws the right
instrument before a surface pick, checks both hands are out of view and checks the pointed pixel again before
**F**, including after a tray change. It chooses the kerf and bridge points before insertion. Missing or
obstructed frames block a pick. The `opening.picks` rows record pixels and frame serials. Use
`node --test desktop/electron/live-episode-session.test.cjs` to check the draw, withdrawal and refusal cases.

**What a user can do today on the intact PTNT_9458 head, through the ordinary controls only.** The hidden harness
`--sandbox --session --steps o --opening SPEC.json` (`desktop/electron/sandbox-opening.cjs`) does each step through
the controls: F with the pointer on the field, W and S, the arrows, Q and E, Space, G, L and the tray. Nothing is
authored in the engine. The arc, holes and kerf are places the driver picks on the displayed surface, off the planned
line (its centre is 5 mm from the planned one, its radii are its own). Window 1440 × 900, hidden.

| Step (o1440d, 1440 × 900, hidden; load 4.0, swap 2.2 GiB) | Result | Seconds | Published-frame tick p50 / p95 / max ms | What the app said | Still (opened) |
| --- | --- | ---: | --- | --- | --- |
| Scalpel arc, 24 mm, 270° off the planned line: 2 passes, blade turned into the cut (Q/E), W tapped, drawn with the arrows | **FAIL**: nicks only; nothing reaches bone | 459 | 0.45 / 30 / 415; the world fell 913 ticks behind for ~30 s (worst 10 s window 2.5 ticks/s) | *Nothing happened: no tissue in the cutting region*; *2.2 mm above the surface* | `o-incision`: a few nicks along the arc and planned line, the blade above the skin |
| Scalp flap: tumor forceps at the flap's edge, G, pull back | **FAIL**: no grip (nothing incised) | 30 | 0.75 / 410 / 414 | no holding line | `o-scalp-flap` |
| Burr holes 1 and 2: cranial drill, F to the chosen place, Space and W | **through scalp and bone** (the scalp is not reflected); 18.9 mm of travel in 5.3 s | 21, 16 | 0.77 / 82 / 117; 2.0 / 60 / 150 | *At the working point · pointed surface (Scalp skin) · 4 mm clear*; 8 freed fragments; bone up to 70 °C | `o-burr-1`: a 4 mm hole with a brown floor, no black margin at this zoom; `o-burr-1-inspect`: Inspect cut showed only skin |
| Craniotome kerf from hole 1, the long way round, guard post kept trailing (Q/E) | **FAIL**: the cutter could not enter the hole through the scalp (1.7 mm, oscillating); then steered on the arc within 0.1–1.5 mm with no bone in reach | 124 | 7.3 / 65 / 145 | *Nothing happened: no tissue in the cutting region* (`NO_CUTTER_FEED` 25, `NO_TISSUE_IN_CUTTING_REGION` 26) | `o-kerf` |
| The bridge | **FAIL** (no kerf to join) | 7 | 5.3 / 12 / 19 | as above | `o-bridge` |
| Flap holder at the flap, G, lift | **FAIL**: nothing to hold | 15 | 4.8 / 23 / 47 | *Grasp requested · nothing was grasped* | `o-lift` |
| Let go (L) | released: the holder became a body | 4 | 4.8 / 10 / 44 | *Instrument released.* | `o-let-go` |
| Dura (scalpel point, short draw) | not reached (the driver lacked the tray's "Scalpel" name; fixed after this run) | 20 | 4.7 / 7 / 26 | | |
| Reach: CUSA brought to the middle of the opening | brought to the **scalp** there (no opening exists) | 3 | 5.2 / 12 / 25 | *At the working point · pointed surface (Scalp skin) · 4 mm clear*; *Touching · contact limit reached* | `o-reach` |

Session: 29,454 ticks, runner tick p50 5.0, p95 20.7, p99 25.1, max 47.0 ms; simulated over wall 1.00. Earlier runs on the
HEAD pin (`a9f28e65`): o1440b had a held-W incision that cut scattered skin flecks only, burr holes through the scalp
(bone to 98 °C), and three tool changes the driver could not make. In o1440c the tray changes were refused with
*There is no clear way to the working point: no tissue surface within 6 mm of that place (it is in the open or inside
tissue)*, because the pointer had been left over open space; the driver now points at the next place before a change, as
a user must. o1440c's timings are not used: probes ran on the machine during it.


**The same opening at 1050 × 720 (o1050, pin2 build with the driver's fixes; load 7.2, swap 2.1 GiB).** Same outcome
step by step. The incision makes nicks only (*no tissue in the cutting region*, 1.4 mm above the surface, 458 s). Both
burr holes go through scalp and bone (21 and 20 s; published-frame tick p95 174 and 58 ms). The craniotome cuts a curved
groove in the scalp beside hole 1 and stops at contact (`o-bridge`: the groove's tan rim under the handpiece; kerf
78 s, bridge 74 s, `BELOW_CUTTING_LOAD` 40 and `CONTACT_FORCE_LIMIT` 8). The flap holder holds nothing. The scalpel at
the dura step punctured 19 sub-samples of scalp, not dura. The CUSA brought to the middle reaches scalp. Session:
29,950 ticks, runner tick p50 5.7, p95 35.0, p99 109.1, max 676.2 ms. Worst 10 s window 24.8 ticks/s (0.62×), in the
bridge step. Simulated over wall 1.00.

**Rechecking the soft layers (December 27).** Replaying the 29,950
ticks of the second opening to recorded digest `db211bce` gives 2,078
skin samples removed by the first scalpel (2,072 puncture, 6 sharp
edge), zero ticks held during 911 forceps ticks, and 806 skin samples
removed by the last scalpel (747 puncture, 59 sharp edge). The latter
count is the native cutting ledger over ticks 28,958–29,664, a wider
measure than the 19 reported above. No dura was cut in that step.
The blade orientation message and native closing-scissors law are
already present. A commanded close alone proves no cut.

**Closing on moving tissue.** By default the closing blades price
their sweep in the rest lattice but clear samples at their current
positions. A uniformly displaced test sheet can appear present at
the empty site and be missed between the jaws. Set
`RESECTIONLAB_NATIVE_CLOSING_EDGE=2` at scene creation to opt in.
The scissor instrument records `closingEdgeRevision` in the scene.
The [edge search](../../src/resectionlab/physics/cutting.cpp)
maps each query back with the displacement of the nearest active
sample within two sub-sample pitches. A static obstruction takes
priority. This local approximation can lose accuracy under large
strain. It preserves the force cap and fracture work. In the
[1 mm test sheet](../../tests/test_physics_cutting.py), a 2 N grip
can cut the synthetic 0.1 N/mm material. The 17 N/mm dural proxy
still stops it. A cut on a displaced synthetic sheet gives no
evidence of opening the dura in the intact start.

**Which side of the scissors cuts.** With the original profile,
either side of each edge can cut as the hand moves, even with
the jaws wide open. A vessel touched by the back of the blade
can be recorded as severed. For a separate research assumption set
`RESECTIONLAB_NATIVE_CLOSING_EDGE=3` at scene creation. This
retains revision 2's treatment of displaced tissue, with cutting
confined to the inward sweep during closure, outside the blunt toe.
Contact and overload remain active on the backs. Closing at the
last admitted pose spends the same grip budget before contact.
The tool keeps the gap the edges reached when it runs out of work.
This is an idealised shear, with
no measured sharpness or injury threshold for a particular pair of
scissors. A contact without removal can still register tissue injury.
See the open-back and closure tests in
[the cutting suite](../../tests/test_physics_cutting.py).

The [opening driver](../../desktop/electron/sandbox-opening.cjs) takes
`incisionPixels`, an ordered list of at least two [x,y] points in
viewport CSS pixels, as an alternative to the arc. Set `incisionPasses`
and `scalpDepthMm` as for the arc. Set `drawFeed` to true to keep W
down during the draw. `scalpDepthMm` is measured from the approach
pose, including its initial clearance. With `reenter`, each subsequent
pass starts with S to lift the blade, then arrows and W/S to approach
the other end of the stroke and a fresh press. A tool-change card
offering F after withdrawal can be followed even if the previous
tool is still drawn. The chosen forceps must appear before G.
For a longer outline pick the corners with `incisionPixels`, then
give a positive `incisionSectionMm` and enable `reenter`. The
driver divides each side into sections no longer than the requested
chord length before rounding the intermediate pixels. It takes all
the surface picks before the first draw. The optional `scalpApproachPixel`
chooses a separate initial F site. Each section receives all requested
passes before moving on, with an unloaded approach to each end.
The two arrow keys can be held together for diagonal cuts.
The report gives the side number, path, timing and track range of
each section. Check missing material, tick times and frames separately.
For a straight stroke set `scalpLoadN` to a positive force in N,
use `reenter` and omit `drawFeed`. This operator keeps the arrows
down across a depth correction. It reads the hand card's skull or
stiff stop separately from the tissue force, eases with S at or
above that load or at the contact limit against the skull. It advances
again with W once clear. It reads the
drawn tip relative to the displayed surface. With two or more passes
the first targets `firstDrawMm` below the surface (default 3.5 mm).
Further passes use `scalpDepthMm` including the 4 mm approach.
Each section is a straight stroke. The readings record accepted
travel and the card, and an endpoint alone never certifies a cut.
With a pixel route use `gripPixel` for the
forceps, or `stopAfter` equal to `incision`. A route without a centre
ends after the flap attempt. A completed draw and a grip lasting
through a pull establish neither a continuous opening nor a retained
reflection. Check the masks in the recording and inspect the frames.

The [native incision test](../../tests/test_physics_cutting.py)
(`-k "scalp_line or off_plan_scalp"`) reports the tip height and a
separate count of 1 mm intervals with a new six-neighbour path
from outside through cut scalp to retained bone. Each path must stay
in its own interval, within 1 mm on either side of the target.
This checks the source grid. It cannot establish current deformed
clearance. A one-voxel unlabelled gap in the intact start separates
the scalp from bone in 312 columns within 10 mm of the registered
site. No column there touches directly along the outward axis.
The 23 contacts on side faces can carry peel load. The dura has
no face touching bone within 20 mm of the site. Neither layer has
any bed resistance across a gap. These are segmentation limits of
assumed layers. Patient attachments remain UNKNOWN.

For a **development start only**, `startAt` equal to `dura` skips
the preceding work. It requires a field with an existing window and
two `duraPixels`. Supply a `scissorsPixel` to test closing after the
scalpel and a `duraGripPixel` to exercise the membrane forceps. These
controls also work at the corresponding step of a full opening.
The driver neither opens a window nor verifies the requested layer
on behalf of the operator. The hand's pose comes from the drawn
frame and the holding state from its card. The command summary
can omit effects. Verify removals by label against the resident
grid and cutting ledger before reporting an outcome.

**Interface peel, research option.** A permanent tie carries load
through a face even after cutting just the opposite surface samples.
It can also transmit unlimited tension. Set
`RESECTIONLAB_NATIVE_PEEL=2` at scene creation to use the
[breakable ties](../../src/resectionlab/physics/soft_supports.hpp)
for scalp or dura against static bone. Scenes without this declaration
retain the original law and bytes. Scene input 4 records the per-region
revision, fracture work and stiffness. The world saves released source
cells and whether the attachment check is due. A moving tool can
trigger preparation of a new region four ticks before installation.
At installation, merge any releases in those four ticks and update
support on the affected elements. The moving probe test compares
released cells at every tick against `soft-full-rebuild`.

Each retained pair of opposing sub-samples contributes its area
through the parent element's shape functions, including bed surfaces
inside coarse elements. An isotropic spring of stiffness per area
`k` acts at each weighted node. After a converged step, sum
`k A (max(0, opening)² + |slip|²) / 2` over the bonded area of a
source cell. At or above `Gc` times that area, the cell loses its
ties for subsequent solves. Compression alone cannot break a tie.
Unilateral contact remains available. A release removes no samples
and preserves the in-layer connections that carry bending.

This is a constant-toughness simplification of the
[linear elastic brittle interface model, Eq. 7](https://arxiv.org/pdf/1311.4596#page=6).
[Porcine scalp peel experiments](https://doi.org/10.1016/j.jmbbm.2023.106139)
motivate a separable skin-to-bone interface. Human calibration is UNKNOWN.
The source does not resolve the pericranium independently. Both fracture
energies reuse the assumed dissection proxies (scalp 0.1 and dura
0.05 N/mm). The uniform opening to failure of 1 mm, equal shear and
normal stiffness, cell-wide failure and discrete step timing are
assumptions. On coupling 1 the dura and the brain meet by contact
and no brain to dura tether is modelled (bridging attachments UNKNOWN
on this patient). Select
`RESECTIONLAB_NATIVE_COUPLING=3` for its existing tensile release.
No fold angle is prescribed. The prepared exposure's 115° limit
describes a different model. A fold onto the same layer still lacks
self-contact. [Native checks](../../tests/test_physics_gravity.py)
run with `-k peel`. They are mechanics fixtures, with no clinical
or ordinary-control qualification. The [fresh-cut check](../../tests/test_physics_cutting.py)
(`-k fresh_cut`) drives a straight test blade through a 1 mm strip on
a plate. It uses B1’s idealized 0.1 N/mm fracture cost. Three springs
pull the new lip above its remaining hinge. The test checks the
opposite lip, the retained root and the released bed after unloading.
The springs have no forceps slip limit.

#### Physical section of a membrane

A scene can give one material label a physical thickness independent of its voxel count.
For a synthetic half-millimetre sheet, add this field to that entry of `regions` before
constructing the native scene. Thickness here is an assumption. Patient thickness is unknown.

```json
{"section":{"revision":1,"midSurface":"local-label-midplane-v1","thicknessMm":0.5,"evidence":"ASSUMED","source":"synthetic half-millimetre coupon"}}
```

The scene digest records the declaration. Labels without it keep their original material.
The [fit](../../src/resectionlab/physics/section.cpp) uses same-label neighbours within two
cells. `scene.section_surface(label)` returns sorted cell ids and rows of a point in RAS mm
and a unit normal. Inspect `scene.section_fits` for shifted planes and pieces left disconnected.
Only single-cell elastic elements support this declaration. Do not combine it with an existing
material clip on the same cells or the whole-cell coupling law.

The [element](../../src/resectionlab/physics/soft_section.hpp) integrates the remaining
volume of each connected piece. A boundary sample can have less than its nominal volume.
Use `grid.section_volumes()` for rest, retained and removed mm³. Sample counts still identify
which bits changed. Use `grid.sample_centre(cell, sub)` for their physical locations. A node
can sit in empty space, so use retained material points for displacement measurements.
The liquid grid still closes a column until it is cut through. Heat uses full cells.
In the supported 3 mm slit check, the working grid underestimates lift by 23–27% against
the fine grid. Both 10% comparisons remain expected failures.

After building the native module, run
`.venv/bin/python -m pytest tests/test_physics_section.py -q`.
These [synthetic checks](../../tests/test_physics_section.py) require no patient data.
They include a single remaining grip sample and a moving blade on an oblique sheet.
The fixture fails if any watched lookup falls outside the section during a tick.

**Supported cuts with blade revision 3.** Set `RESECTIONLAB_NATIVE_BLADE=3`
when creating a scene to record `bladeRevision=3` on instruments with a
blade heel or point. This uses revision 2’s 0.19 mm radius, 4 N/mm hand
spring and 20 N cap. Absent and revision 2 declarations retain their
previous laws. The [edge solver](../../src/resectionlab/physics/cutting.cpp)
limits the drive, checks tissue at the edge when the forward probe sees
air or support, and keeps the tool on its advancing cut while it spends
fracture work. It charges the fraction of the blade width covered by
each outer sample column. Pressing a sharp edge alone no longer splits
a whole element by indentation. Independent tensile failure still acts.
The fracture cost has no explicit dependence on prestress. The opening
remains quantised by the sample pitch.

`RESECTIONLAB_NATIVE_EDGE_BALANCE=2` (`edgeBalanceRevision` 2) finds the balance of the hand against all points of the edge
directly. Revision 1 approaches it in up to 400 sweeps, and on bone what is left over lets a held blade creep, 64 steps a tick,
about 14 ms. The strokes of one recorded session, computed natively with each: 27 and 43 ms a tick at p50 and p95 with 1, 19 and
32 with 2 (indicative). Both sever the whole of a straight 24 mm line in one pass. Check:
`tests/test_physics_bone_surface.py -k balance`.

`RESECTIONLAB_NATIVE_BLADE_HOLD=2` holds a blade of revision 2 or 3 with 56 N/mm instead of 4 N/mm (`FIRM_BLADE_HOLD` in
[`physics_world.py`](../../src/resectionlab/physics_world.py), ASSUMED, not a measured grip). It changes that one number; the 20 N cap stays. With
4 N/mm the hand led the blade by 2 to 3.3 mm at 9 to 14 N in the strokes of one recorded session, so a stroke began 0.1 to 0.25 s late and
the stretched grip drew the blade on 0.6 to 1.4 mm in the second after the key was let go, cutting. The first 100 s of the
same keys with 56 N/mm: at most .35 mm of lead, .02 to .16 mm of run-on, no more time a tick (indicative). Dropping the
hand's lead when it stops was tried instead: the stretched tissue then threw the blade back by up to 0.9 mm. Every other
instrument keeps the 2 N/mm assumed for all of them, half a millimetre behind the hand for each newton; that number has not been tried again for
them. Check: `tests/test_physics_bone_surface.py -k firm`.

A stroke asked for square to the last one began late under either hold: the blade stood 81 degrees across it, moved only
in its own plane and turned at 60 degrees/s. Stroke law 3 (`RESECTIONLAB_NATIVE_BLADE_STROKE=3`,
[stream contract](../episode-stream-contract.md)) rolls it to the line first when it is more than 20 degrees off, at 240 degrees/s, both ASSUMED. The same recorded stroke covers 0.25 mm after 8 ticks instead of 17, and 1.9 mm in its 0.6 s instead of 0.5. Check: `-k across`.

Stroke laws 1 to 3 take the depth of a cut out of the hand. They lean on the blade with 4 N or more, again every tick. Pressed 1.1 mm into the
patient's intact scalp and then drawn sideways only, at 3 mm/s, the blade was on bone at 5.4 mm after 1.5 s; at 1 mm/s it got there within 1.3 mm of
line. Stroke law 4 (`RESECTIONLAB_NATIVE_BLADE_STROKE=4`, opt-in) leaves the depth to the hand: the same draw stays at 1.12 mm for 18 mm, in skin
alone. A draw is straight, so on a curved head it runs shallower as the skin falls away. To reach bone the hand presses until it feels it, or presses while
it draws. Session 13's own commands under law 4, with each first press held until bone, cut the same line with the same kerf (0.50 mm in skin and
0.44 mm below, median) and reach bone at 90 % of the places law 3 reached; the rest is the end of the long line, where the skull falls away. With the recorded presses,
let go halfway down, most of the line stays shallow. A session that declares no stroke law gets none: the page then steers the scalpel like any other tool. Check: `-k "membrane or shallow or pushes or pressed_onto or slides_off or any_stiff"`.

How evenly a long line reaches bone depends on where the view stands, since the blade hangs along it. The 46 mm line of session 13, one press until the hand is stopped and
then the arrow alone: to bone along all 46 mm in 12 s with the view square to the middle of the line, along 30 mm with the view square to its beginning.
From there the arrow with W held reaches bone along 45 mm in 17 s, and a new press every 5 mm along 40.

Run `.venv/bin/python -m pytest tests/test_physics_cutting.py -k 'blade_3 or fresh_cut' -q`
with the native extension built. The original strip and a thin blade
on the revised support each use nine positions per tissue. The checks
also cover the withdrawal and peel, insufficient depth or force, blunt
contact, high fracture cost, and a stationary loaded edge. In this ideal
fixture a 4 mm engaged edge at 0.1 N/mm needs 0.4 N. The scene’s scalp
and dura costs differ. These tests establish neither clinical force
thresholds nor performance with ordinary controls.

**Elastic stays, research option.** Neither the scalp flap nor the dural flap of the planned routes stays open by its
own weight (0.16 N and 0.001 N against the newtons it takes to bend them). `RESECTIONLAB_NATIVE_STAY=1` at scene creation
puts two retaining instruments in the tray, *Scalp hook on an elastic* and *Stay suture*. They share one
[law](../../src/resectionlab/physics/stay.hpp) and differ in numbers
([`STAY_DEVICES`](../../src/resectionlab/physics_world.py)): an elastic line from a bite in tissue to the instrument,
with no knowledge of which tissue it holds. Space hooks the tissue at the tip, and the line then draws it after the hand.
G leaves the instrument on the self-retaining arm with its line drawn, and the hand is free for another tool. Choosing
the instrument again in that hand returns to it, G takes it off its arm, and Space unhooks: the tissue springs back by
itself. The arm holds up to its own limit (5 N, ASSUMED). Above it the arm slips, and the flap settles back with it, until
the line pulls 5 % less than that limit. The line ends when it breaks, when the bite bears more than its tissue holds, when
that tissue is cut away, or when a sharp edge crosses it. No tissue is removed. How strongly human scalp and dura hold a hook or a stitch is ASSUMED. The hook has no body, and the line is
straight, meets no tool except a sharp edge, and is refused on the arm when bone is in its way. A hook goes within about
5 mm of the edge: 9 mm in, the bond to the bone around it carries the whole pull and the flap does not lift. In such a
scene the soft solve also covers whatever a grip or a stay has drawn off its place, wherever the tools are. Tissue that a
stay holds still is meant to cost no solve until a tool touches it.

`RESECTIONLAB_NATIVE_STAY=2` changes how a bite gathers its tissue (`stayBiteRevision` 2). Under 1 it is whatever lies inside a
ball around the tip. The skin of a scan is rough by about a millimetre, and the same hook held 8 to 20 N at places 4 mm
apart. Under 2 the bite takes the same amount of tissue from what lies nearest the tip, up to 1.5 times the radius away, and
held 20 N at every place tried. Where that much tissue is not there, it still holds less.

`RESECTIONLAB_NATIVE_STAY=3` keeps 2 and adds a continuous transfer (`stayTransferRevision` 2). Before, a hand that took a hook off its
arm paid the line out to its own 12 N, and a hand that released it from afar took the line's end along: on a flap of the intact head
held at 4.09 N the line then went to a hand 43 mm away and the scalp moved at a mean of 55 mm/s with no steering. With it the hand
first bears what the arm bore; the pull changes only as the hand moves, up to 12 N, from where the line is paid out; a hook that
carries a line is refused from afar (`ON_ITS_ARM`) and is taken where it stands. On that flap, arm to hand (4 s still) to arm again
moved no node and left 4.09 N; taken at the post without it the pull went to 4.04 N and nodes moved up to 1.7 mm.
`test_a_line_goes_from_its_arm_to_the_hand_and_back_with_its_pull` holds both.

*State of 2026-12-28: development.* A U flap of 24 mm cut natively in the patient's intact scalp and hooked at 12 N comes to rest
under failure revision 8, which scalp law 2 declares (each wall of a corner of the bone bears its own load). The app, the lift's
cost (over 25 ms a tick), two hooks and a dural flap are NOT QUALIFIED.
[Native checks](../../tests/test_physics_grasp.py): `-k "stay or strip or bite or arm_gives or line_peels or tissue_is_found or tool_nearby"`.

Set `RESECTIONLAB_NATIVE_FAILURE=10` for a flap that is let go. In a session on the intact scalp a released flap lay still on its
bed but for eight nodes in the hinge, .011 mm there and back every tick, and those kept 2,470 elements in the solve at 19 to
28 ms a tick to the end. Under revision 10 elastic tissue that nothing holds rests by the criteria revision 8 gives a held flap;
the same session then rests within 2 s of the release at about 1 ms a tick. Revision 10 includes 9. The default is unchanged.
[Native check](../../tests/test_physics_grasp.py): `-k let_go_on_a_rough`.

Set `RESECTIONLAB_NATIVE_FAILURE=9` on a new world to keep revision 8's supporting faces under the unloaded
elastic scalp after a tool leaves. The state records `failureRevision`. A point sliding between two adjacent samples
on a flat bed can otherwise alternate between two radial contact normals after a cut. A common face removes
that switch. A rigid corner can carry distinct reactions on different axes. The rule excludes a region with a
moving partner or mobile fragments. It retains the original rest criteria and makes no guarantee at a curved
edge. The default is unchanged. [Native checks](../../tests/test_physics_gravity.py) run with
`-k "unheld_scalp or held_corner"`. To compare the declared laws on a copy of a recording, run
[`native_tick_trace.py`](../../scripts/native_tick_trace.py) with `--replay --law-override atomic-8` and
`--replay --law-override atomic-9`. Each override keeps a separate expectation. Revision 9 is experimental.

`RESECTIONLAB_NATIVE_SCALP_LAW=2` gives the scalp the initial modulus of measured human scalp, 4.4 MPa, in place of
22.5 MPa, the steep end of the same tension curve. A flap is bent, not stretched, so it works at the soft start of that
curve. Scenes without either option keep their bytes.

The same law declares `tipOverloads` on every layer of the scalp: an elevator or dissector pressed on whole skin bruises it
(recorded as an overload) and opens none; it parts layers only at their interfaces. Before, 7 to 10 N of the periosteal elevator
on skin beside a wound tore 722 samples of skin (11 mm³) in 3 s; now 47, threads at the lip that a cut had left.
Check: `tests/test_physics_cutting.py -k dissecting`.

**Contact under traction.** Set `RESECTIONLAB_NATIVE_INDENTATION=2` before scene creation to record
`indentationRevision` 2 on the soft labels that declare blunt injury. Under the local indentation law, only a
contact row bearing positive force selects an element and classifies the pressing tool when forces and rows match.
Otherwise the prior conservative contact test applies. A tool within the solver's clearance band can have many rows
and exert zero force. The previous test could count existing strain in a retracted lip as a new indentation as
the second tool approached. Independent tensile failure, contact resistance and pressure thresholds are unchanged.
The default and recordings without the declaration retain the earlier rule.
Run `tests/test_physics_cutting.py -k "indentation or blunt_pressure or dissecting"` for offset, distant, loaded
and legacy controls.

`RESECTIONLAB_NATIVE_SCALP_LAW=3` is revision 2 with three things more, for a flap larger than a strip.

- *Stiffness by layer.* Under 2 the whole thickness bends as one plate of skin. The skin keeps 4.4 MPa, which was measured on
  whole human scalp. The layer under it gets 0.56 MPa: half a millimetre of galea in four, the rest fat. Fat is a few kPa
  ([Alkhouli 2013](https://doi.org/10.1152/ajpendo.00111.2013), human, read as an abstract only) and adds nothing; the galea is ASSUMED as stiff as skin,
  range 0.28 to 1.1 MPa. The loose areolar layer gets 0.25 MPa, ASSUMED, range 0.23 to 0.5: loose tissue is far softer
  ([Iatridis 2003](https://doi.org/10.1080/03008200390244069), rat, read as an abstract only), but a softer layer would pass the tear strain before the bond under it has
  borne its declared peel energy. Layers are recognised by the names the start gives them.
- *Necks at any slant* (`necksTear` 2). The threads a cut leaves part when pulled, also where the cut runs at a slant to the
  lattice, which revision 2 left joined for ever. A neck of more than a quarter of the section is no thread.
- *Viscosity* (`viscositySeconds`, 0.1 s, ASSUMED, range 0.03 to 0.3): a flap that is let go comes back in a few tenths of a
  second. Before, all its spring went into one tick, which tore tissue and took up to 2.7 s to compute.

Natively, on a U cut of 48 mm, one hook at 12 N and about 5 mm inside the free edge turns the flap back 26 to 29 mm from any of
four places 9 mm or more to either side of the middle, and it stays with both hands free. In the middle it stops at 4 mm of lift
and needs 14 N: there the front of the peel has bonded tissue on every side, and nearer a limb it soon runs into the cut. What
that place needs hangs on the peel energy of the areolar layer (0.03 N/mm, ASSUMED, range 0.01 to 0.1): at 0.02 it turns back
at 12 N too. The mesh is not the reason. Its 2 mm elements bend 1.2 to 1.7 times too stiffly, but 1 mm elements stop there as well
(4.7 mm of lift). Lifting costs well over 25 ms a tick, so it is NOT real time yet.
Checks: `tests/test_physics_cutting.py -k "thread or quarter"`, `tests/test_physics_soft.py -k viscosity_comes`,
`tests/test_physics_gravity.py -k scalp_law`.

`RESECTIONLAB_NATIVE_SCRAPE=2` lets a blunt elevator bare the bone. Where the start names the pericranium, an edge pressed on it
with 2 N or more and moved along the bone strips it, over the edge's width and down to the bone, once the pull reaches 0.3 N per mm of
front. Both numbers are ASSUMED: no peel test of human calvarial periosteum was found. A lighter press glides, a still one
strips nothing, and what the edge does not sweep stays. [Checks](../../tests/test_physics_bone_surface.py):
`-k "elevator or scraping or pericranium or supported_scrape"`.

`RESECTIONLAB_NATIVE_SCRAPE=3` records `scrapeRevision=3` on the covering material. A nearby bone edit
invalidates the smooth contact height. The elevator can still resolve pressure and pull using the slope of
the remaining bone. The cut stays discrete. The edge requires retained bone within the height limit and
each stripped sample requires backing within the scraping depth. Pressure and work thresholds are unchanged.

**What the opening shows about reach.** Nothing yet through the keys: no opening exists after these steps, so
*At the working point · pointed surface (Scalp skin)* is the honest answer. The question becomes measurable once an
incision can be pressed lightly and a flap can be held (hand-off items 7 and 9).

**Breakthrough.** Measured natively on the same start with the cranial drill fed at 3 mm/s through 5.25 mm of bone.
Thrust rises from 0.1 to 4.87 N while the 4 mm ball engages the table. It falls to 2.2 N over the last 1.7 mm and to
0 at exit, while feed surges from 2.6 to 8.4 mm/s: the drill plunges as the inner table goes. The hand then meets what
lies under the bone (dura, tumour rim or a freed fragment) and loads to its 10 N cap. Trace:
`testcases/outputs/sandbox-20261220/b1/explore/breakthrough.json`.

**Powered contact and guarded cuts in Sandbox.** Two independent, opt-in instrument declarations select
rotary revision 3 and its bounded unloading (revision 2). Set them before making the scene. Both enter the
scene digest and runner cache key. Recordings without the declarations use their previous laws.

- `RESECTIONLAB_NATIVE_ROTARY_CONTACT=2` records `rotaryContactRevision=2` on the drill and side cutter.
  The feed solve includes the last soft reaction and estimated contact stiffness. A predicted sweep leaves
  live, deforming samples with the section-pressure and puncture laws for the contact solve. The existing
  pressure and tear rules can still injure them. Stiff labels have no added compliance. The drill can meet
  an estimated vessel before motor thrust falls. A sudden gain in travel, falling resistance or new tissue
  load is a reason to release power and inspect the hole. The contact line reports hand load.
  On a powered press the **Last feed** line pairs the rotary solve's thrust in N with feed in
  mm/s on the latest reported advance, even on a tick with no new chip. Its numbers stay
  with that press's total. A release of resistance can come after an exit has formed.
  A lighter push with slower feed can still be cutting solid material. Low thrust alone
  does not establish breakthrough. The values are transient input effects, outside POSE
  and the saved world. See `test_last_chip_feed_and_thrust_come_from_the_same_solve` and
  [the tray regression](../../desktop/tests/sandbox-tray.test.mjs).
- `RESECTIONLAB_NATIVE_ROTARY_PUNCTURE=2` on a revision 3 rotary instrument records
  `rotaryPunctureRevision=2`. For a pressure puncture at a driven cutting surface
  the saved tool count goes to `rotaryCutter`. The injury cause stays puncture.
  This changes neither the failed samples nor the work or pressure threshold.
  Without it the original aggregate flag for puncture remains `blunt`. See
  `test_rotary_puncture_flag_preserves_cause_and_receipt` in the bone tests.
- `RESECTIONLAB_NATIVE_BURR_FACE=2` records `burrFaceRevision=2` on the operative drill and
  selects rotary 3, unload 2 and contact 2. This is a development end-cutting cylinder. The diameter
  and length both equal the old ball diameter (4 mm). The planar face stays at the ball's distal
  point. Its front and cylindrical sides cut, its back is blunt and the motor has no automatic
  clutch. End cutting integrates the projected area and normal force over radial strips. At a
  full axial plunge their total edge length per flute is the radius. The same closed surface
  governs material removal, pressure, contact and drawing. A tilt or step can leave a shelf as one
  corner contacts the bed. The `flat_burr` tests compare the final plane, force, work and power-off
  control against a round tip. This assumption is separate from both frozen D tool profiles.
- `RESECTIONLAB_NATIVE_ROUTER_SHOE=2` records `routerShoeRevision=2` on the craniotome. The side flute
  ends at a solid, flat face. Its blunt shoe is tangent to that face with its leading edge flush, radius
  0.27 mm and trailing post offset 1.15 mm along local +X. These are simulator assumptions. The closed
  cylinder uses the native tube descriptor with no suction or ultrasonic drive. The viewer uses the same
  assembly at rest and under power. Enter with power off, roll with Q/E so the post trails and draw in short
  strokes. A shallow pass can leave a bridge. Back out along the slot if the foot stops.
  After the guard meets resistance the card keeps the last specific stop through empty
  feed ticks in the same press. A post stop calls for checking roll. A foot stop calls for
  checking the opening. A new chip, clear sweep outside tissue or new press clears this
  reminder. It does not establish what lies beyond the point of contact.

**Projecting shoe and bonded margin.** Three independent declarations for development starts
are exercised in the [bone tests](../../tests/test_physics_bone.py). Earlier recordings keep
their parameters. These are simulator settings. A through-window at one edge is insufficient
evidence of space along the rest of the cut.

- With `RESECTIONLAB_NATIVE_ROUTER_SHOE=2`, set `RESECTIONLAB_NATIVE_SHOE_LEAD=2` to project
  the nose 0.25 mm ahead of the cutter. The world saves `shoeLeadRevision=2`, the assumed
  dimensions and the longer guard capsule. Its thickness remains 0.54 mm. The view draws
  that capsule from the same assembly. The [rotatable guard patent](https://patents.google.com/patent/US4071030A/en)
  describes forward projection. [Figure 2](https://pmc.ncbi.nlm.nih.gov/articles/PMC8184105/#fig2)
  shows a guard. Neither provides a scale for this shape. The projection is the smallest
  tested positive lead, one sample in the 1 mm fixture. Leaving the selector unset retains
  the flush shoe. The punch declaration under this selector marks its catalogue dimensions
  and the assumptions separately.
- `RESECTIONLAB_NATIVE_PEEL=3` selects a dura failure opening of 0.125 mm RMS in tension and
  shear, recorded as `peelOpeningRevision=3` in region provenance alongside the numeric
  spring values. Scalp retains the settings of `PEEL=2`. The spring solver stays at
  `peelRevision=2`. A still-backed square contributes until release. A cell loses its
  remaining ties when the sum of their opening energies reaches 0.05 N/mm times attached
  area. Compression contributes no fracture work. The **assumed** opening, half a sample
  on the fixture, gives 6.4 N/mm³ by twice energy per area divided by opening squared.
  [PMID 484154](https://pubmed.ncbi.nlm.nih.gov/484154/) reports separation force per
  width with wide variation. Critical opening was unavailable. Both opening and energy
  are assumptions, with no fitted adhesion or failure value for this head.
- With `PEEL=2` or `3`, `RESECTIONLAB_NATIVE_EPIDURAL_PLANE=2` records
  `bondReleaseRevision=2` and a material interface class on the blunt separating tools.
  A tangential advance from an exposed or released edge works against the area still
  attached. Partial progress survives save and restore. Paying the whole cell releases
  its ties without losing samples. The membrane still needs to displace under load.
  A foot can also separate the loaded interface by strain. There is no required order.
  In the straight-edge tests the projecting shoe still causes pressure overload after a
  short pass. Wider elevation by hand lowers load without overload. Separate 2 × 7 and
  4 × 7 mm release-only controls set the initial bonds directly. No space was added.
  Excess loading can injure the membrane. The existing blunt overload ledger records
  pressure or spared tensile failure even when no material is removed. The deeper
  elevator test also retains the separate tear case.

**Reading the working end in Sandbox.** The [hand card](../episode-stream-contract.md#4-per-hand-outcomes-in-pose)
follows the drawn pose of that instrument. A stopped drill can show its angle from the
local perpendicular. Zero means square to the surrounding table. The estimate uses
first hits on uncut bone within a 3.6 mm radius, sampled along the shaft at 49 places.
A ray through a cleared cover can reach the table. A cut through bone still
invalidates that ray, so it cannot substitute a bore floor for the outer table.
This also works while power is off. The fit needs at least 12 hits, centroid
within 1 mm, a well-conditioned fit and at most
0.6 mm RMS residual. Without enough surrounding bone the angle disappears. An empty
sweep and a missing reading each leave breakthrough unknown.

A rigid stop on the guard reads *foot against bone*. *Foot under edge* gives the longest
continuous overlap above the round nose beyond the cutter or post, along its centre
line. The test samples the retained grid in steps of at most half the smallest material
sample. With a step below 0.01 mm readings are unavailable. Overlap is omitted if
the search would exceed 256 steps along the foot or 4,096 up the throat. Bone must lie within two steps of the roof, with room beneath and no other
material detected up the throat. A competing tool stop suppresses the measurement.
It establishes neither clearance across the whole width nor the state of the tissues
below. A punch touching just the edge can still read *foot against bone*.

*Soft contact on foot* gives the resultant of positive soft contact rows nearest the
foot of this hand's tool. The card reports the stiff stop separately. In the straight
edge fixture the unpowered shoe peaked at 4.40 N on the intact margin and 0.67 N
after a wider elevator pass. These are simulated loads, with no safety threshold
inferred from either. The intact pass injured two dura cells without removing them.
The hand read *right craniotome · dura overloaded under the tool*. A warning without
a named hand remains possible where the measured contact cannot identify one.
[Tests](../../tests/test_margin_readings.py) cover contact, air, signed tilts, both hands
and restore. All readings are observations. No action is conditioned on them.

The injury line *soft tissue removed under the burr* is retrospective. It
does not identify which tissue. The last thrust and feed describe the last
advancing tick of a press. A subsequent no-chip message cannot rule out
injury earlier in that press. The cranial drill has no automatic clutch.

For the [hidden hand-card check](../../desktop/tests/burr-contact-session.test.mjs)
use the spool of any closed, unassisted hidden take that touched bone with an unpowered
drill. From the repository root run
`RESECTIONLAB_BURR_TOUCH_SPOOL=/path/to/spool node --test desktop/tests/burr-contact-session.test.mjs`.
The check reads only the displayed card and the delivered keys. It looks at every unpowered
contact wherever it falls in the take, and fails if a contact on bone printed no angle or if
the angle changed by more than the tilt keys held between two looks allow. It does not steer
the operator and asks for no particular order of touches.

**Craniotome footplate.** Set `RESECTIONLAB_NATIVE_FOOTPLATE=2` for a new scene with
the long router to record `footplateRevision=2` and the assumed guard geometry from
[the instrument profile](../../src/resectionlab/surgical_tool_profiles.py). The default router
keeps its original foot. With `RESECTIONLAB_NATIVE_ROUTER_SHOE=2` the flute is a closed
cylinder and the guard keeps its six segments. The single shoe's `RESECTIONLAB_NATIVE_SHOE_LEAD=2`
setting is incompatible with the footplate. The [shape check](../../tests/test_physics_bone.py) uses `-k footplate`.
The check covers the declared parts. Tissue clearance during an opening remains unverified.

**Bone punch in Sandbox.** With `RESECTIONLAB_NATIVE_BONE_PUNCH=1` a new native scene adds
the Kerrison punch to the Bone tray. The saved instrument carries `biteRevision=1`,
the assembly and the capacity parameters. Its fixed foot projects along local +X. Q/E roll
the tool. Place the foot beyond the lip and the moving jaw above it. Space squeezes once at
the last admitted pose. Release to reopen. Translation alone cannot bite. A bite only
affects retained material inside the circular throat between the faces. A membrane under
the foot is outside the throat. A membrane caught *between* the jaws can be injured.
The hand card distinguishes empty, blocked, too thick, unknown resistance and overload.
These messages cannot tell which tissue is safe to grasp.

The [Aesculap FK948B catalogue, p. 14](https://docs.exhausmed.com/docs/BBRAUN/Catalogue/CAT_BROCHURE-BONE-PUNCHES_AESCULAP_2019.pdf#page=14)
lists a 1 mm bite width and 8 mm jaw opening. All other dimensions, the circular section,
one-tick closing stroke and capacity are **assumed**. The retained depth span plus one
sub-sample pitch must fit within 1.5 mm. The greater of the following must fit within
80 N. The first is 0.4 times the largest declared bending strength times full width
and depth. A layer with plate purchase or declared bending strength needs a positive
strength. Every layer in the throat needs positive cutting toughness. The second is circumference times the largest declared cutting toughness.
A missing resistance or failed fit leaves the whole bite intact. The removed chip is
counted as sample loss in the cutting ledger. It does not become a transported fragment.
No clinical or instrument performance claim follows from these settings.
[Native punch checks](../../tests/test_physics_bone_punch.py) cover the retained volume,
force and thickness controls, the membrane, release and restore. [Tray tests](../../desktop/tests/sandbox-tray.test.mjs)
cover the keys and refusals. [Drawing tests](../../desktop/src/viewer/instrumentForms.test.mjs)
compare the moving collision and drawing surfaces.

The viewer draws both the shoe and post to their rounded contact surfaces. The
declared shoe spans 2.17 mm from nose to heel and is 0.54 mm thick. The form tests
check both parts separately to within 0.01 mm at the sampled points.
The thin post alongside the craniotome has millimetre bands measured from the
flute's distal plane. Wider marks indicate 5 and 10 mm. These marks travel with
the instrument. They give a scale for insertion when the working end is out of sight.
They do not indicate where the inner table or a vessel lies.

The contact diagnostic `tissue_solids(slot)` reports the winning solid indices for the tip and
shaft from the last stiff tissue probe. An absent index is −1. The two indices are transient
and clear on restore. The `winning_solid` regression checks a blunt shoe on the table and an
absent left instrument.

On an apply with no chip, the cutting family reports which part met stiff tissue
when its sweep was held. The [episode](../../src/resectionlab/physics_episode.py) names bone
only if the same tick's stop bodies identify bone alone. With mixed or missing names,
the [hand card](../../desktop/src/sandbox.ts) reports the guard foot, guard post, flute
or burr against stiff tissue. This is a local contact.
A residual bridge elsewhere cannot be inferred from it. A stroke with no new chip can
also be an empty sweep. See `router_reports` and the
[Sandbox tray tests](../../desktop/tests/sandbox-tray.test.mjs).

The `rotary_contact_loads` and `router_shoe` checks in [the bone tests](../../tests/test_physics_bone.py)
use a 4 mm plate directly on a 1 mm layer. The supported layer can deflect under the shoe as the bone above it
is cut. This test verifies intact tissue and through-cut columns, not irreversible peeling or a mobile vessel.
The rigid backing must stop the shoe. [The form tests](../../desktop/src/viewer/instrumentForms.test.mjs)
check the flat ends and both directions of geometry agreement. For a free plate, centre opposed cups through
the thickness of an exposed edge. The `cups_straddle` test checks level and ±10° approaches. The guarded
variant of `reopen_and_retry` cuts a plate above an existing gap, retries a missed hold without restoring,
lifts and sets it down outside the opening. A hold and motion independent of the rim give more evidence
than the visible groove alone.

**Where the opening can be placed.** F and the tray's bring take any pointed surface. Burr holes go where the user
points: two at the driver's chosen places on run o1440b, through the scalp, removed bone and heated it (peak
98 °C tint). A craniotome kerf away from the planned line stalls in the native probe. Two causes, neither a placement
rule: vein and dura flecks cut free in the burr hole become 1–5 mm³ rigid bodies that hold the tool, and soft tissue
under the inner table is stiff where no soft region is active. A flap wider than about 60 mm would never detach:
`farMm` makes it "supported".

**What the owner's five questions say about heat.** The volumetric thermal field costs 0.127 ms per tick at p50
(p95 0.22, max 0.51 ms, 1.8 % of the tick) over 660 ticks of a drilling episode. (1) It gives the bone's temperature
and dose by place, the kerf tint, and what reaches the dura. (2) It could matter to a surgeon through irrigation and
the dura's exposure. (3) A lumped per-site accumulate-and-dissipate model would cost about nothing but would lose
the spread into neighbouring bone and dura; the field already costs under 2 % of the tick. (4) D3T shows the missing
physics is the heat source, which has no speed-dependent rubbing term, not the diffusion. (5) Replacing the field is
not worth it. The next step is a rubbing source as a new `rotaryRevision`, evaluated on a fresh case. The
liquid-cooling coupling added today costs nothing on a scene that does not declare it and one set lookup per hot cell
on one that does.

**Gaps and who owns them.** See `testcases/outputs/sandbox-20261220/b1/handoff-lead.md`:
- the soft solve's 46–85 ms ticks when a bone tool reaches the dura (D2);
- freed fragments jamming the craniotome (attach);
- a tool thrown 57 mm at the bone in D1's mixed session (contact);
- a continuous through-cut with ordinary scalp controls, and closing scissors overcoming the declared dura proxy, remain unshown
- the 60 mm far-field limit of flap size.

Fixed here: the mixed session's powered-drill row is judged on its own target, rotary removal after the unpowered
bone contact (the matched stop or the recorded touch). Bone wetted by liquid cools.

**The flap comes free and the native tick gate.** On the same start, natively, the cranial drill cuts through the
last 14° bridge of a 12 mm ring. The ring's kerf and the scalp clearing are development start edits
(`RESECTIONLAB_NATIVE_START_EDITS`), not a user path. The 24 mm flap becomes one rigid body: 1,598 cells, 2.75 g, about
2 s after the drill reaches the bridge. It rests on what lies below (deepest contact 0.17 mm). The flap holder cannot
take it: its 12 mm jaws close on the flap's flat top. In the real process (`NativeEpisodeRunner`, every Python call
traced per thread, as `native_tick_trace.py --native`), the episode that drills and frees that flap passes the gate:
0 Python calls on the C++ tick thread, `pythonEntries` 0, the flap freed at tick 157. Its ticks were p50 5.1, p95 140,
p99 253, max 303 ms: 183 ticks in about 8 s, slower than real time while the drill met the dura and the flap was
made. Script and report: `testcases/outputs/sandbox-20261220/b1/gate/`.

**The mixed session's bone rows: PASS.** 240 s, 1050 × 720, hidden, recording on (load 5.5, swap 2.1 GiB,
indicative). The unpowered drill's force limit matched at the probed bone (2 stop rows). The powered feed then removed
2,403 sub-samples and 20 cells over 32 rotary rows. The feed ran at 14.3 ticks/s, with published-frame ticks p50 65 ms
and max 103 ms; bone approach p95 207 ms. The harness now judges the powered row on its own target (rotary removal
after the unpowered bone contact: the matched stop, else the recorded touch). Here it matched the stop itself. The
session's liquid and bleeding rows failed (not bone). The drawn bore at 1050 × 720 (`mixed-drill-bore`): the drilled
groove in the bone rim has no black margin. Thin dark rims follow the upper edges of the cavities, where their walls are
seen edge-on; a still cannot say whether that is shading or a gap, so this is evidence for the renderer's owner, not a
finding. D1's earlier `record300` failure of the same row was the engine throwing the drill 57 mm in one tick at the
touch (hand-off item 3), not the harness.

**Replays and the incision's stall.** The six frozen recordings, D1's two (`record300`, `record480`) and the three B1
openings replay to their recorded digests exactly on the B1 build (HEAD `cdeca739` with liquid cooling; four
workers; load 2.6–6.4): cea67453 `1f0512dc`, 4c1647b9 `93f1938e`, 02d3d177 `1e624a95`, 94347450 `c7b0d883`,
bda8d72f `3b1edce2`, afa3872c `c2a73c18`, r300 `15188e40`, r480 `f9872c3c`, o1440b `d00381c7`, o1440c `644a01a0`,
o1440d `f2ea3dab`. The scenes they recorded declare no `liquidCoolingPerS`, so their heat is unchanged. The replay of
o1440d names the stall at the end of the incision: for 105 consecutive ticks the soft family takes 386–392 ms per tick.
All of it is the scalp region's anatomy stage (`anatomyMs` 389.7, 589 elements); the solve itself takes about 3 ms.
Over the whole replay, ticks are p95 17.6 ms and 263 exceed 25 ms. The recordings, runs, stills and replay reports are
on the HDD under `qc/sandbox-20261220/b1/`.
