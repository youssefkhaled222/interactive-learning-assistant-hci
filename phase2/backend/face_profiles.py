"""Local-only, opt-in facial geometry enrollment and matching.

Privacy & safety boundaries:
- Requires explicit consenting adult enrollment (`consented=True`).
- Stores ONLY compact normalized landmark geometry vectors under `templates/local/`
  (gitignored). Never stores raw images, video frames, real names, or demographic
  attributes (no gender/age/emotion labels in profile storage).
- Supports immediate deletion and full withdrawal of enrolled profiles.
- Returns `None` (maps to Guest) whenever similarity is below threshold or ambiguous.
"""
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

import numpy as np

DEFAULT_STORE_PATH = Path(__file__).resolve().parents[1] / "templates" / "local" / "face_profiles.json"
VALID_LEVELS = ("guest", "beginner", "advanced")
USER_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,39}$")

MIN_ENROLL_SAMPLES = 5
MAX_ENROLL_SAMPLES = 30
MIN_INTEROCULAR_DIST = 0.03
MAX_INTRA_SAMPLE_SPREAD = 0.25
DEFAULT_MIN_SIMILARITY = 0.945
DEFAULT_MIN_MARGIN = 0.025

# Rigid / structural MediaPipe Face Mesh landmark indices (468+ points).
_STRUCTURAL_INDICES = (
    1,    # nose tip
    10,   # forehead top
    33,   # left eye outer
    70,   # left brow outer
    98,   # nose alar left
    107,  # left brow inner
    133,  # left eye inner
    152,  # chin
    168,  # nose bridge
    172,  # left jaw
    234,  # left cheekbone
    263,  # right eye outer
    300,  # right brow outer
    327,  # nose alar right
    336,  # right brow inner
    362,  # right eye inner
    397,  # right jaw
    454,  # right cheekbone
)

_PAIRWISE_LANDMARKS = (
    (33, 133),   # left eye width
    (362, 263),  # right eye width
    (133, 362),  # inner inter-ocular gap
    (98, 327),   # nose width
    (168, 1),    # nose bridge length
    (1, 152),    # nose tip to chin
    (10, 168),   # forehead to bridge
    (10, 152),   # total face height
    (234, 454),  # cheekbone width
    (172, 397),  # jaw width
    (70, 300),   # outer brow span
    (107, 336),  # inner brow span
    (234, 152),  # left cheek to chin
    (454, 152),  # right cheek to chin
    (33, 172),   # left eye to jaw
    (263, 397),  # right eye to jaw
)


@dataclass(frozen=True)
class FaceMatch:
    """Result of comparing an observed face vector against local enrolled profiles."""
    user_id: str | None
    level: str
    similarity: float | None
    second_similarity: float | None
    reason: str


def _xy(landmark):
    if isinstance(landmark, (tuple, list)):
        x, y = float(landmark[0]), float(landmark[1])
    elif isinstance(landmark, dict):
        x, y = float(landmark["x"]), float(landmark["y"])
    else:
        x, y = float(landmark.x), float(landmark.y)
    if not (math.isfinite(x) and math.isfinite(y)):
        raise ValueError("Non-finite landmark coordinate")
    if not (-0.2 <= x <= 1.2 and -0.2 <= y <= 1.2):
        raise ValueError("Landmark coordinate out of normalized image bounds")
    return np.array([x, y], dtype=float)


def extract_face_embedding(landmarks):
    """Return a unit-normalized geometric vector from 468+ face landmarks, or None."""
    if landmarks is None or len(landmarks) < 468:
        return None
    try:
        pts = {idx: _xy(landmarks[idx]) for idx in _STRUCTURAL_INDICES}
    except (IndexError, KeyError, TypeError, ValueError, AttributeError):
        return None

    left_eye = 0.5 * (pts[33] + pts[133])
    right_eye = 0.5 * (pts[362] + pts[263])
    eye_vec = right_eye - left_eye
    iod = float(np.linalg.norm(eye_vec))
    if not math.isfinite(iod) or iod < MIN_INTEROCULAR_DIST:
        return None

    midpoint = 0.5 * (left_eye + right_eye)
    angle = math.atan2(eye_vec[1], eye_vec[0])
    cos_a, sin_a = math.cos(-angle), math.sin(-angle)
    rot = np.array([[cos_a, -sin_a], [sin_a, cos_a]], dtype=float)

    normalized = {idx: (rot @ (pt - midpoint)) / iod for idx, pt in pts.items()}

    features = []
    for a, b in _PAIRWISE_LANDMARKS:
        features.append(float(np.linalg.norm(normalized[a] - normalized[b])))
    for idx in _STRUCTURAL_INDICES:
        vec = normalized[idx]
        features.extend([float(vec[0]), float(vec[1])])

    arr = np.asarray(features, dtype=float)
    if not np.isfinite(arr).all() or arr.size == 0:
        return None
    return arr


