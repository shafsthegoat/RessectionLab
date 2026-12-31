#!/usr/bin/env python3
"""Score a recorded Sandbox take with the objective measures of neurosurgical simulators.

One take folder holds ``rec/<episode>/recording.json`` and ``movie/session-trace.json``.

Record only (no native library): tip travel from the drawn frames, commands, admission and response clocks.
Force, contact and tissue removal are then NOT AVAILABLE.

``--replay --engine SRC`` replays the native recording once and samples both hands after every tick; the material
ledger runs unchanged in the same pass unless ``--ledger`` supplies an earlier result. ``--hands hands.jsonl`` reads the
per-tick file of another score replay instead. ``--endpoints --engine SRC`` only restores the two saved states (removal counters and
the fluid record; no ticks). ``--ledger`` and ``--ticks`` reuse the outputs of an earlier replay.

The measures are those of the NeuroTouch / NeuroVR studies where they exist. A modelled force, volume or time is
the engine's own, not a calibrated measurement, and no published benchmark applies to it.
"""
import argparse
from collections import Counter
import json
import math
import os
from pathlib import Path
import pickle
import re
import sys

import numpy as np

SCRIPTS = Path(__file__).resolve().parent
SLOTS = ("left", "right")
PUBLISHED, ADAPTED = "AS PUBLISHED", "ADAPTED"
UNAVAILABLE, UNMODELLED = "NOT AVAILABLE IN THIS RECORD", "NOT MODELLED"

MOVING_MM_PER_S = .5            # a tip faster than this moves (ours; no published simulator threshold)
FORCE_LEVELS_N = (.1, .5, 1., 3.)  # ours
IDLE_PAUSE_S = 1.               # an idle pause this long is counted (ours)
STOP_LIMIT_N = 10.              # the hand's contact force cap (native default couplingForceCapN)
RATIO_FLOOR_N = .001            # a mean force below this is numerical residue, too small to divide by (ours)
BRAIN = ("cortex", "white matter", "gray matter", "cerebell", "brainstem")
VESSEL = ("vein", "artery", "vessel", "sinus")
LESION = ("tumour", "tumor", "lesion")
SUCTIONS = ("frazier_suction", "suction_irrigator", "suction")
ASPIRATORS = ("cusa",)

SOURCES = {
    "NAJD": "Alotaibi 2015, Surg Innov, doi:10.1177/1553350615579729 (definitions, pp. 638-641)",
    "AZ": "Azarnoush 2015, Int J CARS, doi:10.1007/s11548-014-1091-z (Metrics, pp. 607-609)",
    "IDLE": "D'Angelo 2015, Am J Surg, doi:10.1016/j.amjsurg.2014.12.013 (idle time; open surgery; abstract)",
    "ALO": "Alotaibi 2015, Neurosurgery, doi:10.1227/NEU.0000000000000631 (validation; abstract)",
}


# ---------------------------------------------------------------- reading a take

def stream_rows(path, key, chunk=1 << 20):
    """Yield the rows of every ``"key": [...]`` array of a JSON file, inline or paged, without loading the file."""
    path = Path(path)
    decoder = json.JSONDecoder()
    opening = re.compile(r'"%s"\s*:\s*(\[|\{\s*"tracePages")' % re.escape(key))
    with path.open() as stream:
        buffer, at = "", 0

        def more():
            nonlocal buffer, at
            data = stream.read(chunk)
            buffer, at = buffer[at:] + data, 0
            return bool(data)

        def value():
            nonlocal at
            while True:
                try:
                    out, end = decoder.raw_decode(buffer, at)
                except json.JSONDecodeError:
                    end = len(buffer)
                if end < len(buffer):
                    at = end
                    return out
                if not more():
                    raise ValueError(f"{path}: truncated array {key}")

        while True:
            found = opening.search(buffer, at)
            if not found:
                at = max(at, len(buffer) - len(key) - 40)
                if not more():
                    return
                continue
            if found[1] != "[":
                at = found.start(1)
                paged = value()
                series = "" if paged.get("series") is None else f"{paged['series']}-"
                first, last = paged["tracePages"]
                for page in range(first, last):
                    yield from json.loads((path.parent / f"trace-{series}{page}.json").read_text())
                continue
            at = found.end()
            while True:
                while at >= len(buffer) or buffer[at] in " \t\r\n,":
                    if at < len(buffer):
                        at += 1
                    elif not more():
                        raise ValueError(f"{path}: truncated array {key}")
                if buffer[at] == "]":
                    at += 1
                    break
                yield value()


def recording_of(take):
    found = sorted(take.glob("rec/*/recording.json")) or sorted(take.glob("take/rec/*/recording.json"))
    if len(found) != 1:
        raise ValueError(f"{take}: expected exactly one native recording under rec/, found {len(found)}")
    return found[0].parent


def movie_of(take):
    return take / "movie" if (take / "movie").is_dir() else take / "take" / "movie"


def series_from_frames(frames, rate, episode=None):
    """Tip poses of the completed (drawn) frames on the engine clock. No force or contact is in them."""
    rows = {}
    for frame in frames:
        if "slots" in frame and (episode is None or frame.get("episodeId") in (None, episode)):
            rows[int(frame["poseRevision"])] = frame
    if len(rows) < 2:
        return None
    ticks = sorted(rows)
    out = {"source": "drawn frames", "rateHz": float(rate), "t": np.array(ticks, float) / rate, "hands": {}}
    for slot in SLOTS:
        hand = [rows[tick]["slots"][slot] for tick in ticks]
        cards = [rows[tick].get("cards", {}).get(slot, {}) for tick in ticks]
        out["hands"][slot] = {
            "position": np.array([h["position"] for h in hand], float),
            "inserted": np.array([bool(h["inserted"]) for h in hand]),
            "active": np.array([bool(h["active"]) for h in hand]),
            "instrument": [h["instrument"] for h in hand],
            "holding": np.array([bool(c.get("holding")) for c in cards]),
            "contact": None, "force": None, "grip": None, "classes": None, "powered": None, "stop": None,
        }
    return out


