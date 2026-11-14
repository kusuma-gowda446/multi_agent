"""Probability calibration engine using Isotonic Regression (PAVA) and Platt Scaling.

Owner: Deepa (Knowledge and numbers).
Docs: docs/07-reasoning-and-scoring.md section B5 & docs/11-evaluation.md section 2.3.
"""

import json
import math
from pathlib import Path

from pydantic import BaseModel, Field


class CalibrationMetrics(BaseModel):
    brier_score: float
    expected_calibration_error: float
    num_samples: int


class CalibrationCurve(BaseModel):
    method: str = "isotonic"
    complaint: str = "acute_fever"
    version: str = "kb-0.2"
    points: list[tuple[float, float]] = Field(default_factory=list)
    platt_params: dict[str, float] | None = None
    metrics: CalibrationMetrics | None = None


def compute_brier_score(y_true: list[int | float], y_prob: list[float]) -> float:
    """Calculate mean squared probability error (Brier score)."""
    if not y_true or len(y_true) != len(y_prob):
        return 0.0
    total = sum((float(yt) - float(yp)) ** 2 for yt, yp in zip(y_true, y_prob, strict=False))
    return round(total / len(y_true), 4)


def compute_ece(
    y_true: list[int | float],
    y_prob: list[float],
    n_bins: int = 5,
) -> float:
    """Calculate Expected Calibration Error (ECE) across discrete probability bins."""
    if not y_true or len(y_true) != len(y_prob):
        return 0.0

    n = len(y_true)
    bin_edges = [i / n_bins for i in range(n_bins + 1)]
    ece = 0.0

    for i in range(n_bins):
        low = bin_edges[i]
        high = bin_edges[i + 1]

        # In last bin, include upper bound
        if i == n_bins - 1:
            indices = [idx for idx, p in enumerate(y_prob) if low <= p <= high]
        else:
            indices = [idx for idx, p in enumerate(y_prob) if low <= p < high]

        if not indices:
            continue

        bin_size = len(indices)
        bin_acc = sum(y_true[idx] for idx in indices) / bin_size
        bin_conf = sum(y_prob[idx] for idx in indices) / bin_size
        ece += (bin_size / n) * abs(bin_acc - bin_conf)

    return round(ece, 4)


def fit_isotonic_regression(
    y_true: list[int | float],
    y_prob: list[float],
) -> list[tuple[float, float]]:
    """Fit monotonic step curve using Pool Adjacent Violators Algorithm (PAVA)."""
    if not y_prob or len(y_prob) != len(y_true):
        return [(0.0, 0.0), (1.0, 1.0)]

    # Sort pairs by raw probability
    paired = sorted(zip(y_prob, y_true, strict=False), key=lambda x: x[0])
    x_vals = [p[0] for p in paired]
    y_vals = [float(p[1]) for p in paired]

    # Weighted PAVA
    weights = [1.0] * len(y_vals)
    targets = list(y_vals)

    i = 0
    while i < len(targets) - 1:
        if targets[i] > targets[i + 1]:
            # Violation: pool adjacent violators
            new_w = weights[i] + weights[i + 1]
            new_t = (weights[i] * targets[i] + weights[i + 1] * targets[i + 1]) / new_w
            targets[i] = new_t
            weights[i] = new_w
            del targets[i + 1]
            del weights[i + 1]
            del x_vals[i + 1]
            if i > 0:
                i -= 1
        else:
            i += 1

    # Ensure boundaries [0, 1]
    points: list[tuple[float, float]] = []
    if not x_vals or x_vals[0] > 0.0:
        points.append((0.0, 0.0))

    for x, y in zip(x_vals, targets, strict=False):
        points.append((round(x, 4), round(max(0.0, min(1.0, y)), 4)))

    if points[-1][0] < 1.0:
        points.append((1.0, 1.0))

    return points


