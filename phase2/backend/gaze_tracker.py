"""Real two-camera HCI gaze tracking (local-only and face-image-free storage).

Object-facing camera stays owned by YOLO. This *second* webcam looks at the
player and tracks MediaPipe's iris landmarks. Nine click-confirmed gaze points
fit a per-session screen mapping, then browser-reported live preview geometry
maps gaze into YOLO's normalized object-image coordinates. The backend alone
handles 1.5 s dwell and validates stabilized YOLO boxes. Clicking never scores.

Run from phase2: .venv/Scripts/python.exe backend/gaze_tracker.py --camera 1
"""
import argparse
import json
import math
import os
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np

from gaze_calibration import GazeCalibrator, eye_features

HOST = '127.0.0.1'
HTTP_PORT = 8770
ORIGINS = {
    'http://127.0.0.1:5173', 'http://localhost:5173',
    'http://127.0.0.1:5175', 'http://localhost:5175',
}


def post_backend(event):
    """No network dependency and a bounded wait if backend is unavailable."""
    try:
        with socket.create_connection((HOST, 8765), timeout=0.3) as sock:
            sock.settimeout(0.3)
            sock.sendall((json.dumps(event, separators=(',', ':')) + '\n').encode())
            reply = sock.recv(512)
        return b'"ok":true' in reply or b'"ok": true' in reply
    except (OSError, ValueError):
        return False


