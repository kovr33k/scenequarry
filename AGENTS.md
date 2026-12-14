---
type: instructions
status: current
created: 2026-09-15
updated: 2026-12-10
tags: [scenequarry, documentation]
---

# Agent instructions — SceneQuarry

## Repository map

This file is the central index for agents and maintainers: everything an agent needs to find is routed below. Each subject has one destination; never duplicate the instruction here or at the destination.

In the GeoSpoiler project this repository lives at `tools/scenequarry`; the shared pipeline documentation (flow, glossary, beat format) is in `../../AGENTS.md`.

| I need to | Destination |
|---|---|
| Operate the skill (collect, preview, review, deliver) | [SKILL.md](SKILL.md) — operating contract and canonical source; in the Claude Code plugin the discovered skill is the mirror [skills/scenequarry/SKILL.md](skills/scenequarry/SKILL.md). |
| Decide footage, motion graphics or AI per beat; use dossier videos; run AI stills and Flow video | [references/visual-routes.md](references/visual-routes.md) |
| Install in Codex | Clone the repository, present it through [agents/openai.yaml](agents/openai.yaml) and invoke with `$scenequarry`. |
| Install in Claude Code as a skill | Clone the repository into the agent's skills folder and invoke with `/scenequarry`. |
| Install in Claude Code as a plugin | `/plugin marketplace add kovr33k/scenequarry`, invoke with `/scenequarry:scenequarry` and prepare the environment with [`/scenequarry-setup`](commands/scenequarry-setup.md). |
| Install in Gemini CLI | [GEMINI.md](GEMINI.md) — the `@` import snippet the user adds to their own `GEMINI.md`. |
| Operational guide (installation, providers, browser, Storyboard, `status`) | [GUIDE.md](docs/GUIDE.md) |
| Choose a catalog or inspect its search, access, and acquisition requirements | [SOURCE-CATALOGS.md](docs/SOURCE-CATALOGS.md) — source reference, researched special routes, and current integration status. |
| Implement the accepted catalog inventory and fragment search behavior | [SPEC-CATALOG-INTEGRATION.md](docs/SPEC-CATALOG-INTEGRATION.md) — accepted implementation and testing specification, based on the catalog-search ADR. |
| Publish or read engineering specs and tickets | [issue-tracker.md](docs/agents/issue-tracker.md) — selected GitHub tracker and CLI conventions. |
| Explore engineering domain terms and decisions | [domain.md](docs/agents/domain.md) — single-context glossary and ADR consumer rules. |
| Manual and tutorial for newcomers (commands explained, output JSON, automation) | [MANUAL.md](docs/MANUAL.md) |
| Quality, real evidence and known limits | [QUALITY.md](docs/QUALITY.md) |
| Measure editorial quality (blind tests) | [eval/README.md](eval/README.md) — process, rubric, corpus and runs; run one case with [`/scenequarry-eval`](commands/scenequarry-eval.md). |
| Decide on a new branch/worktree or contribute (change, review and PR) | [CONTRIBUTING.md](CONTRIBUTING.md#development-and-verification) |
| Security, egress and private data | [SECURITY.md](docs/SECURITY.md) |
| What changed in each version | [CHANGELOG.md](CHANGELOG.md) |
| Product overview and first use | [README.md](README.md) |
| Editorial rules and project configuration | [RULES.md](docs/RULES.md) · [.env.example](.env.example) |

The per-agent routers ([CLAUDE.md](CLAUDE.md) and [GEMINI.md](GEMINI.md)) point to this map; the repository's maintenance rules are in the sections below.

## Scope and entry

This folder holds the **SceneQuarry** product: skill, CLI, utilities, review interface and documentation. Read [SKILL](SKILL.md) to run a collection and [GUIDE](docs/GUIDE.md#installation) to prepare the environment. No other repository is needed.

Use the skill folder as the base for scripts and an explicit `--project` for the collection. Outside this folder, run the CLI by its absolute path. Keep projects and media out of the skill source. Keep this delivery isolated from the author's other installations.

## Product contracts

- YouTube searches and downloads with yt-dlp/FFmpeg, **without a YouTube API key**. Pexels/Pixabay use only their own optional keys.
- Instagram keeps the flow browser/Playwright → video and audio of the same Reel → temporary configs → own collector → FFmpeg/ffprobe. Read the [Instagram](docs/GUIDE.md#instagram--browserplaywright-two-streams-and-mp4) section. Use the signed-in browser the user points to when available. The script does not capture the browser by itself.
- TikTok uses a full URL found in the browser and yt-dlp. Never claim global keyword search is implemented in the CLI.
- X has no search route: a post found in the browser is imported by URL, and its media or screenshot enters as a locally supplied original.
- A named literal source wins when the line names a person, product or fact. Prefer 1080p when available; confirm real dimensions, never upscale to fake quality.
- Each beat carries a visual route (footage, graphics, AI, or a combination) chosen by the [rubric](references/visual-routes.md). AI never depicts a real identifiable person and is always marked generated.
- AI stills run on subscriptions only: GPT through Codex (default) or Antigravity through `agy` (text-only stills). AI video goes through the Google Flow handoff: the editor generates, the CLI imports one take. A paid OpenRouter launch happens only on the author's explicit request; no route falls back to paid billing.
- `preview` may fetch working media before the editorial decision. `--reference-only` is an explicit choice. `fetch` publishes the final cut after the human decision and recorded use conditions.
- Never invent narration, author, license or approval. `approve` records an explicit decision already received. Preserve origin, hash, interval and context; relevant changes invalidate review.
- The Bash helpers use the YouTube VIDEO_ID and do not write the ledger automatically. They are optional on macOS/Linux; on native Windows, use the equivalent main-CLI commands. Import helper results into the common flow when you need the record/review.

## Dependencies and private files

Distribute instructions, commands and own code. The recipient installs official libraries per [GUIDE](docs/GUIDE.md#installation). Never copy `.venv/`, `.tools/`, `node_modules/`, libraries, external executables or browser profiles into the distribution source.

Never write keys, cookies, signed URLs, CDN configs, originals or client projects into examples, public logs or documentation. Keep Instagram pairs in a private project folder; reports show the public source and the technical result, without CDN signatures. Pexels/Pixabay credentials belong to the user's environment or private `.env`.

Public GitHub issues, PRs and comments report only the technical: symptom, `file:line` evidence, proposal, effort. Never include personal accounts, third-party names, local paths (`/Users/...`, `/private/tmp/...`, worktrees, scratchpads), session transcripts or details of the reporter's environment. Private context stays in the maintainer's local notes, outside the repository.

Run commands on the same project serially. Preserve originals, events and journal. If the state write finished and the page failed, regenerate `review`; never delete the project to work around an error.

## Maintenance

- The executable version comes from `scripts/getbrolls/__init__.py`. Change the version with `python3 scripts/bump_version.py X.Y.Z [--date YYYY-MM-DD]`, which writes in one pass `scripts/getbrolls/__init__.py`, `package.json`, `package-lock.json`, `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `SKILL.md`, README, `docs/QUALITY.md` and the CHANGELOG stub; `--check` only verifies and exits 1 on any divergence, writing nothing.
- The root `SKILL.md` is the canonical source; the mirror in `skills/scenequarry/SKILL.md` is **generated**, never edited by hand. `python3 scripts/gen_skill_mirror.py` writes it (`--check` compares and exits 1 on divergence); that generator, not manual sync, keeps `description` identical and the content equal with `${CLAUDE_PLUGIN_ROOT}` paths. CI and `scripts/check.sh`/`check.ps1` run both `--check`s. A documentation revision without a version change goes into the current changelog.
- Agent-facing documentation (SKILL, AGENTS, routers, `references/`, `commands/`) is written in English. Replies to the user follow the user's language.
- **`main` is production.** The plugin installed by skill users follows `main`, and every release users download comes from a commit on that branch: behavior changes arrive by PR with green Windows CI, `./scripts/preflight.ps1` runs before any `git tag` under the gates and CI reuse described in CONTRIBUTING, there is no direct push to `main`, and an observable behavior change requires a CHANGELOG entry and backward compatibility. The maintained validation uses a single Windows job; the current Python version and checks are in `.github/workflows/test.yml`.
- Update the matching `docs/GUIDE.md` section together with the code of the affected route. The guide is the product's single operational reference.
- Fix the cause and add a regression test for a bug. Never write tests that require removing an existing capability.
- `status` is the only read-only command: it opens the ledger with `recover=False`, creates no `brolls/` tree and takes no exclusive project lock. When touching it, keep that contract — no pending recovery, format sync or writes to report. Write commands stay serialized by the lock.
- A `GB_*_PATH` pin is a promise, not a hint: resolve it to an absolute path and fail naming the variable and path instead of falling back to discovery. The exception is `doctor`, which turns an invalid pin into a `summary.missing` item to keep diagnosing.
- Use synthetic media and mocks in automated tests. Network trials stay outside the source and record public URL, version used, result, dimensions/duration and limits.
- Validate documented commands with `--help` and relative links. Operational documents with frontmatter keep `type`, `status`, `created`, `updated` and `tags`; in SKILL those fields live under `metadata`.
- Publishing, pushing or personally installing the skill happens only when the user's request includes it, never as an automatic part of a review. The repository tree is the official source of the delivery.

## Verification

During development and before integration, follow [Development and verification](CONTRIBUTING.md#development-and-verification) to choose the scope of checks and reuse valid evidence. The commands below describe the full battery, not an obligation to repeat it after every edit.

```sh
bash scripts/install.sh --check
python3 scripts/gb.py doctor
python3 -m unittest discover -s tests -v
```

In Windows PowerShell, replace the first command with `powershell -ExecutionPolicy Bypass -File scripts/install.ps1 -Check` and use `python` in the next two.

`--check` validates installer prerequisites; it installs no libraries and tests no session or network. `doctor` reports availability; `doctor --live` runs bounded searches/refreshes and may spend quota. Neither replaces an acquisition, preview and decode test of the affected source.

Consult [QUALITY](docs/QUALITY.md) before claiming something was validated. Distinguish local tests, real trials and verification of the agent's native discovery. Never turn a URL/session failure into a claim of permanent platform unavailability.
