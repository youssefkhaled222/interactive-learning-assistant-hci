"""Nine-target calibration using GazeTracking horizontal/vertical ratios.

Features: [1.0, horizontal_ratio, vertical_ratio].
The first eight targets train the affine model.
The ninth target is held out for final validation.
Only numeric eye measurements are stored.
"""

import math
from collections import deque

import numpy as np


TARGET_COUNT = 9
TRAINING_TARGET_COUNT = 8
MIN_SAMPLE_COUNT = 6
PREVIEW_MIN_POINTS = 4

FIXATION_H_STD_MAX = 0.035
FIXATION_V_STD_MAX = 0.035
MIN_GAZE_SEPARATION = 0.025

MIN_SINGULAR_VALUE = 0.005
MAX_DESIGN_CONDITION = 250.0
MAX_TRAIN_ERROR = 0.15
MAX_HELD_OUT_ERROR = 0.20


def gaze_features(horizontal, vertical):
    """Validate real GazeTracking ratios; never manufacture missing values."""

    try:
        h = float(horizontal)
        v = float(vertical)

        if not math.isfinite(h) or not math.isfinite(v):
            return None

        if not (0.0 <= h <= 1.0 and 0.0 <= v <= 1.0):
            return None

        return np.array([1.0, h, v], dtype=float)

    except (TypeError, ValueError, OverflowError):
        return None


