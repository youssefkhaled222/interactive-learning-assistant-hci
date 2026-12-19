
import math
import sys
import unittest
from pathlib import Path

from backend.gesture_channels import GestureChannel, GestureChannels
from backend.unistroke import UnistrokeRecognizer


def make_circle(count=80):
    return [
        (
            0.5 + 0.2 * math.cos(2 * math.pi * i / count),
            0.5 + 0.2 * math.sin(2 * math.pi * i / count),
        )
        for i in range(count + 1)
    ]


class TestGestureChannels(unittest.TestCase):

    def setUp(self):
        self.recognizer = UnistrokeRecognizer()
        self.recognizer.add_template("circle", make_circle())
        self.channels = GestureChannels(self.recognizer)

    def feed_stroke(self, channel):
        for i, (x, y) in enumerate(make_circle()):
            channel.add_point(x, y, i * 0.01)

    def test_object_channel_recognizes_gesture(self):
        self.feed_stroke(self.channels.object)

        result = self.channels.object.finish()

        self.assertEqual(result.label, "circle")
        self.assertTrue(result.accepted)
        self.assertEqual(self.channels.object.point_count, 0)

    def test_skeleton_channel_recognizes_gesture(self):
        self.feed_stroke(self.channels.skeleton)

        result = self.channels.skeleton.finish()

        self.assertEqual(result.label, "circle")
        self.assertTrue(result.accepted)

    def test_channels_are_independent(self):
        self.channels.object.add_point(0.2, 0.2, 0.0)
        self.channels.skeleton.add_point(0.3, 0.3, 0.0)

        self.assertEqual(self.channels.object.point_count, 1)
        self.assertEqual(self.channels.skeleton.point_count, 1)

        self.channels.object.reset()

        self.assertEqual(self.channels.object.point_count, 0)
        self.assertEqual(self.channels.skeleton.point_count, 1)

    def test_invalid_coordinates_rejected(self):
        with self.assertRaises(ValueError):
            self.channels.object.add_point(1.5, 0.5, 0.0)

    def test_timestamp_must_increase(self):
        self.channels.object.add_point(0.2, 0.2, 1.0)

        with self.assertRaises(ValueError):
            self.channels.object.add_point(0.3, 0.3, 1.0)

    def test_long_gap_starts_new_stroke(self):
        self.channels.object.add_point(0.2, 0.2, 0.0)
        self.channels.object.add_point(0.3, 0.3, 1.0)

        self.assertEqual(self.channels.object.point_count, 1)

    def test_finish_rejects_short_stroke(self):
        self.channels.object.add_point(0.2, 0.2, 0.0)

        with self.assertRaises(ValueError):
            self.channels.object.finish()


if __name__ == "__main__":
    unittest.main()
