"""Integration tests for face.identified, expression.observed, context precedence, and adaptation."""
import asyncio
import json
import sys
import tempfile
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))
from engine import Engine
from face_profiles import FaceProfileStore
from sensor_events import InvalidSensorEvent, validate_sensor_event
import server
from websockets.asyncio.client import connect
from websockets.asyncio.server import serve


class TestFaceSensorValidation(unittest.TestCase):
    def test_valid_face_and_expression_events(self):
        samples = [
            {"type": "face.identified", "user_id": "learner_01", "frame_sequence": 1, "source": "mediapipe-face"},
            {"type": "face.identified", "user_id": None, "frame_sequence": 2, "source": "mediapipe-face"},
            {"type": "expression.observed", "cue": "smile", "score": 0.8, "frame_sequence": 3, "source": "mediapipe-face"},
            {"type": "expression.observed", "cue": "sad", "score": 0.62, "frame_sequence": 4, "source": "mediapipe-face"},
            {"type": "expression.observed", "cue": "cry", "score": 0.74, "frame_sequence": 5, "source": "mediapipe-face"},
            {"type": "expression.observed", "cue": "frown", "score": 0.65, "frame_sequence": 6, "source": "mediapipe-face"},
            {"type": "expression.observed", "cue": "surprised", "score": 0.58, "frame_sequence": 7, "source": "mediapipe-face"},
            {"type": "expression.observed", "cue": "neutral", "score": 0.7, "frame_sequence": 8, "source": "mediapipe-face"},
            {"type": "expression.observed", "cue": "unknown", "score": None, "frame_sequence": 9, "source": "mediapipe-face"},
        ]
        for sample in samples:
            with self.subTest(sample=sample):
                self.assertEqual(validate_sensor_event(sample), sample)

    def test_rejects_malformed_face_and_expression_events(self):
        bad = [
            {"type": "face.identified", "user_id": "guest", "frame_sequence": 1, "source": "mediapipe-face"},
            {"type": "face.identified", "user_id": "", "frame_sequence": 1, "source": "mediapipe-face"},
            {"type": "face.identified", "user_id": "learner_01", "frame_sequence": 0, "source": "mediapipe-face"},
            {"type": "face.identified", "user_id": "learner_01", "frame_sequence": True, "source": "mediapipe-face"},
            {"type": "face.identified", "user_id": "learner_01", "frame_sequence": 1, "source": "mediapipe-face", "extra": 1},
            {"type": "expression.observed", "cue": "angry", "score": 0.9, "frame_sequence": 1, "source": "mediapipe-face"},
            {"type": "expression.observed", "cue": "unknown", "score": 0.5, "frame_sequence": 1, "source": "mediapipe-face"},
            {"type": "expression.observed", "cue": "smile", "score": None, "frame_sequence": 1, "source": "mediapipe-face"},
            {"type": "expression.observed", "cue": "smile", "score": 1.2, "frame_sequence": 1, "source": "mediapipe-face"},
            {"type": "expression.observed", "cue": "frown", "score": float("nan"), "frame_sequence": 1, "source": "mediapipe-face"},
        ]
        for item in bad:
            with self.subTest(item=item), self.assertRaises(InvalidSensorEvent):
                validate_sensor_event(item)


