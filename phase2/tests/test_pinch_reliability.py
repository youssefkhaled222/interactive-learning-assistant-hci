
"""Focused reliability tests for the hand-selection pinch gate.

These tests exercise gate logic with synthetic tracker observations.
They are not hardware or camera performance measurements.
"""
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(
    0,
    str(Path(__file__).resolve().parent.parent / "backend"),
)

from object_tracking import ObjectTracker
from hand_selection import HandSelectionGate


BOX = {
    "x_min": 0.1,
    "y_min": 0.2,
    "x_max": 0.5,
    "y_max": 0.7,
}


def observe_objects(tracker, timestamp, object_name="cup"):
    tracker.update(
        {
            "type": "objects.detected",
            "active": True,
            "source": "yolo",
            "detections": [
                {
                    "object": object_name,
                    "confidence": 0.85,
                    "box": BOX,
                }
            ],
        },
        now=timestamp,
    )


class PinchReliabilityTests(unittest.TestCase):

    def setUp(self):
        self.tracker = ObjectTracker()
        observe_objects(self.tracker, 10.0)
        observe_objects(self.tracker, 10.1)
        self.gate = HandSelectionGate()

    def hand(self, timestamp, pinching=False, x=0.25, y=0.35):
        return self.gate.observe(
            x=x,
            y=y,
            pinching=pinching,
            tracker=self.tracker,
            ready=True,
            mode="gesture",
            now=timestamp,
        )

    def arm_and_start_pinch(self):
        self.hand(10.11)
        self.hand(10.12)
        self.hand(10.13, pinching=True)

    def test_pinch_timeout_cancels_pending_selection(self):
        self.arm_and_start_pinch()

        self.assertIsNone(self.hand(11.80, pinching=True))
        self.assertEqual(self.gate.phase, "pinch-timeout")
        self.assertIsNone(self.gate.candidate_id)

    
    def test_target_change_during_pinch_does_not_select(self):
        self.arm_and_start_pinch()

        original_target_id = self.gate.candidate_id

        # Remove the old track, then create a different target track.
        self.tracker.update(
            {
                "type": "objects.detected",
                "active": True,
                "source": "yolo",
                "detections": [],
            },
            now=10.20,
        )

        observe_objects(self.tracker, 10.30, object_name="book")
        observe_objects(self.tracker, 10.40, object_name="book")

        # A different target must not authorize the original pinch.
        result = self.hand(10.42, pinching=True)

        self.assertIsNone(result)
        self.assertIsNotNone(original_target_id)
        self.assertNotEqual(self.gate.phase, "selection-accepted")
        self.assertIn(
            self.gate.phase,
            ("selection-rejected", "waiting-for-detection"),
        )


    def test_selection_requires_release_before_next_attempt(self):
        self.arm_and_start_pinch()

        self.assertEqual(self.hand(10.42, pinching=True), "cup")

        self.assertIsNone(self.hand(10.43, pinching=True))
        self.assertEqual(self.gate.phase, "release-after-select")

        self.hand(10.50)
        self.hand(10.51)
        observe_objects(self.tracker, 10.55)

        self.assertIsNone(self.hand(10.56, pinching=True))
        self.assertEqual(self.hand(10.85, pinching=True), "cup")

    def test_gate_observation_performance_smoke_test(self):
        total_observations = 5000

        start = time.perf_counter()

        for index in range(total_observations):
            timestamp = 10.2 + index * 0.0001
            self.hand(timestamp)

        elapsed = time.perf_counter() - start
        observations_per_second = total_observations / elapsed

        print(
            f"\nGate benchmark: {total_observations} observations "
            f"in {elapsed:.4f}s "
            f"({observations_per_second:.0f} observations/sec)"
        )

        self.assertGreater(elapsed, 0)
        self.assertTrue(
            observations_per_second > 0
        )


if __name__ == "__main__":
    unittest.main()
