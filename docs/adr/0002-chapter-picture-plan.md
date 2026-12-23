---
type: decision
status: accepted
created: 2026-12-23
updated: 2026-12-23
tags: [scenequarry, search, planning, storyboard]
---

# Plan the pictures of a whole chapter from footage that was already viewed

An imported scenario is worked chapter by chapter. The footage a chapter could use is gathered and viewed first; only then does a planning model decide, for every stretch of narration, between footage, a graphic and a named gap. Further searches run only for the gaps.

This changes the order set by [ADR 0001](0001-fragment-catalog-search-chain.md) for scenarios with chapters. Its per-fragment search chain stays for single beats, for projects without an imported scenario and for gaps that need a catalog other than YouTube.

## Why

The first practice run searched each beat on its own. It viewed 34 of 275 found videos, spent about two minutes per fragment, and judged most footage by its title. Neighbouring beats ended with the same subject, and a search started before anyone knew what the dossier's own videos already showed.

## What was chosen

- **Look at whole videos without downloading them.** YouTube publishes small frame sheets for its seek bar. Twenty-four of those frames on one numbered picture show a whole video. The viewing model names a cell; code knows its second.
- **The planner points, it does not write.** It chooses shots by number from the catalogue, so it cannot invent a video, a time or a source. Code checks the answer and returns the wrong lines once.
- **Real fragments are checked before a person sees them.** A small copy of the planned seconds is fetched, cut at real cuts and looked at again. Up to three options per place reach the Storyboard.
- **The person decides once, on a film.** The list of found videos no longer waits for a confirmation, because nothing in it is downloaded beyond small working copies. Approval, permission, full-quality download and delivery stay with the person.
- **Facts do not pass through a model.** Numbers, quotes and source credits travel from the approved script and the dossier to a graphic by code.

## Considered and rejected

- *Letting one model browse, view and plan each beat*: slow, and it judged by titles when the time ran out.
- *Downloading every candidate for viewing*: hours of video per chapter for the same answer.
- *Extreme reasoning effort for the planner*: on 68 beats it filled 43 places with footage instead of 38 at the next lower effort, for 1.7 times the time and tokens, and more of them were weak. The effort stays an option of the command.

## Consequences

- The gathering, planning, fragment and draft commands need a signed-in Codex CLI; watching a draft uses the Antigravity CLI and falls back to still frames.
- These commands run for minutes, so they take the project lock only while they save.
- Videos without a storyboard cannot be viewed this way and are reported.
