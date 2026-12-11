---
type: documentation
status: current
created: 2026-09-15
updated: 2026-12-12
tags: [scenequarry, documentation]
---

# Contributing

Read [AGENTS](AGENTS.md) before changing the code and [GUIDE](docs/GUIDE.md#installation) to set up the dependencies. The YouTube flow without an API key and the two-channel Instagram process are part of the product contract.

## Changes

Describe the problem, the resulting behaviour and the validation performed. For bugs, reproduce the failure and add a relevant regression test. Update the reference of the affected route and the CHANGELOG. Commands on the same project must run serially.

Automated tests use synthetic media and mocks, without secrets or private content. Real platform trials stay outside the skill folder and record their technical result in [QUALITY](docs/QUALITY.md); a network failure must not be hidden by a fixture.

## Development and verification

- One task, or one coherent batch agreed with the maintainer, uses one branch and one PR, with one coherent description and documentation update. Fixes, tests, documentation and adjustments of the same delivery stay on that branch while it waits for integration. Keep independent work separate.
- Before creating a branch, check the Git state, the diff and the active branches/worktrees; reuse an open branch that fits the goal. Create another one for an independent delivery that needs separate review or integration, or for the next task after the merge. Start from an up-to-date `main`, respecting explicitly agreed dependencies.
- Branch and worktree are separate choices. Use a new worktree when a substantial implementation, refactor or parallel work needs isolation; for small adjustments, use the existing suitable checkout. Follow the instructions that apply to the optional workflows when proposing and preparing that isolation.
- Gather the delivery's adjustments before proposing to publish the PR, unless you are explicitly asked to open a draft earlier. Publication and integration stay subject to the maintainer's authorization.
- Start from the Git state, the diff and the affected parts. Use specific searches and widen the reading to contracts, dependencies and callers when needed; do not reread whole files just because a stage changed.
- During implementation, run the lint and the tests relevant to the changes. Widen the coverage when there is a shared impact on state, recovery, security, dependencies or configuration. Documentation reviews check the affected frontmatter, links and examples.
- Before integration, require the full battery the CI defines, for the final state. A completed and passing CI run for the current revision is enough evidence of that battery; do not duplicate it locally just to open the PR or write the report. Later changes require a new check of what they affect and the required checks of the updated PR. Preserve the release gates and the real or human validation the route requires.
- Report the command or check, the verified revision, the result and the test and skip counts. Read the summary of successful checks; examine detailed logs on failures or when the summary does not settle a doubt. Do not describe a focused test as full validation.

The size of `SKILL.md` is a readability guideline: going over the word references emits warnings, without failing tests. Preserve the important contracts; cut repetition and point to the references for details. The content, frontmatter and mirror-sync checks stay mandatory.

Commands for the full suite and the availability diagnosis:

```sh
python3 -m unittest discover -s tests -v
python3 scripts/gb.py doctor
```

Changes to the visual review require checking approval/adjustment/suggestion, export/import, printing and mobile width according to the impact. Documentation-only reviews must validate frontmatter, links and CLI examples, without repeating downloads needlessly.

## Lint and type check

`ruff` and `pyright` are the only development dependencies and are pinned in `requirements-dev.txt`; the CLI runtime still has no dependency at all. Both are configured in `pyproject.toml` (`ruff` with E/F/W/I/B/UP at 120 columns, `pyright` in `basic` over `scripts/` and `tests/`).

```sh
python3 -m pip install -r requirements-dev.txt
bash scripts/check.sh
```

On Windows, `./scripts/check.ps1` runs the same battery. Both run, in order, `ruff check`, `ruff format --check`, `pyright`, `python3 scripts/gen_skill_mirror.py --check` (the skill mirror in `skills/scenequarry/SKILL.md` is generated from the root `SKILL.md` — never edit the mirror by hand), `python3 scripts/check_anchors.py` and the test suite. The CI runs a single battery on Windows, with the Python version pinned in `.github/workflows/test.yml`; lint, types and tests share the same job. That job's setup fetches FFmpeg 9.0.2 Essentials from Gyan's GitHub mirror, linked from the FFmpeg downloads page, and validates the pinned SHA-256 before extracting; version, URL and checksum must be updated together. This avoids depending on the Chocolatey catalog to verify a PR. The full battery runs on PRs; the merge into `main` does not start a repeat. The required PR check must pass before integration. Bash syntax is checked by Git Bash on the Windows runner.

## Dependencies and releases

Review `requirements.txt` and `package-lock.json` together with dependency changes. The installers use the recorded set; do not run a global update nor vendor libraries into the repository. Dependabot proposes updates through PRs; they require tests and, when they affect acquisition, a trial of the corresponding route. GitHub Actions are pinned by SHA.

The `main` branch is production: the plugin installed by whoever uses the skill follows that branch, and every release a user downloads comes from one of its commits. The main branch must require `Windows checks` before merging — that protection is a GitHub setting made by the maintainer, the workflow file does not turn it on; check the check's name on the PR when configuring the rule. Follow the Windows validation policy in [AGENTS](AGENTS.md#maintenance). A behaviour change goes in through a PR with green CI, never through a direct push to `main`, and comes with a CHANGELOG entry and backward compatibility.

A code fix bumps the version with `python3 scripts/bump_version.py X.Y.Z --date YYYY-MM-DD`, which syncs the version sources and the skill mirror; `--check` verifies without writing. Before creating the tag, run `./scripts/preflight.ps1 -Version X.Y.Z -CiRepository OWNER/REPO`. To check another commit, add `-Ref COMMIT`: the preflight uses a full temporary local clone, preserving the tracked files and the history. Without `-CiRepository`, the full set runs locally, without querying GitHub. Running it requires PowerShell 7 and the CI tools installed.

The preflight always checks the version, frontmatter, tracked delivery content, mirror, anchors and a non-empty CHANGELOG section that starts literally with `## <version> — `. It reuses the full battery only when GitHub confirms a completed and passing run of the Tests workflow, a passing `Windows checks` job and an unexpired artifact with the code tree actually tested, the same Python/Windows and the run's current attempt. The tree must be clean and identical, including dependencies and configuration; the PR head SHA alone is not enough. Changes, missing proof or a failed query require the full checks, including lint, types and tests. `-CiRun ID` only narrows the search; it does not waive the proof. The release notes are written only after every gate passes.

Only then create and push a `vX.Y.Z` tag from an approved commit of `main`; never move a distributed tag. **Pushing the tag is the maintainer's manual publication decision.** The Release workflow uses Windows/PowerShell, the same Python as the CI and Actions pinned by SHA. It prepares the tools needed so the full battery can run when reusable evidence is missing, runs the preflight against the tag's commit and publishes with `gh` only after success; tags with a hyphen are pre-releases. The delivery is the repository's code and the release's source files, with no installer or binary package of its own. The old Bash preflight wrapper remains only as a compatibility entry point; the release does not use Ubuntu/Bash.

## Published files

The repository itself is the delivery. Include the skill, AGENTS, documentation, code and interface needed for a working clone. Dependencies are installed by the GUIDE commands; do not vendor libraries, external fonts, binaries, virtual environments, cookies, CDN configs, client media or examples filled in with real data.

Own code under MIT, as in LICENSE. Dependencies keep their licenses, described in THIRD_PARTY_NOTICES. Publishing, pushing and updating a personal installation are actions separate from the local review.
