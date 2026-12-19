
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from thumb_navigation import ThumbNavigation


class TestThumbNavigation(unittest.TestCase):

    def setUp(self):
        self.nav = ThumbNavigation(
            threshold=0.12,
            rearm_threshold=0.05,
            required_frames=3,
            cooldown=0.6,
        )

    def test_next_navigation(self):
        self.nav.update(0.5, 0.5, 0.0)

        self.assertIsNone(self.nav.update(0.7, 0.5, 0.1))
        self.assertIsNone(self.nav.update(0.7, 0.5, 0.2))
        self.assertEqual(self.nav.update(0.7, 0.5, 0.3), "next")

    def test_previous_navigation(self):
        self.nav.update(0.5, 0.5, 0.0)

        self.assertIsNone(self.nav.update(0.3, 0.5, 0.1))
        self.assertIsNone(self.nav.update(0.3, 0.5, 0.2))
        self.assertEqual(self.nav.update(0.3, 0.5, 0.3), "previous")

    def test_requires_three_frames(self):
        self.nav.update(0.5, 0.5, 0.0)

        self.assertIsNone(self.nav.update(0.7, 0.5, 0.1))
        self.assertIsNone(self.nav.update(0.7, 0.5, 0.2))

    def test_requires_center_rearm(self):
        self.nav.update(0.5, 0.5, 0.0)

        for t in (0.1, 0.2, 0.3):
            result = self.nav.update(0.7, 0.5, t)

        self.assertEqual(result, "next")

        # Still displaced: no second event.
        self.assertIsNone(self.nav.update(0.7, 0.5, 1.0))

        # Return to center to re-arm.
        self.assertIsNone(self.nav.update(0.5, 0.5, 1.1))

        # A new movement can now trigger.
        self.assertIsNone(self.nav.update(0.7, 0.5, 1.2))
        self.assertIsNone(self.nav.update(0.7, 0.5, 1.3))
        self.assertEqual(self.nav.update(0.7, 0.5, 1.4), "next")

    def test_pinch_blocks_navigation(self):
        self.nav.update(0.5, 0.5, 0.0)

        for t in (0.1, 0.2, 0.3):
            result = self.nav.update(
                0.7, 0.5, t, pinch_active=True
            )
            self.assertIsNone(result)

        # Pinch release does not immediately trigger.
        self.assertIsNone(self.nav.update(0.7, 0.5, 0.4))

    def test_hand_loss_resets_state(self):
        self.nav.update(0.5, 0.5, 0.0)
        self.nav.update(0.7, 0.5, 0.1)

        self.assertIsNone(
            self.nav.update(0.7, 0.5, 0.2, hand_present=False)
        )

        # New hand establishes a fresh anchor.
        self.assertIsNone(self.nav.update(0.4, 0.5, 0.3))
        self.assertIsNone(self.nav.update(0.6, 0.5, 0.4))

    def test_invalid_coordinates(self):
        with self.assertRaises(ValueError):
            self.nav.update(1.5, 0.5, 0.0)

    def test_timestamp_must_increase(self):
        self.nav.update(0.5, 0.5, 1.0)

        with self.assertRaises(ValueError):
            self.nav.update(0.6, 0.5, 1.0)


if __name__ == "__main__":
    unittest.main()
