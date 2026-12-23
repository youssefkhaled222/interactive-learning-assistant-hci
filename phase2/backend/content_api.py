"""Loopback-only teacher content API (Phase IV CRUD) on http://127.0.0.1:8771.

Run from phase2/:
    python backend/content_api.py                 # read-only
    python backend/content_api.py --allow-edits   # teacher editing session

Routes (JSON):
    GET    /api/health
    GET    /api/questions?pack=guest|beginner|advanced
    POST   /api/questions                 create (new rows should start inactive)
    PATCH  /api/questions/{id}            edit fields
    DELETE /api/questions/{id}            delete an INACTIVE question
    POST   /api/questions/swap            {"deactivate_id": ..., "activate_id": ...}

Protection for a classroom prototype, NOT production authentication:
loopback bind, Host-header check, browser Origin allow-list (the Vite app),
edits only when an adult starts the service with --allow-edits, optional
shared token (HCI_TEACHER_TOKEN -> X-Teacher-Token header), strict server-side
validation and transactional pack rules in content_store.py.
"""
import argparse
import hmac
import json
import logging
import os
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from content_store import ContentError, ContentStore

HOST = "127.0.0.1"
PORT = 8771
ALLOWED_ORIGINS = ("http://127.0.0.1:5173", "http://localhost:5173")
MAX_BODY_BYTES = 8192
ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,128}$")


def make_handler(store, allow_edits=False, token=None, port=PORT):
    allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    class Handler(BaseHTTPRequestHandler):
        server_version = "HCIContent/1"

        # ----- helpers -------------------------------------------------
        def log_message(self, fmt, *args):
            logging.info("content-api %s", fmt % args)

        def _origin_ok(self):
            origin = self.headers.get("Origin")
            return origin is None or origin in ALLOWED_ORIGINS

        def _send(self, status, payload):
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            origin = self.headers.get("Origin")
            if origin in ALLOWED_ORIGINS:
                self.send_header("Access-Control-Allow-Origin", origin)
                self.send_header("Vary", "Origin")
            self.end_headers()
            self.wfile.write(body)

        def _drain_body(self):
            """Drain a small unread request body before replying with an error (prevents WinSock RST / 10053)."""
            if getattr(self, "_body_read", False):
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                return
            if 0 < length <= 65536:
                self.rfile.read(length)
            self._body_read = True

        def _error(self, status, message):
            self._drain_body()
            self._send(status, {"error": message})

        def _guard(self, mutation):
            """Return True if the request may continue; otherwise reply with an error."""
            if self.headers.get("Host") not in allowed_hosts:
                self._error(403, "Unexpected Host header; use http://127.0.0.1:%d" % port)
                return False
            if not self._origin_ok():
                self._error(403, "Origin not allowed")
                return False
            if mutation:
                if not allow_edits:
                    self._error(403, "Editing is disabled. An adult must restart the content "
                                     "service with --allow-edits.")
                    return False
                if token and not hmac.compare_digest(self.headers.get("X-Teacher-Token", ""), token):
                    self._error(401, "Teacher token missing or wrong")
                    return False
            return True

        def _json_body(self):
            ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if ctype != "application/json":
                raise ContentError("Content-Type must be application/json", 415)
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                raise ContentError("Invalid Content-Length")
            if length <= 0 or length > MAX_BODY_BYTES:
                raise ContentError("Request body missing or too large", 413 if length > 0 else 400)
            try:
                self._body_read = True
                return json.loads(self.rfile.read(length).decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                raise ContentError("Body is not valid JSON")

        def _route(self):
            parts = urlsplit(self.path)
            segments = [s for s in parts.path.split("/") if s]
            return segments, parse_qs(parts.query, keep_blank_values=True)

        def _question_id(self, segments):
            if len(segments) == 3 and segments[:2] == ["api", "questions"] and ID_PATTERN.match(segments[2]):
                return segments[2]
            return None

        def _run(self, action):
            try:
                status, payload = action()
                self._send(status, payload)
            except ContentError as exc:
                self._error(exc.status, str(exc))
            except Exception:
                logging.exception("content-api internal error")
                self._error(500, "Internal error; nothing was changed")

        # ----- verbs ---------------------------------------------------
        def do_OPTIONS(self):
            origin = self.headers.get("Origin")
            if self.headers.get("Host") not in allowed_hosts or origin not in ALLOWED_ORIGINS:
                self._error(403, "Origin not allowed")
                return
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, PATCH, DELETE, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Teacher-Token")
            self.send_header("Access-Control-Max-Age", "600")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_GET(self):
            if not self._guard(mutation=False):
                return
            segments, query = self._route()

            def action():
                if segments == ["api", "health"]:
                    return 200, {"ok": True, "revision": store.snapshot()["revision"],
                                 "edits_enabled": allow_edits, "token_required": bool(token)}
                if segments == ["api", "questions"]:
                    packs = query.get("pack", [])
                    if len(packs) != 1:
                        raise ContentError("Use ?pack=guest, beginner or advanced")
                    return 200, store.list_questions(packs[0])
                raise ContentError("Not found", 404)
            self._run(action)

        def do_POST(self):
            if not self._guard(mutation=True):
                return
            segments, _ = self._route()

            def action():
                if segments == ["api", "questions"]:
                    row = store.create(self._json_body())
                    logging.info("content-api created %s", row["id"])
                    return 201, {"question": row}
                if segments == ["api", "questions", "swap"]:
                    body = self._json_body()
                    if not isinstance(body, dict) or set(body) != {"deactivate_id", "activate_id"}:
                        raise ContentError("Send exactly deactivate_id and activate_id")
                    result = store.swap(body["deactivate_id"], body["activate_id"])
                    logging.info("content-api swapped %s -> %s", body["deactivate_id"], body["activate_id"])
                    return 200, result
                raise ContentError("Not found", 404)
            self._run(action)

        def do_PATCH(self):
            if not self._guard(mutation=True):
                return
            segments, _ = self._route()
            question_id = self._question_id(segments)

            def action():
                if question_id is None:
                    raise ContentError("Not found", 404)
                row = store.update(question_id, self._json_body())
                logging.info("content-api updated %s", question_id)
                return 200, {"question": row}
            self._run(action)

        def do_DELETE(self):
            if not self._guard(mutation=True):
                return
            segments, _ = self._route()
            question_id = self._question_id(segments)

            def action():
                if question_id is None:
                    raise ContentError("Not found", 404)
                result = store.delete(question_id)
                logging.info("content-api deleted %s", question_id)
                return 200, result
            self._run(action)

    return Handler


def build_server(store, allow_edits=False, token=None, port=PORT):
    return ThreadingHTTPServer((HOST, port), make_handler(store, allow_edits, token, port))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--allow-edits", action="store_true", help="enable create/edit/delete (adult session)")
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--db", help="SQLite path (default phase2/data/content.db or HCI_CONTENT_DB)")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    store = ContentStore(args.db)
    token = os.environ.get("HCI_TEACHER_TOKEN") or None
    server = build_server(store, args.allow_edits, token, args.port)
    print(f"Teacher content API: http://{HOST}:{args.port}/api/questions  (database: {store.path})")
    print("Edits ENABLED for this session." if args.allow_edits else
          "Read-only. Restart with --allow-edits for a supervised editing session.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Stopped")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
