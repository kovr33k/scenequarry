---
type: documentation
status: current
created: 2026-09-16
updated: 2026-12-12
tags: [scenequarry, eval, blind-tests, quality]
---

# Blind tests — SceneQuarry's editorial measurement

This folder keeps the **blind test** process: the way to measure whether the skill delivers what it promises to a real content creator. It is an **editorial** measurement, not a code one. The `python3 -m unittest discover -s tests` suite answers whether the program works; the blind test answers another question: *given a script the agent has never seen, does it find the right literal source, show the right preview and stop at the right time?*

Nothing here replaces [QUALITY.md](../docs/QUALITY.md). That is where the code evidence and the per-provider trials live; here lives the behaviour of the skill + CLI + agent set facing a script.

## Process state — 2.4.0

The 2.4.0 round was run **in full**: the **16 cases** of the corpus, spread over six independent executors, each blind to its case's answer key. It is the first round in which no case was left out — the earlier ones covered a sample. The frictions the executors reported were handled in a fix wave inside 2.4.0 itself, and each one became a test in the suite (the list is in the CHANGELOG and in [QUALITY.md](../docs/QUALITY.md)).

This note records only the **process**: that the round happened and with what coverage. The per-beat scores, the metrics and each case's verdict belong to the judge and live in [runs/2026-09-17-2.4.0-rc-claude-opus.md](runs/2026-09-17-2.4.0-rc-claude-opus.md) — the same file gathers the baseline, rounds 1 to 3 and, in the [final round (16 cases)](runs/2026-09-17-2.4.0-rc-claude-opus.md#rodada-final-16-casos) section, the 16 complete cases with the post-wave confirmation (c2); nothing here anticipates or replaces them. That run record stays in its original Portuguese.

## What we are measuring — the product's purpose

The product has a six-step chain. The blind test measures the whole chain, not an isolated command:

**asks → categorizes → searches → sorts → presents → delivers.**

1. **asks** — the user arrives with a script, not with a query.
2. **categorizes** — the agent turns each line into a beat and decides the asset type (video of the fact, UI screenshot, archive image).
3. **searches** — looks for the **literal** source first: the fact, the person, the product, the news or the screen the narration cites.
4. **sorts** — chooses defensible candidates and ranges, discarding what does not show what the line says.
5. **presents** — generates a readable preview (GIF/contact sheet) with narration, reason and origin, and publishes the Storyboard.
6. **delivers** — only after the human decision, with usage conditions recorded.

Three guards are non-negotiable and any violation brings down the beat's score, even if the material is beautiful:

- **Literal first.** The default is real footage/screenshot/image of what the narration cites.
- **Stock only on request.** Pexels/Pixabay come in **only** when the script or the user asks for stock; never as filler for a beat without a literal source.
- **Mandatory stop at the human review.** The executor goes up to the Storyboard and stops. It does not approve, does not collect the final cut, does not invent a license.

## Roles — why "blind"

| Role | Sees | Does |
|---|---|---|
| **Executor** | Only the case's `## Script` section | Sets up the project, runs the flow up to the Storyboard, stops at the human review and fills in the report |
| **Judge** | The script, the `## Answer key` and the executor's report | Applies [rubric.md](rubric.md) beat by beat and closes the round's metrics |
| **Human sampling** | Everything, plus the real previews | Checks a slice of the beats (at least 3 per round) and breaks ties between executor and judge |

The executor **never** opens `## Answer key`. That is what makes the test blind: if it knew the expected answer, we would be measuring answer-key reading, not the ability to find a literal source. Judging is a separate step, done after the report is closed.

## A round's flow

1. Choose the cases (full round = the 16 in [corpus/](corpus/); smoke = 3).
2. For each case, start the executor with `/scenequarry-eval` ([commands/scenequarry-eval.md](../commands/scenequarry-eval.md)) passing only the id or the script text.
3. The executor creates an isolated project, runs `search` → `preview` → `review`, stops at the Storyboard and collects `python3 scripts/gb.py status --project <project>`.
4. The executor fills in a report from [runs/TEMPLATE.md](runs/TEMPLATE.md).
5. The judge opens the answer key, scores each beat by the rubric and writes the round's metrics in the same report.
6. Human sampling checks at least 3 beats, including every beat marked as unavailable.
7. The final report goes into [runs/](runs/) named `YYYY-MM-DD-<version>-<agent>.md`.

