"""Phase IV teacher content API over real loopback HTTP (temporary database)."""
import http.client
import json
import os
import socket
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from content_api import build_server
from content_store import ContentStore

VITE = "http://127.0.0.1:5173"


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class ApiTestCase(unittest.TestCase):
    allow_edits = True
    token = None

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.tmp.name, "content.db")
        self.store = ContentStore(self.db)
        self.port = free_port()
        self.server = build_server(self.store, self.allow_edits, self.token, self.port)
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(5)
        self.tmp.cleanup()

    def call(self, method, path, body=None, origin=VITE, host=None, headers=None, raw=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        h = {"Host": host or f"127.0.0.1:{self.port}"}
        if origin:
            h["Origin"] = origin
        data = raw
        if body is not None:
            data = json.dumps(body).encode()
        if data is not None:
            h["Content-Type"] = "application/json"
        h.update(headers or {})
        conn.request(method, path, body=data, headers=h)
        resp = conn.getresponse()
        text = resp.read().decode()
        conn.close()
        return resp.status, (json.loads(text) if text else None), resp


class ContentApiTests(ApiTestCase):
    def new_row(self, **over):
        row = {"pack": "beginner", "prompt": "Can you spot the book?", "answer": "book",
               "hint": "It has pages.", "choices": ["apple", "book", "cup"],
               "enabled": False, "order_index": 7}
        row.update(over)
        return row

    def test_list_matches_dashboard_contract(self):
        status, data, resp = self.call("GET", "/api/questions?pack=guest")
        self.assertEqual(status, 200)
        self.assertEqual(resp.getheader("Access-Control-Allow-Origin"), VITE)
        self.assertEqual(len(data["questions"]), 5)
        row = data["questions"][0]
        self.assertEqual(set(row), {"id", "pack", "prompt", "answer", "hint", "choices", "enabled", "order_index"})
        self.assertIs(row["enabled"], True)

    def test_full_crud_cycle_persists_after_restart(self):
        status, created, _ = self.call("POST", "/api/questions", self.new_row())
        self.assertEqual(status, 201)
        new_id = created["question"]["id"]
        status, _, _ = self.call("PATCH", f"/api/questions/{new_id}", {"prompt": "Where is the storybook?"})
        self.assertEqual(status, 200)
        status, _, _ = self.call("POST", "/api/questions/swap",
                                 {"deactivate_id": "beginner-3", "activate_id": new_id})
        self.assertEqual(status, 200)
        status, _, _ = self.call("DELETE", "/api/questions/beginner-3")
        self.assertEqual(status, 200)
        reopened = ContentStore(self.db)  # simulates a service restart
        prompts = [q["prompt"] for q in reopened.snapshot()["packs"]["beginner"]]
        self.assertEqual(prompts[2], "Where is the storybook?")
        self.assertEqual(len(prompts), 5)

    def test_dashboard_full_payload_patch_is_accepted(self):
        _, data, _ = self.call("GET", "/api/questions?pack=advanced")
        row = data["questions"][0]
        body = {k: row[k] for k in ("pack", "prompt", "answer", "hint", "choices", "enabled", "order_index")}
        body["hint"] = "Stories live inside it."
        status, updated, _ = self.call("PATCH", f"/api/questions/{row['id']}", body)
        self.assertEqual(status, 200)
        self.assertEqual(updated["question"]["hint"], "Stories live inside it.")

    def test_rule_violations_return_clear_errors(self):
        status, data, _ = self.call("POST", "/api/questions", self.new_row(enabled=True))
        self.assertEqual(status, 409)
        self.assertIn("playable", data["error"])
        status, _, _ = self.call("DELETE", "/api/questions/guest-1")
        self.assertEqual(status, 409)
        status, _, _ = self.call("POST", "/api/questions", self.new_row(answer="banana"))
        self.assertEqual(status, 400)
        status, _, _ = self.call("PATCH", "/api/questions/nope", {"prompt": "Hi there"})
        self.assertEqual(status, 404)

    def test_bad_requests_are_rejected(self):
        self.assertEqual(self.call("GET", "/api/questions")[0], 400)
        self.assertEqual(self.call("GET", "/api/questions?pack=expert")[0], 400)
        self.assertEqual(self.call("GET", "/api/elsewhere")[0], 404)
        self.assertEqual(self.call("PATCH", "/api/questions/..%2Fetc", {"prompt": "x y"})[0], 404)
        self.assertEqual(self.call("POST", "/api/questions", raw=b"{not json")[0], 400)
        status, _, _ = self.call("POST", "/api/questions", raw=b"x" * 9000)
        self.assertEqual(status, 413)
        conn_status = self.call("POST", "/api/questions", headers={"Content-Type": "text/plain"},
                                raw=json.dumps(self.new_row()).encode())[0]
        self.assertEqual(conn_status, 415)

    def test_foreign_origin_and_host_are_refused(self):
        status, _, resp = self.call("GET", "/api/questions?pack=guest", origin="http://evil.example")
        self.assertEqual(status, 403)
        self.assertIsNone(resp.getheader("Access-Control-Allow-Origin"))
        self.assertEqual(self.call("POST", "/api/questions", self.new_row(), origin="http://evil.example")[0], 403)
        self.assertEqual(self.call("GET", "/api/questions?pack=guest", host="attacker.example:8771")[0], 403)
        self.assertEqual(len(self.store.list_questions("beginner")["questions"]), 5)

    def test_preflight_only_for_allowed_origin(self):
        status, _, resp = self.call("OPTIONS", "/api/questions",
                                    headers={"Access-Control-Request-Method": "POST"})
        self.assertEqual(status, 204)
        self.assertIn("PATCH", resp.getheader("Access-Control-Allow-Methods"))
        self.assertEqual(self.call("OPTIONS", "/api/questions", origin="http://evil.example")[0], 403)

    def test_health_reports_edit_mode(self):
        status, data, _ = self.call("GET", "/api/health")
        self.assertEqual(status, 200)
        self.assertTrue(data["edits_enabled"])


class ReadOnlyApiTests(ApiTestCase):
    allow_edits = False

    def test_edits_need_explicit_teacher_session(self):
        self.assertEqual(self.call("GET", "/api/questions?pack=guest")[0], 200)
        status, data, _ = self.call("PATCH", "/api/questions/guest-1", {"prompt": "Changed prompt"})
        self.assertEqual(status, 403)
        self.assertIn("--allow-edits", data["error"])
        self.assertEqual(self.store.snapshot()["packs"]["guest"][0]["prompt"], "Can you find the apple?")


class TokenApiTests(ApiTestCase):
    token = "classroom-secret"

    def test_optional_teacher_token(self):
        body = {"prompt": "Token protected edit"}
        self.assertEqual(self.call("PATCH", "/api/questions/guest-1", body)[0], 401)
        self.assertEqual(self.call("PATCH", "/api/questions/guest-1", body,
                                   headers={"X-Teacher-Token": "wrong"})[0], 401)
        self.assertEqual(self.call("PATCH", "/api/questions/guest-1", body,
                                   headers={"X-Teacher-Token": "classroom-secret"})[0], 200)


if __name__ == "__main__":
    unittest.main()
