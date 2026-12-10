"""Command line: run the dashboard, or just test that a camera can be opened."""

from __future__ import annotations

import argparse
import logging
import sys

EXAMPLES = """\
camera address examples:
  0                              USB webcam (try 1, 2 for others)
  192.168.1.7                    Android "IP Webcam" app  (becomes http://192.168.1.7:8080/video)
  192.168.1.7:4747               DroidCam app
  http://192.168.1.7:8080/video  any MJPEG / HTTP camera
  rtsp://user:pass@192.168.1.20:554/stream1   CCTV / IP camera
  demo                           built-in sample image (no camera needed)
  C:\\clips\\gate.mp4              a video file (loops)
"""


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="vision_ai",
        description="VISION AI: live plate recognition dashboard",
        epilog=EXAMPLES,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--source", default="demo", help="camera address (see examples below)")
    p.add_argument("--host", default="127.0.0.1", help="use 0.0.0.0 to open the dashboard on LAN")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--data-dir", default="data", help="where the database and snapshots go")
    p.add_argument("--check", action="store_true", help="only test the camera, then exit")
    args = p.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    if args.check:
        from vision_ai.source import check_source

        result = check_source(args.source, timeout=12)
        if result["ok"]:
            print(f"OK    {result['source']}  {result['width']}x{result['height']}  ~{result['fps']} fps")
            return 0
        print(f"FAIL  {result['source']}: {result['error']}")
        return 1

    import uvicorn

    from vision_ai.engine import Engine
    from vision_ai.server import create_app
    from vision_ai.store import EntryStore

    store = EntryStore(f"{args.data_dir}/vision_ai.db")
    engine = Engine(store, snapshot_dir=f"{args.data_dir}/snapshots")
    engine.start(args.source)
    print(f"\n  VISION AI dashboard -> http://{'localhost' if args.host in ('0.0.0.0', '127.0.0.1') else args.host}:{args.port}\n")
    uvicorn.run(create_app(engine, store), host=args.host, port=args.port, log_level="warning")
    engine.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
