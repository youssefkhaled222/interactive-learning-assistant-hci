"""GazeTracking-library gaze tracker for Little Explorers.

Camera 0 is reserved exclusively for YOLO object detection.
This process opens Camera 1 (Camo/iPhone) for eye tracking.

Camera capture, preview JPEG encoding, gaze processing, and backend
delivery run independently. The capture worker always replaces its frame
with the newest frame, preventing stale-frame queues from building up.

Raw face frames remain in memory and are exposed only to the approved
local face-preview consumer at /face-frame. They are never sent to the
game backend or written to disk.
"""

import argparse
import json
import math
import queue
import socket
import sys
import threading
import time

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import cv2
import numpy as np

from gaze_tracking_lib import GazeTracking
from gaze_tracking_calibration import GazeCalibrator, gaze_features


HOST = "127.0.0.1"
HTTP_PORT = 8770
FACE_FRAME_CLIENT_HEADER = "local-face-consumer-v1"
FACE_FRAME_MAX_AGE = 1.5

CAMERA_INDEX = 1
CAMERA_WARMUP_SECONDS = 5.0
CAMERA_WARMUP_MIN_MEAN = 5.0
BLACK_FRAME_MEAN = 2.0
JPEG_QUALITY = 75
PREVIEW_MAX_WIDTH = 800
PREVIEW_FPS = 12.0
PROCESS_MAX_WIDTH = 640
BACKEND_SEND_INTERVAL = 0.15

# MSMF tested successfully with the Camo camera.
CAMERA_BACKEND = cv2.CAP_MSMF


ORIGINS = {
    "http://127.0.0.1:5173",
    "http://localhost:5173",
    "http://127.0.0.1:5175",
    "http://localhost:5175",
}


def post_backend(events):
    """Send gaze events over one bounded TCP connection."""

    if isinstance(events, dict):
        events = [events]

    try:
        with socket.create_connection((HOST, 8765), timeout=0.15) as sock:
            sock.settimeout(0.15)

            payload = "".join(
                json.dumps(event, separators=(",", ":")) + "\n"
                for event in events
            ).encode("utf-8")

            sock.sendall(payload)

            with sock.makefile("rb") as response:
                for _ in events:
                    reply = response.readline()
                    if not reply:
                        return False

                    try:
                        ack = json.loads(reply)
                    except (ValueError, UnicodeDecodeError):
                        return False

                    if ack.get("ok") is not True:
                        return False

        return True

    except (OSError, ValueError, TypeError):
        return False


def resize_width(frame, max_width):
    """Downscale without changing aspect ratio; never upscale."""
    if frame is None:
        return None

    height, width = frame.shape[:2]
    if width <= max_width:
        return frame

    scale = max_width / float(width)
    new_size = (max_width, max(1, int(height * scale)))
    return cv2.resize(frame, new_size, interpolation=cv2.INTER_AREA)


class LatestCameraFrame:
    """Continuously drain the camera and retain only its newest frame."""

    def __init__(self, capture):
        self.capture = capture
        self.lock = threading.Lock()
        self.stop_event = threading.Event()
        self.frame = None
        self.sequence = 0
        self.captured_at = None
        self.read_failures = 0
        self.thread = threading.Thread(
            target=self._run,
            name="gaze-camera-capture",
            daemon=True,
        )

    def start(self):
        self.thread.start()

    def _run(self):
        while not self.stop_event.is_set():
            ok, frame = self.capture.read()
            now = time.monotonic()

            if not ok or frame is None:
                self.read_failures += 1
                time.sleep(0.01)
                continue

            if float(frame.mean()) < BLACK_FRAME_MEAN:
                self.read_failures += 1
                time.sleep(0.01)
                continue

            with self.lock:
                self.sequence += 1
                self.frame = frame
                self.captured_at = now

    def latest(self, after_sequence=0):
        with self.lock:
            if self.frame is None or self.sequence <= after_sequence:
                return None, self.sequence, self.captured_at
            return self.frame.copy(), self.sequence, self.captured_at

    def stop(self):
        self.stop_event.set()
        self.capture.release()
        self.thread.join(timeout=2.0)