def validate_user_id(user_id):
    if not isinstance(user_id, str):
        raise ValueError("user_id must be a string")
    cleaned = user_id.strip()
    if not USER_ID_RE.match(cleaned) or cleaned.lower() == "guest":
        raise ValueError(
            "user_id must be 1-40 alphanumeric/dash/underscore chars and cannot be 'guest'"
        )
    return cleaned


def validate_level(level):
    if level not in VALID_LEVELS:
        raise ValueError(f"level must be one of {VALID_LEVELS}")
    return level


def _normalize_vector(vec):
    arr = np.asarray(vec, dtype=float)
    if arr.ndim != 1 or arr.size == 0 or not np.isfinite(arr).all():
        raise ValueError("Embedding must be a finite 1D vector")
    if float(np.linalg.norm(arr)) <= 1e-8:
        raise ValueError("Embedding cannot be zero")
    return arr


def _vector_similarity(vec_a, vec_b):
    rms_diff = float(np.sqrt(np.mean((vec_a - vec_b) ** 2)))
    return 1.0 / (1.0 + rms_diff)


class FaceProfileStore:
    """Persistent local store for consented adult demo face-geometry profiles."""

    def __init__(self, path=DEFAULT_STORE_PATH):
        self.path = Path(path)
        self._profiles = {}
        self.load()

    def load(self):
        self._profiles = {}
        if not self.path.is_file():
            return
        raw = json.loads(self.path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict) or raw.get("version") != 1:
            raise ValueError("Unsupported face profile store format")
        profiles = raw.get("profiles")
        if not isinstance(profiles, dict):
            raise ValueError("Invalid profiles map in store")
        for key, item in profiles.items():
            if not isinstance(item, dict):
                raise ValueError("Invalid profile record")
            if item.get("consented") is not True:
                continue  # Ignore unconsented records.
            uid = validate_user_id(item.get("user_id", key))
            level = validate_level(item.get("level"))
            emb = _normalize_vector(item.get("embedding"))
            samples = item.get("sample_count", 0)
            if type(samples) is not int or samples < 1:
                raise ValueError("Invalid sample_count in store")
            self._profiles[uid] = {
                "user_id": uid,
                "level": level,
                "consented": True,
                "sample_count": samples,
                "enrolled_at": str(item.get("enrolled_at", "")),
                "embedding": emb,
            }

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": 1,
            "profiles": {
                uid: {
                    "user_id": rec["user_id"],
                    "level": rec["level"],
                    "consented": True,
                    "sample_count": rec["sample_count"],
                    "enrolled_at": rec["enrolled_at"],
                    "embedding": [round(float(x), 6) for x in rec["embedding"]],
                }
                for uid, rec in sorted(self._profiles.items())
            },
        }
        serialized = json.dumps(payload, indent=2) + "\n"
        with NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=self.path.parent, prefix=".face-profiles-", delete=False
        ) as tmp:
            tmp_path = Path(tmp.name)
            tmp.write(serialized)
        try:
            os.replace(tmp_path, self.path)
        finally:
            if tmp_path.exists():
                tmp_path.unlink()

    def enroll(self, user_id, level, embeddings, *, consented=False):
        """Enroll or update a consenting adult demo profile from landmark vectors."""
        if consented is not True:
            raise ValueError("Explicit consent (consented=True) is required before enrollment")
        uid = validate_user_id(user_id)
        lvl = validate_level(level)
        if not isinstance(embeddings, (list, tuple)) or len(embeddings) < MIN_ENROLL_SAMPLES:
            raise ValueError(f"At least {MIN_ENROLL_SAMPLES} valid face samples are required")
        if len(embeddings) > MAX_ENROLL_SAMPLES:
            embeddings = embeddings[:MAX_ENROLL_SAMPLES]

        normalized = [_normalize_vector(e) for e in embeddings]
        dim = normalized[0].shape[0]
        if any(e.shape[0] != dim for e in normalized):
            raise ValueError("Inconsistent embedding dimensions during enrollment")

        stack = np.stack(normalized, axis=0)
        centroid = _normalize_vector(np.mean(stack, axis=0))
        similarities = [_vector_similarity(sample, centroid) for sample in normalized]
        if min(similarities) < (1.0 - MAX_INTRA_SAMPLE_SPREAD):
            raise ValueError("Enrollment samples varied too much; hold still and retry")

        self._profiles[uid] = {
            "user_id": uid,
            "level": lvl,
            "consented": True,
            "sample_count": len(normalized),
            "enrolled_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "embedding": centroid,
        }
        self.save()
        return self.profile_metadata(uid)

    def delete_profile(self, user_id):
        """Immediately delete and withdraw a single enrolled profile."""
        uid = validate_user_id(user_id)
        existed = self._profiles.pop(uid, None) is not None
        if existed:
            self.save()
        return existed

    def withdraw_all(self):
        """Immediately delete all locally enrolled profiles and remove the store file."""
        count = len(self._profiles)
        self._profiles.clear()
        if self.path.is_file():
            self.path.unlink()
        return count

    def profile_metadata(self, user_id):
        rec = self._profiles.get(user_id)
        if rec is None:
            return None
        return {
            "user_id": rec["user_id"],
            "level": rec["level"],
            "consented": rec["consented"],
            "sample_count": rec["sample_count"],
            "enrolled_at": rec["enrolled_at"],
        }

    def list_profiles(self):
        return [self.profile_metadata(uid) for uid in sorted(self._profiles)]

    def level_for(self, user_id):
        rec = self._profiles.get(user_id)
        return rec["level"] if rec is not None else None

    def closest_profile(self, embedding, *, min_similarity=DEFAULT_MIN_SIMILARITY):
        """Return `(user_id, similarity)` for the closest enrolled profile >= threshold, or `(None, best_sim)`."""
        if not self._profiles or embedding is None:
            return None, None
        try:
            vec = _normalize_vector(embedding)
        except ValueError:
            return None, None
        best_uid = None
        best_sim = None
        for uid, rec in self._profiles.items():
            if rec["embedding"].shape != vec.shape:
                continue
            sim = _vector_similarity(vec, rec["embedding"])
            if best_sim is None or sim > best_sim:
                best_sim = sim
                best_uid = uid
        if best_uid is not None and best_sim >= min_similarity:
            return best_uid, round(best_sim, 4)
        return None, (round(best_sim, 4) if best_sim is not None else None)

    def dedupe_profiles(self, *, min_similarity=0.94):
        """Remove duplicate profiles of the same face, keeping the earliest enrolled ID in each cluster."""
        ordered = sorted(
            self._profiles.items(),
            key=lambda kv: (kv[1].get("enrolled_at", ""), kv[0]),
        )
        kept = {}
        removed = []
        for uid, rec in ordered:
            dup_of = None
            for kept_uid, kept_rec in kept.items():
                if kept_rec["embedding"].shape == rec["embedding"].shape:
                    if _vector_similarity(rec["embedding"], kept_rec["embedding"]) >= min_similarity:
                        dup_of = kept_uid
                        break
            if dup_of is not None:
                removed.append({"removed": uid, "kept": dup_of})
            else:
                kept[uid] = rec
        if removed:
            self._profiles = kept
            self.save()
        return {"kept": sorted(kept.keys()), "removed": removed}

    def identify(self, embedding, *, min_similarity=DEFAULT_MIN_SIMILARITY, min_margin=DEFAULT_MIN_MARGIN):
        """Match an observed face vector against enrolled profiles; return None -> Guest on uncertainty."""
        if not self._profiles:
            return FaceMatch(None, "guest", None, None, "no_enrolled_profiles")
        if embedding is None:
            return FaceMatch(None, "guest", None, None, "no_face")
        try:
            vec = _normalize_vector(embedding)
        except ValueError:
            return FaceMatch(None, "guest", None, None, "invalid_embedding")

        scored = []
        for uid, rec in self._profiles.items():
            if rec["embedding"].shape != vec.shape:
                continue
            sim = _vector_similarity(vec, rec["embedding"])
            scored.append((sim, uid, rec["level"]))
        if not scored:
            return FaceMatch(None, "guest", None, None, "dimension_mismatch")

        scored.sort(key=lambda item: item[0], reverse=True)
        best_sim, best_uid, best_level = scored[0]
        second_sim = scored[1][0] if len(scored) > 1 else None

        if best_sim < min_similarity:
            return FaceMatch(None, "guest", round(best_sim, 4),
                             round(second_sim, 4) if second_sim is not None else None,
                             "below_threshold")
        if second_sim is not None and (best_sim - second_sim) < min_margin:
            return FaceMatch(None, "guest", round(best_sim, 4), round(second_sim, 4),
                             "ambiguous_margin")

        return FaceMatch(best_uid, best_level, round(best_sim, 4),
                         round(second_sim, 4) if second_sim is not None else None,
                         "matched")
