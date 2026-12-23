"""Phase IV content CRUD: SQLite store rules and engine session snapshots."""
import copy
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from content_packs import PACKS
from content_store import ContentError, ContentStore
from engine import Engine


def new_row(**over):
    row = {"pack": "guest", "prompt": "Show me the cup please", "answer": "cup",
           "hint": "You drink from it.", "choices": ["cup", "apple", "book"],
           "enabled": False, "order_index": 9}
    row.update(over)
    return row


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "content.db")
        self.store = ContentStore(self.path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_seeds_match_builtin_packs(self):
        packs = self.store.snapshot()["packs"]
        for pack, questions in PACKS.items():
            self.assertEqual([q["prompt"] for q in packs[pack]], [q["prompt"] for q in questions])
            self.assertEqual([q["answer"] for q in packs[pack]], [q["answer"] for q in questions])
        self.assertEqual(self.store.list_questions("guest")["active_count"], 5)

    def test_seed_runs_once_and_edits_persist_across_restart(self):
        self.store.update("guest-1", {"prompt": "Point at the red apple"})
        reopened = ContentStore(self.path)
        self.assertEqual(reopened.snapshot()["packs"]["guest"][0]["prompt"], "Point at the red apple")
        self.assertEqual(len(reopened.list_questions("guest")["questions"]), 5)

    def test_create_inactive_then_swap_keeps_five_active_in_same_slot(self):
        before = self.store.snapshot()["revision"]
        row = self.store.create(new_row())
        self.assertFalse(row["enabled"])
        self.store.swap("guest-3", row["id"])  # guest-3 asks for the cup
        listing = self.store.list_questions("guest")
        self.assertEqual(listing["active_count"], 5)
        active = self.store.snapshot()["packs"]["guest"]
        self.assertEqual(active[2]["prompt"], "Show me the cup please")
        self.assertGreater(self.store.snapshot()["revision"], before)

    def test_sixth_active_question_is_rejected_and_rolled_back(self):
        with self.assertRaises(ContentError) as ctx:
            self.store.create(new_row(enabled=True))
        self.assertEqual(ctx.exception.status, 409)
        self.assertEqual(len(self.store.list_questions("guest")["questions"]), 5)

    def test_deactivating_or_deleting_active_question_is_rejected(self):
        with self.assertRaises(ContentError):
            self.store.update("guest-2", {"enabled": False})
        with self.assertRaises(ContentError) as ctx:
            self.store.delete("guest-2")
        self.assertEqual(ctx.exception.status, 409)
        self.assertEqual(self.store.list_questions("guest")["active_count"], 5)

    def test_inactive_question_can_be_deleted(self):
        row = self.store.create(new_row())
        self.store.delete(row["id"])
        self.assertEqual(len(self.store.list_questions("guest")["questions"]), 5)

    def test_edit_breaking_session_rules_is_rejected(self):
        # guest order is apple, book, cup, apple, book: making Q2 an apple repeats Q1.
        with self.assertRaises(ContentError):
            self.store.update("guest-2", {"answer": "apple"})
        with self.assertRaises(ContentError):  # duplicate prompt across packs
            self.store.update("beginner-1", {"prompt": PACKS["guest"][0]["prompt"]})
        with self.assertRaises(ContentError):  # two active rows in the same slot
            self.store.update("guest-2", {"order_index": 0})
        self.assertEqual(self.store.snapshot()["packs"]["guest"][1]["answer"], "book")

    def test_strict_field_validation(self):
        bad = [
            new_row(pack="expert"), new_row(answer="banana"),
            new_row(choices=["apple", "apple", "cup"]), new_row(choices=["apple", "cup"]),
            new_row(enabled="yes"), new_row(order_index=-1), new_row(order_index=1.5),
            new_row(order_index=True), new_row(prompt="   "), new_row(prompt="x" * 200),
            new_row(hint="bad\x00hint"), {**new_row(), "score": 5}, {**new_row(), "id": "x"},
        ]
        for row in bad:
            with self.assertRaises(ContentError, msg=str(row)):
                self.store.create(row)
        with self.assertRaises(ContentError):
            self.store.update("guest-1", {"pack": "advanced"})
        with self.assertRaises(ContentError) as ctx:
            self.store.update("missing-id", {"prompt": "Hello there"})
        self.assertEqual(ctx.exception.status, 404)
        with self.assertRaises(ContentError):
            self.store.list_questions("guest' OR 1=1 --")

    def test_swap_requires_same_pack_and_correct_states(self):
        row = self.store.create(new_row())
        with self.assertRaises(ContentError):
            self.store.swap("beginner-1", row["id"])
        with self.assertRaises(ContentError):
            self.store.swap(row["id"], "guest-1")


class EngineSnapshotTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = ContentStore(os.path.join(self.tmp.name, "content.db"))
        self.engine = Engine(content_provider=self.store.snapshot)

    def tearDown(self):
        self.tmp.cleanup()

    def test_engine_plays_database_content(self):
        self.store.update("guest-1", {"prompt": "Teacher says: find the apple"})
        self.engine.handle({"type": "game.restart", "source": "unit_test"})
        view = self.engine.view()
        self.assertEqual(view["question"]["prompt"], "Teacher says: find the apple")
        self.assertEqual(view["content_source"], "database")

    def test_edit_during_session_waits_for_next_session(self):
        before = self.engine.view()["question"]["prompt"]
        self.store.update("guest-1", {"prompt": "Edited while playing"})
        self.assertEqual(self.engine.view()["question"]["prompt"], before)
        state = self.engine.handle({"type": "game.select", "object": "apple", "source": "unit_test"})
        self.assertEqual(state["question_index"], 1)  # old answer still scored correctly
        state = self.engine.handle({"type": "game.restart", "source": "unit_test"})
        self.assertEqual(state["question"]["prompt"], "Edited while playing")

    def test_new_learner_session_picks_up_new_content(self):
        self.store.update("beginner-1", {"prompt": "Find the shiny red apple"})
        state = self.engine.handle({"type": "device.discovered", "device_id": "demo-device-beginner",
                                    "source": "unit_test"})
        self.assertEqual(state["question"]["prompt"], "Find the shiny red apple")

    def test_broken_provider_keeps_last_valid_content(self):
        calls = {"n": 0}

        def flaky():
            calls["n"] += 1
            if calls["n"] > 1:
                raise OSError("database locked")
            return self.store.snapshot()
        engine = Engine(content_provider=flaky)
        prompt = engine.view()["question"]["prompt"]
        state = engine.handle({"type": "game.restart", "source": "unit_test"})
        self.assertEqual(state["question"]["prompt"], prompt)
        self.assertIn("content service error", state["content_source"])

    def test_invalid_provider_content_is_refused(self):
        bad = copy.deepcopy(PACKS)
        bad["guest"].pop()
        engine = Engine(content_provider=lambda: {"revision": 99, "packs": bad})
        self.assertEqual(engine.view()["total_questions"], 5)
        self.assertNotEqual(engine.view()["content_revision"], 99)

    def test_default_engine_still_uses_builtin_packs(self):
        view = Engine().view()
        self.assertEqual(view["question"]["prompt"], PACKS["guest"][0]["prompt"])
        self.assertEqual(view["content_source"], "built-in")


if __name__ == "__main__":
    unittest.main()