class GazeState:
    def __init__(self):
        self.lock = threading.RLock()
        self.calibration = GazeCalibrator()

        self.face_at = None
        self.feature = None

        self.geometry = None
        self.geometry_at = None

        self.sequence = 0
        self.last_backend_ok = False
        self.camera_mode = f"dual-camera-{CAMERA_INDEX}"

        self.raw_face_jpeg = None
        self.raw_face_sequence = 0
        self.raw_face_at = None

        self.predicted = None
        self.smoothed = None
        self.preview_predicted = None
        self.preview_smoothed = None

    def update_face_frame(self, jpeg, sequence, now=None):
        if (
            not isinstance(jpeg, bytes)
            or not jpeg
            or type(sequence) is not int
            or sequence < 1
        ):
            return

        now = time.monotonic() if now is None else now

        with self.lock:
            self.raw_face_jpeg = jpeg
            self.raw_face_sequence = sequence
            self.raw_face_at = now

    def latest_face_frame(self, max_age=FACE_FRAME_MAX_AGE, now=None):
        now = time.monotonic() if now is None else now

        with self.lock:
            if (
                self.raw_face_jpeg is None
                or self.raw_face_at is None
                or now - self.raw_face_at > max_age
            ):
                return None, None

            return self.raw_face_jpeg, self.raw_face_sequence

    def observe(self, feature, now):
        """Process one eye observation without changing the event contract."""

        with self.lock:
            self.feature = feature

            if feature is not None:
                self.face_at = now
                self.calibration.track(feature, now)

            self.sequence += 1

            raw = self.calibration.predict(feature)

            if raw is None:
                self.smoothed = None
            else:
                incoming = np.asarray(raw, dtype=float)
                self.smoothed = (
                    incoming
                    if self.smoothed is None
                    else 0.7 * self.smoothed + 0.3 * incoming
                )

            self.predicted = (
                tuple(self.smoothed) if self.smoothed is not None else None
            )

            if self.calibration.calibrated:
                preview_raw = self.predicted
            else:
                preview_raw = self.calibration.preview_predict(feature)

            if preview_raw is None:
                self.preview_smoothed = None
            else:
                preview_incoming = np.asarray(preview_raw, dtype=float)
                self.preview_smoothed = (
                    preview_incoming
                    if self.preview_smoothed is None
                    else (
                        0.65 * self.preview_smoothed
                        + 0.35 * preview_incoming
                    )
                )

            self.preview_predicted = (
                tuple(self.preview_smoothed)
                if self.preview_smoothed is not None
                else None
            )

            mapped = self.map_point(self.predicted, now)

            return {
                "type": "gaze.point",
                "source": "gaze-tracking-library",
                "frame_sequence": self.sequence,
                "calibrated": self.calibration.calibrated,
                "x": mapped[0] if mapped else None,
                "y": mapped[1] if mapped else None,
            }

    def screen_event(self):
        """Return only final calibrated screen gaze to the game backend."""

        with self.lock:
            x = None
            y = None
            calibrated = self.calibration.calibrated

            if (
                calibrated
                and self.predicted is not None
                and len(self.predicted) == 2
            ):
                raw_x, raw_y = self.predicted

                numeric = (
                    isinstance(raw_x, (int, float, np.floating, np.integer))
                    and not isinstance(raw_x, (bool, np.bool_))
                    and isinstance(raw_y, (int, float, np.floating, np.integer))
                    and not isinstance(raw_y, (bool, np.bool_))
                )

                if numeric:
                    fx = float(raw_x)
                    fy = float(raw_y)

                    if math.isfinite(fx) and math.isfinite(fy):
                        x = min(1.0, max(0.0, fx))
                        y = min(1.0, max(0.0, fy))

            return {
                "type": "gaze.screen_point",
                "source": "gaze-tracking-library",
                "frame_sequence": self.sequence,
                "calibrated": calibrated,
                "x": x,
                "y": y,
            }

    def events(self, object_event):
        return [object_event, self.screen_event()]

    def map_point(self, raw, now):
        if (
            raw is None
            or self.geometry is None
            or self.geometry_at is None
            or now - self.geometry_at > 2.0
        ):
            return None

        left, top, right, bottom = self.geometry
        if right <= left or bottom <= top:
            return None

        x = (raw[0] - left) / (right - left)
        y = (raw[1] - top) / (bottom - top)

        if not (0 <= x <= 1 and 0 <= y <= 1):
            return None

        return x, y

    def health(self):
        """Return tracker status and calibration-preview information."""

        with self.lock:
            now = time.monotonic()
            face_visible = (
                self.face_at is not None and now - self.face_at < 0.8
            )

            recent = [
                sample
                for timestamp, sample in self.calibration.samples
                if now - timestamp <= 1.0
            ]

            eye_stable = False
            if face_visible and len(recent) >= 6:
                group = np.stack(recent, axis=0)
                eye_stable = (
                    float(np.max(np.std(group[:, 1:3], axis=0))) <= 0.15
                )

            provisional_point = None
            if face_visible and self.feature is not None:
                provisional_point = [
                    min(1.0, max(0.0, float(self.feature[1]))),
                    min(1.0, max(0.0, float(self.feature[2]))),
                ]

            fixation = self.calibration.fixation_metrics(now)
            recent_fixation_samples = [
                sample
                for timestamp, sample in self.calibration.samples
                if now - timestamp <= 0.95
            ]

            sample_count_total = len(self.calibration.samples)
            sample_count_recent = len(recent_fixation_samples)

            sample_age_seconds = (
                round(now - self.calibration.samples[-1][0], 3)
                if self.calibration.samples
                else None
            )
            face_age_seconds = (
                round(now - self.face_at, 3)
                if self.face_at is not None
                else None
            )

            feature_values = (
                [round(float(value), 5) for value in self.feature]
                if face_visible and self.feature is not None
                else None
            )

            h_std = fixation["horizontal_std"]
            v_std = fixation["vertical_std"]

            if not fixation["has_samples"]:
                fixation_reason = "insufficient_recent_samples"
            elif h_std is not None and h_std > 0.035:
                fixation_reason = "horizontal_movement_too_high"
            elif v_std is not None and v_std > 0.035:
                fixation_reason = "vertical_movement_too_high"
            elif not fixation["seed_gaze_distinct"]:
                fixation_reason = "target_not_distinct_from_previous_seed"
            elif not fixation["fixation_ready"]:
                fixation_reason = "fixation_not_ready"
            else:
                fixation_reason = "fixation_accepted"

            preview_diagnostics = self.calibration.preview_diagnostics()

            fixation_ready = bool(
                face_visible and fixation["fixation_ready"]
            )
            seed_gaze_distinct = bool(
                face_visible and fixation["seed_gaze_distinct"]
            )

            preview_point = (
                list(self.preview_predicted)
                if (
                    face_visible
                    and self.calibration.preview_ready
                    and self.preview_predicted is not None
                )
                else None
            )
            final_point = (
                list(self.predicted)
                if (
                    face_visible
                    and self.calibration.calibrated
                    and self.predicted is not None
                )
                else None
            )

            return {
                "face_visible": face_visible,
                "calibrated": self.calibration.calibrated,
                "calibration_count": len(self.calibration.points),
                "required_targets": 9,
                "preview_ready": self.calibration.preview_ready,
                "calibration_quality": self.calibration.quality,
                "preview_geometry_ready": (
                    self.geometry_at is not None
                    and now - self.geometry_at < 2.0
                ),
                "backend_connected": self.last_backend_ok,
                "camera_mode": self.camera_mode,
                "eye_features_live": face_visible and self.feature is not None,
                "eye_stable": eye_stable,
                "fixation_ready": fixation_ready,
                "seed_iris_distinct": seed_gaze_distinct,
                "seed_gaze_distinct": seed_gaze_distinct,
                "fixation_iris_std": None,
                "fixation_nose_std": None,
                "fixation_horizontal_std": h_std,
                "fixation_vertical_std": v_std,
                "min_seed_distance": fixation["min_seed_distance"],
                "sample_count_total": sample_count_total,
                "sample_count_recent": sample_count_recent,
                "sample_age_seconds": sample_age_seconds,
                "face_age_seconds": face_age_seconds,
                "feature_values": feature_values,
                "fixation_reason": fixation_reason,
                "preview_diagnostics": preview_diagnostics,
                "provisional_eye_point": provisional_point,
                "preview_screen_point": preview_point,
                "predicted_screen_point": final_point,
            }

    def apply(self, path, data):
        now = time.monotonic()

        with self.lock:
            if path == "/reset":
                if data:
                    raise ValueError("Reset has no parameters")

                self.calibration.reset()
                self.predicted = None
                self.smoothed = None
                self.preview_predicted = None
                self.preview_smoothed = None
                self.geometry = None
                self.geometry_at = None
                return self.health()

            if path == "/capture":
                if set(data) != {"index", "x", "y", "width", "height"}:
                    raise ValueError("Expected index, x, y, width, height")

                self.calibration.capture(
                    index=data["index"],
                    x=data["x"],
                    y=data["y"],
                    width=data["width"],
                    height=data["height"],
                    now=now,
                )

                if (
                    not self.calibration.preview_ready
                    and not self.calibration.calibrated
                ):
                    self.preview_predicted = None
                    self.preview_smoothed = None
                elif self.feature is not None:
                    if self.calibration.calibrated:
                        point = self.calibration.predict(self.feature)
                    else:
                        point = self.calibration.preview_predict(self.feature)

                    if point is not None:
                        self.preview_predicted = point
                        self.preview_smoothed = np.asarray(point, dtype=float)
                    else:
                        self.preview_predicted = None
                        self.preview_smoothed = None

                return self.health()

            if path == "/geometry":
                if set(data) != {"rect", "width", "height"}:
                    raise ValueError("Expected preview rect and viewport dimensions")

                rect = data["rect"]
                if not isinstance(rect, list) or len(rect) != 4:
                    raise ValueError("Invalid preview rectangle")

                if any(
                    type(value) not in (float, int)
                    or not math.isfinite(value)
                    or not 0 <= value <= 1
                    for value in rect
                ):
                    raise ValueError("Preview coordinates must be normalized")

                left, top, right, bottom = rect
                if right - left < 0.05 or bottom - top < 0.05:
                    raise ValueError("Preview too small for gaze selection")

                width = data["width"]
                height = data["height"]
                if (
                    type(width) not in (int, float)
                    or type(height) not in (int, float)
                    or not math.isfinite(width)
                    or not math.isfinite(height)
                    or width <= 0
                    or height <= 0
                ):
                    raise ValueError("Invalid viewport dimensions")

                if self.calibration.viewport != (int(width), int(height)):
                    self.geometry = None
                    self.geometry_at = None
                    raise ValueError("Viewport changed or gaze not calibrated; recalibrate")

                self.geometry = (left, top, right, bottom)
                self.geometry_at = now
                return {"ok": True}

            raise ValueError("Unknown command")


