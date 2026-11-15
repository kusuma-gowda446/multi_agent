"""Deterministic state machine orchestrator for MedAgents.

Owner: Kusuma (Control, screen and measurement).
Docs: docs/09-orchestrator.md & docs/INTERFACES.md section 9.
"""

from collections.abc import Callable
from typing import Any

from pydantic import BaseModel, Field

from src.common.clock import Clock, IdFactory
from src.common.llm import LLMClient
from src.common.models import Claim, Hypothesis, hypothesis_id
from src.common.types import ClaimType, State, TrustTier, VerdictResult
from src.graph.client import GraphClient
from src.orchestrator.dispatch import VerdictCache, dispatch
from src.planner.tests import TestRecommendation
from src.reasoning.kb import KB
from src.reasoning.proposer import propose_candidates
from src.reasoning.question_generator import (
    QuestionRecommendation,
    generate_history_questions,
)
from src.reasoning.recommender import recommend_tests_with_information_gain
from src.reasoning.score import band, calibrate, score
from src.reasoning.unexplained import devils_advocate_round, unexplained_findings
from src.verifiers.base import Verifier


class Budget(BaseModel):
    """Encounter resource budget tracking."""

    time_seconds_left: float = 60.0
    tokens_left: int = 100000


class Run(BaseModel):
    """Orchestrator run state record."""

    run_id: str
    encounter_id: str
    state: State = State.INTAKE
    round: int = 1
    paused_reason: str | None = None
    budget: Budget = Field(default_factory=Budget)
    versions: dict[str, str] = Field(default_factory=dict)
    partial: bool = False
    escalation_banner: str | None = None
    recommendations: list[TestRecommendation] = Field(default_factory=list)
    question_recommendations: list[QuestionRecommendation] = Field(default_factory=list)
    top_history: list[list[str]] = Field(default_factory=list)
    escalations: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    proposer_status: str | None = None


class Deps:
    """Injected dependencies for the orchestrator."""

    def __init__(
        self,
        graph_factory: Callable[[str], GraphClient],
        kb: KB,
        verifiers: list[Verifier],
        clock: Clock,
        id_factory: IdFactory,
        llm: LLMClient | None = None,
        verdict_cache: VerdictCache | None = None,
        max_rounds: int = 2,
        calibration_map: dict[str, Any] | None = None,
    ):
        self.graph_factory = graph_factory
        self.kb = kb
        self.verifiers = verifiers
        self.clock = clock
        self.id_factory = id_factory
        self.llm = llm
        self.verdict_cache = verdict_cache or VerdictCache()
        self.max_rounds = max_rounds
        # None = uncalibrated: p_calibrated equals p_raw and the screen says so (07 B5)
        self.calibration_map = calibration_map


def _warn(run: "Run", message: str) -> None:
    if message not in run.warnings:
        run.warnings.append(message)


