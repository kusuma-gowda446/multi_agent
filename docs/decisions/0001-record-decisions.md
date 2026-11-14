# 0001: Record design decisions in this folder

| | |
|---|---|
| **Status** | Accepted |
| **Date** | 2026-11-14 |
| **Owner** | Kusuma (repository and release duty) |
| **Reviewed by** | Poojitha, Deepa, Hema, clinical lead |
| **Affects** | Everyone |

## Context

The team is new and the system is safety-related. Choices made in chat or meetings are easily forgotten, then argued again or quietly changed. Regulators also expect design decisions to be documented and traceable ([12](../12-regulatory.md) section 2).

## Options considered

| Option | Good | Bad |
|--------|------|-----|
| Decide in chat or meetings only | Fast | Reasons are lost; decisions drift |
| One long "decisions" document | One place to look | Hard to review; edits hide history |
| One short file per decision, reviewed in a pull request | Reviewed, versioned, easy to link | A little extra writing |

## Decision

Every significant design decision gets a short numbered file in `docs/decisions/`, merged through a pull request.

## Why

It keeps the reason next to the decision, uses the review process the team already follows ([COLLABORATION](../COLLABORATION.md)), and gives auditors a clear trail.

## Consequences

- Slightly more writing for big choices.
- The "Decisions already made" table in the [README](README.md) of this folder should be turned into records during Phase 0 and 1.
- Each phase review checks that new decisions were recorded ([PHASE-REVIEW](../PHASE-REVIEW.md)).