def series_from_hands(path, rate):
    """Every tick from the per-tick file a take's score replay wrote (one JSON row per inserted hand and tick)."""
    with Path(path).open() as stream:
        rows = [json.loads(line) for line in stream]
    count = max(row["tick"] for row in rows) + 1
    out = {"source": "a score replay's per-tick hand file", "rateHz": float(rate),
           "t": np.arange(count) / float(rate), "hands": {}}
    for slot in SLOTS:
        hand = {"position": np.zeros((count, 3)), "instrument": ["none"] * count, "classes": None,
                **{k: np.zeros(count, bool) for k in ("inserted", "active", "powered", "holding", "contact")},
                **{k: np.zeros(count) for k in ("force", "grip", "stop")}}
        for row in rows:
            if row["slot"] != slot:
                continue
            tick = row["tick"]
            hand["position"][tick], hand["instrument"][tick] = row["tip"], row["tool"]
            hand["inserted"][tick], hand["holding"][tick] = True, bool(row["grip"]["holding"])
            for key in ("active", "powered", "contact"):
                hand[key][tick] = row[key]
            hand["stop"][tick] = row["stop"]
            # The card's force: the stop force at a stiff or tool contact, otherwise the soft reaction.
            hand["force"][tick] = (row["stop"] or row["soft"]) if row["contact"] else 0.
            hand["grip"][tick] = math.hypot(*row["reaction"])
        out["hands"][slot] = hand
    return out


def save_ticks(path, series):
    arrays = {"t": series["t"], "rateHz": np.array(series["rateHz"])}
    for slot, hand in series["hands"].items():
        for name, value in hand.items():
            if value is not None:
                arrays[f"{slot}.{name}"] = np.asarray(value)
    np.savez_compressed(path, classNames=np.array(series.get("classNames", [])),
                        meta=np.array(json.dumps(series.get("meta", {}))), **arrays)


def load_ticks(path):
    with np.load(path) as data:
        out = {"source": "every native tick", "rateHz": float(data["rateHz"]), "t": data["t"], "hands": {},
               "classNames": [str(n) for n in data["classNames"]], "meta": json.loads(str(data["meta"]))}
        for slot in SLOTS:
            hand = {name: None for name in ("contact", "force", "grip", "classes", "powered", "stop")}
            for key in data.files:
                if key.startswith(slot + "."):
                    hand[key.split(".", 1)[1]] = data[key]
            hand["instrument"] = [str(n) for n in hand["instrument"]]
            out["hands"][slot] = hand
    return out


# ---------------------------------------------------------------- measures

def number(value, digits=3):
    if value is None:
        return None
    value = float(value)
    return None if not math.isfinite(value) else round(value, digits)


class Table:
    def __init__(self):
        self.rows = []

    def add(self, group, name, unit, status, how, left=None, right=None, take=None, source=None):
        self.rows.append({"group": group, "name": name, "unit": unit, "status": status, "how": how,
                          "left": left, "right": right, "take": take, "source": source})

    def missing(self, group, name, unit, why, status=UNAVAILABLE, source=None):
        self.add(group, name, unit, status, why, source=source)


def weights(series):
    return np.diff(series["t"], prepend=series["t"][:1])


def motion(series, slot):
    """Per-sample tip step (mm) and speed. A step counts only inside the field and with one instrument."""
    hand, dt = series["hands"][slot], weights(series)
    step = np.zeros(len(dt))
    if len(dt) > 1:
        names = np.array(hand["instrument"])
        same = (names[1:] == names[:-1]) & hand["inserted"][1:] & hand["inserted"][:-1]
        step[1:] = np.linalg.norm(np.diff(hand["position"], axis=0), axis=1) * same
    speed = np.divide(step, dt, out=np.zeros_like(step), where=dt > 0)
    return step, speed, speed > MOVING_MM_PER_S


def per_hand(function):
    return {slot: function(slot) for slot in SLOTS}


def mean_over(values, weight):
    total = weight.sum()
    return float((values * weight).sum() / total) if total > 0 else None


def rising(flags):
    flags = np.asarray(flags, bool)
    return int((flags[1:] & ~flags[:-1]).sum() + bool(flags[0])) if len(flags) else 0


