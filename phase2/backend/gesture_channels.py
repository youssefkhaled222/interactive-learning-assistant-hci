
"""Independent $1 gesture input channels for object and skeleton trajectories.

This module does not access cameras, publish events, or modify the game engine.
Call add_point() with normalized coordinates from an existing tracking pipeline.
"""

from collections import deque
from threading import RLock
from typing import Optional, Sequence

try:
    from .unistroke import Match, UnistrokeRecognizer
except ImportError:
    from unistroke import Match, UnistrokeRecognizer


SUPPORTED_CHANNELS = ("object", "skeleton")


class GestureChannel:
    """Collect and recognize one continuous pointer trajectory."""

    def __init__(
        self,
        name: str,
        recognizer: UnistrokeRecognizer,
        *,
        max_points: int = 500,
        min_duration: float = 0.3,
        max_gap: float = 0.5,
    ):
        if name not in SUPPORTED_CHANNELS:
            raise ValueError(f"Unsupported channel: {name}")
        if max_points < 12:
            raise ValueError("max_points must be at least 12")
        if min_duration <= 0 or max_gap <= 0:
            raise ValueError("durations must be positive")

        self.name = name
        self.recognizer = recognizer
        self.max_points = max_points
        self.min_duration = min_duration
        self.max_gap = max_gap

        self._points = deque(maxlen=max_points)
        self._lock = RLock()

    def add_point(
        self,
        x: float,
        y: float,
        timestamp: float,
    ) -> Optional[Match]:
        """Add one normalized point. Returns None until a stroke is finalized."""

        with self._lock:
            self._validate_point(x, y, timestamp)

            if self._points and timestamp <= self._points[-1][2]:
                raise ValueError("timestamps must be strictly increasing")

            if self._points and timestamp - self._points[-1][2] > self.max_gap:
                self._points.clear()

            self._points.append((float(x), float(y), float(timestamp)))
            return None

    def finish(self) -> Match:
        """Recognize the collected stroke and clear the buffer."""

        with self._lock:
            points = list(self._points)
            self._points.clear()

        if len(points) < 12:
            raise ValueError("Not enough points to recognize a gesture")

        duration = points[-1][2] - points[0][2]
        if duration < self.min_duration:
            raise ValueError("Gesture duration is too short")

        stroke = [(x, y) for x, y, _ in points]
        return self.recognizer.recognize(stroke)

    def reset(self) -> None:
        with self._lock:
            self._points.clear()

    @property
    def point_count(self) -> int:
        with self._lock:
            return len(self._points)

    @staticmethod
    def _validate_point(x: float, y: float, timestamp: float) -> None:
        values = (x, y, timestamp)
        try:
            valid = all(
                isinstance(value, (int, float))
                and not isinstance(value, bool)
                for value in values
            )
        except TypeError:
            valid = False

        if not valid:
            raise ValueError("coordinates and timestamp must be numeric")

        import math

        if not all(math.isfinite(value) for value in values):
            raise ValueError("coordinates and timestamp must be finite")

        if not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0):
            raise ValueError("coordinates must be normalized to [0, 1]")


class GestureChannels:
    """Own independent object and skeleton gesture channels."""

    def __init__(self, recognizer: UnistrokeRecognizer):
        self.object = GestureChannel("object", recognizer)
        self.skeleton = GestureChannel("skeleton", recognizer)

    def reset(self) -> None:
        self.object.reset()
        self.skeleton.reset()
