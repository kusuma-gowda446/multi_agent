"""Unit tests for probability calibration (Isotonic & Platt scaling).

Owner: Deepa (Knowledge and numbers).
"""

from src.reasoning.calibration import (
    Calibrator,
    compute_brier_score,
    compute_ece,
    fit_isotonic_regression,
)


def test_brier_and_ece_metrics():
    y_true = [1, 0, 1, 1, 0]
    y_prob = [0.9, 0.1, 0.8, 0.7, 0.2]

    brier = compute_brier_score(y_true, y_prob)
    assert brier < 0.10  # Well-separated predictions have low Brier score

    ece = compute_ece(y_true, y_prob, n_bins=3)
    assert 0.0 <= ece <= 1.0


def test_isotonic_regression_pava_monotonic():
    y_true = [0, 0, 1, 1, 1]
    y_prob = [0.1, 0.4, 0.35, 0.8, 0.9]  # 0.4 vs 0.35 is non-monotonic

    points = fit_isotonic_regression(y_true, y_prob)
    # Check monotonicity of y values
    for i in range(len(points) - 1):
        assert points[i][1] <= points[i + 1][1]


def test_calibrator_fit_and_predict(tmp_path):
    y_true = [0, 0, 0, 1, 1, 1]
    y_prob = [0.05, 0.15, 0.25, 0.65, 0.85, 0.95]

    calibrator = Calibrator.fit(y_true, y_prob, method="isotonic")
    p_cal = calibrator.predict(0.70)
    assert 0.0 <= p_cal <= 1.0

    # Save and reload
    map_path = tmp_path / "calibration_map.json"
    calibrator.save(map_path)
    loaded = Calibrator.load(map_path)
    assert loaded.predict(0.70) == p_cal
