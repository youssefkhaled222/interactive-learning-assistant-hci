"""Per-session 9-target, local MediaPipe iris-feature calibration.

The data structure contains only numeric eye measurements, no face images.
The first four corner targets build a provisional 3-parameter affine eye model
using iris features only. Targets 5-8 refine the same model without changing
its feature set, and target 9 (center) is held out for final validation by fit().

The final calibrated model continues to use all five features:
[1.0, iris_x, iris_y, nose_x, nose_y].
"""

import math
from collections import deque

import numpy as np


TARGET_COUNT = 9
MIN_SAMPLE_COUNT = 4
FIXATION_WINDOW_SECONDS = 1.5
PREVIEW_MIN_POINTS = 4
FIXATION_IRIS_STD_MAX = 0.045
FIXATION_NOSE_STD_MAX = 0.035
MIN_SEED_IRIS_SEPARATION = 0.015
MIN_DESIGN_SINGULAR_VALUE = 0.005
MAX_DESIGN_CONDITION = 250.0
MAX_SOLVE_CONDITION = 1e5


def _point(landmarks, index):
    p = landmarks[index]
    return float(p.x), float(p.y)


def _between(value, a, b):
    return (value - min(a, b)) / max(abs(a - b), 0.0001)


def eye_features(landmarks):
    """Require actual 478 iris landmarks. Never manufacture an eye position."""

    if len(landmarks) < 478:
        return None

    try:
        rh = _between(
            _point(landmarks, 468)[0],
            _point(landmarks, 33)[0],
            _point(landmarks, 133)[0],
        )

        lh = _between(
            _point(landmarks, 473)[0],
            _point(landmarks, 362)[0],
            _point(landmarks, 263)[0],
        )

        rv = _between(
            _point(landmarks, 468)[1],
            _point(landmarks, 159)[1],
            _point(landmarks, 145)[1],
        )

        lv = _between(
            _point(landmarks, 473)[1],
            _point(landmarks, 386)[1],
            _point(landmarks, 374)[1],
        )

        nose = _point(landmarks, 1)

        feature = np.array(
            [
                1.0,
                (rh + lh) / 2,
                (rv + lv) / 2,
                nose[0],
                nose[1],
            ],
            dtype=float,
        )

        if not np.isfinite(feature).all():
            return None

        if any(abs(v) > 3 for v in feature):
            return None

        if not (
            0 <= feature[1] <= 1
            and -0.3 <= feature[2] <= 1.3
        ):
            return None

        return feature

    except (IndexError, TypeError, ValueError, OverflowError):
        return None