class GazeState:
    def __init__(self, camera_index=None, *, shared_stream=False):
        self.lock = threading.RLock()
        self.shared_stream = bool(shared_stream)
        self.calibration = GazeCalibrator(
            min_samples=2 if self.shared_stream else 4,
            fixation_window=3.5 if self.shared_stream else 1.5,
        )
        self.camera_index = camera_index
        self.face_at = None
        self.feature = None
        self.geometry = None
        self.geometry_at = None
        self.sequence = 0
        self.last_backend_ok = False
        self.predicted = None
        self.smoothed = None
        self.preview_predicted = None
        self.preview_smoothed = None
        self._preview_jpeg = None
        self._preview_at = None

    def set_preview_jpeg(self, jpeg_bytes, now=None):
        """Keep the latest annotated Camera 1 frame in RAM only (never saved or broadcast)."""
        if not isinstance(jpeg_bytes, bytes) or not jpeg_bytes:
            return
        with self.lock:
            self._preview_jpeg = jpeg_bytes
            self._preview_at = time.monotonic() if now is None else now

    def get_preview_jpeg(self, max_age=4.0):
        with self.lock:
            if self._preview_jpeg is None or self._preview_at is None:
                return None
            if time.monotonic() - self._preview_at > max_age:
                return None
            return self._preview_jpeg

    def observe(self, feature, now):
        with self.lock:
            self.feature = feature
            if feature is not None:
                self.face_at = now
                self.calibration.track(feature, now)
            self.sequence += 1
            raw = self.calibration.predict(feature)
            if raw is None:
                self.smoothed = None  # Never hold a stale gaze position after face loss.
            else:
                incoming = np.array(raw, dtype=float)
                self.smoothed = (incoming if self.smoothed is None
                                 else 0.7 * self.smoothed + 0.3 * incoming)
            self.predicted = tuple(self.smoothed) if self.smoothed is not None else None
            preview_raw = self.calibration.preview_predict(feature)
            if preview_raw is None:
                self.preview_smoothed = None
            else:
                p_in = np.array(preview_raw, dtype=float)
                self.preview_smoothed = (p_in if self.preview_smoothed is None
                                         else 0.65 * self.preview_smoothed + 0.35 * p_in)
            self.preview_predicted = (tuple(self.preview_smoothed)
                                      if self.preview_smoothed is not None else None)
            mapped = self.map_point(self.predicted, now)
            return {'type': 'gaze.point', 'source': 'mediapipe-gaze',
                    'frame_sequence': self.sequence,
                    'calibrated': self.calibration.calibrated,
                    'x': mapped[0] if mapped else None,
                    'y': mapped[1] if mapped else None}

    def screen_event(self):
        """Return a normalized full-screen gaze.screen_point event for broker telemetry."""
        with self.lock:
            if not self.calibration.calibrated or self.predicted is None:
                sx, sy = None, None
            else:
                sx = max(0.0, min(1.0, float(self.predicted[0])))
                sy = max(0.0, min(1.0, float(self.predicted[1])))
            return {
                'type': 'gaze.screen_point',
                'source': 'mediapipe-gaze',
                'frame_sequence': self.sequence,
                'calibrated': self.calibration.calibrated,
                'x': sx,
                'y': sy,
            }

    def map_point(self, raw, now):
        if raw is None or self.geometry is None or self.geometry_at is None:
            return None
        if now - self.geometry_at > 2.0:
            return None
        left, top, right, bottom = self.geometry
        x = (raw[0] - left) / (right - left)
        y = (raw[1] - top) / (bottom - top)
        if not (0 <= x <= 1 and 0 <= y <= 1):
            return None
        return x, y

    def health(self):
        with self.lock:
            now = time.monotonic()
            fix = self.calibration.fixation_metrics(now)
            face_max_age = 2.8 if self.shared_stream else 1.2
            return {'face_visible': self.face_at is not None and now - self.face_at < face_max_age,
                    'calibrated': self.calibration.calibrated,
                    'calibration_count': len(self.calibration.points),
                    'required_targets': 9,
                    'calibration_quality': self.calibration.quality,
                    'preview_geometry_ready': self.geometry_at is not None and now - self.geometry_at < 2.0,
                    'backend_connected': self.last_backend_ok,
                    'eye_features_live': self.feature is not None,
                    'predicted_screen_point': list(self.predicted) if self.predicted is not None else None,
                    'preview_ready': self.calibration.preview_ready,
                    'preview_screen_point': list(self.preview_predicted) if self.preview_predicted is not None else None,
                    'camera_index': self.camera_index,
                    'sample_count': fix['sample_count'],
                    'min_samples': fix['min_samples'],
                    'fixation_ready': fix['fixation_ready'],
                    'seed_iris_distinct': fix['seed_iris_distinct']}

    def apply(self, path, data):
        now = time.monotonic()
        with self.lock:
            if path == '/reset':
                if data:
                    raise ValueError('Reset has no parameters')
                self.calibration.reset()
                self.predicted = None
                self.smoothed = None
                self.preview_predicted = None
                self.preview_smoothed = None
                self.geometry = None
                self.geometry_at = None
                return self.health()
            if path == '/capture':
                if set(data) != {'index', 'x', 'y', 'width', 'height'}:
                    raise ValueError('Expected index, x, y, width, height')
                self.calibration.capture(index=data['index'], x=data['x'], y=data['y'],
                                         width=data['width'], height=data['height'], now=now)
                return self.health()
            if path == '/geometry':
                if set(data) != {'rect', 'width', 'height'}:
                    raise ValueError('Expected preview rect and viewport dimensions')
                r = data['rect']
                if not isinstance(r, list) or len(r) != 4:
                    raise ValueError('Invalid preview rectangle')
                if any(type(v) not in (float, int) or not math.isfinite(v) or not 0 <= v <= 1 for v in r):
                    raise ValueError('Preview coordinates must be normalized')
                left, top, right, bottom = r
                if right - left < 0.05 or bottom - top < 0.05:
                    raise ValueError('Preview too small for gaze selection')
                w, h = data['width'], data['height']
                if type(w) not in (int, float) or type(h) not in (int, float):
                    raise ValueError('Invalid viewport dimensions')
                if self.calibration.viewport != (int(w), int(h)):
                    self.geometry = None
                    raise ValueError('Viewport changed or gaze not calibrated; recalibrate')
                self.geometry = (left, top, right, bottom)
                self.geometry_at = now
                return {'ok': True}
            raise ValueError('Unknown command')


