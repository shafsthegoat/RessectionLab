# Real-time rehearsal

Part of [Rehearsal performance](../rehearsal-performance.md).
See [Hands setup](../desktop-workflow.md#hands-in-sandbox) to run the
workbench and [workload setup](#reproduce-the-two-workloads) for the
controlled tests. H1 uses a synthetic pen on an intact head. P1 uses two
instruments in a prepared exposure.

| Check | What the evidence supports |
| --- | --- |
| [Original sequence](#baseline-on-the-integrated-build) | Two H1 runs matched on all 783 synthetic commands. The available camera logs could not reproduce the real backlog and wrist loss. |
| [Disengagement](#disengagement-under-debt) | Admission 6 accepts disengagement at the next boundary, including under a forced backlog. A loaded blade can stay loaded after an input expires. |
| [Pen response](#pen-response) | At 30 desk mm/s the selected filter lagged by 21.9 ms. Two archived intervals gave 0.297 and 0.463 patient mm RMS. Whether the pens were stationary is UNKNOWN. |
| [Single pen](#single-pen-and-surface-placement) | With the case ready, the saved fit to first mount took under 3 s. Opening the head took about 75 s. Six sites reached contact during a short draw. |
| [Scalp cost](#scalp-overrun-diagnosis) | [Blade balance 2](#intact-scalp-execution) met the H1 execution limits. [Ten cuts](#ten-cuts-with-one-mounted-scalpel) connected and lifted at each size. Ticks still slow down with each cut; [strand revision 1](#what-grows-with-each-cut), off by default, removes most of it. |
| [Recorded profiles](#recorded-profiles) | Research retains the existing defaults. Hands starts in Rehearse with admission 6, steering 2 and direct blade balance 2. |
| [Prepared display](#display-latency) | Both [100 ms clocks](#final-display-measurements) missed. [Stage timings](#where-the-display-time-went) separate instrument changes, ordinary motion and physical effects. |
| [Drawing and contact](36-surface-agreement.md) | All sufficiently sampled camera classes passed. Sparse coverage and two sweeps without contact leave both openings unverified. |
| [Comparing reach](37-prepared-reach.md) | The preselected pair retained its order. Across 25 headings, vessel size reversed the order for 30 of 300 pairs on the original start and 26 of 300 on the later one. |

## Reproduce the two workloads

Build the native extension and desktop from the same checkout. Run one hidden
job at a time. Use new private output directories. On the owner's verified
drive the evidence root is `qc/realtime-rehearsal-20261231/`. These optional
case files are outside Git.

```sh
.venv/bin/python -m resectionlab.build_physics_native
pnpm --dir desktop build
H1=testcases/outputs/fullcase-20261228/world/ptnt9458-intact-v3d/intact-start.ressectionlab
P1=testcases/outputs/sandbox-20261213/world/ptnt9458-corridor-1/cusa-standoff.ressectionlab
.venv/bin/python scripts/realtime_workloads.py H1 "$H1" "$RUN/H1a"
.venv/bin/python scripts/realtime_workloads.py P1 "$P1" "$RUN/P1a" --places "$EVIDENCE/01/places.json"
.venv/bin/python -m scripts.realtime_report "$RUN/H1a"
.venv/bin/python -m scripts.realtime_report "$RUN/P1a"
```

### Comparing two display paths

Ordinary runs of one commit differ by about 30 ms in P1's p95, so they
cannot show what a change of 5 ms does. A replayed run gives the live engine
the hand commands of a recording, each at exactly its tick. The engine then
does the same work every time, which the digest at the end proves, and only
the page can differ. The driver sets the working view and waits.

```sh
REC=folder/of/a/native/recording           # holds recording.json
P1RUN=(.venv/bin/python scripts/realtime_workloads.py P1 "$P1")
"${P1RUN[@]}" "$RUN/s0" --places "$EVIDENCE/01/places.json" --recut --replay "$REC" --switch native-draw-hidden --switch-phase 0
"${P1RUN[@]}" "$RUN/s1" --places "$EVIDENCE/01/places.json" --recut --replay "$REC" --switch native-draw-hidden --switch-phase 1
.venv/bin/python -m scripts.realtime_compare --switched "$RUN/s0" "$RUN/s1"
.venv/bin/python -m scripts.realtime_clock "$RUN/P1a"
```

`--switch` changes the path every 200 ticks (5 s), and two runs of opposite
phase together show every tick once under each path. Only paths that are read at
each use and keep nothing of what they drew may change in a run:
`SWITCHABLE` in `desktop/src/viewer/referencePaths.ts`. `--check-switches`
draws the last state of a run once with each of them. Runs without
`--switch` are compared with `--a` and `--b`, and `--null` tells what the
method finds between runs of one path. The comparison gives the difference
in p50, p95, mean and the slow tenth with a 95 % interval. An interval
that holds zero reads "not resolved", never "no effect". Both clocks start
with the tick, so they are shorter than the two response clocks of a report;
what the page does before it sends a command is not covered. H1 cannot be
replayed this way because its pen is part of the page.

**Any later table here that compares two paths names the method, the
interval and the count.** What the method resolves on P1 at 1050 × 720,
from two replayed runs of the same path, each pair of three runs in turn:

| 95% interval of the difference, ms | Ordinary, 385 ticks | Physical, 923 ticks |
| --- | --- | --- |
| Mean | −1.5 to +0.5, −0.4 to +1.5, −0.7 to +0.6 | −1.6 to +2.0, −2.1 to +0.4, −2.4 to +1.2 |
| p50 | −2.0 to +0.8, −1.0 to +1.7, −1.2 to +1.1 | −2.0 to +4.7, −3.1 to +1.0, −2.7 to +3.2 |
| p95 | −10.0 to +4.8, −3.5 to +12.9, −6.2 to +7.4 | −10.1 to +4.9, −6.0 to +2.0, −10.8 to +0.7 |
| Slow tenth | −9.4 to +2.8, −1.8 to +11.3, −2.8 to +4.2 | −7.5 to +4.9, −5.8 to +4.5, −7.5 to +4.0 |

The mean sees a change of 2 to 3 ms. The p95 does not see one below about
10. Slow responses come from a few stretches of powered removal, and there
are too few of those. The owner's gate stays on p95. Whole runs differ more
than that: three runs against three others of the same path gave +3.5 ms
(+1.3 to +6.0) in the physical mean. So `--a` and `--b` are only for paths
that cannot change in a run.

Skipping hidden anatomy (`native-draw-hidden` is the path without it) was
measured this way, two switched runs, 385 and 917 ticks. Without it the mean
response is 0.7 ms longer (−0.7 to +2.2) on the ordinary clock and 1.1
shorter (−3.5 to +1.2) on the physical. Not resolved: whatever it saves a
response on P1 is under 2.2 ms. Its gain in GPU time per frame stands.

Ten paths may be switched. Nine of them and the current path each drew the
resting end of a run in full, with 0 pixels different. The tenth,
`native-full-redraw`, is that full draw. Pictures in motion were not
compared for this. Left out are the paths read once when the viewer,
a worker or a module starts (`native-temporary-buffers`, `native-soft-*`,
`native-math-hypot`, `native-override-per-vertex`, the sheet and head-wall
paths), those that change the picture (`native-cell-faces`,
`native-motion-resolution`), and `native-exterior`, which was not tried.

`realtime_clock` splits the responses of any stored run by the graphics
card's clock state at the answering frame, by whether the tick rebuilt the
fine region, by whether it removed material and by whether a tracker ran.

For the original H1d/e settings, set
`RESECTIONLAB_NATIVE_INPUT_ADMISSION=5` and `RESECTIONLAB_NATIVE_EDGE_BALANCE=1`
and pass `--steering-1`. Current
Hands takes request revision 2 steering. The tracker and the synthetic
driver declare the law on each neutral take.

Repeat with a second directory, then use `--size 1440x900` for the large
window. The default is 1050 × 720. The original P1 placements came from
`two-1050-upright1/live.json` in the December 22 archive. Both placement
and package hashes must match the December 29 W10-R0F0 setup. The five
upright holds use the original target, settings and sequence with film and
native recording off. In the wide run the hidden driver passes
`--map-working-view`. It intersects each original screen ray with the
recorded camera plane through the first sample at A, in RAS mm, then
projects that point through the new camera. The two sets of pixels,
plane anchor and physical points are in `workingProjection`. The same
rule applies to (600, 395). Existing physical stroke and obstacle
points are unchanged. A clipped site fails the launch.

All 79–91 linked physical responses of a run come from the 50 s in which the
cavity is cut; holding and releasing give none, also when repeated ten times.
`--recut` carries the trough on above its last row after the fifth release,
four rows in tissue not yet cut, for a steadier p95. The part before it is unchanged.

H1 uses the real Hands sockets and the intact v3d start. The December 31
session `phase1/live/session-caufYJbD` contains native commands and camera
measurements. There was no tracker wire recording. The deterministic v2
file uses the freehand fixture and a short sequence of measured desk
displacements. Before pickup, it moves the plane 11 mm deeper and the pen
33 mm up at 3:1. This preserves the original draw and leaves room to turn
and press near the recorded terminal command. Only that command's pose,
rounded in the desk frame, and the short displacement series come from
the physical session. The approach, turns, two 10 mm draws, 20 s hold
(including 10 s stationary), 170 ms loss, withdrawal and controls are
synthetic. The file and socket receipts are in `meter/`. Acquisition at
the synthetic source starts the software clock. Scheduler lateness is
reported separately. A renderer fence ends it. Neither is
an optical measurement. The first 800 ms of each approach are the declared
free-space interval. Keep pauses out of the sliding windows.

```sh
node desktop/scripts/summarize-hand-stream.mjs "$RUN/H1b/meter" "$RUN/H1a/meter"
.venv/bin/python scripts/native_tick_trace.py "$RUN/H1a"/meter/native/*-surgical-* --replay --out "$RUN/H1a/replay.json"
```

[The Hands meter](../../tracker/README.md#sustained-session-and-scores)
also records per-tick family times and admission state. The shared report
uses every active tick over 25 ms for the slow table and the slowest 5%
for a comparison when overruns are rare. It subtracts heat from inclusive
cutting and counts late reads once. Soft solver counters describe work
inside a family and do not add time to the total. A refusal and a sample
that expired before it could move are separate outcomes. Inspect failed
links, counts and machine load alongside either p95. The report separates
page receipts, refused socket packets and native effects. It also checks
the second pickup, both draws and the final withdrawal. The `loaded`
count uses positive native reaction, independent of the intended hold.
A sustained hold needs a positive reaction on every tick of both halves.
Check the actual acquisition intervals alongside the fixed file's schedule.
The nested stages of a slow response are means over the named events,
with counts for each clock. A credit or relay time belongs to a response
only for a matching command, effect tick and completed frame.

### In a visible window

Every automated run is hidden, so macOS never presents its frames. This
command does the P1 run in a visible, frontmost window. A person starts it.
It refuses to run without a terminal.

```sh
.venv/bin/python -m scripts.shown_rehearsal "$P1" "$EVIDENCE/01/places.json" "$RUN/shown1"
```

It waits until no other test runs here, then takes about ten minutes on
mains power. The window opens in front. Leave
mouse and keyboard alone until it closes. It prints, and keeps in
`shown.txt`, the card's time at each clock state, the GPU time per frame,
both response clocks by clock state, the display's refresh rate and the
frames the app drew. `--size 1440x900` does the larger window. State P1 is
the card's lowest clock.

Compare it with this run of the same command with its window calls stubbed,
so that nothing was shown (`27/dry1`, 1050 × 720, pixel ratio 2, 120 Hz
display). The card spent 50% of its working time at P1. GPU time per frame
was 8.5 / 22.8 ms (p50 / p95), with 8.3 ms at the fast clock and 21.9 at the
slow one. 30% of frames were slow. Ordinary responses were 66 / 110 ms and
physical ones 85 / 130. If the visible window shows far less time at P1, the
hidden numbers in this record overstate graphics time.

The report reads the states without administrator rights. To see them
directly, run this in a second terminal during the run:

```sh
sudo powermetrics --samplers gpu_power -i 1000
```

*GPU HW active frequency* is the clock. *GPU HW active residency* lists the
share of time at each frequency. A slowed card stays at the lowest one
listed.

## Baseline on the integrated build

The native binary hash starts `6b96a53d`, the desktop index hash
`6232ee13`. One hidden job ran at a time on the M2 Pro. Values are ms
except Hz, completed fps, counts and shares. Ranges are over every
active ten-second window. An asterisk marks an indicative measurement
under the project's load or swap rule. A response needs at least 100
linked events of that kind for a timing pass. A completed exercise
alone earns no timing pass.

| Run, 1050 × 720 unless marked | Tick p50 / p95 / max | Hz | Min fps | Peak debt | Motion n / p95 | Physical n / p95 | Accepted / partial / refused / expired |
| --- | --- | --- | ---: | ---: | --- | --- | --- |
| H1d* | 4.66 / 23.20 / 127.63 | 39.5–40.6 | 37.0 | 4 | 501 / 152.3 | 347 / 189.8 | 677 / 102 / 0 / 0 |
| H1e* | 6.64 / 22.18 / 45.94 | 39.6–40.3 | 37.7 | 1 | 509 / 146.5 | 345 / 185.7 | 678 / 98 / 0 / 0 |
| H1f* 1440 × 900 | 7.69 / 22.29 / 80.22 | 39.3–40.6 | 33.9 | 4 | 523 / 171.3 | 359 / 209.8 | 682 / 98 / 0 / 0 |
| P1a | 4.44 / 13.26 / 38.21 | 39.8–40.2 | 31.9 | 1 | 153 / 179.7 | 87 / 163.6 | 445 / 0 / 0 / 0 |
| P1b* | 4.47 / 12.05 / 66.29 | 39.7–40.3 | 34.2 | 2 | 153 / 185.5 | 91 / 140.6 | 446 / 0 / 0 / 0 |

Cancelled and superseded effects remain in the raw reports. P1a and P1b
had 99 / 102 and 93 / 116 respectively. Both completed all five holds
with zero lost or unexplained commands and zero walls older than the
drawn pose. The 232 and 183 stale frames showed coherent earlier pairs.
The second run's closing one-minute load was 4.83.

| Ticks over 25 ms | n | Soft % | Contact % | Cutting % | Publication % | Other % |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| H1d* | 62 | 51.86 | 43.83 | 3.01 | 1.04 | 0.25 |
| H1e* | 50 | 40.02 | 56.27 | 2.32 | 1.26 | 0.14 |
| H1f* | 59 | 48.14 | 45.52 | 4.73 | 1.26 | 0.36 |
| P1a | 22 | 81.18 | 14.19 | 1.60 | 2.82 | 0.21 |
| P1b* | 19 | 86.94 | 9.97 | 0.78 | 2.21 | 0.10 |

Contact was H1's largest cost over 25 ms, 47.91% across 171 ticks,
close to soft tissue at 47.24%. The order reversed in two of the three
individual runs. The full family breakdown, including thermal, fluid,
grasp and late reads, is in each report.

Soft tissue dominated P1 overruns. On the 48 and 33 physical responses
taking at least 100 ms, the mean from effect to frame start was 63.7
and 58.6 ms. Within that interval the wait for credit took 22.5 / 20.1,
the relay 13.4 / 12.4 and apply to frame start 22.3 / 21.0. Submission
then took 3.3 / 2.9 and the completion fence 27.2 / 27.4, the largest
individual post-effect stage. Each run's seven exchanges or placements
stayed in the motion clock. Their p95 was 1,746.6 / 1,739.1 against
151.4 / 125.0 on the other 146 movements.

### What the pen file reproduced

The earlier physical take used admission 2 and steering 2. It reached 250
ticks behind and refused 79 commands. At tick 31,650 its terminal snapshot
still had 9.72 N on the blade. A replay can recover the native state,
including commands at their original applied revisions. It cannot recover
the lost frames, wrist associations or wall-clock schedule preceding them.
The file exercises the current Hands path on the same scene, with admission
5 and steering 1.

The first complete attempt (H1c) drew the short stroke, then pressed another
5 mm. It fell 12 ticks behind but the cut opened under the blade. Just 61
ticks in the hold had positive reaction and none of the 400 stationary
ticks did. The earlier H1a and H1b harness trials had an incomplete
second pickup and an aborted setup respectively. They are excluded.
The second attempt (H1d) and its repeats use the oblique press described
above. No further trajectory was tried. This held the blade against the
tissue but did not reproduce the lockout. The synthetic wrist is always
associated outside the planned gap. There is no camera inference, no
preceding long sequence of cuts and no exact original wire stream.

| Run | Loaded ticks, moving / still | Stationary p95 ms | Acquired hold / gap ms | Free motion n / p95 ms | Unexplained commands |
| --- | --- | ---: | --- | --- | ---: |
| H1d* | 406 / 400 | 10.49 | 20,031 / 180 | 39 / 52.2 | 23 |
| H1e* | 402 / 401 | 12.25 | 20,044 / 176 | 39 / 67.7 | 25 |
| H1f* | 405 / 401 | 7.99 | 20,060 / 167 | 39 / 68.0 | 48 |

In each run all 1,030 packets reached the page and the second draw and
withdrawal succeeded with zero debt at the end. No commands were lost.
Some effects lacked a completed pose in time or a fenced pose lacked
the requested physical change. The active command counts above use the
shared window accounting. Raw reasons for both classifications are also
available in the individual command records.

H1d and H1e matched all 783 ordered commands exactly. The additional
cross-size comparison with H1f **failed** strict equality on the first
command. The fitted camera differs in the last bits. All differences
were pose components, with maximum translation difference 6.56 × 10⁻¹⁴
mm and quaternion component-vector distance under 2.8 × 10⁻¹⁶.
Timing determines application ticks separately in each live recording.

The session meter also includes setup and withdrawal. Its rates use native
active time for physics and the display interval for the other three.
A new visible pose needs a change in position, orientation, aperture or
instrument. The single response column here uses the production response
meter over the session. Use the two active-window clocks above for gates.

| Run | Physics Hz | Distinct poses/s | Completed fps | Observations/s | Response p95 ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| H1d* | 40.0 | 28.7 | 43.1 | 28.6 | 179.7 |
| H1e* | 40.0 | 28.7 | 44.1 | 28.6 | 173.9 |
| H1f* | 40.0 | 27.3 | 41.0 | 28.3 | 190.8 |

All six native H1 recordings, including the incomplete harness trials,
replayed to their recorded digests. The 31,650-tick physical recording
also reproduced its original digest after a mid-run restore at tick
29,000 with six workers.

## Disengagement under debt

From the repository root, on the trusted original H1d directory, run

```sh
.venv/bin/python -m scripts.realtime_disengagement "$RUN/H1d" --revisions 2 5 6
.venv/bin/python -m pytest tests/test_realtime_disengagement.py -q
```

The probe replays to tick 1,099 and publishes one tick of transient forces
before each trial. It gives the actual episode admission code and native
queue a clock 80 ticks ahead. Compare each force with the same continuation
without the command. Zero means the next boundary before running another
tick. Each pair of numbers gives the result alone and with an earlier
motion of the opposite hand scheduled for tick 79. A dash means admission
refused the request.

| Requested control | Admission 2, wait | Admission 5, wait | Admission 6, wait | First load decrease / zero load on 6 |
| --- | --- | --- | --- | --- |
| One unpowered lift sample | — | 80 / 80 | 0 / 0 | 2 / 4 |
| Release grasp | 0 / 79 | 0 / 79 | 0 / 0 | No grasp on a scalpel |
| Power off | 0 / 79 | 0 / 79 | 0 / 0 | Blade already off |
| Withdraw | — | 0 / 80 | 0 / 0 | 1 / 33 |
| Cancel motion | 80 / 80 | 0 / 79 | 0 / 0 | Stationary spring stays loaded |
| Stop episode | 0 / 79 | 0 / 79 | 0 / 0 | No later tick |

On revision 5 the load first fell on tick 82 for a lift and on ticks
1 / 81 for a withdrawal. All three revisions passed Release to the blade,
which refused it because there was no attachment. A separate fixture
lifted a material fold in a pair of jaws. Release ended the attachment
and its reaction on the first tick at 40, 250 and 2,400 ticks of debt.
A powered tool with a timed application also switched off on its first
tick. The bounds are in engine ticks. They exclude the remaining work
of a solve already running.

The real-time H1d trace stayed at 8.54–8.56 N from the last changed
sample through the gap, 410 ticks (10.25 simulated seconds), mean 5.18
ms and p95 10.49 ms, no debt. This hold did not sustain the backlog.
There is no new relaxation rule on marker silence. The tested release
paths are explicit operator commands.

### Watching the committed hand

Use `--audit-hands` with H1. The diagnostic counts every drawn anatomy
frame in `meter/h1-feedback.json`. Match the visible instrument to its
episode, hand, instrument and drawn tool revision. A new request alone
cannot establish movement. Following needs motion towards the request
within 1 mm. A tip farther away with a contact limit or measured reaction
shows Held by tissue. Removal in the last eight ticks is Cutting. A lag
of four ticks or more takes precedence while inserted. The refusal stays
beside the marker. The little circle denotes a separated request.

| Receipt in 02 | Size | Admission | Frames | Following while still | Missed delays | Peak / final debt | End |
| --- | --- | --- | ---: | ---: | ---: | --- | --- |
| revision2 | 1050 × 720 | 2 | 2,123 | 0 | 0 | 3 / 0 | Withdrawn |
| compact2 | 1050 × 720 | 6 | 2,132 | 0 | 0 | 3 / 0 | Withdrawn |
| wide | 1440 × 900 | 6 | 2,013 | 0 | 0 | 0 / 0 | Withdrawn |

Each received 1,030 packets and ended without Reset. None of these three
runs reached the warning threshold. Independent tests exercise the warning
on a delayed frame. Two-window captures show the change from cutting to
a held tool. The first diagnostic (`compact`) exposed an inspector stale
by one refresh and capture I/O on the motion path. The panel now reads the
latest sample, and the driver writes the captured images after the run.

### Turning away from the other instrument

In P1 the retractor's handle is leaned up beside the resting CUSA and then
to the side. When the first lean stopped early, the second did nothing for
about ten ticks and then jumped. Every one of the 16 such pairs in four
quiet runs followed a turn that had ended at the force cap. That one move
took 277–311 ms, up to five of some 145 ordinary moves in a run, and made
most of its unexplained commands.

The 16 recorded poses were placed in a recorded P1 world just before such a
turn, and the two presses repeated. The CUSA stopped the retractor in all
16. No stiff anatomy did. The hand's lean stood at 8.59 degrees, its torque
cap. `releasePush` drops the part of a lean that opposes a new turn when the
tool stands against stiff anatomy, but not when it stands against another
instrument. The command had to walk around the old lean first.

`RESECTIONLAB_NATIVE_TURN_RELEASE=2` declares `turnReleaseRevision=2` on a
live move and applies that rule to another instrument too. It is off by
default. A turn on into the instrument still winds up to the cap.

| Same 16 poses | Ticks before the turn to the side starts | Largest turn in one tick |
| --- | ---: | ---: |
| Default | 11–12 | 6.56–7.14 degrees |
| Turn release 2 | 0 | 0.90–1.13 degrees |

The commanded rate is 0.75 degrees a tick. The first step is larger by the
part of the old lean that already pointed to the new side. All 129 native
recordings from this round and the one before, 299,437 ticks, replayed to
their original digests. They do not carry the declaration.

Four quiet P1 runs at 1050 × 720 alternated the option off and on. In one
of the two off runs four turns ended at the cap, and the next turn took 278,
291, 282 and 280 ms. In one of the two on runs four turns ended there too,
and the next took 26, 37, 22 and 48 ms. The other run of each pair had no
such turn. Seven commands were unexplained in the off run with the stalls
and none in the other three. The run's p95 did not resolve a difference:
ordinary motion 106.1 and 87.2 ms off, 102.4 and 106.5 ms on, physical
change 106.1 and 108.6 ms off, 116.6 ms in both on runs. Repeated runs of
one build differ by as much. All four completed their five holds, lost no
input and drew no tool over older geometry. Evidence is under `10r/turnOff*`
and `10r/turnOn*`.

## Pen response

Run these from the checkout. The optional right-hand recording must start
with a declared five-second inactive hold. The report rejects interruptions.
A folder of camera measurements may also be supplied on its own.

```sh
tracker/.venv/bin/python -m resectionlab_tracker.pen_bench --measurements "$LIVE" --still "$FILE"
tracker/.venv/bin/python -m resectionlab_tracker.still "$FILE"
tracker/.venv/bin/python -m pytest tracker/tests/test_pen_bench.py tracker/tests/test_pen_tie.py -q
```

### Limits of the measurements

The archive has 21 camera logs under
`qc/hands-in-sandbox-20261230/phase1/live/`. Four include filtered tips.
No recorded, declared still take or raw rotations were found. The
**archived camera proxy** in `03/bench-proxy.json` uses the first
five seconds with gaps no greater than
40 ms for the first eligible pen in file order. No search by jitter. That
is Pen A in `session-VSvayFio`, 182 observations, 0.385 mm RMS at 3:1.
Centred positions from that interval supply noise for every path. They
may contain real movement. Orientation here uses a clean synthetic turn.

At 60 Hz the table gives mean distance behind on the known straight
segment from 0.6 to 1.5 seconds in patient mm at three desk speeds,
equivalent lag at 30 mm/s and 30°/s, stationary RMS at 3:1, peak advance
beyond a stop over 250 ms and the time of the filtered maximum relative
to reversal. Reversal time has one sample of resolution.

| Trial | 10 | 30 | 90 | 30 mm/s (ms) | Turn (ms) | RMS mm | Stop mm | Reverse ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Review settings | .269 | .640 | 1.117 | 64.0 | 105.5 | .305 | 0 | 50 |
| December 31 checkout | .147 | .239 | .293 | 23.9 | 44.5 | .332 | 0 | 16.7 |
| Steady | .180 | .253 | .287 | 25.3 | 36.7 | .320 | 0 | 16.7 |
| Medium | .111 | .189 | .236 | 18.9 | 31.2 | .344 | .005 | 16.7 |
| Fast | .074 | .139 | .183 | 13.9 | 26.0 | .356 | .014 | 16.7 |
| High | .039 | .087 | .122 | 8.7 | 17.4 | .367 | .028 | 0 |
| Selected | .181 | .219 | .232 | 21.9 | 31.2 | .297 | .001 | 16.7 |
| Selected, 30 Hz | .184 | .220 | .233 | 22.0 | 31.3 | .297 | 0 | 0 |

The selected position filter uses a 0.5 Hz minimum and a gain of 0.2.
Below 10 desk mm/s multiply gain by the squared fraction of that speed.
The separate orientation filter uses 2.5 Hz and a gain of 10. Landmark
filtering is unchanged. A slow derivative estimate was rejected because
it missed the existing 2 mm abrupt-start bound. The selected filter peaks
at 1.921 desk mm when starting at 60 mm/s at 60 Hz. At 10 mm/s its mean
lag distance is 0.034 patient mm greater than the December checkout.

Over all 48,259 published points, applying this filter again moved the
tip by 0.521–0.737 patient mm at p95 across eight pen/session pairs.
This measures additional filtering of existing captures. Their ground
truth is unknown. Pen B's first interval in the same session measured
0.454 mm originally and 0.463 mm after the extra pass, above 0.3 mm.
Both proxies meet the 1 mm first-hold criterion. A genuine new physical
still trial, a check of the moving pen and camera-to-screen timing remain
unmeasured.

### Moves the meter could not explain

An unexplained move is a command whose effect the meter could not match to a
picture. All of them were traced in one H1 run and six P1 runs of briefs 15
to 18. The engine dropped none and changed none.

| Runs | Commands | What happened |
| --- | ---: | --- |
| H1 (`17/h1Input`) | 71 | The blade already lay on bone at about 8.6 N, with the pen's target 4.3 mm below. It slid 1–70 µm along the bone and came no nearer |
| The same run | 2 | Contact had stopped the blade above its force limit, at 39 and 18.8 N. The engine carried it back out by 0.33 mm |
| P1 (six runs) | 69 | The retractor was asked to turn by up to 10° against dura. Contact held it, and it turned by less than 0.001° |
| The same runs | 1 | A 0.03 mm steer was cancelled one tick later, before a picture showed it. Still open |

These are the meter's raw counts. The tables count a move only if no other
picture answered it, which left 20 of the 73 in that H1 run.

The P1 moves were an error in the report. It called any difference in the
stored orientation a turn, so the meter waited for a picture of one. A turn
now counts from 0.005°, the smallest the meter can see drawn. The H1 moves
were real and drawn, but the meter knew no name for them. It now answers
`HELD_BY_STOP` or `CONTACT_RECOVERY`, and only if the picture shows the tool
where the engine put it. A move that was never drawn stays unexplained.

Every count of unexplained moves in this record is from before this change,
and may be too high. The response clocks in the same tables do not include these moves and
do not change.

### Steering and wrist ownership

The single-camera service may send an already acquired neutral pen before
the wrist solve completes. With every other detection omitted the test
received one take and 49 samples in order on the same hand. A conflicting
late detection ended the take in the same capture. Missing markers cancelled
power before the slower detector returned. There is no inferred wrist pose
on a missed detection. [Ownership limits](../../tracker/README.md#install-and-run)
describe when a new observation is required.

On H1 the first 800 ms of each approach measured 52.2 and 67.7 ms at
p95 on steering 1. With steering 2, `03/steering2` and `03/default`
measured 67.5 and 54.1 ms. Both withdrew with zero debt. The first run
showed all eight delayed frames, zero stationary Following frames in
2,176 observations. It reached 182.1 ms for motion and 207.3 ms for
physical response over the whole exercise. These clocks start at
synthetic acquisition and exclude optical capture and tracker filtering.

The first two launches had byte-identical tracker files and a different
first request. Orbit updates during startup changed the camera origin
by roughly 10⁻¹² mm. Registration now rounds camera coordinates once
to 10⁻⁹ mm and direction components to 10⁻⁹. The strict comparison still
operates on every command without a tolerance. The second pair,
`03/stable1` and `03/stable2`, had byte-identical inputs and all 783
commands matched, including 775 poses with steering 2. The two diagnostic
runs measured 63.4 and 40.9 ms in free space. Both were under other load.
All 39 delayed frames were identified and no stationary tip showed Following
in 3,876 frames.

The separate `03/free` trial with steering 2 and blade balance 2
swept 10 mm, along-stroke error 0.469 mm p95 at receipt, maximum
cross-track error 0.334 mm. One face-connected opening spanned every
0.5 mm interval, with no air removal. The hidden captures show the
skeleton before pickup and hide it with the tool mounted at both sizes.
The episode matched its replay digest. The direct steering tests include
a 1 mm plate, reversal of a real loaded blade, stale starts and expiry.

### A pen session that can be run again

[One command](../pen-session.md) now records a desk session so that its
failure can be repeated. The take of December 31 could not be repeated: it
had no camera pictures and no wire log. Ten raw minutes at 1080p and 60
frames/s would be 224 GB at 373 MB/s, and the recording drive writes about 65 MB/s. The marker
solver only reads the grey picture, so that is stored exactly instead (37 to
63 MB/s on test scenes, depending on camera noise). The colour film is
compressed. Hand landmarks, clock reads, desktop commands and socket replies
are kept as numbers. A writer process takes the pictures from a queue, so a
slow disk loses frames openly and never delays the pen. Before this, frames
were written inside the tracking loop.

| Check | Result |
| --- | --- |
| 70 rendered frames with press, lost wrist, lost marker and both delivery orders, decided again | every sent row identical |
| Changed landmark, clock, command, lost frame or unfinished file | reported as different |
| Scorer on a synthetic pen run (56 s, 2,986 frames) | replayed to its digest, 2 of 2 cuts connected, no failed lift |
| Pen card against the engine in that run | 247 frames disagree, 246 of them removal not shown |
| Delay test against a stand-in camera 400 ms late | 400.0 ms in all three trials |

The disagreement was real, and the engine was right each time. The card
kept only the newest tick that removed tissue. During steady cutting that
tick is often ahead of the picture, so the card ignored it and had no
earlier one. It then said *Held by tissue*, once for 0.85 s. In 244 of the
246 frames a later cut had replaced the one that applied. The card now keeps
the engine's list of cutting ticks and reads the newest one the picture has
reached.

The real hand model, the real camera noise, both blade arms under a hand and the
camera-to-screen number wait for the desk session.

## Single pen and surface placement

[Setup](../desktop-workflow.md#pick-a-place-on-the-head) uses one verified
pen first. During a single-camera check the tracker compares cube centres
and axes over at least six observations and 150 ms. It interrupts a hold
when the other pen moves at least 10 mm in the combined pose measure
and the requested one moves less than 3 mm. Both directions were tested
with synthetic poses. A real missed saved-fit check returns that pen to a
pivot with the reason. A wrong pen or a full-square overshoot consumes
no check. Stereo retains its original sequence.

The [hidden fixture](../agent-index.md#build-and-test) fits a synthetic
projected camera, fits a known Pen A, reopens the cache, registers the desk
and supplies a 0.6 s hold at the right ring. The resulting status sequence
drives the calibration controls and an empty-desk preview. The subsequent
poses are synthetic calibrated inputs on the local sockets. In
`04/picks2`, the preview came up at 1.60 s. The intact v3d head was
ready at 75.21 s. With the head loaded, repeating the saved-fit sequence
through the first mounted scalpel took 2.83 s at 1050 × 720 and 2.74 s at
1440 × 900. **Only setup with the case ready met 30 seconds.** From the
first saved-fit request at launch to the first mount, including the
repeated verification, the exercise took 78.13 s.

In three quiet intact-head runs (`05/direct6`, `direct8` and `direct10`),
the renderer installed the initial model at 16.02–16.29 s. The first
native pose arrived 55.82–55.86 s **after** that install. The first
completed native frame was at 72.10–72.34 s. These clocks in
`04/readiness.json` measure the app opening the case with cached package
data. The small moving pen in the empty preview confirms the input
stream while the operator waits.

On six separate visible skin patches in the same episode, the submitted
cursor at paper height coincided with the paper centre. The preview
transform and a ray from 12 mm above that cursor both measured 0.25 mm
clearance at the selected point. The pen lifted 12 desk mm at 3:1 for
pickup. The drawn native tip started 4.25 mm out in every trial. No
placement removed material. No trial used the depth controls. The
registration was fixed while the tip descended, rested, drew 3 mm
along the edge and lifted. Distances are normal to the initial rendered
surface, in mm. Angles are relative to the initial viewing ray.

| Width | Selected RAS mm | Slope | Resting native tip | First effect along draw | Removed sub-samples |
| ---: | --- | ---: | ---: | ---: | ---: |
| 1050 | 5.01, 57.59, 97.47 | 7.1° | 0.293 | 0 | 47 |
| 1050 | −37.08, 51.11, 84.52 | 45.0° | 0.662 | 0 | 142 |
| 1050 | 46.92, 48.44, 79.18 | 47.9° | 0.250 | 0.33 | 83 |
| 1440 | 4.68, 30.55, 107.47 | 24.9° | 0.293 | 0 | 136 |
| 1440 | −37.24, 23.97, 95.78 | 41.5° | 0.556 | 0 | 189 |
| 1440 | 47.58, 20.47, 89.58 | 52.3° | 0.250 | 0.67 | 8 |

Both `04/picks1` (straight descent) and `04/picks2` (descent plus a
short draw) reached contact on descent at four sites. A pure vertical tap
missed the other two. The table uses the first sampled native contact,
resistance or removal. On the 1050 right slope, removal preceded the
first sampled contact flag at 1.50 mm. All six trials reported contact,
removed material and lifted clear during the draw exercise. Both sets
of captures were checked at both sizes. The 2,024-tick edge balance 2
recording replayed exactly. A physical camera repeat remains open.

With the original blade solver (`04/default`), the two interactive runs
took 2.84 and 2.83 s. The same six points and paper heights produced
first contact or removal at the same sampled distances. The native
recording replayed exactly. The calibration and scale controls are
unavailable while the hand reports load. Withdrawal remains available.

Three additional default starts (`04/post`, `post2` and `post3`)
agreed at the first site on a 0.25 mm gap, then stopped on a pen
gap at sequence 18, 17 and 16 respectively. The latter two round trips
were 53.99 and 54.24 ms. The fixture timestamps the input 70 ms before
sending. The reply times include work after receipt, so they cannot
establish exactly when the 120 ms guard fired. None of the three
verified the six-site exercise.

## Scalp overrun diagnosis

Before comparing new options, the two largest measured costs across H1d,
H1e and H1f were **contact** (14.98 ms per overrun, 47.91%) and **soft
tissue** (14.77 ms, 47.24%). The table splits the 171 ticks over 25 ms
by reported topology changes. Time columns are means in ms. Work columns
show median and p95 summed across regions. Topology time is inside soft
time. A topology change can reflect a moving active region as well as a cut.

| Tick set | n | Contact | Soft | Topology | Cut | Publish | Elements | Active contacts | Rounds | Iterations |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- |
| All overruns | 171 | 14.978 | 14.770 | 0.238 | 1.069 | 0.368 | 2,210 / 2,557 | 1,834 / 3,249 | 4 / 6 | 27 / 54 |
| Rebuilt | 118 | 13.527 | 16.884 | 0.345 | 1.382 | 0.355 | 1,956 / 2,557 | 1,772 / 2,782 | 4 / 6 | 30 / 57 |
| Unchanged | 53 | 18.208 | 10.064 | 0.000 | 0.371 | 0.398 | 2,557 / 2,557 | 3,238 / 3,277 | 2 / 4 | 22 / 33 |

The 118 ticks rebuilt 146 regions. Of those ticks, 94 removed material
and two reported rejected settles. Across all 171 overruns, 168 had
positive right-hand reaction and 109 removed material. No cold restart
or fallback was reported. At 127.63 ms, the slowest tick spent 118.18 ms
in soft tissue, 0.93 of it on topology. Failure revision 7 already
applies to the intact baseline. Sheet revision 1 and the original edge
balance are the references. The checkout also has a versioned direct
blade balance, qualified separately below because contact is a leading
cost and it needs no new material declaration.

## Scalp stroke checks

Use a new private output directory for each hidden desktop run. For a
trusted local single-pass recording from the [freehand command](../agent-index.md#build-and-test),
run `.venv/bin/python -m scripts.realtime_strokes NEW_OUT`. On a POSIX host
this runs the three clocks below. Use the same freehand command with
`--ten-cuts` for the series and then
`.venv/bin/python -m scripts.realtime_strokes NEW_OUT --series`.
The series requires native recording and steering revision 2.
`--twenty-cuts` draws ten more strokes halfway between the first ten, 1 mm
apart, and is scored the same way.

Each score uses the **newly** cleared sub-samples from the native material
grid. It reports all six-neighbour components. The largest single
component must reach all twenty 0.5 mm intervals along the requested
10 mm path in patient RAS. Disconnected specks cannot fill in a missed
interval. The score does not certify a uniform depth or an open gap at
every depth.

### One draw on three clocks

`05/before` used the reference edge balance and steering 2. The grid
lost 2,890 samples in a single component covering all 20 intervals.
The p95 along-path error was 0.44 mm at receipt. The [clock comparison](../../scripts/realtime_strokes.py)
branches from the same mounted world, just before that recording's first
move. It reissues all 138 positive-sequence move requests at the original
relative tick intervals, including the gap. It lets the scheduler decide
when to apply, expire or refuse them. It does not inject the desktop's
70 ms sample age, play back old cancellations as new input, or reuse the
app's recorded final digest as the expected result for different schedules.

| Clock | Peak debt on request | Refused | Expired | Cleared | Largest | Components | Intervals |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Unpaced | 0 | 0 | 0 | 2,817 | 2,749 | 7 | 20 |
| Paced, quiet | 1 | 0 | 0 | 3,383 | 3,307 | 4 | 20 |
| Paced, delayed | 59 | 17 | 0 | 2,990 | 2,929 | 3 | 20 |

The delayed run suspends only the verifier's own child midway through
the draw for 1.5 seconds. Both runner and mailbox resume against their
original clocks. Each resulting native log reproduced its own final bytes,
and each blade ended with zero reaction. See `05/clocks1.json` for start
and stimulus hashes and per-request timing. The amount removed depends
on the clock. There is no split in the main cut in these three trials
and no basis here for changing the blade sweep. This does not reproduce
the operator's missing camera history or rule out fragmented cuts on
other paths.

### Same freehand stroke, original and direct balance

The direct solve (`05/after`, blade balance 2) kept steering 2 and the
same synthetic desk motion, tilt, clock and deliberate 170 ms gap. It
also covered all twenty intervals. The main opening accounted for
2,939 of 2,947 newly empty grid samples. There were six much smaller
components. Both desktop trials travelled 10.00 mm and passed all five
scalpel checks with the recorded material. The absolute p95 along-path
error changed from 0.436 to 0.494 mm. Both logs replayed exactly.
The trials resumed twice and once respectively. They share a requested
stroke, not an identical application log.

The before and after captures at 1050 × 720 and 1440 × 900 show a
continuous diagonal opening with distinct edges and a pale interior.
The blades ended above the right end of the cuts. The interior colour
alone does not identify a tissue layer. The native scene identifies
label 1 as scalp skin and label 2 as subcutaneous tissue and galea
together. The two draws removed 2,403 / 487 and 2,469 / 478 samples
from those labels respectively. There was no bone removal. Both scalp
labels belong to the same elastic region. The model cannot isolate
galea depth. No display-only groove or padding is added.
The desktop's right-hand removal events reported 1,585 and 1,480
samples respectively. These are indications of a cutting event.
Use the grid change for the opening, not the sum of sparse event
receipts. A net grid change can also include detached material.

### Ten cuts with one mounted scalpel

The [series driver](../../desktop/electron/hands-incisions.cjs) runs the
same sequence in one hidden native episode. It clicks the centre of the
visible head, checks the paper clearance, then uses the existing depth
control once to reserve 3 mm of cutting travel before pickup. The desk
scale is 3:1. Each line has a 35 mm descent at the desk, a 30 mm draw with
small changes of tilt, yaw, roll and pressure, and a full lift. Successive
lines are 2 mm apart in patient space. Inputs are 40 ms apart with live
timestamps. No reset, new mount, sensor correction or plane change is
allowed between strokes. Add `--size 1050x720` to switch to the compact
window after selecting exactly the same point. The default drawing window
for this series is 1440 × 900. Both layouts are captured after withdrawal.

The scorer replays to the exact recorded digest and final bytes. At each
boundary it reads the new grid change independently of every earlier cut.
Each requested line is 2 mm from its neighbour. Within the main component,
every 0.5 mm interval must also have a removed sample strictly within 1 mm
of its own line in the transverse direction. The report keeps these counts
in `stripBins` alongside the unrestricted projection. Depth is unconstrained.
Crossing to the next site requires zero native load and unchanged material.
Each lift must return within 1 mm of the requested endpoint in air, with
no remaining contact or reaction. It also checks for an acknowledged
end of control, one initial placement and one final withdrawal.

The first run (`05/series1`) used the older camera-aligned H1 plane,
11 mm depth reserve. The shallow first pass reached only 8.97 mm.
The remaining nine passed. All ten lifts cleared. The control sent after
the last sample had the single-draw driver's 70 ms backdating and lost
its socket. The driver now timestamps that control on the same clock as
the samples. The initial run reached 27.60 ms p95, 39.0–40.9 Hz, 24.6
completed frames/s minimum and eight ticks of debt.

With the surface normal instead (`05/series2`), the selected point
was (4.68, 44.81, 103.87) mm RAS. The initial paper centre measured
0.25 mm outside. Every pass had one face-connected opening across all
twenty intervals and finished clear. All 1,760 samples were acknowledged,
including 60 unchanged ones. The control ended and the operator withdrew
the blade. The last column uses the approach through the lift and the
brief rest in air, excluding the crossover.

| Pass | Main component | Grid cleared | Components | Native right hand | Page effects | Tick p95 ms |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 2,446 | 2,464 | 3 | 1,307 | 1,288 | 15.67 |
| 2 | 2,157 | 2,208 | 7 | 1,221 | 1,170 | 16.72 |
| 3 | 3,047 | 3,109 | 9 | 1,347 | 1,290 | 19.04 |
| 4 | 3,251 | 3,291 | 13 | 1,414 | 1,306 | 20.13 |
| 5 | 2,732 | 2,752 | 12 | 1,423 | 1,368 | 20.98 |
| 6 | 3,427 | 3,496 | 10 | 1,486 | 1,388 | 20.81 |
| 7 | 3,892 | 3,956 | 11 | 1,545 | 1,425 | 23.14 |
| 8 | 3,215 | 3,497 | 44 | 1,285 | 1,148 | 24.57 |
| 9 | 3,078 | 3,208 | 24 | 1,333 | 1,130 | 24.35 |
| 10 | 2,119 | 2,200 | 26 | 1,050 | 924 | 25.14 |

The series including crossovers took 22.30 ms at p95 but missed the
sliding windows at 39.2–40.3 Hz, 25.2 completed frames/s minimum and
five ticks of debt. These extended runs used the direct balance. Their
timings are indicative. The shorter standardized H1 timing check is
reported separately.

The next series kept the same surface placement and fixed depth
adjustment. For the captures after withdrawal the driver also turned off
the tracking guide so that the centre marker could not hide an opening.
Each replay reproduced the final native bytes and digest. Min samples
is the smallest count in **any** of the 200 half-millimetre intervals
within the ten transverse strips. The expiry counts show immediate
and later cancellations among the submitted moves.

| Take | Width | Connected on line | Clear lifts | Min samples | Expiries | Tick p95 ms | Hz | Min FPS | Debt |
| --- | ---: | ---: | ---: | ---: | --- | ---: | --- | ---: | ---: |
| series3 | 1050 | 10 | 10 | 55 | 0 / 2 | 19.29 | 39.7–40.2 | 26.6 | 0 |
| series4* | 1440 | 10 | 10 | 37 | 0 / 0 | 21.35 | 39.7–40.2 | 25.1 | 0 |
| series5* | 1440 | 10 | 10 | 30 | 0 / 0 | 21.27 | 39.6–40.4 | 25.7 | 2 |
| series6 | 1050 | 10 | 10 | 47 | 0 / 2 | 22.65 | 39.7–40.3 | 27.6 | 0 |
| series7* | 1440 | 10 | 10 | 39 | 0 / 2 | 22.06 | 39.7–40.4 | 25.3 | 1 |

The compact run had a quiet machine at both ends (1.80 → 3.73).
The net changes for series3 and series4 were 28,667 / 3,493
and 26,846 / 3,142 newly empty sub-samples of labels 1 / 2. All ten
cuts in each run reached label 2. No other label lost material.
The mean completed frame rate during individual passes fell from 54.6
on the first to 29.2 on the tenth. Native p95 in those passes was 16.32
and 18.66 ms. The missed frame limit belonged to the display path.
The captures show ten parallel openings with a pale yellow interior
in places. Several thin diagonal marks near the lower-left orientation
control were also visible on the original single-draw capture. They
are outside the new cuts.

The first wide repeat (series4) ended at load 5.96 and is indicative. Its first sample
in air reported a gap before the first approach. The driver reacquired
and finished with 1,699 moves and 60 unchanged samples. The earlier
series driver inherited the single-stroke take's 70 ms simulated camera
delay and timestamped the following samples at the socket. The first
40 ms interval could therefore consume 110 ms of the 120 ms allowance
before measurement or IPC. The driver now takes control once after zoom
and setup, using the same acquisition clock throughout the series.

In series5 the first motion arrived 49 ms after the neutral take.
After the first lift, 141 ms elapsed before the next sample. The
watchdog ended control and that sample was refused. After reacquiring
in air the trial finished with 1,699 moves. The final load was 4.10.
The driver now uses the verified end of the preceding lift as the
start of the next crossover, removing a duplicate page query. It
still checks every lift and uses the ordinary 120 ms timeout.

With the duplicate query removed, series6 and series7 each acknowledged
all 1,760 samples without reacquiring. The first samples followed the
neutral takes by 48 and 43 ms. The longest intervals were 84 and 108 ms.
The machine readings were 1.56 → 3.94 and 1.59 → 4.48. Every approach
reached the combined subcutaneous tissue and galea label. The captures
show the ten cuts and the withdrawn hand at both sizes. The display
limit still failed even though physics stayed in budget. The full
series therefore exits 1 and remains a display regression case.

Two further runs under heavy load (`05/tenMini1` and `tenWide1`) used
the new Hands default. Every lift cleared the next crossover. The ninth
compact cut and the first and fourth wide cuts lacked a continuous
opening along the full path. The compact run lost 98 of 1,554 moves
to expiry before their first tick. The wide run lost 305 of 1,486.
Peak debts were 115 and 80 ticks respectively. Both runs missed all four
execution limits. They are overload cases, excluded from quiet timings.

A sample cancelled at its own input boundary cannot produce a first
tick. A later expiry still permits earlier motion. The single-pass
before and after logs had 2 of 138 and 0 of 139 moves expire before
their first tick respectively. Another 35 and 36 expired after starting.
The first and second ten-pass logs lost 47 of 1,692 and 3 of 1,700
moves to immediate expiry respectively. There were another 27 and
2 later expiries. Receipt status alone cannot establish that an input
moved the tool.

`scalpBudget` reports each of the four execution limits separately.
Missing clocks stay unknown. `qualifiedH1` additionally requires the
complete H1 exercise and a quiet machine. Neither field certifies the
separate motion or physical response clocks. The series scorer exits
with status 1 if either its material and lift checks or its extended
timing limits fail.

#### What grows with each cut

Brief 11 measured each pass on the page and in the engine. The January 1
runs kept the same plan, and every run connected ten cuts and cleared
ten lifts.

| Mean per pass | 1 | 3 | 5 | 7 | 10 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Sheet posing, ms per update | 7.3 | 14.3 | 19.4 | 25.6 | 27.0 |
| Draw calls | 71 | 79 | 82 | 86 | 90 |
| Triangles, millions | 4.98 | 5.02 | 5.05 | 5.08 | 5.13 |
| Active scalp nodes, rebuild ticks | 1,290 | 1,475 | 1,746 | 2,045 | 2,178 |
| Iterations of the longest round, median | 16 | 27 | 46 | 50 | 49 |
| Full contact rounds per rebuild tick | 1.02 | 1.04 | 1.03 | 1.03 | 1.02 |
| Tool contact rows, rebuild ticks | 110 | 124 | 129 | 126 | 96 |

Between passes, with the blade in air, a tick stays at 0.2 ms.

**The page posed every finished cut again on each update.** It now
revisits only the vertices that a changed cell can reach
([pose history](../../desktop/src/viewer/docs/03-native-world-liquid-wounds-bodies-and-deforming.md)).
`native-whole-sheets` selects the old path. In two alternating pairs over
34 s of one recorded series (`11/ten.rlus`), completed frames went from
33.3 and 33.2 to 44.5 and 44.3 per second and posing from 23.9 to 14.4 ms.
A full recompute after each of 24,416 sheet updates found no different
vertex. The pictures of each pair agree except at most four pixels, by at
most two levels, which repeats of one path also show.

| Live take | Width | Tick p95 ms | Pass 1 / 10 p95 | Frames/s, pass 1 / 10 | Min FPS | Scorer |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| ten0, before | 1050 | 23.7 | 16.5 / 23.6 | 56.2 / 26.4 | 23.7 | fails |
| tenStages, before | 1050 | 21.2 | 16.6 / 22.1 | 55.2 / 32.2 | 29.2 | fails |
| ten0w, before | 1440 | 20.5 | 15.0 / 22.6 | 56.7 / 26.0 | 24.3 | fails |
| sheets, after | 1050 | 22.4 | 15.7 / 25.8 | 57.8 / 33.0 | 31.2 | passes |
| sheetsw, after | 1440 | 21.3 | 15.5 / 23.3 | 58.1 / 34.2 | 31.1 | passes |

Of the vertices still visited, 84% ended at a new position, because about
half the displaced cells change on every update. The sheets are therefore
now posed [where they are drawn](#posing-and-fits-off-the-main-thread).

**The engine still misses the gate.** The tenth pass must stay within 15%
of the first. The solved region keeps its size and its contact rounds. Each
iteration gains less: 0.50 decades of residual on the first pass and 0.17
on the tenth. Lanczos values from the recorded conjugate-gradient steps
place the loss in one connected component. The smallest eigenvalue of the
preconditioned system falls from 0.22 to 0.012, and the count below 0.1
rises from 0.1 to about 8, while the largest stays at 1.00. The coarse
levels do not represent a few soft modes of the cut tissue. The blade's
contact rows and the cuts at rest, which brief 11 names, are not the cause.

**Those modes are slivers left between neighbouring cuts.** Strand
revision 1 solves each sliver exactly
([what it does and how accurate it is](../simulator-qualification/05-slivers-between-cuts.md)).
It is off unless `RESECTIONLAB_NATIVE_STRANDS=1` declares it. Each pair
below was recorded at 1050 × 720 from one build and replayed.

| Take | Iterations of the longest round, pass 1 / worst / last | Live p95 ms, pass 1 / worst / last | Replayed p95 ms, pass 1 / worst / last | Peak debt | Scorer |
| --- | ---: | ---: | ---: | ---: | --- |
| te0, ten cuts, today | 16 / 76 / 75 | 16.2 / 36.2 / 34.6 | 9.7 / 23.1 / 22.9 | 11 | over budget |
| te1, ten cuts, strands | 16 / 19 / 19 | 15.3 / 23.3 / 21.1 | 9.0 / 16.0 / 13.3 | 2 | within |
| tw0, twenty cuts, today | 16 / 41 / 29 | 17.3 / 27.4 / 19.3 | 10.0 / 18.1 / 13.3 | 2 | within |
| tw1, twenty cuts, strands | 16 / 18 / 17 | 16.2 / 21.1 / 17.6 | 9.5 / 14.3 / 10.8 | 1 | within |

The iterations no longer grow. Frames completed per second were 56 to 79
in all four. In the twenty-cut series the last ten strokes run halfway
between the first ten. They meet loosened tissue, clear about a quarter as
much, and rarely clear the whole line, so their last pass is an easy one.

**The gate is met on twenty cuts and missed on ten.** The last pass must
stay within 15% of the first. With strands it is 9% slower live (13%
replayed) after twenty cuts, and 38% slower (48% replayed) after ten. What
still grows is the amount of tissue to solve: displaced tissue stays in the
region, and the scalp alone goes from about 1,250 to 2,250 nodes. Solver work
per iteration follows it.

The finished incisions of each pair were opened at both window sizes. The
openings have the same outline and the same surface. The small islands left
standing differ, as they do between two takes of one build.

### Ten cuts that remove nothing

The same series with a blade
[without a width](../simulator-qualification/07-cuts-without-a-width.md)
(`RESECTIONLAB_NATIVE_EDGE_SPLIT=2`, off by default), Rehearse profile,
strands off in both. Each column is a live hidden take.

| | Groove, 3 takes | Split, 3 takes | Split, final drawing, 4 takes |
| --- | --- | --- | --- |
| Samples removed | 29,602–31,272 | 0 | 0 |
| Tick p95 | 22.7–25.2 ms | 17.4–18.1 ms | 18.5–18.8 ms |
| Lowest completed frames/s | 54.9–55.6 | 71.7–73.0 | 69.1–72.2 |
| Mean frame gap, first to tenth cut | 13.1 to 17.9 ms | 13.1 to 13.4 ms | not taken apart |

The last column was recorded with other work on the machine (load 2.3–4.3),
so it is not a quiet result. At 1440 × 900 one such take gave 17.9 ms and 58.5
frames/s. The first drawing of a split rebuilt every finished cut on each
update and fell to 16 frames/s; a finished cut is now drawn once.

**The gate asks for ten clean incisions, and three takes of twelve miss it by
one stroke.** In each, half a millimetre at one end of the line stays joined.
The groove passes because it runs 1–2 mm past the line.

### Disengagement on the scalp options

All these trials start from H1's loaded stationary hold. They use 80
ticks of debt, with and without an earlier opposite-hand motion. Both
orders gave the same result. All lifts and withdrawals were accepted
at the next boundary. A 1 mm lift is a single expiring tracked sample.
The 10 mm lift is an ordinary continuous 15 mm/s move along the same
initial reaction direction. A withdrawal follows the tool's own axis.
The latter two columns of tick counts end at the first zero that
persisted to the end of the 92-tick observation. The last two columns
report peak reaction during the command in simulated newtons.

| Take | First decrease on a 1 mm lift | N left after 1 mm | Clear after 10 mm request | Clear after withdrawal | Peak N on 10 mm | Peak N on withdrawal |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| control | 2 | 0.103 | 66 | 27 | 111.18 | 80.01 |
| sheet | 2 | 0.079 | 68 | 30 | 82.33 | 71.67 |
| direct1 | 2 | 0 | 31 | 32 | 52.97 | 100.31 |
| direct2 | 1 | 0.058 | 66 | 24 | 60.82 | 75.01 |
| direct3 | 2 | 0 | 65 | 24 | 43.91 | 157.34 |
| direct5 | 2 | 0 | 66 | 28 | 38.46 | 115.62 |
| direct6 | 2 | 0 | 76 | 29 | 47.07 | 100.02 |
| direct7 | 2 | 0 | 37 | 26 | 26.40 | 7.30 |
| direct8 | 2 | 0 | 67 | 31 | 54.86 | 69.69 |
| direct9 | 1 | 0 | 65 | 31 | 49.72 | 201.70 |
| direct10 | 2 | 0.101 | 59 | 18 | 46.67 | 10.41 |

A first decrease is not a monotonic unloading guarantee. The continuous
moves reached zero at least once by tick four, then sometimes encountered
material again. Large transient reactions remain in the simulator.
A short sample can also end with a small sustained load. None of these
forces has been verified against a physical pen or tissue.

### Intact scalp execution

Each run under `05/` used admission 6 and tracked steering 2. The control
retained failure 7, sheet 1 and blade edge balance 1. The sheet run
changed only the sheet to revision 2. The direct runs changed only
the blade edge balance to revision 2 from the control. This existing
option solves the blade contact directly. It can change the cut and
reaction, so its revision belongs in the recording. The two rightmost
columns are separate p95 response clocks in ms. An asterisk means that
at least one machine reading was outside the quiet limits.

| Take | Window width | Ticks | p95 ms | Hz in 10 s | Min FPS | Debt | Over 25 ms | Motion | Physical |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| control* | 1050 | 1,984 | 25.55 | 39.6–40.2 | 33.2 | 2 | 130 | 181.3 | 206.0 |
| sheet | 1050 | 1,982 | 29.08 | 38.6–41.4 | 32.5 | 13 | 180 | 213.2 | 249.4 |
| direct1* | 1050 | 1,983 | 19.15 | 39.6–40.3 | 32.8 | 2 | 19 | 157.2 | 198.1 |
| direct2* | 1050 | 1,975 | 16.36 | 39.5–40.4 | 32.4 | 3 | 6 | 151.6 | 179.1 |
| direct3 | 1050 | 1,986 | 17.59 | 39.8–40.2 | 36.3 | 0 | 3 | 154.5 | 184.0 |
| direct5* | 1050 | 1,981 | 16.63 | 39.7–40.2 | 34.9 | 0 | 3 | 158.3 | 191.9 |
| direct6 | 1050 | 1,986 | 16.49 | 39.8–40.2 | 34.6 | 0 | 6 | 160.7 | 193.9 |
| direct7* | 1440 | 1,993 | 18.16 | 39.8–40.2 | 33.5 | 0 | 6 | 168.8 | 203.6 |
| direct8 | 1440 | 1,998 | 17.92 | 39.8–40.2 | 35.2 | 0 | 5 | 170.9 | 199.3 |
| direct9* | 1050 | 1,990 | 15.98 | 39.8–40.2 | 32.0 | 0 | 5 | 161.7 | 188.0 |
| direct10 | 1050 | 1,982 | 16.95 | 39.8–40.2 | 30.0 | 0 | 5 | 160.2 | 189.1 |

The `direct4` run failed before the exercise. The first neutral take
appeared 161 ms in the future on the page, despite a 2 ms socket round
trip. All three takes were refused and no move reached the blade.
The resulting idle run reproduced its digest. It supplies no evidence
for speed or lift. The [clock translation](../episode-stream-contract.md#two-local-hand-sources)
now measures changes to the page and runner clock origins locally.
Regression tests step the wall clock forward 163 ms, back 164 ms and
back to its original value. They preserve the ages of fresh, stale and
future samples through the page queue.

The three quiet runs on the corrected desktop were `direct6`,
`direct8` and `direct10`. The one-minute load averages were 2.52 → 3.76,
1.37 → 3.68 and 1.45 → 3.83. `direct5`, `direct7` and `direct9` ended
just outside the limit at 4.01, 4.02 and 4.03. The earlier `direct3`
passed on the same native build before the desktop clock fix.

All three quiet runs acquired 1,030 packets, held contact and withdrew.
No command was lost. The response meter left 19, 15 and 23 commands
unexplained respectively. Free-motion p95 was 41.9, 48.5 and 42.0 ms.
All four H1 execution limits passed. The slower-response columns in
the table include loaded work and tool exchanges. Neither response
clock met 100 ms for the full exercise.

The first reports using admission 6 had a missing session aggregate.
The raw episode counters were present, but the reader only recognised
revisions 2 through 5. Recalculating the 19 prior runs with that reader
fixed recovered the counters and left every other reported field intact
(`05/admission-audit.json` and the individual `verified-report.json`
files). The three quiet runs above had zero admitted or refused inputs
while behind. The sheet run admitted 155 while behind and refused none.

The direct solver met the intact H1 limits without shrinking the cover
or introducing a new scalp section. The current 3 mm cover is sized for
two four-tick intervals of travel at 15 mm/s. Keeping it preserves that
margin. No cut-only or membrane model was added. The original blade
balance remains available through Research or an explicit override.
The ten-incision exercise has its own, longer timing record.

### Rechecking the original scenes

Each [source benchmark](../agent-index.md#build-and-test) used
`scripts/engine_segment_bench.py PACKAGE --from source --start 0 --count N`.
The current engine matched 63 of 63 recorded state IDs across the
five original segments in `05/oracles`. The counts were 13 on corridor 2,
12 each on exposure and intact and 13 each on v3 and v3e2.

The [six original replays](15-native-real-time-defects-s4.md#native-replay-budget-december-20)
matched their recorded digests twice with four workers. Use
`scripts/native_replay_budget.py --against FIRST.json SECOND.json`
on two independent exact receipts of the same recording. All 31,686
ticks agreed on the contact, solve and material decisions. Summing
per-region solver timers is invalid for concurrent regions. At tick 101
of `02d3d177` they totalled 5.65 ms within 3.06 ms of elapsed soft time.
The unpaired budget rejected this, as designed. The paired comparison
uses the enclosing wall clock. The three short siblings of one, five
and six ticks also matched.

The additional nine episodes in `05/legacy` cover 34,948 ticks. Seven
matched their existing expectations (four previously declared
rebaselines, the December 29 W10 run and both recorded Hands replays).
Two previously documented Q2 mismatches remain. The actual digests of
`t1050-b` and `t1440-b` start with `380ce24ec1d1` and `85dd90eeb70f`.
Both full digests and their sole differing section, fluid, matched
the before and after columns of the December 30
`phase3/historical-comparison.json`. Neither is an exact recording pass.
No expected result was rewritten.

The [full original set](33-contact-round-trip-on-the-default-renderer-r2.md)
combines the six with eight longer sessions. All 14 reproduced their
original full final digest and every family across 167,697 ticks.
`05/fourteen.json` records the original and actual digests and the
receipt hashes. The additional eight ran unpaced with six workers.
Their scene, baseline, recording and final-state file hashes are in
`05/manifest-inputs.json`. Missing scene and state files for six of
these came from the verified `sandbox-20` archive in
`archive/closed-evidence/pr-35-development-20261230/`.

The separate December 20 file list contained 50 entries. All 36 native
inputs were present and matched. Of the remaining 14 files, seven
matched in place, two archived display reports matched from `sandbox-14`
and four source files matched Git revision `12421993`. The available
Q1 aggregate `sandbox-20261214/q1/results.json` is dated December 24 and
differs from the hash of the December 20 copy. It supplies no replay
expectation here.

The full physics, Hands, workload and native budget sweep with the
freehand recording enabled took 1,840 s. It recorded 1,649 passes, nine
skips (three held-out bone references and six opt-in timings) and 21
expected failures. The checkout has 18 strict expected-failure marks
in seven physics test files. One grasp mark covers two cases. The jaw
suite reports another two conditional failures. All eight test files
matched the checked-out commit byte for byte.

## Recorded profiles

[Launch and display](../desktop-workflow.md#sandbox-profiles) ·
[Recording contract](../episode-stream-contract.md#5-instruments-at-start) ·
[Regression tests](../../tests/test_simulation_profile.py).

Research reproduces the original 39-field start key. The complete profile
also distinguishes settings missing from that key. In particular the
same scene can have different sheet revisions. The historical checksum
alone could not distinguish them. A second checksum binds the scene and
the effective settings. The old physical checksum remains in snapshots.

Rehearse adds admission 6 for [disengagement](#disengagement-under-debt),
steering 2 for [declared fast takes](#pen-response) and
[direct blade balance 2](#intact-scalp-execution). A `--hands` launch
selects this profile by default. The blade revision can change contact
and removal. Research retains balance 1. To use that original solver
with the faster controls, set `RESECTIONLAB_NATIVE_EDGE_BALANCE=1`.
The override appears in the running profile and recording. Replay
uses the saved values even for earlier Rehearse recordings that used
balance 1 implicitly.

The default H1 launches below specified no profile, blade or steering
option. All recorded Rehearse with balance 2 and no overrides, matched
the starting bytes of `direct6` and the profiled scene of `headers2`,
and replayed every tick to the saved digest.

| Run under `05/` | Replayed ticks | Tick p95 ms | Peak debt | Quiet | Complete |
| --- | ---: | ---: | ---: | --- | --- |
| hMini2 | 2,237 | 20.75 | 2 | No | Yes |
| hMini3 | 2,243 | 50.89 | 124 | No | No |
| hMini4 | 2,221 | 53.19 | 50 | No | No |

In `hMini3` two moves were refused and the pen lost ownership before
the stationary hold. In `hMini4` one-minute load rose from 1.62 to 11.16.
It skipped 519 samples and the report left 187 commands unexplained.
The take still supplied a loaded boundary for a separate replay test.
All 14 disengagement cases applied at the next boundary under 80 ticks
of debt. The 1 mm lift cleared on tick 2 and withdrawal on tick 6.
None of these runs qualified for the
[quiet-machine comparison](#intact-scalp-execution).

Sheet 2 missed the scalp budget. Failure 7 was already the default.
The carried pool still lacks
[qualification](32-steady-pools-and-dry-wounds-f7.md). Independent poses
and first-removal credit both [missed the display clocks](#display-latency)
and remain opt-in.

The hidden [layout check](../agent-index.md#build-and-test) verified both
the closed header and open details at 1050 × 720 and 1440 × 900.
The header, engine event, saved declaration and replay agreed on the
name, all 50 values and the profile-bound scene checksum. All four
recordings below replayed exactly. The intact direct start had the same physical
scene digest and byte-identical baseline as the earlier `05/direct6`
run with the same blade law. The original-blade override instead matched
the baseline of `04/default`. **Tools & settings** reported Edge balance
1 at both window sizes. The freehand cut with no override passed all
five [scalpel checks](../../tests/test_hands_scalpel.py). Its p95 travel
error was 0.45 mm, with zero removal in air. The driver reacquired
the pen ten times. This trial verifies the solver selection and cut
but does not establish continuous tracking.

| Evidence under `06/` | Launch and explicit overrides | Replayed ticks | Final digest prefix |
| --- | --- | ---: | --- |
| `headers1` | Research on P1 with grip 3, separation 4 and support 5 | 205 | `f4a3fc8726b7` |
| `headers2` | Earlier Rehearse on H1 with explicit balance 2 | 586 | `2dc37df85329` |
| `originalBlade` | Hands with explicit balance 1 | 615 | `66e976018e99` |
| `default-blade-pass` | Hands without overrides | 1,048 | `d6398598f620` |

A synthetic Rehearse recording reached its recorded bytes in separate
processes with a clean environment and with contradictory or invalid
settings. A separate test exposed a final-boundary cancellation missing
from the take scorer when run without its ledger. Both readers now
apply the cancellation at that boundary, without an extra tick.
Changing a recorded profile while keeping the old scene fails the
digest check before scoring.

For both P1 and H1, a separate source check rebuilt the instruments,
material and starting world three times. A standalone scene, an implicit
Research launch and a named Research launch produced identical physical
checksums, baseline bytes and eight successive tick digests
(`06/source-parity.json`). The baseline SHA-256 prefixes were
`17e9c2574f41` on P1 and `6291e3e563b5` on H1. An ordinary Sandbox
socket also kept the same per-take steering on both launches. A named
Research launch previously capped an explicitly fast take even without
Hands. The [launch tests](../../desktop/electron/simulation-profile.test.cjs)
exercise both spellings and the environment selector.

The two complete passes in `06/default` and `06/research` each matched
all 63 saved action IDs, the 14 original digests and every paired tick
across 167,697 ticks, plus the three short replays. All nine additional
episodes (34,948 ticks) returned the same results as [before the
change](#rechecking-the-original-scenes), including both known fluid
differences. `06/checks.json` binds the receipts to the two hidden
launches. No native expectation was changed.

The combined run recorded 2,027 passes, 11 skips, 31 expected failures
and one failure in a [workspace test](../../tests/test_workspace_diagnostic_bridge.py).
It reused the auxiliary image after a fresh NIfTI import. The test now
checks refusal of that stale selection and selects the image again before
checking eviction. The production bridge was unchanged. All 209 bridge
tests then passed. All 127 additional scoring, tick, opening and film
checks and all six opt-in timings passed. The expected failures comprise
the same 21 [physics cases](#rechecking-the-original-scenes) and ten
existing tool matrix cases. Three held-out references and two incompatible
starting revisions were skipped. The tracker passed 233 tests with the
absent Phase 1 clip skipped.

The desktop passed 613 Electron, 1,455 renderer and 1,070 viewer checks.
Of the five optional recording checks, all four Hands archives passed
when supplied. The additional [drill check](../../desktop/tests/burr-contact-session.test.mjs)
failed on one of 20 looks on the earlier K3 take and all three looks at
two points of the prepared rim in `06/angle`. The new unassisted take
replayed 7,321 ticks to identical final bytes. During 541 ticks of
inactive tip contact with estimated bone the engine returned no angle.
On both stable contacts all 49 rays first encountered samples assigned
to moved bodies at their **original** locations (`06/angle/audit.json`).
At ticks 6,030 and 6,975, 48 rays met the old skin location and one the
old subcutaneous layer. Neither cylinder contained a posed flap sample.
Rechecking only the retained stationary tissue gave 49 bone hits and fit
residuals of 0.46 and 0.57 mm (`06/angle/check-ownership.json`). The
held readings were 0.24 and 0.12 N. The page displayed both loads.
The earlier K3 rejection was different, a 0.66 mm residual above the
0.6 mm limit. Neither a missing angle nor a simulated force establishes
clearance. The [retained surface check](36-surface-agreement.md#unpowered-drill)
later corrected the moved-body reading and reproduced three visible
angles without changing that limit.

## Display latency

The timing tables and the first occupancy trace below predate the
[restored working surfaces](36-surface-agreement.md#working-surface-comparison).
The literal cell display used for those comparisons exposed the sample
grid on flaps and cut edges. It is now restricted to hidden diagnostics.
Repeat the uninstrumented baseline and trace on the restored surfaces
before attributing any timing change to a depth or scheduling change.

Run the two [fixed workloads](#reproduce-the-two-workloads) in alternating
off/on and on/off order. Use the default Hands profile for H1. Keep P1's
declared package, placements, five holds and recording settings intact.
The first pair changes `RESECTIONLAB_SANDBOX_POSE_LANE` from 0 to 1.
The second tests `RESECTIONLAB_NATIVE_REMOVAL_CREDIT` on the independent
lane. Each pair uses one build. The report's `display` section checks
[pose and wall agreement](../episode-stream-contract.md#checking-the-drawn-pair)
and decomposes the wait for a field and the fence. Look under
`delivery` for the two full clocks, including the separate exchange
and placement row. Means in the stage tables refer to responses of at
least 100 ms. The p95 columns retain all linked events.

P1 also reports `operation`. Both setup steps must succeed and all five
holds and releases must finish to count as a complete run. A measured
input can still be useful evidence in a failed attempt. The report
retains its clocks and the step's reason separately.

### The graphics card's clock

macOS moves the card between a highest and a lowest clock state during a
run (first seen under [Drawing only what can be seen or has
changed](#drawing-only-what-can-be-seen-or-has-changed)). These are the
stored runs of briefs 14 to 18, split with `scripts/realtime_clock.py` by
the state at the frame that answered. Cells are n: p50 / p95 in ms. Each
row joins several runs, and some of those differ in options, so the rows
describe the clock state. They do not compare builds.

| Stored runs, 1050 × 720 | Slow frames | Ordinary, fast | Ordinary, slow | Physical, fast | Physical, slow |
| --- | ---: | ---: | ---: | ---: | ---: |
| P1, pixel ratio 2, 3 runs | 30% | 363: 48 / 88 | 241: 78 / 128 | 243: 67 / 111 | 153: 101 / 145 |
| P1, pixel ratio 1, 19 runs | 10% | 2,432: 44 / 90 | 413: 77 / 119 | 1,233: 63 / 104 | 338: 90 / 131 |
| H1, pixel ratio 1, 3 runs | 32% | 1,102: 50 / 89 | 464: 53 / 81 | 773: 54 / 97 | 262: 61 / 89 |

| The same runs, all frames | P1, ordinary | P1, physical | H1, ordinary | H1, physical |
| --- | ---: | ---: | ---: | ---: |
| The tick rebuilt the fine region | 1,153: 61 / 106 | 1,356: 68 / 112 | 582: 59 / 94 | 624: 57 / 92 |
| It kept it | 1,730: 40 / 83 | 252: 79 / 128 | 1,017: 44 / 80 | 433: 56 / 95 |
| The tick removed material | 1,233: 66 / 108 | 1,606: 70 / 114 | 847: 58 / 92 | 1,047: 57 / 92 |
| It removed none | 1,650: 39 / 62 | 2 | 752: 41 / 73 | 10 |
| Tracker running, 4 runs | 584: 48 / 104 | 332: 76 / 121 | – | – |
| No tracker, 15 runs | 2,299: 46 / 98 | 1,276: 69 / 111 | 1,599: 51 / 87 | 1,057: 57 / 92 |

**While the clock is fast, P1's ordinary clock meets 100 ms and its
physical clock just misses it.** Of the 19 runs at ratio 1, the ordinary
p95 is within 100 ms in 17 when only fast frames count and in 11 when all
do. The physical p95 is within it in 11 and in 6. Five of the 19 were not
on a quiet machine. H1 shows no clear cost of the slow state.

The states are read from each run's own GPU time per frame. On two replayed
runs they matched the card's own counters on 99% of 15,800 frames. Slow spells coincide
with powered holds, which also do more work, so the difference between the
columns is not all caused by the clock. All of these runs were in a hidden
window. Whether a visible one is slowed too has not been measured.
[One command](#in-a-visible-window) does that.

#### When macOS slows the card

**The card drops to its lowest clock after 23–25 s without a pause, and a
pause of 200 ms brings it back.** The same still view was drawn at a fixed
rate for 60 s after 12 s of rest, with no engine unless stated.

| Draws per second | Share of time the card works, fast / slow | Drops after |
| --- | ---: | ---: |
| 20 | 20 / 31% | 24 s |
| 40 (twice) | 36 / 62% | 24 s |
| 55 (asked for 60) | 55 / 82% | 24 s |
| 55 (asked for 120) | 51 / 78% | 24 s |
| The same five with the engine and six workers running | much the same | 24 s, all five |
| The same five as a regular app, still hidden | much the same | 24 s, all five |

None of the three explanations in brief 27 holds. It is not light load: the
rate does not matter. It is not power shared with the solver: the engine
does not matter. The activation policy does not matter either.

A program of 40 lines with no window and no Electron, which sends the card
about 8 ms of arithmetic 20 or 40 times a second, is slowed at the same
second. So this is macOS and not the app. In that program:

- A pause of 100, 120 or 140 ms does not help. One of 160 or 180 ms worked
  once in two tries. One of 200, 400, 800 or 1,600 ms every 12 s kept the
  card fast for the whole 48 s.
- A 400 ms pause also works while a second program draws a little 60 times a
  second.
- A second program that starts in the slow state is slow from its first
  piece, so the limit belongs to the card, not to one program.
- Telling macOS that the work is urgent, or that a user is active, does not
  help.

The app follows the same rule. In 49 stored P1 runs there were 169 slow
spells of 2 s or more. 91% began 22.8–24.3 s after a pause in drawing of at
least 200 ms, and 91% ended with one. A live P1 run pauses for about 0.4 s
after each stroke, every 18 s or so, and is therefore slow for only about a
quarter of its time. The same operation replayed without those pauses is
slow for three quarters.

So drawing at the display's rate will not hold the clock. What would is a
pause of 0.2–0.4 s in every 20, which in a long stroke would be seen. Whether
macOS applies the limit to a window that is really shown is not known.

### Page occupancy

Use a separate hidden P1 run to measure scheduling. Reuse the paths
[above](#reproduce-the-two-workloads). Keep the trace on private storage.
The diagnostic adds work. Use uninstrumented runs for the gate.

```sh
.venv/bin/python scripts/realtime_workloads.py P1 "$P1" "$RUN/trace" \
  --places "$EVIDENCE/01/places.json" --size 1050x720 --trace-page
.venv/bin/python -m scripts.realtime_occupancy "$RUN/trace" > "$RUN/trace/occupancy.json"
.venv/bin/python -m pytest tests/test_realtime_occupancy.py -q
```

The [hidden verifier](../../desktop/electron/page-occupancy.cjs) records
Chromium scheduler tasks on the renderer main thread between two page
clock marks. The [analyzer](../../scripts/realtime_occupancy.py) joins
the main process post to handler entry by episode, message kind and
revision. It uses the existing clock alignment and reports ambiguous
task boundaries separately. The `messages` and `frames` rows contain
start and end times on the page clock in ms. The intervals are disjoint.
A nested draw counts once. Time waiting for a worker counts as idle
unless the page ran another task.

Use `meanTickMs` for consecutive 25 ms intervals inside the active
windows. For each response class, `fromTickStartMs` covers 25 ms from
the input's engine tick. `meanBusyMs` covers 25 ms from posting the
message that supplied the drawn pose or field. The latter intervals
may overlap. `fence.atFour` describes the task running 4 ms after flush.
Unmatched messages and unjoined responses remain separate.

The current [private receipts](../local-storage-ledger.md) are under
`qc/realtime-round-2-20261231/10/`. The first two compact runs were
on the same build before adding scheduler instrumentation. Both
completed all five cycles. A star marks other machine load. Neither
reached 100 linked physical responses. All 26,335 completed frames
paired the pose with its geometry. No input was lost or unexplained.

| Run | Motion n / p95 | Physical n / p95 | Ordinary motion n / p95 | Exchange or placement n / p95 | Tick p95 | Hz | Min fps | Peak debt |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| baseA* | 159 / 297.1 | 94 / 223.8 | 152 / 166.7 | 7 / 2110.5 | 14.40 | 39.5–40.4 | 28.3 | 3 |
| baseB* | 153 / 211.0 | 87 / 136.9 | 146 / 130.4 | 7 / 1571.3 | 13.67 | 39.3–40.7 | 33.5 | 5 |

**The page saturated during ordinary moves and physical changes.**
Across the whole operation, including periods with little activity,
`traceA` was 73.3% busy. The mean 25 ms interval included 4.66 ms of
depth queries, 4.22 drawing, 3.17 installing, 1.67 preparing, 1.01
handling or applying messages and 3.60 in fence and other tasks.
The run was under load. The renderer trace and page marks differed
by 0.058 ms between anchors. All 11,906 posts joined to handlers and
all 227 linked responses joined to their publications and frames.

The table uses means in ms. Slow means at least 100 ms. Task counts
at posting are draw, depth query, fence check, other work and idle,
in that order. Uncertain counts are included in those estimates and
mark posts whose main-to-page clock uncertainty crossed a task boundary.
The 4 ms checks use one page clock. No preparation or install was
executing at the estimated posts of these responses.

| Response | Events | Busy from tick / post, ms | Busy after post | Post to handler | Busy during relay | At post D / Q / F / O / I | Uncertain | First check | Depth before check | Depth at 4 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Ordinary fast | 91 | 22.6 / 23.4 | 93.6% | 7.25 | 7.16 | 40 / 9 / 2 / 29 / 11 | 36 | 8.36 | 6.15 | 84 |
| Ordinary slow | 54 | 23.6 / 24.0 | 96.0% | 7.81 | 7.67 | 16 / 15 / 1 / 6 / 16 | 21 | 10.02 | 7.33 | 54 |
| Physical fast | 21 | 24.2 / 24.7 | 98.7% | 8.83 | 8.76 | 10 / 7 / 0 / 3 / 1 | 6 | 8.87 | 7.29 | 21 |
| Physical slow | 54 | 24.2 / 24.5 | 98.1% | 9.04 | 8.92 | 20 / 18 / 0 / 5 / 11 | 12 | 10.35 | 7.79 | 54 |
| Exchange or placement slow | 7 | 19.1 / 17.0 | 68.1% | 1.17 | 1.08 | 1 / 1 / 0 / 2 / 3 | 7 | 4.76 | 2.37 | 0 |

The page spent 8.92 ms of the 9.04 ms slow physical relay inside
tasks. All 108 slow ordinary and physical frames were still computing
depth four ms after flush. Of the 54 slow physical draws, 47 followed
the previous fence. Mean publication delay was 21.2 ms, including
17.1 ms waiting for credit. A busy page explains most of the relay
and late polling in this trace. Faster responses also showed high
occupancy, so busy time alone does not predict a miss.

The [source tree](../../desktop/src/viewer/sourcePickingBvh.ts)
requires a current matching geometry and attributes. Across a sample of one probe
in 32, the most expensive object was the moving pial exterior
(729 ms across 657 visits). It uses the [deformation
atlas](../../desktop/src/viewer/nativeDisplacement.ts) to pose and
test runs of 96 triangles on demand. The fixed skin and skull used
bounds over triangle runs too. These paths search the list of bounds
before testing triangles. They do not use a current source BVH.

With tracing off and the same surfaces, fixed replay applied the
same 615 units through revision 1,352 with identical hand and camera
records. Three images matched pixel for pixel. Each of the other two
differed at four bottom corner pixels only (maximum channel difference 4).
See `10/stream/compare-before-untraced2.json` and the matching border
coordinates. A first comparison (`untraced`) caught a different lighting
radius on the reference sheet, corrected before this test.

The [restored surfaces](36-surface-agreement.md#working-surface-comparison)
also replayed all 615 units through revision 1,352 without timeouts.
The end hand slots and saved camera and tool settings matched. All
five images changed as expected when the literal faces were replaced.
See `10/stream/compare-before-surface.json`. The occluded view also
exposed a stepped underside on a bone flap that moved without rotating.
After correcting that case, the repeat matched the 615 units, poses and
view settings again. The end frame stayed pixel-identical. The four
other views changed, most visibly where the flap crosses the camera.
Use `10/stream/liftFinal` for subsequent comparisons. See
`10/stream/compare-surface-liftFinal.json`. These fixed replays
measured 29.2 and 29.6 frames/s. Neither establishes live P1 latency.

### Work on the restored surfaces

Two quiet runs on the restored surfaces, `10r/baseC` and `10r/baseD`,
did not complete the operation. One of five holds failed to form in
each. Motion p95 was 827 and 1,095 ms. The page was blocked for
1.3–1.7 s about six times per run, each time one dural cell was lost.
The [membrane fit](../../desktop/src/viewer/retainedLeaf.ts) repeated
its blurs, 42 relaxation and 36 fitting passes over every piece of the
sheet and over the lifted leaf, which had not changed.

The fit now keeps each connected piece and the leaf. When a large piece
loses a cell, it is fitted again within 16 samples of the loss, on the
same lattice. Only the inner 8 replace the last surface. On the recorded
losses this leaves the same triangles as a full fit, with vertices within
0.0003 samples. Each edge is also visited once per pass instead of from
both sides. That moved vertices of the first full fit by at most 0.002
samples. `native-dura-whole` fits every piece on each change.

A depth ray tested all 96 triangles of every run whose box it met. It
now leaves out triangles that the ordinary test would reject, with room
for rounding, and does not pose a run that begins behind the nearest
accepted surface. The ordinary raycast still gives every answer.
`native-ray-runs` selects the original search.

| Fixed stream, 615 units | `liftFinal` | Dura only (`dura2`) | Both (`ray1`) |
| --- | ---: | ---: | ---: |
| Frames/s | 29.6 | 38.7 | 43.8 |
| Long tasks, ms per s | 395 | 33 | 47 |
| Unit to drawn pose p50 / p95 / max, ms | 36 / 53 / 1785 | 25 / 52 / 234 | 22 / 43 / 306 |
| Units that waited for credit | 541 | 218 | 95 |
| Depth per frame, ms | 5.7 | 4.9 | 2.8 |

Units, end poses and views matched. In the five images at most 20 pixels
changed by more than 32 of 255 levels, all isolated pixels on outlines.
I compared the images and the enlarged differences. The `retained-head`
stage names the layer and the reason of each fit.

Where a sample is equally near two cells, the lower key now names it.
Before, it depended on the order of the cells. About 4,000 of 118,780
vertices and 8,062 of 237,836 triangles therefore name the other cell.

Two quiet P1 runs on both changes, `10r/fixA` and `10r/fixB`, finished
all five holds. The repeated stalls of 1.3–1.7 s are gone. The gate
is not met.

| Run | Motion n / p95 | Ordinary motion n / p95 | Physical n / p95 | Tick p95 | Hz | Min fps | Unexplained |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| fixA | 154 / 310.7 | 147 / 104.1 | 79 / 110.1 | 11.34 | 39.8–40.2 | 38.1 | 7 |
| fixB | 151 / 1051.7 | 143 / 120.2 | 86 / 116.5 | 10.96 | 39.8–40.2 | 37.2 | 9 |

A page trace of the same build, `10r/trace1`, was 69% busy overall and
100% busy in the 25 ms after the post of each slow response. The mean
25 ms interval held 4.2 ms of drawing, 3.5 depth, 3.0 install, 1.8
preparation and 3.6 other work. Seven membrane fits took 61–302 ms.
Only three of 21 slow responses followed one.

On 14 slow frames the last failed fence check and the successful one
were 12.6 ms apart. The next unit's preparation and install took 9.8 ms
of that. The checks between those steps had required the optional
`native-first-surface`, so none of 40,063 checks ran there. They now run
on every native frame. `native-fence-timer` selects the timer alone.
In three alternating replays of each path on one build, 20% of frames
were first seen complete inside an install. Submit to observation p95
was 16.4, 16.6 and 17.1 ms instead of 18.1, 18.3 and 18.4. The five
images agree except four border pixels, by at most 3 levels.

The hidden meter asks whether the hand cards are visible on every frame.
That took 1.0 s of a 20 s replay. It makes measured responses slightly
worse, not better. Searching runs in groups of 16 saved only 5% of the
depth time and was not kept.

A depth reading uses one ray along the shaft and one along the view. The
surface that answered each last is now tested first, which shortens the
ray before the others. In three alternating replays on one build a
reading cost 2.5, 2.4 and 2.4 ms. With `native-ray-runs`, which turns
off this order and the triangle reject, it cost 4.9, 5.0 and 5.1 ms.
The five images are pixel-identical to the build before this order.

An engine unit can go to the mounted viewport without a React render
while the hand state shown outside it is unchanged. On the fixed stream
35% of units failed [that check](../../desktop/src/surgical-display-admission.ts),
nearly all because a force or an outcome class had changed. The cards
take the force from the drawn pose. The outcome is worded from the view
only while suction grips. Both are now left out of the check, except the
outcome under active suction. `native-hand-readings` keeps the old check.

| Three alternating replays, mean | Old check | New check |
| --- | ---: | ---: |
| Unit to drawn pose p50 / p95, ms | 20.9 / 39.5 | 18.5 / 37.5 |
| Unit install, ms | 8.2 | 7.2 |
| Distinct poses drawn, of 615 | 588–589 | 584–587 |
| Repeated frames | 226–233 | 100–118 |
| Frames/s | 45.5 | 38.6 |

The five images are pixel-identical. The lower frame rate comes from
fewer repeated draws of a pose already shown. About three more poses per
run shared a frame with the next one.

In live strokes the unit grows to about 1 MB, and every moved cell
changes each time. Seconds 52–61 of the same recording have that load.
The [clamp sweep](../../desktop/src/viewer/nativeCorticalMotion.ts) that
keeps thin wall triangles from turning over now reads its points and
edges from columns, in the same order and with the same arithmetic.
`native-guard-objects` selects the former objects. A clamped point
remembers [the texels it writes](../../desktop/src/viewer/nativeDisplacement.ts)
until a wall tile is bound or released. `native-correction-search`
selects the former search.

| Three alternating replays of 52–61 s, mean | Before | After |
| --- | ---: | ---: |
| Pose preparation, ms | 3.64 | 2.72 |
| Displacement texture, ms | 2.13 | 1.67 |
| Unit install, ms | 11.44 | 10.02 |
| Unit to drawn pose p50 / p95, ms | 26.9 / 46.1 | 24.1 / 39.9 |

At most four corner pixels differed per image, by up to 4 levels, as
between unchanged runs. A bench with freshly allocated points showed
no gain. It does not reproduce the scattered memory of an edited wall.

Two cheaper depth searches were measured and dropped. Filling only the
offset boxes of the blocks a ray crosses took 4.41 ms per reading
against 4.21. Also skipping the sort after a former winner answered
took 4.95 against 4.15.

### Before the engine finishes

Brief 13 asked what fills the 30–40 ms between an input and the end of its
tick, and for exact savings only. On the slow responses of the quiet P1
runs at 1050 × 720 the parts were:

| Part, mean ms on slow responses | Physical | Ordinary | Cause |
| --- | ---: | ---: | --- |
| Input to command | 1–10 | 15–22¹ | The page is inside one task |
| Command to mailbox | 1 | 1–2 | No timer holds a command |
| Mailbox to tick | 8–20 | 8–20 | Mostly the tick already running ([split](#when-a-tick-starts)) |
| Tick | 12–16 | 10–15 | Soft solve after a rebuild |
| Tick to the tick shown | 0–20 | 0–16 | See below |

¹ Runs without a retractor stall. Withdraw and other buttons are stamped
at the press and act on release, which adds the press itself.

**An input now runs before the draw.** An install, its draw and the depth
reading were one task, and a key pressed early in it waited for all three.
When an input is waiting as the install ends, the draw follows it as a
`user-blocking` task. `native-draw-before-input` selects the old order.
In three alternating pairs over 40 s of the fixed stream with random key
presses, 1,022 and 1,090 waits had a p95 of 18.2 and 8.9 ms and a mean of
6.0 and 4.0 ms. Every pair improved. Completed frames were 29.6–30.7/s
before and 31.3–32.0/s after. The five images of each pair agree except at
most four pixels, by at most 4 levels. The p95 of the live response did
not resolve the gain.

**Later ticks are not a reporting delay.** In 22 cases of four runs the
effect shown came from a later tick than the one that took the input. In
11 the cutter reached tissue on the later tick. In seven the first moved
pose was never drawn because the page still held an earlier unit. In four
the tool had reversed to exactly the position last drawn, so the picture
had not changed. The meter is right in each.

**The soft solve has no exact saving left that the live runs can show.**
Ticks that took the input of a slow physical response, against all ticks:

| Mean per tick | All, n 47,563 | Slow physical, n 46 |
| --- | ---: | ---: |
| Tick ms | 4.23 | 13.60 |
| Soft ms | 3.09 | 10.75 |
| Mesh rebuilt | 11% | 89% |
| Elements | 1,026 | 1,987 |
| Active contacts | 18 | 61 |
| Contact rounds | 1.2 | 3.0 |
| Iterations | 17 | 32 |

About 53% of the busy samples are the block products of those iterations,
which are already vectorized, divided among the workers and fused with
their consumers. Setup of the operator is about a tenth. On 192 slow
rebuild ticks of one take the live tick took 14.7 ms and its replay 10.8
with the same iterations. Two changes to scheduling alone were tried
against that difference and removed:

- Interactive thread priority for the stepping thread and workers. Soft
  time per iteration and element was 196 and 193 ns with it, 186 and 193
  without.
- No sleep between ticks. Alone on the machine, 480 ticks took 6.9 ms on
  average run back to back, 9.3 paced with a sleep and 7.0 paced without
  one. In the app the median rebuild tick was 10.4 ms in both runs with
  it and 10.7 in both without, and neither response clock separated.

**The gate still fails.** The physical p95 was 103–125 ms and the ordinary
p95 100–129 ms in the eight runs, with 82–91 linked physical responses
each. No 60 Hz clock was built because it is a different physical
declaration, not an exact replay. In three 40 Hz runs 0.4–0.5% of ticks
took longer than its 16.7 ms period, up to 4.2% within ten seconds.
Evidence is under `10r/b13*`, `10r/busy*` and `10r/stream/kw-*`.

### When a tick starts

Brief 17 asked for an input to start its tick at once. Since December a fresh
input has done that on an idle engine, up to one period early, and the next
ticks return to the schedule. `native-tick-on-schedule` is the fixed grid. The
take now declares the rule as `inputAdmission.tickStart`, and a live ten-cut
take with early ticks replays to its recorded final digest.

One run of each on a quiet machine at 1050 × 720:

| Mean wait for the tick, ms | H1 grid | H1 early | P1 grid | P1 early |
| --- | ---: | ---: | ---: | ---: |
| All inputs but placement | 12.8 | 2.7 | 10.2 | 5.6 |
| of it, the running tick | 2.2 | 2.6 | 1.2 | 1.5 |
| of it, the clock | 10.6 | 0.0 | 9.0 | 4.1 |
| Ordinary responses over 100 ms | 15.1 (5) | 6.2 (13) | 16.8 (39) | 7.7 (15) |
| Ordinary / physical p50 | 57 / 62 | 46 / 54 | 59 / 82 | 54 / 76 |
| Ordinary / physical p95 | 88 / 92 | 85 / 91 | 146 / 136 | 105 / 111 |
| Drawn interval in motion, SD | 4.3 | 4.5 | 8.3 | 6.5 |

Every ten-second window held 39.8–40.2 Hz and no command was lost. H1 had 17
and 20 unexplained moves. P1's p95 varies by about 30 ms between runs of one
build, so one pair does not establish its change.

**The gate of 5 ms on slow responses still fails, and no pacing can meet it.**
In seven early-start P1 runs those responses waited 7.7–12.9 ms. The tick
already running took 5.0–9.1 of it and the clock 2.4–4.7. The remedy is a
shorter tick.

**A clock that follows the pen was not built.** What still waits for the clock
is a held move on P1. The page sends one per tick, about 15 ms after the last
tick ends, at its next screen refresh. All 477 such steps of two runs advanced
exactly one tick. A moved clock would move those inputs with it. With 40 ticks
against 60 refreshes the best phase still leaves a wait of 0 and 8 ms in turn.
H1's pen sends about 25 inputs per second, and its clock wait is already 0.

Before this brief an input's arrival was stamped on the system clock and its
tick on a steady one. They drifted apart by 3.4 ms in six minutes, so waits
in earlier tables are up to that much too short. Both now use the steady clock.
Evidence is under `17/`.

### Solve workers and the page

The soft solve uses six of the machine's performance cores while the page,
the GPU process and a tracker want them too. Three to six workers were
compared on the same build at 1050 × 720, in alternating order. One P1 take
of 11,648 ticks replays to the same digest with each count.

| p95, ms | 6 workers | 4 workers |
| --- | ---: | ---: |
| P1 tick | 10.4–11.9 | 10.3–10.9 |
| P1 ordinary response | 76–105 | 85–105 |
| P1 physical response | 83–172 | 97–112 |
| P1 with tracker load, tick | 14.6, 15.6 | 13.5, 14.9 |
| P1 with tracker load, ordinary | 100, 108 | 92, 105 |
| P1 with tracker load, physical | 121, 124 | 108, 123 |
| H1 tick | 17.9, 19.0 | 15.0, 16.6 |
| H1 tool / physical response | 135, 136 / 155, 170 | 131, 133 / 149, 162 |
| H1 with tracker load, tick | 21.3, 23.7 | 21.7, 25.3 |
| H1 with tracker load, tool / physical | 147, 154 / 177, 179 | 147, 161 / 174, 182 |

**The default stays at six.** Four is a little faster in most rows, but its
P1 clocks overlap those of six without a tracker, and one of its two H1
runs with a tracker was worse. Three and five were not better than either:
P1 physical 94–122 and 113–135 ms, H1 tick up to 23.3 and 19.1 ms. Two P1
runs had unexplained retractor moves, one with three workers and one with
four. The second failed a hold and is left out. Every H1 run had unexplained
commands, at every count.

**The page was never short of a performance core.** In ten runs sampled
about 30 times a second, its main thread and the GPU process ran 99–100% of
their time on performance cores. The engine gives way instead. With the
tracker running on P1, its solve threads spent 49–67% of their time there with
six workers and 64–86% with four. On rebuild ticks a P1 tick took 10.7 ms
live against 7.2 in replay with six, and 9.7 against 7.8 with four.

The tracker load is synthetic: the real hand model on drawn frames with two
hands and two pens, 43 of 60 frames a second, 2.3 cores. No camera frames
have been recorded yet. `runner-three-workers`, `runner-four-workers` and
`runner-five-workers` select the other counts, and each take records its own
as `solveWorkers`. Evidence is under `18/`.

#### What the hand model's result is for

Read from the code, for brief 32. "Stale" is how old a hand result may be
before the named decision changes or the owner would see it.

| Used for | Where | How stale it may be |
| --- | --- | --- |
| Which wrist takes a pen | `held_pens`, `Adapter._take` | No limit in the code. Every ms is added to the wait before a lifted pen answers |
| Keeping one pen on its wrist | `PenTie` | 250 ms since the last confident wrist. Markers alone never change the wrist |
| Letting go when another wrist has the pen | `PenTie.resolve` | Every ms is time in which the tool still follows the wrong hand |
| Jaws by pinch | `Pinch` | Resets after a gap of 100 ms. Closing takes 80 ms and opening 150 |
| Picking a tool with a bare hand, and moving it | `hands-grip.ts` | 100 ms, then the grip is dropped. Closing takes 80 ms |
| The drawn hand | `handOverlay.ts` | Hidden after 120 ms, fades over 230. Its rate is visible |
| Live pens: two pens, a powered tool, or any tool with jaws | `Adapter.can_continue` | 0. Each sample waits for the hand result of its own frame |

**The pen avoids the hand model less than brief 32 assumes.** A pose leaves
before the hand result only for a single, neutral pen with no jaws in play.
With two pens, or while a tool is powered, each pose waits for it. The
next frame waits in every case, because `process_live` returns only when the
hand model has. So a slower hand model also lowers the pen's rate. Moving the
model to the efficiency cores as it stands would slow the pen. The pen has to
be separated from it first.

#### The hand model at a lower priority

Brief 32 part 2 stopped here, and nothing was built. Two P1 replays per arm at
1050 × 720, hidden window, in the order none, normal, utility, utility, normal,
none. The load is synthetic: the pen solve and the real hand model as two
processes on drawn frames. All six replays did the same engine work, and 74–75%
of their frames were slow, so the card's clock was comparable.

| ms, both runs | No tracker | Hand model at normal priority | At utility priority |
| --- | ---: | ---: | ---: |
| Tick p95 | 13.5, 13.3 | 18.7, 18.5 | 18.3, 18.1 |
| Ordinary response p95 | 73, 70 | 82, 85 | 80, 79 |
| Physical response p95 | 99, 96 | 110, 109 | 106, 112 |
| Hand model, frames/s | – | 42.1, 42.3 | 38.3, 36.8 |
| Hand model, inference p50 / p95 | – | 23.4 / 25.4 | 25.6 / 30.4, 38.7 |
| Hand model's time on performance cores | – | 96–97% | 81–87% |
| Engine's time on performance cores | 88–89% | 52% | 57% |

**Utility priority does not move the hand model to the efficiency cores.** It
still ran there only 13–19% of the time. Between the two tracker arms no
statistic of either clock is resolved: the ordinary mean changes by −0.6 ms
(−1.5 to +0.2) and the physical mean by −2.2 (−5.9 to +0.1). Against no
tracker, utility still costs +3.6 ms (+2.4 to +5.4) and +8.2 (+5.8 to +10.6) on
those means, and the tick p95 is 36% higher. The gate allows 5%. With two runs
per arm these intervals leave out how much whole runs differ.

`background` priority does keep to the efficiency cores. Alone on an idle
machine the hand model then reaches 10.6–10.9 frames a second at 96 ms. That
is too slow: a pinch resets and a bare-hand grip drops after 100 ms, and the
drawn hand is hidden after 120.

The pen solve is the larger load, at 1.7 cores and 60 frames a second. Only
the hand model's priority was changed. Delay from a real pen to the engine was
not measured, and neither was a real camera. Evidence is under `32/`.

### Headroom inside a slow tick

Brief 26 asks what is left in the slowest ticks without changing the model,
and what a declared change could bring. Each replay below reproduced its
digest. The slow set is the slowest 3% of ticks of a recording.

**A compiler build tuned from a recording was tried and not kept.** The
profile came from P1, H1 and one ten-cut take. Three rounds alternated the
four builds, and the ten-cut times come from a take the profile never saw.

| Build, ms | P1 mean / p95 / slow-set p95 | H1 | Ten cuts |
| --- | ---: | ---: | ---: |
| Today | 3.72 / 9.15 / 15.3 | 3.89 / 10.3 / 16.9 | 5.33 / 18.6 / 27.0 |
| Profile | 3.60 / 8.88 / 15.3 | 3.81 / 10.1 / 16.5 | 5.26 / 18.4 / 30.1 |
| Link time | 3.71 / 9.14 / 15.8 | 3.85 / 10.3 / 16.3 | 5.31 / 18.5 / 27.3 |
| Both | 3.57 / 8.82 / 15.0 | 3.74 / 10.1 / 16.5 | 5.18 / 18.2 / 26.4 |

Results stay bit-identical. Both together save 4% of the mean and 2% of the
slow set, which repeats of one build also differ by (up to 2 ms on H1).
The gain is in contact, cutting and publishing. The solver's block products
are already vectorised. The Windows build was not tried.

**The scalp's contact time is no longer what makes a tick slow.** Direct blade
balance 2 removed most of it after brief 11 measured it.

| Mean ms on the slow set | Tick | Contact | Of it, rows / stiff samples / soft search |
| --- | ---: | ---: | ---: |
| P1 | 14.4 | 1.41 | not split |
| H1 | 15.3 | 1.51 | .39 / .25 / .31 |
| Ten cuts | 20.8 | 1.59 | not split |

Contact is at most a tenth of a slow tick and the soft solve about 80%. The
candidates and the rows are already kept from tick to tick where they repeat,
so nothing more was built.

**A looser solve could save a third to a half of the iterations.** Sampled
ticks were solved again from their exact starting state with other relative
residuals, and compared with a solve to 10⁻¹². Errors are the largest over all
nodes and sampled ticks.

| Residual | P1 rebuilds: iterations, µm, mN | H1 | Ten cuts |
| --- | ---: | ---: | ---: |
| 10⁻⁸, today | 100%, 0.002, 0.00001 | 100%, 0.0002, 0.00004 | 100%, 0.001, 0.0001 |
| 10⁻⁷ | 87%, 0.008, 0.00003 | 84%, 0.003, 0.001 | 86%, 0.008, 0.0006 |
| 10⁻⁶ | 67%, 0.05, 0.001 | 70%, 0.02, 0.004 | 73%, 0.10, 0.01 |
| 10⁻⁵ | 55%, 0.42, 0.008 | 59%, 0.17, 0.03 | 58%, 1.1, 0.12 |
| 10⁻⁴ | 38%, 12, 0.04 | 47%, 2.3, 2.1 | 44%, 9.0, 1.4 |
| 10⁻³ | 20%, 26, 0.42 | 36%, 78, 26 | 31%, 121, 34 |

At 10⁻⁵ no point is more than about a thousandth of a millimetre off, and one
tick in the H1 and the ten-cut samples accepts a different set of contacts.
The same residual means a larger error after more cuts, so a rule should bound
the error itself.

**A solve that stops on its own error misses the gate and was not kept.** The
solver's energy drop per iteration gives an estimate of what is left, and from
it a limit on how far a point and a contact force can still move. The rule
stops when both are under a stated limit. On sampled ticks with limits of
1 µm and 1 mN, no point was off by more than 0.62 µm and no force by more
than 0.0024 mN, and the same contacts were accepted. Whole recordings were
then replayed in three alternating rounds.

| Tick p95 on rebuilds, ms | Today | 1 µm, 1 mN | 1 µm, 10 mN | Cells that end up different |
| --- | ---: | ---: | ---: | ---: |
| P1 | 12.3 | 10.4 (−15%) | 10.3 (−16%) | none |
| H1 | 12.8 | 14.4 (+13%) | 12.5 (−3%) | 5,917 / 3,863 |
| Ten cuts | 21.0 | 15.9 (−24%) | 13.9 (−33%) | 6,110 / 8,287 |

The brief asks for 20% on P1 and on H1. With 10 mN the displacement
estimate was low once: a point was off by 1.8 µm. On H1 the cells that end up
different do not show an error of the rule. Solving *more* exactly than
today, to 10⁻⁹, 10⁻¹⁰ or 10⁻¹², also changes 3,573 to 4,713 of about 7,700
removed samples, and the rebuild p95 by 6 to 10%. A scalp cut amplifies any
difference, so a recorded H1 cannot tell a good solver change from a poor one,
and its timing differences under 10% mean little. The reference cases were not
run, since the rule had already missed.

**Most rebuilds are the cut itself.** Part 4 of the brief proposed fewer
rebuilds of the moving fine region.

| Share | P1 | H1 | Ten cuts |
| --- | ---: | ---: | ---: |
| Ticks that rebuild | 10.4% (brain) | 22.9% (scalp) | 30.2% (scalp) |
| Slow ticks where material was removed from the same elements | 54% | 82% | 53% |
| Slow ticks where the region moved, grew or shrank | about 10% | about 14% | about 12% |

Anticipating the tool and carrying the last solution over a rebuild, two of
the candidates, are already in the engine. The others could only act on the
last row, so none can reach 20%, and none was built.

**Leaving settled tissue out of the solve was measured and not built.** Each
further incision keeps its surroundings in the solve, so brief 30 asks how
many of those nodes stand still. Strand revision 1 was on. A node counts when
it moved no more than the limit on the current tick and on each of the last 4.

| Scalp, last incision | Nodes solved, first → last | Still, 0.1 µm a tick | 1 µm | 5 µm |
| --- | ---: | ---: | ---: | ---: |
| Ten cuts | 1,293 → 2,318 | 23% | 42% | 73% |
| Twenty cuts | 1,275 → 1,741 | 27% | 54% | 80% |

0.1 µm is `FLICKER_MM`, the engine's own limit for rest. The brief stops where
no rule frees a quarter of the nodes in the last incision, and ten cuts stay
under it. Asking for 10 or 40 ticks, or for distance from the tools, lowers
every figure. They are also upper bounds: a group sleeps and wakes as a whole.
More than 10 mm from any tool the tissue still creeps, by 0.4 µm a tick at the
median and 2 µm at the 90th percentile of the last of ten cuts. A limit of
1 µm would pass the count, but a node may then drift 40 µm a second unseen by
the solve. That limit is the owner's to change.

**A local first solve saves nothing after a removal.** On ticks that removed
tissue, 96% of the scalp's starting residual (squared, median) lies within
3 mm of the removed samples, in 6% of the nodes. In the brain it is 43%.
Solving that scalp patch exactly before the iteration left the count where it
was: 23.2 iterations a tick without it, 22.9 with a 2 mm patch and 23.3 with
3 mm, at 0.6 and 7.7 ms for the patch. The multigrid cycle already removes
local error; the iterations go into the smooth part.

**Fused arithmetic brings nothing.** A build for this Mac alone, with fused
multiply-add, takes 53 instead of 54 ns per node and iteration on ten cuts
and 43 to 45 instead of 44 on P1. The brief drops the idea below 15%. It would
also have broken replay between the Mac and Windows.

### Posing and fits off the main thread

Brief 15 moved two kinds of work off the page's main thread. The graphics
card poses the head's sheets and cut walls
([head displacement](../../desktop/src/viewer/docs/03-native-world-liquid-wounds-bodies-and-deforming.md)),
and a worker fits the dura. `native-head-page` and `native-dura-page`
select the old paths.

| Fixed stream | Old | New |
| --- | ---: | ---: |
| Ten cuts, sheet posing, ms per update | 14.4 | 0.57 |
| Ten cuts, all installation, s in 34 s | 12.9 | 4.2 |
| P1, longest part of a dura fit on the page, p95 ms | 131–140 | 3.2–3.4 |
| Long tasks, ms per second, ten cuts / P1 | 4.6–5.3 / 39–47 | 0 / 0 |

On P1 these were not the two largest stages. Installing a unit takes 3.9 s
of its stream, the field flush 2.3, and publishing the view and the depth
rays 1.9 each.

| Live ten cuts | Frames/s, pass 1 / 10 | Ratio | Min FPS | Tick p95 ms |
| --- | ---: | ---: | ---: | ---: |
| Old, 1050 × 720 | 56.5 / 35.4 | 0.63 | 31.7 | 19.7 |
| New, 1050 × 720 | 67.2 / 44.3 | 0.66 | 44.8 | 19.9 |
| New, 1440 × 900 | 66.3 / 39.3 | 0.59 | 39.7 | 18.9 |

All three pass the scorer. **The tenth pass misses the brief's 80% of the
first.** The rate drops in one step, in pass 5 or 3, and then stays level.

| P1 with `--recut`, quiet, 1050 × 720 | Ordinary p95 (n) | Physical p95 (n) | Min FPS | Tick p95 ms |
| --- | ---: | ---: | ---: | ---: |
| Old, recutA | 103 (217) | 110 (127) | 38.2 | 11.2 |
| New, recutB | 107 (210) | 113 (124) | 39.5 | 11.6 |
| Old, recutC | 132 (213) | 136 (143) | 38.0 | 13.2 |
| New, recutD | 125 (212) | 116 (128) | 37.1 | 11.9 |

**Both P1 clocks still miss 100 ms, and the two paths do not differ.** Every
run held 39.7–40.2 Hz, lost no command and drew no tool on older geometry.
Old run recutA had 16 unexplained retractor moves, the other three none. At
1440 × 900 (recutW) the clocks were 141 and 133 ms. One of its five holds
formed no load, so that run is incomplete, with seven unexplained moves. H1
gave 87 and 97 ms on a machine that was not quiet, with 23 unexplained
moves. Earlier H1 runs had 16–78.

**macOS slows the graphics card under steady load.** It falls to its lowest
clock state within about 1.5 s, on mains power and without a thermal
warning. The same frame then takes up to 25 ms in place of 8. Both paths do
this, so a frame's GPU time can only be compared at the same clock state.
[When it does this](#when-macos-slows-the-card) was found later.

Pictures were compared on both streams at both sizes. P1 differs by no more
than repeats of the old path. The ten-cut views differ in at most 209
pixels, mostly by 1–3 levels. A first version cast two moving cut walls'
shadows from their rest position. Only pictures taken during a cut showed
it, because the tissue is back at rest at the end of a take. Comparisons of
posed tissue must stop the stream mid-cut. Evidence is under `15/` and `11/`.

### Drawing only what can be seen or has changed

Brief 16 leaves out anatomy the skull hides, draws the bone flap first, and
puts a finished picture back while nothing in it has changed
([viewer guide](../../desktop/src/viewer/docs/02-source-resolution-surfaces.md)).
The old paths are `native-draw-hidden`, `native-draw-order`,
`native-exact-view`, `native-request-again` and `native-exterior`. Pixel ratio
2 is set with `--pixel-ratio 2`, and the harness waits until the hidden page
reports it.

**No pixel changes.** In 386 replayed moments, drawing with and without the
hidden anatomy gave the same picture. So did 2,028 reused pictures, each drawn
again in full. Both sets cover both window sizes and both ratios. Outside the
microscope, the final build matched in 520 drawn and 106 reused live frames
(1050 × 720 at ratio 1, 1440 × 900 at ratio 2). An earlier build reused
pictures while a hand outline faded; a picture with a hand in it is now never
reused.

GPU time for one drawn frame, old and new path in turn, 1050 × 720:

| Replayed view | Ratio 1, ms | Ratio 2, ms |
| --- | ---: | ---: |
| P1, opening view | 10.5 → 6.7 | 15.5 → 9.8 |
| Ten cuts, microscope | 9.5 → 6.2 | 8.6 → 6.5 |
| Ten cuts, ordinary view | 6.9 → 5.3 | 7.1 → 6.0 |

| Live ten cuts, ratio 2 | Frames/s, pass 1 | Pass 4 | Pass 5 | Pass 10 | Scalp budget |
| --- | ---: | ---: | ---: | ---: | --- |
| Old path | 59.2 | 31.3 | 31.1 | 28.8 | fails rate and FPS |
| New path | 64.1 | 57.1 | 37.5 | 34.2 | passes |
| New path, metered | 64.8 | 56.6 | 35.8 | 33.0 | not scored here |

**Live P1 gains almost nothing.** Its camera is inside the opening, where the
skull hides little, and a tool moves in nearly every frame.

| Live P1 with `--recut`, 1050 × 720, ratio 2 | Old (liveO5) | New (liveN5) |
| --- | ---: | ---: |
| Triangles drawn, million | 3.7 | 3.1 |
| Pictures reused during the holds | 0–3% | 4–10% |
| GPU at the fast clock, median ms | 8.4 | 8.1 |
| GPU at the slow clock, median ms | 22.3 | 21.4 |
| Fence at the fast / slow clock, p95 ms | 18.2 / 34.6 | 17.8 / 32.5 |
| Peak memory, GiB | 5.0 | 4.9 |

At ratio 2 the ordinary and physical p95 were 142 / 146 and 142 / 144 ms on
the old path, and 131 / 130, 113 / 113 and 137 / 139 on the new one. The new
runs were not on a quiet machine, and they differ among themselves as much as
from the old ones. **No response gain is claimed.** At 1440 × 900 the GPU took
12.1 ms at the fast clock and 32.8 at the slow one, with a peak of 5.3 GiB.
One of that run's five holds formed no load, so it is incomplete.

**The brief's gate fails.** GPU time per drawn frame is not halved, and the P1
fence p95 is 18 ms or more against a limit of 12. The slow clock costs far
more than the drawing can save: about a third of the P1 frames were drawn at it,
in spells of some 13 s, most of them starting midway through a powered hold.

Not built:

- Keeping the shadow map while no caster moves. The pass takes 0.6 ms on P1,
  and the ordinary view has none.
- Redrawing only the changed part. It needs every shadow, reflection and
  liquid dependency tracked, and a missed one leaves stale tissue on screen.
- Merging static draws. Submission takes 2–3 ms of page time and is not what
  the fence waits for.

### How much of the picture a frame changes

Every frame was drawn in full and compared with the one before it, pixel by
pixel, on a 16 × 16 grid of the 3D pane. This decides whether redrawing only
the changed tiles can pay (brief 28, which stops if more than half of them
change). Share of tiles, p50 / p95:

| What the engine did since the last frame | P1, 1050 × 720 | P1, 1440 × 900 | Ten cuts, 1050 × 720 | Ten cuts, 1440 × 900 |
| --- | ---: | ---: | ---: | ---: |
| Nothing moved, no tool touching | 0 / 22% | 0 / 20% | 0 / 49% | 0 / 51% |
| Nothing moved, a tool touching (holds) | 25 / 30% | 23 / 29% | – | – |
| A tool moved, none touching | 7 / 30% | 7 / 29% | 7 / 30% | 7 / 27% |
| A tool moved, one touching | 31 / 34% | 29 / 32% | 28 / 39% | 24 / 35% |
| Tissue removed (powered on P1, cut in the ten cuts) | 32 / 33% | 29 / 31% | 26 / 34% | 24 / 33% |
| All frames | 25 / 33% | 23 / 31% | 5 / 35% | 5 / 32% |

So it can pay: three quarters of the tiles are usually the same. Of the
pixels, only 1.3–1.7% change on P1 and 0.9% in the ten cuts. In a hold, most changed
tiles change by no more than 2 of 255 levels: 5% change by more. P1 has 11,652 frames
at the smaller size and 9,487 at the larger one, and the ten cuts 3,498 and
3,489. The ten-cut stream is not the run its ticks were classed by. Their
counts differ by about 30 ticks, so the rows for it are approximate and the
last row is not affected.

**What can change a pixel away from its own geometry.** Read from the code,
for a partial redraw that has to be exact. The picture is drawn in two steps:
the scene, with four samples a pixel, and then the microscope's pass over the
finished colour and depth. Only the first has to be drawn in part.

| Cause | Where | How far it reaches |
| --- | --- | --- |
| A tool, the hand outline, its fade, rings and stays | slots, `trackedHands`, `stays.ts` | The screen box of the object, where it was and where it is. The outline fades without a request, so it counts as moved while it is drawn |
| The shadow of anything that moved | the one lamp, a 1024² map, read on a disc of 2 texels | The object's box swept along the lamp's direction to the far side of its frustum, and 3 texels more. The map itself needs the same partial redraw in the lamp's view |
| The lamp's frustum | `fitOperativeShadowCamera` | Everything. It changes with the camera, the opening and the cavity field's box |
| Blur, creases and edge falloff | `microscopeOptics.ts` | Blur 6 pixels, creases 1.25 mm. The focus is the median of nine depths, so one tool can refocus every pixel. This pass is always run on the whole picture, and then needs no bound |
| Displaced tissue | `nativeDisplacement.ts`, `headDisplacement.ts` | The box of the changed cells, one cell more for interpolation and one for the normal, from the old place to the new |
| A new cut wall or changed removal | front tiles, `cavityClip.ts` | The old and the new box of each tile, and the changed cells of each clip |
| Light on a cut wall | `nativeWallLight.ts` | That tile, but some frames later, when a worker answers |
| Liquid level, blood share, the cavity's mouth | `liquidLevel.ts`, `surgicalFieldOptics.ts` | Every pool drawn with that value |
| Wetness, marks and lining | 3D textures read by the tissue's own shader | The box of the changed texels, or everything where a texture is replaced |
| Edges at a tile's border | four samples, resolved in their own pixel | Nothing |
| The lists of what is hidden or outside the view | `nativeDrawRanges.ts`, `boneCover.ts` | Nothing. They leave pixels equal |
| Camera, size, pixel ratio, layer settings, previews, a lost context | `VolumeRenderer.ts` | Everything |

**It was not built: the best case misses the gate.** The brief asks for half
of today's graphics time at the same clock state. A throwaway version drew only the
middle of the picture, with the eye's and the lamp's lists cut to it. It kept nothing
and restored nothing, so it is cheaper than any real one. P1's view was drawn 60
times a second at 1050 × 720, two runs each. The card runs slower when it has
less to do, so its clock was read along with its time.

| Share of the picture drawn | Timer, ms | Mean clock while busy, MHz | At 860 MHz, ms | Card cycles a frame, whole system, millions |
| --- | ---: | ---: | ---: | ---: |
| All | 7.4 / 7.5 | 889 / 887 | 7.7 / 7.7 | 7.9 / 7.8 |
| A quarter | 5.5 / 6.0 | 700 / 610 | 4.5 / 4.3 | 4.8 / 4.9 |
| A hundredth | 2.4 / 2.6 | 683 / 651 | 1.9 / 2.0 | 3.6 / 3.8 |

A quarter is the median on P1, so at most 43% can be saved there, before the
cost of restoring the kept picture and of changed tiles that form no
rectangle. Of that, the timer shows 23%, since the card slows down. Part 2 of the brief, moving tools
over still tissue, could reach even less: on live P1 88% of the units also
move tissue (7,000 cells at the median), so it applies to 12% of them, and the
brief stops where it saves under a quarter.

### Independent poses

[The original P1 runs](#baseline-on-the-integrated-build) measured 179.7
and 185.5 ms for motion, 163.6 and 140.6 ms for physical change.
The following pairs used native `fd5e621620` and desktop `b93a7069a6`.
All were hidden at 1050 × 720. Each lower-case prefix names the workload
in `07/` on the evidence drive. Asterisks denote indicative timing under
the load or swap rule. H1 records native commands and includes contact
with intact scalp. Use it as a separate control.

| Run | Motion n / p95 | Physical n / p95 | Ordinary motion n / p95 | Exchange or placement n / p95 | Tick p95 | Hz | Min fps | Peak debt |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| pOff1 | 154 / 177.1 | 92 / 156.6 | 147 / 144.5 | 7 / 1752.2 | 12.90 | 39.4–40.6 | 32.2 | 5 |
| pOn1* | 153 / 235.2 | 88 / 146.9 | 146 / 134.6 | 7 / 1786.4 | 11.47 | 39.5–40.5 | 36.6 | 3 |
| pOn2* | 156 / 193.7 | 97 / 155.4 | 149 / 129.0 | 7 / 1577.2 | 12.77 | 39.6–40.4 | 32.3 | 3 |
| pOff2* | 153 / 163.5 | 93 / 125.8 | 146 / 117.8 | 7 / 1642.7 | 11.31 | 39.5–40.5 | 37.8 | 3 |
| hOff1* | 536 / 151.4 | 338 / 189.8 | 535 / 151.4 | 1 / 36.7 | 16.23 | 39.8–40.6 | 31.2 | 5 |
| hOn1* | 465 / 158.8 | 349 / 200.0 | 464 / 158.8 | 1 / 40.8 | 17.48 | 39.7–40.3 | 33.2 | 1 |
| hOn2* | 477 / 159.2 | 360 / 190.0 | 476 / 159.2 | 1 / 31.6 | 16.67 | 39.8–40.2 | 34.6 | 0 |
| hOff2* | 482 / 161.9 | 354 / 185.6 | 481 / 161.9 | 1 / 46.3 | 17.94 | 39.8–40.2 | 35.6 | 0 |

| Run | Separate poses | Poses ahead of FIELD¹ | Extra credits | Completed | Before first cut | Holds | Behind delivered wall | Unexplained | Unlinked |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| pOff1 | – | 0 | – | 12781 | 0 | 216 | 213 | 0 | 0 |
| pOn1 | 2398 | 7 | – | 12631 | 0 | 174 | 173 | 0 | 0 |
| pOn2 | 2815 | 9 | – | 12692 | 0 | 214 | 213 | 0 | 0 |
| pOff2 | – | 0 | – | 12939 | 0 | 178 | 177 | 0 | 0 |
| hOff1 | – | 0 | – | 2179 | 384 | 153 | 147 | 44 | 0 |
| hOn1 | 1470 | 10 | – | 2232 | 389 | 158 | 151 | 27 | 0 |
| hOn2 | 1260 | 18 | – | 2283 | 383 | 150 | 145 | 21 | 0 |
| hOff2 | – | 0 | – | 2279 | 388 | 153 | 147 | 18 | 0 |

¹ Completed frames on which the pose was newer than the installed field
yet its dependency was satisfied. Separate poses count packets. Holds
and comparisons to the newest delivered wall use the active spans.
The viewer can hold an older coherent pair while a new update waits
for installation. Completed frames and the prefix on a verified intact
start cover the full episode. A dash means that lane was off.

All 60,016 frames declared their geometry. The 1,544 before any cut
on the intact head had no cavity. There were zero lost commands,
unknown pairs, mismatched walls, violated geometry dependencies, walls
behind an admitted update, pose overflows or resynchronizations.
All 28,437 accepted poses in the four lane runs arrived in order.
Of 7,943 independent poses sent, only 44 completed frames showed a
hand ahead of the field. With the lane on, P1 missed both clocks in
both orders. It stays off by default.

H1 had 110 unexplained engine responses in this comparison.
For 103 the first accepted position was no more than 0.001 mm closer
to the target. The engine said the blade was flat across the cut for
104. These counts overlap. A no-cut reason cannot prove movement.
One hOff1 target had no effect row. Its native goal 44 and recorded
expiry −45 occurred at the same boundary, tick 256, before a controlled
step. The report joins that expiry to the same episode, hand, target
and tick. It keeps the original meter failure. The other runs retain
their own per-input `responseMisses` and unlinked `responseGaps`.

### First-removal credit

The first combined pilot exposed a delivery defect. `pPose1` accepted
12,013 of 12,013 poses. `pBoth1` borrowed 61 credits and reported zero
pose overflows, but only 11,373 of 11,811 poses reached the page. In
206 gaps the next complete unit bridged 438 missing poses. All 13,039
completed pairs still agreed. The pilot clocks were 200.8 / 132.5 ms
(158 motions and 90 effects) and 169.0 / 126.1 ms (153 and 80).
Both runs had elevated load. The interrupted series also produced the
single-credit control `hPose1` with all 2,175 poses.

The cause was counting the reserved slot as available for an ordinary
tick. The publisher withheld the separate pose and then correctly
blocked its unit. [The two decisions now use the same rule](../episode-stream-contract.md#checking-the-drawn-pair).
The [regression test](../../tests/test_physics_episode.py) checks ordinary
motion, a first loss, a continuing cut and a second input when only one
of the first pair's credits has returned.

The corrected publisher delivered all 27,698 poses of `pCutA`, including
1,617 separate poses and 66 uses of the extra credit. All 29,812
completed frames agreed. The operation failed. The first measurement
put the cutter at pixel (600, 396), about 1.23 mm from its resting
position in `pLaneA`. The capture showed the retractor stopped against
the other instrument's shaft. Four attempts failed to establish a
loaded hold before the time limit. All 42 unexplained responses were
left-hand movements or steering with a completed pose but no verified
change. Forty made at most 0.001 mm of initial progress. There were no
lost commands or unlinked responses. The clocks were 140.7 ms (433)
and 161.0 ms (106), including seven exchanges or placements at
1,452.5 ms. This was an incomplete operation under elevated load.
The repeated arm uses the same build, case, controls and thresholds.

The completed comparison used desktop `9fe6754f06`, publisher
`1cdd5b2a21` and native `fd5e621620`. Lane is the single-credit control.
Cut allows a reserved second credit. The intact-head runs sit between
the two P1 pairs in time. Units and asterisks follow the tables above.

| Run | Motion n / p95 | Physical n / p95 | Ordinary motion n / p95 | Exchange or placement n / p95 | Tick p95 | Hz | Min fps | Peak debt |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| pLaneA* | 152 / 225.5 | 91 / 129.2 | 145 / 125.9 | 7 / 1771.1 | 12.31 | 39.4–40.6 | 33.7 | 5 |
| pCutA2 | 154 / 496.0 | 87 / 130.0 | 146 / 115.8 | 8 / 4419.2 | 10.96 | 39.6–40.4 | 36.9 | 2 |
| pCutB* | 156 / 181.6 | 88 / 161.4 | 149 / 140.8 | 7 / 1715.6 | 12.18 | 39.8–40.3 | 33.5 | 1 |
| pLaneB | 154 / 188.9 | 87 / 126.5 | 147 / 109.7 | 7 / 1774.4 | 11.53 | 39.5–40.5 | 35.6 | 4 |
| hLaneA | 421 / 156.2 | 342 / 189.7 | 420 / 156.2 | 1 / 48.7 | 17.21 | 39.8–40.2 | 35.0 | 0 |
| hCutA | 504 / 176.7 | 358 / 197.5 | 503 / 176.7 | 1 / 33.6 | 17.33 | 39.7–40.2 | 33.4 | 0 |
| hCutB* | 479 / 183.4 | 335 / 213.2 | 478 / 183.4 | 1 / 30.5 | 17.82 | 39.8–40.2 | 33.7 | 0 |
| hLaneB* | 485 / 154.1 | 364 / 189.0 | 484 / 154.1 | 1 / 47.0 | 16.88 | 39.8–40.2 | 32.1 | 0 |

| Run | Separate poses | Poses ahead of FIELD¹ | Extra credits | Completed | Before first cut | Holds | Behind delivered wall | Unexplained | Unlinked |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| pLaneA | 2177 | 10 | – | 12773 | 0 | 136 | 134 | 0 | 0 |
| pCutA2 | 1484 | 11 | 57 | 12980 | 0 | 154 | 153 | 0 | 0 |
| pCutB | 1540 | 15 | 61 | 12944 | 0 | 211 | 207 | 0 | 0 |
| pLaneB | 1833 | 5 | – | 12837 | 0 | 169 | 169 | 0 | 0 |
| hLaneA | 885 | 51 | – | 2550 | 382 | 141 | 135 | 27 | 0 |
| hCutA | 818 | 78 | 187 | 2479 | 387 | 208 | 202 | 25 | 2 |
| hCutB | 1311 | 12 | 178 | 2214 | 383 | 206 | 200 | 30 | 0 |
| hLaneB | 1332 | 54 | – | 2269 | 381 | 122 | 116 | 31 | 3 |

Across both workloads all 56,184 poses arrived in order, including
11,380 separate packets. All 61,046 completed pairs were accounted for.
There were no overflows, resynchronizations, mixed tool and wall
revisions, unknown pairs or frames behind the admitted wall. Each P1
operation had eleven working-space readings, zero lost commands,
zero unexplained responses and zero unlinked observations.

The intact-head checks kept contact and drew both cuts in every run.
All 8,721 poses arrived. The two runs that used 365 extra credits had
longer p95 for both clocks in both orders. Their completed frame rates
were lower in one order and higher in the other. All 9,512 frames
agreed on geometry. No command was lost. Of the 113 unexplained
responses, 100 made at most 0.001 mm initial progress and 103 reported
the flat of the blade across the cut. These counts overlap. Another
five responses failed the timestamp join. `hCutA` moves 963 and 1037
had intent 0.20 ms before the recorded acquisition. For `hLaneB` the
reversal was 0.10 ms on move and removal 918 and removal 1182. The
links stay out of the clock populations and those two runs lack
complete input coverage.

For the slow physical responses in P1, the first publication got
faster but the next install started later. These are mean milliseconds.
Prior credit is a subset of publication, measured only when a covering
credit was observed. The count matters when a second slot can be used.
The pipe column retains signed clock alignment differences.

| Run | Slow n | Publication | Of which prior credit n / mean | Later field | Pipe | Relay | Apply | Prepare¹ | Install | Ready to draw |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| pLaneA | 32 | 22.2 | 32 / 18.1 | 0.0 | -0.4 | 12.1 | 1.0 | 9.5 | 7.1 | 1.3 |
| pCutA2 | 28 | 17.8 | 16 / 23.6 | 0.0 | -0.5 | 13.4 | 1.0 | 18.7 | 6.7 | 1.4 |
| pCutB | 37 | 16.6 | 14 / 32.2 | 0.0 | -0.4 | 16.2 | 1.0 | 24.4 | 8.2 | 1.2 |
| pLaneB | 30 | 22.6 | 30 / 18.9 | 0.0 | -0.4 | 12.0 | 0.9 | 9.5 | 6.9 | 0.6 |

¹ Prepare spans page application to the start of the viewer install.
It includes work and any wait. Ready to draw begins when the install
ends. None of the 127 responses waited for an animation-frame callback.
Four draws started at install and 123 followed a previous fence.
The earlier publication did not bring either clock under 100 ms.
Keep the extra credit off by default.

### Depth and the submitted frame

The third delivery change keeps contact and force on the matched POSE.
Distance from the cutting face to the displayed surface and tissue
between the camera and tool still need [viewer queries](../episode-stream-contract.md#presented-hand-and-depth-evidence-a7).
They now run after the fence flush, before paint. Changing the scene
or the hand cancels the measurement. Only an unchanged settled image
and unchanged inputs can reuse an answer. Set
`RESECTIONLAB_REFERENCE_PATHS=native-depth-sync` for the original path.
The application still flushes the draws before its frame listeners and
retains the same polling schedule, controls and rendering settings.

For a [fixed stream](../../desktop/electron/replay-unit-stream.cjs) check,
record the first 65 seconds of P1 with one hold and both delivery options
off. Replay seconds 20–38 at 1050 × 720 using the same start with
`--end-views`. The episode starts from the beginning. Those times specify
the paced measurement interval. Under `07/stream/` the RLUS1 digest
begins `8d19d2e37778`. The two original passes (`before`, `beforeExtra`)
and the new pass (`afterExtra`) had 615 measured units each, no timeouts
and ended on revision 1,352. This comparison concerns rendered geometry,
separate from the live response gate.

The final tool states, view focus, displayed slots and measured field
data matched. I inspected the camera views, including a tip obscured by
a shaft and an approach behind tissue. Each RGB capture covered
958 × 1,196 pixels. The final view, entry and rim matched pixel for pixel.
For the other two views only four pixels differed each, all at the two
bottom corners. The same pixels differed between unchanged baseline
runs. Both new views exactly matched the first baseline. See
`compare-beforeExtra-afterExtra.json` and `border-samples.json`.

### Final display measurements

These runs used native `fd5e621620`, desktop `969dc4ff64` and publisher `1cdd5b2a21`.
Both experimental delivery switches are off. Wide is 1440 × 900.
The other rows use 1050 × 720. I checked the hand cards and the tip
marker before and during a hold in both windows. At the wide size,
the camera projected A to (761, 481), B to (788, 728) and the target
to (770, 487). The initial resting tips in `pDepthA` and `pWide`
were 0.129 mm apart. A live operation can vary even with fixed input
sites. The fixed replay above checks exactly the same stream.

| Run | Motion n / p95 | Physical n / p95 | Ordinary motion n / p95 | Exchange or placement n / p95 | Tick p95 | Hz | Min fps | Peak debt |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| pDepthA | 155 / 174.4 | 94 / 142.5 | 148 / 137.7 | 7 / 1748.6 | 12.83 | 39.5–40.5 | 30.7 | 3 |
| pDepthB* | 155 / 190.0 | 94 / 137.8 | 148 / 128.2 | 7 / 1767.6 | 12.40 | 39.6–40.4 | 30.9 | 2 |
| pDepthC* | 158 / 338.4 | 81 / 149.7 | 151 / 137.4 | 7 / 1771.2 | 12.30 | 39.7–40.3 | 29.8 | 0 |
| pDepthD | 156 / 194.9 | 91 / 154.2 | 149 / 141.6 | 7 / 1772.9 | 12.46 | 39.4–40.6 | 31.3 | 5 |
| pWide | 152 / 165.9 | 95 / 154.6 | 145 / 144.1 | 7 / 1609.3 | 12.69 | 39.5–40.5 | 29.9 | 4 |
| hDepth* | 454 / 157.9 | 341 / 185.2 | 453 / 157.9 | 1 / 36.4 | 16.77 | 39.8–40.2 | 34.6 | 0 |
| hWide* | 471 / 164.5 | 374 / 187.8 | 470 / 164.5 | 1 / 30.1 | 18.80 | 39.8–40.2 | 36.4 | 0 |

| Run | Separate poses | Poses ahead of FIELD¹ | Extra credits | Completed | Before first cut | Holds | Behind delivered wall | Unexplained | Unlinked |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| pDepthA | – | 0 | – | 13036 | 0 | 134 | 133 | 0 | 0 |
| pDepthB | – | 0 | – | 13311 | 0 | 113 | 111 | 0 | 0 |
| pDepthC | – | 0 | – | 12980 | 0 | 124 | 121 | 0 | 0 |
| pDepthD | – | 0 | – | 13275 | 0 | 123 | 122 | 0 | 0 |
| pWide | – | 0 | – | 13276 | 0 | 100 | 100 | 0 | 0 |
| hDepth | – | 0 | – | 2314 | 394 | 140 | 134 | 29 | 1 |
| hWide | – | 0 | – | 2455 | 408 | 136 | 130 | 40 | 7 |

**The 100 ms goal is unmet after three delivery changes.** The two
quiet compact runs were A and D. Both exceeded 100 ms even for ordinary
motion. Each exceeded 30 completed fps in every ten-second window.
Neither kept the tick rate in 39.6–40.4 Hz for every window. Each had
more than 100 linked motions but fewer than 100 physical effects.
B and C ended above the quiet load limit. The wide run was quiet and
dipped to 29.9 fps. None of the five operations accumulated a sustained
backlog. All five completed five holds and releases and eleven
measurements with zero lost, unexplained or unlinked inputs.

Across those five P1 runs all 65,878 completed frames agreed on pose
and geometry. None was behind its admitted wall. Of 65,873 matched
depth updates, 49,377 queried the submitted scene, 2,952 reused a
confirmed reading and 13,544 had no active selected tip. There was one
unmatched depth observation per run. No matched depth span overlapped
the time before the final flush. As in the control, a coherent hold
can trail the newest delivered update.

H1 had 4,769 matched frames and no lost commands. Both operations
completed with zero peak debt. Of 69 unexplained responses, 55 made
at most 0.001 mm initial progress and 59 reported a flat blade.
Eight responses failed the timestamp join with intent 0.1–0.2 ms before
recorded acquisition. In the compact first withdrawal still the hand
controls had changed and a distance was visible. The last completed
pose was 1,737. The submitted pose 1,738 had depth inactive and its
fence completed 14.0 ms after the driver observed withdrawal.
`withdrawal-display.json` records the nearby frames in both sizes.
A capture triggered on acceptance cannot certify when a frame reached
the physical screen.

### Where the display time went

These tables cover the responses of 100 ms or more in the quiet final
runs. The start and end timestamps of each response belong to its
winning observation. The first table is additive up to rounding.
Travel is the interval from the consuming tick's end to the effect.
Submission ends at the frame event. Fence runs from that event until
the successful poll.

| Run and response | Slow n | Input to tick | Tick | Travel | Effect to draw start | Submission | Fence | Total |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| pDepthA ordinary | 30 | 16.1 | 14.7 | 9.9 | 49.8 | 2.6 | 26.7 | 119.8 |
| pDepthA exchange or placement | 7 | 82.7 | 1.9 | 0.0 | 971.0 | 1.8 | 11.3 | 1068.7 |
| pDepthA physical | 42 | 15.5 | 14.2 | 1.2 | 57.7 | 2.6 | 27.0 | 118.2 |
| pDepthD ordinary | 30 | 22.8 | 17.1 | 8.6 | 46.8 | 2.7 | 28.3 | 126.4 |
| pDepthD exchange or placement | 7 | 78.8 | 2.0 | 0.0 | 974.2 | 1.8 | 10.9 | 1067.7 |
| pDepthD physical | 40 | 20.1 | 16.6 | 4.6 | 54.2 | 2.8 | 28.6 | 126.8 |
| pWide ordinary | 30 | 15.7 | 15.4 | 11.3 | 49.3 | 2.9 | 31.2 | 125.8 |
| pWide exchange or placement | 7 | 82.2 | 3.8 | 0.0 | 797.9 | 2.0 | 12.9 | 898.8 |
| pWide physical | 40 | 15.2 | 15.0 | 3.5 | 57.2 | 2.9 | 32.2 | 126.1 |

**The largest interval was effect to draw start.** Here it is split at
publication of the actual pose or field used, main-process receipt,
page receipt and admission of the pose or application of the field.
Read across to the total before draw. The publisher stamps wall time.
The main process uses its monotonic origin. Signed pipe differences
can be negative, so use the combined time to the page when the clocks
do not align. A negative value cannot mean a faster-than-zero transfer.

| Run and response | Slow n | To publication | Pipe | Relay | To admission or application | To draw | Total before draw |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| pDepthA ordinary | 30 | 15.5 | 0.2 | 13.0 | 20.7 | 0.4 | 49.8 |
| pDepthA exchange or placement | 7 | 966.6 | -0.6 | 0.7 | 3.7 | 0.6 | 971.0 |
| pDepthA physical | 42 | 23.2 | 0.2 | 12.7 | 1.1 | 20.5 | 57.7 |
| pDepthD ordinary | 30 | 18.2 | -1.3 | 13.6 | 15.4 | 0.9 | 46.8 |
| pDepthD exchange or placement | 7 | 970.1 | -2.2 | 1.5 | 4.2 | 0.6 | 974.2 |
| pDepthD physical | 40 | 22.9 | -0.6 | 13.3 | 1.0 | 17.6 | 54.2 |
| pWide ordinary | 30 | 19.4 | 0.3 | 11.6 | 17.4 | 0.6 | 49.3 |
| pWide exchange or placement | 7 | 791.2 | -0.5 | 0.4 | 6.1 | 0.5 | 797.9 |
| pWide physical | 40 | 26.2 | 0.6 | 11.8 | 1.0 | 17.6 | 57.2 |

Exchange and placement were the longest waits. Their mean time to the
publication actually drawn was 967–970 ms in the compact runs.
Between poses is the interval between the first corresponding pose
publication and the one shown. Frames off screen counts earlier
completed frames with the tip outside the pane. The counts and times
overlap the first interval. They remain in the motion clock.

| Run | Slow n | To publication drawn | Between poses n / mean | Frames off screen n / mean | Page to pose¹ | Total |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| pDepthA | 7 | 966.6 | 7 / 962.6 | 7 / 43.9 | 3.7 | 1068.7 |
| pDepthD | 7 | 970.1 | 7 / 964.2 | 7 / 42.4 | 4.2 | 1067.7 |
| pWide | 7 | 791.2 | 7 / 788.2 | 7 / 34.6 | 6.1 | 898.8 |

¹ Page to pose is the interval between page receipt and pose admission.

For physical change most of the first publication wait was the
previous install credit. The next table isolates this wait and the
work between field application and draw. It follows the first covering
field, so timing of the relay can differ from the winning response
above. Only average a substage over its matched rows.

| Run | Slow n | Publication | Of which prior credit n / mean | Later field | Pipe | Relay | Apply | Prepare¹ | Install | Ready to draw |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| pDepthA | 42 | 23.2 | 42 / 18.8 | 0.0 | 0.2 | 12.6 | 1.1 | 11.7 | 8.5 | 0.3 |
| pDepthD | 40 | 22.9 | 40 / 18.7 | 0.0 | -0.6 | 12.1 | 1.0 | 9.3 | 7.7 | 0.7 |
| pWide | 40 | 26.2 | 40 / 21.2 | 0.0 | 0.6 | 11.8 | 1.0 | 8.4 | 8.6 | 0.5 |

¹ Preparation includes worker readiness. In A and D that nested wait
averaged 4.9 and 3.9 ms. The trace does not give the worker's CPU time.
Viewer install averaged 8.5 and 7.7 ms. Once installed, a draw started
in 0.3 and 0.7 ms. Across all 193 slow P1 physical responses on the
new path, 28 draws started at installation and 165 followed the prior
fence. Zero waited for a refresh callback. This agrees with the 170
such responses in the first comparison. Install already requests a
draw. There is no evidence of a skipped animation frame here.

**Measured again after briefs 15 to 17, for brief 31.** One live P1 run with a
longer trough at 1050 × 720, 12,482 units, with the card's clock read beside
it. A unit's cycle runs from its arrival in the main process to the page
returning its credit. The tick is 25 ms.

| Cycle, ms | Units | Mean | p95 | Over 25 ms |
| --- | ---: | ---: | ---: | ---: |
| Fast clock, all | 9,827 | 6.3 | 16.0 | 0.8% |
| of them, the wall changed | 942 | 16.8 | 28.7 | 8.3% |
| Slow clock, all | 2,014 | 10.4 | 26.2 | 7.1% |
| of them, the wall changed | 494 | 23.8 | 34.3 | 28.9% |

A wall unit at the fast clock spends 5.2 ms waiting for the page, 5.4 being
decoded and prepared, 5.1 being installed and 1.1 before its credit. Where the
waits of a response stand now, mean ms:

| Responses | n | Prior credit | Relay | Ready, then waiting to be drawn | Ready before the card was free |
| --- | ---: | ---: | ---: | ---: | ---: |
| Ordinary, fast / slow clock | 130 / 53 | 2.4 / 7.7 | 6.4 / 8.4 | 5.9 / 10.8 | 73% / 91% |
| Physical, fast / slow clock | 74 / 60 | 5.1 / 13.5 | 7.4 / 9.1 | 11.4 / 14.5 | 85% / 98% |

For ordinary motion the relay is the wait for a turn on the main thread, which
is not required. Decoding takes 3.0 ms and installing its tissue 5.6, which is.

**The direct port was not built.** Brief 31 stops where the graphics card sets
the pace at both clocks. The new content is usually ready before the card has
finished the last frame, so delivering it sooner mostly lengthens that wait.
Moving every recorded unit forward by its whole preparation, and its credit by
as much, would take 2.6 ms off ordinary and 5.1 off physical responses at the
fast clock, 6.9 and 9.5 at the slow one. These are upper limits. In 73% of
the waits over 3 ms the page was submitting a frame, and 3.6 of the 8.7 ms
went into reading depth for it. The pose read at the last moment would
serve only the 12% of units that move no tissue. Brief 31 then sends the work
back to the card's clock (brief 27) and to partial redraw (brief 28, not built).

### A requested tool

Brief 12 took the exchange and placement row above apart. The command
waits about 80 ms for the engine to choose a way in. Then the tool is
held by the engine and drawn, but outside the picture: it was set down
30 mm from its stand-off and moved at 15 mm/s, so its tip entered the
pane after 0.76 to 1.28 s. Distance and speed are declared limits of the
approach. The 4.4 s case of `pCutA2` was an exchange refused as
`PLACE_OCCUPIED`: the other instrument stood at the place, and the next
request succeeded. It can recur whenever both tools want one place.

Three things changed ([what it shows](../desktop-workflow.md)).

- The hand card names the arriving tool, and a ring marks the stand-off,
  once the engine has answered. A refusal takes the same place.
- The tool starts just outside the picture where the strict sweep finds
  the whole way between open. Otherwise it starts 30 mm out, as before.
- Possible sites are swept in order of cost, with the same answer.

`scripts/realtime_arrivals.py` times both clocks from the command.

| P1 run | Width | Requests | Answer, mean / p95 ms | Bring to tool in view, ms | Exchange to tool in view, ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| Before | 1050 | 7 a run | none shown | 965–1,165 | 1,722–2,010 |
| near1A | 1050 | 13 | 58 / 152 | 155–281 | 893 |
| near2A | 1050 | 12 | 61 / 152 | 155–290 | 926 |
| near2B | 1050 | 12 | 60 / 148 | 155–290 | 944 |
| near3W | 1440 | 12 | 68 / 152 | 177–290 | 730 |

**The 100 ms answer misses its p95 by one request in each run:**
the first retractor placement after the exchange, at about 150 ms. The
engine's own choice of a place takes 45 ms of it, and the goal's return
trip 50 to 75 ms. An exchange still spends 0.4 to 0.7 s in the search for
a clear way from the tray, and its ring waits for that search. Four of near3W's requests were refusals. They
were answered as fast as the accepted ones.

The run near2W is not evidence: the driver's first click on Withdraw
missed a card whose layout was moving. The repeat is near3W. Stills of a
further P1 run at 1440 × 900 (`12/rec1W-shots`: six arrivals, four refusals)
show the arriving tool's name and the whole reason of a refusal, and the
anatomy is as smooth as before. Three of the ten were opened.

**Proposed for the gate, not applied.** Take these responses out of the
motion clock and give them a row with two clocks: command to a visible
answer of the engine, 100 ms at p95, refusals included, and command to
the tool in view, bounded by the declared distance over the declared
speed plus the search. Until the owner decides, the gate counts them as
before.

### GPU time and polling

`pSync` selects `native-depth-sync` on the same build. It completed
five holds with 12,545 coherent frames, 260 holds of a coherent pair,
258 frames behind the newest delivered wall and zero behind the
admitted wall. No commands were lost. One left move, 3918, showed no
advance and stays unexplained. Its clocks were 293.6 ms for motion
(155), including seven exchanges or placements at 1,959.7 ms, and
154.4 ms for physical effects (97). It ended over the load limit.
Use that run to verify the reference path. It cannot establish a speedup.

These are mean milliseconds on slow physical responses. The second
column counts draws at install, after a prior fence and on a refresh.
Depth is nested in submission to flush. The first check and the polling
bound are both measured within the interval from flush to observation.

| Run | Install / fence / refresh | Submit to fence flush | Depth in this span | Flush to observation | First check | Polling upper bound | GPU elapsed n / mean |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| pOff1 | 7 / 37 / 0 | 12.8 | 11.3 | 14.5 | 13.5 | 14.0 | 44 / 14.3 |
| pOff2 | 0 / 38 / 0 | 10.6 | 9.3 | 15.9 | 14.4 | 15.2 | 38 / 13.0 |
| pSync | 3 / 49 / 0 | 13.0 | 11.4 | 13.9 | 13.8 | 13.9 | 52 / 13.1 |
| pDepthA | 5 / 37 / 0 | 1.4 | 0.0 | 25.6 | 13.0 | 16.9 | 42 / 13.0 |
| pDepthD | 4 / 36 / 0 | 1.4 | 0.0 | 27.2 | 12.9 | 17.6 | 40 / 12.8 |
| pWide | 4 / 36 / 0 | 1.4 | 0.0 | 30.8 | 12.7 | 19.2 | 40 / 16.6 |

The same-build reference spent 11.4 ms probing before the flush.
All 52 slow responses saw the fence signalled on the first check.
In A and D the queries still cost 11.3 and 10.8 ms but ran after
the flush. The last unsuccessful check was on average 8.7 and 9.6 ms
after flush, counting a first-check success as zero. Across *all*
completed frames, the first check succeeded on 74.5% in `pSync`,
44.9% in A and 51.7% in D. Moving the fence earlier moves some
observations to the next check.

GPU timer queries measured about 13 ms of execution. The clock from
submission through the successful poll was 27.0 and 28.6 ms in A and D.
The exact signal time between checks is unknown. The delay from signal
to observation was bounded above by 16.9 and 17.6 ms on average.
These are overlapping intervals. Subtracting GPU time from wall time
does not measure polling delay. Keep the original gate and polling
schedule. The relay was smaller than the wait to publish and the
interval through fence observation. No transport redesign, quality
reduction or fourth delivery change was tried.

All eleven H1 recordings from this work, including the pilot,
replayed to their original digests over 23,972 ticks. P1 used the
two recorders off as specified. The fixed stream is renderer evidence.
It does not provide an independent native recording of those P1 runs.

The desktop checks passed 3,145 tests. Five optional operator and
archived-take tests require their session inputs. The episode, bridge
and profile run passed 600 tests with ten existing expected failures
and two skips for other persistence and tube-contact declarations.