class TestFaceEngineContextAndAdaptation(unittest.TestCase):
    def test_face_precedence_over_ble_and_fallback_without_repeated_resets(self):
        e = Engine()
        # Connect BLE beginner first.
        s = e.handle({"type": "device.discovered", "device_id": "demo-device-beginner", "source": "bleak"})
        self.assertEqual((s["user_id"], s["level"], s["phase4"]["identity_source"]), ("learner_01", "beginner", "ble"))

        # Confirmed face enrollment overrides BLE cleanly before session starts.
        s = e.handle({"type": "face.identified", "user_id": "learner_02", "frame_sequence": 1, "source": "mediapipe-face"})
        self.assertEqual((s["user_id"], s["level"], s["phase4"]["identity_source"]), ("learner_02", "advanced", "face"))

        # Advance one question, then repeat identical face detection: must NOT reset session!
        e.handle({"type": "game.select", "object": s["question"]["answer"], "source": "gesture"})
        s = e.handle({"type": "face.identified", "user_id": "learner_02", "frame_sequence": 2, "source": "mediapipe-face"})
        self.assertEqual(s["question_index"], 1)

        # Mid-session face loss must defer switch instead of wiping active question progress.
        s = e.handle({"type": "face.identified", "user_id": None, "frame_sequence": 3, "source": "mediapipe-face"})
        self.assertEqual(s["question_index"], 1)
        self.assertEqual(s["user_id"], "learner_02")

        # At session boundary (restart), deferred fallback applies and restores verified BLE profile.
        s = e.handle({"type": "game.restart", "source": "ui_bridge"})
        self.assertEqual(s["question_index"], 0)
        self.assertEqual((s["user_id"], s["level"], s["phase4"]["identity_source"]), ("learner_01", "beginner", "ble"))

        # Without BLE, face loss falls back to Guest.
        e.handle({"type": "device.lost", "source": "bleak"})
        s = e.handle({"type": "face.identified", "user_id": "learner_02", "frame_sequence": 4, "source": "mediapipe-face"})
        self.assertEqual(s["level"], "advanced")
        s = e.handle({"type": "face.identified", "user_id": None, "frame_sequence": 5, "source": "mediapipe-face"})
        self.assertEqual((s["user_id"], s["level"], s["phase4"]["identity_source"]), ("guest", "guest", "guest"))

    def test_reversible_expression_adaptation_and_simulator_guard(self):
        e = Engine(require_next=True)
        # Frown, sad, and cry cues during active question trigger hint_emphasis.
        for seq, cue in enumerate(("frown", "sad", "cry"), start=1):
            s = e.handle({"type": "expression.observed", "cue": cue, "score": 0.65, "frame_sequence": seq, "source": "mediapipe-face"})
            self.assertTrue(s["phase4"]["adaptation"]["hint_emphasis"])
            self.assertFalse(s["phase4"]["adaptation"]["next_emphasis"])

        # Returning to neutral reverses hint_emphasis cleanly.
        s = e.handle({"type": "expression.observed", "cue": "neutral", "score": 0.80, "frame_sequence": 4, "source": "mediapipe-face"})
        self.assertFalse(s["phase4"]["adaptation"]["hint_emphasis"])
        self.assertFalse(s["phase4"]["adaptation"]["next_emphasis"])

        # Simulator event must not produce live adaptation.
        s = e.handle({"type": "expression.observed", "cue": "frown", "score": 0.90, "frame_sequence": 5, "source": "simulator"})
        self.assertTrue(s["demo_mode"])
        self.assertFalse(s["phase4"]["adaptation"]["hint_emphasis"])

        # Smile cue during awaiting_next triggers next_emphasis, and reverses on unknown.
        ans = e.view()["question"]["answer"]
        e.handle({"type": "game.select", "object": ans, "source": "gesture"})
        s = e.handle({"type": "expression.observed", "cue": "smile", "score": 0.70, "frame_sequence": 6, "source": "mediapipe-face"})
        self.assertTrue(s["awaiting_next"])
        self.assertTrue(s["phase4"]["adaptation"]["next_emphasis"])
        s = e.handle({"type": "expression.observed", "cue": "unknown", "score": None, "frame_sequence": 7, "source": "mediapipe-face"})
        self.assertFalse(s["phase4"]["adaptation"]["next_emphasis"])