class GazeCalibrator:
    def __init__(self, *, min_samples=MIN_SAMPLE_COUNT, fixation_window=FIXATION_WINDOW_SECONDS):
        self.min_samples = max(2, int(min_samples))
        self.fixation_window = max(0.5, float(fixation_window))
        self.samples = deque(maxlen=120)
        self.points = []
        self.coefficients = None
        self.preview_coefficients = None
        self.quality = None
        self.viewport = None

    @property
    def calibrated(self):
        return self.coefficients is not None

    @property
    def preview_ready(self):
        return self.preview_coefficients is not None

    def reset(self):
        self.samples.clear()
        self.points.clear()
        self.coefficients = None
        self.preview_coefficients = None
        self.quality = None
        self.viewport = None

    def track(self, feature, now):
        if feature is not None:
            self.samples.append((now, feature))

        while self.samples and now - self.samples[0][0] > max(1.5, self.fixation_window + 0.5):
            self.samples.popleft()

    def capture(self, *, index, x, y, width, height, now):
        if (
            type(index) is not int
            or index != len(self.points)
            or index >= TARGET_COUNT
        ):
            raise ValueError(
                'Unexpected calibration target; use the displayed dot in order'
            )

        if not (
            all(
                type(v) in (int, float) and math.isfinite(v)
                for v in (x, y, width, height)
            )
            and 0.02 <= x <= 0.98
            and 0.02 <= y <= 0.98
            and 320 <= width <= 10000
            and 240 <= height <= 10000
        ):
            raise ValueError(
                'Invalid calibration target or screen geometry'
            )

        size = (int(width), int(height))

        if self.viewport is not None and size != self.viewport:
            raise ValueError(
                'Browser size changed; reset calibration'
            )

        recent = [
            feature
            for timestamp, feature in self.samples
            if now - timestamp <= self.fixation_window
        ]

        if len(recent) < self.min_samples:
            raise ValueError(
                'Cannot see steady eyes yet; face the camera and wait one second'
            )

        group = np.stack(recent, axis=0)

        iris_std = float(
            np.max(np.std(group[:, 1:3], axis=0))
        )

        nose_std = float(
            np.max(np.std(group[:, 3:5], axis=0))
        )

        if iris_std > FIXATION_IRIS_STD_MAX:
            raise ValueError(
                'Eyes moved too much; keep your gaze steady on the target'
            )

        if nose_std > FIXATION_NOSE_STD_MAX:
            raise ValueError(
                'Head moved too much; keep your head still'
            )

        mean_feature = np.mean(group, axis=0)

        # Require a distinct iris position from every previously captured
        # target, including targets 5-9.
        if self.points:
            min_distance = min(
                float(
                    np.linalg.norm(
                        mean_feature[1:3] - prior_feature[1:3]
                    )
                )
                for prior_feature, _ in self.points
            )

            if min_distance < MIN_SEED_IRIS_SEPARATION:
                raise ValueError(
                    'Gaze did not shift enough from the previous targets'
                )

        self.viewport = size

        self.points.append(
            (
                mean_feature,
                np.array([x, y], dtype=float),
            )
        )

        # Refresh the iris-only provisional model after each new target,
        # starting when four distinct target observations are available.
        self._fit_preview()

        # The ninth target is reserved for held-out validation.
        # If final fitting fails, roll back only this target so the user
        # can retry the center without repeating the first eight targets.
        if len(self.points) == TARGET_COUNT:
            try:
                self.fit()

            except (ValueError, np.linalg.LinAlgError) as exc:
                self.points.pop()
                self.coefficients = None

                if isinstance(exc, np.linalg.LinAlgError):
                    self.quality = {
                        'accepted': False,
                        'error': 'numerical_fit_failure',
                    }

                    raise ValueError(
                        'Calibration could not be solved. Retry the center target.'
                    ) from exc

                raise

        return len(self.points)

    def fixation_metrics(self, now, window=FIXATION_WINDOW_SECONDS):
        """Return strict fixation and iris-shift metrics without mutating state."""

        recent = [
            feature
            for timestamp, feature in self.samples
            if now - timestamp <= self.fixation_window
        ]

        if len(recent) < self.min_samples:
            return {
                'has_samples': False,
                'sample_count': len(recent),
                'min_samples': self.min_samples,
                'fixation_ready': False,
                'seed_iris_distinct': len(self.points) == 0,
                'min_seed_distance': None,
                'iris_std': None,
                'nose_std': None,
                'mean_feature': None,
            }

        group = np.stack(recent, axis=0)

        iris_std = float(
            np.max(np.std(group[:, 1:3], axis=0))
        )

        nose_std = float(
            np.max(np.std(group[:, 3:5], axis=0))
        )

        mean_feature = np.mean(group, axis=0)

        fixation_ready = (
            iris_std <= FIXATION_IRIS_STD_MAX
            and nose_std <= FIXATION_NOSE_STD_MAX
        )

        min_seed_distance = None

        if self.points:
            min_seed_distance = min(
                float(
                    np.linalg.norm(
                        mean_feature[1:3] - prior_feature[1:3]
                    )
                )
                for prior_feature, _ in self.points
            )

            seed_iris_distinct = (
                min_seed_distance >= MIN_SEED_IRIS_SEPARATION
            )
        else:
            seed_iris_distinct = True

        return {
            'has_samples': True,
            'sample_count': len(recent),
            'min_samples': self.min_samples,
            'fixation_ready': fixation_ready,
            'seed_iris_distinct': seed_iris_distinct,
            'min_seed_distance': min_seed_distance,
            'iris_std': iris_std,
            'nose_std': nose_std,
            'mean_feature': mean_feature,
        }

    def preview_diagnostics(self):
        """Explain why the iris-only provisional model is or is not ready."""

        count = len(self.points)

        result = {
            "points": count,
            "ready": self.preview_ready,
            "reason": "insufficient_points",
            "iris_x_span": None,
            "iris_y_span": None,
            "target_x_span": None,
            "target_y_span": None,
            "singular_values": None,
            "matrix_rank": None,
            "design_condition": None,
            "solve_condition": None,
            "train_error": None,
            "predicted_x_span": None,
            "predicted_y_span": None,
        }

        if count < PREVIEW_MIN_POINTS:
            return result

        try:
            training_points = self.points[:8]

            a = np.stack([
                feature for feature, _ in training_points
            ])

            b = np.stack([
                target for _, target in training_points
            ])

            if not np.isfinite(a).all() or not np.isfinite(b).all():
                result["reason"] = "non_finite_data"
                return result

            result["iris_x_span"] = float(np.ptp(a[:, 1]))
            result["iris_y_span"] = float(np.ptp(a[:, 2]))
            result["target_x_span"] = float(np.ptp(b[:, 0]))
            result["target_y_span"] = float(np.ptp(b[:, 1]))

            if result["iris_x_span"] < 0.025:
                result["reason"] = "iris_x_span_too_small"
                return result

            if result["iris_y_span"] < 0.025:
                result["reason"] = "iris_y_span_too_small"
                return result

            if (
                result["target_x_span"] < 0.15
                or result["target_y_span"] < 0.15
            ):
                result["reason"] = "target_span_too_small"
                return result

            a3 = a[:, :3]

            singular_values = np.linalg.svd(
                a3,
                compute_uv=False,
            )

            result["singular_values"] = [
                float(value) for value in singular_values
            ]

            rank = int(
                np.linalg.matrix_rank(
                    a3,
                    tol=MIN_DESIGN_SINGULAR_VALUE,
                )
            )

            design_condition = float(np.linalg.cond(a3))

            result["matrix_rank"] = rank
            result["design_condition"] = design_condition

            if (
                len(singular_values) < 3
                or not np.isfinite(singular_values).all()
                or float(singular_values[-1]) < MIN_DESIGN_SINGULAR_VALUE
            ):
                result["reason"] = "design_singular_value_too_small"
                return result

            if rank < 3:
                result["reason"] = "design_rank_below_3"
                return result

            if design_condition > MAX_DESIGN_CONDITION:
                result["reason"] = "design_condition_too_high"
                return result

            normal = (
                a3.T @ a3
                + np.diag([0.0, 1e-4, 1e-4])
            )

            solve_condition = float(np.linalg.cond(normal))
            result["solve_condition"] = solve_condition

            if (
                not np.isfinite(normal).all()
                or not math.isfinite(solve_condition)
                or solve_condition > MAX_SOLVE_CONDITION
            ):
                result["reason"] = "solve_condition_too_high"
                return result

            coeff3 = np.linalg.solve(
                normal,
                a3.T @ b,
            )

            if not np.isfinite(coeff3).all():
                result["reason"] = "coefficients_non_finite"
                return result

            coefficients = np.zeros(
                (a.shape[1], 2),
                dtype=float,
            )

            coefficients[:3, :] = coeff3

            predicted = a @ coefficients

            if not np.isfinite(predicted).all():
                result["reason"] = "predictions_non_finite"
                return result

            train_error = float(
                np.median(
                    np.linalg.norm(predicted - b, axis=1)
                )
            )

            predicted_x_span = float(np.ptp(predicted[:, 0]))
            predicted_y_span = float(np.ptp(predicted[:, 1]))

            result["train_error"] = train_error
            result["predicted_x_span"] = predicted_x_span
            result["predicted_y_span"] = predicted_y_span

            if train_error > 0.15:
                result["reason"] = "training_error_too_high"

            elif predicted_x_span < 0.15:
                result["reason"] = "predicted_x_span_too_small"

            elif predicted_y_span < 0.15:
                result["reason"] = "predicted_y_span_too_small"

            else:
                result["reason"] = "accepted"

            return result

        except (np.linalg.LinAlgError, ValueError, IndexError) as exc:
            result["reason"] = "diagnostic_error"
            result["error"] = str(exc)
            return result

    def _fit_preview(self):
        """Fit a stable iris-only provisional model using 4-8 training points."""

        self.preview_coefficients = None

        if len(self.points) < PREVIEW_MIN_POINTS:
            return

        training_points = self.points[:8]

        a = np.stack([
            feature for feature, _ in training_points
        ])

        b = np.stack([
            target for _, target in training_points
        ])

        if (
            not np.isfinite(a).all()
            or not np.isfinite(b).all()
            or float(np.ptp(a[:, 1])) < 0.025
            or float(np.ptp(a[:, 2])) < 0.025
            or float(np.ptp(b[:, 0])) < 0.15
            or float(np.ptp(b[:, 1])) < 0.15
        ):
            return

        a3 = a[:, :3]

        try:
            singular_values = np.linalg.svd(
                a3,
                compute_uv=False,
            )

            if (
                len(singular_values) < 3
                or not np.isfinite(singular_values).all()
                or float(singular_values[-1]) < MIN_DESIGN_SINGULAR_VALUE
                or int(
                    np.linalg.matrix_rank(
                        a3,
                        tol=MIN_DESIGN_SINGULAR_VALUE,
                    )
                ) < 3
                or float(np.linalg.cond(a3)) > MAX_DESIGN_CONDITION
            ):
                return

            normal3 = (
                a3.T @ a3
                + np.diag([0.0, 1e-4, 1e-4])
            )

            solve_condition = float(np.linalg.cond(normal3))

            if (
                not np.isfinite(normal3).all()
                or not math.isfinite(solve_condition)
                or solve_condition > MAX_SOLVE_CONDITION
            ):
                return

            coeff3 = np.linalg.solve(
                normal3,
                a3.T @ b,
            )

            if not np.isfinite(coeff3).all():
                return

            coefficients = np.zeros(
                (a.shape[1], 2),
                dtype=float,
            )

            coefficients[:3, :] = coeff3

            if not np.isfinite(coefficients).all():
                return

            predicted = a @ coefficients

            if not np.isfinite(predicted).all():
                return

            train_error = float(
                np.median(
                    np.linalg.norm(predicted - b, axis=1)
                )
            )

            if (
                train_error > 0.15
                or float(np.ptp(predicted[:, 0])) < 0.15
                or float(np.ptp(predicted[:, 1])) < 0.15
            ):
                return

            self.preview_coefficients = coefficients

        except (np.linalg.LinAlgError, ValueError):
            self.preview_coefficients = None

    def preview_predict(self, feature):
        """Return a provisional normalized screen point after four targets."""

        if not self.preview_ready or feature is None:
            return None

        result = feature @ self.preview_coefficients

        if not np.isfinite(result).all():
            return None

        return (
            float(np.clip(result[0], 0.0, 1.0)),
            float(np.clip(result[1], 0.0, 1.0)),
        )

    def fit(self):
        """Fit final model on eight targets and validate on the ninth."""

        if len(self.points) != TARGET_COUNT:
            raise ValueError(
                'Nine calibration points are required'
            )

        a = np.stack(
            [feature for feature, _ in self.points[:8]]
        )

        b = np.stack(
            [target for _, target in self.points[:8]]
        )

        penalty = np.eye(a.shape[1]) * 0.0005
        penalty[0, 0] = 0.0

        coefficients = np.linalg.solve(
            a.T @ a + penalty,
            a.T @ b,
        )

        predicted = a @ coefficients

        train_error = float(
            np.median(
                np.linalg.norm(predicted - b, axis=1)
            )
        )

        held_feature, held_target = self.points[8]

        test_error = float(
            np.linalg.norm(
                held_feature @ coefficients - held_target
            )
        )

        if (
            np.ptp(a[:, 1]) < 0.025
            or np.ptp(a[:, 2]) < 0.025
            or train_error > 0.15
            or test_error > 0.20
        ):
            self.coefficients = None

            self.quality = {
                'train': round(train_error, 3),
                'held_out': round(test_error, 3),
                'accepted': False,
            }

            raise ValueError(
                'Calibration quality too low. Reset, improve lighting and retry.'
            )

        self.coefficients = coefficients

        self.quality = {
            'train': round(train_error, 3),
            'held_out': round(test_error, 3),
            'accepted': True,
        }

    def predict(self, feature):
        """Return final calibrated normalized screen coordinates."""

        if not self.calibrated or feature is None:
            return None

        result = feature @ self.coefficients

        if not np.isfinite(result).all():
            return None

        return (
            float(result[0]),
            float(result[1]),
        )