def fit_platt_scaling(
    y_true: list[int | float],
    y_prob: list[float],
) -> dict[str, float]:
    """Fit Platt scaling (logistic regression on logit(p_raw))."""
    # Safeguard extremes
    eps = 1e-5
    logits = [math.log(max(eps, min(1 - eps, p)) / (1 - max(eps, min(1 - eps, p)))) for p in y_prob]

    # Simple gradient descent for logistic regression: y ~ sigmoid(A * x + B)
    a = 1.0
    b = 0.0
    lr = 0.05
    for _ in range(200):
        grad_a = 0.0
        grad_b = 0.0
        for x, y in zip(logits, y_true, strict=False):
            pred = 1.0 / (1.0 + math.exp(-max(-20.0, min(20.0, a * x + b))))
            err = pred - y
            grad_a += err * x
            grad_b += err
        a -= lr * (grad_a / max(1, len(logits)))
        b -= lr * (grad_b / max(1, len(logits)))

    return {"a": round(a, 4), "b": round(b, 4)}


class Calibrator:
    """Calibrator model loaded from or fitted onto tuning data."""

    def __init__(self, curve: CalibrationCurve):
        self.curve = curve

    @classmethod
    def fit(
        cls,
        y_true: list[int | float],
        y_prob: list[float],
        method: str = "isotonic",
        complaint: str = "acute_fever",
        version: str = "kb-0.2",
    ) -> "Calibrator":
        """Fit calibration curve from tuning set raw probabilities and ground truth."""
        brier = compute_brier_score(y_true, y_prob)
        ece = compute_ece(y_true, y_prob)
        metrics = CalibrationMetrics(
            brier_score=brier,
            expected_calibration_error=ece,
            num_samples=len(y_true),
        )

        if method == "isotonic":
            points = fit_isotonic_regression(y_true, y_prob)
            curve = CalibrationCurve(
                method="isotonic",
                complaint=complaint,
                version=version,
                points=points,
                metrics=metrics,
            )
        else:
            platt = fit_platt_scaling(y_true, y_prob)
            curve = CalibrationCurve(
                method="platt",
                complaint=complaint,
                version=version,
                platt_params=platt,
                metrics=metrics,
            )
        return cls(curve)

    def predict(self, p_raw: float) -> float:
        """Calibrate a raw probability."""
        p_clamped = max(0.0, min(1.0, p_raw))

        if self.curve.method == "platt" and self.curve.platt_params:
            a = self.curve.platt_params.get("a", 1.0)
            b = self.curve.platt_params.get("b", 0.0)
            eps = 1e-5
            logit = math.log(
                max(eps, min(1 - eps, p_clamped)) / (1 - max(eps, min(1 - eps, p_clamped)))
            )
            z = max(-20.0, min(20.0, a * logit + b))
            return round(1.0 / (1.0 + math.exp(-z)), 3)

        # Isotonic piecewise linear interpolation
        points = self.curve.points
        if not points:
            return round(p_clamped, 3)

        if p_clamped <= points[0][0]:
            return points[0][1]
        if p_clamped >= points[-1][0]:
            return points[-1][1]

        for i in range(len(points) - 1):
            x0, y0 = points[i]
            x1, y1 = points[i + 1]
            if x0 <= p_clamped <= x1:
                t = (p_clamped - x0) / (x1 - x0) if x1 > x0 else 0.0
                return round(y0 + t * (y1 - y0), 3)

        return round(p_clamped, 3)

    def save(self, filepath: str | Path) -> None:
        """Save fitted calibration map to JSON file."""
        Path(filepath).parent.mkdir(parents=True, exist_ok=True)
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(self.curve.model_dump(), f, indent=2)

    @classmethod
    def load(cls, filepath: str | Path) -> "Calibrator":
        """Load calibration map from JSON file."""
        with open(filepath, encoding="utf-8") as f:
            data = json.load(f)
        return cls(CalibrationCurve(**data))