class GazeCalibrator:
    def __init__(self):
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
            feature = np.asarray(feature, dtype=float)

            if (
                feature.shape == (3,)
                and np.isfinite(feature).all()
                and abs(float(feature[0]) - 1.0) < 1e-6
            ):
                self.samples.append((now, feature.copy()))

        while self.samples and now - self.samples[0][0] > 1.5:
            self.samples.popleft()

    def fixation_metrics(self, now, window=0.95):
        recent = [
            feature
            for timestamp, feature in self.samples
            if now - timestamp <= window
        ]

        if len(recent) < MIN_SAMPLE_COUNT:
            return {
                'has_samples': False,
                'fixation_ready': False,
                'seed_iris_distinct': len(self.points) == 0,
                'seed_gaze_distinct': len(self.points) == 0,
                'min_seed_distance': None,
                'horizontal_std': None,
                'vertical_std': None,
                'iris_std': None,
                'nose_std': None,
                'mean_feature': None,
            }

        group = np.stack(recent, axis=0)
        h_std = float(np.std(group[:, 1]))
        v_std = float(np.std(group[:, 2]))
        mean_feature = np.mean(group, axis=0)

        fixation_ready = (
            h_std <= FIXATION_H_STD_MAX
            and v_std <= FIXATION_V_STD_MAX
        )

        min_distance = None

        if self.points:
            min_distance = min(
                float(np.linalg.norm(
                    mean_feature[1:3] - prior_feature[1:3]
                ))
                for prior_feature, _ in self.points
            )

        distinct = (
            True if min_distance is None
            else min_distance >= MIN_GAZE_SEPARATION
        )

        return {
            'has_samples': True,
            'fixation_ready': fixation_ready,
            'seed_iris_distinct': distinct,
            'seed_gaze_distinct': distinct,
            'min_seed_distance': min_distance,
            'horizontal_std': h_std,
            'vertical_std': v_std,
            'iris_std': None,
            'nose_std': None,
            'mean_feature': mean_feature,
        }

    def capture(self, *, index, x, y, width, height, now):
        if (
            type(index) is not int
            or index != len(self.points)
            or index >= TARGET_COUNT
        ):
            raise ValueError('Unexpected calibration target; follow the displayed order')

        if not (
            all(
                type(value) in (int, float)
                and math.isfinite(value)
                for value in (x, y, width, height)
            )
            and 0.02 <= x <= 0.98
            and 0.02 <= y <= 0.98
            and 320 <= width <= 10000
            and 240 <= height <= 10000
        ):
            raise ValueError('Invalid calibration target or screen geometry')

        size = (int(width), int(height))

        if self.viewport is not None and size != self.viewport:
            raise ValueError('Browser size changed; reset calibration')

        fixation = self.fixation_metrics(now)

        if not fixation['has_samples']:
            raise ValueError('Not enough eye samples; keep looking at the target')

        if not fixation['fixation_ready']:
            raise ValueError('Eye movement is too unstable; hold your gaze steady')

        if not fixation['seed_gaze_distinct']:
            raise ValueError('Gaze did not shift enough from the previous target')

        mean_feature = fixation['mean_feature'].copy()

        self.viewport = size
        self.points.append((
            mean_feature,
            np.array([x, y], dtype=float),
        ))

        self._fit_preview()

        if len(self.points) == TARGET_COUNT:
            try:
                self.fit()
            except (ValueError, np.linalg.LinAlgError) as exc:
                self.points.pop()
                self.coefficients = None
                self._fit_preview()
                raise ValueError(
                    'Final center validation failed. Retry the center target.'
                ) from exc

        return len(self.points)

    def _training_data(self):
        training = self.points[:TRAINING_TARGET_COUNT]

        a = np.stack([feature for feature, _ in training])
        b = np.stack([target for _, target in training])

        return a, b

    def _design_is_valid(self, a):
        if (
            a.ndim != 2
            or a.shape[1] != 3
            or not np.isfinite(a).all()
        ):
            return False

        singular = np.linalg.svd(a, compute_uv=False)

        return bool(
            len(singular) == 3
            and np.isfinite(singular).all()
            and singular[-1] >= MIN_SINGULAR_VALUE
            and np.linalg.matrix_rank(
                a, tol=MIN_SINGULAR_VALUE
            ) == 3
            and np.linalg.cond(a) <= MAX_DESIGN_CONDITION
        )

    def _solve(self, a, b):
        if not self._design_is_valid(a):
            raise ValueError('Gaze directions do not provide enough calibration variation')

        penalty = np.diag([0.0, 1e-4, 1e-4])
        normal = a.T @ a + penalty

        coefficients = np.linalg.solve(normal, a.T @ b)

        if not np.isfinite(coefficients).all():
            raise ValueError('Calibration produced invalid coefficients')

        return coefficients

    def preview_diagnostics(self):
        count = len(self.points)

        result = {
            'points': count,
            'ready': self.preview_ready,
            'reason': 'insufficient_points',
            'horizontal_span': None,
            'vertical_span': None,
            'target_x_span': None,
            'target_y_span': None,
            'train_error': None,
            'matrix_rank': None,
            'design_condition': None,
        }

        if count < PREVIEW_MIN_POINTS:
            return result

        try:
            a, b = self._training_data()

            result['horizontal_span'] = float(np.ptp(a[:, 1]))
            result['vertical_span'] = float(np.ptp(a[:, 2]))
            result['target_x_span'] = float(np.ptp(b[:, 0]))
            result['target_y_span'] = float(np.ptp(b[:, 1]))
            result['matrix_rank'] = int(np.linalg.matrix_rank(a))
            result['design_condition'] = float(np.linalg.cond(a))

            if result['horizontal_span'] < 0.025:
                result['reason'] = 'horizontal_span_too_small'
                return result

            if result['vertical_span'] < 0.025:
                result['reason'] = 'vertical_span_too_small'
                return result

            if not self._design_is_valid(a):
                result['reason'] = 'design_geometry_invalid'
                return result

            coefficients = self._solve(a, b)
            predicted = a @ coefficients

            error = float(np.median(
                np.linalg.norm(predicted - b, axis=1)
            ))

            result['train_error'] = error

            if error > MAX_TRAIN_ERROR:
                result['reason'] = 'training_error_too_high'
            else:
                result['reason'] = 'accepted'

            return result

        except (ValueError, np.linalg.LinAlgError) as exc:
            result['reason'] = 'diagnostic_error'
            result['error'] = str(exc)
            return result

    def _fit_preview(self):
        self.preview_coefficients = None

        if len(self.points) < PREVIEW_MIN_POINTS:
            return

        try:
            a, b = self._training_data()

            if (
                np.ptp(a[:, 1]) < 0.025
                or np.ptp(a[:, 2]) < 0.025
            ):
                return

            coefficients = self._solve(a, b)
            predicted = a @ coefficients

            error = float(np.median(
                np.linalg.norm(predicted - b, axis=1)
            ))

            if error <= MAX_TRAIN_ERROR:
                self.preview_coefficients = coefficients

        except (ValueError, np.linalg.LinAlgError):
            self.preview_coefficients = None

    def preview_predict(self, feature):
        if not self.preview_ready or feature is None:
            return None

        feature = np.asarray(feature, dtype=float)

        if feature.shape != (3,) or not np.isfinite(feature).all():
            return None

        result = feature @ self.preview_coefficients

        if not np.isfinite(result).all():
            return None

        return (
            float(np.clip(result[0], 0.0, 1.0)),
            float(np.clip(result[1], 0.0, 1.0)),
        )

    def fit(self):
        if len(self.points) != TARGET_COUNT:
            raise ValueError('Nine calibration points are required')

        a, b = self._training_data()
        coefficients = self._solve(a, b)

        predicted = a @ coefficients

        train_error = float(np.median(
            np.linalg.norm(predicted - b, axis=1)
        ))

        held_feature, held_target = self.points[8]

        test_error = float(np.linalg.norm(
            held_feature @ coefficients - held_target
        ))

        if (
            train_error > MAX_TRAIN_ERROR
            or test_error > MAX_HELD_OUT_ERROR
        ):
            self.coefficients = None
            self.quality = {
                'train': round(train_error, 3),
                'held_out': round(test_error, 3),
                'accepted': False,
            }
            raise ValueError('Calibration quality too low; retry the center target')

        self.coefficients = coefficients
        self.quality = {
            'train': round(train_error, 3),
            'held_out': round(test_error, 3),
            'accepted': True,
        }

    def predict(self, feature):
        if not self.calibrated or feature is None:
            return None

        feature = np.asarray(feature, dtype=float)

        if feature.shape != (3,) or not np.isfinite(feature).all():
            return None

        result = feature @ self.coefficients

        if not np.isfinite(result).all():
            return None

        # Do NOT clip here: an out-of-range prediction means the user looks
        # outside the calibrated area. Clipping would turn it into a fake
        # edge point and could select an object at the preview border.
        return float(result[0]), float(result[1])
