"""SQLite persistence for the Guest/Beginner/Advanced question packs.

The store is the single writer of teacher-edited content. Every mutation runs
inside one transaction and is rolled back unless all three packs still satisfy
the Phase I session rules (validate_packs): exactly five active questions,
apple/cup/book each offered once, every object asked, no object asked twice in
a row, and no prompt reused. The game engine only reads `snapshot()`, so a
running session never sees a half-applied edit.

All SQL is parameterized. No HTTP or game logic lives here.
"""
import os
import sqlite3
import uuid
from contextlib import closing
from pathlib import Path

from content_packs import PACK_INFO, PACKS as SEED_PACKS, SUPPORTED_OBJECTS, validate_packs

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "content.db"
PACK_IDS = tuple(PACK_INFO)
EDITABLE_FIELDS = ("prompt", "answer", "hint", "choices", "enabled", "order_index")
CREATE_FIELDS = ("pack",) + EDITABLE_FIELDS
MAX_PROMPT = 120
MAX_HINT = 160
MAX_ORDER_INDEX = 999
MAX_ROWS_PER_PACK = 50

SCHEMA = """
CREATE TABLE IF NOT EXISTS questions (
    id TEXT PRIMARY KEY,
    pack TEXT NOT NULL CHECK (pack IN ('guest', 'beginner', 'advanced')),
    prompt TEXT NOT NULL,
    answer TEXT NOT NULL CHECK (answer IN ('apple', 'cup', 'book')),
    hint TEXT NOT NULL,
    choice_1 TEXT NOT NULL,
    choice_2 TEXT NOT NULL,
    choice_3 TEXT NOT NULL,
    enabled INTEGER NOT NULL CHECK (enabled IN (0, 1)),
    order_index INTEGER NOT NULL CHECK (order_index >= 0)
);
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value INTEGER NOT NULL
);
"""


class ContentError(ValueError):
    """A request the store refuses. `status` maps to an HTTP status code."""

    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def _clean_text(value, field, limit):
    if not isinstance(value, str):
        raise ContentError(f"'{field}' must be text")
    text = value.strip()
    if not text:
        raise ContentError(f"'{field}' must not be empty")
    if len(text) > limit:
        raise ContentError(f"'{field}' must be at most {limit} characters")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in text):
        raise ContentError(f"'{field}' contains a control character")
    return text


def validate_fields(data, required):
    """Return a cleaned copy of question fields, or raise ContentError."""
    if not isinstance(data, dict):
        raise ContentError("Expected a JSON object")
    allowed = set(CREATE_FIELDS) | {"id"}
    unknown = set(data) - allowed
    if unknown:
        raise ContentError(f"Unknown field(s): {', '.join(sorted(unknown))}")
    missing = [f for f in required if f not in data]
    if missing:
        raise ContentError(f"Missing field(s): {', '.join(missing)}")
    out = {}
    if "pack" in data:
        if data["pack"] not in PACK_IDS:
            raise ContentError("'pack' must be guest, beginner or advanced")
        out["pack"] = data["pack"]
    if "prompt" in data:
        out["prompt"] = _clean_text(data["prompt"], "prompt", MAX_PROMPT)
    if "hint" in data:
        out["hint"] = _clean_text(data["hint"], "hint", MAX_HINT)
    if "answer" in data:
        if data["answer"] not in SUPPORTED_OBJECTS:
            raise ContentError("'answer' must be apple, cup or book")
        out["answer"] = data["answer"]
    if "choices" in data:
        choices = data["choices"]
        if (not isinstance(choices, list) or len(choices) != len(SUPPORTED_OBJECTS)
                or sorted(choices) != sorted(SUPPORTED_OBJECTS)):
            raise ContentError("'choices' must list apple, cup and book exactly once")
        out["choices"] = list(choices)
    if "enabled" in data:
        if type(data["enabled"]) is not bool:
            raise ContentError("'enabled' must be true or false")
        out["enabled"] = data["enabled"]
    if "order_index" in data:
        value = data["order_index"]
        if type(value) is not int or not 0 <= value <= MAX_ORDER_INDEX:
            raise ContentError(f"'order_index' must be a whole number from 0 to {MAX_ORDER_INDEX}")
        out["order_index"] = value
    return out