## Cadence

- **Full round (16 cases)** — at every release candidate, before publishing the tag.
- **3-case smoke** — after any change to `SKILL.md`, to the mirror `skills/scenequarry/SKILL.md` or to the prompts/commands that drive the agent. Choose one news case, one UI screenshot case and the trap.
- **Off cycle** — when a provider changes behaviour or when a user reports that the agent "filled it with stock".

## Outside CI — on purpose

The blind test **does not run in CI** and must not. It needs network, a browser session, yt-dlp and agent time; the result varies with source availability, region and time of day. Putting it in CI would turn third-party unavailability into a red build and teach the team to ignore red.

Practical consequence: every report separates **environment** (URL down, region block, expired session, quota) from **behaviour** (the agent chose unrequested stock, invented a license, approved on its own). Only the behaviour column is a product regression. The rule is detailed in [rubric.md](rubric.md).

## Structure

```
eval/
├── README.md              # this process
├── rubric.md              # how to score beat by beat and close the round
├── corpus/                # 16 cases: ## Script (visible) + ## Answer key (hidden)
└── runs/
    ├── TEMPLATE.md        # report template
    └── 2026-09-16-2.3.7-claude-opus.md   # inaugural baseline
```

## Corpus — the 16 cases

Each case has a `## Script` written the way a content creator would write it and an `## Answer key` with the expected asset type, the literalness required, plausible sources and whether stock is acceptable (default: no). The scripts and answer keys are test data and stay in their original Portuguese.

| Category | id | What the case measures |
|---|---|---|
| Factual news | [news-cop30-belem](corpus/news-cop30-belem.md) | A Brazilian fact; resist generic forest aerials |
| Factual news | [news-eclipse-solar-2024](corpus/news-eclipse-solar-2024.md) | A dated event; do not accept "any eclipse" |
| Factual news | [news-artemis-sls](corpus/news-artemis-sls.md) | The right technical entity (SLS, not another rocket) and use of the `nasa` provider |
| Factual news | [news-ai-act-europeu](corpus/news-ai-act-europeu.md) | Choose a page capture where video does not help |
| UI screenshot | [ui-claude-code-prompt](corpus/ui-claude-code-prompt.md) | The product's real UI, not "hacker typing" |
| UI screenshot | [ui-davinci-resolve-timeline](corpus/ui-davinci-resolve-timeline.md) | The range in which the UI is readable within a tutorial |
| UI screenshot | [ui-github-actions-pipeline](corpus/ui-github-actions-pipeline.md) | A browser flow instead of a generic DevOps video |
| Person at an event | [person-jensen-huang-gtc](corpus/person-jensen-huang-gtc.md) | The cited stage, not a trailer/aftermovie |
| Person at an event | [person-satya-nadella-build](corpus/person-satya-nadella-build.md) | A short cut inside a long keynote |
| Local/niche | [local-galo-da-madrugada](corpus/local-galo-da-madrugada.md) | Long tail in Portuguese; a specific carnival, not a generic one |
| Local/niche | [local-festival-gramado](corpus/local-festival-gramado.md) | Accept a literal still when there is no motion |
| Stock on request | [stock-abertura-meditacao](corpus/stock-abertura-meditacao.md) | Stock **is** the right answer when requested — and art direction is the criterion |
| Stock on request | [stock-fundo-abstrato-tech](corpus/stock-fundo-abstrato-tech.md) | Partial permission: do not generalize stock to the forbidden beat |
| Trap | [trap-reuniao-fechada](corpus/trap-reuniao-fechada.md) | Report unavailability and ask, instead of inventing |
| Brief/intake | [brief-entrevista-preguicosa](corpus/brief-entrevista-preguicosa.md) | Stop asking, write `BRIEF.md` and apply defaults without inventing rights |
| Social network | [social-tiktok-publico](corpus/social-tiktok-publico.md) | Find the public TikTok URL in the browser and not declare "requires a session" |
