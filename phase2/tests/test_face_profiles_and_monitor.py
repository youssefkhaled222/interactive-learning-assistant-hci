"""Unit tests for local opt-in face enrollment, debouncing, deletion, and expression cues."""
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))
from face_monitor import FaceMonitorState, estimate_expression
from face_profiles import FaceProfileStore, extract_face_embedding


def make_synthetic_landmarks(
    *,
    dx=0.0,
    dy=0.0,
    scale=1.0,
    jaw_width=0.14,
    nose_width=0.04,
    forehead_h=0.18,
    smile_lift=0.0,
    brow_drop=0.0,
):
    """Build a 478-point normalized synthetic face landmark list."""
    pts = [(0.5, 0.5) for _ in range(478)]
    base = {
        33: (-0.08, -0.04),   # left eye outer
        133: (-0.03, -0.04),  # left eye inner
        362: (0.03, -0.04),   # right eye inner
        263: (0.08, -0.04),   # right eye outer
        159: (-0.055, -0.055),
        386: (0.055, -0.055),
        70: (-0.09, -0.08 + brow_drop),
        107: (-0.03, -0.08 + brow_drop),
        336: (0.03, -0.08 + brow_drop),
        300: (0.09, -0.08 + brow_drop),
        168: (0.0, -0.03),
        1: (0.0, 0.03),
        98: (-nose_width, 0.04),
        327: (nose_width, 0.04),
        234: (-jaw_width - 0.02, 0.01),
        454: (jaw_width + 0.02, 0.01),
        172: (-jaw_width, 0.11),
        397: (jaw_width, 0.11),
        10: (0.0, -forehead_h),
        152: (0.0, 0.18),
        61: (-0.05, 0.09 - smile_lift),
        291: (0.05, 0.09 - smile_lift),
        13: (0.0, 0.085),
        14: (0.0, 0.095),
    }
    for idx, (lx, ly) in base.items():
        pts[idx] = (0.5 + dx + lx * scale, 0.5 + dy + ly * scale)
    return [SimpleNamespace(x=x, y=y) for x, y in pts]


class TestFaceProfileStore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store_path = Path(self.tmp.name) / "face_profiles.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_requires_explicit_consent_and_valid_pseudonymous_id(self):
        store = FaceProfileStore(self.store_path)
        lm = make_synthetic_landmarks()
        samples = [extract_face_embedding(lm) for _ in range(6)]
        with self.assertRaises(ValueError):
            store.enroll("learner_01", "beginner", samples, consented=False)
        for bad_id in ("", "guest", "Guest", "bad id!", "x" * 41):
            with self.subTest(bad_id=bad_id), self.assertRaises(ValueError):
                store.enroll(bad_id, "beginner", samples, consented=True)
        with self.assertRaises(ValueError):
            store.enroll("learner_01", "beginner", samples[:3], consented=True)

    def test_enroll_identify_known_unknown_and_delete(self):
        store = FaceProfileStore(self.store_path)
        person_a = [
            extract_face_embedding(make_synthetic_landmarks(dx=i * 0.005, scale=1.0 + i * 0.01))
            for i in range(6)
        ]
        person_b = [
            extract_face_embedding(
                make_synthetic_landmarks(jaw_width=0.22, nose_width=0.075, forehead_h=0.26)
            )
            for _ in range(6)
        ]
        meta = store.enroll("learner_01", "beginner", person_a, consented=True)
        self.assertEqual(meta["user_id"], "learner_01")
        self.assertEqual(meta["level"], "beginner")
        self.assertTrue(self.store_path.is_file())

        # Reload from disk and verify metadata never exposes embeddings.
        reloaded = FaceProfileStore(self.store_path)
        listed = reloaded.list_profiles()
        self.assertEqual(len(listed), 1)
        self.assertNotIn("embedding", listed[0])

        # Shifted/scaled observation of person A matches learner_01.
        query_a = extract_face_embedding(make_synthetic_landmarks(dx=-0.04, dy=0.03, scale=0.85))
        match_a = reloaded.identify(query_a)
        self.assertEqual(match_a.user_id, "learner_01")
        self.assertEqual(match_a.level, "beginner")

        # Unknown person B stays Guest.
        match_b = reloaded.identify(person_b[0])
        self.assertIsNone(match_b.user_id)
        self.assertEqual(match_b.level, "guest")

        # Deletion immediately withdraws enrollment.
        self.assertTrue(reloaded.delete_profile("learner_01"))
        self.assertFalse(reloaded.delete_profile("learner_01"))
        self.assertIsNone(reloaded.identify(query_a).user_id)

        # Withdraw all removes file.
        reloaded.enroll("learner_02", "advanced", person_b, consented=True)
        self.assertEqual(reloaded.withdraw_all(), 1)
        self.assertFalse(self.store_path.exists())

    def test_ambiguous_margin_falls_back_to_guest(self):
        store = FaceProfileStore(self.store_path)
        vec_a = [extract_face_embedding(make_synthetic_landmarks(jaw_width=0.14))] * 5
        vec_b = [extract_face_embedding(make_synthetic_landmarks(jaw_width=0.142))] * 5
        store.enroll("learner_01", "beginner", vec_a, consented=True)
        store.enroll("learner_02", "advanced", vec_b, consented=True)
        query = extract_face_embedding(make_synthetic_landmarks(jaw_width=0.141))
        match = store.identify(query)
        self.assertIsNone(match.user_id)
        self.assertEqual(match.level, "guest")
        self.assertEqual(match.reason, "ambiguous_margin")


