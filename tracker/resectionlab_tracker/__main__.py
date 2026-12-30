"""Start a tracker alongside a Sandbox launched with --hand-sources."""
import argparse
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list-cameras", action="store_true")
    parser.add_argument("--sockets", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--model", type=Path)
    parser.add_argument("--camera")
    parser.add_argument("--backend", choices=("vision", "mediapipe"), default="mediapipe")
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--height", type=int, default=720)
    parser.add_argument("--fps", type=int, default=30)
    parser.add_argument("--steering-revision", type=int, choices=(1, 2), default=1,
                        help="Request revision 2 steering at 60 mm/s (default: revision 1 at 15 mm/s)")
    parser.add_argument("--record-frames", action="store_true",
                        help="Save raw BGR arrays as timestamped .npy files while recording")
    args = parser.parse_args()
    from .capture import Camera, devices

    if args.list_cameras:
        for name in devices():
            print(name)
        return
    if not args.sockets or not args.output:
        parser.error("--sockets and --output are required")
    if args.backend == "mediapipe" and not args.model:
        parser.error("--model is required for MediaPipe")
    if min(args.width, args.height, args.fps) <= 0:
        parser.error("Capture dimensions and rate must be positive")
    from .service import run
    from .vision import Vision
    try:
        run(args, devices, Camera, Vision)
    except KeyboardInterrupt:
        return


if __name__ == "__main__":
    main()