def motion_measures(table, series):
    dt = weights(series)
    total = float(dt.sum())
    drawn = series["source"] == "drawn frames"
    sampled = f"sampled at {series['source']}" + (" (a chord between frames, so slightly short)" if drawn else "")
    moved = {slot: motion(series, slot) for slot in SLOTS}
    hands = series["hands"]
    contact = {slot: hands[slot]["contact"] for slot in SLOTS}
    have_contact = all(c is not None for c in contact.values())

    table.add("Time", "Recorded time", "s", ADAPTED, "engine clock, first to last sample", take=number(total, 1))
    for slot in SLOTS:
        hands[slot]["inField"] = number((dt * hands[slot]["inserted"]).sum(), 1)
    table.add("Time", "Instrument in the field", "s", ADAPTED, "inserted", left=hands["left"]["inField"],
              right=hands["right"]["inField"])
    table.add("Time", "Instruments carried", "names", ADAPTED, "in order of first use in the field", **per_hand(
        lambda s: ", ".join(dict.fromkeys(n for n, i in zip(hands[s]["instrument"], hands[s]["inserted"]) if i))
        or "none"))

    table.add("Travel", "Tip path length", "mm", PUBLISHED if not drawn else ADAPTED,
              "sum of tip displacements while inserted; placing and exchanging outside the field not counted; "
              + sampled, source="NAJD",
              **per_hand(lambda s: number(moved[s][0].sum(), 1)),
              take=number(sum(moved[s][0].sum() for s in SLOTS), 1))
    powered = {slot: hands[slot].get("powered") for slot in SLOTS}
    have_power = all(x is not None for x in powered.values())
    if have_contact:
        table.add("Travel", "Tip path length in contact", "mm", ADAPTED, "steps ending on a contact tick",
                  **per_hand(lambda s: number(moved[s][0][contact[s]].sum(), 1)))
        table.add("Travel", "Path-length index (share of path in contact)", "fraction", PUBLISHED,
                  "path with force feedback > 0 / path; published for the ultrasonic aspirator, here every hand",
                  source="NAJD", **per_hand(lambda s: number(moved[s][0][contact[s]].sum() / moved[s][0].sum())
                                            if moved[s][0].sum() else None))
    else:
        for name in ("Tip path length in contact", "Path-length index (share of path in contact)"):
            table.missing("Travel", name, "", "contact is not in the drawn-frame record; needs the replay",
                          source="NAJD")
    if have_power:
        table.add("Travel", "Tip path length while powered", "mm", ADAPTED, "steps ending on a powered tick",
                  **per_hand(lambda s: number(moved[s][0][powered[s]].sum(), 1)))
    table.add("Speed", "Mean tip speed while moving", "mm/s", ADAPTED,
              f"path / time moving (> {MOVING_MM_PER_S} mm/s); the source names average velocity",
              source="AZ", **per_hand(lambda s: number(moved[s][0][moved[s][2]].sum() / dt[moved[s][2]].sum(), 2)
                                      if dt[moved[s][2]].sum() else None))
    table.add("Speed", "95th percentile tip speed while moving", "mm/s", ADAPTED, sampled,
              **per_hand(lambda s: number(np.percentile(moved[s][1][moved[s][2]], 95), 2)
                         if moved[s][2].any() else None))
    if have_power:
        how = "engine `active`, or a tick that ran an accepted `apply` stroke"
        table.add("Activation", "Pedal (power) activations", "count", PUBLISHED, "off-to-on changes; " + how,
                  source="NAJD", **per_hand(lambda s: rising(powered[s])))
        table.add("Activation", "Powered time", "s", ADAPTED, how,
                  **per_hand(lambda s: number((dt * powered[s]).sum(), 1)))
    else:
        why = "the drawn frames do not latch command strokes; needs the replay"
        for name in ("Tip path length while powered", "Pedal (power) activations", "Powered time"):
            table.missing("Activation", name, "", why, source="NAJD" if "Pedal" in name else None)
    table.add("Activation", "Grips taken", "count", ADAPTED, "not-holding to holding changes",
              **per_hand(lambda s: rising(hands[s]["holding"])))
    table.add("Activation", "Holding time", "s", ADAPTED, "jaws or cup holding tissue",
              **per_hand(lambda s: number((dt * hands[s]["holding"]).sum(), 1)))

    both_in = hands["left"]["inserted"] & hands["right"]["inserted"]
    apart = np.linalg.norm(hands["left"]["position"] - hands["right"]["position"], axis=1)
    weight = dt * both_in
    table.add("Bimanual", "Instrument tips average separation distance", "mm", PUBLISHED,
              "time mean of tip distance while both are inserted", source="NAJD",
              take=number(mean_over(apart, weight), 1))
    table.add("Bimanual", "Time both instruments are in the field", "s", ADAPTED, "both inserted",
              take=number(weight.sum(), 1))
    moving = {s: moved[s][2] for s in SLOTS}

    def together(name, sets, how):
        left, right = sets["left"], sets["right"]
        either = (dt * (left | right)).sum()
        table.add("Bimanual", name, "s", ADAPTED, how, take=number((dt * (left & right)).sum(), 1))
        table.add("Bimanual", name + ", share of time either does", "fraction", ADAPTED, how,
                  take=number((dt * (left & right)).sum() / either) if either else None)

    together("Both tips moving", moving, f"both > {MOVING_MM_PER_S} mm/s")
    working = None
    if have_contact and have_power:
        working = {s: powered[s] | hands[s]["holding"] | contact[s] for s in SLOTS}
        together("Both instruments working", working, "both powered, holding or touching")
    else:
        table.missing("Bimanual", "Both instruments working", "s",
                      "contact and command strokes are not in the drawn frames; needs the replay")

    idle = ~(moving["left"] | moving["right"])
    pauses, run = [], 0.
    for quiet, seconds in zip(idle[1:], dt[1:]):
        if quiet:
            run += seconds
        else:
            pauses.append(run)
            run = 0.
    pauses.append(run)
    still = (f"neither tip > {MOVING_MM_PER_S} mm/s, as in motion-tracking studies; includes the operator's "
             "thinking time and a still hand that holds a load")
    table.add("Idle", "Idle time (neither tip moves)", "s", ADAPTED, still, source="IDLE",
              take=number((dt * idle).sum(), 1))
    table.add("Idle", "Idle share", "fraction", ADAPTED, "idle / recorded",
              take=number((dt * idle).sum() / total) if total else None)
    table.add("Idle", f"Idle pauses of {IDLE_PAUSE_S:g} s or more; longest", "count; s", ADAPTED, "runs of idle samples",
              take=f"{sum(p >= IDLE_PAUSE_S for p in pauses)}; {max(pauses):.1f}")
    if have_power:
        rest = idle & ~(powered["left"] | powered["right"] | hands["left"]["holding"] | hands["right"]["holding"])
        table.add("Idle", "Still, unpowered and holding nothing", "s", ADAPTED, "idle and no hand powered or holding",
                  take=number((dt * rest).sum(), 1))
    return moved


def roles(series):
    """Which hand stands for the published suction and which for the aspirator: (suction, aspirator, exact, words)."""
    dt = weights(series)
    share, carried = {}, {}
    for slot in SLOTS:
        hand = series["hands"][slot]
        names = np.array(hand["instrument"])
        field = (dt * hand["inserted"]).sum()
        share[slot] = {kind: (dt * (hand["inserted"] & np.isin(names, group))).sum() / field if field else 0.
                       for kind, group in (("suction", SUCTIONS), ("aspirator", ASPIRATORS))}
        carried[slot] = "/".join(dict.fromkeys(n for n, i in zip(hand["instrument"], hand["inserted"]) if i)) or "none"
    suction, aspirator = SLOTS
    for a, b in (SLOTS, SLOTS[::-1]):
        if share[a]["suction"] > .5 or share[b]["aspirator"] > .5:
            suction, aspirator = a, b
            break
    exact = share[suction]["suction"] > .5 and share[aspirator]["aspirator"] > .5
    words = (f"suction role = {suction} hand ({carried[suction]}), aspirator role = {aspirator} hand "
             f"({carried[aspirator]})")
    return suction, aspirator, exact, words


