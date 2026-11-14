"""Knowledge Base (KB) loader and query methods.

Owner: Deepa (Knowledge and numbers).
Docs: docs/INTERFACES.md section 6 & docs/05-knowledge-base.md.
"""

import csv
import json
from pathlib import Path

import jsonschema
import yaml
from pydantic import BaseModel

from src.common.errors import SchemaValidationError
from src.common.models import LREntry, PatientContext


class MNMEntry(BaseModel):
    name: str
    disease_code: str
    alert_threshold: float
    red_flag_findings: list[str]
    rule_out_tests: list[str]


class TestEntry(BaseModel):
    test_code: str
    test_name: str
    target_disease: str
    sensitivity: float
    specificity: float
    cost_inr: float
    invasiveness: str
    turnaround_hours: float
    available_here: bool
    source: str


class PriorEntry(BaseModel):
    complaint: str
    disease_snomed: str
    disease_name: str
    age_band: str
    season: str
    region: str
    prior: float
    source: str
    version: str


class LabRange(BaseModel):
    loinc: str
    name: str
    low: float
    high: float
    unit: str
    critical_low: float | None = None
    critical_high: float | None = None


class FindingGroup(BaseModel):
    id: str
    disease_name: str
    disease_code: str
    description: str
    members: list[dict[str, str]]
    combined_lr_positive: float
    combined_lr_negative: float
    source: str
    quality: str
    version: str


