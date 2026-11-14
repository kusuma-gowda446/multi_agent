# Phase review

At the end of every phase, the team holds a review with the senior mentor and the clinical lead. It decides whether the phase is finished and the next one can start ([ROADMAP](ROADMAP.md): "Do not start the next phase until the exit criteria are met").

The review has three parts: **the system** (does it meet the exit criteria?), **the people** (can each person explain their area?) and **the process** (are records up to date?).

---

## How to run it

| Item | Guidance |
|------|----------|
| **When** | When the phase milestone has no open issues, or when the team thinks the exit criteria are met |
| **Who** | All four team members, the senior mentor, the clinical lead |
| **Length** | About 2 hours: 30 minutes demo, 15 minutes per person, 30 minutes for records and decision |
| **Before** | Kusuma shares the latest CI and regression results. Each person lists their merged pull requests for the phase. |
| **After** | Copy the form below into `docs/reviews/phase-<N>.md` and fill it in, in a pull request |

### How to check understanding

Use the **"What you should be able to explain"** list for the phase in each person's guide: [Poojitha](team/poojitha.md), [Deepa](team/deepa.md), [Hema](team/hema.md), [Kusuma](team/kusuma.md).

- Pick **three** questions from the list. Ask the person to answer at a whiteboard, without notes.
- Ask **one "what if"** question: "What happens if the KB has no entry for this link?" or "What if the lab PDF has no text layer?"
- Ask the person to explain **one part of a neighbour's area** that touches theirs (e.g. Deepa explains how a verdict is produced).
- The aim is to find gaps early, not to grade. A gap becomes a learning task in the next phase, not a failure.

---

## Review form

```markdown
# Phase <N> review: <phase name>

Date: YYYY-MM-DD
Present: <names>
Release tag reviewed: release-<x.y.z>     KB version: kb-<x.y>

## 1. Demo
What was shown running from `main`:
-

## 2. Exit criteria (from ROADMAP)
| Criterion | Met? | Evidence (link to test, report or PR) |
|-----------|------|----------------------------------------|
|           | Yes / No / Partly | |

## 3. Tasks (from TEAM-PLAN section 5)
| Person | Tasks done | Tasks not done, and why | Pull requests |
|--------|------------|-------------------------|---------------|
| Poojitha | | | |
| Deepa | | | |
| Hema | | | |
| Kusuma | | | |

## 4. Understanding check
| Person | Questions asked | Answered well | Gaps found | Learning task for next phase |
|--------|-----------------|---------------|------------|------------------------------|
| Poojitha | | | | |
| Deepa | | | | |
| Hema | | | | |
| Kusuma | | | | |

## 5. Records
- [ ] Hazard log updated for new or changed components (HAZARD-LOG.md)
- [ ] Decision records written for choices made this phase (docs/decisions/)
- [ ] Model registry current (registry/models.yaml)
- [ ] Design documents match what was built (or a decision record explains the difference)
- [ ] COMMON-MISTAKES.md checked: none of them present in the code
- [ ] Regression suite green on the release tag
- [ ] Locked test set hash unchanged (from Phase 3 on)

## 6. Workload
Was the work balanced? Tasks moved between people this phase, and why:
-

## 7. Risks and blockers for the next phase
-

## 8. Decision
- [ ] **Pass:** start Phase <N+1>
- [ ] **Pass with actions:** start Phase <N+1>; these actions must close within 2 weeks:
- [ ] **Not yet:** stay in Phase <N>; review again on YYYY-MM-DD

Signed off by: <senior mentor>, <clinical lead>
```

---

## Extra checks for specific phases

| Phase | Also check |
|-------|-----------|
| 0 | Everyone has run [SETUP](SETUP.md) end to end; everyone can explain prior, LR, posterior and calibration in their own words; the must-not-miss draft exists |
| 1 | The golden worked example test passes; replay gives identical event logs; forbidden graph writes are rejected |
| 2 | Proposer and judge are from different families (registry); no prompt-injection test changes the output; cost per case is reported |
| 3 | Ethics approval and the privacy checklist are on file **before** any real data was used; de-identification recall accepted; critical value miss rate reviewed by the clinical lead |
| 4 | Metrics were pre-registered before the run; every must-not-miss miss is explained; calibration fitted on the tuning set only |
| 5 | Local AUROC, calibration and subgroup results reported; OOD gate tested; heat maps hidden by default |
| 6 | Silent-mode results compared with offline results; no unexplained safety events; regulatory pathway decided |