def force_measures(table, series, moved):
    names = ("Maximum force applied", "Average force applied (zeros excluded)", "Sum of forces (impulse)",
             "Sum of force samples", "Force bandwidth (smallest to largest non-zero)",
             "Time above force levels " + "/".join(f"{x:g}" for x in FORCE_LEVELS_N) + " N",
             "Peak grip load on held tissue", "Efficiency index (share of time in contact)",
             "Coordination index", "Bimanual forces ratio", f"Time at the hand's {STOP_LIMIT_N:g} N stop limit")
    hands, dt = series["hands"], weights(series)
    if any(hands[s]["force"] is None or hands[s]["contact"] is None for s in SLOTS):
        for name in names:
            table.missing("Force", name, "", "force and contact are not in the take record; needs the replay",
                          source="NAJD")
        return
    how = ("magnitude of the engine's tissue reaction on the tool after each tick (the hand card's value); "
           "a model force, not a calibrated one")
    force = {s: hands[s]["force"] * hands[s]["contact"] for s in SLOTS}
    on = {s: force[s] > 0 for s in SLOTS}
    # A position-commanded hand blocked by a stiff body pushes at its cap; the operator set a place, not that force.
    near = .99 * STOP_LIMIT_N
    at_limit = {}
    for s in SLOTS:
        if hands[s].get("stop") is not None:
            at_limit[s] = on[s] & (hands[s]["stop"] >= near)
        else:
            at_limit[s] = np.zeros(len(dt), bool) if force[s].max() < near else None
    reached = any(v is not None and v.any() for v in at_limit.values())
    limit_note = (f"; includes ticks at the hand's {STOP_LIMIT_N:g} N stop limit, where it is blocked by a rigid contact: "
                  "not a force a hand chose (see the stop-limit row)") if reached else ""
    table.add("Force", names[0], "N", PUBLISHED, how + limit_note, source="NAJD",
              **per_hand(lambda s: number(force[s].max(), 4)))
    if all(v is not None for v in at_limit.values()):
        table.add("Force", f"Time at the hand's {STOP_LIMIT_N:g} N stop limit", "s", ADAPTED,
                  "blocked by a rigid contact at the cap of the position-commanded hand (at least 99% of it); "
                  "a contact stop, not an applied force", **per_hand(lambda s: number((dt * at_limit[s]).sum(), 1)))
    else:
        table.missing("Force", f"Time at the hand's {STOP_LIMIT_N:g} N stop limit", "s",
                      "these ticks do not separate a rigid stop from another contact")
    table.add("Force", names[1], "N", PUBLISHED, how + limit_note, source="NAJD",
              **per_hand(lambda s: number(mean_over(force[s], dt * on[s]), 4) if on[s].any() else None))
    table.add("Force", names[2], "N s", ADAPTED, "sum of samples x sample time, so the sampling rate drops out",
              source="NAJD", **per_hand(lambda s: number((force[s] * dt).sum(), 3)))
    table.add("Force", names[3], "N", ADAPTED,
              f"published as a plain sum at 50 Hz; here at {series['rateHz']:g} Hz", source="NAJD",
              **per_hand(lambda s: number(force[s].sum(), 1)))
    table.add("Force", names[4], "N", PUBLISHED, "range of non-zero forces", source="AZ",
              **per_hand(lambda s: f"{force[s][on[s]].min():.2g} to {force[s].max():.3g}" if on[s].any() else None))
    table.add("Force", names[5], "s", ADAPTED, "levels are ours; no published threshold was found", **per_hand(
        lambda s: " / ".join(f"{(dt * (force[s] > level)).sum():.1f}" for level in FORCE_LEVELS_N)))
    if all(hands[s].get("powered") is not None for s in SLOTS):
        table.add("Force", "Contact time while not powered", "s", ADAPTED,
                  "a tool touching or resting on tissue with no power or stroke",
                  **per_hand(lambda s: number((dt * (on[s] & ~hands[s]["powered"])).sum(), 1)))
    table.add("Force", names[6], "N", ADAPTED, "magnitude of the grip reaction (simulators of this family report "
              "tool force only)", **per_hand(lambda s: number(hands[s]["grip"].max(), 4)
                                             if hands[s]["holding"].any() else None))
    classes = series.get("classNames", [])
    if any(hands[s]["classes"] is None for s in SLOTS):
        table.missing("Force by what was touched", "Force by tissue class", "N",
                      "these ticks do not say what each tool touched; needs the replay")
        classes, groups_wanted = [], False
    else:
        groups_wanted = True
    flags = {s: (hands[s]["classes"] if groups_wanted else np.zeros(len(dt))).astype(np.int64) for s in SLOTS}
    tumour = 1 << classes.index("tumor") if "tumor" in classes else 0
    groups = [(name, {s: (flags[s] >> bit) & 1 != 0 for s in SLOTS}) for bit, name in enumerate(classes)]
    groups.append(("no tissue class (instrument or moved piece)", {s: flags[s] == 0 for s in SLOTS}))
    if tumour:
        groups.insert(0, ("normal tissue (no tumour under the tool)",
                          {s: (flags[s] != 0) & (flags[s] & tumour == 0) for s in SLOTS}))
    for label, selected in groups if groups_wanted else []:
        def touched(s):
            mask = on[s] & selected[s]
            if not mask.any():
                return None
            return (f"peak {force[s][mask].max():.3g} N, mean {mean_over(force[s], dt * mask):.3g} N, "
                    f"{(dt * mask).sum():.1f} s")
        row = per_hand(touched)
        if any(row.values()):
            table.add("Force by what was touched", label, "N, N, s", ADAPTED,
                      "a tick touching several classes counts under each; scalp and brain share `soft_tissue`", **row)
    table.add("Efficiency", names[7], "fraction", PUBLISHED,
              "time with force feedback > 0 / total time; published for the ultrasonic aspirator, here every hand",
              source="NAJD", **per_hand(lambda s: number((dt * on[s]).sum() / dt.sum()) if dt.sum() else None))

    suction, aspirator, exact, mapping = roles(series)
    status = PUBLISHED if exact else ADAPTED
    if not exact:
        mapping += "; not the published suction + ultrasonic aspirator pair"

    together = on["left"] & on["right"]
    base = (dt * on[suction]).sum()
    table.add("Bimanual", names[8], "fraction", status,
              f"time both instruments are in contact / time the suction is in contact; {mapping}", source="NAJD",
              take=number((dt * together).sum() / base) if base else None)
    alone = on[aspirator] & ~on[suction]
    pressing = mean_over(force[aspirator], dt * together) if together.any() else None
    by_itself = mean_over(force[aspirator], dt * alone) if alone.any() else None
    how = f"mean aspirator force while the suction also presses / while it does not; {mapping}"
    if pressing is None:
        how += "; no ratio: the two were never in contact together"
    elif by_itself is None:
        how += "; no ratio: the aspirator was never in contact without the suction"
    else:
        how += f"; {pressing:.3g} N over {by_itself:.3g} N"
        if by_itself < RATIO_FLOOR_N:
            how += f", so no ratio is given: the divisor is under {RATIO_FLOOR_N * 1000:g} mN"
    table.add("Bimanual", names[9], "ratio", status, how, source="NAJD",
              take=number(pressing / by_itself)
              if pressing is not None and by_itself is not None and by_itself >= RATIO_FLOOR_N else None)


def pieces(table, ledger, entered):
    """Tracked bodies at the end: what separated during the take, apart from what was loose before it."""
    group = "Unintended removal"
    names = ("Tracked pieces that separated during the take",
             "Tracked pieces unsupported before the take (not the operator's)")
    if entered is None:
        for name in names:
            table.missing(group, name, "mm3", "the engine's `entered` flag was not read (--endpoints or --replay); the "
                          "change in loose material above is UNCERTAIN: pieces loose before the take can appear in it")
        return
    unit, labels = float(ledger["sampleMm3"]), ledger["labels"]
    for name, started in zip(names, (False, True)):
        found = {}
        for body, detail in ledger["checkpoints"][-1].get("bodies", {}).items():
            if (int(body) in entered) != started:
                continue
            for state, by_label in detail.get("samplesByState", {}).items():
                for label, count in by_label.items():
                    key = (labels[str(label)], "outside the head" if state == "extractedOutside" else "still inside")
                    mm3, ids = found.get(key, (0., set()))
                    found[key] = mm3 + count * unit, ids | {body}
        text = ", ".join(f"{label} {mm3:.2f} in {len(ids)} piece(s) {where}"
                         for (label, where), (mm3, ids) in sorted(found.items()))
        table.add(group, name, "mm3", ADAPTED, "tracked bodies at the end, split by the engine's `entered` flag; "
                  "loose material that was never given a body is only in the detached-material row",
                  take=text or "none")


