"""Tests for GazeTracking-library 9-target calibration and gaze.screen_point broker path."""
import asyncio
import sys
import time
import unittest
from pathlib import Path

import numpy as np

BACKEND = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from gaze_tracking_calibration import GazeCalibrator, gaze_features
from sensor_events import InvalidSensorEvent, validate_sensor_event
import server

TARGETS = [
    (0.12, 0.12), (0.50, 0.12), (0.88, 0.12),
    (0.12, 0.50), (0.88, 0.50),
    (0.12, 0.88), (0.50, 0.88), (0.88, 0.88),
    (0.50, 0.50),
]


class GazeTrackingScreenTests(unittest.TestCase):
    def test_features_validation(self):
        self.assertIsNotNone(gaze_features(0.5, 0.4))
        self.assertIsNone(gaze_features(-0.1, 0.5))
        self.assertIsNone(gaze_features(float("nan"), 0.5))
        self.assertIsNone(gaze_features(None, 0.5))

    def test_nine_target_calibration_and_held_out_center(self):
        cal = GazeCalibrator()
        for i, (x, y) in enumerate(TARGETS):
            feat = gaze_features(0.2 + 0.6 * x, 0.2 + 0.6 * y)
            for n in range(8):
                cal.track(feat, now=i * 3.0 + n * 0.05)
            cal.capture(index=i, x=x, y=y, width=1280, height=720, now=i * 3.0 + 0.4)
        self.assertTrue(cal.calibrated)
        self.assertTrue(cal.quality["accepted"])
        pred = cal.predict(gaze_features(0.2 + 0.6 * 0.3, 0.2 + 0.6 * 0.7))
        self.assertAlmostEqual(pred[0], 0.3, delta=0.03)
        self.assertAlmostEqual(pred[1], 0.7, delta=0.03)

    def test_sensor_validation_accepts_screen_gaze_and_rejects_uncalibrated_point(self):
        valid = validate_sensor_event({
            "type": "gaze.screen_point",
            "source": "gaze-tracking-library",
            "frame_sequence": 1,
            "calibrated": True,
            "x": 0.4,
            "y": 0.6,
        })
        self.assertEqual(valid["source"], "gaze-tracking-library")
        with self.assertRaises(InvalidSensorEvent):
            validate_sensor_event({
                "type": "gaze.screen_point",
                "source": "gaze-tracking-library",
                "frame_sequence": 2,
                "calibrated": False,
                "x": 0.4,
                "y": 0.6,
            })

    def test_server_screen_gaze_updates_and_expires(self):
        event = validate_sensor_event({
            "type": "gaze.screen_point",
            "source": "gaze-tracking-library",
            "frame_sequence": 7,
            "calibrated": True,
            "x": 0.25,
            "y": 0.75,
        })
        state = asyncio.run(server.apply_event(event))
        self.assertTrue(state["screen_gaze"]["visible"])
        self.assertEqual(state["screen_gaze"]["x"], 0.25)
        self.assertEqual(state["screen_gaze"]["y"], 0.75)

        server.screen_gaze_state["updated_at"] = time.monotonic() - (server.SCREEN_GAZE_TIMEOUT_SECONDS + 0.5)
        expired = server.screen_gaze_view()
        self.assertFalse(expired["visible"])
        self.assertIsNone(expired["x"])

    def test_server_rejects_untrusted_screen_gaze_source(self):
        bad = validate_sensor_event({
            "type": "gaze.screen_point",
            "source": "random-client",
            "frame_sequence": 9,
            "calibrated": True,
            "x": 0.5,
            "y": 0.5,
        })
        with self.assertRaises(ValueError):
            asyncio.run(server.apply_event(bad))


if __name__ == "__main__":
    unittest.main()
