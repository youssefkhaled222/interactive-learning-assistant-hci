
"""Thumb-based navigation intent detection.

Consumes normalized thumb-tip coordinates from an existing MediaPipe pipeline.
Does not open a camera, publish events, or send game commands.
"""

import math
from typing import Optional


class ThumbNavigation:
    """Debounced horizontal thumb navigation with center re-arming."""

    def __init__(
        self,
        *,
        threshold: float = 0.12,
        rearm_threshold: float = 0.05,
        required_frames: int = 3,
        cooldown: float = 0.6,
    ):
        if not 0 < rearm_threshold < threshold <= 1:
            raise ValueError("thresholds must satisfy 0 < rearm < threshold <= 1")
        if required_frames < 1:
            raise ValueError("required_frames must be at least 1")
        if cooldown < 0:
            raise ValueError("cooldown cannot be negative")

        self.threshold = threshold
        self.rearm_threshold = rearm_threshold
        self.required_frames = required_frames
        self.cooldown = cooldown

        self._anchor_x = None
        self._last_timestamp = None
        self._candidate = None
        self._candidate_frames = 0
        self._armed = True
        self._last_intent_time = float("-inf")

    def update(
        self,
        x: float,
        y: float,
        timestamp: float,
        *,
        hand_present: bool = True,
        pinch_active: bool = False,
    ) -> Optional[str]:
        """Return 'previous', 'next', or None."""

        if not hand_present:
            self.reset()
            return None

        self._validate(x, y, timestamp)

        if self._last_timestamp is not None:
            if timestamp <= self._last_timestamp:
                raise ValueError("timestamps must be strictly increasing")

        self._last_timestamp = float(timestamp)

        # Pinch owns the interaction while active.
        if pinch_active:
            self._candidate = None
            self._candidate_frames = 0
            return None

        if self._anchor_x is None:
            self._anchor_x = float(x)
            return None

        displacement = float(x) - self._anchor_x

        # Re-arm only after returning close to the original center.
        if not self._armed:
            if abs(displacement) <= self.rearm_threshold:
                self._armed = True
                self._candidate = None
                self._candidate_frames = 0
                self._anchor_x = float(x)
            return None

        direction = None
        if displacement >= self.threshold:
            direction = "next"
        elif displacement <= -self.threshold:
            direction = "previous"

        if direction is None:
            self._candidate = None
            self._candidate_frames = 0
            return None

        if direction == self._candidate:
            self._candidate_frames += 1
        else:
            self._candidate = direction
            self._candidate_frames = 1

        if self._candidate_frames < self.required_frames:
            return None

        if timestamp - self._last_intent_time < self.cooldown:
            return None

        self._last_intent_time = float(timestamp)
        self._armed = False
        self._candidate = None
        self._candidate_frames = 0

        return direction

    def reset(self) -> None:
        """Clear tracking state, for example when the hand is lost."""
        self._anchor_x = None
        self._last_timestamp = None
        self._candidate = None
        self._candidate_frames = 0
        self._armed = True
        self._last_intent_time = float("-inf")

    @staticmethod
    def _validate(x: float, y: float, timestamp: float) -> None:
        values = (x, y, timestamp)

        if any(
            not isinstance(value, (int, float)) or isinstance(value, bool)
            for value in values
        ):
            raise ValueError("coordinates and timestamp must be numeric")

        if not all(math.isfinite(value) for value in values):
            raise ValueError("coordinates and timestamp must be finite")

        if not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0):
            raise ValueError("coordinates must be normalized to [0, 1]")