def _row_to_dict(row):
    return {
        "id": row["id"], "pack": row["pack"], "prompt": row["prompt"],
        "answer": row["answer"], "hint": row["hint"],
        "choices": [row["choice_1"], row["choice_2"], row["choice_3"]],
        "enabled": bool(row["enabled"]), "order_index": row["order_index"],
    }


class ContentStore:
    def __init__(self, path=None):
        self.path = str(path or os.environ.get("HCI_CONTENT_DB") or DEFAULT_DB_PATH)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._memory_conn = None
        with self._connect() as conn:
            conn.executescript(SCHEMA)
            self._seed_if_empty(conn)

    # ----- connections -------------------------------------------------
    def _connect(self):
        if self.path == ":memory:":  # tests: one shared connection
            if self._memory_conn is None:
                self._memory_conn = sqlite3.connect(":memory:", isolation_level=None)
                self._memory_conn.row_factory = sqlite3.Row
            return _Borrowed(self._memory_conn)
        conn = sqlite3.connect(self.path, timeout=5, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return closing(conn)

    def _seed_if_empty(self, conn):
        conn.execute("BEGIN IMMEDIATE")
        try:
            if conn.execute("SELECT COUNT(*) FROM questions").fetchone()[0] == 0:
                for pack, questions in SEED_PACKS.items():
                    for i, q in enumerate(questions, start=1):
                        conn.execute(
                            "INSERT INTO questions VALUES (?,?,?,?,?,?,?,?,?,?)",
                            (f"{pack}-{i}", pack, q["prompt"], q["answer"], q["hint"],
                             *q["choices"], 1, i - 1))
                conn.execute("INSERT OR REPLACE INTO meta VALUES ('revision', 1)")
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise

    # ----- reads -------------------------------------------------------
    @staticmethod
    def _active_packs(conn):
        packs = {pack: [] for pack in PACK_IDS}
        rows = conn.execute(
            "SELECT * FROM questions WHERE enabled = 1 ORDER BY pack, order_index, id").fetchall()
        for row in rows:
            q = _row_to_dict(row)
            packs[q["pack"]].append({"id": q["id"], "prompt": q["prompt"], "answer": q["answer"],
                                     "choices": q["choices"], "hint": q["hint"]})
        return packs

    @staticmethod
    def _revision(conn):
        row = conn.execute("SELECT value FROM meta WHERE key = 'revision'").fetchone()
        return row[0] if row else 0

    def snapshot(self):
        """Validated active content for the engine: {'revision': n, 'packs': {...}}."""
        with self._connect() as conn:
            packs = self._active_packs(conn)
            revision = self._revision(conn)
        validate_packs(packs)
        return {"revision": revision, "packs": packs}

    def list_questions(self, pack):
        if pack not in PACK_IDS:
            raise ContentError("'pack' must be guest, beginner or advanced")
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM questions WHERE pack = ? ORDER BY order_index, id", (pack,)).fetchall()
            revision = self._revision(conn)
        questions = [_row_to_dict(r) for r in rows]
        return {"pack": pack, "revision": revision,
                "active_count": sum(q["enabled"] for q in questions), "questions": questions}

    # ----- writes ------------------------------------------------------
    def _mutate(self, change):
        """Run `change(conn)` and keep it only if every pack is still playable."""
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                result = change(conn)
                active = self._active_packs(conn)
                self._check_active_order(active, conn)
                try:
                    validate_packs(active)
                except ValueError as exc:
                    raise ContentError(f"Change rejected, the pack would not be playable: {exc}", 409)
                conn.execute("UPDATE meta SET value = value + 1 WHERE key = 'revision'")
                conn.execute("COMMIT")
                return result
            except Exception:
                conn.execute("ROLLBACK")
                raise

    @staticmethod
    def _check_active_order(active, conn):
        for pack in PACK_IDS:
            orders = [r[0] for r in conn.execute(
                "SELECT order_index FROM questions WHERE pack = ? AND enabled = 1", (pack,))]
            if len(orders) != len(set(orders)):
                raise ContentError(f"{pack}: two active questions share the same order_index", 409)

    @staticmethod
    def _get_row(conn, question_id):
        if not isinstance(question_id, str) or not question_id:
            raise ContentError("Question not found", 404)
        row = conn.execute("SELECT * FROM questions WHERE id = ?", (question_id,)).fetchone()
        if row is None:
            raise ContentError("Question not found", 404)
        return _row_to_dict(row)

    @staticmethod
    def _write_row(conn, q):
        conn.execute(
            "UPDATE questions SET prompt = ?, answer = ?, hint = ?, choice_1 = ?, choice_2 = ?, "
            "choice_3 = ?, enabled = ?, order_index = ? WHERE id = ?",
            (q["prompt"], q["answer"], q["hint"], *q["choices"], int(q["enabled"]),
             q["order_index"], q["id"]))

    def create(self, data):
        fields = validate_fields(data, CREATE_FIELDS)
        if "id" in data:
            raise ContentError("Do not send 'id' when creating; the server assigns it")
        if fields["answer"] not in fields["choices"]:
            raise ContentError("'answer' must be one of the choices")

        def change(conn):
            count = conn.execute("SELECT COUNT(*) FROM questions WHERE pack = ?",
                                 (fields["pack"],)).fetchone()[0]
            if count >= MAX_ROWS_PER_PACK:
                raise ContentError(f"A pack can hold at most {MAX_ROWS_PER_PACK} questions", 409)
            new_id = f"{fields['pack']}-{uuid.uuid4().hex[:10]}"
            conn.execute("INSERT INTO questions VALUES (?,?,?,?,?,?,?,?,?,?)",
                         (new_id, fields["pack"], fields["prompt"], fields["answer"], fields["hint"],
                          *fields["choices"], int(fields["enabled"]), fields["order_index"]))
            return self._get_row(conn, new_id)
        return self._mutate(change)

    def update(self, question_id, data):
        fields = validate_fields(data, ())
        if "id" in data and data["id"] != question_id:
            raise ContentError("'id' in the body does not match the URL")
        if not fields:
            raise ContentError("Nothing to update")

        def change(conn):
            current = self._get_row(conn, question_id)
            if "pack" in fields and fields["pack"] != current["pack"]:
                raise ContentError("A question cannot move to another pack; create a new one instead")
            merged = {**current, **fields}
            if merged["answer"] not in merged["choices"]:
                raise ContentError("'answer' must be one of the choices")
            self._write_row(conn, merged)
            return self._get_row(conn, question_id)
        return self._mutate(change)

    def delete(self, question_id):
        def change(conn):
            current = self._get_row(conn, question_id)
            if current["enabled"]:
                raise ContentError(
                    "Active questions cannot be deleted. Edit it, or swap in an inactive question first.", 409)
            conn.execute("DELETE FROM questions WHERE id = ?", (question_id,))
            return {"deleted": question_id}
        return self._mutate(change)

    def swap(self, deactivate_id, activate_id):
        """Atomically replace an active question with an inactive one of the same pack.

        The new question takes the old one's position (order_index), so the
        pack keeps exactly five active questions in the same order.
        """
        def change(conn):
            old = self._get_row(conn, deactivate_id)
            new = self._get_row(conn, activate_id)
            if old["pack"] != new["pack"]:
                raise ContentError("Both questions must be in the same pack")
            if not old["enabled"] or new["enabled"]:
                raise ContentError("Swap needs one active question to deactivate and one inactive to activate", 409)
            old_order, new_order = old["order_index"], new["order_index"]
            self._write_row(conn, {**old, "enabled": False, "order_index": new_order})
            self._write_row(conn, {**new, "enabled": True, "order_index": old_order})
            return {"deactivated": self._get_row(conn, deactivate_id),
                    "activated": self._get_row(conn, activate_id)}
        return self._mutate(change)


class _Borrowed:
    """Context manager that lends a shared connection without closing it."""

    def __init__(self, conn):
        self.conn = conn

    def __enter__(self):
        return self.conn

    def __exit__(self, *exc):
        return False
