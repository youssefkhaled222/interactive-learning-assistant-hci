"""Opt-in face identification and uncertain expression cue monitor (MediaPipe FaceLandmarker).

Cooperation & privacy boundaries:
- Camera ownership: Ahmed's `gaze_tracker.py` owns face camera 1 when both gaze and
  face features run together (`gaze_tracker.py --with-face`). Never open the same
  camera index twice concurrently. When gaze is not running, this module can run
  standalone on `--camera 1`.
- Privacy: no raw camera frames, face images, or embeddings are sent over TCP/WS
  or committed to Git. Only debounced `face.identified` and `expression.observed`
  contract events are posted to 127.0.0.1:8765.
- Consent: enrollment requires explicit `--consenting-adult` confirmation; unknown
  or withdrawn profiles always map to Guest (`user_id: None`).
"""
import argparse
import json
import math
from pathlib import Path
import socket
import sys
import threading
import time

import numpy as np

from face_profiles import (
    DEFAULT_MIN_SIMILARITY,
    DEFAULT_STORE_PATH,
    MIN_ENROLL_SAMPLES,
    FaceProfileStore,
    extract_face_embedding,
)

HOST = "127.0.0.1"
TCP_PORT = 8765
SOURCE_NAME = "mediapipe-face"
VALID_CUES = ("smile", "frown", "neutral", "unknown")
FACE_STALE_SECONDS = 3.0


class FaceEventGate:
    """Broker-side freshness and positive-sequence gate for face/expression events."""

    def __init__(self, stale_seconds=FACE_STALE_SECONDS):
        self.stale_seconds = float(stale_seconds)
        self.last_seen = None
        self.last_sequences = {}
        self.engine_id = None

    def sync_engine(self, engine_obj):
        eid = id(engine_obj)
        if self.engine_id != eid:
            self.engine_id = eid
            self.reset()

    def reset(self):
        self.last_seen = None
        self.last_sequences.clear()

    def observe(self, event, now=None):
        if event.get("source") != SOURCE_NAME:
            raise ValueError(f"{event.get('type')} requires source '{SOURCE_NAME}'")
        now = time.monotonic() if now is None else now
        kind = event["type"]
        seq = event["frame_sequence"]
        prev = self.last_sequences.get(kind, 0)
        if seq <= prev:
            raise ValueError(f"Stale or replayed {kind} frame_sequence ({seq} <= {prev})")
        self.last_sequences[kind] = seq
        self.last_seen = now

    def expired(self, now=None):
        now = time.monotonic() if now is None else now
        if self.last_seen is None or (now - self.last_seen) <= self.stale_seconds:
            return False
        self.reset()
        return True


def post_backend(event):
    """Send one newline-delimited JSON event to the local TCP broker."""
    try:
        with socket.create_connection((HOST, TCP_PORT), timeout=0.3) as sock:
            sock.settimeout(0.3)
            sock.sendall((json.dumps(event, separators=(",", ":")) + "\n").encode("utf-8"))
            reply = sock.recv(512)
        return b'"ok":true' in reply or b'"ok": true' in reply
    except (OSError, ValueError):
        return False


def _blendshape_map(blendshapes):
    if blendshapes is None:
        return None
    if isinstance(blendshapes, dict):
        items = blendshapes.items()
    else:
        items = ((getattr(b, "category_name", None), getattr(b, "score", None)) for b in blendshapes)
    out = {}
    for name, score in items:
        if not isinstance(name, str):
            continue
        if type(score) not in (int, float) or not math.isfinite(score):
            continue
        out[name] = max(0.0, min(1.0, float(score)))
    return out or None


def _lm_xy(landmarks, index):
    lm = landmarks[index]
    if isinstance(lm, (tuple, list)):
        x, y = float(lm[0]), float(lm[1])
    elif isinstance(lm, dict):
        x, y = float(lm["x"]), float(lm["y"])
    else:
        x, y = float(lm.x), float(lm.y)
    if not (math.isfinite(x) and math.isfinite(y)):
        raise ValueError("Non-finite landmark")
    return x, y


