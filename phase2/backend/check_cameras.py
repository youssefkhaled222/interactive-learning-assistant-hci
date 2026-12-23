"""Quick dual-camera diagnostic for Little Explorers (supports Camo Studio on Windows).

Probes indices 0..max_index across MSMF and DSHOW (or CAP_ANY on non-Windows),
checks whether frames are live and non-black, and prints copy-paste PowerShell
commands for running YOLO + shared Face/Gaze on two separate cameras.

Run from phase2/:
    .\\run cameras
    or: .\\.venv\\Scripts\\python.exe backend\\check_cameras.py
"""
import argparse
import os
import sys
import time


def _probe_one(cv2, index, backend_flag, warmup_seconds):
    cap = cv2.VideoCapture(index, backend_flag)
    if not cap.isOpened():
        cap.release()
        return None
    best = None
    deadline = time.monotonic() + warmup_seconds
    while time.monotonic() < deadline:
        ok, frame = cap.read()
        if ok and frame is not None and frame.size > 0:
            mean_val = float(frame.mean())
            info = (int(frame.shape[1]), int(frame.shape[0]), round(mean_val, 2))
            if best is None or info[2] > best[2]:
                best = info
            if mean_val > 2.0:
                break
        time.sleep(0.05)
    cap.release()
    return best or (0, 0, -1.0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-index", type=int, default=5, help="Highest camera index to probe (default 5)")
    parser.add_argument("--warmup", type=float, default=1.5, help="Seconds to wait per camera/backend")
    args = parser.parse_args()

    # Quiet noisy OpenCV probing warnings while checking unused indices.
    os.environ.setdefault("OPENCV_LOG_LEVEL", "ERROR")
    import cv2

    if hasattr(cv2, "setLogLevel"):
        try:
            cv2.setLogLevel(2)  # ERROR
        except Exception:
            pass

    if sys.platform == "win32":
        backends = [("MSMF", cv2.CAP_MSMF), ("DSHOW", cv2.CAP_DSHOW)]
    else:
        backends = [("ANY", cv2.CAP_ANY)]

    print("=== Little Explorers Camera Check (Camo Studio + Webcam) ===")
    print("Tip: Open Camo Studio and connect your phone BEFORE running this check.\n")

    bright_by_index = {}
    dark_by_index = {}

    for index in range(args.max_index + 1):
        results = []
        for name, flag in backends:
            info = _probe_one(cv2, index, flag, args.warmup)
            if info is None:
                continue
            w, h, mean_val = info
            if mean_val > 2.0:
                status = f"LIVE {w}x{h} (brightness={mean_val})"
                bright_by_index.setdefault(index, name.lower())
            elif mean_val >= 0:
                status = f"BLACK/DARK {w}x{h} (brightness={mean_val})"
                dark_by_index.setdefault(index, name.lower())
            else:
                status = "OPENED BUT NO FRAMES (busy or disconnected)"
            results.append(f"  [{name}] {status}")
        if results:
            print(f"Camera index {index}:")
            for line in results:
                print(line)

    live_indices = sorted(bright_by_index)
    print("\n=== Summary ===")
    if len(live_indices) >= 2:
        yolo_cam = live_indices[0]
        gaze_cam = live_indices[1]
        print(f"Found {len(live_indices)} LIVE cameras: {live_indices}")
        print("\nRun EVERYTHING with these copy-paste PowerShell commands (inside phase2/):")
        print(f"  $env:HCI_YOLO_CAMERA = '{yolo_cam}'")
        print(f"  $env:HCI_YOLO_BACKEND = '{bright_by_index[yolo_cam]}'")
        print(f"  $env:HCI_GAZE_CAMERA = '{gaze_cam}'")
        print(f"  $env:HCI_GAZE_BACKEND = '{bright_by_index[gaze_cam]}'")
        print("  .\\run full")
        print("\n(If you want Camo Studio to be the object camera instead, swap the two numbers!)")
    elif len(live_indices) == 1:
        cam = live_indices[0]
        print(f"Only 1 LIVE camera found: index {cam} (backend={bright_by_index[cam]}).")
        if dark_by_index:
            print(f"Dark/black cameras also detected: {sorted(dark_by_index)} (check lens cover or Camo phone feed).")
        print("To run two cameras, make sure Camo Studio is open, paired with your phone, and Virtual Camera is enabled.")
        print("In the meantime, single-camera YOLO + Hand + Face (shared stream) works with:")
        print(f"  $env:HCI_YOLO_CAMERA = '{cam}'")
        print(f"  $env:HCI_YOLO_BACKEND = '{bright_by_index[cam]}'")
        print("  .\\run all")
        print("  .\\run face")
    else:
        print("No LIVE (non-black) cameras found.")
        if dark_by_index:
            print(f"Found dark/black cameras at indices: {sorted(dark_by_index)}.")
            print("Check: (1) camera privacy shutter/cover, (2) Windows camera permission, (3) Camo Studio phone connection.")
        else:
            print("No usable cameras opened. Close Teams/Zoom/Camera app and verify Camo Studio is running.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
