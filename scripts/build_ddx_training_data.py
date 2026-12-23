"""Generate clean, reproducible SFT training & validation JSONL datasets from DDX-Prototype.

Creates HuggingFace / OpenAI / Together / LoRA-ready chat-format JSONL files:
  - data/ddx_training/train.jsonl
  - data/ddx_training/val.jsonl
  - data/ddx_training/manifest.json

Tasks included (derived strictly from bundled data/ddx_prototype/):
  1. condition_profile   : Condition name -> clinical profile (ICD-10, severity, symptoms, antecedents)
  2. differential_reason : Symptom subset -> ranked differential + next discriminating questions
  3. patient_explanation : Medical condition/findings -> plain everyday zero-jargon explanation
  4. urgency_triage      : Symptom combination -> urgent Severity 1-2 must-not-miss check

Notice: DDXPlus metadata is synthetic research data. No real patient PII is included.
"""

from __future__ import annotations

import hashlib
import json
import random
from pathlib import Path
from typing import Any

from src.ddx_db import DDXPrototypeDB, _plain_text, _short_evidence_label, plain_condition_info

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "data" / "ddx_training"

CLINICIAN_SYSTEM = (
    "You are MedAgents, an auditable clinical decision-support assistant grounded in the "
    "DDX-Prototype (DDXPlus) 49-condition, 223-evidence database. Use proper medical terminology, "
    "cite exact DDXPlus codes and ICD-10 IDs when relevant, always flag Severity 1-2 must-not-miss "
    "conditions, and remind clinicians that database scores are uncalibrated research estimates."
)

PATIENT_SYSTEM = (
    "You are a warm, clear health communication assistant. Explain medical conditions and "
    "symptoms in simple everyday English with ZERO medical jargon. Never diagnose definitively; "
    "always encourage talking with a doctor and highlight when to seek urgent help."
)


def _msg(system: str, user: str, assistant: str, task: str, condition: str) -> dict[str, Any]:
    return {
        "task": task,
        "condition": condition,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
            {"role": "assistant", "content": assistant},
        ],
    }