class GazeHTTP(BaseHTTPRequestHandler):
    def _origin(self):
        origin = self.headers.get("Origin")
        return origin if origin in ORIGINS else None

    def _send(self, code, data):
        content = json.dumps(data, separators=(",", ":")).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")

        origin = self._origin()
        if origin:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")

        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def do_OPTIONS(self):
        origin = self._origin()
        allowed_paths = ("/capture", "/reset", "/geometry", "/face-frame")

        if origin is None or self.path not in allowed_paths:
            self.send_error(403)
            return

        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", origin)
        self.send_header("Vary", "Origin")

        if self.path == "/face-frame":
            self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
            self.send_header(
                "Access-Control-Allow-Headers",
                "Content-Type, X-HCI-Sensor-Client, Cache-Control",
            )
        else:
            self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")

        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def do_GET(self):
        if self.path == "/face-frame":
            origin = self._origin()
            if origin is None:
                self.send_error(403)
                return

            if self.headers.get("X-HCI-Sensor-Client") != FACE_FRAME_CLIENT_HEADER:
                self.send_error(403)
                return

            jpeg, sequence = self.server.state.latest_face_frame()
            if jpeg is None:
                self.send_response(503)
                self.send_header("Access-Control-Allow-Origin", origin)
                self.send_header("Vary", "Origin")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return

            self.send_response(200)
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Sequence", str(sequence))
            self.send_header("Access-Control-Expose-Headers", "X-Frame-Sequence")
            self.send_header("Content-Length", str(len(jpeg)))
            self.end_headers()
            self.wfile.write(jpeg)
            return

        if self.path != "/health" or self._origin() is None:
            self.send_error(403)
            return

        self._send(200, self.server.state.health())

    def do_POST(self):
        if self._origin() is None or self.path not in ("/capture", "/reset", "/geometry"):
            self.send_error(403)
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 1024:
                raise ValueError("Invalid payload size")

            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError("Expected JSON object")

            result = self.server.state.apply(self.path, data)
            self._send(200, result)

        except (ValueError, TypeError, OverflowError) as exc:
            self._send(422, {"error": str(exc)[:180]})

    def log_message(self, *_):
        pass


class LocalServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class BackendSender:
    """Send only the newest pending event pair; never block camera processing."""

    def __init__(self, state):
        self.state = state
        self.pending = queue.Queue(maxsize=1)
        self.stop_event = threading.Event()
        self.thread = threading.Thread(
            target=self._run,
            name="gaze-backend-sender",
            daemon=True,
        )

    def start(self):
        self.thread.start()

    def submit(self, events):
        try:
            self.pending.put_nowait(events)
        except queue.Full:
            try:
                self.pending.get_nowait()
            except queue.Empty:
                pass
            try:
                self.pending.put_nowait(events)
            except queue.Full:
                pass

    def _run(self):
        last_send = 0.0
        while not self.stop_event.is_set():
            try:
                events = self.pending.get(timeout=0.05)
            except queue.Empty:
                continue

            wait = BACKEND_SEND_INTERVAL - (time.monotonic() - last_send)
            if wait > 0:
                self.stop_event.wait(wait)
                if self.stop_event.is_set():
                    break

            ok = post_backend(events)
            with self.state.lock:
                self.state.last_backend_ok = ok
            last_send = time.monotonic()

    def stop(self):
        self.stop_event.set()
        self.thread.join(timeout=1.0)


def _open_face_camera(camera_index):
    """Open only the dedicated face camera; never open YOLO's Camera 0."""

    if camera_index == 0:
        raise ValueError(
            "Camera 0 belongs to object_detector.py. "
            "Gaze must use Camera 1."
        )

    if camera_index < 1:
        raise ValueError("Face camera index must be >= 1")

    capture = cv2.VideoCapture(camera_index, CAMERA_BACKEND)

    if not capture.isOpened():
        capture.release()
        raise RuntimeError(
            f"Face camera {camera_index} cannot open using MSMF"
        )

    capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    capture.set(cv2.CAP_PROP_FPS, 30)
    capture.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
    capture.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)

    warm_started = time.monotonic()
    warm_frame = None

    while time.monotonic() - warm_started < CAMERA_WARMUP_SECONDS:
        ok, frame = capture.read()

        if (
            ok
            and frame is not None
            and float(frame.mean()) > CAMERA_WARMUP_MIN_MEAN
        ):
            warm_frame = frame
            break

        time.sleep(0.03)

    if warm_frame is None:
        capture.release()
        raise RuntimeError(
            f"Camera {camera_index} returns black frames; "
            "check that Camo is connected and not used by another app."
        )

    return capture