class KB:
    """Read-only clinical knowledge base at runtime."""

    def __init__(
        self,
        version: str,
        priors: list[PriorEntry],
        lrs: list[LREntry],
        finding_groups: dict[str, FindingGroup],
        mnm_lists: dict[str, list[MNMEntry]],
        tests_list: list[TestEntry],
        lab_ranges: dict[str, LabRange] | None = None,
    ):
        self.version = version
        self._priors = priors
        self._lrs = lrs
        self._finding_groups = finding_groups
        self._mnm_lists = mnm_lists
        self._tests = tests_list
        self._lab_ranges = lab_ranges or self._default_lab_ranges()

    @classmethod
    def load(cls, path: str = "kb/") -> "KB":
        """Load and validate all knowledge base tables."""
        kb_path = Path(path)
        schemas_dir = kb_path.parent / "schemas"
        lr_schema_file = schemas_dir / "likelihood-ratio.schema.json"

        lr_schema = None
        if lr_schema_file.exists():
            with open(lr_schema_file) as f:
                lr_schema = json.load(f)

        # 1. Load Priors
        priors_file = kb_path / "priors.csv"
        priors: list[PriorEntry] = []
        if priors_file.exists():
            with open(priors_file, encoding="utf-8") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    priors.append(
                        PriorEntry(
                            complaint=row["complaint"],
                            disease_snomed=row["disease_snomed"],
                            disease_name=row["disease_name"],
                            age_band=row["age_band"],
                            season=row["season"],
                            region=row["region"],
                            prior=float(row["prior"]),
                            source=row["source"],
                            version=row["version"],
                        )
                    )

        # 2. Load Likelihood Ratios with schema validation
        lrs_file = kb_path / "likelihood_ratios.yaml"
        lrs: list[LREntry] = []
        if lrs_file.exists():
            with open(lrs_file, encoding="utf-8") as f:
                raw_lrs = yaml.safe_load(f) or []
            for item in raw_lrs:
                if lr_schema:
                    try:
                        jsonschema.validate(instance=item, schema=lr_schema)
                    except jsonschema.ValidationError as err:
                        raise SchemaValidationError(
                            f"LR entry {item.get('id')} failed schema: {err.message}"
                        ) from err
                lrs.append(LREntry.model_validate(item))

        # 3. Load Finding Groups
        groups_file = kb_path / "finding_groups.yaml"
        finding_groups: dict[str, FindingGroup] = {}
        if groups_file.exists():
            with open(groups_file, encoding="utf-8") as f:
                raw_groups = yaml.safe_load(f) or {}
            for gid, gdata in raw_groups.items():
                finding_groups[gid] = FindingGroup(
                    id=gid,
                    disease_name=gdata["disease_name"],
                    disease_code=gdata["disease_code"],
                    description=gdata.get("description", ""),
                    members=gdata.get("members", []),
                    combined_lr_positive=float(gdata["combined_lr_positive"]),
                    combined_lr_negative=float(gdata["combined_lr_negative"]),
                    source=gdata.get("source", ""),
                    quality=gdata.get("quality", "moderate"),
                    version=gdata.get("version", "kb-0.1"),
                )

        # 4. Load Must-Not-Miss lists
        mnm_dir = kb_path / "must_not_miss"
        mnm_lists: dict[str, list[MNMEntry]] = {}
        if mnm_dir.exists():
            for mnm_file in mnm_dir.glob("*.yaml"):
                with open(mnm_file, encoding="utf-8") as f:
                    data = yaml.safe_load(f) or {}
                complaint = data.get("complaint", mnm_file.stem)
                conditions = [MNMEntry.model_validate(c) for c in data.get("conditions", [])]
                mnm_lists[complaint] = conditions

        # 5. Load Diagnostic Tests
        tests_file = kb_path / "tests.csv"
        tests_list: list[TestEntry] = []
        if tests_file.exists():
            with open(tests_file, encoding="utf-8") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    tests_list.append(
                        TestEntry(
                            test_code=row["test_code"],
                            test_name=row["test_name"],
                            target_disease=row["target_disease"],
                            sensitivity=float(row["sensitivity"]),
                            specificity=float(row["specificity"]),
                            cost_inr=float(row["cost_inr"]),
                            invasiveness=row["invasiveness"],
                            turnaround_hours=float(row["turnaround_hours"]),
                            available_here=(
                                row["available_here"].strip().lower() in ("yes", "true", "1")
                            ),
                            source=row["source"],
                        )
                    )

        version = priors[0].version if priors else "kb-0.1"
        return cls(
            version=version,
            priors=priors,
            lrs=lrs,
            finding_groups=finding_groups,
            mnm_lists=mnm_lists,
            tests_list=tests_list,
        )

    def prior(
        self,
        disease: str,
        complaint: str = "acute_fever",
        age_band: str = "18-60",
        season: str = "monsoon",
        region: str = "south_india",
    ) -> float | None:
        """Query disease prior probability matching patient context."""
        for p in self._priors:
            if (
                (p.disease_name.lower() == disease.lower() or p.disease_snomed == disease)
                and p.complaint == complaint
                and p.age_band == age_band
                and p.season == season
                and p.region == region
            ):
                return p.prior
        # Coarse fallback: match by disease and complaint alone
        for p in self._priors:
            if (
                p.disease_name.lower() == disease.lower() or p.disease_snomed == disease
            ) and p.complaint == complaint:
                return p.prior
        return None

    def likelihood_ratios(self) -> list[LREntry]:
        """Return all reviewed likelihood ratios in KB."""
        return self._lrs

    def lr(self, disease: str, finding_or_group: str, present: bool = True) -> LREntry | None:
        """Find likelihood ratio entry for disease and finding/group."""
        for entry in self._lrs:
            disease_match = (
                entry.disease.display.lower() == disease.lower() or entry.disease.code == disease
            )
            if not disease_match:
                continue

            finding_match = (
                entry.finding.display.lower() == finding_or_group.lower()
                or entry.finding.code == finding_or_group
                or (entry.finding_group and entry.finding_group.lower() == finding_or_group.lower())
            )
            if finding_match:
                return entry
        return None

    def group_of(self, disease: str, finding_code_or_name: str) -> str | None:
        """Check if finding belongs to a correlated finding group for this disease."""
        for gid, grp in self._finding_groups.items():
            if grp.disease_name.lower() == disease.lower() or grp.disease_code == disease:
                for member in grp.members:
                    if (
                        member.get("code") == finding_code_or_name
                        or member.get("display", "").lower() == finding_code_or_name.lower()
                    ):
                        return gid
        return None

    def finding_group(self, group_id: str) -> FindingGroup | None:
        """Get finding group definition by id."""
        return self._finding_groups.get(group_id)

    def must_not_miss(self, complaint: str = "acute_fever") -> list[MNMEntry]:
        """Get list of dangerous diagnoses that must never be missed."""
        return self._mnm_lists.get(complaint, [])

    def candidates_by_prior(
        self, complaint: str, context: PatientContext, k: int = 10
    ) -> list[str]:
        """Return top candidate diagnoses ordered by prior probability."""
        matched = [
            p
            for p in self._priors
            if p.complaint == complaint
            and p.season == context.season
            and p.region == context.region
        ]
        if not matched:
            matched = [p for p in self._priors if p.complaint == complaint]
        matched.sort(key=lambda x: x.prior, reverse=True)
        return [p.disease_name for p in matched[:k]]

    def tests(self, disease: str | None = None) -> list[TestEntry]:
        """List tests, optionally filtered by target disease."""
        if disease is None:
            return self._tests
        return [t for t in self._tests if t.target_disease.lower() == disease.lower()]

    def lab_range(self, loinc: str, age: int = 30, sex: str = "male") -> LabRange | None:
        """Lookup reference and critical ranges for lab test."""
        return self._lab_ranges.get(loinc)

    @staticmethod
    def _default_lab_ranges() -> dict[str, LabRange]:
        return {
            "777-3": LabRange(
                loinc="777-3",
                name="Platelets",
                low=150.0,
                high=410.0,
                unit="10*3/uL",
                critical_low=20.0,
                critical_high=1000.0,
            ),
            "6690-2": LabRange(
                loinc="6690-2",
                name="Leukocytes (WBC)",
                low=4.0,
                high=11.0,
                unit="10*3/uL",
                critical_low=1.0,
                critical_high=30.0,
            ),
            "20570-8": LabRange(
                loinc="20570-8",
                name="Hematocrit",
                low=38.0,
                high=50.0,
                unit="%",
                critical_low=20.0,
                critical_high=60.0,
            ),
        }
