"""Integration tests verifying Face ID / expression adaptation and SQLite CRUD snapshots work together."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

BACKEND = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from content_store import ContentStore
from engine import Engine
import server


class FaceCrudIntegrationTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "content.db"
        self.store = ContentStore(self.db_path)

    def tearDown(self):
        self._tmp.cleanup()

    def test_face_identity_and_expression_work_with_sqlite_snapshot(self):
        engine = Engine(
            require_next=True,
            require_sensor_ready=False,
            face_profiles={"learner_01": {"level": "beginner"}},
            content_provider=self.store.snapshot,
        )
        view = engine.view()
        self.assertEqual(view["content_source"], "database")
        self.assertEqual(view["content_revision"], 1)
        self.assertEqual(view["phase4"]["identity_source"], "guest")

        # Identify enrolled beginner learner via face.
        view = engine.handle({"type": "face.identified", "user_id": "learner_01", "frame_sequence": 1, "source": "mediapipe-face"})
        self.assertEqual(view["user_id"], "learner_01")
        self.assertEqual(view["level"], "beginner")
        self.assertEqual(view["phase4"]["identity_source"], "face")
        original_prompt = view["question"]["prompt"]

        # Start answering (session in progress) and update expression cue.
        engine.handle({"type": "game.select", "object": "cup" if view["question"]["answer"] != "cup" else "book", "source": "mediapipe-hand"})
        expr_view = engine.handle({"type": "expression.observed", "cue": "sad", "score": 0.62, "frame_sequence": 2, "source": "mediapipe-face"})
        self.assertTrue(expr_view["phase4"]["adaptation"]["hint_emphasis"])
        self.assertEqual(expr_view["phase4"]["adaptation"]["reason"], "visible_sad_cue")

        # Teacher updates the beginner pack prompt mid-session.
        q_rows = self.store.list_questions("beginner")["questions"]
        first_active = next(r for r in q_rows if r["enabled"] and r["order_index"] == min(x["order_index"] for x in q_rows if x["enabled"]))
        new_prompt = "Updated beginner prompt after edit"
        self.store.update(first_active["id"], {"prompt": new_prompt})

        # Active session snapshot must stay immutable mid-session!
        mid_view = engine.view()
        self.assertEqual(mid_view["question"]["prompt"], original_prompt)
        self.assertEqual(mid_view["content_revision"], 1)

        # Restart applies the new SQLite content snapshot and keeps face identity.
        restarted = engine.handle({"type": "game.restart", "source": "ui"})
        self.assertEqual(restarted["user_id"], "learner_01")
        self.assertEqual(restarted["content_source"], "database")
        self.assertEqual(restarted["content_revision"], 2)
        self.assertEqual(restarted["question"]["prompt"], new_prompt)

    def test_pending_face_switch_loads_new_snapshot_on_restart(self):
        engine = Engine(
            require_next=True,
            require_sensor_ready=False,
            face_profiles={"learner_02": {"level": "advanced"}},
            content_provider=self.store.snapshot,
        )
        # Put guest session in progress.
        q0 = engine.view()["question"]
        wrong = next(c for c in q0["choices"] if c != q0["answer"])
        engine.handle({"type": "game.select", "object": wrong, "source": "mediapipe-hand"})

        # Deferred face switch while session is active.
        view = engine.handle({"type": "face.identified", "user_id": "learner_02", "frame_sequence": 5, "source": "mediapipe-face"})
        self.assertEqual(view["level"], "guest")

        # Update advanced pack before restart.
        adv_rows = self.store.list_questions("advanced")["questions"]
        first_adv = next(r for r in adv_rows if r["enabled"] and r["order_index"] == min(x["order_index"] for x in adv_rows if x["enabled"]))
        self.store.update(first_adv["id"], {"hint": "Fresh advanced hint from SQLite"})

        restarted = engine.handle({"type": "game.restart", "source": "ui"})
        self.assertEqual(restarted["user_id"], "learner_02")
        self.assertEqual(restarted["level"], "advanced")
        self.assertEqual(restarted["phase4"]["identity_source"], "face")
        self.assertEqual(restarted["content_revision"], 2)
        self.assertEqual(restarted["question"]["hint"], "Fresh advanced hint from SQLite")

    def test_server_attach_content_store_respects_env_off(self):
        with mock.patch.dict(os.environ, {"HCI_CONTENT_DB": "off"}), mock.patch.object(server.engine, "set_content_provider") as spy:
            server.attach_content_store()
            spy.assert_not_called()


if __name__ == "__main__":
    unittest.main()