def ledger_measures(table, ledger, moved, target=False, entered=None):
    labels = {int(k): v for k, v in ledger["labels"].items()}
    first, last = ledger["checkpoints"][0], ledger["checkpoints"][-1]
    states = ledger["states"]
    unit = float(ledger["sampleMm3"])
    start_rows, end_rows = np.array(first["rows"]), np.array(last["rows"])
    delta = (end_rows - start_rows) * unit
    out = delta[states.index("extractedOutside")] + delta[states.index("aspiratedOut")]
    # Drill dust, punch bites and other cut material whose exit the ledger never observed is still gone.
    zero = np.zeros(delta.shape[1])
    cut = (np.array(last.get("clearedUnresolvedByLabel", zero)) - np.array(first.get("clearedUnresolvedByLabel",
                                                                                     zero))) * unit
    gone = out + cut
    lesion = [int(i) for i in ledger["lesionLabels"]]
    whole = float(np.array(ledger["originalSamples"])[lesion].sum()) * unit
    loose, unresolved = states.index("looseInside"), states.index("unresolved")
    note = ("ledger: tissue no longer in place (carried out, aspirated, or cut away) over the starting "
            "tumour-labelled volume; the source is 1 - residual / initial")
    if not ledger.get("digestMatches") or ledger.get("ticksWithDisagreements"):
        note += "; THE LEDGER DID NOT RECONCILE (digest or recount), treat its volumes as unverified"
    table.add("Resection", "Tumour percentage resected (whole starting lesion)", "%", ADAPTED, note, source="NAJD",
              take=number(100 * gone[lesion].sum() / whole, 3) if whole else None)
    table.add("Resection", "Tumour removed", "mm3", ADAPTED, f"of {whole:.0f} mm3 at the start",
              take=number(gone[lesion].sum(), 2))
    regions = last.get("regionsSamples", {}).get("target")
    if target and regions:
        def gone(point, uncertain):
            r = {k: float(np.sum(v)) for k, v in point["regionsSamples"]["target"].items()}
            return r["original"] - r["knownResidual"] - (r["uncertainSource"] if uncertain else 0.), r["original"]
        low, original = gone(last, True)
        high, _ = gone(last, False)
        low0, _ = gone(first, True)
        high0, _ = gone(first, False)
        table.add("Resection", "Declared target removed (confirmed to upper bound)", "%", ADAPTED,
                  "ledger --target; upper bound adds source whose fate is uncertain", source="NAJD",
                  take=f"{100 * (low - low0) / original:.2f} to {100 * (high - high0) / original:.2f}"
                  if original else None)
    else:
        table.missing("Resection", "Declared target removed", "%", "no target volume was given to the ledger")

    others = [i for i in range(1, len(out)) if i not in lesion and i in labels]
    brain = [i for i in others if any(w in labels[i].lower() for w in BRAIN)]
    vessels = [i for i in others if any(w in labels[i].lower() for w in VESSEL)]
    cover = [i for i in others if i not in brain and i not in vessels]
    for name, group, status, how in (
            ("Normal brain volume removed", brain, PUBLISHED, "cortex, white and deep matter, cerebellum, brainstem"),
            ("Vessel-labelled volume removed", vessels, ADAPTED, "the source has no vessel class"),
            ("Coverings removed (scalp to dura)", cover, ADAPTED,
             "needed for access; no plan says how much of it was intended")):
        removed = {labels[i]: round(float(gone[i]), 2) for i in group if abs(gone[i]) > 1e-9}
        table.add("Unintended removal", name, "mm3", status, how, source="NAJD" if status == PUBLISHED else None,
                  take=number(sum(gone[i] for i in group), 2))
        if removed:
            table.add("Unintended removal", name + ", by label", "mm3", ADAPTED, "carried out, aspirated or cut away",
                      take=", ".join(f"{k} {v:g}" for k, v in removed.items()))
    unseen = {labels[i]: round(float(cut[i]), 2) for i in labels if i < len(cut) and abs(cut[i]) > 1e-9}
    table.add("Unintended removal", "Of all removal: cut away with no observed exit", "mm3", ADAPTED,
              "drilled, bitten or cut samples the ledger could not follow out; included in the volumes above",
              take=", ".join(f"{k} {v:g}" for k, v in unseen.items()) or "none")
    for state, name, how in ((loose, "Detached material still inside", "loose pieces"),
                             (unresolved, "Material whose fate the ledger cannot resolve", "unresolved")):
        table.add("Unintended removal", name + " (start; end)", "mm3", ADAPTED,
                  f"{how}, by the ledger's own counts; the start value is not the operator's, and the change still "
                  "includes start pieces the ledger had counted as attached (see the two piece rows); tissue that "
                  "separates without becoming a tracked body counts as attached",
                  take=f"{start_rows[state].sum() * unit:.2f}; {end_rows[state].sum() * unit:.2f}")

    pieces(table, ledger, entered)

    removed_all = float(gone[1:].sum())
    minutes = sum(p["activeMinutes"] for p in ledger.get("phaseRemovalRates", []))
    table.add("Efficiency", "Volume removed (all tissue)", "mm3", ADAPTED, "carried out, aspirated or cut away",
              take=number(removed_all, 2))
    table.add("Efficiency", "Ledger's active time", "min", ADAPTED, ledger.get("activityRule", "ledger rule"),
              take=number(minutes, 2))
    table.add("Efficiency", "Volume removed per active minute", "mm3/min", ADAPTED, "all tissue / ledger active time",
              take=number(removed_all / minutes, 2) if minutes else None)
    table.add("Efficiency", "Tumour removed per active minute", "mm3/min", ADAPTED, "tumour / ledger active time",
              take=number(gone[lesion].sum() / minutes, 2) if minutes else None)
    if moved:
        metres = sum(moved[s][0].sum() for s in SLOTS) / 1000
        table.add("Efficiency", "Volume removed per metre of tip travel", "mm3/m", ADAPTED,
                  "all tissue / both tips' path", take=number(removed_all / metres, 1) if metres else None)


