---
type: decision
status: accepted
created: 2026-12-23
updated: 2026-12-26
tags: [scenequarry, search, planning, storyboard]
---

# Plan the pictures of a whole chapter: decide first, then search, then choose

An imported scenario is worked chapter by chapter. A planning model first decides, for every stretch of narration, what the viewer should see, without knowing what can be found. Footage is then searched and viewed for each of those pictures, the best is chosen, and every place that did not get its picture is searched again.

This changes the order set by [ADR 0001](0001-fragment-catalog-search-chain.md) for scenarios with chapters. Its per-fragment search chain stays for single beats, for projects without an imported scenario and for gaps that need a catalog other than YouTube.

## Why

The first practice run searched each beat on its own. It viewed 34 of 275 found videos, spent about two minutes per fragment, and judged most footage by its title. Neighbouring beats ended with the same subject, and a search started before anyone knew what the dossier's own videos already showed.

## What was chosen

- **The wish comes before the search.** In the first version the footage of a chapter was gathered by its names and events, and the planner chose from that pool. It bent the need to what lay there: for a quoted statement of a crown prince it accepted a ceremony with him in it, wrote "the prince who said it" as the need, and so no search for the interview ever ran. Now the need is written down first, with the look-alike that would be wrong, and searching, viewing, choosing and checking are all measured against it.
- **A stand-in is named as one.** Each place carries an honest second-best decided in advance. The plan, the player and the draft report say when it is used.
- **Look at whole videos without downloading them.** YouTube publishes small frame sheets for its seek bar. Twenty-four of those frames on one numbered picture show a whole video. The viewing model names a cell; code knows its second.
- **The planner points, it does not write.** It chooses shots by number from the catalogue, so it cannot invent a video, a time or a source. Code checks the answer and returns the wrong lines once.
- **Real fragments are checked before a person sees them.** A small copy of the planned seconds is fetched, cut at real cuts and looked at again. Up to three options per place reach the Storyboard.
- **The person decides once, on a film.** The list of found videos no longer waits for a confirmation, because nothing in it is downloaded beyond small working copies. Approval, permission, full-quality download and delivery stay with the person.
- **Facts do not pass through a model.** Numbers and source credits travel from the approved script and the dossier to a graphic by code. Quotations are shown at their source since [ADR 0003](0003-quotations-at-their-source.md).

## Considered and rejected

- *Letting one model browse, view and plan each beat*: slow, and it judged by titles when the time ran out.
- *Downloading every candidate for viewing*: hours of video per chapter for the same answer.
- *Extreme reasoning effort for the planner*: on 68 beats it filled 43 places with footage instead of 38 at the next lower effort, for 1.7 times the time and tokens, and more of them were weak. The effort stays an option of the command.

## Consequences

- The gathering, planning, fragment and draft commands need a signed-in Codex CLI; watching a draft uses the Antigravity CLI and falls back to still frames.
- These commands run for minutes, so they take the project lock only while they save.
- Videos without a storyboard cannot be viewed this way and are reported.