def estimate_expression(landmarks=None, blendshapes=None):
    """Return an uncertain visible cue `(cue, score)` in `('smile','frown','neutral','unknown')`.

    Never claims definitive internal emotion; returns `('unknown', None)` when
    input is missing or unreliable.
    """
    bs = _blendshape_map(blendshapes)
    if bs is not None:
        smile = 0.5 * (bs.get("mouthSmileLeft", 0.0) + bs.get("mouthSmileRight", 0.0))
        mouth_frown = 0.5 * (bs.get("mouthFrownLeft", 0.0) + bs.get("mouthFrownRight", 0.0))
        brow_down = 0.5 * (bs.get("browDownLeft", 0.0) + bs.get("browDownRight", 0.0))
        mouth_press = 0.5 * (bs.get("mouthPressLeft", 0.0) + bs.get("mouthPressRight", 0.0))
        frown = min(1.0, max(mouth_frown, 0.75 * brow_down + 0.25 * mouth_press))

        if smile >= 0.42 and smile >= frown + 0.12:
            return "smile", round(min(1.0, smile), 3)
        if frown >= 0.35 and frown >= smile + 0.10:
            return "frown", round(min(1.0, frown), 3)
        neutral = max(0.30, min(0.95, 1.0 - max(smile, frown)))
        return "neutral", round(neutral, 3)

    if landmarks is None or len(landmarks) < 468:
        return "unknown", None

    try:
        lx, ly = _lm_xy(landmarks, 33)
        rx, ry = _lm_xy(landmarks, 263)
        iod = math.hypot(rx - lx, ry - ly)
        if not math.isfinite(iod) or iod < 0.03:
            return "unknown", None

        _, corner_ly = _lm_xy(landmarks, 61)
        _, corner_ry = _lm_xy(landmarks, 291)
        _, upper_lip_y = _lm_xy(landmarks, 13)
        _, lower_lip_y = _lm_xy(landmarks, 14)
        _, left_eye_top_y = _lm_xy(landmarks, 159)
        _, right_eye_top_y = _lm_xy(landmarks, 386)
        _, left_brow_y = _lm_xy(landmarks, 107)
        _, right_brow_y = _lm_xy(landmarks, 336)
    except (IndexError, KeyError, TypeError, ValueError, AttributeError):
        return "unknown", None

    lip_mid_y = 0.5 * (upper_lip_y + lower_lip_y)
    corner_mid_y = 0.5 * (corner_ly + corner_ry)
    # In normalized image coordinates, smaller y is higher on the face.
    corner_lift = (lip_mid_y - corner_mid_y) / iod
    brow_eye_gap = 0.5 * ((left_eye_top_y - left_brow_y) + (right_eye_top_y - right_brow_y)) / iod

    if corner_lift >= 0.045:
        score = min(0.95, max(0.45, 0.45 + (corner_lift - 0.045) * 6.0))
        return "smile", round(score, 3)
    if corner_lift <= -0.025 or brow_eye_gap <= 0.085:
        droop_term = max(0.0, (-0.025 - corner_lift) * 6.0)
        brow_term = max(0.0, (0.085 - brow_eye_gap) * 6.0)
        score = min(0.95, max(0.40, 0.40 + max(droop_term, brow_term)))
        return "frown", round(score, 3)
    return "neutral", 0.7