def endpoint_measures(table, ends):
    for name, unit in (("Tumour percentage resected (whole starting lesion)", "%"),
                       ("Declared target removed", "%"), ("Volume removed per active minute", "mm3/min")):
        table.missing("Resection", name, unit, "needs the ledger's replay (what left the head is not in the counters)",
                      source="NAJD")
    if ends is None:
        table.missing("Unintended removal", "Volume removed by tissue", "mm3",
                      "needs --endpoints, or the ledger's replay", source="NAJD")
        return
    removed = {ends["labels"][k]: v * ends["sampleMm3"] for k, v in ends["removedSamples"].items() if v}
    table.add("Unintended removal", "Volume taken out of the tissue grid, by label", "mm3", ADAPTED,
              "final minus starting native counters: cut or aspirated samples; says nothing of where a detached "
              "piece went", take=", ".join(f"{k} {v:.1f}" for k, v in removed.items()) or "none")
    for name, words, status in (("Normal brain taken out of the grid", BRAIN, ADAPTED),
                                ("Tumour taken out of the grid", LESION, ADAPTED)):
        table.add("Unintended removal" if words == BRAIN else "Resection", name, "mm3", status,
                  "from the same counters", source="NAJD",
                  take=number(sum(v for k, v in removed.items() if any(w in k.lower() for w in words)), 2))


def blood_measures(table, fluid):
    name = "Blood loss"
    if fluid is None:
        table.missing("Blood", name, "mm3", "the fluid record was not read; needs --endpoints or the replay",
                      source="NAJD")
        return
    if fluid.get("bledMm3") is None:
        table.missing("Blood", name, "mm3", "this world carries no fluid state", UNMODELLED, "NAJD")
    elif fluid["bledMm3"] == 0 and not fluid.get("wounds"):
        table.missing("Blood", name, "mm3",
                      f"no wound opened on any of {fluid.get('segments', 0)} modelled vessel segments, and cut scalp, "
                      "bone, dura and brain never bleed in this model: this is not a measured zero", UNMODELLED, "NAJD")
    else:
        table.add("Blood", name, "mm3", ADAPTED,
                  "bleeding from modelled vessel wounds only; tissue oozing is not modelled", source="NAJD",
                  take=number(fluid["bledMm3"], 2))
    table.add("Blood", "Vessel wounds opened", "count", ADAPTED, "native fluid wounds",
              take=fluid.get("wounds"))


def percentiles(values):
    if not values:
        return None
    return f"{np.percentile(values, 50):.0f} / {np.percentile(values, 95):.0f} / {max(values):.0f} (n {len(values)})"


def responsiveness(table, meta, rates, inputs, counts=None):
    group = "Responsiveness"
    log = Counter(c["command"] for _, _, c in meta.get("log", []))
    admission = meta.get("inputAdmission") or {}
    stats = meta.get("stats") or {}
    table.add(group, "Operator commands recorded", "count", ADAPTED, "native recording log, the stop excluded",
              take=sum(n for k, n in log.items() if k != "stop"))
    strokes = Counter(c["goal"]["slot"] for _, _, c in meta.get("log", [])
                      if c["command"] == "setGoal" and c["goal"].get("kind") == "apply")
    table.add(group, "Apply strokes commanded", "count", ADAPTED, "native recording log",
              left=strokes["left"], right=strokes["right"])
    for key, name in (("refusedBehind", "Commands refused because the simulation was behind"),
                      ("acceptedBehind", "Messages accepted while the simulation was behind")):
        if key in admission:
            table.add(group, name, "count", ADAPTED, f"runner admission, limit {admission.get('refuseTicks')} ticks",
                      take=admission[key])
        else:
            table.missing(group, name, "count", "no admission counters in the recording")
    if stats.get("simSeconds"):
        table.add(group, "Wall time / simulated time", "ratio", ADAPTED, "runner statistics",
                  take=number(stats["wallSeconds"] / stats["simSeconds"]))
        table.add(group, "Tick time p50 / p95 / max; ticks overrun", "ms; count", ADAPTED,
                  "runner statistics on the recording machine",
                  take=f"{stats['tickMs']['p50']:.1f} / {stats['tickMs']['p95']:.1f} / {stats['tickMs']['max']:.0f}; "
                       f"{stats.get('overruns')}")
        table.add(group, "Largest backlog", "ticks", ADAPTED, "runner statistics", take=stats.get("maxBehindTicks"))
    warn = admission.get("warnTicks")
    if rates and warn is not None and len(rates) > 1:
        behind = sum(max(0., b["at"] - a["at"]) for a, b in zip(rates, rates[1:]) if b.get("behindTicks", 0) > warn)
        table.add(group, "Time 'Simulation behind'", "s", ADAPTED,
                  f"wall time of the rate samples more than {warn} ticks behind (sampled, so approximate)",
                  take=number(behind / 1000, 1))
    else:
        table.missing(group, "Time 'Simulation behind'", "s", "no rate samples in the session trace")
    for key, name in (("fieldOrCardMs", "Input to card or field change"), ("firstVisibleMs", "Input to first visible")):
        values = [row[key] for row in inputs or [] if row.get(key) is not None]
        if values:
            table.add(group, name + " p50 / p95 / max", "ms", ADAPTED,
                      "the app's own response clocks (wall), answered inputs only", take=percentiles(values))
        else:
            table.missing(group, name, "ms", "no response clocks in the session trace")
    if inputs:
        classes = Counter(row.get("responseClassification") for row in inputs)
        table.add(group, "Inputs by outcome", "count", ADAPTED, "the app's own classification",
                  take=", ".join(f"{k} {v}" for k, v in classes.most_common()))
    if counts is not None:
        table.add(group, "Goals the engine refused or stopped, by reason", "count", ADAPTED,
                  "goal events of the replayed ticks", take=", ".join(f"{k} {v}" for k, v in counts.items()) or "none")


# ---------------------------------------------------------------- native modes

def engine(source, take):
    """Load the physics library of ``source`` under the take's own declarations."""
    receipt = take / "receipt.txt"
    declared = {}
    if receipt.is_file():
        for line in receipt.read_text(errors="replace").splitlines():
            found = re.match(r"(RESECTIONLAB_NATIVE_\w+)=(.*)$", line)
            if found and found[1] != "RESECTIONLAB_NATIVE_RECORD_DIR":
                declared[found[1]] = found[2]
    # The recorded digest, checked below, is what qualifies an older library for reading.
    os.environ.setdefault("RESECTIONLAB_PHYSICS_STALE_SOURCES", "1")
    sys.path.insert(0, str(Path(source).resolve()))
    from resectionlab import physics_world
    native = physics_world.module()
    if native is None:
        raise ValueError(f"native world unavailable: {physics_world.unavailable_reason()}")
    if not hasattr(native.Scene, "profile_digest"):
        # Older libraries read these at scene creation. Use only the
        # archived take's declarations, never the launcher's law switches.
        for key in tuple(os.environ):
            if key.startswith("RESECTIONLAB_NATIVE_") or key == "RESECTIONLAB_FLUID_REVISIONS":
                os.environ.pop(key)
        os.environ.update(declared)
    return native, declared


