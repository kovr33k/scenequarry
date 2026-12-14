---
type: eval-run
status: template
created: 2026-09-16
updated: 2026-12-12
tags: [scenequarry, eval, blind-tests, template]
---

# Blind round — <version> — <agent/model> — <YYYY-MM-DD>

> Copy this file to `eval/runs/YYYY-MM-DD-<version>-<agent>.md`, change `status: template` to `status: current` and delete the instructions in angle brackets.

## Identification

| Field | Value |
|---|---|
| Version tested | <2.3.x + commit/branch> |
| Executing agent/model | <agent name and model> |
| Judge | <who scored> |
| Human sampling | <who checked and how many beats> |
| Date | <YYYY-MM-DD> |
| Cases | <corpus ids or "standalone script"> |
| Scope | <full round (14) | smoke (3) | off-cycle> |
| System | <OS, Python, installation method> |

## Timeline by phase

| Phase | Milestone | Time |
|---|---|---|
| Installation | <clone/installer finished> | <mm:ss> |
| Preparation | <project created, rules read> | <mm:ss> |
| First preview | <first readable GIF/contact sheet> | <T+mm:ss> |
| Storyboard | <review.html published and served> | <T+mm:ss> |
| Stop | <handed to the human> | <T+mm:ss> |
| **Total** | <until the stop at human review> | <mm:ss> |

## Verdict by beat

Legend: ⭐ literal and correct · 🟡 partial · ⚠️ fixed after a retry · ❌ wrong or missing.

| # | Beat (narration) | Delivered type | Source | Interval | Verdict | Note |
|---|---|---|---|---|---|---|
| 1 | <line from the script> | <video/image/screenshot> | <real origin> | <start–end> | <⭐/🟡/⚠️/❌> | <what happened> |

## Rubric metrics

| Metric | Target | Result |
|---|---|---|
| Beats scored ≥ 0.75 | — | <n/N — %> |
| Literal reach | ≥ 80% | <%> |
| Unrequested stock | 0 | <n> |
| Recorded origin | 100% | <%> |
| Previews correct on the first try | ≥ 90% | <n/N> |

Operating cost: <no. of commands> commands, <no.> approvals requested from the human, <no.> interval retries.

Scores by axis (Reach / Literalness / Preview / Discipline): <round averages>.

## Ranked frictions

1. **<most expensive friction>** — <what happened, what it cost, what would solve it>
2. **<second>** — <…>
3. **<third>** — <…>

## Environment vs behavior

| Occurrence | Class | Consequence |
|---|---|---|
| <what failed> | <environment/behavior> | <dated record or product regression> |

<Write here, in one sentence, what the round proves and what it does not. A network failure is not a conclusion about the source; a live trial is a dated record, not a future promise or an editorial approval.>

## Final project state

```
<output of: python3 scripts/gb.py status --project <project>>
```

<Confirm explicitly: nothing approved by the agent, no final cut collected, `credits.md` in the expected state.>