def build_dataset(seed: int = 42, val_ratio: float = 0.18) -> tuple[list[dict], list[dict], dict]:
    rng = random.Random(seed)
    db = DDXPrototypeDB()

    examples: list[dict[str, Any]] = []
    val_examples: list[dict[str, Any]] = []
    task_counts: dict[str, int] = {}

    def add(item: dict[str, Any], force_val: bool = False) -> None:
        task_counts[item["task"]] = task_counts.get(item["task"], 0) + 1
        if force_val or rng.random() < val_ratio:
            val_examples.append(item)
        else:
            examples.append(item)

    # Precompute condition -> list of unique / distinguishing evidences
    for cname, cdata in sorted(db.conditions.items()):
        icd = cdata.get("icd10-id", "")
        sev = int(cdata.get("severity", 5))
        syms = sorted((cdata.get("symptoms") or {}).keys())
        ants = sorted((cdata.get("antecedents") or {}).keys())
        plain = plain_condition_info(cname)
        urgent_tag = "URGENT / Must-Not-Miss (Severity 1-2)" if sev <= 2 else f"Severity {sev}"

        # Task 1: Condition clinical profile (always in train so model sees all 49 conditions)
        sym_lines = [
            f"- {_short_evidence_label(db.evidences[c]['question_en'])} ({c})"
            for c in syms[:12]
            if c in db.evidences
        ]
        ant_lines = [
            f"- {_short_evidence_label(db.evidences[c]['question_en'])} ({c})"
            for c in ants[:8]
            if c in db.evidences
        ]
        profile_ans = (
            f"**{cname}** (ICD-10: {icd} | {urgent_tag})\n"
            f"Key Symptoms ({len(syms)} linked):\n"
            + ("\n".join(sym_lines) if sym_lines else "- None listed")
            + f"\nKey Antecedents / Risk Factors ({len(ants)} linked):\n"
            + ("\n".join(ant_lines) if ant_lines else "- None listed")
            + "\nNote: DDXPlus synthetic profile; verify clinically with objective workup."
        )
        add(
            _msg(
                CLINICIAN_SYSTEM,
                f"Provide the structured clinical profile, ICD-10 code, urgency level, and key findings for {cname}.",
                profile_ans,
                "condition_profile",
                cname,
            ),
            force_val=False,
        )

        # Task 2: Patient plain-language explanation (train for every condition)
        plain_clues = [
            _plain_text(_short_evidence_label(db.evidences[c]["question_en"]))
            for c in syms[:5]
            if c in db.evidences
        ]
        pat_ans = f"**{plain['name']}**\n" f"What it means: {plain['what_it_means']}\n" + (
            f"Common signs doctors look for: {', '.join(plain_clues)}.\n" if plain_clues else ""
        ) + f"What helps: {plain['care_note']}\n" + (
            "Important: Because this can be serious, seek a prompt in-person check right away."
            if sev <= 2
            else "Always discuss your exact symptoms with a doctor for a proper check."
        )
        add(
            _msg(
                PATIENT_SYSTEM,
                f"Explain {cname} in simple, everyday words with no medical jargon.",
                pat_ans,
                "patient_explanation",
                cname,
            ),
            force_val=False,
        )

        # Task 3: Differential reasoning from varied symptom subsets (8 per condition -> 392)
        all_codes = syms + ants
        # Sort by IDF so subsets include distinguishing evidences
        distinctive = sorted(all_codes, key=lambda ec: db._idf(ec), reverse=True)
        for draw_idx in range(8):
            k = min(len(all_codes), rng.randint(3, 6))
            if draw_idx < 3 and len(distinctive) >= k:
                # High-signal subset
                chosen = rng.sample(distinctive[: min(len(distinctive), k + 4)], k)
            else:
                chosen = rng.sample(all_codes, k)
            chosen_labels = [
                f"{_short_evidence_label(db.evidences[c]['question_en'])} ({c})"
                for c in chosen
                if c in db.evidences
            ]
            # Ask database for ranked competing conditions + discriminating next questions
            unasked = [
                c
                for c in distinctive
                if c not in chosen and db.evidences.get(c, {}).get("data_type") == "B"
            ][:3]
            q_lines = [f"- {db.evidences[c]['question_en']} ({c})" for c in unasked]
            competing = sorted(
                (
                    (len(set(chosen) & db._cond_all_evs[other]), other)
                    for other in db.conditions
                    if other != cname
                ),
                reverse=True,
            )[:3]
            comp_txt = ", ".join(
                f"{o} ({db.conditions[o].get('icd10-id', '')})" for _cnt, o in competing
            )
            diff_ans = (
                f"Leading database-matched candidate: **{cname}** (ICD-10: {icd}, {urgent_tag}).\n"
                f"Also consider: {comp_txt}.\n"
                f"Next high-yield DDXPlus questions to discriminate:\n"
                + ("\n".join(q_lines) if q_lines else "- Perform targeted physical exam and labs.")
                + "\nSafety: Database overlap only (not calibrated clinical probabilities)."
            )
            add(
                _msg(
                    CLINICIAN_SYSTEM,
                    "A patient presents with the following confirmed DDXPlus findings:\n"
                    + "\n".join(f"- {lbl}" for lbl in chosen_labels)
                    + "\nProvide the top differential, urgent flags, and best next questions.",
                    diff_ans,
                    "differential_reason",
                    cname,
                ),
                # Hold out draw_idx == 7 across ALL 49 conditions for clean stratified validation
                force_val=(draw_idx == 7),
            )

        # Task 4: Must-not-miss urgency triage (for all Severity 1-2 + sample Sev 3-5)
        if sev <= 2 or rng.random() < 0.4:
            k_urg = min(len(syms), 3) if syms else 0
            if k_urg > 0:
                u_codes = rng.sample(
                    sorted(syms, key=lambda ec: db._idf(ec), reverse=True)[: min(len(syms), 6)],
                    k_urg,
                )
                u_labels = [
                    _short_evidence_label(db.evidences[c]["question_en"])
                    for c in u_codes
                    if c in db.evidences
                ]
                if sev <= 2:
                    triage_ans = (
                        f"YES — URGENT / Must-Not-Miss flag: **{cname}** (ICD-10: {icd}, Severity {sev}). "
                        f"Do not dismiss without targeted bedside assessment and appropriate rule-out testing."
                    )
                else:
                    triage_ans = (
                        f"Lower baseline urgency for **{cname}** (ICD-10: {icd}, Severity {sev}), "
                        f"however always check vital signs and exclude overlapping Severity 1-2 conditions first."
                    )
                add(
                    _msg(
                        CLINICIAN_SYSTEM,
                        f"Does a presentation matching {', '.join(u_labels)} require urgent must-not-miss screening for {cname}?",
                        triage_ans,
                        "urgency_triage",
                        cname,
                    ),
                    force_val=False,
                )

    rng.shuffle(examples)
    rng.shuffle(val_examples)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    train_path = OUT_DIR / "train.jsonl"
    val_path = OUT_DIR / "val.jsonl"

    train_bytes = "\n".join(json.dumps(x, ensure_ascii=False) for x in examples) + "\n"
    val_bytes = "\n".join(json.dumps(x, ensure_ascii=False) for x in val_examples) + "\n"
    train_path.write_text(train_bytes, encoding="utf-8")
    val_path.write_text(val_bytes, encoding="utf-8")

    manifest = {
        "source_database": "https://github.com/kusuma-gowda446/DDX-Prototype",
        "conditions_covered": len(db.conditions),
        "evidences_covered": len(db.evidences),
        "seed": seed,
        "train_examples": len(examples),
        "val_examples": len(val_examples),
        "total_examples": len(examples) + len(val_examples),
        "task_counts": task_counts,
        "train_sha256": hashlib.sha256(train_bytes.encode("utf-8")).hexdigest(),
        "val_sha256": hashlib.sha256(val_bytes.encode("utf-8")).hexdigest(),
        "format": "OpenAI / HuggingFace TRL chat messages JSONL",
        "safety_note": (
            "Synthetic DDXPlus training data for research and education only. "
            "Not approved for autonomous clinical diagnosis."
        ),
    }
    (OUT_DIR / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return examples, val_examples, manifest


def main() -> None:
    _train, _val, manifest = build_dataset()
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