def fluid_of(world, before=None):
    if world.fluid is None:
        return {"bledMm3": None, "wounds": 0, "segments": 0}
    bled = world.fluid.ledger()["bled"]["blood"]
    return {"bledMm3": bled - (before or 0.), "wounds": len(world.fluid.wounds()), "segments": len(world.fluid.segments())}


def entered_bodies(world):
    """Bodies that began the take already unsupported (the engine's `entered` flag): not torn by the operator."""
    if world.attach is None:
        return []
    return sorted({int(r["body"]) for r in world.attach.detachments() if r["entered"]})


def endpoints(take, source):
    native, _ = engine(source, take)
    folder = recording_of(take)
    meta = json.loads((folder / "recording.json").read_text())
    with (folder / "scene.pkl").open("rb") as stream:
        inputs = pickle.load(stream)  # Trusted local native recording only.
    sys.path.insert(0, str(SCRIPTS))
    import sandbox_material_ledger as material
    world = native.World(material.recording_scene(native, inputs, meta), meta["hands"], float(meta["rateHz"]))
    affine = np.asarray(inputs[1], float)
    names = {int(e["id"]): e["name"] for e in inputs[2]}
    seen = []
    for name in ("baseline", "final"):
        world.restore((folder / f"{name}.bin").read_bytes())
        fluid = fluid_of(world)
        seen.append((Counter(dict(world.grid.removed_by_label())), fluid))
    (start, wet0), (end, wet1) = seen
    if world.digest() != meta["finalDigest"]:
        raise ValueError("the restored final state does not have the recorded digest")
    end.subtract(start)
    if wet1["bledMm3"] is not None:
        wet1["bledMm3"] -= wet0["bledMm3"] or 0.
    return {"labels": names, "removedSamples": dict(end), "fluid": wet1, "entered": entered_bodies(world),
            "sampleMm3": abs(float(np.linalg.det(affine[:3, :3]))) / 64}


class Sampler:
    """Both hands after every tick of a replay, read only."""

    def __init__(self, world):
        self.world = world
        self.bled_before = fluid_of(world)["bledMm3"]
        self.rows = {slot: {k: [] for k in ("position", "inserted", "active", "instrument", "holding",
                                            "contact", "force", "grip", "classes", "powered")}
                     for slot in SLOTS}
        for rows in self.rows.values():
            rows["stop"] = []
        self.goals = Counter()
        self.sample(world.hands())

    def sample(self, hands, result=None):
        stroking = {o["slot"] for o in (result or {}).get("outcomes", [])
                    if o["operation"] == "apply" and o["status"] != "refused"}
        for hand in hands:
            row = self.rows[hand["slot"]]
            for key in ("position", "inserted", "active", "instrument", "contact"):
                row[key].append(hand[key])
            row["holding"].append(hand["holding"] is not None)
            row["powered"].append(hand["active"] or hand["slot"] in stroking)
            row["force"].append(hand["tissueReactionN"])
            row["stop"].append(hand["stopForceN"])
            row["grip"].append(math.hypot(*hand["reactionN"]))
            row["classes"].append(self.world.contact.hand(hand["slot"])["classes"]
                                  if self.world.contact is not None and hand["contact"] else 0)
        for event in (result or {}).get("goalEvents", []):
            if event["reason"] and event["status"] != "done":
                self.goals[f"{event['status']} {event['reason']}"] += 1

    def series(self, rate, **meta):
        count = len(self.rows["left"]["active"])
        return {"source": "every native tick", "rateHz": rate, "t": np.arange(count) / rate,
                "classNames": list(self.world.grid.material_classes),
                "hands": {slot: {k: (v if k == "instrument" else np.asarray(v)) for k, v in rows.items()}
                          for slot, rows in self.rows.items()},
                "meta": {"goals": dict(self.goals), "fluid": fluid_of(self.world, self.bled_before), **meta}}


def replay(take, source, out, with_ledger=True, target=None, workers=4):
    """One native replay to the recorded digest. With the ledger, the ledger's own loop runs and is only watched."""
    native, declared = engine(source, take)
    folder = recording_of(take)
    meta = json.loads((folder / "recording.json").read_text())
    rate, end = float(meta["rateHz"]), int(meta["revision"])
    sys.path.insert(0, str(SCRIPTS))
    import sandbox_material_ledger as material
    if "simulationProfile" in meta:
        declared = meta["simulationProfile"]["values"]
    if with_ledger:
        seen = {}

        class Watched(material.Ledger):
            def __init__(self, world, *rest, **options):
                super().__init__(world, *rest, **options)
                seen["sampler"] = Sampler(world)

            def update(self, world, result, publication, hands):
                super().update(world, result, publication, hands)
                seen["sampler"].sample(hands, result)

        ledger = material.Ledger
        try:
            material.Ledger = Watched
            material.run(argparse.Namespace(recording=folder, out=out / "ledger", phase=[], every_tick=False,
                                            workers=workers, lesion_label=None, head=None, target=target,
                                            residual=None, inside_rule=1))
        finally:
            material.Ledger = ledger
        sampler = seen["sampler"]
    else:
        with (folder / "scene.pkl").open("rb") as stream:
            inputs = pickle.load(stream)  # Trusted local native recording only.
        world = native.World(material.recording_scene(native, inputs, meta), meta["hands"], rate)
        world.restore((folder / "baseline.bin").read_bytes())
        if world.soft is not None:
            world.soft.set_parameters({"workers": workers})
        sampler = Sampler(world)
        log = {}
        for tick, seq, command in meta["log"]:
            log.setdefault(int(tick), []).append((seq, command))
        # A final stop can leave cancellations at revision end. Apply
        # them at that boundary without counting a fictitious extra tick.
        for tick in range(end + 1):
            for seq, command in log.get(tick, ()):
                if command["command"] == "setGoal":
                    world.set_goal(command["goal"], seq)
                elif command["command"] == "cancelGoal":
                    world.cancel_goal(command["slot"], seq, command.get("reason", ""))
                elif command["command"] == "stop" and tick != end:
                    raise ValueError("recorded stop precedes the final revision")
                elif command["command"] not in ("start", "stop", "pause", "resume"):
                    raise ValueError(f"cannot replay control {command['command']}")
            if tick == end:
                break
            result, _ = world.tick_timed(None, tick + 1, False)
            sampler.sample(world.hands(), result)
    if sampler.world.digest() != meta["finalDigest"]:
        raise ValueError("the replay did not reach the recorded digest; no tick measure was saved")
    save_ticks(out / "ticks.npz",
               sampler.series(rate, declarations=declared, entered=entered_bodies(sampler.world)))


