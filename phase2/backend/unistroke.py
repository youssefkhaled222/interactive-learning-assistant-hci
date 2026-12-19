
"""A self-contained $1 Unistroke Recognizer.

Input points use normalized image coordinates: (x, y).
The recognizer supports single-stroke templates such as circle and zigzag.
Similarity is a normalized matching score, NOT a probability.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable, Sequence

Point = tuple[float, float]

NUM_POINTS = 64
SQUARE_SIZE = 250.0
HALF_DIAGONAL = math.sqrt(2 * SQUARE_SIZE * SQUARE_SIZE) / 2
ANGLE_RANGE = math.radians(45)
ANGLE_PRECISION = math.radians(2)
MIN_POINTS = 12
MIN_PATH_LENGTH = 0.05
DEFAULT_THRESHOLD = 0.70
DEFAULT_MARGIN = 0.08


@dataclass(frozen=True)
class Match:
    label: str
    score: float
    accepted: bool
    margin: float
    reason: str


def _distance(a: Point, b: Point) -> float:
    return math.dist(a, b)


def _path_length(points: Sequence[Point]) -> float:
    return sum(_distance(a, b) for a, b in zip(points, points[1:]))


def _centroid(points: Sequence[Point]) -> Point:
    count = len(points)
    return (
        sum(p[0] for p in points) / count,
        sum(p[1] for p in points) / count,
    )


def _resample(points: Sequence[Point], count: int) -> list[Point]:
    if count < 2 or len(points) < 2:
        raise ValueError("Resampling requires at least two points")

    path = list(points)
    interval = _path_length(path) / (count - 1)

    if interval <= 1e-12:
        raise ValueError("Degenerate stroke")

    result = [path[0]]
    distance_since_last = 0.0
    i = 1

    while i < len(path) and len(result) < count:
        segment = _distance(path[i - 1], path[i])

        if segment <= 1e-12:
            i += 1
            continue

        if distance_since_last + segment >= interval:
            ratio = (interval - distance_since_last) / segment
            point = (
                path[i - 1][0] + ratio * (path[i][0] - path[i - 1][0]),
                path[i - 1][1] + ratio * (path[i][1] - path[i - 1][1]),
            )
            result.append(point)
            path.insert(i, point)
            distance_since_last = 0.0
        else:
            distance_since_last += segment
            i += 1

    while len(result) < count:
        result.append(path[-1])

    return result[:count]


def _rotate(points: Sequence[Point], angle: float) -> list[Point]:
    cx, cy = _centroid(points)
    cosine, sine = math.cos(angle), math.sin(angle)

    return [
        (
            (p[0] - cx) * cosine - (p[1] - cy) * sine + cx,
            (p[0] - cx) * sine + (p[1] - cy) * cosine + cy,
        )
        for p in points
    ]


def _normalize(points: Sequence[Point]) -> list[Point]:
    """Apply $1 indicative-angle rotation, non-uniform scaling and translation."""
    cx, cy = _centroid(points)
    indicative_angle = math.atan2(points[0][1] - cy, points[0][0] - cx)

    rotated = _rotate(points, -indicative_angle)

    min_x = min(p[0] for p in rotated)
    max_x = max(p[0] for p in rotated)
    min_y = min(p[1] for p in rotated)
    max_y = max(p[1] for p in rotated)

    width = max_x - min_x
    height = max_y - min_y

    if width <= 1e-12 or height <= 1e-12:
        raise ValueError("Stroke has zero width or height")

    scaled = [
        (
            p[0] * SQUARE_SIZE / width,
            p[1] * SQUARE_SIZE / height,
        )
        for p in rotated
    ]

    cx, cy = _centroid(scaled)
    return [(x - cx, y - cy) for x, y in scaled]


def _path_distance(a: Sequence[Point], b: Sequence[Point]) -> float:
    if len(a) != len(b):
        raise ValueError("Point sequences must have equal length")

    return sum(_distance(x, y) for x, y in zip(a, b)) / len(a)


def _distance_at_best_angle(
    points: Sequence[Point],
    template: Sequence[Point],
) -> float:
    """Golden-section search for the best rotational alignment."""
    a = -ANGLE_RANGE
    b = ANGLE_RANGE
    x1 = 0.61803398875 * a + 0.38196601125 * b
    x2 = 0.38196601125 * a + 0.61803398875 * b

    f1 = _path_distance(_rotate(points, x1), template)
    f2 = _path_distance(_rotate(points, x2), template)

    while abs(b - a) > ANGLE_PRECISION:
        if f1 < f2:
            b, x2, f2 = x2, x1, f1
            x1 = 0.61803398875 * a + 0.38196601125 * b
            f1 = _path_distance(_rotate(points, x1), template)
        else:
            a, x1, f1 = x1, x2, f2
            x2 = 0.38196601125 * a + 0.61803398875 * b
            f2 = _path_distance(_rotate(points, x2), template)

    return min(f1, f2)


def prepare_stroke(raw_points: Iterable[Sequence[float]]) -> list[Point]:
    """Validate and normalize one trajectory."""
    points = []

    for row in raw_points:
        if len(row) < 2:
            raise ValueError("Each point needs x and y")

        x, y = row[0], row[1]

        if (
            isinstance(x, bool) or isinstance(y, bool)
            or not isinstance(x, (int, float))
            or not isinstance(y, (int, float))
            or not math.isfinite(x) or not math.isfinite(y)
            or not 0 <= x <= 1 or not 0 <= y <= 1
        ):
            raise ValueError("Coordinates must be finite and normalized to [0, 1]")

        point = (float(x), float(y))
        if not points or _distance(point, points[-1]) > 1e-9:
            points.append(point)

    if len(points) < MIN_POINTS:
        raise ValueError(f"Need at least {MIN_POINTS} distinct trajectory points")

    if _path_length(points) < MIN_PATH_LENGTH:
        raise ValueError("Trajectory is too short")

    return _normalize(_resample(points, NUM_POINTS))


class UnistrokeRecognizer:
    def __init__(
        self,
        threshold: float = DEFAULT_THRESHOLD,
        margin: float = DEFAULT_MARGIN,
    ):
        if not 0 <= threshold <= 1:
            raise ValueError("threshold must be in [0, 1]")
        if not 0 <= margin <= 1:
            raise ValueError("margin must be in [0, 1]")

        self.threshold = threshold
        self.margin = margin
        self.templates: list[tuple[str, list[Point]]] = []

    def add_template(self, label: str, points: Iterable[Sequence[float]]) -> None:
        if not isinstance(label, str) or not label.strip():
            raise ValueError("Template label cannot be empty")

        prepared = prepare_stroke(points)
        self.templates.append((label, prepared))

    def recognize(self, points: Iterable[Sequence[float]]) -> Match:
        if not self.templates:
            raise ValueError("No templates registered")

        candidate = prepare_stroke(points)
        scores = []

        for label, template in self.templates:
            distance = _distance_at_best_angle(candidate, template)
            score = max(0.0, 1.0 - distance / HALF_DIAGONAL)
            scores.append((score, label))

        scores.sort(reverse=True)

        best_score, best_label = scores[0]
        second_score = scores[1][0] if len(scores) > 1 else 0.0
        score_margin = best_score - second_score

        accepted = (
            best_score >= self.threshold
            and (len(scores) == 1 or score_margin >= self.margin)
        )

        if best_score < self.threshold:
            reason = "below_threshold"
        elif len(scores) > 1 and score_margin < self.margin:
            reason = "ambiguous"
        else:
            reason = "accepted"

        return Match(
            label=best_label,
            score=best_score,
            accepted=accepted,
            margin=score_margin,
            reason=reason,
        )