class FaceMonitorState:
    """Debounced face identification and expression state machine."""

    def __init__(
        self,
        store=None,
        *,
        confirm_frames=5,
        lost_frames=6,
        lost_timeout_s=1.8,
        expr_confirm_frames=3,
        min_similarity=DEFAULT_MIN_SIMILARITY,
    ):
        self.lock = threading.RLock()
        self.store = store if store is not None else FaceProfileStore()
        self.confirm_frames = max(1, int(confirm_frames))
        self.lost_frames = max(1, int(lost_frames))
        self.lost_timeout_s = float(lost_timeout_s)
        self.expr_confirm_frames = max(1, int(expr_confirm_frames))
        self.min_similarity = float(min_similarity)

        self.sequence = 0
        self.active_user_id = None
        self.active_cue = "unknown"
        self.active_score = None
        self.last_match_reason = "init"
        self.last_backend_ok = False

        self._pending_uid = None
        self._pending_streak = 0
        self._lost_streak = 0
        self._last_face_at = None

        self._pending_cue = None
        self._pending_cue_streak = 0
        self._expr_lost_streak = 0

    def observe_features(self, embedding, expr_cue, expr_score, now):
        """Process one observation and return `(face_identified_event, expression_observed_event)`."""
        with self.lock:
            self.sequence += 1
            match = self.store.identify(embedding, min_similarity=self.min_similarity)
            self.last_match_reason = match.reason

            if match.user_id is not None:
                self._lost_streak = 0
                self._last_face_at = now
                if match.user_id == self.active_user_id:
                    self._pending_uid = None
                    self._pending_streak = 0
                else:
                    if self._pending_uid == match.user_id:
                        self._pending_streak += 1
                    else:
                        self._pending_uid = match.user_id
                        self._pending_streak = 1
                    if self._pending_streak >= self.confirm_frames:
                        self.active_user_id = match.user_id
                        self._pending_uid = None
                        self._pending_streak = 0
            else:
                self._pending_uid = None
                self._pending_streak = 0
                if self.active_user_id is not None:
                    self._lost_streak += 1
                    timed_out = (
                        self._last_face_at is not None
                        and (now - self._last_face_at) >= self.lost_timeout_s
                    )
                    if self._lost_streak >= self.lost_frames or timed_out:
                        self.active_user_id = None
                        self._lost_streak = 0

            self._update_expression(expr_cue, expr_score)

            face_event = {
                "type": "face.identified",
                "source": SOURCE_NAME,
                "user_id": self.active_user_id,
                "frame_sequence": self.sequence,
            }
            expr_event = {
                "type": "expression.observed",
                "source": SOURCE_NAME,
                "cue": self.active_cue,
                "score": self.active_score,
                "frame_sequence": self.sequence,
            }
            return face_event, expr_event

    def _update_expression(self, cue, score):
        if cue not in VALID_CUES:
            cue = "unknown"
        if cue == "unknown" or score is None or type(score) not in (int, float) or not math.isfinite(score):
            self._pending_cue = None
            self._pending_cue_streak = 0
            self._expr_lost_streak += 1
            if self._expr_lost_streak >= self.expr_confirm_frames:
                self.active_cue = "unknown"
                self.active_score = None
            return

        bounded = max(0.0, min(1.0, float(score)))
        self._expr_lost_streak = 0
        if cue == self.active_cue:
            self._pending_cue = None
            self._pending_cue_streak = 0
            if self.active_score is None:
                self.active_score = round(bounded, 3)
            else:
                self.active_score = round(0.6 * self.active_score + 0.4 * bounded, 3)
        else:
            if self._pending_cue == cue:
                self._pending_cue_streak += 1
            else:
                self._pending_cue = cue
                self._pending_cue_streak = 1
            if self._pending_cue_streak >= self.expr_confirm_frames:
                self.active_cue = cue
                self.active_score = round(bounded, 3)
                self._pending_cue = None
                self._pending_cue_streak = 0

    def observe_result(self, result, now):
        """Extract geometry + expression from one MediaPipe FaceLandmarker result."""
        faces = getattr(result, "face_landmarks", None) if result is not None else None
        if not faces or len(faces) != 1:
            # 0 faces or >1 faces: never guess among multiple people in frame.
            return self.observe_features(None, "unknown", None, now)
        landmarks = faces[0]
        blendshapes_list = getattr(result, "face_blendshapes", None)
        blendshapes = blendshapes_list[0] if blendshapes_list else None
        embedding = extract_face_embedding(landmarks)
        cue, score = estimate_expression(landmarks, blendshapes)
        return self.observe_features(embedding, cue, score, now)

    def delete_profile(self, user_id):
        """Delete an enrolled profile and immediately clear active identity if it matched."""
        with self.lock:
            removed = self.store.delete_profile(user_id)
            if self._pending_uid == user_id:
                self._pending_uid = None
                self._pending_streak = 0
            if self.active_user_id == user_id:
                self.active_user_id = None
                self._lost_streak = 0
            self.sequence += 1
            return removed, {
                "type": "face.identified",
                "source": SOURCE_NAME,
                "user_id": self.active_user_id,
                "frame_sequence": self.sequence,
            }

    def withdraw_all(self):
        """Withdraw all local enrollments and reset active identity to Guest."""
        with self.lock:
            count = self.store.withdraw_all()
            self.active_user_id = None
            self._pending_uid = None
            self._pending_streak = 0
            self._lost_streak = 0
            self.sequence += 1
            return count, {
                "type": "face.identified",
                "source": SOURCE_NAME,
                "user_id": None,
                "frame_sequence": self.sequence,
            }


