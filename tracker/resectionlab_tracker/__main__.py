"""Start a tracker alongside a Sandbox launched with --hand-sources."""
import argparse
from pathlib import Path
import signal


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list-cameras", action="store_true")
    parser.add_argument("--sockets", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--model", type=Path)
    parser.add_argument("--camera")
    parser.add_argument("--second-camera", help="Enable stereo with a distinct second camera; select the primary in Hands")
    parser.add_argument("--backend", choices=("vision", "mediapipe"), default="mediapipe")
    parser.add_argument("--width", type=int, help="Capture width in pixels (default 1920, stereo 1280)")
    parser.add_argument("--height", type=int, help="Capture height in pixels (default 1080, stereo 720)")
    parser.add_argument("--fps", type=int, help="Require this exact frame rate (default 60 then 30, stereo 30)")
    parser.add_argument("--steering-revision", type=int, choices=(1, 2), default=2,
                        help="Use revision 2 at 60 mm/s (default) or revision 1 at 15 mm/s")
    parser.add_argument("--record-frames", nargs="?", const=True, default=False, type=Path, metavar="DIR",
                        help="While recording, also save the exact grey frames, a colour video and every input of the "
                             "tracker's decisions, in DIR or beside the take (stereo saves raw .npy arrays)")
    parser.add_argument("--record-at-start", action="store_true",
                        help="Begin a recording by itself when a tool first follows the pen")
    parser.add_argument("--measurements", type=Path,
                        help="Write private capture timing and calibrated pen positions as JSON Lines")
    args = parser.parse_args()
    from .capture import DEFAULT_SIZE, Camera, devices

    if args.list_cameras:
        for name in devices():
            print(name)
        return
    if not args.sockets or not args.output:
        parser.error("--sockets and --output are required")
    if args.backend == "mediapipe" and not args.model:
        parser.error("--model is required for MediaPipe")
    # A stereo pair needs one fixed format on both devices. Only a single
    # camera negotiates its rate when the caller leaves --fps unspecified.
    width, height = (1280, 720) if args.second_camera else DEFAULT_SIZE
    if args.width is None:
        args.width = width
    if args.height is None:
        args.height = height
    if args.second_camera and args.fps is None:
        args.fps = 30
    if min(args.width, args.height) <= 0 or (args.fps is not None and args.fps <= 0):
        parser.error("Capture dimensions and rate must be positive")
    if args.second_camera is not None and (not args.second_camera.strip() or args.camera == args.second_camera):
        parser.error("The second camera needs a distinct, non-empty name")
    from .service import run
    from .vision import Vision
    stereo = None
    if args.second_camera:
        from .vision import StereoVision
        stereo = StereoVision
    # Unwind the service's cleanup on launcher termination just as on Ctrl-C.
    previous = signal.signal(signal.SIGTERM, signal.default_int_handler)
    try:
        run(args, devices, Camera, Vision, stereo)
    except KeyboardInterrupt:
        return
    finally:
        signal.signal(signal.SIGTERM, previous)


if __name__ == "__main__":
    main()