def step(run: Run, deps: Deps) -> Run:
    """Execute exactly one state machine step and transition to the next state."""
    # Budget enforcement (09 section 5)
    if run.budget.time_seconds_left <= 0 or run.budget.tokens_left <= 0:
        run.partial = True
        run.state = State.PLAN
        return run

    # 1. INTAKE
    if run.state == State.INTAKE:
        run.state = State.EXTRACT
        return run

    # 2. EXTRACT
    elif run.state == State.EXTRACT:
        # Check if there are unconfirmed findings in the case graph
        client = deps.graph_factory("orchestrator")
        view = client.view()
        has_pending = any(
            f.trust_tier == TrustTier.T6 and f.confirmation.status != "rejected"
            for f in view.findings
        )
        if has_pending and run.paused_reason != "checkpoint_1_cleared":
            run.state = State.CONFIRM
        else:
            run.state = State.UPDATE_GRAPH
        return run

    # 3. CONFIRM (Checkpoint 1 Pause)
    elif run.state == State.CONFIRM:
        if run.paused_reason == "checkpoint_1_cleared":
            run.paused_reason = None
            run.state = State.UPDATE_GRAPH
        else:
            run.paused_reason = "checkpoint_1"
        return run

    # 4. UPDATE_GRAPH
    elif run.state == State.UPDATE_GRAPH:
        run.state = State.GENERATE
        return run

    # 5. GENERATE
    elif run.state == State.GENERATE:
        client = deps.graph_factory("orchestrator")
        view = client.view()
        complaint = view.context.presenting_complaint
        mnm_entries = deps.kb.must_not_miss(complaint)
        mnm_names = {m.name.lower() for m in mnm_entries}

        # KB lookup (07 A1): top priors, plus any disease a confirmed present finding
        # links to with LR+ >= 2
        kb_candidates = deps.kb.candidates_by_prior(complaint, view.context, k=10)
        for f in view.confirmed_findings():
            for ev in deps.kb.evidence_for(f):
                if not ev.present:
                    continue
                for entry in deps.kb.likelihood_ratios():
                    if entry.is_group_combined:
                        continue
                    same = (
                        entry.finding.code == ev.code
                        or entry.finding.display.lower() == ev.display.lower()
                    )
                    if same and (entry.lr_positive or 1.0) >= 2.0:
                        if entry.disease.display not in kb_candidates:
                            kb_candidates.append(entry.disease.display)

        existing_names = {h.name.lower() for h in view.hypotheses}
        for cand in kb_candidates:
            if cand.lower() not in existing_names:
                is_mnm = cand.lower() in mnm_names
                client.add_hypothesis(
                    Hypothesis(
                        id=hypothesis_id(cand),
                        encounter_id=run.encounter_id,
                        name=cand,
                        origin=["KB", "MNM"] if is_mnm else ["KB"],
                        must_not_miss=is_mnm,
                        round=run.round,
                    )
                )
                existing_names.add(cand.lower())

        # Must-not-miss list (07 A2): always added
        for mnm in mnm_entries:
            if mnm.name.lower() not in existing_names:
                client.add_hypothesis(
                    Hypothesis(
                        id=hypothesis_id(mnm.name),
                        encounter_id=run.encounter_id,
                        name=mnm.name,
                        origin=["MNM"],
                        must_not_miss=True,
                        round=run.round,
                    )
                )
                existing_names.add(mnm.name.lower())

        # LLM proposer (07 A3), round 1 only; failure degrades to KB + MNM (09 section 1)
        if deps.llm is not None and run.round == 1:
            prop_res = propose_candidates(view, deps.llm, deps.id_factory, round_num=run.round)
            run.budget.tokens_left = max(0, run.budget.tokens_left - prop_res.tokens_used)
            run.budget.time_seconds_left = max(
                0.0, run.budget.time_seconds_left - (prop_res.latency_ms / 1000.0)
            )
            if prop_res.failed:
                _warn(
                    run,
                    f"LLM proposer unavailable ({prop_res.error_message}); KB and must-not-miss candidates only",
                )
            else:
                run.proposer_status = f"ok ({len(prop_res.candidates)} candidates)"
            known_ids = {f.id for f in view.findings}
            for cand in prop_res.candidates:
                if cand.name.lower() not in existing_names:
                    client.add_hypothesis(cand)
                    existing_names.add(cand.name.lower())
            for cl in prop_res.claims:
                if cl.finding_id in known_ids:  # the proposer may only cite given finding ids
                    client.add_claim(cl)

        # KB-generated link claims: only pairs the KB actually has an entry for
        fresh_view = client.view()
        existing_keys = {
            (c.type, c.finding_id, c.hypothesis_id)
            for c in fresh_view.claims
            if c.proposed_by.startswith("generator")
        }
        for hyp in fresh_view.hypotheses:
            for f in fresh_view.confirmed_findings():
                key = (ClaimType.FINDING_DISEASE_LINK, f.id, hyp.id)
                if key in existing_keys:
                    continue
                link = deps.kb.find_link(hyp.name, f)
                if link is None:
                    continue
                client.add_claim(
                    Claim(
                        claim_id=deps.id_factory.new_id("claim"),
                        encounter_id=run.encounter_id,
                        type=ClaimType.FINDING_DISEASE_LINK,
                        finding_id=f.id,
                        hypothesis_id=hyp.id,
                        proposed_relation="supports" if link.evidence.present else "refutes",
                        proposed_by="generator@kb-lookup",
                        round=run.round,
                    )
                )
                existing_keys.add(key)

        # Lab interpretation claims, once per lab finding
        for f in fresh_view.confirmed_findings():
            key = (ClaimType.LAB_INTERPRETATION, f.id, None)
            if f.kind == "lab" and f.value is not None and key not in existing_keys:
                client.add_claim(
                    Claim(
                        claim_id=deps.id_factory.new_id("claim"),
                        encounter_id=run.encounter_id,
                        type=ClaimType.LAB_INTERPRETATION,
                        finding_id=f.id,
                        proposed_by="generator@lab-check",
                        round=run.round,
                    )
                )
                existing_keys.add(key)

        # Must-not-miss status claims, every round: red flags may appear at any time
        for hyp in fresh_view.hypotheses:
            if hyp.must_not_miss and hyp.status == "active":
                client.add_claim(
                    Claim(
                        claim_id=deps.id_factory.new_id("claim-mnm"),
                        encounter_id=run.encounter_id,
                        type=ClaimType.MNM_STATUS,
                        hypothesis_id=hyp.id,
                        proposed_by="generator@mnm-list",
                        round=run.round,
                    )
                )

        run.state = State.VERIFY
        return run

    # 6. VERIFY
    elif run.state == State.VERIFY:
        client = deps.graph_factory("orchestrator")
        view = client.view()
        verified = {v.claim_id for v in view.verdicts}
        pending = [c for c in view.claims if c.claim_id not in verified]
        verdicts = dispatch(
            claims=pending,
            verifiers=deps.verifiers,
            view=view,
            kb=deps.kb,
            cache=deps.verdict_cache,
        )
        for vd in verdicts:
            client.add_verdict(vd)

        run.state = State.SCORE
        return run

    # 7. SCORE
    elif run.state == State.SCORE:
        client = deps.graph_factory("scorer")
        view = client.view()

        # One verdict per (finding, hypothesis); deterministic verdicts win (08 section 4)
        verdict_map: dict[tuple[str, str], Any] = {}
        for c in view.claims:
            if c.type != ClaimType.FINDING_DISEASE_LINK or not c.finding_id or not c.hypothesis_id:
                continue
            v = view.verdict_for(c.claim_id)
            if v is None:
                continue
            key = (c.finding_id, c.hypothesis_id)
            current = verdict_map.get(key)
            if current is None or (v.deterministic and not current.deterministic):
                verdict_map[key] = v

        for hyp in view.hypotheses:
            score_res = score(
                hypothesis=hyp,
                confirmed_findings=view.confirmed_findings(),
                verdicts=verdict_map,
                kb=deps.kb,
                context=view.context,
            )
            if score_res is None:
                continue
            p_cal = calibrate(score_res.p_raw, deps.calibration_map)
            client.update_scores(
                hypothesis_id=hyp.id,
                prior=score_res.prior,
                p_raw=score_res.p_raw,
                p_calibrated=p_cal,
                band=band(p_cal),
                lr_trail=score_res.lr_trail,
                because=[lr.verdict_id for lr in score_res.lr_trail],
            )
            if not score_res.prior_exact_match:
                _warn(run, f"Prior for {hyp.name} is not for this age band, season or region")
            for kb_id in score_res.flagged_kb_entries:
                _warn(
                    run,
                    f"KB entry {kb_id} disagrees with its verdict direction: flagged for review",
                )

        # Escalation rules (09 section 3)
        fresh_view = client.view()
        reasons: list[str] = []
        for f in fresh_view.confirmed_findings():
            if f.interpretation in ("critical_low", "critical_high"):
                reasons.append(f"Critical value confirmed: {f.code.display} {f.value} {f.unit}")
        for c in fresh_view.claims:
            if c.type == ClaimType.MNM_STATUS and c.round == run.round:
                v = fresh_view.verdict_for(c.claim_id)
                if v and v.result == VerdictResult.SUPPORT:
                    reasons.append(f"Red flag: {v.reason}")
        thresholds = {
            m.name.lower(): m.alert_threshold
            for m in deps.kb.must_not_miss(fresh_view.context.presenting_complaint)
        }
        for h in fresh_view.hypotheses:
            limit = thresholds.get(h.name.lower())
            # "Crosses" the threshold: evidence moved it above. A prior already at the
            # threshold would alert on every patient (alert fatigue, 11 section 2.2).
            crossed = (
                limit is not None
                and h.prior is not None
                and h.prior < limit
                and (h.p_calibrated or 0.0) >= limit
            )
            if h.must_not_miss and crossed:
                reasons.append(
                    f"Must-not-miss {h.name} at {h.p_calibrated:.0%}, above its alert threshold {limit:.0%}"
                )

        new_reasons = [r for r in reasons if r not in run.escalations]
        if new_reasons:
            run.escalations.extend(new_reasons)
            run.escalation_banner = " | ".join(run.escalations)
            run.state = State.ESCALATE
        else:
            run.state = State.LOOP_CHECK
        return run

    # 8. ESCALATE
    elif run.state == State.ESCALATE:
        # The alert is shown first; the analysis continues (09 section 1)
        run.state = State.LOOP_CHECK
        return run

    # 9. LOOP_CHECK
    elif run.state == State.LOOP_CHECK:
        client = deps.graph_factory("orchestrator")
        view = client.view()
        top_names = sorted(h.name for h in view.top_hypotheses(k=5))
        run.top_history.append(top_names)

        # Stop rule 1: the same top-5 set for 2 rounds in a row
        is_stable = len(run.top_history) >= 2 and run.top_history[-1] == run.top_history[-2]

        # Stop rule 2: round limit
        if is_stable or run.round >= deps.max_rounds:
            run.state = State.PLAN
        else:
            # Devil's advocate challenge for unexplained findings (07 A4)
            if deps.llm is not None and run.round == 1:
                unex = unexplained_findings(view, top_k=5)
                if unex:
                    da_res = devils_advocate_round(
                        view, unex, deps.llm, deps.id_factory, round_num=run.round + 1
                    )
                    run.budget.tokens_left = max(0, run.budget.tokens_left - da_res.tokens_used)
                    run.budget.time_seconds_left = max(
                        0.0, run.budget.time_seconds_left - (da_res.latency_ms / 1000.0)
                    )
                    if da_res.failed:
                        _warn(run, f"Devil's advocate round unavailable ({da_res.error_message})")
                    existing_names = {h.name.lower() for h in view.hypotheses}
                    known_ids = {f.id for f in view.findings}
                    for cand in da_res.candidates:
                        if cand.name.lower() not in existing_names:
                            client.add_hypothesis(cand)
                            existing_names.add(cand.name.lower())
                    for cl in da_res.claims:
                        if cl.finding_id in known_ids:
                            client.add_claim(cl)

            run.round += 1
            run.state = State.GENERATE
        return run

    # 10. PLAN
    elif run.state == State.PLAN:
        client = deps.graph_factory("orchestrator")
        view = client.view()
        run.recommendations = recommend_tests_with_information_gain(view, deps.kb, max_items=4)
        run.question_recommendations = generate_history_questions(view, deps.kb, max_items=4)
        run.state = State.PRESENT
        return run

    # 11. PRESENT
    elif run.state == State.PRESENT:
        run.state = State.WAIT_FOR_CLINICIAN
        return run

    # 12. WAIT_FOR_CLINICIAN (Checkpoint 2 Pause)
    elif run.state == State.WAIT_FOR_CLINICIAN:
        if run.paused_reason == "checkpoint_2_cleared":
            run.paused_reason = None
            run.state = State.CLOSED
        else:
            run.paused_reason = "checkpoint_2"
        return run

    # 13. CLOSED
    elif run.state == State.CLOSED:
        return run

    return run
