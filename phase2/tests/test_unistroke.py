
import math
import unittest

from backend.unistroke import UnistrokeRecognizer, prepare_stroke


def make_circle(cx=0.5, cy=0.5, radius=0.2, count=80):
    return [
        (
            cx + radius * math.cos(2 * math.pi * i / count),
            cy + radius * math.sin(2 * math.pi * i / count),
        )
        for i in range(count + 1)
    ]


def make_zigzag(count=80):
    points = []
    for i in range(count + 1):
        x = 0.15 + 0.7 * i / count
        y = 0.3 if (i // 10) % 2 == 0 else 0.7
        points.append((x, y))
    return points


class TestUnistroke(unittest.TestCase):

    def setUp(self):
        self.recognizer = UnistrokeRecognizer()
        self.recognizer.add_template("circle", make_circle())
        self.recognizer.add_template("zigzag", make_zigzag())

    def test_circle_recognized(self):
        result = self.recognizer.recognize(make_circle())
        self.assertEqual(result.label, "circle")
        self.assertTrue(result.accepted)

    def test_zigzag_recognized(self):
        result = self.recognizer.recognize(make_zigzag())
        self.assertEqual(result.label, "zigzag")
        self.assertTrue(result.accepted)

    def test_translation_invariance(self):
        result = self.recognizer.recognize(
            make_circle(cx=0.7, cy=0.3)
        )
        self.assertEqual(result.label, "circle")
        self.assertTrue(result.accepted)

    def test_scale_invariance(self):
        result = self.recognizer.recognize(
            make_circle(radius=0.1)
        )
        self.assertEqual(result.label, "circle")
        self.assertTrue(result.accepted)

    def test_invalid_short_stroke(self):
        with self.assertRaises(ValueError):
            prepare_stroke([(0.1, 0.1), (0.2, 0.2)])

    def test_invalid_coordinates(self):
        with self.assertRaises(ValueError):
            prepare_stroke([(0.1, 0.1)] * 5 + [(1.5, 0.5)] * 10)

    def test_empty_recognizer(self):
      recognizer = UnistrokeRecognizer()
      with self.assertRaisesRegex(ValueError, "No templates registered"):
         recognizer.recognize(make_circle())


    def test_rotation_invariance(self):
        points = make_circle()
        angle = math.radians(30)

        rotated = [
            (
                0.5 + (x - 0.5) * math.cos(angle) - (y - 0.5) * math.sin(angle),
                0.5 + (x - 0.5) * math.sin(angle) + (y - 0.5) * math.cos(angle),
            )
            for x, y in points
        ]

        result = self.recognizer.recognize(rotated)
        self.assertEqual(result.label, "circle")
        self.assertTrue(result.accepted)

    def test_ambiguous_match_rejected(self):
        recognizer = UnistrokeRecognizer(
             threshold=0.0,
             margin=1.0,
        )
        recognizer.add_template("circle", make_circle())
        recognizer.add_template("circle_copy", make_circle())

        result = recognizer.recognize(make_circle())

        self.assertFalse(result.accepted)
        self.assertEqual(result.reason, "ambiguous")

if __name__ == "__main__":
    unittest.main()
