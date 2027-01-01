"""Camera-independent control and transport for the local Sandbox sockets."""
from contextlib import ExitStack
import json
from math import isfinite
import select
import socket
import time

from .adapter import Adapter, LOSS_MS, SLOTS
from .frames import FrameLog, encoder
from .hands import resting_pen
from .measurements import Measurements
from .preview import Preview
from .record import Recording
from .replay import Replay


def epoch_ms():
    return time.time_ns() / 1e6


def encode(row):
    return (json.dumps(row, allow_nan=False, separators=(",", ":")) + "\n").encode()


class Writers:
    """At most one outstanding receipt per slot. Disconnect on any bad reply."""
    def __init__(self, directory):
        self.directory = directory
        self.sockets = {}
        self.round_trips = None
        self.recording = None

    def close(self):
        for sock in self.sockets.values():
            sock.close()
        self.sockets.clear()

    def send(self, slot, row):
        try:
            if not -1 <= epoch_ms() - row["epochMs"] <= 120:
                raise ValueError("Stale hand sample")
            if slot not in self.sockets:
                sock = self.sockets[slot] = socket.socket(socket.AF_UNIX)
                sock.settimeout(.045)
                sock.connect(str(self.directory / f"{slot}.sock"))
            sock = self.sockets[slot]
            if not -1 <= epoch_ms() - row["epochMs"] <= 120:
                raise ValueError("Stale hand sample")
            start = time.perf_counter()
            sock.sendall(encode(row))
            if self.recording:
                self.recording.emitted(slot, row)
            data = b""
            while not data.endswith(b"\n"):
                part = sock.recv(1024)
                if not part or len(data) + len(part) > 1024:
                    raise ValueError("Missing hand receipt")
                data += part
            reply = json.loads(data)
            if (not isinstance(reply, dict) or reply.get("seq") != row["seq"]
                    or not isinstance(reply.get("status"), str)):
                raise ValueError("Invalid hand receipt")
            if self.round_trips is not None:
                self.round_trips.append((time.perf_counter() - start) * 1000)
            if self.recording and (row["kind"] != "take" or reply["status"] == "anchored"):
                self.recording.append(slot, row)
            return reply["status"]
        except (OSError, ValueError):
            if slot in self.sockets:
                self.sockets.pop(slot).close()
            return "unavailable"


def validate(command):
    if not isinstance(command, dict):
        raise ValueError("Expected a Hands command")
    kind = command.get("kind")
    fields = {"kind"}
    if kind == "camera" and isinstance(command.get("name"), str) and command["name"]:
        fields.add("name")
    elif kind == "calibrate" and command.get("step") in ("intrinsics", "desk", "tips", "volume", "check"):
        fields.add("step")
    elif kind in ("singlePen", "addPen"):
        pass
    elif kind == "scale" and type(command.get("scale")) in (int, float) and 1 <= command["scale"] <= 5:
        fields.add("scale")
    elif kind in ("record", "replay", "clutch", "apply") and type(command.get("enabled")) is bool:
        fields.add("enabled")
    elif kind == "action" and command.get("action") in ("take", "release", "extract"):
        fields.add("action")
    elif kind == "jaw" and (command.get("maxMm") is None or
                             (type(command["maxMm"]) in (int, float)
                              and isfinite(command["maxMm"]) and 0 < command["maxMm"] <= 12)):
        fields.add("maxMm")
    else:
        raise ValueError("Invalid Hands command")
    if kind in ("apply", "action", "jaw"):
        fields.add("slot")
        if command.get("slot") not in SLOTS:
            raise ValueError("Invalid hand")
    if command.keys() != fields:
        raise ValueError("Unexpected Hands command fields")