# ---------------------------------------------------------------- report

def cell(value):
    return "—" if value is None else str(value).replace("|", "/")


def markdown(report):
    lines = [f"# Scores: {report['take']}", "",
             f"Poses: {report['poseSource']}. Volumes: {report['volumeSource']}.",
             "Model forces, volumes and times of a research prototype; no published benchmark or clinical "
             "meaning applies. A dash is unknown or not defined here, never zero.", "",
             "| Measure | Unit | Left | Right | Take | Status |", "|---|---|---|---|---|---|"]
    group = None
    missing = []
    for row in report["measures"]:
        if row["status"] in (UNAVAILABLE, UNMODELLED):
            missing.append(row)
            continue
        if row["group"] != group:
            group = row["group"]
            lines.append(f"| **{group}** | | | | | |")
        status = row["status"] + (f" [{row['source']}]" if row["source"] else "")
        lines.append(f"| {row['name']} | {row['unit']} | {cell(row['left'])} | {cell(row['right'])} | "
                     f"{cell(row['take'])} | {status} |")
    if missing:
        lines += ["", "## Not scored", "", "| Measure | Status | Why |", "|---|---|---|"]
        lines += [f"| {r['name']} | {r['status']} | {r['how']} |" for r in missing]
    lines += ["", "## How each was computed", ""]
    lines += [f"- {r['name']}: {r['how']}" for r in report["measures"] if r not in missing]
    lines += ["", "## Sources", ""] + [f"- [{k}] {v}" for k, v in SOURCES.items()]
    return "\n".join(lines) + "\n"


def score(name, meta=None, series=None, ledger=None, ends=None, rates=None, inputs=None, target=False):
    table = Table()
    moved = None
    if series is None:
        for label in ("Tip path length", "Bimanual coordination", "Idle time"):
            table.missing("Travel", label, "", "no tip poses: no drawn frames and no replay")
    else:
        moved = motion_measures(table, series)
        force_measures(table, series, moved)
    goals = (series or {}).get("meta", {}).get("goals")
    fluid = (series or {}).get("meta", {}).get("fluid") or (ends or {}).get("fluid")
    if ledger is not None:
        entered = (series or {}).get("meta", {}).get("entered", (ends or {}).get("entered"))
        ledger_measures(table, ledger, moved, target, entered)
    else:
        endpoint_measures(table, ends)
    blood_measures(table, fluid)
    responsiveness(table, meta or {}, rates, inputs, goals)
    volumes = ("material ledger (exact replay)" if ledger is not None and ledger.get("digestMatches") else
               "material ledger, digest NOT matched" if ledger is not None else
               "saved end states only" if ends is not None else "none")
    return {"schema": "resectionlab.sandbox-take-scores.v1", "take": name,
            "poseSource": series["source"] if series else "none", "volumeSource": volumes,
            "thresholds": {"movingMmPerS": MOVING_MM_PER_S, "forceLevelsN": FORCE_LEVELS_N,
                           "idlePauseS": IDLE_PAUSE_S, "stopLimitN": STOP_LIMIT_N,
                           "ratioFloorN": RATIO_FLOOR_N},
            "sources": SOURCES, "measures": table.rows}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("take", type=Path, help="folder holding rec/ and movie/")
    parser.add_argument("--out", type=Path, required=True, help="where scores.json and scores.md go")
    mode = parser.add_mutually_exclusive_group()  # either may be given with --ledger
    mode.add_argument("--replay", action="store_true", help="one native replay: every-tick hands, and the ledger unless --ledger")
    mode.add_argument("--endpoints", action="store_true", help="restore the two saved states only")
    parser.add_argument("--engine", type=Path, help="src/ folder whose native library replays this take")
    parser.add_argument("--ledger", type=Path, help="ledger.json of an earlier ledger run on this take")
    parser.add_argument("--ticks", type=Path, help="ticks.npz of an earlier --replay")
    parser.add_argument("--hands", type=Path, help="hands.jsonl a take's own score replay wrote (every tick)")
    parser.add_argument("--target", type=Path, help="target mask for the ledger (NIfTI or NPZ, RAS mm)")
    args = parser.parse_args(argv)
    if (args.replay or args.endpoints) and not args.engine:
        parser.error("--replay and --endpoints need --engine")
    try:
        take, out = args.take.resolve(), args.out
        out.mkdir(parents=True, exist_ok=True)
        folder = recording_of(take)
        meta = json.loads((folder / "recording.json").read_text())
        ends = None
        if args.replay:
            replay(take, args.engine, out, args.ledger is None, args.target)
            args.ticks, args.ledger = out / "ticks.npz", args.ledger or out / "ledger" / "ledger.json"
        elif args.endpoints:
            ends = endpoints(take, args.engine)
        ledger = json.loads(args.ledger.read_text()) if args.ledger else None
        if ledger and ledger.get("recordedDigest") != meta["finalDigest"]:
            raise ValueError("that ledger belongs to another recording")
        trace = movie_of(take) / "session-trace.json"
        series, rates, inputs = None, None, None
        if args.ticks:
            series = load_ticks(args.ticks)
        elif args.hands:
            series = series_from_hands(args.hands, meta["rateHz"])
        if trace.is_file():
            if series is None:
                series = series_from_frames(stream_rows(trace, "completed"), meta["rateHz"], meta.get("episodeId"))
            rates = [r for r in stream_rows(trace, "rates") if isinstance(r, dict) and "behindTicks" in r]
            inputs = [r for r in stream_rows(trace, "inputs")
                      if isinstance(r, dict) and "responseClassification" in r]
        report = score(str(take), meta, series, ledger, ends, rates, inputs, target=bool(args.ledger))
        report["inputs"] = {"recording": str(folder), "finalDigest": meta["finalDigest"],
                            "ledger": str(args.ledger) if args.ledger else None,
                            "ticks": str(args.ticks) if args.ticks else None,
                            "hands": str(args.hands) if args.hands else None,
                            "engine": str(args.engine) if args.engine else None,
                            "endpoints": ends}
        (out / "scores.json").write_text(json.dumps(report, indent=1) + "\n")
        (out / "scores.md").write_text(markdown(report))
        print(f"{out / 'scores.md'}: {len(report['measures'])} measures, poses from {report['poseSource']}, "
              f"volumes from {report['volumeSource']}")
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(1, f"{exc}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
