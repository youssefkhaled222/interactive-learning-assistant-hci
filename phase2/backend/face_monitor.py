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
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
from pathlib import Path
import socket
import sys
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

import numpy as np

from face_profiles import (
    DEFAULT_MIN_SIMILARITY,
    DEFAULT_STORE_PATH,
    MIN_ENROLL_SAMPLES,
    FaceProfileStore,
    _vector_similarity,
    extract_face_embedding,
)

HOST = "127.0.0.1"
TCP_PORT = 8765
FACE_HTTP_PORT = 8772
ORIGINS = {
    "http://127.0.0.1:5173", "http://localhost:5173",
    "http://127.0.0.1:5175", "http://localhost:5175",
}
SOURCE_NAME = "mediapipe-face"
VALID_CUES = ("smile", "sad", "cry", "frown", "surprised", "neutral", "unknown")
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
    """Return an uncertain visible cue `(cue, score)` in `VALID_CUES`.

    Never claims definitive internal emotion; returns `('unknown', None)` when
    input is missing or unreliable.
    """
    bs = _blendshape_map(blendshapes)
    if bs is not None:
        smile = 0.5 * (bs.get("mouthSmileLeft", 0.0) + bs.get("mouthSmileRight", 0.0))
        mouth_frown = 0.5 * (bs.get("mouthFrownLeft", 0.0) + bs.get("mouthFrownRight", 0.0))
        brow_down = 0.5 * (bs.get("browDownLeft", 0.0) + bs.get("browDownRight", 0.0))
        brow_inner_up = bs.get("browInnerUp", 0.0)
        brow_outer_up = 0.5 * (bs.get("browOuterUpLeft", 0.0) + bs.get("browOuterUpRight", 0.0))
        mouth_press = 0.5 * (bs.get("mouthPressLeft", 0.0) + bs.get("mouthPressRight", 0.0))
        mouth_lower_down = 0.5 * (bs.get("mouthLowerDownLeft", 0.0) + bs.get("mouthLowerDownRight", 0.0))
        eye_squint = 0.5 * (bs.get("eyeSquintLeft", 0.0) + bs.get("eyeSquintRight", 0.0))
        eye_blink = 0.5 * (bs.get("eyeBlinkLeft", 0.0) + bs.get("eyeBlinkRight", 0.0))
        eye_wide = 0.5 * (bs.get("eyeWideLeft", 0.0) + bs.get("eyeWideRight", 0.0))
        jaw_open = bs.get("jawOpen", 0.0)

        eye_squeeze = max(eye_squint, eye_blink * 0.85)
        cry_score = min(
            1.0,
            0.35 * mouth_frown + 0.30 * brow_inner_up + 0.25 * eye_squeeze + 0.15 * max(brow_down, mouth_lower_down),
        )
        sad_score = min(
            1.0,
            0.50 * brow_inner_up + 0.45 * mouth_frown + 0.20 * max(mouth_press, mouth_lower_down),
        )
        frown = min(1.0, max(mouth_frown, 0.75 * brow_down + 0.25 * mouth_press))
        surprised = min(1.0, 0.45 * eye_wide + 0.35 * brow_outer_up + 0.30 * jaw_open)

        neg_max = max(cry_score, sad_score, frown)
        if smile >= 0.32 and smile >= neg_max + 0.08:
            return "smile", round(min(1.0, smile), 3)
        if cry_score >= 0.34 and mouth_frown >= 0.22 and brow_inner_up >= 0.20 and eye_squeeze >= 0.22:
            return "cry", round(min(1.0, cry_score), 3)
        if brow_inner_up >= 0.20 and (mouth_frown >= 0.15 or mouth_press >= 0.22 or mouth_lower_down >= 0.20) and sad_score >= 0.30:
            return "sad", round(min(1.0, sad_score), 3)
        if brow_inner_up >= 0.36 and smile < 0.20:
            return "sad", round(min(1.0, brow_inner_up), 3)
        if frown >= 0.30 and frown >= smile + 0.08:
            return "frown", round(min(1.0, frown), 3)
        if surprised >= 0.36 and eye_wide >= 0.22 and smile < 0.30:
            return "surprised", round(min(1.0, surprised), 3)
        neutral = max(0.30, min(0.95, 1.0 - max(smile, neg_max, surprised)))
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
        _, left_eye_bot_y = _lm_xy(landmarks, 145)
        _, right_eye_bot_y = _lm_xy(landmarks, 374)
        _, left_brow_y = _lm_xy(landmarks, 107)
        _, right_brow_y = _lm_xy(landmarks, 336)
        _, left_outer_brow_y = _lm_xy(landmarks, 70)
        _, right_outer_brow_y = _lm_xy(landmarks, 300)
    except (IndexError, KeyError, TypeError, ValueError, AttributeError):
        return "unknown", None

    lip_mid_y = 0.5 * (upper_lip_y + lower_lip_y)
    corner_mid_y = 0.5 * (corner_ly + corner_ry)
    # In normalized image coordinates, smaller y is higher on the face.
    corner_lift = (lip_mid_y - corner_mid_y) / iod
    brow_eye_gap = 0.5 * ((left_eye_top_y - left_brow_y) + (right_eye_top_y - right_brow_y)) / iod
    inner_brow_lift = 0.5 * ((left_outer_brow_y - left_brow_y) + (right_outer_brow_y - right_brow_y)) / iod
    eye_open = 0.5 * ((left_eye_bot_y - left_eye_top_y) + (right_eye_bot_y - right_eye_top_y)) / iod
    mouth_open = abs(lower_lip_y - upper_lip_y) / iod

    if corner_lift >= 0.038:
        score = min(0.95, max(0.45, 0.45 + (corner_lift - 0.038) * 6.0))
        return "smile", round(score, 3)
    if corner_lift <= -0.025 and inner_brow_lift >= 0.025 and eye_open <= 0.045:
        score = min(0.95, max(0.55, 0.55 + (-0.025 - corner_lift) * 6.0 + inner_brow_lift * 2.0))
        return "cry", round(score, 3)
    if (corner_lift <= -0.018 and inner_brow_lift >= 0.020) or inner_brow_lift >= 0.045:
        score = min(0.95, max(0.45, 0.45 + max(0.0, (-0.018 - corner_lift) * 6.0) + inner_brow_lift * 2.5))
        return "sad", round(score, 3)
    if corner_lift <= -0.025 or brow_eye_gap <= 0.085:
        droop_term = max(0.0, (-0.025 - corner_lift) * 6.0)
        brow_term = max(0.0, (0.085 - brow_eye_gap) * 6.0)
        score = min(0.95, max(0.40, 0.40 + max(droop_term, brow_term)))
        return "frown", round(score, 3)
    if mouth_open >= 0.14 and brow_eye_gap >= 0.16:
        score = min(0.95, max(0.45, 0.45 + (mouth_open - 0.14) * 3.0))
        return "surprised", round(score, 3)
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
        mismatch_frames=None,
        min_similarity=DEFAULT_MIN_SIMILARITY,
    ):
        self.lock = threading.RLock()
        self.store = store if store is not None else FaceProfileStore()
        self.confirm_frames = max(1, int(confirm_frames))
        self.lost_frames = max(1, int(lost_frames))
        self.lost_timeout_s = float(lost_timeout_s)
        self.expr_confirm_frames = max(1, int(expr_confirm_frames))
        self.mismatch_frames = max(1, int(mismatch_frames if mismatch_frames is not None else self.confirm_frames))
        self.min_similarity = float(min_similarity)

        self.sequence = 0
        self.active_user_id = None
        self.active_cue = "unknown"
        self.active_score = None
        self.last_match_reason = "init"
        self.last_similarity = None
        self.last_backend_ok = False

        self._pending_uid = None
        self._pending_streak = 0
        self._lost_streak = 0
        self._last_face_at = None

        self._pending_cue = None
        self._pending_cue_streak = 0
        self._expr_lost_streak = 0

        self._recent_embeddings = deque(maxlen=10)
        self._last_embedding_at = None
        self._face_visible_now = False
        self._no_embedding_streak = 0
        self._unrecognized_streak = 0
        self._session_locked = False
        self._locked_user_id = None
        self._locked_guest_embedding = None
        self._mismatch_streak = 0
        self._person_changed = False
        self._preview_jpeg = None
        self._preview_at = None

    def set_preview_jpeg(self, jpeg_bytes, now=None):
        """Store the latest preview JPEG in RAM only (never persisted or broadcast over TCP/WS)."""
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

    def observe_features(self, embedding, expr_cue, expr_score, now):
        """Process one observation and return `(face_identified_event, expression_observed_event)`."""
        with self.lock:
            self.sequence += 1
            if embedding is not None:
                try:
                    arr = np.asarray(embedding, dtype=float)
                    if arr.ndim == 1 and arr.size > 0 and np.isfinite(arr).all():
                        if self._recent_embeddings and (
                            self._recent_embeddings[-1].shape != arr.shape
                            or _vector_similarity(self._recent_embeddings[-1], arr) < 0.78
                        ):
                            self._recent_embeddings.clear()
                        self._recent_embeddings.append(arr)
                        self._last_embedding_at = now
                        self._face_visible_now = True
                        self._no_embedding_streak = 0
                except (TypeError, ValueError):
                    pass
            else:
                self._face_visible_now = False
                self._no_embedding_streak += 1
                if self._no_embedding_streak >= 3:
                    self._recent_embeddings.clear()

            match = self.store.identify(embedding, min_similarity=self.min_similarity)
            self.last_match_reason = match.reason
            self.last_similarity = match.similarity

            if embedding is not None and match.user_id is None:
                self._unrecognized_streak += 1
            else:
                self._unrecognized_streak = 0

            if self._session_locked and not self._person_changed and embedding is not None:
                different_person = False
                if self._locked_user_id is not None:
                    if match.user_id is not None:
                        different_person = (match.user_id != self._locked_user_id)
                    elif match.reason == "below_threshold" and match.similarity is not None:
                        different_person = match.similarity < (self.min_similarity - 0.04)
                    else:
                        # Ambiguous margin or missing similarity must not kick the learner back to Home.
                        different_person = False
                elif self._locked_guest_embedding is not None:
                    if match.user_id is not None:
                        different_person = True
                    else:
                        try:
                            sim = _vector_similarity(
                                np.asarray(embedding, dtype=float),
                                self._locked_guest_embedding,
                            )
                            different_person = sim < min(self.min_similarity, 0.85)
                        except (TypeError, ValueError):
                            different_person = False
                if different_person:
                    self._mismatch_streak += 1
                    if self._mismatch_streak >= self.mismatch_frames:
                        self._person_changed = True
                else:
                    self._mismatch_streak = 0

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
            elif (
                self.active_user_id is not None
                and embedding is not None
                and match.reason == "ambiguous_margin"
            ):
                # Keep the already-confirmed learner steady instead of flickering on ambiguous margin.
                self._pending_uid = None
                self._pending_streak = 0
                self._lost_streak = 0
                self._last_face_at = now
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
            self._recent_embeddings.clear()
            self.sequence += 1
            return count, {
                "type": "face.identified",
                "source": SOURCE_NAME,
                "user_id": None,
                "frame_sequence": self.sequence,
            }

    def status_snapshot(self, now=None):
        """Return safe, embedding-free status for the local Face Recognition Check screen."""
        with self.lock:
            now = time.monotonic() if now is None else now
            face_visible = (
                self._face_visible_now
                and self._last_embedding_at is not None
                and (now - self._last_embedding_at) < 1.5
            )
            sample_count = len(self._recent_embeddings) if face_visible else 0
            return {
                "face_visible": face_visible,
                "sample_count": sample_count,
                "required_samples": MIN_ENROLL_SAMPLES,
                "ready_to_enroll": face_visible and sample_count >= MIN_ENROLL_SAMPLES,
                "unrecognized_face_visible": face_visible and self._unrecognized_streak >= 2,
                "active_user_id": self.active_user_id,
                "pending_user_id": self._pending_uid,
                "pending_streak": self._pending_streak,
                "last_match_reason": self.last_match_reason,
                "last_similarity": self.last_similarity,
                "session_locked": self._session_locked,
                "locked_user_id": self._locked_user_id,
                "person_changed": self._person_changed,
                "cue": self.active_cue,
                "score": self.active_score,
                "profiles_count": len(self.store.list_profiles()),
                "backend_connected": self.last_backend_ok,
            }

    def lock_session(self, user_id=None):
        """Remember who started the active session so a different face triggers return-to-home."""
        with self.lock:
            self._session_locked = True
            self._person_changed = False
            self._mismatch_streak = 0
            uid = user_id.strip() if isinstance(user_id, str) and user_id.strip() and user_id.strip().lower() != "guest" else None
            self._locked_user_id = uid or self.active_user_id
            if self._locked_user_id is None and len(self._recent_embeddings) > 0:
                self._locked_guest_embedding = np.mean(np.stack(list(self._recent_embeddings), axis=0), axis=0)
            else:
                self._locked_guest_embedding = None
            return self.status_snapshot()

    def unlock_session(self):
        """Clear active session lock when returning to Home."""
        with self.lock:
            self._session_locked = False
            self._locked_user_id = None
            self._locked_guest_embedding = None
            self._mismatch_streak = 0
            self._person_changed = False
            return self.status_snapshot()

    def reset_active(self, *, clear_samples=False):
        """Clear current active identity so pressing Start Learning runs a fresh face check."""
        with self.lock:
            self._session_locked = False
            self._locked_user_id = None
            self._locked_guest_embedding = None
            self._mismatch_streak = 0
            self._person_changed = False
            self._unrecognized_streak = 0
            self.active_user_id = None
            self._pending_uid = None
            self._pending_streak = 0
            self._lost_streak = 0
            self.last_match_reason = "recheck"
            if clear_samples:
                self._recent_embeddings.clear()
            self.sequence += 1
            return {
                "type": "face.identified",
                "source": SOURCE_NAME,
                "user_id": None,
                "frame_sequence": self.sequence,
            }

    def _next_user_id(self):
        existing = {p["user_id"] for p in self.store.list_profiles()}
        idx = 1
        while True:
            candidate = f"learner_{idx:02d}"
            if candidate not in existing:
                return candidate
            idx += 1

    def enroll_from_recent(self, *, user_id=None, level="beginner", consented=False):
        """Enroll the current visible face from buffered landmark geometry vectors."""
        if consented is not True:
            raise ValueError("Explicit consent (consented=True) is required before enrolling.")
        with self.lock:
            if not self._face_visible_now or len(self._recent_embeddings) < MIN_ENROLL_SAMPLES:
                raise ValueError(
                    f"Hold still in front of the camera ({len(self._recent_embeddings)}/{MIN_ENROLL_SAMPLES} samples)."
                )
            samples = list(self._recent_embeddings)
            centroid = np.mean(np.stack(samples, axis=0), axis=0)
            existing_uid, _ = self.store.closest_profile(
                centroid, min_similarity=max(0.90, self.min_similarity - 0.015)
            )
            if existing_uid is not None:
                meta = self.store.profile_metadata(existing_uid)
                self.active_user_id = existing_uid
                self._pending_uid = None
                self._pending_streak = 0
                self._lost_streak = 0
                self._last_face_at = time.monotonic()
                self.last_match_reason = "matched"
                self.sequence += 1
                face_event = {
                    "type": "face.identified",
                    "source": SOURCE_NAME,
                    "user_id": self.active_user_id,
                    "frame_sequence": self.sequence,
                }
                return meta, face_event, False

            uid = user_id if user_id is not None else self._next_user_id()
            meta = self.store.enroll(uid, level, samples, consented=True)
            self.active_user_id = meta["user_id"]
            self._pending_uid = None
            self._pending_streak = 0
            self._lost_streak = 0
            self._last_face_at = time.monotonic()
            self.last_match_reason = "matched"
            self.sequence += 1
            face_event = {
                "type": "face.identified",
                "source": SOURCE_NAME,
                "user_id": self.active_user_id,
                "frame_sequence": self.sequence,
            }
            return meta, face_event, True


