"""Camera-independent control and transport for the local Sandbox sockets."""
import json
from math import isfinite
import select
import socket
import time

from .adapter import Adapter, LOSS_MS, SLOTS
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
    def __init__(self, options, cameras, open_camera, vision):
        self.options = options
        self.cameras, self.open_camera, self.vision_factory = cameras, open_camera, vision
        self.names = []
        self.last_discovery = 0
        self.directory = options.output / "recordings"
        self.writers = Writers(options.sockets)
        self.adapter = Adapter(self.writers.send, steering_revision=options.steering_revision)
        self.replay = None
        self.camera = self.vision = None
        self.calibration = dict(step="camera", state="ready", message="Choose a camera.")
        self.hands, self.pens = [], {}
        self.last_frame = self.fps = self.inference_ms = self.last_status = 0
        self.error = None

    def _close_camera(self):
        try:
            if self.vision:
                self.vision.close()
        finally:
            if self.camera:
                self.camera.close()
        self.camera = self.vision = None
        self.hands, self.pens = [], {}
        self.last_frame = self.fps = self.inference_ms = 0

    def _stop(self, now):
        try:
            self.adapter.stop(now)
        finally:
            self.writers.close()
            self.replay = None
            if self.writers.recording:
                self.writers.recording.close()
                self.writers.recording = None

    def close(self):
        try:
            self._stop(epoch_ms())
        finally:
            self._close_camera()

    def ready(self):
        return self.calibration["step"] == "check" and self.calibration["state"] == "passed"

    def control(self, cmd, now):
        validate(cmd)
        kind = cmd["kind"]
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
                self.camera = self.open_camera(cmd["name"], size=(self.options.width, self.options.height),
                                               fps=self.options.fps)
                self.vision = self.vision_factory(self.options.output, self.camera,
                                                  self.options.model, self.options.backend)
                self.calibration = self.vision.calibration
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
        elif kind == "scale":
            if self.replay:
                raise ValueError("Finish replay before changing scale")
            self.adapter.set_scale(cmd["scale"], now)
        elif kind == "record":
            if cmd["enabled"] and not self.writers.recording:
                if not self.ready() or self.adapter.clutched or self.replay:
                    raise ValueError("Finish calibration and enable Hands to record")
                self.adapter.stop(now)
                self.writers.recording = Recording(self.directory, self.options.record_frames)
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

    def _process(self, at, bgr):
        start = time.perf_counter()
        result = self.vision.process(at, bgr)
        self.inference_ms = (time.perf_counter() - start) * 1000
        if self.last_frame and at > self.last_frame:
            self.fps = 1000 / (at - self.last_frame)
        self.last_frame = at
        self.calibration = result["calibration"]
        self.hands = result["hands"]
        self.pens = result["pens"] if self.ready() else {}
        if self.writers.recording:
            self.writers.recording.frame(at, bgr)
        now = epoch_ms()
        if not self.replay:
            self.adapter.frame(at, self.pens, now, hands=self.hands, center=self.calibration.get("center"))
        if now - at > LOSS_MS:
            self.hands, self.pens = [], {}
            self.fps = self.last_frame = 0
            return now
        return at

    def status(self, now):
        self.last_status = now
        if now - self.last_discovery >= 2000:
            self.names = self.cameras()
            self.last_discovery = now
        return dict(v=1, epochMs=now, cameras=self.names, camera=self.camera.name if self.camera else None,
                    fps=self.fps, inferenceMs=self.inference_ms, hands=self.hands, pens=self.pens,
                    calibration=self.calibration, scale=self.adapter.scale,
                    recording=self.writers.recording is not None, replaying=self.replay is not None,
                    **({"error": self.error} if self.error else {}))

    def tick(self):
        now = epoch_ms()
        if self.replay:
            try:
                complete = self.replay.advance(now, self.writers.send, self.adapter.jaws)
            except ValueError as exc:
                self.error = str(exc)
                complete = True
            if complete:
                self._stop(now)
                self.last_status = 0
        self.adapter.expire(now)
        frame = self.camera.latest() if self.camera else None
        if frame:
            return self.status(self._process(*frame))
        if self.last_frame and now - self.last_frame > LOSS_MS:
            self.hands, self.pens = [], {}
            self.fps = self.last_frame = 0
            self.last_status = 0
        if now - self.last_status >= 500:
            return self.status(now)

    def serve(self, peer):
        peer.settimeout(.1)
        pending = b""
        while True:
            if select.select([peer], [], [], .004)[0]:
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
            try:
                status = self.tick()
            except Exception as exc:
                self._stop(epoch_ms())
                self._close_camera()
                self.error = str(exc)
                self.calibration = dict(step="camera", state="failed", message=self.error)
                status = self.status(epoch_ms())
            if status:
                peer.sendall(encode(status))


def run(options, cameras, open_camera, vision):
    options.output.mkdir(parents=True, exist_ok=True)
    path = options.sockets / "hands.sock"
    while True:
        with socket.socket(socket.AF_UNIX) as peer:
            try:
                peer.connect(str(path))
            except OSError:
                time.sleep(.5)
                continue
            service = Service(options, cameras, open_camera, vision)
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