def create_face_landmarker(mp, model_path, *, num_faces=2, enable_blendshapes=True):
    """Create a MediaPipe FaceLandmarker usable by both gaze and face monitoring."""
    vision = mp.tasks.vision
    opts = vision.FaceLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=str(model_path)),
        running_mode=vision.RunningMode.VIDEO,
        num_faces=num_faces,
        min_face_detection_confidence=0.5,
        min_face_presence_confidence=0.5,
        min_tracking_confidence=0.5,
        output_face_blendshapes=enable_blendshapes,
    )
    return vision.FaceLandmarker.create_from_options(opts)


def enroll_from_camera(camera_index, model_path, store_path, user_id, level, consented, samples=10):
    """Capture normalized landmark vectors only (no images saved) for a consenting adult."""
    if not consented:
        raise ValueError("Pass --consenting-adult to confirm explicit adult enrollment consent.")
    import cv2
    import mediapipe as mp

    if not model_path.is_file() or model_path.stat().st_size < 100_000:
        raise RuntimeError("Face model missing. First run Download-Gaze-Model.cmd or download_face_model.py.")

    cap = cv2.VideoCapture(camera_index, cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY)
    if not cap.isOpened():
        raise RuntimeError(
            f"Face camera {camera_index} cannot open. Close gaze_tracker.py first if it owns camera {camera_index}."
        )

    collected = []
    started = time.monotonic()
    last_ts = -1
    print(f"Enrolling pseudonymous profile '{user_id}' (pack='{level}') from camera {camera_index}.")
    print("Only compact normalized landmark ratios are stored locally; no face images are saved.")
    print("Look straight at the camera with a neutral expression...", flush=True)

    try:
        with create_face_landmarker(mp, model_path, num_faces=2, enable_blendshapes=False) as landmarker:
            deadline = time.monotonic() + 25.0
            while len(collected) < samples and time.monotonic() < deadline:
                ok, frame = cap.read()
                if not ok:
                    time.sleep(0.05)
                    continue
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                ts = max(last_ts + 1, int((time.monotonic() - started) * 1000))
                last_ts = ts
                res = landmarker.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), ts)
                faces = getattr(res, "face_landmarks", None) or []
                if len(faces) == 1:
                    emb = extract_face_embedding(faces[0])
                    if emb is not None:
                        collected.append(emb)
                        print(f"  Captured sample {len(collected)}/{samples}", flush=True)
                elif len(faces) > 1:
                    print("  Multiple faces visible; keep only the enrolling adult in view.", flush=True)
                time.sleep(0.15)
    finally:
        cap.release()

    if len(collected) < MIN_ENROLL_SAMPLES:
        raise RuntimeError(f"Only captured {len(collected)} usable samples; need at least {MIN_ENROLL_SAMPLES}.")

    store = FaceProfileStore(store_path)
    meta = store.enroll(user_id, level, collected, consented=True)
    print(f"Enrolled '{meta['user_id']}' (level={meta['level']}, samples={meta['sample_count']}) at {store.path}.")
    return meta