class FaceHTTP(BaseHTTPRequestHandler):
    """Loopback-only HTTP interface for Face Recognition Check and opt-in enrollment."""

    def _origin(self):
        origin = self.headers.get("Origin")
        return origin if origin in ORIGINS else None

    def _referer_ok(self):
        if self._origin() is not None:
            return True
        ref = self.headers.get("Referer") or ""
        try:
            parsed = urlsplit(ref)
            return f"{parsed.scheme}://{parsed.netloc}" in ORIGINS
        except ValueError:
            return False

    def _send(self, code, data):
        content = json.dumps(data, separators=(",", ":")).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if self._origin():
            self.send_header("Access-Control-Allow-Origin", self._origin())
            self.send_header("Vary", "Origin")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        try:
            self.wfile.write(content)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass

    def do_OPTIONS(self):
        if self._origin() is None or self.path not in ("/recheck", "/enroll", "/delete", "/session-lock", "/session-unlock"):
            self.send_error(403)
            return
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", self._origin())
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def _send_empty(self, code):
        try:
            self.send_response(code)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", "0")
            self.end_headers()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass

    def do_GET(self):
        route = urlsplit(self.path).path
        if route == "/preview.jpg":
            if not self._referer_ok():
                self._send_empty(403)
                return
            jpeg = self.server.face_state.get_preview_jpeg()
            if jpeg is None:
                self._send_empty(503)
                return
            try:
                self.send_response(200)
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Length", str(len(jpeg)))
                self.end_headers()
                self.wfile.write(jpeg)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                pass
            return
        if route != "/status" or self._origin() is None:
            self._send_empty(403)
            return
        self._send(200, self.server.face_state.status_snapshot())

    def do_POST(self):
        if self._origin() is None or self.path not in ("/recheck", "/enroll", "/delete", "/session-lock", "/session-unlock"):
            self.send_error(403)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length < 0 or length > 1024:
                raise ValueError("Invalid payload size")
            raw = self.rfile.read(length) if length > 0 else b"{}"
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise ValueError("Expected JSON object")
            state = self.server.face_state
            post_fn = self.server.post_fn
            if self.path == "/session-lock":
                self._send(200, state.lock_session(user_id=data.get("user_id")))
                return
            if self.path == "/session-unlock":
                self._send(200, state.unlock_session())
                return
            if self.path == "/recheck":
                face_ev = state.reset_active(clear_samples=bool(data.get("clear_samples", False)))
                if post_fn is not None:
                    state.last_backend_ok = post_fn(face_ev)
                self._send(200, state.status_snapshot())
                return
            if self.path == "/enroll":
                meta, face_ev, created = state.enroll_from_recent(
                    user_id=data.get("user_id"),
                    level=data.get("level", "beginner"),
                    consented=data.get("consented") is True,
                )
                if post_fn is not None:
                    state.last_backend_ok = post_fn(face_ev)
                self._send(200, {"ok": True, "created": created, "profile": meta, **state.status_snapshot()})
                return
            if self.path == "/delete":
                uid = data.get("user_id")
                removed, face_ev = state.delete_profile(uid)
                if post_fn is not None:
                    state.last_backend_ok = post_fn(face_ev)
                self._send(200, {"ok": True, "removed": removed, **state.status_snapshot()})
                return
        except (ValueError, TypeError, OverflowError, json.JSONDecodeError) as exc:
            self._send(422, {"error": str(exc)[:180]})

    def log_message(self, *_):
        pass


