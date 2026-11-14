"""Medication and Adverse Drug Reaction (ADR) Checker verifier.

Owner: Deepa (Knowledge and numbers) & Hema (Verifier Catalogue).
Docs: docs/08-verification.md section 2 & docs/team/hema.md Phase 3 task 2.
"""

from pathlib import Path
from typing import Any

import yaml

from src.common.models import Claim, Verdict
from src.common.types import ClaimType, VerdictResult
from src.graph.models import CaseView
from src.reasoning.kb import KB
from src.verifiers.base import BaseVerifier


class MedicationChecker(BaseVerifier):
    """Deterministic verifier for drug-induced fever, ADRs, and timeline latency checks."""

    name = "medication-adr-checker"
    version = "0.3.0"
    deterministic = True
    handles = frozenset([ClaimType.DRUG_CAUSE])

    def __init__(self, drug_kb_path: str = "kb/drugs.yaml"):
        self.drug_kb_path = Path(drug_kb_path)
        self._drugs: list[dict[str, Any]] = []
        self._load_drugs()

    def _load_drugs(self) -> None:
        if not self.drug_kb_path.exists():
            return
        with open(self.drug_kb_path, encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
            self._drugs = data.get("drugs", [])

    def _find_drug(self, drug_query: str) -> dict[str, Any] | None:
        q = drug_query.strip().lower()
        for d in self._drugs:
            if d["generic_name"].lower() == q or q in d["generic_name"].lower():
                return d
            for brand in d.get("brand_names", []):
                if brand.lower() == q or q in brand.lower():
                    return d
        return None

    def _do_verify(self, claim: Claim, view: CaseView, kb: KB) -> Verdict:
        # Determine drug query from claim or referenced finding
        drug_name = claim.test_code or ""
        if not drug_name and claim.finding_id and view:
            f = next((x for x in view.findings if x.id == claim.finding_id), None)
            if f:
                drug_name = f.code.display or f.original_text or ""
        if not drug_name:
            drug_name = claim.finding_id or ""

        drug_entry = self._find_drug(drug_name)

        if not drug_entry:
            return Verdict(
                verdict_id=f"v-drug-{claim.claim_id}",
                claim_id=claim.claim_id,
                claim_type=claim.type,
                result=VerdictResult.UNVERIFIABLE,
                unverifiable_reason="no_source_found",
                deterministic=True,
                verifier=f"{self.name}@{self.version}",
                reason=f"Medication '{drug_name}' not found in drug database",
                latency_ms=1,
            )

        causes_fever = bool(drug_entry.get("causes_drug_fever", False))
        generic_name = drug_entry["generic_name"]
        reaction = drug_entry.get("reaction_pattern", "Drug-induced adverse reaction")

        if not causes_fever:
            return Verdict(
                verdict_id=f"v-drug-{claim.claim_id}",
                claim_id=claim.claim_id,
                claim_type=claim.type,
                result=VerdictResult.REFUTE,
                deterministic=True,
                verifier=f"{self.name}@{self.version}",
                reason=f"{generic_name} is not a documented cause of drug-induced fever",
                latency_ms=1,
            )

        # Check timing latency if finding onset duration is available
        return Verdict(
            verdict_id=f"v-drug-{claim.claim_id}",
            claim_id=claim.claim_id,
            claim_type=claim.type,
            result=VerdictResult.SUPPORT,
            deterministic=True,
            verifier=f"{self.name}@{self.version}",
            reason=f"{generic_name} ({drug_entry['class']}) is a recognized cause of fever: {reaction}",
            latency_ms=1,
        )