class TestFaceServerSocketIntegration(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.old_engine = server.engine
        self.old_lock = server.lock
        server.engine = Engine(require_next=True)
        server.lock = asyncio.Lock()
        server.face_gate.reset()
        server.subscribers.clear()
        self.tcp = await asyncio.start_server(server.tcp_client, "127.0.0.1", 0, limit=16384)
        self.tcp_port = self.tcp.sockets[0].getsockname()[1]
        self.ws = await serve(server.ws_client, "127.0.0.1", 0)
        self.ws_port = self.ws.sockets[0].getsockname()[1]

    async def asyncTearDown(self):
        self.tcp.close()
        await self.tcp.wait_closed()
        self.ws.close()
        await self.ws.wait_closed()
        server.subscribers.clear()
        server.engine = self.old_engine
        server.lock = self.old_lock

    async def _send_tcp(self, reader, writer, payload):
        writer.write((json.dumps(payload) + "\n").encode("utf-8"))
        await writer.drain()
        return json.loads(await asyncio.wait_for(reader.readline(), 2))

    async def test_tcp_face_events_broadcast_and_reject_replay_and_wrong_source(self):
        async with connect(f"ws://127.0.0.1:{self.ws_port}") as ws:
            initial = json.loads(await asyncio.wait_for(ws.recv(), 2))
            self.assertEqual(initial["payload"]["phase4"]["identity_source"], "guest")

            reader, writer = await asyncio.open_connection("127.0.0.1", self.tcp_port)

            # Wrong source rejected.
            bad_src = await self._send_tcp(reader, writer, {
                "type": "face.identified", "user_id": "learner_01", "frame_sequence": 1, "source": "simulator"
            })
            self.assertFalse(bad_src["ok"])

            # Valid face.identified accepted and broadcast.
            ok_face = await self._send_tcp(reader, writer, {
                "type": "face.identified", "user_id": "learner_01", "frame_sequence": 1, "source": "mediapipe-face"
            })
            self.assertTrue(ok_face["ok"])
            ws_msg = json.loads(await asyncio.wait_for(ws.recv(), 2))
            self.assertEqual(ws_msg["payload"]["user_id"], "learner_01")
            self.assertEqual(ws_msg["payload"]["phase4"]["identity_source"], "face")

            # Replayed frame_sequence rejected without mutation.
            replay = await self._send_tcp(reader, writer, {
                "type": "face.identified", "user_id": "learner_02", "frame_sequence": 1, "source": "mediapipe-face"
            })
            self.assertFalse(replay["ok"])
            self.assertEqual(server.engine.view()["user_id"], "learner_01")

            # Valid expression.observed updates phase4 adaptation.
            ok_expr = await self._send_tcp(reader, writer, {
                "type": "expression.observed", "cue": "frown", "score": 0.72, "frame_sequence": 2, "source": "mediapipe-face"
            })
            self.assertTrue(ok_expr["ok"])
            ws_expr = json.loads(await asyncio.wait_for(ws.recv(), 2))
            self.assertEqual(ws_expr["payload"]["phase4"]["expression"]["cue"], "frown")
            self.assertTrue(ws_expr["payload"]["phase4"]["adaptation"]["hint_emphasis"])

            # Browser cannot forge face events over WebSocket.
            await ws.send(json.dumps({
                "type": "command", "action": "face.identified", "payload": {"user_id": "learner_02"}
            }))
            err = json.loads(await asyncio.wait_for(ws.recv(), 2))
            self.assertEqual(err["type"], "error")

            writer.close()
            await writer.wait_closed()

    def test_sync_local_face_profiles_loads_custom_enrolled_level(self):
        with tempfile.TemporaryDirectory() as tmp:
            store_path = Path(tmp) / "profiles.json"
            store = FaceProfileStore(store_path)
            store.enroll("learner_09", "advanced", [[1.0, 0.0, 0.0]] * 5, consented=True)
            eng = Engine()
            server.sync_local_face_profiles(eng, store_path=store_path)
            state = eng.handle({
                "type": "face.identified", "user_id": "learner_09", "frame_sequence": 1, "source": "mediapipe-face"
            })
            self.assertEqual((state["user_id"], state["level"]), ("learner_09", "advanced"))

    def test_face_event_gate_expiry_resets_sequence_for_reconnect(self):
        from face_monitor import FaceEventGate
        gate = FaceEventGate(stale_seconds=3.0)
        ev1 = {"type": "face.identified", "user_id": "learner_01", "frame_sequence": 5, "source": "mediapipe-face"}
        gate.observe(ev1, now=10.0)
        self.assertFalse(gate.expired(now=12.0))
        with self.assertRaises(ValueError):
            gate.observe({"type": "face.identified", "user_id": "learner_01", "frame_sequence": 5, "source": "mediapipe-face"}, now=12.5)
        self.assertTrue(gate.expired(now=13.5))
        # After expiry/reconnect, frame_sequence=1 is accepted again.
        gate.observe({"type": "face.identified", "user_id": None, "frame_sequence": 1, "source": "mediapipe-face"}, now=14.0)


if __name__ == "__main__":
    unittest.main()