class _FaceHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def start_face_http_server(face_state, *, port=FACE_HTTP_PORT, post_fn=post_backend):
    """Start loopback HTTP server for FaceCheckScreen check/enrollment."""
    http = _FaceHTTPServer((HOST, port), FaceHTTP)
    http.face_state = face_state
    http.post_fn = post_fn
    thread = threading.Thread(target=http.serve_forever, daemon=True)
    thread.start()
    return http, thread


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


def enroll_from_camera(camera_index, model_path, store_path, user_id, level, consented, samples=10, backend="auto"):
    """Capture normalized landmark vectors only (no images saved) for a consenting adult."""
    if not consented:
        raise ValueError("Pass --consenting-adult to confirm explicit adult enrollment consent.")
    import cv2
    import mediapipe as mp

    if not model_path.is_file() or model_path.stat().st_size < 100_000:
        raise RuntimeError("Face model missing. First run Download-Gaze-Model.cmd or download_face_model.py.")

    cap = _open_camera_with_fallback(camera_index, backend=backend)
    if cap is None:
        raise RuntimeError(
            f"Face camera {camera_index} cannot open. Close gaze_tracker.py first if it owns camera {camera_index}, "
            "or run `.\\run cameras` to check available indices (Camo Studio / webcam)."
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


def _render_face_preview(cv2_mod, frame, result, active_user_id, cue=None):
    """Draw visible MediaPipe face landmarks and bounding box onto a mirrored preview copy."""
    vis = cv2_mod.flip(frame, 1)
    h, w = vis.shape[:2]
    if w > 480:
        scale = 480.0 / w
        vis = cv2_mod.resize(vis, (480, max(1, int(h * scale))))
        h, w = vis.shape[:2]
    faces = getattr(result, "face_landmarks", None) if result is not None else None
    if faces:
        lm_list = faces[0]
        color = (76, 187, 100) if active_user_id else (245, 179, 66)
        xs = []
        ys = []
        for idx, lm in enumerate(lm_list):
            px = int((1.0 - lm.x) * w)
            py = int(lm.y * h)
            if 0 <= px < w and 0 <= py < h:
                xs.append(px)
                ys.append(py)
                radius = 2 if idx in _KEY_LANDMARK_SET else 1
                cv2_mod.circle(vis, (px, py), radius, color, -1)
        if xs and ys:
            pad = 10
            x1 = max(0, min(xs) - pad)
            y1 = max(0, min(ys) - pad)
            x2 = min(w - 1, max(xs) + pad)
            y2 = min(h - 1, max(ys) + pad)
            cv2_mod.rectangle(vis, (x1, y1), (x2, y2), color, 2)
        if len(lm_list) >= 478:
            for iris_idx in (468, 473):
                iris_lm = lm_list[iris_idx]
                ix = int((1.0 - iris_lm.x) * w)
                iy = int(iris_lm.y * h)
                if 0 <= ix < w and 0 <= iy < h:
                    cv2_mod.circle(vis, (ix, iy), 5, (0, 225, 255), 2)
                    cv2_mod.circle(vis, (ix, iy), 2, (255, 255, 0), -1)
        cue_suffix = f" | {cue}" if cue and cue != "unknown" else ""
        label = (f"MediaPipe: {active_user_id}{cue_suffix}" if active_user_id
                 else f"MediaPipe: Face Detected{cue_suffix}")
        cv2_mod.putText(vis, label, (10, 24), cv2_mod.FONT_HERSHEY_SIMPLEX, 0.56, color, 2)
    else:
        cv2_mod.putText(vis, "MediaPipe: No face in view", (10, 24), cv2_mod.FONT_HERSHEY_SIMPLEX, 0.58, (200, 200, 200), 2)
    enc_ok, buf = cv2_mod.imencode(".jpg", vis, [int(cv2_mod.IMWRITE_JPEG_QUALITY), 78])
    return buf.tobytes() if enc_ok else None


_KEY_LANDMARK_SET = frozenset({
    1, 10, 13, 14, 33, 61, 70, 98, 107, 133, 152, 159, 168, 172,
    234, 263, 291, 300, 327, 336, 362, 386, 397, 454,
})


def _open_camera_with_fallback(camera_index, backend="auto", warmup_seconds=3.0):
    """Open a face camera trying MSMF first on Windows (Camo Studio ready), then DSHOW."""
    import cv2
    if sys.platform != "win32":
        candidates = [("ANY", cv2.CAP_ANY)]
    elif backend == "msmf":
        candidates = [("MSMF", cv2.CAP_MSMF)]
    elif backend == "dshow":
        candidates = [("DSHOW", cv2.CAP_DSHOW)]
    else:
        candidates = [("MSMF", cv2.CAP_MSMF), ("DSHOW", cv2.CAP_DSHOW)]

    for name, flag in candidates:
        cap = cv2.VideoCapture(camera_index, flag)
        if not cap.isOpened():
            cap.release()
            continue
        deadline = time.monotonic() + warmup_seconds
        while time.monotonic() < deadline:
            ok, frame = cap.read()
            if ok and frame is not None and float(frame.mean()) > 2.0:
                print(f"Opened face camera {camera_index} via {name}.", flush=True)
                return cap
            time.sleep(0.05)
        cap.release()
    return None


def _fetch_yolo_raw_frame(cv2_mod):
    req = Request(
        "http://127.0.0.1:8767/hand-frame",
        headers={"X-HCI-Sensor-Client": "local-hand-landmarker-v1"},
    )
    try:
        with urlopen(req, timeout=0.35) as resp:
            if resp.status != 200:
                return None
            raw = resp.read()
        arr = np.frombuffer(raw, dtype=np.uint8)
        return cv2_mod.imdecode(arr, cv2_mod.IMREAD_COLOR)
    except (HTTPError, URLError, OSError, ValueError):
        return None


def run_live(args):
    import cv2
    import mediapipe as mp

    if not args.model.is_file() or args.model.stat().st_size < 100_000:
        raise RuntimeError("Face model missing. First run Download-Gaze-Model.cmd or download_face_model.py.")

    backend = getattr(args, "backend", "auto")
    cap = None
    active_cam = args.camera
    use_yolo_stream = False
    if args.camera == 0 and _fetch_yolo_raw_frame(cv2) is not None:
        use_yolo_stream = True
        print("NOTE: YOLO stream (:8767) is already active on camera 0; sharing it instead of reopening camera 0.", flush=True)
    else:
        cap = _open_camera_with_fallback(args.camera, backend=backend)
        if cap is None and args.camera != 0:
            if _fetch_yolo_raw_frame(cv2) is not None:
                use_yolo_stream = True
            else:
                cap = _open_camera_with_fallback(0, backend=backend)
                if cap is not None:
                    active_cam = 0
        if cap is None and not use_yolo_stream:
            if _fetch_yolo_raw_frame(cv2) is not None:
                use_yolo_stream = True
            else:
                raise RuntimeError(
                    f"Face camera {args.camera} cannot open. If gaze_tracker.py owns camera {args.camera}, "
                    "run `.\\run face-gaze` instead; or if YOLO owns camera 0, "
                    "ensure YOLO preview stream (:8767) is active."
                )

    store = FaceProfileStore(args.store)
    state = FaceMonitorState(
        store=store,
        confirm_frames=3,
        lost_frames=10,
        lost_timeout_s=3.5,
        mismatch_frames=8,
    )
    http, http_thread = start_face_http_server(state, port=args.http_port, post_fn=post_backend)
    print(f"Face check HTTP: http://{HOST}:{args.http_port} (browser origin restricted)", flush=True)
    source_desc = "shared YOLO stream (:8767)" if use_yolo_stream else f"camera {active_cam}"
    print(f"Face monitor active using {source_desc}. Enrolled profiles: {[p['user_id'] for p in store.list_profiles()]}")
    print("Privacy: no face images or embeddings are recorded or sent to backend; unknown faces map to Guest.", flush=True)

    started = time.monotonic()
    last_ts = -1
    last_send = 0.0
    last_log = 0.0
    last_preview = 0.0

    try:
        with create_face_landmarker(mp, args.model, num_faces=2, enable_blendshapes=True) as landmarker:
            while True:
                if use_yolo_stream:
                    frame = _fetch_yolo_raw_frame(cv2)
                    ok = frame is not None
                else:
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
                    if now - last_preview >= 0.12:
                        jpeg = _render_face_preview(cv2, frame, res, state.active_user_id, state.active_cue)
                        if jpeg:
                            state.set_preview_jpeg(jpeg, now=now)
                        last_preview = now

                if now - last_send >= 0.15:
                    ok_face = post_backend(face_ev)
                    ok_expr = post_backend(expr_ev)
                    state.last_backend_ok = ok_face and ok_expr
                    last_send = now
                if now - last_log >= 3.0:
                    print(
                        f"user={state.active_user_id or 'guest'} ({state.last_match_reason}, sim={state.last_similarity}) "
                        f"cue={state.active_cue} score={state.active_score} backend={state.last_backend_ok}",
                        flush=True,
                    )
                    last_log = now
    except KeyboardInterrupt:
        print("Face monitor stopped.", flush=True)
    finally:
        if cap is not None:
            cap.release()
        http.shutdown()
        http.server_close()
        http_thread.join(timeout=2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--camera", type=int, default=1, help="Player-facing webcam index (shared with gaze when --with-face is used)")
    parser.add_argument("--backend", choices=("auto", "msmf", "dshow"), default="auto",
                        help="Windows camera backend (auto tries MSMF first for Camo Studio, then DSHOW)")
    parser.add_argument("--model", type=Path, default=Path("models/face_landmarker.task"))
    parser.add_argument("--store", type=Path, default=DEFAULT_STORE_PATH)
    parser.add_argument("--http-port", type=int, default=FACE_HTTP_PORT, help="Localhost HTTP port for face check & opt-in enrollment")
    parser.add_argument("--enroll", metavar="USER_ID", help="Enroll a consenting adult demo profile (e.g. learner_01)")
    parser.add_argument("--level", choices=("guest", "beginner", "advanced"), default="beginner")
    parser.add_argument("--consenting-adult", action="store_true", help="Required explicit consent flag for local enrollment")
    parser.add_argument("--samples", type=int, default=10)
    parser.add_argument("--delete", metavar="USER_ID", help="Delete and withdraw an enrolled profile")
    parser.add_argument("--dedupe", action="store_true", help="Remove duplicate profiles of the same face (keeps earliest)")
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
        if args.dedupe:
            store = FaceProfileStore(args.store)
            summary = store.dedupe_profiles()
            print(json.dumps(summary, indent=2))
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
                args.enroll, args.level, args.consenting_adult,
                samples=args.samples, backend=args.backend,
            )
            return 0
        run_live(args)
        return 0
    except (OSError, RuntimeError, ValueError, ImportError) as exc:
        print(f"FACE MONITOR ERROR: {exc}", file=sys.stderr, flush=True)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