class GazeHTTP(BaseHTTPRequestHandler):
    def _origin(self):
        origin = self.headers.get('Origin')
        return origin if origin in ORIGINS else None

    def _send(self, code, data):
        content = json.dumps(data, separators=(',', ':')).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        if self._origin():
            self.send_header('Access-Control-Allow-Origin', self._origin())
            self.send_header('Vary', 'Origin')
        self.send_header('Content-Length', str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def do_OPTIONS(self):
        if self._origin() is None or self.path not in ('/capture', '/reset', '/geometry'):
            self.send_error(403)
            return
        self.send_response(204)
        self.send_header('Access-Control-Allow-Origin', self._origin())
        self.send_header('Access-Control-Allow-Methods', 'POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()

    def _referer_ok(self):
        if self._origin() is not None:
            return True
        ref = self.headers.get('Referer') or ''
        from urllib.parse import urlsplit
        try:
            parsed = urlsplit(ref)
            return f'{parsed.scheme}://{parsed.netloc}' in ORIGINS
        except ValueError:
            return False

    def _send_empty(self, code):
        try:
            self.send_response(code)
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Length', '0')
            self.end_headers()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass

    def do_GET(self):
        from urllib.parse import urlsplit
        route = urlsplit(self.path).path
        if route == '/preview.jpg':
            if not self._referer_ok():
                self._send_empty(403)
                return
            jpeg = self.server.state.get_preview_jpeg()
            if jpeg is None:
                self._send_empty(503)
                return
            try:
                self.send_response(200)
                self.send_header('Content-Type', 'image/jpeg')
                self.send_header('Cache-Control', 'no-store')
                self.send_header('X-Content-Type-Options', 'nosniff')
                self.send_header('Content-Length', str(len(jpeg)))
                self.end_headers()
                self.wfile.write(jpeg)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                pass
            return
        if route != '/health' or self._origin() is None:
            self._send_empty(403)
            return
        self._send(200, self.server.state.health())

    def do_POST(self):
        if self._origin() is None or self.path not in ('/capture', '/reset', '/geometry'):
            self.send_error(403)
            return
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= 1024:
                raise ValueError('Invalid payload size')
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError('Expected JSON object')
            result = self.server.state.apply(self.path, data)
            self._send(200, result)
        except (ValueError, TypeError, OverflowError) as exc:
            self._send(422, {'error': str(exc)[:180]})

    def log_message(self, *_):
        pass


class LocalServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def open_face_camera(cv2, camera_index, backend='auto', warmup_seconds=4.0):
    """Open the dedicated player-facing camera (tries MSMF first for Camo Studio on Windows)."""
    if sys.platform != 'win32':
        candidates = [('ANY', cv2.CAP_ANY)]
    elif backend == 'msmf':
        candidates = [('MSMF', cv2.CAP_MSMF)]
    elif backend == 'dshow':
        candidates = [('DSHOW', cv2.CAP_DSHOW)]
    else:
        candidates = [('MSMF', cv2.CAP_MSMF), ('DSHOW', cv2.CAP_DSHOW)]

    last_error = None
    for name, flag in candidates:
        cap = cv2.VideoCapture(camera_index, flag)
        if not cap.isOpened():
            cap.release()
            last_error = f'{name} could not open camera {camera_index}'
            continue
        deadline = time.monotonic() + warmup_seconds
        while time.monotonic() < deadline:
            ok, frame = cap.read()
            if ok and frame is not None and float(frame.mean()) > 2.0:
                print(f'Opened face camera {camera_index} via {name}.', flush=True)
                return cap
            time.sleep(0.05)
        cap.release()
        last_error = f'{name} opened camera {camera_index} but returned black/empty frames'
    raise RuntimeError(
        f'Face camera {camera_index} unavailable ({last_error}). '
        'Run `python backend/check_cameras.py` (or `.\\run cameras`) to see available indices for Camo Studio / webcam, '
        'then set HCI_GAZE_CAMERA (and optionally HCI_GAZE_BACKEND=msmf|dshow).'
    )


def _fetch_yolo_frame_with_seq(cv2_mod, last_seq=None, timeout=1.0):
    """Fetch a raw YOLO camera frame only when its sequence advances (avoids wasting CPU)."""
    from urllib.error import HTTPError, URLError
    from urllib.request import Request, urlopen

    req = Request(
        'http://127.0.0.1:8767/hand-frame',
        headers={'X-HCI-Sensor-Client': 'local-hand-landmarker-v1', 'Cache-Control': 'no-store'},
    )
    try:
        with urlopen(req, timeout=timeout) as resp:
            if resp.status != 200:
                return None, last_seq, False
            seq_hdr = resp.headers.get('X-Frame-Sequence')
            seq = int(seq_hdr) if seq_hdr and seq_hdr.isdigit() else None
            if seq is not None and last_seq is not None and seq <= last_seq:
                return None, last_seq, True  # Same frame; alive, just no new frame yet.
            raw = resp.read()
        arr = np.frombuffer(raw, dtype=np.uint8)
        frame = cv2_mod.imdecode(arr, cv2_mod.IMREAD_COLOR)
        return frame, (seq if seq is not None else last_seq), frame is not None
    except (HTTPError, URLError, OSError, ValueError):
        return None, last_seq, False


def run(args):
    import cv2
    import mediapipe as mp
    from face_monitor import _fetch_yolo_raw_frame, _render_face_preview

    if not args.model.is_file() or args.model.stat().st_size < 100_000:
        raise RuntimeError('Face model missing. First run Download-Gaze-Model.cmd.')
    use_yolo_stream = False
    camera = None
    # Avoid fighting YOLO if camera 0 is already served on :8767/hand-frame.
    yolo_alive = False
    if args.camera == 0:
        pf, _, alive = _fetch_yolo_frame_with_seq(cv2, timeout=0.8)
        yolo_alive = (pf is not None) or alive
    if yolo_alive:
        use_yolo_stream = True
        print(
            'NOTE: YOLO stream (:8767) is already active on camera 0; sharing it instead of reopening camera 0. '
            'Connect Camo Studio as camera 1 for dedicated dual-camera gaze.',
            flush=True,
        )
    else:
        try:
            camera = open_face_camera(cv2, args.camera, backend=getattr(args, 'backend', 'auto'))
        except RuntimeError as cam_err:
            stream_ready = False
            for _ in range(3):
                probe_frame, _, alive = _fetch_yolo_frame_with_seq(cv2, timeout=1.2)
                if probe_frame is not None or alive:
                    stream_ready = True
                    break
                time.sleep(0.2)
            if stream_ready:
                use_yolo_stream = True
                print(
                    f'NOTE: Face camera {args.camera} unavailable; using shared live YOLO camera stream (http://127.0.0.1:8767/hand-frame). '
                    'Connect Camo Studio as camera 1 for dedicated dual-camera gaze.',
                    flush=True,
                )
            else:
                raise cam_err
    state = GazeState(camera_index=0 if use_yolo_stream else args.camera, shared_stream=use_yolo_stream)
    http = LocalServer((HOST, args.http_port), GazeHTTP)
    http.state = state
    thread = threading.Thread(target=http.serve_forever, daemon=True)
    thread.start()
    print(f'Gaze calibration: http://{HOST}:{args.http_port} (browser origin restricted)', flush=True)
    source_desc = 'shared YOLO camera stream (:8767)' if use_yolo_stream else f'camera index {args.camera}'
    print(f'Face source: {source_desc}. No face frames recorded, saved, or sent to game backend.', flush=True)
    print('Look at nine UI dots; adult clicks Capture after 1 second. Then gaze at objects in LARGE camera preview.', flush=True)
    face_state = None
    face_http = None
    face_http_thread = None
    render_face_preview = _render_face_preview
    if getattr(args, 'with_face', False):
        from face_monitor import (
            FACE_HTTP_PORT,
            FaceMonitorState,
            start_face_http_server,
        )
        from face_profiles import FaceProfileStore
        face_state = FaceMonitorState(
            store=FaceProfileStore(args.face_store),
            confirm_frames=3,
            lost_frames=10,
            lost_timeout_s=3.5,
            mismatch_frames=8,
        )
        face_http, face_http_thread = start_face_http_server(
            face_state, port=args.face_http_port, post_fn=post_backend
        )
        print(f'Shared face camera mode active on camera {args.camera} (no duplicate capture; HTTP {args.face_http_port}).', flush=True)
    vision = mp.tasks.vision
    opts = vision.FaceLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=str(args.model)),
        running_mode=vision.RunningMode.VIDEO,
        num_faces=2 if face_state is not None else 1,
        min_face_detection_confidence=0.5, min_face_presence_confidence=0.5,
        min_tracking_confidence=0.5,
        output_face_blendshapes=bool(face_state is not None))
    last_ts = -1
    started = time.monotonic()
    last_send = 0.0
    last_log = 0.0
    last_yolo_seq = None
    last_good_frame_at = started
    try:
        with vision.FaceLandmarker.create_from_options(opts) as landmarker:
            while True:
                if use_yolo_stream:
                    frame, last_yolo_seq, stream_alive = _fetch_yolo_frame_with_seq(cv2, last_yolo_seq)
                    if frame is None:
                        now = time.monotonic()
                        if not stream_alive and (now - last_good_frame_at) > 1.2:
                            state.observe(None, now)
                            if face_state is not None:
                                face_state.observe_features(None, 'unknown', None, now)
                        time.sleep(0.06)
                        continue
                    ok = True
                    last_good_frame_at = time.monotonic()
                else:
                    ok, frame = camera.read()
                if not ok:
                    # Pause rather than using an old frozen image to score.
                    now = time.monotonic()
                    state.observe(None, now)
                    if face_state is not None:
                        face_state.observe_features(None, 'unknown', None, now)
                    time.sleep(0.1)
                    continue
                image = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                ts = max(last_ts+1, int((time.monotonic() - started)*1000))
                last_ts = ts
                result = landmarker.detect_for_video(
                    mp.Image(image_format=mp.ImageFormat.SRGB, data=image), ts)
                feature = eye_features(result.face_landmarks[0]) if len(result.face_landmarks) == 1 else None
                now = time.monotonic()
                event = state.observe(feature, now)
                face_events = face_state.observe_result(result, now) if face_state is not None else None
                if now - last_send >= 0.10:
                    jpeg = render_face_preview(
                        cv2,
                        frame,
                        result,
                        face_state.active_user_id if face_state is not None else None,
                        face_state.active_cue if face_state is not None else None,
                    )
                    if jpeg:
                        state.set_preview_jpeg(jpeg, now=now)
                        if face_state is not None:
                            face_state.set_preview_jpeg(jpeg, now=now)
                if now - last_send >= 0.15:
                    backend_ok = post_backend(event)
                    state.last_backend_ok = backend_ok
                    if backend_ok:
                        post_backend(state.screen_event())
                        if face_events is not None:
                            ok_face = post_backend(face_events[0])
                            ok_expr = post_backend(face_events[1])
                            face_state.last_backend_ok = ok_face and ok_expr
                    elif face_state is not None:
                        face_state.last_backend_ok = False
                    last_send = now
                if now - last_log >= 3:
                    info = state.health()
                    face_summary = ''
                    if face_state is not None:
                        face_summary = (
                            f' | user={face_state.active_user_id or "guest"}'
                            f' cue={face_state.active_cue}'
                            f' score={face_state.active_score}'
                        )
                    print(
                        f'Face={info["face_visible"]} calibration={info["calibration_count"]}/9 '
                        f'ready={info["calibrated"]} backend={info["backend_connected"]} '
                        f'geometry={info["preview_geometry_ready"]}{face_summary}',
                        flush=True,
                    )
                    last_log = now
    except KeyboardInterrupt:
        print('Gaze tracking stopped.', flush=True)
    finally:
        if camera is not None:
            camera.release()
        if face_http is not None:
            face_http.shutdown()
            face_http.server_close()
            face_http_thread.join(timeout=2)
        http.shutdown()
        http.server_close()
        thread.join(timeout=2)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--camera', type=int, default=1,
                   help='SECOND, player-facing webcam index (YOLO already owns object camera 0)')
    phase2_dir = Path(__file__).resolve().parent.parent
    p.add_argument('--model', type=Path, default=phase2_dir / 'models' / 'face_landmarker.task')
    p.add_argument('--http-port', type=int, default=HTTP_PORT)
    p.add_argument('--with-face', action='store_true',
                   help='Share this face camera with opt-in face identification & expression cues (no second VideoCapture)')
    p.add_argument('--face-store', type=Path, default=phase2_dir / 'templates' / 'local' / 'face_profiles.json',
                   help='Local consented face profile store path when --with-face is enabled')
    p.add_argument('--face-http-port', type=int, default=8772,
                   help='Loopback HTTP port for Face Check & opt-in enrollment when --with-face is enabled')
    p.add_argument('--backend', choices=('auto', 'msmf', 'dshow'), default='auto',
                   help='Windows camera backend (auto tries MSMF first for Camo Studio, then DSHOW)')
    args = p.parse_args()
    try:
        run(args)
    except (OSError, RuntimeError, ValueError, ImportError) as error:
        print(f'GAZE ERROR: {error}', file=sys.stderr, flush=True)
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
