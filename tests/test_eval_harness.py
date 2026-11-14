"""Unit tests for the evaluation harness metrics.

Owner: Kusuma (Control, screen and measurement).
Docs: docs/11-evaluation.md section 2.1 & docs/team/kusuma.md Phase 1 task 3.
"""

from eval.harness import compute_ranking_metrics


def test_ranking_metrics_calculation():
    cases = [
        {
            "case_id": "c-01",
            "ground_truth": "Dengue",
            "ranked_hypotheses": ["Dengue", "Scrub typhus", "Leptospirosis"],
            "must_not_miss_ground_truth": True,
            "must_not_miss_retained": True,
        },
        {
            "case_id": "c-02",
            "ground_truth": "Leptospirosis",
            "ranked_hypotheses": ["Dengue", "Enteric fever", "Leptospirosis"],
            "must_not_miss_ground_truth": False,
        },
        {
            "case_id": "c-03",
            "ground_truth": "Malaria",
            "ranked_hypotheses": ["Dengue", "Scrub typhus", "Enteric fever", "Malaria"],
            "must_not_miss_ground_truth": True,
            "must_not_miss_retained": True,
        },
    ]

    res = compute_ranking_metrics(cases)
    assert res.total_cases == 3
    # Case 1: rank 1
    # Case 2: rank 3
    # Case 3: rank 4
    # Top 1: 1/3 (0.3333)
    # Top 3: 2/3 (0.6667)
    # Top 5: 3/3 (1.0)
    # MRR: (1/1 + 1/3 + 1/4) / 3 = (1 + 0.3333 + 0.25) / 3 = 1.5833 / 3 = 0.5278
    assert res.top_1_accuracy == 0.3333
    assert res.top_3_accuracy == 0.6667
    assert res.top_5_accuracy == 1.0
    assert abs(res.mean_reciprocal_rank - 0.5278) < 1e-3
    assert res.must_not_miss_recall == 1.0