class Service:
    def __init__(self, options, cameras, open_camera, vision, stereo_vision=None):
        self.options = options
        self.cameras, self.open_camera, self.vision_factory = cameras, open_camera, vision
        self.stereo_factory = stereo_vision
        self.second_name = getattr(options, "second_camera", None)
        self.measurements = Measurements(getattr(options, "measurements", None))
        self.resources = ExitStack()
        self.preview = Preview(options.sockets)
        self.names = []
        self.last_discovery = 0
        self.directory = options.output / "recordings"
        self.writers = Writers(options.sockets)
        if self.measurements.file:
            self.writers.round_trips = []
        self.adapter = Adapter(self._send, steering_revision=options.steering_revision)
        self.replay = None
        self.record_at_start = getattr(options, "record_at_start", False)
        self.journal = None     # with --record-frames: every input of this session's decisions
        self.camera = self.secondary = self.vision = None
        self.calibration = dict(step="camera", state="ready", message="Choose a camera.")
        self.hands, self.pens = [], {}
        self.last_frame = self.fps = self.inference_ms = self.last_status = 0
        self.error = None

    def now(self):
        now = epoch_ms()
        return self.journal.clock(now) if self.journal else now

    def _send(self, slot, row):
        status = self.writers.send(slot, row)
        if self.journal:
            self.journal.sent(slot, row, status)
        return status

    def _close_camera(self):
        self.preview.close()
        try:
            self.resources.close()
        finally:
            self.camera = self.secondary = self.vision = None
            self.hands, self.pens = [], {}
            self.last_frame = self.fps = self.inference_ms = 0

    def _open_camera(self, name):
        if self.second_name is not None:
            if not self.second_name.strip() or name == self.second_name:
                raise ValueError("Choose a primary camera distinct from the second camera.")
            if not self.stereo_factory:
                raise ValueError("Stereo vision is unavailable.")
        size = (self.options.width, self.options.height)
        self.camera = self.open_camera(name, size=size, fps=self.options.fps)
        self.resources.callback(self.camera.close)
        if self.second_name:
            self.secondary = self.open_camera(self.second_name, size=size, fps=self.options.fps)
            self.resources.callback(self.secondary.close)
            if self.camera.serial == self.secondary.serial:
                raise ValueError("Stereo requires two distinct cameras.")
            if self.camera.size != self.secondary.size or self.camera.fps != self.secondary.fps:
                raise ValueError("Stereo cameras must use matching resolutions and frame rates.")
            self.vision = self.stereo_factory(self.options.output, self.camera, self.secondary,
                                              self.options.model, self.options.backend)
        else:
            self.vision = self.vision_factory(self.options.output, self.camera,
                                              self.options.model, self.options.backend)
        self.resources.callback(self.vision.close)
        self.calibration = self.vision.calibration

    def _forget_wrist(self):
        tie = getattr(self.vision, "tie", None)
        if tie is not None:
            tie.clear()

    def _stop(self, now):
        self._forget_wrist()
        try:
            self.adapter.stop(now)
        finally:
            self.writers.close()
            self.replay = None
            if self.writers.recording:
                self.writers.recording.close()
                self.writers.recording = None
            if self.journal:
                journal, self.journal = self.journal, None
                journal.close()

    def close(self):
        try:
            try:
                self._stop(epoch_ms())
            finally:
                self._close_camera()
        finally:
            self.measurements.close()

    def ready(self):
        return self.calibration["step"] == "check" and self.calibration["state"] == "passed"

    def control(self, cmd, now):
        validate(cmd)
        if self.journal:
            self.journal.command(cmd, now)
        kind = cmd["kind"]
        if kind in ("clutch", "apply", "action", "singlePen", "addPen", "jaw", "scale", "record"):
            self._forget_wrist()
        if kind == "clutch":
            self.adapter.clutch(cmd["enabled"], now)
            if cmd["enabled"] and self.replay:
                self._stop(now)
        elif kind == "jaw":
            self.adapter.set_jaw(cmd["slot"], cmd["maxMm"], now)
        elif kind == "camera":
            self._stop(now)
            self._close_camera()
            try:
                self._open_camera(cmd["name"])
            except Exception as exc:
                self._close_camera()
                self.calibration = dict(step="camera", state="failed", message=str(exc))
                raise
        elif kind == "calibrate":
            if not self.vision:
                raise ValueError("Choose a camera first")
            self._stop(now)
            self.pens = {}
            self.vision.calibrate(cmd["step"])
            self.calibration = self.vision.calibration
        elif kind == "addPen":
            if not self.vision or self.replay or self.writers.recording:
                raise ValueError("Choose a camera and finish recording or replay before adding Pen B.")
            self._stop(now)
            self.pens = {}
            self.vision.setup.add_pen()
            self.calibration = self.vision.calibration
        elif kind == "singlePen":
            if not self.vision:
                raise ValueError("Choose a camera first")
            self.vision.setup.single_pen()
            self.calibration = self.vision.calibration
            self.preview.close()
        elif kind == "scale":
            if self.replay:
                raise ValueError("Finish replay before changing scale")
            self.adapter.set_scale(cmd["scale"], now)
        elif kind == "record":
            if cmd["enabled"] and not self.writers.recording:
                if not self.ready() or self.adapter.clutched or self.replay:
                    raise ValueError("Finish calibration and enable Hands to record")
                self.adapter.stop(now)
                frames = self.options.record_frames
                if frames:
                    encoder()    # refuse before anything is written
                self.writers.recording = Recording(self.directory, frames and self.secondary is not None)
                if frames and not self.secondary:
                    name = self.writers.recording.path.stem
                    FrameLog((self.directory if frames is True else frames) / name, self)
            elif not cmd["enabled"] and self.writers.recording:
                self._stop(now)
        elif kind == "replay":
            if cmd["enabled"] and not self.replay:
                if self.writers.recording or self.adapter.clutched:
                    raise ValueError("Stop recording and enable Hands to replay")
                self._stop(now)
                self.replay = Replay(self.directory)
            elif not cmd["enabled"] and self.replay:
                self._stop(now)
        elif not self.replay:
            if kind == "apply":
                self.adapter.apply(cmd["slot"], cmd["enabled"], now)
            elif kind == "action":
                self.adapter.action(cmd["slot"], cmd["action"], now)
        self.error = None

    def _process(self, at, bgr, publish=None):
        start = time.perf_counter()
        delivered = None

        def offer(pens, tips):
            nonlocal delivered
            if self.replay or not self.ready():
                return
            self.adapter.markers_resolved(at, tips, self.now(), self.calibration.get("center"))
            now = self.now()
            if self.adapter.can_continue(at, pens, now) and self.vision.tie.current(now):
                delivered = pens, now
                self.adapter.frame(at, pens, now, center=self.calibration.get("center"))

        if not self.secondary and hasattr(self.vision, "process_live"):
            result = self.vision.process_live(at, bgr, offer)
            if delivered:
                # Revoke immediately on new evidence. Never acquire the
                # other wrist or send a second pose from this capture.
                pens, sent = delivered
                slot, tip = next(iter(pens.items()))
                result.update(penAgeAtAdapterMs=sent-at, earlyPen=True)
                if result["pens"].get(slot, {}).get("pen") != tip["pen"]:
                    self.adapter.stop(self.now())
                    self._forget_wrist()
                    result["pens"] = {}
            elif result.get("retainedPen"):
                now = self.now()
                if not self.vision.tie.current(now) or not self.adapter.can_continue(at, result["pens"], now):
                    result["pens"] = {}
                    self._forget_wrist()
        else:
            result = self.vision.process(at, bgr)
        if self.replay or self.writers.recording:
            self.preview.close()
        else:
            self.preview.update(at, bgr.first_bgr if self.secondary else bgr, self.vision)
        self.inference_ms = (time.perf_counter() - start) * 1000
        if self.last_frame and at > self.last_frame:
            self.fps = 1000 / (at - self.last_frame)
        self.last_frame = at
        self.calibration = result["calibration"]
        self.hands = result["hands"]
        self.pens = result["pens"] if self.ready() else {}
        recording = self.writers.recording
        if recording and recording.frames:
            recording.frame(at, bgr.first_bgr)
            recording.frame(*bgr.before, second=True)
            recording.frame(*bgr.after, second=True)
        now = self.now()
        # Deliver the measured cursor with its acquisition timestamp before the tool
        # socket has to wait for an engine receipt. Prioritize loss handling
        # if either active stream is missing. Recheck age after telemetry I/O.
        center = self.calibration.get("center")
        published = (publish is not None and self.pens and not self.replay and 0 <= now - at <= LOSS_MS
                     and all(h.sent is None or (self.pens.get(slot, {}).get("pen") == h.pen
                             and not resting_pen(self.pens[slot], center))
                             for slot, h in self.adapter.hands.items()))
        if published:
            publish(self.status(at))
            now = self.now()
        if not self.replay and not delivered:
            if result.get("retainedPen") and not self.vision.tie.current(now):
                self.pens = result["pens"] = {}
            # processedMs includes synchronous socket receipts. Capture the
            # age actually checked for motion before waiting for the page.
            if self.pens and not self.adapter.clutched:
                result["penAgeAtAdapterMs"] = now - at
            self.adapter.frame(at, self.pens, now, hands=self.hands, center=center)
        # Drain only after the adapter has received the desktop receipts.
        if self.writers.round_trips is not None:
            result["socketRoundTripMs"], self.writers.round_trips = self.writers.round_trips, []
        result["recording"] = recording is not None
        self.measurements.observe(at, self.inference_ms, result)
        if now - at > LOSS_MS:
            self.hands, self.pens = [], {}
            self.fps = self.last_frame = 0
            return self.status(now)
        return None if published else self.status(at)

    def status(self, now):
        self.last_status = now
        if now - self.last_discovery >= 2000:
            self.names = [name for name in self.cameras() if name != self.second_name]
            self.last_discovery = now
        return dict(v=1, epochMs=now, cameras=self.names, camera=self.camera.name if self.camera else None,
                    fps=self.fps, inferenceMs=self.inference_ms, hands=self.hands, pens=self.pens,
                    calibration=self.calibration, scale=self.adapter.scale,
                    recording=self.writers.recording is not None, replaying=self.replay is not None,
                    **({"error": self.error} if self.error else {}))

    def tick(self, publish=None):
        try:
            return self._tick(publish)
        except Exception as exc:
            try:
                self._stop(self.now())
            finally:
                self._close_camera()
            self.error = str(exc)
            self.calibration = dict(step="camera", state="failed", message=self.error)
            return self.status(self.now())

    def _tick(self, publish):
        now = self.now()
        if self.replay:
            try:
                complete = self.replay.advance(now, self.writers.send, self.adapter.jaws)
            except ValueError as exc:
                self.error = str(exc)
                complete = True
            if complete:
                self._stop(now)
                self.last_status = 0
        # The desktop cannot pick a place during a recording, so begin once a tool first answers the pen.
        if self.record_at_start and any(h.sent is not None for h in self.adapter.hands.values()):
            self.record_at_start = False
            self.control(dict(kind="record", enabled=True), now)
            return self.status(now)     # a recording begins between two ticks
        # StereoVision reads both latest-frame slots and brackets the primary
        # acquisition with the secondary clock. Never read either camera twice.
        source = self.vision if self.secondary else self.camera
        frame = source.latest() if source else None
        if frame and self.journal:
            self.journal.frame(*frame)
        now = self.now()
        if frame and -1 <= now - frame[0] <= 120:
            return self._process(*frame, publish=publish)
        # A waiting frame gets its own freshness and gap checks in frame().
        # Only use the last capture's absolute deadline in camera silence.
        self.adapter.expire(now)
        if self.last_frame and now - self.last_frame > LOSS_MS:
            self._forget_wrist()
            self.hands, self.pens = [], {}
            self.fps = self.last_frame = 0
            self.last_status = 0
        if now - self.last_status >= 500:
            return self.status(now)

    def serve(self, peer):
        peer.settimeout(.1)
        pending = b""
        while True:
            if select.select([peer], [], [], .001 if self.camera else .004)[0]:
                data = peer.recv(4096)
                if not data:
                    return
                pending += data
                while b"\n" in pending:
                    line, pending = pending.split(b"\n", 1)
                    try:
                        self.control(json.loads(line), epoch_ms())
                    except Exception as exc:
                        self.error = str(exc)
                    self.last_status = 0
                if len(pending) > 4096:
                    return
            status = self.tick(lambda frame: peer.sendall(encode(frame)))
            if status:
                peer.sendall(encode(status))


def run(options, cameras, open_camera, vision, stereo_vision=None):
    options.output.mkdir(parents=True, exist_ok=True)
    path = options.sockets / "hands.sock"
    while True:
        with socket.socket(socket.AF_UNIX) as peer:
            try:
                peer.connect(str(path))
            except OSError:
                time.sleep(.5)
                continue
            service = Service(options, cameras, open_camera, vision, stereo_vision)
            try:
                if options.camera:
                    try:
                        service.control(dict(kind="camera", name=options.camera), epoch_ms())
                    except Exception as exc:
                        service.error = str(exc)
                service.serve(peer)
            except OSError:
                pass
            finally:
                service.close()
        time.sleep(.5)