def run_live(args):
    import cv2
    import mediapipe as mp

    if not args.model.is_file() or args.model.stat().st_size < 100_000:
        raise RuntimeError("Face model missing. First run Download-Gaze-Model.cmd or download_face_model.py.")

    cap = cv2.VideoCapture(args.camera, cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY)
    if not cap.isOpened():
        raise RuntimeError(
            f"Face camera {args.camera} cannot open. If gaze_tracker.py owns camera {args.camera}, "
            "run `python backend/gaze_tracker.py --camera 1 --with-face` instead."
        )

    store = FaceProfileStore(args.store)
    state = FaceMonitorState(store=store)
    print(f"Standalone face monitor using camera {args.camera}. Enrolled profiles: {[p['user_id'] for p in store.list_profiles()]}")
    print("Privacy: no face images or embeddings are recorded or sent to backend; unknown faces map to Guest.", flush=True)

    started = time.monotonic()
    last_ts = -1
    last_send = 0.0
    last_log = 0.0

    try:
        with create_face_landmarker(mp, args.model, num_faces=2, enable_blendshapes=True) as landmarker:
            while True:
                ok, frame = cap.read()
                now = time.monotonic()
                if not ok:
                    face_ev, expr_ev = state.observe_features(None, "unknown", None, now)
                    time.sleep(0.1)
                else:
                    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                    ts = max(last_ts + 1, int((now - started) * 1000))
                    last_ts = ts
                    res = landmarker.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), ts)
                    face_ev, expr_ev = state.observe_result(res, now)

                if now - last_send >= 0.2:
                    ok_face = post_backend(face_ev)
                    ok_expr = post_backend(expr_ev)
                    state.last_backend_ok = ok_face and ok_expr
                    last_send = now
                if now - last_log >= 3.0:
                    print(
                        f"user={state.active_user_id or 'guest'} ({state.last_match_reason}) "
                        f"cue={state.active_cue} score={state.active_score} backend={state.last_backend_ok}",
                        flush=True,
                    )
                    last_log = now
    except KeyboardInterrupt:
        print("Face monitor stopped.", flush=True)
    finally:
        cap.release()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--camera", type=int, default=1, help="Player-facing webcam index (shared with gaze when --with-face is used)")
    parser.add_argument("--model", type=Path, default=Path("models/face_landmarker.task"))
    parser.add_argument("--store", type=Path, default=DEFAULT_STORE_PATH)
    parser.add_argument("--enroll", metavar="USER_ID", help="Enroll a consenting adult demo profile (e.g. learner_01)")
    parser.add_argument("--level", choices=("guest", "beginner", "advanced"), default="beginner")
    parser.add_argument("--consenting-adult", action="store_true", help="Required explicit consent flag for local enrollment")
    parser.add_argument("--samples", type=int, default=10)
    parser.add_argument("--delete", metavar="USER_ID", help="Delete and withdraw an enrolled profile")
    parser.add_argument("--withdraw-all", action="store_true", help="Delete all locally enrolled profiles")
    parser.add_argument("--list", action="store_true", help="List locally enrolled profile metadata (no vectors)")
    parser.add_argument("--offline-check", action="store_true", help="Validate local store without opening a camera")
    args = parser.parse_args()

    try:
        if args.list:
            store = FaceProfileStore(args.store)
            print(json.dumps({"profiles": store.list_profiles()}, indent=2))
            return 0
        if args.delete:
            store = FaceProfileStore(args.store)
            removed = store.delete_profile(args.delete)
            print(f"Profile '{args.delete}' {'deleted' if removed else 'not found'}.")
            return 0
        if args.withdraw_all:
            store = FaceProfileStore(args.store)
            count = store.withdraw_all()
            print(f"Withdrew {count} enrolled profile(s).")
            return 0
        if args.offline_check:
            store = FaceProfileStore(args.store)
            print(json.dumps({
                "store_exists": args.store.is_file(),
                "profile_count": len(store.list_profiles()),
                "model_present": args.model.is_file(),
            }, indent=2))
            return 0
        if args.enroll:
            enroll_from_camera(
                args.camera, args.model, args.store,
                args.enroll, args.level, args.consenting_adult, samples=args.samples,
            )
            return 0
        run_live(args)
        return 0
    except (OSError, RuntimeError, ValueError, ImportError) as exc:
        print(f"FACE MONITOR ERROR: {exc}", file=sys.stderr, flush=True)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