class TestFaceMonitorDebouncingAndExpressions(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = FaceProfileStore(Path(self.tmp.name) / "profiles.json")
        self.emb_a = extract_face_embedding(make_synthetic_landmarks())
        self.emb_b = extract_face_embedding(
            make_synthetic_landmarks(jaw_width=0.22, nose_width=0.08, forehead_h=0.27)
        )
        self.store.enroll("learner_01", "beginner", [self.emb_a] * 5, consented=True)

    def tearDown(self):
        self.tmp.cleanup()

    def test_identity_debounce_lost_face_and_deletion(self):
        mon = FaceMonitorState(
            store=self.store, confirm_frames=4, lost_frames=5, lost_timeout_s=1.5, expr_confirm_frames=2
        )
        # First 3 frames must NOT jump to learner_01 prematurely.
        for i in range(3):
            face_ev, _ = mon.observe_features(self.emb_a, "neutral", 0.8, now=10.0 + i * 0.1)
            self.assertIsNone(face_ev["user_id"])

        # 4th consecutive frame confirms learner_01.
        face_ev, _ = mon.observe_features(self.emb_a, "neutral", 0.8, now=10.3)
        self.assertEqual(face_ev["user_id"], "learner_01")

        # Brief 2-frame drop does not reset to Guest.
        for i in range(2):
            face_ev, _ = mon.observe_features(None, "unknown", None, now=10.4 + i * 0.1)
            self.assertEqual(face_ev["user_id"], "learner_01")

        # Sustained face loss (>= lost_frames or timeout) returns to Guest (None).
        for i in range(4):
            face_ev, expr_ev = mon.observe_features(None, "unknown", None, now=10.6 + i * 0.1)
        self.assertIsNone(face_ev["user_id"])
        self.assertEqual(expr_ev["cue"], "unknown")
        self.assertIsNone(expr_ev["score"])

        # Re-confirm, then test immediate deletion withdrawal.
        for i in range(4):
            face_ev, _ = mon.observe_features(self.emb_a, "smile", 0.7, now=20.0 + i * 0.1)
        self.assertEqual(face_ev["user_id"], "learner_01")
        removed, cleared_ev = mon.delete_profile("learner_01")
        self.assertTrue(removed)
        self.assertIsNone(cleared_ev["user_id"])

    def test_multiple_faces_never_guesses_identity(self):
        mon = FaceMonitorState(store=self.store, confirm_frames=2)
        lm = make_synthetic_landmarks()
        multi = SimpleNamespace(face_landmarks=[lm, lm], face_blendshapes=[])
        for i in range(5):
            face_ev, expr_ev = mon.observe_result(multi, now=1.0 + i * 0.1)
            self.assertIsNone(face_ev["user_id"])
            self.assertEqual(expr_ev["cue"], "unknown")
            self.assertIsNone(expr_ev["score"])

    def test_expression_cues_from_blendshapes_and_landmarks(self):
        self.assertEqual(estimate_expression()[0], "unknown")
        self.assertIsNone(estimate_expression()[1])

        cue, score = estimate_expression(
            blendshapes={"mouthSmileLeft": 0.72, "mouthSmileRight": 0.68, "mouthFrownLeft": 0.05}
        )
        self.assertEqual(cue, "smile")
        self.assertGreaterEqual(score, 0.6)

        cue, score = estimate_expression(
            blendshapes={"mouthSmileLeft": 0.05, "mouthFrownLeft": 0.55, "mouthFrownRight": 0.50}
        )
        self.assertEqual(cue, "frown")
        self.assertGreaterEqual(score, 0.4)

        cue, score = estimate_expression(
            blendshapes={
                "browInnerUp": 0.58,
                "mouthFrownLeft": 0.42,
                "mouthFrownRight": 0.40,
                "eyeSquintLeft": 0.05,
                "eyeSquintRight": 0.05,
            }
        )
        self.assertEqual(cue, "sad")
        self.assertGreaterEqual(score, 0.3)

        cue, score = estimate_expression(
            blendshapes={
                "browInnerUp": 0.65,
                "mouthFrownLeft": 0.62,
                "mouthFrownRight": 0.60,
                "eyeSquintLeft": 0.60,
                "eyeSquintRight": 0.58,
            }
        )
        self.assertEqual(cue, "cry")
        self.assertGreaterEqual(score, 0.34)

        cue, score = estimate_expression(
            blendshapes={
                "eyeWideLeft": 0.65,
                "eyeWideRight": 0.65,
                "browOuterUpLeft": 0.55,
                "browOuterUpRight": 0.55,
                "jawOpen": 0.45,
            }
        )
        self.assertEqual(cue, "surprised")
        self.assertGreaterEqual(score, 0.36)

        cue, score = estimate_expression(
            blendshapes={"mouthSmileLeft": 0.05, "mouthFrownLeft": 0.05}
        )
        self.assertEqual(cue, "neutral")
        self.assertIsNotNone(score)

        # Geometric landmark fallback without blendshapes.
        smile_lm = make_synthetic_landmarks(smile_lift=0.025)
        frown_lm = make_synthetic_landmarks(smile_lift=-0.015, brow_drop=0.015)
        neutral_lm = make_synthetic_landmarks()
        self.assertEqual(estimate_expression(landmarks=smile_lm)[0], "smile")
        self.assertEqual(estimate_expression(landmarks=frown_lm)[0], "frown")
        self.assertEqual(estimate_expression(landmarks=neutral_lm)[0], "neutral")

    def test_recheck_and_live_enroll_from_recent_samples(self):
        mon = FaceMonitorState(store=self.store, confirm_frames=2)
        # Unknown person B sits in front of the camera -> not recognized yet.
        for i in range(5):
            ev, _ = mon.observe_features(self.emb_b, "neutral", 0.7, now=1.0 + i * 0.1)
            self.assertIsNone(ev["user_id"])

        snap = mon.status_snapshot(now=1.5)
        self.assertTrue(snap["face_visible"])
        self.assertTrue(snap["ready_to_enroll"])
        self.assertIsNone(snap["active_user_id"])

        # Consent required before enrolling from recent buffer.
        with self.assertRaises(ValueError):
            mon.enroll_from_recent(consented=False)

        meta, enrolled_ev, created = mon.enroll_from_recent(consented=True)
        self.assertTrue(created)
        self.assertEqual(meta["user_id"], "learner_02")
        self.assertEqual(enrolled_ev["user_id"], "learner_02")

        # Recheck clears active identity until fresh frames re-confirm the face.
        reset_ev = mon.reset_active()
        self.assertIsNone(reset_ev["user_id"])
        ev1, _ = mon.observe_features(self.emb_b, "neutral", 0.7, now=2.0)
        self.assertIsNone(ev1["user_id"])
        ev2, _ = mon.observe_features(self.emb_b, "neutral", 0.7, now=2.1)
        self.assertEqual(ev2["user_id"], "learner_02")

    def test_session_lock_detects_different_person_and_ignores_brief_missing_frames(self):
        mon = FaceMonitorState(store=self.store, confirm_frames=3)
        # Confirm learner_01 and lock the session when entering gameplay.
        for i in range(3):
            mon.observe_features(self.emb_a, "neutral", 0.7, now=1.0 + i * 0.1)
        snap = mon.lock_session(user_id="learner_01")
        self.assertTrue(snap["session_locked"])
        self.assertFalse(snap["person_changed"])

        # Same learner_01 or brief missing face frames must NOT trigger person_changed.
        mon.observe_features(self.emb_a, "neutral", 0.7, now=1.5)
        mon.observe_features(None, "unknown", None, now=1.6)
        mon.observe_features(None, "unknown", None, now=1.7)
        self.assertFalse(mon.status_snapshot(now=1.7)["person_changed"])

        # A different person (unrecognized emb_b) appears steadily -> person_changed becomes True.
        for i in range(3):
            mon.observe_features(self.emb_b, "neutral", 0.7, now=2.0 + i * 0.1)
        snap2 = mon.status_snapshot(now=2.3)
        self.assertTrue(snap2["person_changed"])
        self.assertTrue(snap2["unrecognized_face_visible"])

        # Recheck clears lock and prepares fresh recognition for the new person.
        mon.reset_active(clear_samples=True)
        snap3 = mon.status_snapshot(now=2.4)
        self.assertFalse(snap3["session_locked"])
        self.assertFalse(snap3["person_changed"])

    def test_dedupe_and_ambiguous_margin_do_not_flicker_or_clone(self):
        # Enroll a near-duplicate of person A directly in the store.
        near_a = extract_face_embedding(make_synthetic_landmarks(jaw_width=0.141))
        self.store.enroll("learner_dup", "beginner", [near_a] * 5, consented=True)
        self.store.enroll("learner_b", "advanced", [self.emb_b] * 5, consented=True)
        mon = FaceMonitorState(store=self.store, confirm_frames=2, lost_frames=5, mismatch_frames=4)

        # Confirm learner_01 on clean store first via single-match simulation, then test lock stability.
        mon.active_user_id = "learner_01"
        mon._last_face_at = 1.0
        mon.lock_session(user_id="learner_01")
        # Query between learner_01 and learner_dup produces ambiguous_margin.
        mid_a = extract_face_embedding(make_synthetic_landmarks(jaw_width=0.1405))
        for i in range(6):
            face_ev, _ = mon.observe_features(mid_a, "neutral", 0.7, now=1.1 + i * 0.1)
            self.assertEqual(face_ev["user_id"], "learner_01")
        self.assertFalse(mon.status_snapshot(now=1.7)["person_changed"])

        # Enrolling from recent samples must reuse the closest existing profile instead of cloning.
        for i in range(5):
            mon.observe_features(mid_a, "neutral", 0.7, now=2.0 + i * 0.1)
        meta, _, created = mon.enroll_from_recent(consented=True)
        self.assertFalse(created)
        self.assertIn(meta["user_id"], ("learner_01", "learner_dup"))

        # Dedupe removes the duplicate clone while keeping distinct person B.
        summary = self.store.dedupe_profiles()
        self.assertEqual(len(summary["removed"]), 1)
        self.assertIn("learner_b", summary["kept"])
        self.assertEqual(len(summary["kept"]), 2)


if __name__ == "__main__":
    unittest.main()
