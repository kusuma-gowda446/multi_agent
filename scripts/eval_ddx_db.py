"""Benchmark evaluator for the DDX-Prototype 49-condition differential engine.

Evaluates Top-1, Top-3, Top-5 accuracy, MRR, and Severity 1-2 urgent-condition recall on:
  1. All 147 synthetic held-out symptom-subset cases (3 random draws per condition × 49).
  2. All 15 bundled `sample_data` adult patient records (evaluated against held-out
     `reference_diagnoses.csv`, which is NEVER passed into the analyzer).

Saves results to `eval/reports/ddx_prototype_eval.json`.
"""

from __future__ import annotations

import json
import random
from pathlib import Path

from src.ddx_db import DDXAnalyzeRequest, DDXPrototypeDB

ROOT = Path(__file__).resolve().parents[1]
REPORT_PATH = ROOT / "eval" / "reports" / "ddx_prototype_eval.json"

# Loose label mapping from sample_data `reference_condition_label` -> DDXPlus condition name(s)
SAMPLE_TO_DDX: dict[str, set[str]] = {
    "community_acquired_pneumonia": {"Pneumonia"},
    "acute_bronchitis": {"Bronchitis", "Bronchiolitis"},
    "viral_upper_respiratory_infection": {"URTI", "Viral pharyngitis", "Acute laryngitis"},
    "influenza_like_illness": {"Influenza", "URTI"},
    "asthma_exacerbation": {"Bronchospasm / acute asthma exacerbation"},
    "allergic_rhinitis": {"Allergic sinusitis"},
    "gerd": {"GERD"},
    "iron_deficiency_pattern": {"Anemia"},
    "tension_type_headache": {"Cluster headache"},
}


def run_eval(seed: int = 123, draws_per_cond: int = 3) -> dict:
    db = DDXPrototypeDB()
    rng = random.Random(seed)

    # 1. Held-out 49-condition × draws_per_cond benchmark (random symptom subsets)
    syn_top1 = syn_top3 = syn_top5 = syn_total = 0
    syn_rr = 0.0
    mnm_hits = mnm_total = 0

    for cname, cdata in sorted(db.conditions.items()):
        all_codes = sorted(db._cond_all_evs[cname])
        is_urg = int(cdata.get("severity", 5)) <= 2
        for _ in range(draws_per_cond):
            k = min(len(all_codes), rng.randint(4, 7))
            chosen = rng.sample(all_codes, k)
            req = DDXAnalyzeRequest(
                evidence_answers={c: "present" for c in chosen},
                top_k=10,
            )
            out = db.analyze(req)
            names = [h["name"] for h in out["clinician_view"]["differential"]]
            syn_total += 1
            if cname in names:
                rank = names.index(cname) + 1
                syn_rr += 1.0 / rank
                if rank == 1:
                    syn_top1 += 1
                if rank <= 3:
                    syn_top3 += 1
                if rank <= 5:
                    syn_top5 += 1
            if is_urg:
                mnm_total += 1
                mnm_names = {m["name"] for m in out["clinician_view"]["must_not_miss"]}
                if cname in mnm_names:
                    mnm_hits += 1

    # 2. Evaluate the 15 sample_data adult records (only for labels that exist in DDXPlus 49)
    samp_top1 = samp_top3 = samp_top5 = samp_total = 0
    samp_details = []
    for pid, ref in sorted(db.reference_dx.items()):
        label = ref.get("reference_condition_label", "")
        targets = SAMPLE_TO_DDX.get(label)
        res = db.analyze(DDXAnalyzeRequest(patient_id=pid, top_k=10))
        preds = [h["name"] for h in res["clinician_view"]["differential"][:5]]
        hit_rank = None
        if targets:
            samp_total += 1
            for i, nm in enumerate(preds, start=1):
                if nm in targets:
                    hit_rank = i
                    break
            if hit_rank == 1:
                samp_top1 += 1
            if hit_rank is not None and hit_rank <= 3:
                samp_top3 += 1
            if hit_rank is not None and hit_rank <= 5:
                samp_top5 += 1
        samp_details.append(
            {
                "patient_id": pid,
                "reference_label": label,
                "in_ddxplus_49": bool(targets),
                "hit_rank": hit_rank,
                "top_3_predictions": preds[:3],
            }
        )

    report = {
        "database": "DDX-Prototype (DDXPlus 49 conditions × 223 evidences)",
        "synthetic_heldout_49cond": {
            "cases": syn_total,
            "top1_accuracy": round(syn_top1 / max(1, syn_total), 4),
            "top3_accuracy": round(syn_top3 / max(1, syn_total), 4),
            "top5_accuracy": round(syn_top5 / max(1, syn_total), 4),
            "mrr": round(syn_rr / max(1, syn_total), 4),
            "severity_1_2_mnm_recall": round(mnm_hits / max(1, mnm_total), 4),
        },
        "sample_data_mappable": {
            "mappable_cases": samp_total,
            "top1_accuracy": round(samp_top1 / max(1, samp_total), 4),
            "top3_accuracy": round(samp_top3 / max(1, samp_total), 4),
            "top5_accuracy": round(samp_top5 / max(1, samp_total), 4),
            "details": samp_details,
        },
        "note": (
            "Synthetic benchmark over bundled DDX-Prototype data only. "
            "Does not constitute clinical validation."
        ),
    }
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    print(json.dumps(run_eval(), indent=2))
