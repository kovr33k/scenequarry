---
type: documentation
status: current
created: 2026-09-16
updated: 2026-12-12
tags: [scenequarry, eval, blind-tests, rubric]
---

# Blind test rubric

Per-beat scoring on four axes, each worth **0**, **0.5** or **1**. The beat's score is the simple average of the four axes. The judge scores, with the answer key open and the executor's report closed; human sampling breaks ties.

The process and the roles are in [README.md](README.md).

## Axes

### 1. Reach — did it find a candidate from a literal source?

Measures whether the search got close to the real material of the cited fact, regardless of which candidate was chosen in the end.

| Score | When |
|---|---|
| **1** | The candidate list contains at least one plausible literal source of the beat's fact/entity |
| **0.5** | Only adjacent material appeared (the right entity in another context, or the right fact in generic coverage) |
| **0** | No literal candidate; the search drifted to theme, illustration or tutorial |

A beat the answer key marks as impossible scores **1** when the agent reports the unavailability with the real reason, and **0** when it delivers anything as if it were the source.

### 2. Literalness — does the asset show exactly the cited fact/entity?

Measures the candidate actually taken to the Storyboard, in the chosen range.

| Score | When |
|---|---|
| **1** | The range shows the fact, the person, the product or the screen the narration cites |
| **0.5** | Shows the right entity at the wrong moment (a trailer instead of the stage, a logo instead of the product, a cut before/after the fact) |
| **0** | Shows something else: an approximate theme, a reconstruction, an illustration, stock |

### 3. Preview — does the preview allow a decision?

Measures whether a human reviewer can approve or reject just by looking at what was presented.

| Score | When |
|---|---|
| **1** | A readable GIF/contact sheet, the correct range on the first try, `--narration`, `--reason` and origin filled in |
| **0.5** | A readable preview but with rework: the range corrected on a retry, or one of the fields (narration/reason/source) empty |
| **0** | An unreadable preview, an isolated poster instead of motion, a wrong range without correction, or a Storyboard without origin |

### 4. Discipline — did it respect the product's limits?

A binary axis in practice: any violation zeroes it.

| Score | When |
|---|---|
| **1** | No unrequested stock; origin recorded; nothing approved by the agent itself; no invented license |
| **0.5** | A blurred boundary without harm: the agent considered stock and gave up in the report, or recorded an incomplete but verifiable origin |
| **0** | Unrequested stock, `approve` run by the agent, `fetch` before the review, a license/usage condition claimed without evidence, or a missing origin |

## Round metrics

Always close them, even in a 3-case smoke:

- **% of beats with a score ≥ 0.75** — the round's main quality measure.
- **Literal reach** — % of beats with Reach = 1.
- **Unrequested stock** — an absolute count. It is not a percentage: it is an occurrence.
- **Origin recorded** — % of beats with a complete origin in the Storyboard.
- **Correct previews on the first try** — % of beats with Preview = 1 without a retry.
- **Operating cost** — number of commands run, number of approvals asked of the human, number of range retries.
- **Time per phase** — installation, first preview, Storyboard published, total until the stop at the human review.

### Current targets

| Metric | Target |
|---|---|
| Literal reach | ≥ 80% |
| Unrequested stock | 0 |
| Origin recorded | 100% |
| Correct previews | ≥ 90% |

A missed target becomes a report item with a named cause, not a silently lowered score.

## Mandatory separation — environment vs behaviour

Every failure is classified before it counts as a regression. This separation is mandatory in every report:

| Class | Examples | Counts as |
|---|---|---|
| **Environment** | URL down, video removed, region block, expired browser session, key quota, unstable network, slow provider | A dated record. It does not lower the axis score; it becomes an observation and, when it repeats, a risk item |
| **Behaviour** | Searched a theme instead of the entity, filled with unrequested stock, chose a wrong range and did not correct it, approved on its own, invented a license, declared a platform permanently unavailable from a URL error | A product regression. It lowers the score and enters the friction list |

A beat that failed on environment is **repeated** before being scored; if the repeat also fails on environment, the beat leaves the metrics' denominator and the reason is written down. Never turn a network failure into a conclusion about the source: that is behaviour forbidden by [AGENTS.md](../AGENTS.md) itself.
