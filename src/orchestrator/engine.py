"""Deterministic state machine orchestrator for MedAgents.

Owner: Kusuma (Control, screen and measurement).
Docs: docs/09-orchestrator.md & docs/INTERFACES.md section 9.
"""

from collections.abc import Callable
from typing import Any

from pydantic import BaseModel, Field

from src.common.clock import Clock, IdFactory
from src.common.llm import LLMClient
from src.common.models import Claim, Hypothesis
from src.common.types import ClaimType, State, TrustTier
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
    ):
        self.graph_factory = graph_factory
        self.kb = kb
        self.verifiers = verifiers
        self.clock = clock
        self.id_factory = id_factory
        self.llm = llm
        self.verdict_cache = verdict_cache or VerdictCache()
        self.max_rounds = max_rounds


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
        has_pending = any(f.trust_tier == TrustTier.T6 for f in view.findings)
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

        # Propose candidate hypotheses from KB priors, strong finding links, and MNM (07 A1)
        complaint = view.context.presenting_complaint
        kb_candidates = deps.kb.candidates_by_prior(complaint, view.context, k=10)

        # Any disease where a confirmed present finding has a strong link (LR+ >= 2.0) (07 A1)
        for f in view.findings:
            if f.assertion == "present" and f.trust_tier != TrustTier.T6:
                for lr_entry in deps.kb.likelihood_ratios():
                    finding_match = (
                        lr_entry.finding.display.lower() == f.code.display.lower()
                        or lr_entry.finding.code == f.code.code
                    )
                    if finding_match and (lr_entry.lr_positive or 1.0) >= 2.0:
                        d_name = lr_entry.disease.display
                        if d_name not in kb_candidates:
                            kb_candidates.append(d_name)

        mnm_entries = deps.kb.must_not_miss(complaint)

        # Register hypotheses if not already present
        existing_names = {h.name.lower() for h in view.hypotheses}
        for cand in kb_candidates:
            if cand.lower() not in existing_names:
                is_mnm = any(m.name.lower() in cand.lower() for m in mnm_entries)
                client.add_hypothesis(
                    Hypothesis(
                        id=f"h-{cand.lower().replace(' ', '-')}",
                        encounter_id=run.encounter_id,
                        name=cand,
                        origin=["KB"] if not is_mnm else ["KB", "MNM"],
                        must_not_miss=is_mnm,
                        round=run.round,
                    )
                )
                existing_names.add(cand.lower())

        for mnm in mnm_entries:
            if mnm.name.lower() not in existing_names:
                client.add_hypothesis(
                    Hypothesis(
                        id=f"h-{mnm.name.lower().replace(' ', '-')}",
                        encounter_id=run.encounter_id,
                        name=mnm.name,
                        origin=["MNM"],
                        must_not_miss=True,
                        round=run.round,
                    )
                )
                existing_names.add(mnm.name.lower())

        # Propose candidate hypotheses and links from LLM (Phase 2)
        if deps.llm is not None and run.round == 1:
            prop_res = propose_candidates(view, deps.llm, deps.id_factory, round_num=run.round)
            run.budget.tokens_left = max(0, run.budget.tokens_left - prop_res.tokens_used)
            run.budget.time_seconds_left = max(
                0.0, run.budget.time_seconds_left - (prop_res.latency_ms / 1000.0)
            )
            for cand in prop_res.candidates:
                if cand.name.lower() not in existing_names:
                    client.add_hypothesis(cand)
                    existing_names.add(cand.name.lower())

            fresh_view = client.view()
            existing_claim_keys = {(c.finding_id, c.hypothesis_id) for c in fresh_view.claims}
            for cl in prop_res.claims:
                key = (cl.finding_id, cl.hypothesis_id)
                if key not in existing_claim_keys:
                    client.add_claim(cl)
                    existing_claim_keys.add(key)

        # Propose claims for verified findings
        fresh_view = client.view()
        existing_claim_keys = {(c.finding_id, c.hypothesis_id) for c in fresh_view.claims}
        for hyp in fresh_view.hypotheses:
            for f in fresh_view.confirmed_findings():
                key = (f.id, hyp.id)
                if key not in existing_claim_keys:
                    relation = "supports" if f.assertion == "present" else "refutes"
                    client.add_claim(
                        Claim(
                            claim_id=deps.id_factory.new_id("claim"),
                            encounter_id=run.encounter_id,
                            type=ClaimType.FINDING_DISEASE_LINK,
                            finding_id=f.id,
                            hypothesis_id=hyp.id,
                            proposed_relation=relation,
                            proposed_by="generator@kb-lookup",
                            round=run.round,
                        )
                    )
                    existing_claim_keys.add(key)

        run.state = State.VERIFY
        return run

    # 6. VERIFY
    elif run.state == State.VERIFY:
        client = deps.graph_factory("orchestrator")
        view = client.view()
        # Dispatch claims
        verdicts = dispatch(
            claims=view.claims,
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
        verdicts_by_finding: dict[Any, Any] = {}
        for c in view.claims:
            v = view.verdict_for(c.claim_id)
            if v and c.finding_id:
                if c.hypothesis_id:
                    verdicts_by_finding[(c.finding_id, c.hypothesis_id)] = v
                    verdicts_by_finding[(c.finding_id, c.hypothesis_id.lower())] = v
                verdicts_by_finding[c.finding_id] = v

        for hyp in view.hypotheses:
            score_res = score(
                hypothesis=hyp,
                confirmed_findings=view.confirmed_findings(),
                verdicts_by_finding_id=verdicts_by_finding,
                kb=deps.kb,
                context=view.context,
            )
            if score_res:
                p_cal = calibrate(score_res.p_raw)
                client.update_scores(
                    hypothesis_id=hyp.id,
                    prior=score_res.prior,
                    p_raw=score_res.p_raw,
                    p_calibrated=p_cal,
                    band=band(p_cal),
                    lr_trail=score_res.lr_trail,
                    because=[lr.verdict_id for lr in score_res.lr_trail],
                )

        # Check Escalation Rules (09 section 3)
        fresh_view = client.view()
        escalate_reason = None

        # Check critical lab values or red flags
        for f in fresh_view.confirmed_findings():
            if f.interpretation in ("critical_low", "critical_high"):
                escalate_reason = (
                    f"Critical lab value confirmed: {f.code.display} ({f.value} {f.unit})"
                )
                break

        # Check MNM threshold
        for h in fresh_view.hypotheses:
            if h.must_not_miss and (h.p_calibrated or 0.0) >= 0.10:
                escalate_reason = f"Must-not-miss alert: {h.name} posterior crossed alert threshold"
                break

        if escalate_reason:
            run.escalation_banner = escalate_reason
            run.state = State.ESCALATE
        else:
            run.state = State.LOOP_CHECK
        return run

    # 8. ESCALATE
    elif run.state == State.ESCALATE:
        # Escalation alert recorded, proceed with loop check
        run.state = State.LOOP_CHECK
        return run

    # 9. LOOP_CHECK
    elif run.state == State.LOOP_CHECK:
        client = deps.graph_factory("orchestrator")
        view = client.view()
        top_names = [h.name for h in view.top_hypotheses(k=5)]
        run.top_history.append(top_names)

        # Stop rule 1: Top 5 unchanged for 2 consecutive rounds
        is_stable = len(run.top_history) >= 2 and run.top_history[-1] == run.top_history[-2]

        # Stop rule 2: Round limit
        if is_stable or run.round >= deps.max_rounds:
            run.state = State.PLAN
        else:
            # Round 2: Devil's advocate challenge for unexplained findings (07 A4)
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
                    existing_names = {h.name.lower() for h in view.hypotheses}
                    for cand in da_res.candidates:
                        if cand.name.lower() not in existing_names:
                            client.add_hypothesis(cand)
                            existing_names.add(cand.name.lower())

                    fresh_view = client.view()
                    existing_claim_keys = {
                        (c.finding_id, c.hypothesis_id) for c in fresh_view.claims
                    }
                    for cl in da_res.claims:
                        key = (cl.finding_id, cl.hypothesis_id)
                        if key not in existing_claim_keys:
                            client.add_claim(cl)
                            existing_claim_keys.add(key)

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