def _preview_worker(camera, state, stop_event):
    """Encode the newest camera frame independently at a capped preview rate."""

    interval = 1.0 / PREVIEW_FPS
    last_sequence = 0

    while not stop_event.is_set():
        started = time.monotonic()
        frame, sequence, captured_at = camera.latest(last_sequence)

        if frame is not None:
            preview = resize_width(frame, PREVIEW_MAX_WIDTH)
            enc_ok, enc_buf = cv2.imencode(
                ".jpg",
                preview,
                [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY],
            )
            if enc_ok:
                state.update_face_frame(
                    enc_buf.tobytes(),
                    sequence,
                    captured_at if captured_at is not None else time.monotonic(),
                )
            last_sequence = sequence

        remaining = interval - (time.monotonic() - started)
        if remaining > 0:
            stop_event.wait(remaining)


def run(args):
    state = GazeState()
    state.camera_mode = f"dual-camera-{args.camera}"

    capture = _open_face_camera(args.camera)
    camera = LatestCameraFrame(capture)
    gaze = GazeTracking()

    http = None
    http_thread = None
    preview_thread = None
    camera_started = False
    stop_event = threading.Event()
    sender = BackendSender(state)

    try:
        http = LocalServer((HOST, args.http_port), GazeHTTP)
        http.state = state

        http_thread = threading.Thread(
            target=http.serve_forever,
            daemon=True,
            name="gaze-http-server",
        )
        http_thread.start()

        camera.start()
        camera_started = True
        sender.start()

        preview_thread = threading.Thread(
            target=_preview_worker,
            args=(camera, state, stop_event),
            daemon=True,
            name="gaze-preview-encoder",
        )
        preview_thread.start()

        print(
            f"Gaze calibration: http://{HOST}:{args.http_port} "
            "(browser origin restricted)",
            flush=True,
        )
        print(
            f"GazeTracking library active on Camera {args.camera}. "
            "Camera 0 remains reserved for YOLO.",
            flush=True,
        )
        print(
            "Capture, preview encoding, gaze processing, and backend delivery "
            "are running independently.",
            flush=True,
        )
        print(
            "Provisional cursor requires four seed targets. "
            "Final calibration uses eight training targets and "
            "one held-out center target.",
            flush=True,
        )

        last_log = 0.0
        frame_sequence = 0
        debug_frame_count = 0
        processing_times = []

        while True:
            frame, sequence, captured_at = camera.latest(frame_sequence)

            if frame is None:
                time.sleep(0.002)
                continue

            frame_sequence = sequence
            process_started = time.monotonic()

            process_frame = resize_width(frame, PROCESS_MAX_WIDTH)
            gaze.refresh(process_frame)

            pupils_visible = bool(gaze.pupils_located)
            blinking = bool(gaze.is_blinking())

            horizontal = (
                gaze.horizontal_ratio()
                if pupils_visible and not blinking
                else None
            )
            vertical = (
                gaze.vertical_ratio()
                if pupils_visible and not blinking
                else None
            )

            feature = gaze_features(horizontal, vertical)
            now = time.monotonic()
            object_event = state.observe(feature, now)
            sender.submit(state.events(object_event))

            elapsed = time.monotonic() - process_started
            processing_times.append(elapsed)
            if len(processing_times) > 60:
                processing_times.pop(0)

            debug_frame_count += 1
            if debug_frame_count % 30 == 0:
                debug_fixation = state.calibration.fixation_metrics(now)
                average_ms = (
                    1000.0 * sum(processing_times) / len(processing_times)
                    if processing_times else 0.0
                )
                capture_age_ms = (
                    1000.0 * max(0.0, now - captured_at)
                    if captured_at is not None else -1.0
                )

                print(
                    "GAZE DEBUG | "
                    f"frame={frame_sequence} "
                    f"pupils={pupils_visible} "
                    f"blinking={blinking} "
                    f"horizontal={horizontal} "
                    f"vertical={vertical} "
                    f"feature_valid={feature is not None} "
                    f"total_samples={len(state.calibration.samples)} "
                    f"fixation_ready={debug_fixation['fixation_ready']} "
                    f"horizontal_std={debug_fixation['horizontal_std']} "
                    f"vertical_std={debug_fixation['vertical_std']} "
                    f"process_avg_ms={average_ms:.1f} "
                    f"capture_age_ms={capture_age_ms:.1f}",
                    flush=True,
                )

            if now - last_log >= 3.0:
                info = state.health()
                print(
                    f"frame={frame_sequence} "
                    f"mode={info['camera_mode']} "
                    f"Face={info['face_visible']} "
                    f"calibration={info['calibration_count']}/9 "
                    f"preview={info['preview_ready']} "
                    f"ready={info['calibrated']} "
                    f"backend={info['backend_connected']} "
                    f"geometry={info['preview_geometry_ready']} "
                    f"samples={info['sample_count_recent']} "
                    f"fixation={info['fixation_reason']} "
                    f"capture_failures={camera.read_failures}",
                    flush=True,
                )
                last_log = now

    except KeyboardInterrupt:
        print("Gaze tracking stopped.", flush=True)

    finally:
        stop_event.set()
        sender.stop()

        if camera_started:
            camera.stop()
        else:
            capture.release()

        if preview_thread is not None:
            preview_thread.join(timeout=1.0)

        if http is not None:
            http.shutdown()
            http.server_close()

        if http_thread is not None:
            http_thread.join(timeout=1.0)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--camera",
        type=int,
        default=CAMERA_INDEX,
        help="Dedicated face camera index (default: 1; Camera 0 is reserved for YOLO)",
    )
    parser.add_argument("--http-port", type=int, default=HTTP_PORT)

    args = parser.parse_args(argv)

    if args.camera == 0:
        parser.error("Camera 0 belongs to object_detector.py; use --camera 1")
    if args.camera < 1:
        parser.error("--camera must be >= 1")

    return args


def main():
    args = parse_args()

    try:
        run(args)
    except (OSError, RuntimeError, ValueError, ImportError) as error:
        print(f"GAZE ERROR: {error}", file=sys.stderr, flush=True)
        return 2

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
