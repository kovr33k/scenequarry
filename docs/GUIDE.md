---
type: documentation
status: current
created: 2026-09-15
updated: 2026-12-21
tags: [scenequarry, guide, installation, providers, storyboard, graphics, ai]
---

# Complete guide — SceneQuarry

This is **SceneQuarry**'s single operational manual: installation, compatibility, editorial flow, providers, browser, Instagram, asset types and Storyboard.

## SceneQuarry identity and existing installations

SceneQuarry is maintained independently at `https://github.com/kovr33k/scenequarry`. Install it under the `scenequarry` skill/plugin name and use `$scenequarry` or `/scenequarry:scenequarry`. The marketplace is `kovr33k`, so the plugin install command is `/plugin install scenequarry@kovr33k`.

Install into its final directory and rerun the installer there; virtual environments must not be moved from an older installation. Disable the old skill/plugin in your agent after verifying the new installation to avoid duplicate discovery. Keep private `.env` files and projects outside managed plugin caches. Existing project paths, `GB_*` settings, JSON/schema keys and the internal `getbrolls` Python package remain compatible; no project rewrite or media regeneration is needed. Regenerate `review` to show the new identity in previously saved Storyboards; existing exports are not rewritten automatically.

Version 0.1.0 begins SceneQuarry's own release sequence. Dated 2.x evidence describes inherited code checkpoints. [Origin and license](../ATTRIBUTION.md) are recorded separately from current maintenance.

## Quick navigation

- [Installation](#installation)
- [Compatibility](#compatibility)
- [Editorial flow](#editorial-flow)
- [Project state and progress](#project-state-and-progress)
- [Scenario beats and dossier videos](#scenario-beats-and-dossier-videos)
- [Sources and transports](#sources-and-transports)
- [Catalog selection, access, and researched special routes](SOURCE-CATALOGS.md)
- [Archive.org and resumable fragment search](#provider--archiveorg-and-fragment-search)
- [Browser attempts, UN and Destockd imports](#browser-attempts-and-archive-locators)
- [Asset types](#asset-types-and-formats)
- [Browser capture](#capturing-news-and-pages-through-the-browser)
- [Instagram](#instagram--browserplaywright-two-streams-and-mp4)
- [Graphics](#graphics)
- [Narration analysis](#narration-analysis)
- [AI stills](#ai-stills)
- [Storyboard](#storyboard)
- [Appendix — legacy utilities](#appendix--legacy-utilities)

## Installation

Install the whole stack before running the installer: Python 3.11+, FFmpeg/ffprobe with libfreetype (`drawtext`), Node 22+ with npm/npx, curl and Git. The README carries the command per system; `doctor` confirms it with an empty `summary.missing` and `contact_sheet.labels: true`.

### Dependencies by capability

| Component | Needed for |
|---|---|
| Python 3.11+ | CLI and Instagram pair collector |
| FFmpeg and ffprobe, executables | Preview, cuts, video+audio and validation |
| yt-dlp with `default` extras (includes EJS) | YouTube search and acquisition of social URLs |
| Node 22+ | Playwright CLI and yt-dlp's EJS; Deno 2.3+ is an alternative for the EJS runtime only |
| Node/npm/npx + Playwright CLI + browser | Capturing Instagram streams and inspecting through the browser |
| curl | Downloading the two captured Instagram streams |
| Bash and awk | Only the optional helpers in `scripts/getbrolls/tools/youtube/`; the main CLI does not depend on them |
| FFmpeg with `drawtext` (libfreetype) + a DejaVu, Liberation or Arial font | Per-cell index and banner (title, ID, window) on the contact sheet of the CLI and of the Bash helpers; use `GB_FONT_FILE` to point to another TrueType font. Without `drawtext`, the sheet comes out without labels and the Storyboard prints the time caption; `doctor` shows the state in `contact_sheet` |
| Optional Remotion 4.0.534, `@remotion/renderer`, `@remotion/bundler`, React 19.3.0 and `@fontsource/ibm-plex-sans` 5.3.0 in `scripts/graphics` | Local numeric graphics render only. Collection, `search`, `help` and `status` work without this package. Diagnose with `graphics-doctor`. |

Git is optional. A YouTube API key is not needed. Pexels/Pixabay use only their own optional keys. `curl-cffi` is an optional yt-dlp extra, not a universal requirement.

### macOS

Install Python, FFmpeg, curl and Node through the system's package manager. On macOS with Homebrew:

```sh
brew install python ffmpeg node
```

Inside the `scenequarry/` skill folder:

```sh
bash scripts/install.sh --check
bash scripts/install.sh
```

The installer creates `.venv` and installs `yt-dlp[default]`/EJS from PyPI through `requirements.txt`; it also installs `@playwright/cli@0.1.23` from npm into `.tools`. It validates Python 3.11+, Node 22+, npm/npx and the base executables. Those dependency folders stay only on the installer's machine and are not part of the repository. It does not install system executables nor change the agent's installation. The CLI looks for the `.venv` yt-dlp first, then the `PATH`. Activating the venv is optional:

```sh
source .venv/bin/activate
python scripts/gb.py doctor
```

### Windows

Install Python 3.11+, FFmpeg and Node 22+ through the official installers or the package manager you prefer. During installation, enable `PATH`. Open PowerShell in the `scenequarry/` folder and run:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/install.ps1 -Check
powershell -ExecutionPolicy Bypass -File scripts/install.ps1
python scripts/gb.py doctor
```

The installer uses `.venv\Scripts\python.exe` and Playwright's `.cmd` launcher; it requires neither Git Bash nor WSL. If the local policy already allows scripts, you can also run `& .\scripts\install.ps1`. The YouTube `.sh` helpers are optional; on Windows, use `search`, `preview`, `fetch` and `verify` through the main CLI.

Linux stays compatible as a secondary platform. On Ubuntu/Debian, install `python3`, `python3-venv`, `ffmpeg` and `curl`, plus Node 22+, and use `scripts/install.sh` as on macOS.

`doctor` lists executables and transport; it does not certify login, access to each site or live extraction. `doctor --live` runs remote searches explicitly and may consume quota of the configured libraries.

### Browser / Instagram

Use first the authorized browser already connected to the agent. If the user pointed to a logged-in Chrome, select that Chrome in the plugin and open the Reel there; do not silently switch to a built-in browser without login.

An alternative with the official Playwright extension already installed in Chrome:

```sh
bash scripts/playwright.sh -s=getbrolls-instagram attach --extension=chrome
bash scripts/playwright.sh -s=getbrolls-instagram tab-list
bash scripts/playwright.sh -s=getbrolls-instagram tab-select OBSERVED_INDEX
```

On Windows PowerShell, use the same arguments through the native launcher:

```powershell
& .\scripts\playwright.ps1 -s=getbrolls-instagram attach --extension=chrome
& .\scripts\playwright.ps1 -s=getbrolls-instagram tab-list
& .\scripts\playwright.ps1 -s=getbrolls-instagram tab-select OBSERVED_INDEX
```

The Playwright extension and the agent's browser plugin are different integrations. Use whichever is available; do not try to connect one tool's extension with the other's CLI. Installing the CLI does not install extensions nor import cookies. See the [official extension documentation](https://github.com/microsoft/playwright/blob/main/packages/extension/README.md) when you need to set up this alternative.

Without an existing browser, create a session of your own:

```sh
bash scripts/playwright.sh -s=getbrolls-instagram open https://www.instagram.com/ --headed
```

If the browser is missing, run `bash scripts/playwright.sh install-browser chrome` on macOS or `& .\scripts\playwright.ps1 install-browser chrome` on Windows, as in the CLI's `--help`. Login happens in that session and depends on the user's account. Never distribute someone else's profiles, cookies or sessions.

The complete method is in the [Instagram through the browser](#instagram--browserplaywright-two-streams-and-mp4) section: browser → video/audio streams → private configs → curl → FFmpeg → ffprobe. The pair script does not replace the capture step operated by the agent.

Installation references: [yt-dlp/EJS](https://github.com/yt-dlp/yt-dlp/wiki/EJS), [Playwright CLI](https://github.com/microsoft/playwright-cli). No libraries of these tools are distributed with the skill; the installer fetches the official distributions.

### Configuration

Copying `.env.example` to `.env` is optional (`cp .env.example .env` on macOS; `Copy-Item .env.example .env` in PowerShell). The `.env` belongs to the skill root, regardless of the current folder. The process environment prevails. `--env-file` is an option of the parser's root and comes before the subcommand: `python3 scripts/gb.py --env-file PATH <subcommand> …`. Never distribute `.env`, cookies, CDN configs or browser profiles.

#### Explicit tool paths

Four optional variables pin where each tool is, useful when there is more than one installation on the machine, when the agent's `PATH` differs from yours or when the venv lives outside the skill folder. They apply through the process environment, the skill's `.env` or `python3 scripts/gb.py --env-file PATH <subcommand> …`, like the other `GB_*`.

| Variable | Pins | Default discovery when absent |
|---|---|---|
| `GB_YTDLP_PATH` | The yt-dlp executable | `.venv/Scripts/yt-dlp.exe`, `.venv/Scripts/yt-dlp`, `.venv/bin/yt-dlp` and then the `PATH` |
| `GB_VENV_PATH` | The `.venv` folder used to locate yt-dlp | `.venv/` at the skill root |
| `GB_FFMPEG_PATH` | The FFmpeg executable | `ffmpeg` on the `PATH` |
| `GB_FFPROBE_PATH` | The ffprobe executable | `ffprobe` on the `PATH` |

Precedence: the explicit variable beats discovery. Absent or empty, the behaviour is exactly the previous one. The value is resolved to an absolute path before any validation, so a relative pin does not change meaning with the current folder. Set and pointing to a nonexistent path, to something that is not an executable file, without execute permission or — in the case of `GB_VENV_PATH` — that is not a directory, the command fails naming the variable and the path, instead of silently falling back to discovery. `GB_VENV_PATH` pointing to a venv **without** yt-dlp also fails naming the variable, the folder and the layouts it looked in: the pin is a promise, not a suggestion, and there is no silent fallback to the `PATH`. `doctor` lists the active pins in `tool_paths`, one line per variable, shows `{}` when none is set and publishes in `resolved` the absolute executable actually used per tool. An invalid pin does not bring `doctor` down: it appears in `summary.missing` with the error message, so the diagnosis stays readable. There is no variable for the Python interpreter: the skill does not re-invoke Python anywhere.

```sh
GB_FFMPEG_PATH=/opt/homebrew/bin/ffmpeg python3 scripts/gb.py doctor
```

#### Brief and rules outside the project folder

`GB_BRIEF_FILE` and `GB_RULES_FILE` can point **anywhere** on the machine — outside the project and outside the skill folder: a notes vault, a client repository, a synced folder. A relative path is resolved from the current folder, and `~` is expanded. Like any `GB_*`, they apply through the process environment, the skill's `.env` or `--env-file`.

`init-brief` writes exactly to the file `brief` will read, `GB_BRIEF_FILE` included, and **creates the missing parent folders**: `GB_BRIEF_FILE=~/clients/acme/briefs/reel-01.md python3 scripts/gb.py init-brief --project .` works even if `~/clients/acme/briefs/` does not exist yet.

`GB_RULES_FILE` is something else: it is not the project's RULES.md, it is an **intermediate layer** between the global RULES.md (`~/.getbrolls/RULES.md`) and the project's, and it comes from outside the project — that is why the responsibility fields (who signs, the declaration) are dropped from it, with a warning. It must exist: pointing to a nonexistent file, the command fails naming the variable. `init-rules` always writes the project folder's `RULES.md` (creating the missing parent folders), never the `GB_RULES_FILE` file — to prepare that layer, copy `docs/RULES.md` there by hand and edit the ```json block.

### Codex and Claude Code

Use the official repository [kovr33k/scenequarry](https://github.com/kovr33k/scenequarry): `git clone https://github.com/kovr33k/scenequarry.git`. Clone or copy the complete skill folder to **one** of the destinations below. Choose a personal or a per-project installation to avoid duplicates with the same name. Exclude `.venv/`, `.tools/`, `__pycache__/`, projects and private files when copying a development tree. Run the installer at the final destination; do not move a venv between folders:

| Agent | Personal | Project | Invocation |
|---|---|---|---|
| Codex | `~/.agents/skills/scenequarry/` | `.agents/skills/scenequarry/` | `$scenequarry` |
| Claude Code | `~/.claude/skills/scenequarry/` | `.claude/skills/scenequarry/` | `/scenequarry` |

Preserve previous copies before replacing them. Open a new session to verify discovery. Use absolute paths when running from another folder:

```sh
python3 "$GB_SKILL_DIR/scripts/gb.py" doctor
python3 "$GB_SKILL_DIR/scripts/gb.py" search --provider youtube --query "NASA Artemis" --limit 3 --project "$GB_PROJECT"
```

Set `GB_SKILL_DIR` and `GB_PROJECT` to the real paths. The project lock uses each system's native mechanism (`flock` on macOS/Linux and `msvcrt` on Windows). The main CLI works without Bash; Bash is limited to the optional YouTube helpers.

### Verification and update

After installing, confirm `yt-dlp` and `playwright-cli` in `doctor`. For the local Playwright CLI, run `bash scripts/playwright.sh --version` on macOS or `& .\scripts\playwright.ps1 --version` on Windows. A positive status indicates availability, not that every URL will be accessible.

The reference set is yt-dlp 2026.10.26, EJS 0.8.0, curl-cffi 0.17.0 and Playwright CLI 0.1.23. `requirements.txt` also pins the transitive Python dependencies of the reviewed set; installation and the Windows CI validate those pins. `package.json` and `package-lock.json` record the npm set; the installer copies those manifests into `.tools/` and runs `npm ci --ignore-scripts`. No library is included in the repository. The Python, Node, FFmpeg and curl executables are still installed by the user.

Dependency updates must come in through a PR, with a complete installation and tests; Dependabot is configured to propose those changes weekly. Preserve private configuration before updating the skill and repeat a trial of the route you use if the dependencies change. If you customized `.tools/node_modules`, `npm ci` will replace that tree with the version recorded in the lockfile; keep your own tools outside the skill's managed folder.

If `--check` fails, install the executable/version it points to. If extraction fails, first confirm that the URL opens in the authorized browser; check installation, session and the post's availability. Do not ask for a YouTube key. For an expired Instagram CDN URL, recapture both channels and follow the recovery guide. The documented real tests are in [Quality and evidence](QUALITY.md).

## Compatibility

- Python 3.11+, FFmpeg/ffprobe; yt-dlp[default]/EJS and a JS runtime for social sources. Browser/Playwright and curl in the Instagram process.
- The Storyboard uses a modern browser with JavaScript, Blob and localStorage. If local storage fails, export the JSON before closing.
- Preview paths are relative: share the whole `brolls/`.
- The CLI preserves the v1 manifest schema and adds `project_id`, preview and review metadata. The review export uses `templateVersion: 2`.
- Artifacts from the earlier prototype have no source/range signature; they cannot be imported. Regenerate the storyboard with `review`.
- `--shot` allows multiple inserts from the same source; without it, resolution deduplicates by source.
- The YouTube utilities and the Instagram collector are part of the same `scripts/getbrolls/` core. Review uses GIF/images, without an embedded remote player.
- A trusted local project, serial use. Simultaneous commands on the same project are refused. There is no multi-user collaboration; remote evidence per source is in QUALITY.

Version 2.3: asset_type/image, RULES and the per-project reference library. APIs search videos; images and screenshots come in through a local file. Rules use JSON embedded in Markdown; no external YAML parser is needed.

2.3.1 centralizes the signature including the preview's scope and context files. Regenerate the storyboard from earlier versions and ask for a new review; old JSON may be refused as outdated. The local lock has a native backend for macOS, Windows and Linux.

### Agents — revision 2.3.2

Entry in the Agent Skills standard (`name`, `description`, `license`, `metadata`). The vault's operational metadata live in `metadata`, without fields of their own at the top level of SKILL.md. The other documents keep their operational frontmatter.

Codex and Claude Code use the same folder, with destinations and invocations described in GUIDE.md. `agents/openai.yaml` is optional and Codex-specific. `CLAUDE.md` and `GEMINI.md` at the root only route to SKILL.md (operation) and AGENTS.md (maintenance), covering context discovery for Claude Code and Gemini CLI without duplicating instructions. There is no dependency on hooks, MCP, pre-approved permissions or Claude-only interpolation syntax. Structural validation is not the same as a discovery test in a native session of each product.

### Claude Code plugin — 2.3.6

Since 2.3.6, the repository is also a Claude Code plugin marketplace (`.claude-plugin/plugin.json` and `.claude-plugin/marketplace.json`). Installation uses two commands in the Claude Code session:

```text
/plugin marketplace add kovr33k/scenequarry
/plugin install scenequarry@kovr33k
```

In the first session, run `/scenequarry-setup`: the command in `commands/scenequarry-setup.md` runs `scripts/install.sh --check`, the system's complete installer and `doctor` from the plugin root, and returns the verdict in one line. The skill is triggered by the request's context; the explicit form is `/scenequarry:scenequarry`.

The plugin's skill lives in `skills/scenequarry/SKILL.md` and references files through `${CLAUDE_PLUGIN_ROOT}`, the installed plugin's root — a versioned cache directory (`~/.claude/plugins/cache/kovr33k/scenequarry/<version>/`). Run the installer and `doctor` through that folder's absolute path, from any cwd. The dependencies live in `.venv/` and `.tools/` inside the plugin folder: repeat the installer after each `/plugin update` or reinstall, and prefer environment variables or a `.env` outside the managed folder for the optional keys, pointed to at the parser's root: `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gb.py" --env-file PATH <subcommand> …`. The clone-as-skill flow stays supported without changes for Codex and manual installations, with the root SKILL.md as the canonical source.

#### Permissions (optional)

If you do not want to confirm each CLI run, record a permission of your own with `/permissions` in the Claude Code session:

```text
/permissions
Allow → Bash
python3 */gb.py *
```

It is the user's choice, not a requirement of the skill: without it, each command is only confirmed at the time. The rule applies to the plugin's CLI in any folder; do not grant a broad shell permission.

### Migration to 2.3.5

Preserve `.env`, projects, originals and `.getbrolls-sources/`. Update the skill folder and repeat your system's installer to apply the recorded dependency set. Generate the Storyboard again with `review`, check the decisions and export a new JSON. The importer now checks `reviewEpoch`: a JSON without that field or based on a replaced decision is refused, even if the video and range are the same. That also prevents reimporting the same JSON after its first import; export again from the updated Storyboard. No item is saved when the batch contains an obsolete decision. The `--by` attribution stays human and does not authenticate the reviewer.

The HTTP transport of APIs and libraries connects directly to the validated public IPs, keeping the normal validation of the HTTPS certificate and hostname. Redirects stay blocked. Proxies configured automatically in the environment or system are not used by this transport; corporate networks that require a proxy need an authorized direct connection. This does not configure or change the external transports of yt-dlp, curl or the browser.

### Migration to 2.3.4

The remote preview can now acquire a clip and keep `local_start_s` next to the source's hash. The signature includes that offset. Preserve the project and the old decisions as history, generate a new preview/review and ask for a new decision when the earlier review is refused for an outdated signature. Do not edit hashes/signatures to force an old approval.

Projects that already had a local file keep using that file. Preserve the paths of the originals and `.getbrolls-sources/` to regenerate previews; sharing only `brolls/` lets someone view the storyboard, not continue the whole edit on another computer.

The platforms tried in 2.3.4 stay recorded in QUALITY. The validation maintained today uses a single Windows job with Python 3.14.4, including tests, lint and types; the configuration is in `.github/workflows/test.yml`. Windows uses the PowerShell installer, the `.venv\Scripts` layout and the native lock; the optional Bash helpers are not part of the main path on that system. Each update must pass its own PR's check before the merge. The dependency versions tried are in the [Installation](#installation) section.

## Editorial flow

B-roll collection driven by the edit contract. It confirms in the browser before downloading; it never authors video.

### Flow
> **Literal first.** The default material is real footage, a screenshot or an image of the fact, the person, the product, the news or the screen the narration cites. Stock libraries (Pexels/Pixabay) come in **only when the user explicitly asks for stock** — never as automatic filler for a beat without a literal source. Responsibility for the material's usage conditions lies with whoever produces the video; the skill answers for fidelity/literalness and for the origin record of each asset, made by `permit` and by the provenance written to the ledger.
>
> **Editorial target: 8+ literal clips per script when the content allows.** If the obvious beats do not reach 8, widen: more companies/people cited, newscast coverage of the same fact, a named product, a real trading floor/market or extra segments from the same strong source. Prefer 1080p when available and confirm with ffprobe; do not upscale to simulate quality.
1. **plan** — from the beats of `BRIEF.md` (it replaced `clips[].bloco_roteiro` in 2.4) or from the script's narration, derive N visual beats (query in English). Prefer the **named literal entity** (the person/product/logo of what the line cites: Sam Altman, OpenAI, SoftBank, Codex…) — that is where YouTube gives real, clean material. Abstract beats (back-office, "dev", "automation") fall into tutorial/vlog/stock/drawing; use at most one demo of a real product (e.g.: an ERP dashboard) or leave it on the talent's face.
2. **search** — a candidate registered in the project, without downloading: `python3 scripts/gb.py search --project <PROJECT> --query "<query>" --intent literal`. Add `--shot <beat.id>` to link each candidate to the `BRIEF.md` beat right away (same semantics as `resolve --shot`: the beat becomes the id's suffix). To probe a query without dirtying the project's counts, use `--dry-run`: the source answers, the list comes out, and nothing is written.
3. **confirm** — preview by **contact sheet** (not a loose frame): `python3 scripts/gb.py preview --project <PROJECT> --candidate <ID> --start <START> --end <END> --narration "<line>" --reason "<reason>"` samples evenly spaced frames in a numbered grid to read motion, sequence and overlays before downloading. **Gate: the user or reviewer approves before the final cut** (`review`/`import-review` or `approve --channel chat`).
4. **download** — a 1080p trimmed segment, after approval and `permit`: `python3 scripts/gb.py fetch --project <PROJECT> --candidate <ID>`.
5. **verify** — `python3 scripts/gb.py verify --project <PROJECT>` (ffprobe table + size).
6. **deliver** — `python3 scripts/gb.py deliver --project <PROJECT>` organizes what was already collected into `entrega/`, one folder per beat (`NN-<beat.id>-<target slug>`) with the `.mp4`, the contact sheet and an `ORIGEM.md` (source, author, range, rights, sha256), plus an `entrega/README.md` with the table of everything. Approved human graphics with explicit timing and resolved material come out in `entrega/graphics/<scene>/<occurrence>/<version>/`: an independent Full HD H.264 clip, `timing.json` (project/scene/occurrence/version/parent and content/video hashes), editable sources, `public/fonts/` with the real license when the Remotion runtime froze the fonts, raw refs only when `raw_redistribution` is `permitted`, and `separately-held.json` for what stays outside the package. The local recut is `python rerender.py --browser-executable <prepared browser>` (props as an object, paths relative to the package). Remotion packages carry `package.json`/`package-lock.json` at the package root: run `npm ci --ignore-scripts` there, or create a `node_modules` junction/symlink to an already installed 4.0.534 tree, so `inputs/render.mjs` and `source/*.jsx` resolve `@remotion/*` in `./node_modules`. `python rerender.py --check` validates paths, object props, the browser path, `--held-ref` and the versions in each `node_modules/<package>/package.json` against the pins of the root `package.json` (Remotion 4.0.534, React/dom 19.3.0, `@fontsource/ibm-plex-sans` 5.3.0); the existence of a `node_modules/@remotion/bundler` directory is not enough. `--check` does not run the worker or the browser, nor does it prove visual acceptance. `restricted` raw refs require `--held-ref ref=<file>` with the recorded sha256; an acknowledgement without those bytes is not enough. That also applies to frozen copies in `public/audio/`: effect bytes with restricted/unknown `raw_redistribution` do not enter the package; a `--held-ref` of the original rebuilds each frozen cue destination that references those bytes in temporary media and does not write those bytes to the package. `--check` names each missing cue and refuses success with an acknowledgement alone. The package is **not** self-contained; a synthetic `test-worker` that rerenders is not a Remotion renderer success. Repeating an intact package reuses the files written for that version when identity/content/video and hashes stay valid, and does not rewrite them just because the generator changed. The folder is derived and regenerable: `verify` redoes it on its own when it finishes, `brolls/` stays the truth and nothing there is deleted or renamed. Files come in by **hardlink** (symlink and then copy, when the system does not allow it), so they do not take disk space twice — but a hardlink is the *same* file under another name: **editing in `entrega/` is editing the original**. Graphics come in as an **independent copy** (never a hardlink). That is why delivered media is born read-only, and the `README.md` and each `ORIGEM.md` say so. To receive independent, editable copies of the clips, run with `GB_DELIVERY_COPY=1`. Running again is safe: nothing changes, the date of the graphics' `ORIGEM.md` stays that of the approval, orphan links disappear, and what you created inside `entrega/` is preserved and listed in `kept`. A delivered file you edited is not overwritten — the command finishes the rest and fails at the end naming every conflict. `--dry-run` shows the plan without writing anything (neither in the folder nor in the manifest) and reports the method as `planned`.

### News images (headline/data)
- **Complete screenshot route** (capture, register, review) in [`references/providers.md`](../references/providers.md).
- **A site screenshot must become a verifiable local file.** Use the authorized browser's capture, check the file visually and import it with the real URL, headline, author and date. If the integration only returns an internal identifier without an accessible path, record the limitation instead of promising the asset.
- **Prefer news on VIDEO**: real coverage (Reuters/CNBC/Bloomberg) on YouTube through the same flow (it becomes an mp4 in the project).
- **Static** = deliver a **list of links + what to highlight** in a `BROLL-MAP.md`, for the human to screenshot. Some sites (PYMNTS) fall into Cloudflare; Benzinga opens normally.

### Engine
Engine: `yt-dlp` + FFmpeg through the CLI (`scripts/gb.py`). Page captures use the authorized browser integration or the system's Playwright launcher. The `.sh` helpers that existed before the unified CLI stay available only as standalone utilities — see [Appendix — legacy utilities](#appendix--legacy-utilities).

### Output
`<PROJECT>/brolls/NN_entity_context.mp4`. Record it in the ledger (`step: scenequarry`, outputs = downloaded files).

### Editorial measurement of this flow

If the question is "is this flow really finding a literal source?", the answer does not come from the test suite: it comes from the **blind tests** in [eval/README.md](../eval/README.md). An executor agent receives only the script, runs `search` → `preview` → `review` and stops at the human review; another agent (or the human) scores each beat by the rubric — literal reach, the asset's literalness, preview quality and discipline (no unrequested stock, nothing approved on its own). The reports live in `eval/runs/`, and the `/scenequarry-eval` command runs one corpus case end to end.

## Project state and progress

`status` answers "where are we?" for a project, without changing anything. It reads what is already written — manifest, candidates, decisions and journal — and returns a count and a list of IDs per stage: candidates found, previews generated, pending/approved/rejected decisions, items with `permit` recorded, items delivered and items verified.

```sh
python3 scripts/gb.py status --project /path/my-video
```

The JSON follows the other commands' convention and carries, as in `doctor`, a `summary` object in front: `line` (one sentence with the counts), `stages` (label, count and IDs of each stage) and `next` (the flow's real next step). Below it come `counts`, `stages`, `items` (a summary per candidate: state, approval, rights, preview and final file), `references`, `review_page` and `journal` (recorded events, the last event and whether a write was recovered).

`status` is read-only: it does not write the manifest, candidates, previews, clips or events, and it does not create the `brolls/` tree — on a nonexistent project it answers "Project not found at …; no file was created." without writing anything. The only file touched in an existing project is the audit's `brolls/diagnostics.jsonl`. It also **does not take the project's exclusive lock**: it can run while a long `fetch` is in progress, without waiting or failing. An offline regression compares the content and mtime of every project file before and after the run.

Error messages from `yt-dlp`, `curl`, `ffmpeg`/`ffprobe` and HTTP now carry the exit/HTTP code and the last lines of stderr/the response body (always redacted: no signed URL, key or token) instead of a generic sentence — use that excerpt to diagnose before repeating the command. An internal bug (not a data/network problem) comes out with `error_code: "INTERNAL_ERROR"` and the message asks to report `brolls/diagnostics.jsonl`, where the `type`, `repr` and traceback (also redacted) of that run are kept; any unhandled exception in the CLI also becomes that same JSON envelope, never a raw traceback in the terminal. A project lock that stays busy past the wait and a yt-dlp time limit come out with `error_code: "IO_ERROR"`: they are environment conditions, not invalid data.

Because it only reads, `status` never completes an interrupted write: when `.pending-transaction.json` exists, it reports `journal.recovered_write: "pending"`, warns in the summary line and leaves the pending write to the next write command. For the same reason it does not apply `sync_formats`: if the editorial rules started targeting another format, the report carries `format_pending` (total and per item) and `next` warns how many approvals the next command will invalidate. An unreadable `RULES.md` becomes `rules_error` instead of a failure, and a corrupted `events.jsonl` or `references.json` degrade to a count with `error`, preserving the files.

### The `summary` field convention

Workflow commands (`search`, `resolve`, `preview`, `review`, `import-review`, `permit`, `fetch`, and `verify`) add a `summary` field to their JSON output, in English. The summary states the action, object, and result. This is an additive field: existing JSON keys and types remain unchanged. Use this line to explain the completed action and `status` for the complete collection state.

## Scenario beats and dossier videos

A scenario that already passed the GeoSpoiler pipeline arrives as an approved `beats.json` (`"format": 1`). Import it instead of asking for the narration in the brief interview:

```sh
python scripts/gb.py import-beats --beats <path/to/beats.json> --project <project> --dry-run
python scripts/gb.py import-beats --beats <path/to/beats.json> --project <project>
python scripts/gb.py import-beats --beats <path/to/beats.json> --minutes 3 --project <project>
python scripts/gb.py import-beats --beats <path/to/beats.json> --from b010 --to b024 --project <project>
```

`import-beats` reads the beat file and never changes it. Each imported beat keeps its id, its exact text as `narration`, its chapter, the conclusion ids its claims cite and the text hash. New beats start with `route: pending`, a pending target and the sources YouTube, Commons, Archive.org, DVIDS, LoC and UN Web TV. A re-import keeps every field the agent authored in BRIEF.md (target, route, route reason, queries, notes, sources). A beat whose text changed is flagged for a visual re-check; a beat missing from the beat file is blocked instead of deleted, so its candidates and decisions stay on record. `--minutes` keeps the beats whose estimated narration end fits in that many minutes at `--wpm` words per minute (default 148); `--dry-run` reports the selection without writing. Then set `route`, `route_reason` and `target` per beat with the [visual routes rubric](../references/visual-routes.md) and run `brief --validate`.

For footage beats, list the videos the scenario's dossier already cites before any catalog search:

```sh
python scripts/gb.py dossier-videos --project <project>
python scripts/gb.py dossier-videos --beat b014 --beat b015 --project <project>
python scripts/gb.py dossier-videos --search "dam gates" --limit 10 --project <project>
```

`dossier-videos` only reads. By default it uses the beat file BRIEF.md was imported from and the dossier snapshot found next to it; `--beats` and `--dossier` override both. It follows each beat to the dossier conclusions its claims cite and returns the videos named there as evidence (YouTube, Instagram, TikTok, Telegram, X, Vimeo, Rutube or direct media links), the timecodes written beside them, and ready `resolve`/`preview` commands.

The research case named in the dossier header supplies the **topic pool**: every video the case collected, with transcripts, under `GB_RESEARCHER_ROOT/cases/<case>/materials` (`--materials` overrides; set `GB_RESEARCHER_ROOT` in `.env` or the process environment). Without it, cited videos still list and `summary.topic_pool_unavailable` says what to set. `--search` matches titles and transcripts and returns time-coded passages; `--limit` bounds the listed topic videos or hits (default 20).

A dossier or transcript timecode is a researcher's note, not an inspected interval. Resolve the video, confirm the moment with `inspect` and `preview`, and present it like any other candidate.

### Voice timing from Voiceover

```powershell
python scripts/gb.py voice-timing --project <project>
python scripts/gb.py voice-timing --beat b014 --project <project>
python scripts/gb.py graphics-assign ... --timing explicit --voice-beat b014 --project <project>
```

Voiceover owns the episode's word timings and writes them to `<episode>/voice/voice.json`. `voice-timing` only reads that file (default: the `voice/` folder next to the beat file BRIEF.md was imported from; `--voice` overrides) and returns, per BRIEF beat, its window on the narration clock (`start_s`/`end_s`, the episode's voice layout) and word times on the same clock. A take made from older beat text (a different `text_sha256`) is `stale` and gives no timing; an unvoiced beat is `not_voiced`; a take Voiceover's check flagged is listed so you listen before relying on its word times. `graphics-assign --timing explicit --voice-beat <id>` takes `--start/--end` from that beat; use the word times for timeline milestones (`at_s`) or a tighter explicit interval. Inworld narration analysis (`narration-match`) remains for projects without Voiceover.

## Sources and transports

| Source | Discovery | Acquisition |
|---|---|---|
| YouTube | ytsearch without a key | yt-dlp, range through FFmpeg |
| Instagram | browser/URL | the browser captures video+audio; pair collector included; yt-dlp as another route |
| TikTok | browser/full URL | yt-dlp |
| Pexels | API, PEXELS_API_KEY | HTTPS and original cache for preview |
| Pixabay | API, PIXABAY_API_KEY; 24 h cache | HTTPS and original cache for preview |
| Commons / NASA | APIs without a key; image and video | HTTPS |
| Archive.org | Public search and item/file metadata | Selected public file via HTTPS; restrictions remain explicit |
| Local | resolve --file | local file |

Single flow: discover → obtain working media/show the sequence → human review → final cut → verify. A preview is not an approval. `--reference-only` is an explicit option not to acquire media. See the source's guide; Instagram starts in the [Instagram through the browser](#instagram--browserplaywright-two-streams-and-mp4) section.

`providers` declares the implemented transport/capabilities and configuration, not a guarantee of universal access. `auto` follows the rules' source order and the intent. Prefer literal entities when the script cites a person/product/fact.

## Language and moment inspection inside the video

Choose the language for each video according to the original speech and the available tracks. The language of the script or of the catalog search can be different; `search --language` does not set the language of `inspect` automatically. Write the query in the language of the desired track and pass it explicitly:

```sh
python scripts/gb.py inspect --candidate ID --query "eclipse parcial" --language es --project PROJECT
python scripts/gb.py inspect --candidate ID --query "оранжевое небо" --language ru --project PROJECT
python scripts/gb.py inspect --candidate ID --query "північний Київ" --language uk --project PROJECT
```

`--url URL` can replace `--candidate ID`. Regional codes such as `es-419`, `ru-RU`, `uk-UA`, `pt-BR` and `en-US` are accepted. A code selects a suitable track of that language; region codes and the `-orig` suffix are considered. Short proper names do not determine the language safely. Tokenization preserves Cyrillic letters, including `й`, `ї` and `ё`, while keeping the normalization of Latin accents.

On the yt-dlp route, the metadata come first; a private JSON is reused to obtain only the selected tracks, without another page extraction or a video download. Prefer a suitable authored caption, then an original automatic one. Without `--language`, the declared original language has priority; only when it is unknown do the existing PT/EN alternatives or a single sample track come in. An explicit request can obtain that language's track and the original, with at most three track attempts in total. An original authored caption without text allows a single fallback attempt at the original automatic one. The hundreds of announced translations are not downloaded. If there are several `*-orig` tracks, use the declared audio language; without that information, keep the original unknown.

`subtitle_langs` lists the announced tracks; `obtained_subtitle_langs` lists the ones that really gave text. `subtitle_tracks` records `language`, `kind` (`manual`/`automatic`), `is_original` (or `null`), `status` (`obtained`/`empty`/`unavailable`) and `cue_count`. Failures and the absence of the requested language appear in `warnings`; text in another language does not prove the subject is absent. `original_lang` and `query_language` preserve the distinction between source and query. The caption routes of Archive.org/LoC and the UN transcripts stay their own; an unknown language stays `und`, without translation, a paid model or additional audio recognition.

Each caption window carries `language`, `subtitle_kind` and `is_original`. The CLI scores every track before choosing one representation of equal ranges; on a tie, it prefers the query's language and the original/authored provenance. Chapters, timestamps and evenly spaced points stay available when there is no useful text. `preview --scan` asks only for the duration metadata on this route, without obtaining captions. A textual match guides the next `preview`: open the contact sheet or the real media to confirm what appears before the human review and the rights.

The caption flags follow the [official yt-dlp documentation](https://github.com/yt-dlp/yt-dlp#subtitle-options): authored and automatic captions are distinct options; the language selection is restricted to the chosen codes.

## Provider — YouTube

Engine: yt-dlp + FFmpeg, **without an API key**. `search --provider youtube` uses ytsearch. `resolve --url` accepts a video/shorts URL; `preview` obtains the range and generates a GIF/contact sheet, keeping the approval pending. `fetch` publishes the reviewed bytes after the human decision and the record of the project's conditions. Channel, video id and the chosen range stay on the candidate. `inspect` reads chapters and captions when yt-dlp delivers them. If the page reports an availability other than public, an age limit or a live broadcast, that goes into `limitations`; a missing field stays unknown. `--media image` on this provider is refused: YouTube does no photo search.

Flow: `search --provider youtube --query "..."` → `preview --candidate ID --start ... --end ...` → `fetch --candidate ID` → `verify --project ...`. Configure EJS/the runtime as in this guide. If the site requires a session or denies media, report the real error; do not silently switch to a keyed API. The `.sh` scripts in `scripts/getbrolls/tools/youtube/` that use `VIDEO_ID` directly still exist as standalone utilities, outside the ledger/review — see [Appendix — legacy utilities](#appendix--legacy-utilities).

## Provider — Instagram

Main route: **browser/Playwright → video CDN URL + audio CDN URL → curl → FFmpeg → ffprobe**. Read the [Instagram through the browser](#instagram--browserplaywright-two-streams-and-mp4) section and use the collector included in `scripts/getbrolls/instagram_pairs.py`.

The joined MP4 comes in with `resolve --file --source-url --creator --shot`; then preview/review/fetch. The browser captures the streams; the script downloads/joins. It does not require an official Instagram API key. The page may require a session. yt-dlp is also available through the full URL, if it works for that post; a failure of that route does not remove the browser flow.

## Provider — TikTok

It receives the full URL `https://www.tiktok.com/@user/video/ID` and uses yt-dlp's TikTok extractor to obtain the range. `resolve --url`, `preview`, review and `fetch` follow the same flow. No platform API key.

The installer includes pinned `curl-cffi` and its dependencies for yt-dlp's TikTok web transport. A working authenticated browser does not establish that a separate yt-dlp process has the required transport or access. On extraction failure, confirm the installed dependencies before attributing the failure to the post; keep unavailable/session/rate-limit outcomes explicit. No browser cookies are exported by this route.

Find the URL through the browser; no global TikTok keyword search is implemented. Shortened links must be opened in the browser to obtain the canonical URL. The extractor's existence does not guarantee access to every video; test the real URL and record any session requirement/unavailability. See [Quality and evidence](QUALITY.md) for this version's evidence.

Since 2.4.0, `resolve --url` of a TikTok post makes **one** metadata request to yt-dlp (`--dump-single-json --skip-download`) and already writes `title`, `creator.name`, `creator.handle` (the `@user`) and `media.duration_s`. Before that the candidate came in as `TikTok · <id>` with null authorship and duration, and checkpoint C2 — "title, channel, duration" — had nothing to list. The request is optional by construction: if the page refuses (private post, blocked region, 429), the candidate is registered all the same, with the fields empty and a warning in the diagnosis.

**How to find a profile's recent posts.** The public grid of `tiktok.com/@user` does not work for a visitor: it loads through JavaScript behind a session check, and a logged-out visitor gets an empty page or a challenge. The route that works without a session is the embed page — `https://www.tiktok.com/embed/@user` —, which lists the profile's recent posts with each one's id in the HTML. Open that page in the browser, collect the ids of interest and build each one's canonical URL (`https://www.tiktok.com/@user/video/<id>`) to pass to `resolve --url`. The usual still holds: the embed page is a starting point to find the address, not a usage authorization — the post's conditions go through `permit`, as with any other source.

## Browser attempts and archive locators

Instagram, TikTok, `un_avlibrary` and `destockd` use agent-operated browser discovery. Save the fragment's `search-plan` first, with its catalog allowed in `BRIEF.md`. Reserve **before** the external query or profile/card browsing:

```sh
python scripts/gb.py search-browser --shot opening --query "factory" --language en --media video --project PROJECT
```

The returned `attempt.id` identifies a durable reservation, not a completed search. The agent performs the actual search in the available authorized browser, then records the observed outcome:

```sh
python scripts/gb.py search-import --shot opening --attempt ATTEMPT_ID --outcome results --results public-results.json --assessment "Observed cards reviewed for this fragment" --coverage incomplete --project PROJECT
python scripts/gb.py search-import --shot opening --attempt ATTEMPT_ID --outcome empty --assessment "The actual search returned no results" --project PROJECT
python scripts/gb.py search-import --shot opening --attempt ATTEMPT_ID --outcome access-failure --assessment "The page requires an authorized session" --project PROJECT
```

Choose one outcome. An access failure has no coverage verdict and does not establish absent footage. Reservation spends one of the existing three queries per catalog/pass. Language changes and normalized replay do not create extra allowance. Restart preserves uncertain attempts; complete their known outcome, or use `search-assess` to explain an interruption before continuing. Importing the identical outcome is idempotent; rewriting a completed outcome is refused. Both commands support `--dry-run`, preserving manifest and event history. They do not execute browser searches or call website APIs.

`public-results.json` is an array of 1–50 observed rows (maximum 512 KiB). Each row uses `url`, with optional public `title`, `creator`, `account`, `date`, `description`, `language` and `poster_url`. UN also accepts `asset_id` without a URL. Locator rows additionally accept `preview_url` (an observed public media file), `request_url`, `shotlist`, `shotlist_url`, and `source_interval` with original-film `start_s`/`end_s`. Destockd can retain observed `film_title`, `archive_url` and `archive_file`. Include only observed values; omit unknown fields. Signed transport URLs, credentials, cookies, blob URLs and unrecognized fields are refused.

```json
[
  {
    "url": "https://destockd.com/#/shot/SYMPHONY%20IN%20F/shot_080",
    "film_title": "SYMPHONY IN F",
    "archive_url": "https://archive.org/details/fc-fc-4355_HD_2Mbps",
    "preview_url": "https://clips.destockd.com/clips/SYMPHONY%20IN%20F/shot_080.mp4"
  }
]
```

This dated example records an observed card; its original-film interval was not shown. Shot numbers, film keys and preview duration are not timing evidence. Imported social posts retain their canonical identity and observed caption/account context. Instagram stream pairs stay in the existing private capture/collector route; TikTok short links need browser resolution to the complete post URL before import. Global social keyword APIs remain unimplemented.

**UN Audiovisual Library.** `resolve --url CARD_URL` or `resolve --un-asset-id d2313786` registers an archive reference without a search request. UNifeed asset IDs use this same provider. `license_required` remains visible; the archive is not automatically public domain. A player or blob reference alone supplies no downloadable editing original.

For a known UN or Destockd card, `resolve --locator-metadata observed-card.json` imports one observed public metadata object using the same fields and validation as `search-import`. Its URL/Asset ID must match the selected card. This direct import does not reserve or claim a browser search, consume a query, or replace changed metadata on an existing candidate. Use another fragment record for changed context. Cookies, signed transport URLs and blob URLs remain forbidden in that JSON.

For an actually available UN player, `preview_url` may equal its canonical asset card. `inspect` and `preview` then use yt-dlp on that public card; extracted transport details stay private. This supports the observed Kaltura sample, not every historical player. Failure remains an explicit access limitation. Direct public MP4/WebM/MOV/M4V previews retain their HTTPS-file route. Both player and file previews remain viewing references, deferred from the suitable-option target and blocked from final acquisition as editing originals.

```sh
python scripts/gb.py resolve --un-asset-id d2313786 --locator-metadata observed-card.json --shot opening --project PROJECT
```

The metadata object uses the observed `asset_id`, title/date/description, optional script/shotlist reference and request link, with `preview_url` set to the canonical card only after confirming its player. Keep unavailable original timing and authorship unknown. Supplied originals continue to use the separate command below:

```sh
python scripts/gb.py resolve --file SUPPLIED_ORIGINAL --original-for LOCATOR_ID --original-conditions "Recorded supplied-file conditions" --project PROJECT
```

The new candidate retains the locator, observed original interval and conditions. These conditions do not grant rights. The command does not send a footage request, accept terms, pay fees or make a licensing declaration.

**Destockd.** The website and complete `#/shot/<film>/<shot>` link are supported. Only the website UI is used for discovery; the CLI does not call the undocumented `/api/` route. When the page supplies an Archive.org original, use its actual item/file:

```sh
python scripts/gb.py resolve --url ARCHIVE_ITEM_URL --archive-file ACTUAL_FILE --original-for LOCATOR_ID --project PROJECT
```

The observed source-film link/file must match. A supplied local original is another explicit route. Destockd shot identity and Archive item/file identity stay separate. Original times remain provenance; `preview --start/--end` always selects times in the newly acquired representation, without adding the locator's offset again. When the original mapping is unknown, keep it unknown and inspect the source before selecting a cut.

Public locator previews can pass `inspect`, `preview` and Storyboard when a supported media file was actually observed. They remain deferred in the suitable-option count and cannot be fetched as cleared originals. Linked originals use the common viewing/confirmation, human review, rights, fetch and delivery gates. A general public-domain label on a search website does not clear the actual original or third-party inserts.

## Provider — Pexels

PEXELS_API_KEY in the environment. Video API, poster and MP4 variant up to 1080p. The search does not use the one-day cache. It looks up the id again at preview and at fetch, swaps the announced URL and dimensions, and preserves approval and range. `video_pictures[].nr` is a poster frame index, not a second of the video. The candidate is `stock: true` and `match.kind: illustrative`: the visual match is not confirmed and the license is not a usage permission. `--media image` is refused. https://www.pexels.com/api/documentation/

Diagnosis: `python3 scripts/gb.py providers`. A credential failure does not turn on scraping or another account.

## Provider — Pixabay

PIXABAY_API_KEY in the environment. Video search with a 24-hour cache, also on the lookup by id. The chosen variant's thumbnail is a poster; it is not a second of the video. The candidate is `stock: true` and `match.kind: illustrative`. `--media image` is refused. Check license and authorship. https://pixabay.com/api/docs/

Diagnosis: `python3 scripts/gb.py providers`. A credential failure does not turn on scraping or another account.

## Provider — Wikimedia Commons

The public Action API accepts image and video. Search, resolve and refresh ask for `mediatype` in `imageinfo`, together with URL, size and MIME; search and resolve also ask for `extmetadata`. `VIDEO` comes in as video. `BITMAP` and `DRAWING` come in as image. `AUDIO`, office, text, executable and the other declared types stay out, even when the MIME looks like image or video. Without `mediatype`, only a MIME starting with `video/` or `image/` comes in, so `application/ogg` alone does not become video. The recorded MIME stays the API's value. The file name does not choose the type. The search uses one `imageinfo` and chooses the file URL; `thumburl`, even with `time=`, is only a poster and does not prove a server-side cut. The search does not ask for `videoinfo`. The `resolve` of a video records derivatives with `transcodekey` and tracks with `srclang` on that candidate. The preview downloads the original file again and does not copy that detail to the candidate saved by the search. When resolving or refreshing a video, derivatives and timed text come in only if `videoinfo` answers. The `derivatives` list can repeat the original file without `transcodekey`, sometimes only with tracking parameters in the URL: that file stays a single `original`. A row with `transcodekey` is a transcode and keeps that key. A video that is not the original and has no `transcodekey` stays a usable representation, without an invented role. An image in that list stays a poster. TimedMediaHandler publishes each track with `srclang`, `src`, `kind`, `type`, `label` and `dir`. The candidate keeps `srclang` in `commons.timed_text[].lang` and `src` in `url`, plus those fields when they come filled; `lang` and `language` stay accepted as aliases. That is the address of the discovered track: the CLI neither downloads nor reads the VTT and does not invent caption times. If the module is missing, the answer comes empty or the optional metadata come malformed, the original file stays usable and `videoinfo` is `absent` when the query does not answer. Author, license and attribution are those of the file page. An unknown license never becomes public domain. https://commons.wikimedia.org/wiki/Commons:API/MediaWiki and https://www.mediawiki.org/wiki/Extension:TimedMediaHandler/API

Diagnosis: `python3 scripts/gb.py providers`. A credential failure does not turn on scraping or another account.

## Provider — NASA

The public Images API, without a general developer key, resolves image and video by `nasa_id` and by the `/asset/` list. That list publishes the `images-assets.nasa.gov` files over `http://`. `get_json` already swaps `http` for `https` only on that host, without user and without port, when cleaning the JSON, before returning the body and before the public-URL validation. Another host, credential or signed query stays rejected. The search thumbnail is a poster, even when the preview link is already `https://`. The candidate keeps the center, date and third-party authorship in `nasa`; `creator.name` uses the third party when there is one, otherwise the center. Rights stay `unknown` until `permit`. The item's description is not usage evidence. That scheme swap in the transport neither downloads nor decodes the file. https://images.nasa.gov/docs/images.nasa.gov_api_docs.pdf

Diagnosis: `python3 scripts/gb.py providers`. A credential failure does not turn on scraping or another account.

## Providers — LoC, DVIDS, Europeana and NARA

`loc`, `dvids`, `europeana`, and `nara` use the same fragment chains, saved three-query allowance, preview, visual confirmation, Storyboard, human approval, and separate rights/acquisition gates described below. Both images and videos are supported. One search requests one bounded page; the returned items are not complete catalog coverage. Detailed metadata is refreshed for the selected original. Multiple independent resources/digital objects require an explicit `resolve --catalog-file <file-URL-or-NARA-object-ID>`; refresh never substitutes a missing selected file. An explicit representation change for the same original/fragment replaces the saved choice, clears its cached-media/preview references, and invalidates prior review, output and reuse decisions; existing files and events remain preserved. An ordinary resolve/import rerun still cannot silently replace provenance. Search posters are references, not originals. A record with no supported public original remains visible with `acquisition.method: manual` and its access limitation.

| Provider | Access and original selection | Search filters |
|---|---|---|
| `loc` | Public [JSON API](https://www.loc.gov/apis/json-and-yaml/). Item/resource variants preserve page/resource identity, dimensions, item rights and access advisories. Highest reported usable quality is selected; absent geometry stays unknown. Official legacy LoC HTTP identifiers become HTTPS. | `fa` accepts combined facets for format, collection, contributor, place or language (separated with `\|`); `dates=1900/1920`. `--media` adds an online-format facet. |
| `dvids` | `DVIDS_API_KEY`, with optional `DVIDS_CLIENT_SECRET` used as the server `api_key` without a browser Referer, per [API documentation](https://api.dvidshub.net/docs). No upload OAuth scope. Actual image/MP4 files retain asset ID, unit, creator, location, capture date and separate publication date. | `category=B-Roll`, `branch=Army`, `country=United States`, `city=Fort Riley`, `state`, `unit`, `unit_name`, `unit_id`, `from_date`, `to_date`, `from_publishdate`, `to_publishdate`, `from_duration`, `to_duration`, `hd=1`. |
| `europeana` | `EUROPEANA_API_KEY` and confirmed `EUROPEANA_KEY_TYPE`: `personal` for development experiments, `project` for operational use, following the [issued key terms](https://www.europeana.eu/en/how-to-register-for-and-manage-an-api-key). An unset/invalid type refuses network access. The record retains institution, original record/media link, creator/date and resource rights. An institution HTML page or thumbnail alone is a manual locator. | `qf=LANGUAGE:en`, `qf=YEAR:1910`, `qf=DATA_PROVIDER:"Institution name"`, `theme=map`, `reusability=open`, `media=true`, `landingpage=true`. `--media` refines TYPE. |
| `nara` | `NARA_API_KEY` in a private `x-api-key` header, using [Catalog API v2](https://github.com/usnationalarchives/Catalog-API). One candidate per digital object retains NAID, object ID/file, collection, date, creator and use/access restrictions. API access does not grant rights to every object. | `ancestorNaId`, `recordGroupNumber`, `collectionIdentifier`, `creators`, `geographicReference`, `startDate`, `endDate`, `objectType`, `typeOfMaterials`, `availableOnline`, `levelOfDescription`. |

Pass `--catalog-filter KEY=VALUE` repeatedly for different fields. Duplicate/unknown fields and credential, limit, or paging overrides are refused. Changed filters consume another meaningful query within the saved allowance; the same normalized query/media/filter set replays without spending one. Use the same filters with `search-assess` when otherwise identical attempts need distinguishing. Choose an explicit provider for catalog-specific filters; auto routes diagnose incompatible filters per catalog. NARA image selection includes supported scans/maps in textual collections rather than forcing the photographic record type; returned digital objects are filtered by actual file kind.

Examples (replace project paths and record identifiers):

```bash
python3 scripts/gb.py search --provider loc --query "Brooklyn bridge" --media image --limit 3 --catalog-filter "dates=1900/1920" --project <project>
python3 scripts/gb.py search --provider dvids --query bridge --media video --catalog-filter "category=B-Roll" --catalog-filter "hd=1" --limit 3 --project <project>
python3 scripts/gb.py resolve --url https://catalog.archives.gov/id/<NAID> --catalog-file <OBJECT_ID> --project <project>
```

`inspect` reads supplied, credential-free SRT/VTT captions through the existing bounded reader (three files, 2 MiB each). LoC plain `.txt` transcripts appear in `source_transcripts` with a 32,768-character excerpt and explicit truncation; untimed text never becomes invented timed cues. Inspection of a catalog search asset records the actual selected file before cache reuse; changed source context invalidates stale approval without approving anything. HLS-only, credential-bearing links and unconfirmed LoC streaming services remain unsupported/manual. Missing keys, rejected access, empty results and incomplete coverage stay distinct. `providers` separates implementation, configuration and dated live evidence; see [QUALITY.md](QUALITY.md).

**LoC browser verification.** A recognized CAPTCHA/Cloudflare challenge reports `BROWSER_VERIFICATION_REQUIRED`, not invalid credentials or an empty catalog. Complete the challenge yourself in the authorized browser. Its clearance belongs to that browser; the CLI does not export cookies or bypass protection. For a planned query, run `search-browser` with the same fragment, query, language, media and catalog filters, then perform the browser search and use `search-import`. The failed API attempt becomes the browser reservation without spending another query, even when it was the third attempt; a closed fragment/catalog stays closed. The original API error remains in the history. Browser imports require an observed canonical LoC `/item/<id>/` URL and `media_kind: image` or `video`, with public title/creator/date/description when observed. They are manual locators, not API-resolved originals. Download the actual selected file through its normal item-page control and import it with `resolve --file <file> --original-for <locator-id> --original-conditions "<observed file/source conditions>"`. Preview, visual confirmation, human review and rights gates stay separate. Replaying the reservation/import does not reset allowance or rewrite the saved outcome.

**Europeana manual institution file.** When the selected record lacks a supported direct media URL, obtain the actual observed institution representation through its normal page/file control. Use `resolve --file <file> --original-for <europeana-candidate-id> --original-conditions "<actual institution file, source and limitations>"`. This keeps the original record reference and saved fragment narration while the file's own hash and measured media remain separate. A different Archive.org item cannot be supplied as this institution file. A thumbnail or IIIF reference alone does not prove an original; record conflicting record/resource rights and keep permission unknown. Prepared images and original news/web screenshots use their poster in `review --ready-only`.

**Known LoC card and supplied master.** When the canonical item is already known and its normal page/file controls were observed, use `resolve --url <canonical-item> --locator-metadata <observed.json>` without inventing another keyword search or dispatching the blocked API. The JSON contains that same `url`, an observed `media_kind` (`image` or `video`), and only the documented public title/creator/date/description/poster fields; unknown fields stay unknown. The result is a manual locator, not an API-resolved file. Native `--catalog-file`/`--archive-file` selectors cannot be combined with this import. Link the actually obtained master with `resolve --file <master> --original-for <locator-id> --original-conditions "<observed source and file limitations>"`. Both `.tif` and `.tiff` are still images: their actual dimensions are measured, while duration and frame rate remain unknown. Preserve the public item/resource identity and the local file hash; a successful browser page or thumbnail does not establish original quality, rights or approval.

## Providers — GDELT TV, EC Audiovisual and UN Web TV

These three providers reuse `search-plan`, `search --planned`, visual confirmation and the existing Storyboard. Every language or filter change shares the catalog's three-query allowance. Discovery is credential-free; an actual file, decoded preview, suitable option, access decision, usage rights and human approval are separate facts.

**EC Audiovisual (`ec_audiovisual`).** Video search requests `VIDEOSHOT` before `VIDEO`; `--media image` requests `PHOTO`/`REPORTAGE`, and `any` permits all four. One query returns at most five candidates. `--catalog-filter type=VIDEO` selects whole recordings, or choose one other actual record type. The read-only AV Portal client uses `kwgg` for keywords, a one-hour cache and a bounded fallback endpoint. Unversioned endpoint/schema failures are access errors. There is no embedded bearer or new API key.

The candidate ID retains the exact shot; the public URL identifies its parent recording. `catalog.provider_source_start` and `provider_shot_duration` retain the provider's source-clock window. `preview` uses that window when times are omitted. `--source-start` is an alias for `--start` and overrides the provider start; an omitted end uses the shot duration. All explicit times refer to the parent source. Direct MP4 caches start at zero; an HLS section cache records its nonzero source offset. The final cut subtracts that cache offset once. Long shots still need a shorter end within the preview limit.

```sh
python scripts/gb.py search --planned --shot opening --query "climate" --media video --limit 2 --project PROJECT
python scripts/gb.py preview --candidate EC_SHOT_ID --end 9.36 --project PROJECT
python scripts/gb.py preview --candidate EC_SHOT_ID --source-start 10 --end 13 --project PROJECT
```

Real representations prefer H.264 1080p, 720p, 480p, legacy high/low, then HLS; photos prefer `ORIGINAL`. Available metadata/media language prefers EN, INT, FR, then the first available language. Dimensions remain unknown until measured. `resolve --url EC_RECORD_URL --catalog-file PUBLIC_MEDIA_URL` pins an actual offered variant. Refresh refuses a missing shot/file and invalidates review when the parent, timing or conditions change. Copyright holder/year, location, scope and exceptions are retained; a numeric `cc_by` grants no license.

**Independent access.** Restricted EC records (`download_enabled=N` or `isDownloadable=false`) remain visible. All UN Web TV media acquisitions require an explicit decision already supplied by the person responsible for access:

```sh
python scripts/gb.py access --candidate ID --by "PERSON" --evidence "Actual supplied access decision and conditions" --project PROJECT
```

This records the decision for the exact asset and current brief, without approval or a reuse grant. A changed brief or relevant source conditions requires a new decision. It gates cached media as well as new downloads. Restricted EC inspection may acquire a complete direct file and therefore also requires access; UN player metadata and public transcript inspection can run before media acquisition. `permit` and human `approve` remain separate requirements for `fetch`.

**UN Web TV (`un_webtv`).** Full-text search uses public UN Transcripts `ft=1`. Select `--language en|fr|es|ar|zh|ru`; it becomes the effective `locale` filter and replay identity. Default locale is `en`; a conflicting `--catalog-filter locale=...` is refused. Queries need at least two characters. Other filters are `category`, `date`, `from`, `to`, `sort`. One bounded first page produces at most five selected meetings. Matching text/speaker/start/deep links and meeting date are retained. Automatically generated transcripts are not official records or documents of the United Nations.

```sh
python scripts/gb.py search --planned --shot opening --query "climate" --language en --media video --limit 1 --project PROJECT
python scripts/gb.py inspect --candidate UN_ID --query "climate" --project PROJECT
python scripts/gb.py resolve --url https://webtv.un.org/en/asset/k14/k140iyou7p --project PROJECT
```

Recent meeting search covers the last 365 days. Find older pages through the Web TV catalog/browser and resolve their complete asset URL; missing recent transcripts do not prove an older video is absent. Inspection checks the actual yt-dlp/Kaltura player and separately reads timed transcripts. Player failure leaves representation access unverified even when speech timing exists. Preview times use the recording's clock. For a better original, use the UN Audiovisual Library's request route and record the actual supplied file/conditions; its availability and clearance are not assumed.

Working Web TV acquisition prefers an identified video HLS representation up to 1080p with the audio track matching the canonical page's locale. Kaltura may advertise a direct 1080p MP4 with incomplete codec/geometry metadata that actually delivers audio only. The existing direct-file selection remains the fallback when the matching HLS pair is unavailable; the result must still contain video, match the requested duration and decode successfully. Record measured dimensions rather than the advertised rendition label. This preference neither grants access nor clears reuse rights.

**GDELT TV (`gdelt_tv`).** Caption search returns a broadcast/time locator with station, program, broadcast and match dates, snippet and public Archive viewing URL. It has no visual/AI search or direct media-download capability. The observed API requires a station; use an actual `station:CODE` query operator or `--catalog-filter station=CODE`. Other filters are `STARTDATETIME`, `ENDDATETIME`, `timespan`. StationDetails supplies the actual channel date range when available; unknown coverage stays unknown. A recent empty search can lie outside an archive's coverage.

```sh
python scripts/gb.py search --planned --shot opening --query "trump" --limit 1 --catalog-filter station=CNN --catalog-filter STARTDATETIME=20170829120000 --catalog-filter ENDDATETIME=20171007120000 --project PROJECT
python scripts/gb.py resolve --url ARCHIVE_ITEM_URL --archive-file ACTUAL_FILE --original-for GDELT_ID --project PROJECT
python scripts/gb.py resolve --file SUPPLIED_ORIGINAL --original-for GDELT_ID --original-conditions "Actual supplied-file conditions" --project PROJECT
```

The locator's `#start/START/end/END` viewing reference retains its source interval; this is not acquired editing media. Open the reference or separately resolve a real Archive file. Restricted/unavailable originals remain visible and cannot be inspected/fetched as available media. Linked originals retain both identities and timing provenance, then follow common preview, `search-confirm`, Storyboard, human and rights gates. Specify actual original times explicitly; the locator offset is not added again. A caption match alone does not establish visual suitability. Dated observations are in [QUALITY.md](QUALITY.md).

## Provider — Archive.org and fragment search

`archive` supports public video/image discovery and explicit item/file resolution without an API key. An item may contain several independent assets; representations of the same original are grouped while their file names, hashes, quality metadata, and access restrictions remain visible. Search thumbnails are excluded. Rights stay unknown until the separate `permit` step; an archive collection name is not permission.

An ordinary `search --provider archive --query "collection:prelinger factory" --limit 3 --media video --shot <beat.id> --project <project>` keeps the existing single-provider behavior. For resumable search, select one existing beat from the original scenario and save its catalog rationale:

```sh
python3 scripts/gb.py search-plan --shot opening --provider archive --reason "Historical factory footage" --expected-material "Factory production line" --project <project>
python3 scripts/gb.py search-plan --shot opening --provider archive --reason "Historical factory footage" --expected-material "Factory production line" --provider nasa --reason "Space and science stills" --expected-material "Dated NASA images" --project <project>
python3 scripts/gb.py search --planned --shot opening --query "collection:prelinger factory" --language en --media video --limit 3 --project <project>
python3 scripts/gb.py inspect --candidate <ID> --query "factory" --project <project>
python3 scripts/gb.py preview --candidate <ID> --start <START> --end <END> --project <project>
python3 scripts/gb.py preview --candidate <ID> --option opening --start <START> --end <END> --project <project>
python3 scripts/gb.py search-confirm --shot opening --candidate <ID> --viewed preview --preview contact-sheet --observation "Workers and machinery are visible" --match "The viewed frames show the narrated factory" --project <project>
python3 scripts/gb.py search-assess --shot opening --query "collection:prelinger factory" --assessment "Inspected returned material; need a closer production shot" --project <project>
python3 scripts/gb.py status --project <project>
```

Use the beat's actual `--intent` when it is illustrative; the default is literal. Record an assessment after inspecting results and before dispatching a different query. There are three meaningful queries per catalog, including translated queries and automatic shortening after an empty long query. Transport retries are bounded inside the same attempt. Repeating a completed query returns its saved candidate IDs and does not replenish the allowance. An interrupted dispatch remains consumed and uncertain; assess it before another formulation, leaving the catalog, opening the additional pass, or recording a shortfall. Restart and journal recovery preserve the budget. Reusing a plan, advancing a catalog, opening the additional pass, or changing narration does not reset it or erase attempts. Viewing candidates does not spend a query. A query assessment describes the attempt; it is not viewing evidence.

`search-plan` accepts one to five distinct catalogs. Repeat `--provider`, `--reason`, and `--expected-material` in the same order. One catalog is the right plan when the source is known. Two or three is the usual plan. Four or five are for a difficult search. The command does not add catalogs to fill the chain. Each catalog must be allowed for that fragment and compatible with the project media policy. A catalog whose retained route is not keyword search can still be planned. `search --planned` then reports that limitation and does not invent an API call or a browser search. Close that catalog with `search-plan --advance --provider <catalog> --because route-unimplemented --reason "<why>"`.

Close the current catalog with `--advance` after its three queries (`--because allowance-exhausted`) or earlier (`--because unavailable-access` or `unsuitable-source`). The reason is kept. A repeated advance of the same catalog, with the same reason, does not move again. Confirmed options and earlier attempts stay. The next `search --planned` uses the next catalog's own three-query allowance. Reaching three current suitable options refuses later dispatches, advances, and the additional pass. Replaying a recorded query still returns its saved result.

When every catalog in the initial chain is exhausted or skipped, its returned results and interrupted dispatches are assessed, and the target is still open, `search-plan --pass 2` may name one to five other catalogs. A catalog from the first chain is rejected. There is no third pass. The same assessment is required before `search-plan --no-further-catalog --reason "<why>"`, which records that no other suitable catalog remains. Assessment does not add a query or move the attempt to another catalog or pass. After both passes are exhausted, status shows the actual zero, one, or two suitable options and the shortfall. Empty results, access failures, and incomplete coverage stay separate. `search-assess --coverage incomplete` records incomplete date or collection coverage. None of those outcomes establishes that matching footage is absent.

An ordinary `search` without `--planned`, including `search --dry-run`, stays a single-provider command. It does not read the chain or start another pass.

Changing `--media` changes the source query and uses the same allowance. If identical wording was recorded with multiple media filters, select the attempt with `search-assess --media video|image|any`. A pending journal makes status report an unknown remaining allowance until a writing command recovers it; status itself never performs that recovery.

`search --planned --dry-run` validates the prospective query without network access or ledger changes. Ordinary `search --dry-run` retains its existing diagnostic search behavior. `status.search_progress` reports the pass, current catalog, ordered chain, rationale, original narration/target, attempts, per-catalog allowance, fragment query total, raw hits, suitable options, viewing evidence, deferred options, outcomes, shortfall, and pending human decisions. The fragment query limit is thirty meaningful queries across two five-catalog chains, not thirty HTTP requests and not a preview-byte limit. Status does this without recovery, tree creation, format synchronization, or a project lock.

`search-confirm` records that the managing agent actually viewed a generated preview (`--viewed preview`) or the acquired representation (`--viewed material`). `--viewed preview` requires `--preview gif`, `contact-sheet`, or `poster`: the generated file that was opened. The saved evidence is that file's project-relative path and hash, or the acquired file's hash for material. An arbitrary disk path is rejected, and `--preview` is omitted for material. The record also stores the representation (provider, source, original asset, selected file, and hashes when present), the interval or still, the visual observation, and why it matches the fragment. Metadata alone, or a named preview that is missing or not on disk, does not count. `--verdict unsuitable` stays in the history and does not count. Reposts, near-identical trims (overlap at least 0.8 of the combined span), and small boundary shifts (both edges within 1.0s) of the same shot count as one option. The same original is the same provider item and original asset, a shared file hash, or the same provider and source id when no file hash is available. Identical stills count once across repost ids, file names, and representations of that original; a metadata key does not split a known duplicate. Different stills that only share an item page stay separate. Different relevant scenes, angles, actions, or moments of one recording can count separately when their intervals are clearly apart (overlap below 0.35 or a gap of at least 1.0s) and the confirmation says why. Ambiguous overlaps stay separate and the distinctness claim is marked unsupported. An explicit `--duplicate-of` groups that pair; a claim that clearly different moments are the same shot stays visible as unsupported. Original identities, intervals, and hashes remain on the grouped option.

`preview --option <name>` creates or reuses one interval selection of the source you already resolved. Repeating the name edits that selection and does not add a candidate. A preview without `--option` still edits the named candidate. The selection keeps the original source and representation, including a local file hash when one exists, and does not inherit approval, rejection, verified output, or rights permission from the source candidate. `--option` cannot be combined with `--scan`. Status and the Storyboard count one raw hit for each returned, resolved, or imported source. A scene selection stays visible as a suitable option, viewing evidence, and a pending human decision, and it does not add another raw hit. Separate returned recordings, including reposts of the same shot, remain separate raw hits even when suitability groups them.

Three current suitable distinct options set the target and refuse additional search queries, including a prospective dry-run. Replaying a recorded query does not count as an additional query. Confirmation is bound to the fragment context, representation, and interval. Changing that context, representation, or interval removes the record from the current count until `search-confirm` is recorded again for the current material. Rejecting the candidate, with `reject` or a Storyboard `import-review`, does the same: a later human approval does not make the old viewing count again. Restoring the same context makes the matching record current again. A later confirmation supersedes the older one. Human approval invalidation stays independent: a format change that only bumps `segment.revision` does not drop suitability.

YouTube, Wikimedia Commons, NASA, Pexels, and Pixabay use the same bounded fragment commands and catalog chains. A still records measured width and height and keeps duration, frame rate, and the interval empty. Planned Pexels and Pixabay hits stay `stock: true` and illustrative. YouTube, Pexels, and Pixabay have no photo search, so a planned `--media image` request is refused before a query is spent. Image-only project rules likewise refuse a saved video-only catalog before a query is spent.

Visual confirmation never sets approval, rights, or fetch permission. `fetch` still requires a valid human approval signature, permit evidence, and available acquisition. A preview-confirmed option whose original needs separate access is stored and shown, and whether it counts toward the three options stays deferred. The planned chain stops at three confirmed suitable options. A raw-hit count does not stop it and does not fulfill it. The Storyboard review lists raw hits, confirmed suitable options, viewing evidence, the pass and current catalog, a shortfall when the search is finished short of three, and pending human decisions in English, keeps the original scenario narration, and still limits `--ready-only` gallery shots to prepared previews. The search block is a short summary; identities, intervals, and hashes stay in an optional details section.

For a multi-file page, select a real asset with `resolve --url https://archive.org/details/<item> --archive-file <filename> --shot <beat.id> --project <project>`; complete `https://archive.org/download/<item>/<filename>` URLs also select that file. Refresh keeps this representation rather than silently replacing it. Prefer actual high-quality files when available, respecting the download ceiling; inspect/preview decode the acquired representation and report real dimensions. Associated SRT/VTT captions are read when present; absent captions stay absent. Restricted/private files have explicit unavailable acquisition and do not become usable because their metadata can be viewed.

Prepared previews enter `review --ready-only` with their original narration. Human approval and rights evidence remain independent prerequisites for `fetch`, then `verify` and `deliver`. See [source contracts](SOURCE-CATALOGS.md#internet-archive--archiveorg) and [dated quality observations](QUALITY.md).

`providers` lists twenty retained catalogs plus local import. `implementation`, operation flags, `configured`, and `live_observation` express separate facts. A configured key or session reference is not authenticated access. Unverified adapters never advertise working discovery. The private configuration allowlist accepts DVIDS, Europeana, NARA, Mapillary, Telegram, and optional AI settings shown in `.env.example`; process values still win and unknown names are rejected. Optional Gemini/xAI keys do not select API billing. The account routes below distinguish geographic discovery, local user authorization, public-channel scope and retained OAuth access.

`live_observation` records a dated, bounded source sample: the version used, operations actually exercised, selected media and remaining limits. A decoded working window or linked institution file does not establish current access, a complete recording or editing master, exact original cut boundaries, editorial suitability, human approval or reuse permission. Read its date and limitations alongside the implemented capabilities and current access result. Later media acquisition can update an earlier metadata-only observation without enabling another transport; see [dated source evidence](QUALITY.md).

`doctor` reports installed executables and local configuration. A missing standalone Playwright CLI does not determine whether the managing agent has another authorized browser/session for capture; neither result proves live platform access. Check the actual browser and acquisition route separately.

## Providers — Mapillary, Telegram and X access

Mapillary uses `MAPILLARY_TOKEN` and a real geographic request. Supply `--catalog-filter bbox=west,south,east,north`, in degrees; split boxes that cross the dateline. Topic wording is a label for the agent and is not sent as keyword search. Missing/invalid geography is rejected before spending a planned attempt. Identical normalized geography/media/date filters replay the same attempt even if the label changes. Optional `captured_after`/`captured_before` use `YYYY-MM-DD`. Only still images are returned.

```sh
python scripts/gb.py search --planned --shot place --provider mapillary --query "Plaza Mayor Madrid" --media image --catalog-filter bbox=-3.7085,40.414,-3.7065,40.416 --limit 5 --project <project>
python scripts/gb.py resolve --url "https://www.mapillary.com/app/?pKey=<image-id>" --catalog-file thumb_original_url --shot place --project <project>
python scripts/gb.py inspect --candidate <id> --project <project>
python scripts/gb.py preview --candidate <id> --project <project>
```

Use the existing BRIEF/search-plan before `--planned`. Images preserve image/sequence and creator identity when supplied, coordinates, capture date, source page, selected representation and conditions. Signed CDN URLs are refreshed only inside private acquisition and do not enter the ledger or Storyboard. `inspect` measures the acquired still without duration, frame rate or temporal windows; it may download the complete image. Actually open its poster or original before confirming a place match. A location tag, generated preview, or neighboring street is insufficient. Equal acquired hashes group duplicate images under the existing distinctness rules. Human approval and item rights remain separate before `fetch`.

Telegram is an optional route: install `requirements-telegram.txt` in the private Python runtime. Configure `TELEGRAM_API_ID`, the 32-character hexadecimal `TELEGRAM_API_HASH`, `TELEGRAM_SESSION` and `BROLL_TELEGRAM_CHANNELS`. The whitelist accepts a JSON username array (`["public_channel","another_channel"]`) or the supplied comma-separated inline form (`public_channel,@another_channel`). It accepts at most 1000 explicit public usernames; private links, numeric chat IDs, DMs, bots and subscription enumeration are outside the route. Credentials and session files stay private. Absolute session paths must be outside the repository, including the primary checkout when running a worktree. A simple name resolves under `~/.getbrolls/sessions`; a relative path such as `sessions/broll` resolves under `~/.getbrolls`. Parent traversal is refused.

```sh
python scripts/gb.py telegram-login
python scripts/gb.py search --planned --shot event --provider telegram --query "bridge" --media video --catalog-filter channel=public_channel --catalog-filter from_date=2026-10-01 --catalog-filter to_date=2026-10-04 --limit 5 --project <project>
python scripts/gb.py search --planned --shot event --provider telegram --query "bridge" --media video --catalog-filter channel=public_channel --catalog-filter from_date=2026-10-01 --catalog-filter to_date=2026-10-04 --limit 10 --resume-history --project <project>
python scripts/gb.py resolve --url https://t.me/public_channel/123 --catalog-file document:<attachment-id> --shot event --project <project>
```

Run `telegram-login` in a local interactive terminal; it prompts privately for phone, login code and account 2FA. Enter the account's full international phone number as `+country-code` followed by the number, preferably without spaces. Typed characters stay hidden. Use the latest code for the current login request; Telegram may deliver it as a service notification to another logged-in Telegram app or through another delivery method selected by Telegram. The separate 2FA prompt takes the account's two-step verification password, not that code. Phone/code input trims surrounding whitespace; password whitespace is preserved. A rejected number, code, expired code or 2FA password produces a specific safe explanation. Exhausted code retries require running `telegram-login` again with the new request's code. Expected login errors omit the terminal traceback and project-review advice, retaining redacted diagnostics in a private project log when a project is supplied. Interrupting login disconnects without deleting the session. Never put those values on command lines or in review data. See [Telegram's authorization flow](https://core.telegram.org/api/auth) and [Telethon's login contract](https://docs.telethon.dev/en/stable/modules/client.html#telethon.client.auth.AuthMethods.start).

Search verifies a user session and that each target is the whitelisted public broadcast channel. Both UTC date filters are required, inclusive; they select message publication dates, not filming dates. `catalog.published_at` preserves that date; actual capture time stays unknown unless independently supplied. Storyboard labels legacy message dates as publication rather than capture. `channel` optionally selects one whitelist member. Each run traverses at most 100 matching messages and has a bounded connection/search timeout. Cursor, public results and fragment/query association are saved together. Repeating a query returns saved results; `--resume-history` explicitly continues the same query after restart, without another allowance. Increase `--limit` to request more attachments, up to 50. Closed fragments/catalogs and completed targets cannot resume history. Dry-run never writes history.

Print/export records use the same publication-versus-capture distinction as the Storyboard card, including legacy Telegram projects. Printed notes include publication separately; unknown capture time stays unknown. Regenerating review does not rewrite historical dates or saved human decisions.

One short FloodWait of at most three seconds can be waited out. Longer/repeated waits persist `next_eligible_at`; access is deferred for the Telegram session across other queries so another catalog can continue. Inaccessible channels and partial history remain incomplete coverage. Message ID/permalink, date, caption, selected attachment and album grouping remain distinct. A Telegram album contains individual messages: choose the exact message permalink and attachment; no first-album-item substitution occurs. Forwarded material preserves the fact of forwarding without exposing private peer details; its original source remains unverified until established separately. Text discovery, authorization, metadata, image/video viewing and actual attachment retrieval are separate facts. Selected SDK media is bounded to 512 MiB. Cached attachments still require current session/channel access and the same attachment identity before preview or fetch.

X has no search route. The former Grok-based X search and the `x-access` diagnostic were removed, and `search --provider x` (planned or not) is refused with an explanation. Find the post in an authorized browser, then register it by URL. Original-post viewing, screenshots and attachment download remain separate from registration. The managing agent may use an independently verified normal browser/downloader route and explicitly import the resulting file; automatic remote X media acquisition is not implemented.

```sh
python scripts/gb.py resolve --url https://x.com/public_author/status/<post-id> --shot quotation --project <project>
python scripts/gb.py resolve --file <actually-viewed-original-capture> --asset-type web_screenshot --source-url https://x.com/public_author/status/<post-id> --original-for <x-locator-id> --original-conditions "Observed original-post capture and its actual conditions" --project <project>
```

X URLs record original post/account identity; they do not invent post text, date, attached media or quotation verification. Original-post viewing, screenshots and media retrieval have separate capability/access results. A separately supplied local original can enter the common preview, suitability, Storyboard and rights gates through `--original-for`. Verify exact quotations against the original; translations and styled quotation cards remain separate representations. A raw URL does not count as a suitable option. Direct CLI inspection/download of the post still refuses the unsupported remote media route. See [dated evidence](QUALITY.md).

## Provider — local file

Import with resolve --file. No upload. Check the rights and approve the range before the cut. A hash detects a change to the source.

Diagnosis: `python3 scripts/gb.py providers`. A credential failure does not turn on scraping or another account.

## Stock libraries — search, preview and collection

Libraries are an optional route, triggered **only when the user explicitly asks for stock**; the editorial default stays the literal source of what the narration cites. Pexels/Pixabay use their own keys in the environment or the skill's private `.env`. YouTube does not depend on them. Run `search --provider pexels|pixabay --query coffee --limit 2 --intent illustrative --project /project`.

`preview --candidate ID --start 0 --end 5 --project /project` refreshes the media URL, obtains the original in `.getbrolls-sources/` and generates a GIF/contact sheet. It preserves the remote ID, source and authorship; there is no need to approve a poster before seeing the motion. Approval stays pending. After review/decision/conditions, fetch uses the reviewed source.

You can also obtain the original through the official page and use resolve --file --source-url --creator. In that case the local ID is new. An unavailable API does not authorize inventing a candidate or claiming a successful test.

## Asset types and formats

| Type | Implemented origin | Preview | Final delivery |
|---|---|---|---|
| `video` | Local file; video search on the configured providers | GIF or poster/sheet; remote may be reference only | MP4 of the approved range |
| `image` | Local PNG/JPG/JPEG/WebP/BMP/TIFF | Static image | Static original copied after approval |
| `news_screenshot` | Playwright capture imported locally with a URL | Static image | Original PNG/JPG with provenance in the ledger |
| `web_screenshot` | Page capture imported locally with a URL | Static image | Static original with provenance |

Local still imports preserve measured dimensions; duration and FPS remain unknown. A one-frame ffprobe clock is not capture metadata. This also applies to institution files supplied with `--original-for`.

Image search through an API, isolated audio as a final asset and SVG are not implemented. Social download uses the ROUTER's transports. Do not announce the capability just because a type name exists. An animated GIF is a video's preview; it does not replace the final editing file.

### Editorial format

`RULES.md` accepts `native`, `reels` (9:16) or `horizontal` (16:9). The ledger records native dimensions, target and `fit`: matches, needs_layout_review or unknown. A horizontal video can be a reference for Reels, but it needs a layout decision. The tool does not crop faces or text, does not upscale low resolution nor convert every asset to squares.

Changing the format in the rules updates the report and invalidates the earlier approval. Files of earlier cuts are preserved; the new review uses another revision of the insert.

In the storyboard, image/GIF keep their proportion. The default mobile capture is 390×844, not exactly 9:16; the video's composition is a later decision. Source, narration, reason, author and capture date go with the asset.

### Project organization

```text
video-01/
├── RULES.md
├── output/playwright/       # working screenshots and snapshots
└── brolls/
    ├── manifest.json        # type, format, context and provenance
    ├── references.json      # explicit references and their reasons
    ├── events.jsonl
    ├── candidates/
    ├── previews/            # poster, contact sheet, GIF
    ├── clips/               # final video or image
    ├── credits.md
    └── review.html
```

Memory is per project. To consult another project's references, use `references --project /path/earlier` with the user's authorization. The examples guide the next search; they never transfer approval/license automatically.

## Capturing news and pages through the browser

An optional agent workflow with the [official Playwright CLI](https://github.com/microsoft/playwright-cli). It requires Node.js/npm/npx and an available browser. The skill includes neither a browser nor cookies. The plan uses argument lists, not an eval of user content.

### Prepare

```sh
python3 scripts/gb.py rules --project ./video-01
python3 scripts/gb.py references --project ./video-01
python3 scripts/gb.py browser-plan --url https://www.nasa.gov/news/recently-published/ --project ./video-01
```

Windows PowerShell:

```powershell
python scripts/gb.py rules --project .\video-01
python scripts/gb.py references --project .\video-01
python scripts/gb.py browser-plan --url https://www.nasa.gov/news/recently-published/ --project .\video-01
```

Read the editorial rules and the approved/rejected references first. Prioritize `preferred_domains` in browser searches and do not use `blocked_domains`. Query examples: subject + entity + preferred site. Check the real URL found; do not invent results.

Set `GB_SKILL_DIR` to the installed folder. The examples below use the local CLI prepared as in the [Installation](#installation) section. `browser-plan` can also emit the equivalent form through `npx`, which fetches the CLI from npm when needed.

The blocks in this section show the macOS form. On Windows PowerShell, replace `bash "$GB_SKILL_DIR/scripts/playwright.sh"` with `& "$env:GB_SKILL_DIR\scripts\playwright.ps1"`; the following arguments are the same. Use your system's paths for the project.

The plan returns `open`, `resize`, `snapshot` and `screenshot` commands, a unique path and the type enabled for the capture. Run them in order and inspect the snapshot before interacting. An operational example:

```sh
bash "$GB_SKILL_DIR/scripts/playwright.sh" -s=getbrolls open https://www.nasa.gov/news/recently-published/ --headed
bash "$GB_SKILL_DIR/scripts/playwright.sh" -s=getbrolls resize 390 844
bash "$GB_SKILL_DIR/scripts/playwright.sh" -s=getbrolls snapshot
# After selecting the news item through a reference of the current snapshot:
# ... click REAL_REF
# ... snapshot
# Use the capture path provided by browser-plan:
bash "$GB_SKILL_DIR/scripts/playwright.sh" -s=getbrolls screenshot --filename=./video-01/output/playwright/news.png
```

Windows PowerShell:

```powershell
& "$env:GB_SKILL_DIR\scripts\playwright.ps1" -s=getbrolls open https://www.nasa.gov/news/recently-published/ --headed
& "$env:GB_SKILL_DIR\scripts\playwright.ps1" -s=getbrolls resize 390 844
& "$env:GB_SKILL_DIR\scripts\playwright.ps1" -s=getbrolls snapshot
& "$env:GB_SKILL_DIR\scripts\playwright.ps1" -s=getbrolls screenshot --filename="$env:GB_PROJECT\output\playwright\news.png"
```

`resize` changes the visible area to a mobile layout. It is not a full device/touch/user-agent emulation. For horizontal, configure a desktop viewport in RULES. Full-page is configurable, but long screenshots do not fit a 9:16 insert automatically: select a readable part, keeping the origin. Do not distort the page to fill the frame.

### Inspection and import

- Check the headline, author, news date, final URL and image loading. Record the capture date separately from the publication.
- If the content is behind a login/paywall, record the unavailability; do not try to get around it. The agent only uses accesses authorized by the user.
- Take a new snapshot after navigating or significantly changing the page. Never reuse obsolete references.
- Check the screenshot visually before importing. Do not turn an error/cookie banner into an approved asset.

```sh
python3 scripts/gb.py resolve --file ./video-01/output/playwright/news.png --asset-type news_screenshot --source-url REAL_URL --title "Real headline" --creator "Stated author" --captured-at "2026-09-15T12:00:00-03:00" --shot news-01 --project ./video-01
python3 scripts/gb.py preview --candidate ID --narration "Script line" --reason "The news proves the cited event" --project ./video-01
python3 scripts/gb.py review --project ./video-01
```

On Windows, use `python` and PowerShell paths, for example `python scripts/gb.py resolve --file "$env:GB_PROJECT\output\playwright\news.png" ... --project "$env:GB_PROJECT"`.

Replace the example metadata with the real data. A static image does not require `--start/--end`. If only `web_screenshot` is enabled, use that type. Review, rights decision, fetch and reference follow the normal flow.

Do not run `close-all` or close other projects' tabs. End only the session created for the capture when you finish. If the agent's environment requires another browser transport, keep the same sequence and metadata using its authorized tools.

## Instagram — browser/Playwright, two streams and MP4

The Instagram flow uses the `scripts/getbrolls/instagram_pairs.py` module. The capture happens in the browser session authorized by the user; the module consumes the captured video and audio pairs. See also [recovery and audit](#instagram--recovery-and-audit).

### 1. Open the Reel and capture the sources

Use the Reel's real URL in the authorized session. **If there is a logged-in Chrome the user pointed to, reuse that Chrome through the agent's plugin.** Do not open another session without need. With the official Playwright extension available, the executable alternative is:

The examples below use macOS. On Windows PowerShell, replace the leading `bash "$GB_SKILL_DIR/scripts/playwright.sh"` with `& "$env:GB_SKILL_DIR\scripts\playwright.ps1"`, keeping the arguments.

```sh
bash "$GB_SKILL_DIR/scripts/playwright.sh" -s=getbrolls-instagram attach --extension=chrome
bash "$GB_SKILL_DIR/scripts/playwright.sh" -s=getbrolls-instagram tab-list
bash "$GB_SKILL_DIR/scripts/playwright.sh" -s=getbrolls-instagram tab-select OBSERVED_INDEX
bash "$GB_SKILL_DIR/scripts/playwright.sh" -s=getbrolls-instagram goto "$REEL_URL"
bash "$GB_SKILL_DIR/scripts/playwright.sh" -s=getbrolls-instagram snapshot
```

Windows PowerShell:

```powershell
& "$env:GB_SKILL_DIR\scripts\playwright.ps1" -s=getbrolls-instagram attach --extension=chrome
& "$env:GB_SKILL_DIR\scripts\playwright.ps1" -s=getbrolls-instagram tab-list
& "$env:GB_SKILL_DIR\scripts\playwright.ps1" -s=getbrolls-instagram tab-select OBSERVED_INDEX
& "$env:GB_SKILL_DIR\scripts\playwright.ps1" -s=getbrolls-instagram goto "$env:REEL_URL"
& "$env:GB_SKILL_DIR\scripts\playwright.ps1" -s=getbrolls-instagram snapshot
```

`OBSERVED_INDEX` comes from `tab-list`. The Playwright extension is not the Codex plugin's extension; when only this one is connected, control Chrome through it. Without an existing session, `open "$REEL_URL" --headed` creates a session of its own. A required login is performed by the human in that session.

#### Capture through the page's network

1. Check in the snapshot the Reel's URL/code, profile and caption. Inspect only that post.
2. Record the responses before playing/reloading the Reel. In the plugin with CDP: obtain the `cdp` capability, read its documentation, send `Network.enable`, keep the `readEvents` cursor and watch `Network.responseReceived` after playback. In the installed Playwright CLI, the commands are `requests` and `response-body` (not `network`).
3. Examine the page responses and the DASH manifest that contain the **same Reel code/ID**. Use the observed response/document; do not invent endpoints. If the manifest is in JSON, decode the manifest field and then its XML. Identify the video/audio `AdaptationSet` by `mimeType`/`contentType`, select their `Representation` and `BaseURL`, preserving the signed parameters. Prefer video up to 1080p when available.
4. If there are only segment requests, relate the representations to the same Reel. In the real trial, the `efg` parameter in base64 JSON identified the same `xpv_asset_id`, duration and video/audio `vencode_tag`; that told the active Reel apart from preloaded recommendations. Also compare the player's duration/dimensions and inspect the downloaded content.
5. The URLs observed in this format had `bytestart`/`byteend`, explicit range selectors. To obtain the complete file, remove **only those two range parameters**, preserving every other parameter and the signature exactly as captured. Do not remove `oh`, `oe` or unknown parameters. Validate duration and complete decoding; a fragment/HTTP 206 does not prove a complete download. If the CDN rejects the complete URL, recapture the representation through the manifest; do not change the signature or credentials.
6. Write only the two selected URLs to private configs. Never export cookies, authentication headers or the whole profile into the package.

In the built-in browser, check the capabilities available in the authorized tab. If there is `pageAssets`, read its documentation and use `list()` to obtain the resources already observed. Select only the two representations of the confirmed Reel, relating `efg`, the player's duration/dimensions and content as in the steps above. Use `bundle()` with the two IDs and that inventory's ID to save a private local manifest; it can preserve the observed URLs even when the tool cannot download the bytes. Hand only that pair to the collector. Inventories/manifests and configs contain signed URLs and stay out of the source, public logs and examples. The [2026-10-05](archive/quality-evidence-through-2026-10-07.md#instagram-two-stream-acquisition--2026-10-05-2131-candidate) trial validated that capture and the complete download by the collector.

A CLI inspection example, with the sensitive output kept in the project:

```sh
umask 077
mkdir -p "$GB_PROJECT/work/instagram-configs"
bash "$GB_SKILL_DIR/scripts/playwright.sh" -s=getbrolls-instagram requests > "$GB_PROJECT/work/instagram-configs/requests.private.txt"
# The agent inspects the local file and chooses the index of the Reel's response.
bash "$GB_SKILL_DIR/scripts/playwright.sh" -s=getbrolls-instagram --raw response-body OBSERVED_INDEX > "$GB_PROJECT/work/instagram-configs/reel-response.private.txt"
```

Windows PowerShell creates the folder inside the project and restricts its ACL to the current user before writing the responses:

```powershell
$ConfigDir = Join-Path $env:GB_PROJECT 'work\instagram-configs'
New-Item -ItemType Directory -Force -Path $ConfigDir | Out-Null
icacls $ConfigDir /inheritance:r /grant:r "${env:USERNAME}:(OI)(CI)F" | Out-Null
& "$env:GB_SKILL_DIR\scripts\playwright.ps1" -s=getbrolls-instagram requests |
  Set-Content -Encoding UTF8 (Join-Path $ConfigDir 'requests.private.txt')
& "$env:GB_SKILL_DIR\scripts\playwright.ps1" -s=getbrolls-instagram --raw response-body OBSERVED_INDEX |
  Set-Content -Encoding UTF8 (Join-Path $ConfigDir 'reel-response.private.txt')
```

`response-body` saves binary bodies to a file and reports the path. For a textual response, the agent analyses the observed JSON/XML and writes the configs below; there is no built-in automatic capture parser. If the tool offers no responses/manifest, report that limitation and use the authorized integration that does, without replacing the source with stock.

Choose the two representations **of the same Reel** by the manifest/identifier and content, not simply the page's first two MP4s. Recommendations and preloading can belong to other videos. A `blob:` URL is the player's internal reference and does not work with curl; use the real HTTPS CDN URL the page requested. Preserve the signed query needed by the request.

Save the configs in `<project>/work/instagram-configs`, with private permission; capture the video URL and the audio URL separately. This example describes the format; it contains no usable URLs:

```text
# 01_REEL_video.conf
url = "REAL_HTTPS_URL_OF_THE_VIDEO_STREAM"
# 01_REEL_audio.conf
url = "REAL_HTTPS_URL_OF_THE_AUDIO_STREAM"
```

There are **two files**, with the same prefix and the suffixes `_video.conf` / `_audio.conf`. The collector reads `url` and optionally `output`; it accepts only public HTTPS, without credentials, a local host or a private IP, resolves every address of the host and pins curl to a validated public IP. Redirects are refused. `output` is confined to the configured root and batch outputs are confined to the requested directory; existing files are not overwritten. It does not pass arbitrary headers to curl. If the source requires headers/cookies beyond the URL, do not invent support: record the need and use the authorized browser tool to obtain the parts inside the project, recording `output` in the config to reuse them. Do not expose cookies or signed URLs in the reports or in the Storyboard.

### 2. Download both channels, join and verify

```sh
python3 "$GB_SKILL_DIR/scripts/getbrolls/instagram_pairs.py"   --video-config "$GB_PROJECT/work/instagram-configs/01_REEL_video.conf"   --audio-config "$GB_PROJECT/work/instagram-configs/01_REEL_audio.conf"   --output "$GB_PROJECT/sources/instagram/01_REEL.mp4"   --parts-dir "$GB_PROJECT/work/instagram-parts"   --project "$GB_PROJECT"   --config-output-root "$GB_PROJECT"   --summary-json "$GB_PROJECT/work/instagram-summary.json"
```

Windows PowerShell:

```powershell
python "$env:GB_SKILL_DIR\scripts\getbrolls\instagram_pairs.py" `
  --video-config "$env:GB_PROJECT\work\instagram-configs\01_REEL_video.conf" `
  --audio-config "$env:GB_PROJECT\work\instagram-configs\01_REEL_audio.conf" `
  --output "$env:GB_PROJECT\sources\instagram\01_REEL.mp4" `
  --parts-dir "$env:GB_PROJECT\work\instagram-parts" `
  --project "$env:GB_PROJECT" `
  --config-output-root "$env:GB_PROJECT" `
  --summary-json "$env:GB_PROJECT\work\instagram-summary.json"
```

The script downloads with curl, maps video from the first input and audio from the second, normalizes to H.264/yuv420p + AAC and checks the streams through ffprobe. Pass `--project` to persist the cooldown if there is an HTTP 403/429. If the URL expired, recapture it in the browser. An access error does not mean the platform is reference-only.

### 3. Batch and duplicate audio

```sh
python3 "$GB_SKILL_DIR/scripts/getbrolls/instagram_pairs.py"   --config-dir "$GB_PROJECT/work/instagram-configs"   --output-dir "$GB_PROJECT/sources/instagram"   --parts-dir "$GB_PROJECT/work/instagram-parts"   --project "$GB_PROJECT"   --config-output-root "$GB_PROJECT"   --layout flat --fail-on-duplicate-audio   --summary-json "$GB_PROJECT/work/instagram-summary.json"
```

Windows PowerShell:

```powershell
python "$env:GB_SKILL_DIR\scripts\getbrolls\instagram_pairs.py" `
  --config-dir "$env:GB_PROJECT\work\instagram-configs" `
  --output-dir "$env:GB_PROJECT\sources\instagram" `
  --parts-dir "$env:GB_PROJECT\work\instagram-parts" `
  --project "$env:GB_PROJECT" `
  --config-output-root "$env:GB_PROJECT" `
  --layout flat --fail-on-duplicate-audio `
  --summary-json "$env:GB_PROJECT\work\instagram-summary.json"
```

In batch, keep the audio hash gate. Two Reels can legitimately have the same audio; a collision requires checking the correct pair, not ignoring the detection automatically. `--force-download` obtains again; `--no-prefer-config-output` avoids only the file the config points to; it can still reuse `parts-dir`. To discard a suspicious part, use `--force-download` after recapturing the URLs, or a new parts directory. Preserve earlier files before replacing them.

### Batches and pacing

A hundred Reels at once, without a pause, is the fastest way to lose the account. The CLI does not sleep: it says **how long** to wait and the agent waits. The state lives in `<project>/work/queue.json` (private, atomic write, permission 0600) and never contains a signed URL — only each post's normalized public URL.

```sh
python3 "$GB_SKILL_DIR/scripts/gb.py" queue --action add --provider instagram --project "$GB_PROJECT" "$REEL_URL_1" "$REEL_URL_2" --url "$REEL_URL_3"
python3 "$GB_SKILL_DIR/scripts/gb.py" queue --action next --project "$GB_PROJECT"
# {"item": {...}} → capture this Reel's pairs and run instagram_pairs.py
# {"item": null, "wait_seconds": 83, "resume_at": "..."} → wait 83 s and call next again
python3 "$GB_SKILL_DIR/scripts/gb.py" queue --action mark --id instagram:CODE --done --project "$GB_PROJECT"
python3 "$GB_SKILL_DIR/scripts/gb.py" queue --action mark --id instagram:CODE --failed --reason "curl 22 HTTP 429" --project "$GB_PROJECT"
python3 "$GB_SKILL_DIR/scripts/gb.py" queue --action status --project "$GB_PROJECT"
```

Windows PowerShell uses the same arguments with `python "$env:GB_SKILL_DIR\scripts\gb.py"` and `$env:GB_PROJECT`.

- `add` accepts `--provider instagram|tiktok|youtube`, positional URLs and a repeated `--url`; the URL is normalized by the same resolver as `resolve` and repeats are ignored. Each item is born `pending`.
- `next` returns an item when the pace allows or when there is already an `active` item waiting for `mark` — in that second case it repeats the same item, without restarting the clock (`reason: "active"`). When returning a new item, it marks it `active`. When there is nothing to return, it answers `wait_seconds`, `resume_at` and `reason` with exit 0 and `item: null`; `reason` can be `pace`, `cooldown`, `max_per_hour`, `max_per_day` (wait) or `empty` (a queue without pending items, nothing to wait for). `--provider` limits the queue to one source.
- `mark --id ID --done|--failed|--skipped [--reason "..."]` closes the item. A reason containing `403`, `429`, `challenge`, `login` or `rate` opens a **cooldown**: 30 min, doubling at each consecutive trigger (1 h, 2 h, 4 h — 4 h ceiling); a `--done` resets the count.
- `status` lists counts (`pending`, `active`, `done`, `failed`, `skipped`), the cooldown and the next allowed time per provider. The project's `status` also shows a queue line and the `queue` key, without writing anything.

Per-provider defaults — when no variable or rule is set, the interval between items is drawn from the range below and counted from the returned item; the ceilings count `done`/`failed` items in the last hour and in the last 24 h:

| Variable | Instagram (default) | TikTok / YouTube (default) |
|---|---|---|
| `GB_PACE_MIN_S` / `GB_PACE_MAX_S` | 45 / 120 s | 15 / 40 s |
| `GB_MAX_PER_HOUR` | 20 | 20 |
| `GB_MAX_PER_DAY` | 60 | 60 |

`GB_PACE_MIN_S`, `GB_PACE_MAX_S`, `GB_MAX_PER_HOUR` and `GB_MAX_PER_DAY` are **global**: once set, the same value applies to every provider, replacing the defaults above equally. To differentiate the pace per provider, use the optional `pacing` block in RULES.md, `"pacing": {"instagram": {"min_s": 60, "max_s": 180, "max_per_hour": 15, "max_per_day": 40}, "tiktok": {...}}`; the environment variable, when set, beats the project rule.

In the collector, run the batch with `--pace 20-60 --max-per-run 25 --continue-on-error --project "$GB_PROJECT"`: a random pause between pairs (never before the first; `--pace 0` turns it off), at most 25 pairs per run (the rest comes out as `skipped`, reason `max-per-run`) and a per-stem failure recorded without interrupting the others. The summary JSON is rewritten after each stem with `status` `done|failed|skipped` and the process exits with 1 when there is a failure. curl makes up to 2 retries with a 5 s wait; an HTTP 403/429 ends the batch at once, marks the rest as `skipped` with reason `cooldown` and, with `--project` given and a `work/queue.json` existing in it, records the cooldown in the queue — **always use `--project "$GB_PROJECT"` in the collector**, not `--config-output-root`, so the cooldown goes to the right project. When you see that, stop: wait for `resume_at`, recapture the URLs in the browser and only then come back.

For the yt-dlp routes, the base command already includes `--sleep-requests 1 --sleep-interval 3 --max-sleep-interval 8`; `GB_YTDLP_SLEEP=req,min,max` adjusts it. On the stock library APIs, an HTTP 429 with a `Retry-After` of up to 60 s is honoured once; above that the error reports the requested wait.

### 4. Enter the common B-roll flow

```sh
python3 "$GB_SKILL_DIR/scripts/gb.py" resolve --file "$GB_PROJECT/sources/instagram/01_REEL.mp4" --source-url "$REEL_URL" --creator "$CREATOR" --shot instagram-01 --project "$GB_PROJECT"
python3 "$GB_SKILL_DIR/scripts/gb.py" preview --candidate "$LOCAL_ID" --start 0 --end 5 --reason "Reel excerpt selected for review" --project "$GB_PROJECT"
python3 "$GB_SKILL_DIR/scripts/gb.py" review --project "$GB_PROJECT"
```

Windows PowerShell uses the same arguments with `python "$env:GB_SKILL_DIR\scripts\gb.py"`, `$env:GB_PROJECT`, `$env:REEL_URL` and `$env:CREATOR`.

For a Reel already imported through a reserved fragment browser attempt, associate the collector's merged MP4 with that record instead of dropping its discovery context:

```sh
python scripts/gb.py resolve --file MERGED_MP4 --source-url CANONICAL_REEL_URL --original-for IMPORTED_REEL_ID --original-conditions "Observed matching video/audio asset and duration; working representation only" --project PROJECT
```

The source URL must identify the same canonical Reel and the pair conditions must describe the actual capture. The local representation keeps its own measured quality/hash, the original Reel identity, public account/caption/date/language, query and fragment narration. Inspect and preview the returned local candidate. Linking records does not verify pairing automatically, grant rights or supply human approval. Existing unlinked local imports remain supported.

Use the returned local ID and a range that fits in the video. Check synchronization, identity and content visually; audio being present does not prove it is the correct audio. The candidate stays pending; do not self-approve. Approval always comes from a person: through the Storyboard (`import-review`) or through an explicit statement in the chat (`approve --by NAME --channel chat --statement "sentence"`, with `--statement` required on the chat channel). Never infer it from silence. Downloading the parts to inspect the media is preparation, distinct from the approved final cut.

### Installation test

`python3 scripts/getbrolls/instagram_pairs.py --help` on macOS or `python scripts/getbrolls/instagram_pairs.py --help` on Windows must work from the skill folder. The suite tests distinct local pairs, a real join, path confinement, public DNS pinning and duplicate audio detection. A local test does not prove a live capture/login/CDN; [Quality and evidence](QUALITY.md) identifies that evidence separately.

### Live evidence for this version

On 2026-09-15, the Chrome session the user pointed to opened the Reel `DcMXl1IPNtB`. Video and audio shared the asset `1474399414721222`; this folder's collector downloaded both through curl, merged them and verified an MP4 of 50.226009 s, 1076×1912, H.264/yuv420p and AAC. A full FFmpeg decode passed, a visual frame was inspected and the CLI generated a 5 s preview with the decision pending. Signed URLs/configs stayed only in a private temporary folder, outside the skill. That evidence replaces the earlier pending item caused by the extension UI.

## Instagram — recovery and audit

Download and organize Reels in the SceneQuarry flow: capture direct CDN URLs as `*_video.conf` + `*_audio.conf` pairs, download the separate parts, merge them with `ffmpeg` and validate that the final MP4 has the correct video and audio.

### When to use

Use it when:

- `yt-dlp` fails on Instagram with `empty media response` even with cookies.
- There are curl configs generated by a browser/devtools for Reels.
- Duplicate/swapped audio is suspected in a local MP4.
- An organized redownload of Reels is needed before transcribing, doing curated/tagged work or learning format/motion.

### Operational reference

The complete process is documented in:

[Capture and download process](#instagram--browserplaywright-two-streams-and-mp4)

See the reference before changing the module. The private files stay in the project's work folder:

`<project>/work`

Do not copy signed CDN URLs into the skill. They expire, can carry a session/signature and belong to the working material, not to the skill's runtime.

### Main script

Use:

`$GB_SKILL_DIR/scripts/getbrolls/instagram_pairs.py`

Dependencies:

- Python 3.11+ (`python3` on macOS; `python` on Windows)
- `curl`
- `ffmpeg`
- `ffprobe`

The script never prints the signed URL; it only shows the source `.conf` file and the destination.

### Single reel flow

For one pair of configs:

```bash
python3 "$GB_SKILL_DIR/scripts/getbrolls/instagram_pairs.py" \
  --video-config /path/to/01_CODE_video.conf \
  --audio-config /path/to/01_CODE_audio.conf \
  --output /path/to/output/01_CODE.mp4 \
  --parts-dir /path/to/work/instagram_parts \
  --project /path/to/project \
  --config-output-root /path/to/root_that_resolves_conf_output_lines \
  --summary-json /path/to/output/01_CODE.summary.json
```

### Batch flow

For a folder of configs:

```bash
python3 "$GB_SKILL_DIR/scripts/getbrolls/instagram_pairs.py" \
  --config-dir /path/to/curl_configs \
  --output-dir /path/to/outputs \
  --parts-dir /path/to/work/instagram_parts \
  --project /path/to/project \
  --config-output-root /path/to/root_that_resolves_conf_output_lines \
  --layout auto \
  --fail-on-duplicate-audio \
  --summary-json /path/to/outputs/instagram-download-summary.json
```

Layouts:

- `auto`: keeps a username subfolder for stems in the `<username>_<rank>_<code>` format and uses a flat output for `<rank>_<code>` stems.
- `student`: forces the output `<output-dir>/<username>/<rank>_<code>.mp4`.
- `flat`: always writes `<output-dir>/<stem>.mp4`.

### Reusing the configs' outputs

The config can record `output = "work/..."`. By default, the module tries to reuse that file if it already exists, resolving the path through `--config-output-root`. If it does not exist, it downloads through the `.conf`'s signed URL.

Use `--force-download` when a redownload from the signed URL is mandatory.

Use `--no-prefer-config-output` (to also invalidate parts already saved, use `--force-download` or a new parts-dir) when the file `output =` points to is suspicious and must not be reused.

### Duplicate-audio gate

Always use `--fail-on-duplicate-audio` in batch. That gate extracts the AAC from the outputs and fails if two final MP4s have the same audio SHA-256, preventing different videos from receiving the same stream by mistake.

For a manual audit:

```bash
for f in /path/to/videos/*.mp4; do
  tmp="$(mktemp -d /tmp/getbrolls-audiohash-XXXXXX)"
  ffmpeg -nostdin -v error -i "$f" -map 0:a:0 -c copy "$tmp/audio.aac"
  shasum -a 256 "$tmp/audio.aac"
  rm -rf "$tmp"
done
```

### Recommended organization in the project

Keep the final media in a source folder; never overwrite without a backup:

```text
<project>/sources/instagram/<profile>/<rank>_<code>.mp4
<project>/sources/instagram/<profile>/<rank>_<code>.summary.json
<project>/work/instagram_parts/<stem>_video.mp4
<project>/work/instagram_parts/<stem>_audio.mp4
```

When the media replaces a buggy version, first create a backup with a timestamp/slug inside the track or next to the file:

```text
<file>.backup-audio-bug-YYYYMMDD-HHMMSS.mp4
```

### After the download

Run in this order:

1. `ffprobe`/summary JSON: confirm the video and audio streams.
2. Hash gate: confirm that audios that should be distinct did not duplicate.
3. Transcription: `the transcription step configured in the project` or the corpus's specific flow.
4. Curation/tagging: recreate derivatives from the correct transcript.
5. Record: save the summary, commands and evidence in the track's journal.

### Security

Do not read or print cookies, `.env`, browser credential stores or tokens. Use signed CDN URLs already captured in `.conf` as a temporary operational source. The collection request authorizes capturing the post's URLs in the indicated session. Reuse that authorization; ask for access only if a needed session/authorization is missing. The capture is temporary and operated by the agent, as in the [Instagram through the browser](#instagram--browserplaywright-two-streams-and-mp4) section.

## Graphics

### Saved image references

Open Storyboard through the local `serve` command. On a planned scene choose **Prepare first version**; on the current preview choose **Needs changes** or **Edit references / instructions**. Describe what to adopt in **What to change**, optionally choose **References**, confirm the request and click **Save decisions**. One request accepts up to eight PNG/JPEG images or MP4/H.264 videos, with stable labels **R1**, **R2**, etc., including when filenames repeat. Explain their intended use and any video interval in the prompt. A directly opened HTML page keeps ordinary JSON review, but cannot transfer new media into the project.

The editor shows the **active references for future changes**, with earlier original instructions available on demand. A text-only follow-up retains the active files and unrelated instructions. **Remove Rn** changes the future set; **Replace Rn** preserves that label while binding the replacement's actual SHA-256, even when filenames match. Add files without replacing the others, or remove all files explicitly. Each instruction keeps its original label/hash bindings. New prose supersedes only the requirements it actually addresses in its stated scope: the managing agent records the effective resolution, retaining unrelated constraints and exceptions. There is no automatic local-over-shared or shared-over-local priority. Existing factual, narration, timing and media declarations continue through their normal workflows.

An old displayed version shows its own **frozen references and instructions** with editing disabled. Viewing it does not restore an old active set or move a draft. Select the current version to edit, or explicitly select an older saved version through `graphics-select` before restoring that context. New drafts bind the active-state SHA as well as the assignment/version and review epoch; upload, save and import refuse a stale base rather than overwriting a newer edit. The active history lives outside the frozen assignment. Unchanged saves/imports retain the original request identity. Existing approvals on other scenes are not resubmitted merely by saving this request.

Each image may be at most 16 MiB / 20 megapixels; each video at most 64 MiB, 3840×2160 (either orientation) and 120 fps; the request total is 128 MiB. Actual content, container, codec and measurements are checked, with a complete decode before admission. Video probing has a 15-second timeout and full decoding a 120-second timeout; temporal sampling uses the existing bounded media worker (180 seconds). These are finite processing limits, not a one-minute duration rule. Supported originals are copied unchanged: no silent trim, downsize or re-encode. Browser videos have native playback and range requests; a decoding failure shows an explicit preview limitation. The agent can still inspect the copied original with the local media tools.

The previews first say **selected, not saved**, then distinguish uploaded bytes from a request saved in the project. You can remove a selected file before saving; remaining labels keep their identities, including gaps, so an instruction about R3 still names the same video. A transfer/save failure retains the draft and successful transfers for retry; the request becomes saved only after every selected attachment and the review JSON have been committed. Downloading ordinary JSON is not a substitute for media transfer. A repeated identical save/import reuses the same request. The copied originals survive moving the external files. Changed/missing project bytes, changed assignments, stale versions and foreign targets are refused without retargeting.

After saving, ask the managing agent in chat to process the request. `import-review` and `status` expose its original prompt and content-bound `references`, preserving the legacy singular `reference` format. A pre-render request has `kind: authoring`, the assignment signature and no reviewed version; a revision retains its actual reviewed version. Inspect every saved file first. For each video, resolve the prompt's original source interval or explicit whole-clip request. If its meaning materially affects the result and is ambiguous, clarify it in chat; do not substitute the first seconds, a poster or a shorter interval.

Run `graphics-reference-inspect --request ID --label R2 --wording "exact original interval wording" --start 3 --end 5 --project PROJECT`, or use `--whole` for an explicitly requested whole clip. It saves a timestamped contact sheet, source hash, resolved bounds, original wording, sample cadence and limitations; `--frames` accepts 3–24 samples (default 12). Open and inspect the actual sheet and, where needed, play the original video or request closer samples. The reported times are sampling targets; frame-rate rounding applies. A sparse contact sheet does not establish fine motion between its samples or audio meaning. The deterministic record can be reused only while its evidence remains intact.

Then save a bounded analysis JSON (up to 2 MB) and use `graphics-reference-apply --request ID --file ANALYSIS_JSON --project PROJECT`. Context-aware requests (`reference_change` in status) require `effective_instructions`, the actual resolution of the original instruction history, current prompt and any scoped exceptions. Its ordered `analyses` array needs one entry per label with `label`, actual `analysis`, and explicit `limitations`; every video also needs `inspection` naming its generated project-relative `inspection.json`. For example:

```json
{"effective_instructions":"Blue accents and the inspected motion interval; preserve our facts and narration.","analyses":[
  {"label":"R1","analysis":"Adopt the inspected blue accents; retain our values.","limitations":"Still image; no motion inferred."},
  {"label":"R2","analysis":"Use the observed pacing of the selected interval.","limitations":"Twelve low-resolution samples; inspect playback for motion between samples.","inspection":"graphics-data/reference-inspections/RECORD_SHA256/inspection.json"}
]}
```

Use `{"label":"R1","reuse":true}` for an unchanged file with intact actual earlier analysis. A text-only follow-up can use `--analysis "effective instructions retaining unrelated requirements"` to reuse all such analyses. New/replaced files require actual inspection; a new requested video interval needs a new inspection. Inherited temporal evidence keeps its original request, prompt, source SHA and interval rather than being relabelled as a fresh inspection. Legacy singular images retain their original `--analysis` contract, and legacy plural requests use the earlier JSON without `effective_instructions`. Older exchange files keep their identities; an unbound legacy edit after context-aware changes must be reconciled through a freshly generated Storyboard. The analysis command saves actual host inspection without a semantic service or render. Continue authoring without a routine analysis-approval step, run `graphics-render`, then `graphics-request-complete --request ID --version VERSION --outcome "actual result" --project PROJECT`.

The new version freezes all reference bytes, original prompt, per-file analysis, resolved intervals and sample sheets independently of the rendered composition. A reference is a design example by default and does not supply factual values or grant usage rights. Existing narration, verified data, old versions and their signatures remain intact, and the new result needs its own human approval. Saving/uploading/importing or opening the page never starts semantic analysis, rendering, paid requests or delegation. Technical file checks, actual agent inspection, and human visual acceptance remain separate evidence.

For explicit inclusion (for example, “Put R2 behind our graphics”), reuse the existing local media path: `resolve --file` the saved project original, create the requested `preview`, record the actual received human selection and use conditions with `approve`/`permit`, and obtain the selected `fetch` output. Uploading a design example alone grants none of these decisions. Use the existing [background payload](#graphics) and normal source/local clock and material-use gates; the current composition-media limits still apply. The requested interval must fit the scene and the existing media path; do not silently shorten it.

Add optional `composition` to the analysis JSON with `label`, the exact original inclusion `instruction`, and the existing `background` payload. The command checks the registered candidate's original SHA-256 against that labelled copied file, validates its actual local bytes, normalizes the background through the existing permission/provenance path, and requires its source bounds to equal the inspected video interval. It binds both atomically. Subsequent rendering/completion refuses a different background binding. Design-only originals and inspection sheets stay out of editable delivery. Only permitted composition dependencies enter the source package; restricted raw composition media keep the existing separately-held reconstruction workflow. These checks do not replace viewing the actual rendered inclusion or approving the exact resulting version.

An unchanged explicitly included background remains bound to its original bytes, source clock, permission and inclusion instruction during later style/text edits. Removing a file from the future design-reference set does not silently remove independently registered composition media. If the prompt changes that inclusion, update the normal background declaration and record the actual new composition binding; `composition:null` detaches the old reference association and leaves the independently registered background declaration intact.

### Shared reference changes

Scene scope is the default. Check **Apply to other scenes as described in the prompt** only for an explicit shared request. Saving/importing leaves it unresolved and idle. After chat activation, the managing agent resolves the prompt's concrete affected occurrences and exceptions, clarifying material ambiguity in chat. It records them once with `graphics-reference-scope --request ID --file SCOPE_JSON --project PROJECT`. The bounded JSON (2 MB) contains `resolution` and unique `targets`; each target has `occurrence_id`, its complete intended `references` array (copy the actual descriptors from status, retaining unrelated files and resolving label conflicts), and the actual `instruction` for that scene. Include the source occurrence with exactly its saved effective references. Synthetic no-reference example:

```json
{"resolution":"Change labels in these two scenes; keep the second title large.","targets":[
  {"occurrence_id":"stat-01","references":[],"instruction":"Use neutral labels."},
  {"occurrence_id":"stat-02","references":[],"instruction":"Use neutral labels; preserve the larger title."}
]}
```

Resolution saves exact target versions or initial-assignment signatures, context bases, original prompt, per-target applications and deterministic requests atomically. It performs no analysis or rendering. Process targets sequentially, recording effective instructions and actual per-file analysis, then a separate descendant/version outcome for each. Reuse intact completed work and unchanged narration analysis. `status.graphics.reference_scopes` and the reference editor show `unresolved`, `incomplete`, `conflict` or `complete`, plus each concrete target and outcome. Completing the source alone cannot complete the group. Retry/import/continuation reuses this fixed list; later scenes are not added and newer versions are not substituted. A changed scope needs a new request. A target conflict stays visible while independent targets can continue. Every changed result still needs its own human approval.

### Recover interrupted reference work

Keep the browser draft after a transfer or save error and retry the same request. Successful attachment transfers are retained. A request is saved only when every selected attachment and its complete decision JSON are committed. If the connection breaks after publication, the page says the save was **not confirmed**: it may already exist. The identical retry returns the same durable submission file, ignoring only the export timestamp, even after later saves or target changes. It acknowledges that original target; it does not move the request to the current version. A conflicting or changed saved file is preserved and refused. Private staging files are neither saved requests nor served originals.

Write commands take the project lock one at a time; a command that finds it busy waits for it (default 600 s, `GB_LOCK_WAIT_S`, 0 restores the immediate refusal) instead of failing, so parallel agents on one project queue rather than retry. If a writer still holds the lock after that wait or a journal transaction is pending, saving refuses without recovering or overwriting it. Finish the interrupted write with the original CLI operation, then retry. CLI failures distinguish `state_committed` from `recovery_pending`: a saved transaction can be recovered once by the next write command. `status` reports the visible committed state and `graphics.reference_recovery_pending` without acquiring the writer lock, replaying the journal or creating project files. If import committed but page regeneration failed, regenerate `review`; preserve the originals, events and journal rather than resetting the project.

After chat activation, use `graphics-continue --request ID --project PROJECT` to continue one exact saved reference request, or only the concrete targets already fixed for its shared scope. Read `status.graphics.reference_work` first: `analysis_required` needs actual saved file analysis, `scope_unresolved` needs a concrete shared resolution, and `stale` needs reconciliation of its original assignment/version/context. `blocked` identifies changed/missing/unsafe originals, temporal evidence or saved output. Preserve those files and recover the known originals or create an explicit new request; continuation does not silently adopt replacement bytes or create a duplicate result to hide corruption. The reference editor also shows an attention message for blocked evidence.

`ready_to_continue` means the request's context was applied. Continuation can recover a durably verified render into the same version, or return `result_ready`/`processed` with `action: reused` for an intact matching result. It does not rerender completed targets, reset repair counts, submit/poll narration, or launch a semantic analysis service. When `completion_required` is true, record the actual matching result and outcome with `graphics-request-complete`; reuse alone does not invent an outcome or human approval. Independent shared targets can proceed while another waits, and changed evidence makes the group conflicted even if an earlier outcome recorded completion. The project retains original prompts, reference hashes, intervals, effective instructions and per-target results for a later context to reconstruct.

### Selected maps and custom authoring

Local rendering and source-package rerendering use the prepared browser for both composition selection and frame rendering. Neither step downloads a browser. If the recorded executable is missing, prepare it explicitly before retrying; a package path does not select another browser silently.

Assign `--template map` or `--template custom`, then save `graphics-content --occurrence ID --file JSON --project PROJECT`. Both use the existing facts, timing, effects, retained versions, Storyboard and delivery gates. Content fields are defined in `schemas/graphics-content.schema.json`; runtime validation additionally binds source bytes, selected geometry, label facts and narration clocks.

Every content record has integer `schema_version: 1`, `kind`, bounded `title` and `caption`, and one to six `beats` with unique `id`, `label`, `fact_id`, and increasing `at_s`. For explicit occurrence timing, `at_s` uses the original narration clock and stays inside its start/end. When VO is unavailable, assign `--timing estimated --duration SECONDS`; beat times use a draft clock from zero up to, but excluding, that duration. These renders show an estimated-draft label, retain null narration bounds and cannot be delivered even after visual approval. Supply explicit timing and rebind the beats to the narration clock for a subsequent version. Saving content does not approve it; unresolved facts and questions stop only that occurrence. Each sourced beat label must equal its saved fact definition. New content or source bytes require a new version and renewed approval; old snapshots stay intact.

For a map, save a selected WGS84 GeoJSON FeatureCollection under `graphics-data/`, with unique string feature ids. Declare its `data_ref`, actual `data_sha256`, ordered `[west,south,east,north]` `bounds` and contained `focus`, plus one `layers` entry per beat (`feature_id`, `label_point`, `geometry`, `treatment`). Embedded geometry must exactly match the selected file. Polygon rings are closed, bounded to 10000 points per layer; MultiPolygon holes are retained. Antimeridian-crossing bounds are refused. The editable equirectangular camera interpolates to the focus; it is not an area or distance measurement. Declare `geography`, `recognized`, `claim` or `illustrative` from the actual evidence. Claims receive dashed amber outlines. Hollow Point markers are illustrative, never actual facilities. Research the legal/reference-date basis before calling a border recognized; a de facto dataset does not supply that conclusion.

For manual custom authoring, save one locally authored, reviewed JSX entry exporting `AuthorScene`. Declare its `source_ref`, actual `source_sha256` and editable JSON `data`; the framework passes the saved scene, local beat frames and other frozen props. The entry is executable authoring code, not a sandbox: review imports and side effects, use the installed React/Remotion runtime and frozen local assets, and keep credentials and originals out of it. `references/graphics/ProcessScene.jsx` and `RelationshipScene.jsx` are editable starting examples with four-stage and three-node layouts. Copy an example explicitly into the project's `graphics-data/` before editing it. They remain custom compositions, not generalized process/network templates. Qualitative motion is labelled conceptual; record source-backed labels and arrow meaning without unsupported ratios, speeds, equipment layouts or amounts.

Attach the selected data/code as `--asset-ref` at assignment and register its content-bound `--material-use` declaration with `rendered_use`, `raw_redistribution`, `evidence` and `conditions`. This editable route requires explicit permitted finished-video use and raw code/data redistribution; an unknown or restricted raw dataset is refused rather than copied into props/source packages. Other media/effects retain their independent held-asset workflow. Preserve provenance, reference dates and terms in graphics facts. Source input changes require explicit rebinding of the actual hash and permission; continuation never adopts occupied foreign files.

### Specialist context and acceptance

Follow [Sequential graphics production](../references/graphics-workflow.md) in one managing context; subagents and host delegation are not required. `graphics-handoff --occurrence ID` can save an immutable recovery packet and a content-bound checkpoint, without launching an agent or rendering. It contains the original assignment, shared style/profile, versions, input hashes, questions and consumed repair count. Existing `--host-context` labels remain historical evidence; recover from the packet and current status without inventing a new context. `--request ID` binds an unprocessed saved revision to its exact current reviewed version; older versions must be explicitly selected first. Saved requests are processed only after chat instruction. Status and page viewing remain read-only; handoff/review CLI commands save state under the project writer lock.

The five concept types are checked with separate evidence: numeric, timeline, geographic map, custom process and custom relationships; saved versions/VO/effects and editable sources; sequential continuation; editorial decisions; full-recording live Inworld; actual Windows Resolve import, playback and placement. The accepted bounded pilot uses the supplied narration for one numeric and two timeline occurrences. Map/process/relationship outputs retain estimated timing and visual approval only. The [pilot checkpoint](GRAPHICS-PILOT-ACCEPTANCE.md) records that boundary; missing VO does not become invented audio or final delivery eligibility. Synthetic worker tests and synthetic Remotion renders establish technical behavior only. Keep private recordings and pilot evidence outside the source tree. Do not infer human approval, paid authentication, live STT, Resolve acceptance or GitHub CI from local tests.


Optional local Remotion rendering for numeric and timeline scenes. Graphics are explicit project records in `manifest.json`, never invented candidates or providers. Ordinary collection does not require Node modules under `scripts/graphics`.

Tested pins: `remotion`, `@remotion/renderer` and `@remotion/bundler` **4.0.534**; `react` and `react-dom` **19.3.0**; optional `@fontsource/ibm-plex-sans` **5.3.0** (OFL-1.1). Coordinator installs that optional tree with `npm ci --ignore-scripts --prefix scripts/graphics` after the worker is stable. Do not add `@remotion/cli` when the Node renderer API is enough.

`--scene` is the authored scene identity: different numeric concepts are different scenes, and the same scene may recur on several occurrences. `--template numeric-stat` selects the `NumericStat` composition and is independent of that scene id. Original chapter context and narration keep harmless line breaks.

To revise an existing occurrence into another composition, repeat `graphics-assign` with the same `--scene` and `--occurrence`, the new `--template` and explicit `--replace-template`. Retained versions keep their original compositions, sources, timing and decisions; rendering creates a descendant version requiring fresh approval. The pending assignment drops incompatible timeline/custom/map content and waits for the new content, preserving common facts, audio, alignment and consumed repair attempts. Without this flag, a template change is refused. Selecting an earlier version still selects that version's own frozen composition.

```powershell
python scripts/gb.py graphics-doctor
python scripts/gb.py graphics-doctor --prepare-browser
python scripts/gb.py graphics-style --project "$env:GB_PROJECT" --family documentary --note "proposed documentary draft"
python scripts/gb.py graphics-assign --project "$env:GB_PROJECT" --scene units-count --template numeric-stat --occurrence stat-01 --chapter ch-1 --chapter-context "surrounding chapter text" --purpose "show the count" --narration "original scenario line" --timing estimated --duration 3 --value 12 --unit units --label "Synthetic count" --claim-status synthetic --asset-ref clips/bound.mp4 --material-use '{"ref":"clips/bound.mp4","rendered_use":"permitted","raw_redistribution":"restricted","evidence":["license excerpt"],"conditions":"Finished-video use only"}'
python scripts/gb.py graphics-render --project "$env:GB_PROJECT" --occurrence stat-01
python scripts/gb.py review --project "$env:GB_PROJECT"
python scripts/gb.py graphics-approve --project "$env:GB_PROJECT" --occurrence stat-01 --version v1 --by NAME --statement "exact human sentence"
python scripts/gb.py graphics-select --project "$env:GB_PROJECT" --occurrence stat-01 --version v1
python scripts/gb.py graphics-request-complete --project "$env:GB_PROJECT" --request REQUEST_ID --version v2 --outcome "what the specialist did after chat instruction"
python scripts/gb.py graphics-facts --project "$env:GB_PROJECT" --occurrence stat-01 --file "brolls/facts-stat-01.json"
python scripts/gb.py graphics-fact-resolve --project "$env:GB_PROJECT" --occurrence stat-01 --conflict c-bridge --decision accept_correction --by NAME --statement "exact editorial sentence already received"
python scripts/gb.py graphics-sound-import --project "$env:GB_PROJECT" --sfx whip --asset whip-1
python scripts/gb.py graphics-audio --project "$env:GB_PROJECT" --occurrence stat-01 --file "brolls/audio-stat-01.json"
python scripts/gb.py graphics-background --project "$env:GB_PROJECT" --occurrence stat-01 --file "brolls/background-stat-01.json"
python scripts/gb.py graphics-timing-resolve --project "$env:GB_PROJECT" --occurrence stat-01 --candidate c0 --by NAME --statement "exact human sentence already received"
python scripts/gb.py graphics-timing-resolve --project "$env:GB_PROJECT" --occurrence stat-01 --start 12.0 --end 15.5 --by NAME --statement "exact human sentence already received"
```

`graphics-doctor` is read-only like `doctor`: it does not create `brolls/` or take the exclusive lock. `--prepare-browser` is the explicit step that may download the chosen local Remotion browser and records the actual executable. `graphics-render` probes that prepared runtime, refuses downloads even after a stale marker, and will not use a network font. Local clip fonts load with Remotion `staticFile` from the frozen `publicDir`; a font load failure cancels the render. Missing packages fail with the `npm ci --ignore-scripts --prefix scripts/graphics` command before any version directory is created.

Template text on screen (eyebrows such as CHRONOLOGY, claim and timing marks, timeline and map footnotes) follows the video's language from `BRIEF.md` `source.language`, which `import-beats` fills from the approved beat file. English and Spanish are available (the channel publishes in Spanish); another language keeps English and the render summary says so. A non-English render records `screen_language` and the exact `screen_text` strings in its frozen props, so an earlier version keeps what it was rendered with. Editorial text you supply (values, labels, titles, source titles) is shown as written.

A new project defaults to 1920×1080 at 30 fps. An existing project that already has collection records must pass `--confirm-fps`; fps is never inferred from footage. Estimated timing stores duration only and is marked as an estimated draft; it does not invent VO start/end. Explicit timing keeps the supplied narration seconds and stores frames with one convention: `frame = floor(t * fps + 0.5)` for `t >= 0`, error at most one frame. Remotion receives those integers.

`graphics-style` appends a proposed documentary revision (dark ink/paper, restrained accent, large tabular numerals, editorial labels, calm sequential reveals). It never overwrites the only shared style record and never marks the proposal approved. `graphics-assign` still records `synthetic` or `unverified_scenario` display values. `graphics-facts` attaches researched evidence from a bounded project JSON file (`values`, `sources`, optional `conflicts`). A source `url` is a citation and is never fetched: public `https` or `http` (some official sites, such as kremlin.ru, publish only over http), without credentials or signed parameters; the saved `data_ref` copy and its sha256 carry the integrity. The primary researched value/unit and `claim_status=sourced` are applied only when evidence and conflict requirements are ready. Draft `status` and Storyboard still list `facts_not_ready` and unresolved conflict blockers for that occurrence before a complete version exists. When previously sourced evidence later becomes unresolved, displayed props return to the original assignment values (the CLI default `—` unless `--value` was supplied); narration text is not parsed for a number. `accept_correction` uses that researched number without rewriting original narration. `keep_scenario` keeps the original displayed value and shows researched figures as visible context, not proof the narration agrees. `defer`, unresolved and stale conflict decisions always block delivery for that occurrence, including when `facts.required` is false. Optional incomplete research without a contradiction cannot claim sourced and does not by itself block delivery. `graphics-fact-resolve` records an already received editorial choice; it does not invent approval. These commands do not crawl the web, launch a researcher, or treat a synthetic fixture decision as live editorial acceptance.

Numeric sourced clips display the primary value's recorded source titles as the on-screen caption; sourced timelines display their recorded source titles. Include the publication date and an appropriate source acknowledgment in those titles; keep reference periods and units explicit. Workflow status remains available in Storyboard metadata. Changing a source caption affects the next saved version and preserves the captions and original narration of earlier versions.

`--material-use` is repeatable JSON, one object per `--asset-ref`/`--evidence-ref`. `rendered_use` is finished-clip appearance (`permitted`/`restricted`/`unknown`). `raw_redistribution` is whether the original bytes may be copied into `entrega/` (`permitted` copies under `refs/`; `restricted` stays in `separately-held.json` and needs `--held-ref` at rerender). Include `evidence` and `conditions`; optional `sha256` must match the confined file; optional `candidate_id` binds a project candidate. Path presence is not permission.

`graphics-background --occurrence ID --file JSON` attaches one confined project video or photograph to the current assignment. Reuse a saved project candidate first. A missing background is an affected-scene need that names the existing search, inspect and preview route; it does not start a new provider, substitute generic footage, or claim native 1080p source quality. `--file` is the same 2 MB regular-file bound as facts/audio and must stay inside the project tree. The JSON object requires `candidate_id` and `ref` (`previews/` or `clips/` only). Optional video `source_start_s`/`source_end_s` select an original-source interval already present in that cut. `fit` is `contain` when omitted, or explicit `cover`. Optional `sha256` must match the actual confined bytes; a wrong hash fails rather than adopting changed media. Optional `suitability` is an already received `{by,statement,at}` decision. Optional `material_use` uses the same `rendered_use`/`raw_redistribution`/`evidence`/`conditions` object as `--material-use`; optional `sha256` there must equal the selected file. Missing suitability or permission remains a labelled draft. Working preview access, visual suitability, candidate human approval and permitted final use stay separate facts; composition rendering does not invent any of them.

Synthetic example only (placeholders; not an actual editorial or license approval):

```json
{
  "candidate_id": "local:SYNTHETIC-BG-VIDEO",
  "ref": "previews/synthetic-bg.mp4",
  "fit": "contain",
  "source_start_s": 3,
  "source_end_s": 5,
  "suitability": {
    "by": "NAME",
    "statement": "Synthetic fixture suitability only; preview access is not final use.",
    "at": "2026-10-11T00:00:00Z"
  },
  "material_use": {
    "rendered_use": "permitted",
    "raw_redistribution": "restricted",
    "evidence": ["Synthetic fixture rights evidence; not an actual license approval."],
    "conditions": "Finished-video use of the selected background."
  }
}
```

Omit `source_start_s`/`source_end_s` for a still photograph. The saved record stores probed `kind` (`video` or `image`), actual `width`/`height`/`bytes`/`sha256`, representation size, original provider/`source_id`/`source_url`, and clocks: `source_start_s`/`source_end_s` on the original recording, `representation_source_start_s` as the recorded start of an already-cut output, and `local_start_s`/`local_end_s` as offsets on the selected file. Do not confuse source, local-media, narration and scene clocks. Unknown mapping is `clock_state=unresolved` and blocks that occurrence. Still images keep `clock_state=not_applicable` with no fabricated interval. FullHD composition size is not proof that the source is native 1080p. Unsafe refs (lexical traversal, absolute/drive/UNC/URL, alternate streams, reserved names, symlink/junction/reparse ancestors) are refused before any copy. `status` reports saved hash, clock and permission facts read-only (`recover=False`) without mkdir, recovery or the writer lock. Opening the generated Storyboard page is read-only: it does not extract, match or transcribe, and it does not recheck those facts merely because HTML is opened. The public `review` CLI regenerates `brolls/review.html` and uses the existing write-command lock/journal.

`graphics-timing-resolve --occurrence ID` records an already received alignment correction on a saved match: either `--candidate ID` (a stable candidate such as `c0`) or both `--start S` and `--end S` as a narration-clock override, plus required `--by` and `--statement`. Do not pass a candidate and an interval together. The command does not transcribe, invent timing approval, or retarget a frozen version. Binding is occurrence, scenario, recording, result, profile and review fingerprint; a stale or imported decision that does not match those identities is refused. The same actor, statement and choice against the same fingerprints is a no-op (`idempotent: true`, `retranscribed: false`) and does not duplicate journal events. Accepted explicit timing updates the pending assignment's scene duration. Scene-local cues and full-recording VO clocks must keep their declared semantics: a same-duration shift of full-recording VO still requires `graphics-audio` when `source_start_s`/`source_end_s` no longer match the new interval, and background coverage may need `graphics-background`. If remapping cannot preserve those declarations, the result reports an affected-scene repair (`audio_duration_repair_required` and related blockers) rather than silently dropping or clamping audio, effects or background. Earlier frozen versions, journal rows and files stay intact. A later `graphics-render` creates a new immutable version for review.

Each render persists a staging version first, then copies frozen templates, original assignment, style, referenced inputs, local font bytes/terms, `package.json`, `package-lock.json`, worker bytes and the verified Node/browser identity under `brolls/graphics/<scene>/<version>/`. Referenced `previews/` and `clips/` files keep their original relative paths under `inputs/refs/`; a copy that would overwrite another frozen input fails. The verified frozen worker is the process that runs, resolving optional packages from `scripts/graphics`. Render does not download a browser or a network font. It writes H.264 yuv420p CRF 18 Full HD using frozen `colorSpace` bt709 and `imageFormat` png for limited-range conversion, concurrency 1, into staging. Silent jobs omit `job.audio` and keep zero audio streams. Every new freeze includes `GraphicsAudio.jsx` and `GraphicsBackground.jsx` in declared source hashes, including silent, VO-only and absent-background jobs, because NumericStat imports them. When a background record is present, freeze copies the exact selected bytes to version-local `public/media/<safe-file>`, verifies the hash, and stores renderer props `{kind, src: "media/<safe-file>", fit, width, height, trim_before, duration_in_frames, muted: true}`. `trim_before` and `duration_in_frames` use the composition fps and `frame = floor(t * fps + 0.5)` (`frame_rounding=half_up_nonnegative`), not source fps or global narration time. The background is always muted; no scene background audio or VO may enter the rendered clip. Occupied frozen destinations are preserved. Asset rows keep the original `ref`, `frozen_ref` (`public/media/<safe-file>`), `sha256`, `kind=background`, `candidate_id` and retained provenance/use terms. When confined effect cues exist, freeze copies them to version-local `public/audio/`, `job.audio` is `{mode:effects,codec:aac}`, and verification requires exactly one H.264 stream plus one AAC stream, Full HD, yuv420p, bt709 and `ffmpeg -xerror`. A bounded VO excerpt may be published under `previews/` for Storyboard listening; it is never copied into `sound_cues`, job props, the delivered clip, source-package audio, or rerender config. Private VO paths stay out of public HTML. Core decode uses the decoded frame count, matching `r_frame_rate`/`avg_frame_rate`, exact fps and at most one frame of duration tolerance before copying `previews/graphics-<occurrence>-<version>.mp4`. Old three-file silent versions and four-file audio versions keep their own declared hashes. Viewing the Storyboard does not download effects and does not extract alignment excerpts; `graphics-sound-import` is the explicit command that materializes a named CC0 whip/whoosh/uiSwitch asset into `sounds/`, and `narration-match` / `graphics-timing-resolve` are the write commands that may publish bounded alignment previews. Public CLI audio tests use an offline worker that muxes the frozen cue files at their start/trim/gain; that is not Remotion renderer acceptance. Freeze or publish filesystem errors stay incomplete with diagnostics and do not reuse that version identity. Orphan version directories are skipped, never reused. Previous complete versions are never overwritten. A completed version records its parent in the same occurrence, without cycles or self-parenting, and is not human approval or delivery. Storyboard keeps a saved video paired with the frozen assignment from render time, shows original anchors beside that narration, and lists declared duration/frames plus explicit start/end and frame interval when present; estimated drafts keep duration only, without invented VO times. Background cards show selected provenance, actual dimensions, source/local clocks, suitability and use conditions. Alignment cards show state, original text, candidates with textual/anchor/order evidence and bounded playback, plus a matching override preview when a manual interval was accepted. Frozen version forms stay disabled and bound to that version's alignment; the current assignment exposes exactly one separately context-bound correction form (candidate id or start/end plus the exact statement already received) even when there is no pending delta. Current unrendered assignment changes, including new questions, anchors, background and alignment, appear separately. `status` does not label a changed unrendered assignment ready; `complete_versions` counts retained complete versions.

Input paths are resolved, including parent junctions/symlinks, Windows colon/ADS forms and case-insensitive collisions; outside files stay outside. `status` validates persisted graphics fields, bool identities, full frozen assignment/style/props, hash-to-payload consistency, required hash maps, safe reference mappings, hex SHA-256 hashes and parent/current-version relationships, and returns a controlled error without rewriting history or inventing missing frozen metadata. Missing, unreadable or racing narration result/recording files, a JSON array/null where a result object is required, or a confidence-bearing artifact are affected-scene blockers or CLI `ValueError`; they do not crash status or review. Relevant complete result identity keeps the exact boolean `timing_resolved`. Candidate review, `GETBROLLS_REVIEW.items`, the session token and the `previews/` + `clips/` allowlist stay unchanged. Authoring files under `brolls/graphics/` are not served. `status` remains `recover=False`: no tree creation, exclusive lock, journal recovery, rendering or network.

`graphics-approve` records an explicit human statement for one complete version (channel always chat) bound to the ledger `project_id`. A completed render still stores `approval: null`. Estimated drafts can be reviewed and approved; `status.graphics` distinguishes complete / reviewable / approved / deliverable and still blocks delivery for estimated timing, unresolved questions, assignment drift, missing or changed declared files (including frozen `job.json` composition/profile/duration/props/encoding and both the served and frozen `preview.mp4`), missing approval, a fresh changes request on that version, a project-identity mismatch, unclassified `asset_refs`, or required facts/audio that are not ready, or an explicit unresolved/deferred/stale facts conflict even when research is optional, or a background that is missing, changed, unsafe, duration-short, clock-unresolved, unsuitable or not permitted for finished use, or an alignment that is uncertain, missing, stale, truncated, or bound to a drifted recording/result/scenario/profile/correction. A later changes import keeps the former approval as a full historical decision and blocks delivery until a new explicit human approval of that same version; the saved request is not processed automatically. Unrelated occurrences keep their own decisions. `graphics-select` points `current_version` at an existing complete version of that occurrence without rewriting frozen code, video or inputs and without inventing approval or restoring the current assignment. Saved revision requests travel in the existing `import-review` exchange as optional `graphics[]` beside candidate `items[]`; graphics-only files may use empty `items[]`. Optional `alignment[]` rows bind to `id` `alignment:<occurrence>`, `signature`/`reviewEpoch`, occurrence, analysis/recording/result fingerprints and either `candidate_id` or `start_s`/`end_s` plus the exact statement already received. Mixed rejected and valid rows skip stale, oversized or mismatched alignment entries in one recoverable transaction; they do not retarget another occurrence or fabricate timing approval. Identical actor/statement/choice replay is unchanged. A request against a retained older version keeps its original target/text/scope and is reported stale when current_version or assignment no longer match; it is not retargeted. Identical processed reimports remain no-ops. Storyboard and chat approvals append the full immutable decision (project, scene, occurrence, version, statement, content, actor, channel, time) to `review_history`. Graphics comments/statements/request text share the 8000-character bound; an oversized graphics row is skipped while valid candidate rows in the same file still import. Saving, importing, listing or viewing a comment does not launch an agent or render. `status.graphics.requests` exposes saved requests. After the editor asks in chat, `graphics-request-complete` records the actual outcome against a complete descendant of the reviewed version in the original occurrence.

The Storyboard lists every retained complete graphics version on mixed and graphics-only boards. Each card shows version, parent and current-saved status, frozen video/narration/timing/anchors/context, current delivery readiness, and saved request target/state/outcome (including stale or ambiguous older targets). Historical approval is not labelled as current delivery readiness. Viewing or comparing versions is read-only: it does not restore assignments, record approval, or change the saved `current_version` (use `graphics-select` for that). The visible timing badge follows the selected frozen version (estimated draft vs explicit narration), while comparison labels keep each version's original seconds and frame intervals. Switching the displayed version resets an unconfirmed change-request confirmation; stored per-version text drafts and confirmed decisions stay separate, so an unrelated unconfirmed draft is never recorded as a request against another version. Pending or failed assignments cannot be approved; a changed result starts unapproved. Graphics decisions are pending, approved or changes (not candidate rejected/alternative). A concrete click records the exact-version decision; an optional comment is retained as the approval statement. Playback does not record approval. A revision request needs a nonempty comment of at most 8000 characters and defaults to scene scope; shared scope is explicit. Decisions are stored separately per row id, signature and `reviewEpoch`, so a changed result does not inherit another version's browser draft. Export writes the existing `templateVersion` 2 file with candidate `items[]` unchanged plus applicable `graphics[]` and `alignment[]`, keeping `requestId` when the request text/scope/target are unchanged and clearing it when those change. Graphics-only boards omit the candidate empty-state and still expose Save decisions, including `POST /__save` and the download fallback. If the project save fails, the storage status keeps “Could not save to the project; downloaded the file instead.” while the file downloads. The saved file is a request/decision record, not an approval import or job launch. Save decisions, then ask in chat to process revision requests. `deliver` writes the independent Full HD package, `timing.json`, editable sources and package-local `rerender.py`; restricted or unknown raw effect and background bytes, including frozen `public/audio/` cue copies and frozen `public/media/` background copies, stay out of the package and are reconstructed at rerender with one `--held-ref` original into temporary cue or media destinations that reference those bytes; a later restricted declaration for a shared original keeps the strictest raw restriction, while wholly permitted raw effect bytes remain under `public/audio/` and permitted background originals remain available as editable sources. Unresolved matching, estimated timing and unsettled background rights block that occurrence's delivery. `status` remains read-only (`recover=False`) and counts a graphic delivered only while that recorded package stays intact. Resolve import/playback, human mix, live listening and live STT remain subsequent work. Complete-recording transcription is `narration-analyze` / `narration-resume`. Full-track matching is `narration-match`; explicit correction is `graphics-timing-resolve`. The proposed documentary style remains a proposal, not human approval of a scene. A successful synthetic facts/audio/background/alignment render is not editorial, rights, mix, matching-quality or Resolve acceptance.

The default graphics card shows a readable scene title, the preview, paired VO when available, the full original scene passage and Approve / Needs changes actions. Every card keeps Version / Compare with controls; a comparison with no alternative version is disabled, while pending previews keep a disabled Version placeholder. A `Без озвучки` (no VO) badge beside the title follows the displayed version's actual paired audio preview, independently of its timing basis or sound effects. Estimated timing remains available in Details. Open the single `Details` panel for the selected/compared versions' context, sources, sound declarations, technical metadata, readiness and saved requests, or the current assignment's context-bound timing correction form. An optional comment can also be opened there; Needs changes opens a full-width comment field below its label and requires confirmation. Pending-decision boilerplate, repeated workflow instructions and internal scene/template identifiers are absent from the main card. Complete transcription records remain in their own closed section. These disclosures change presentation only: full text, exact-version decisions and retained media remain intact. Printing temporarily expands the details, includes every retained version and restores their previous open/closed state afterwards.

Passages longer than 240 characters show a short preview with `Читать целиком` (read in full); opening it reveals the complete unchanged passage. `Свернуть` (collapse) returns to the preview. This is a display choice and does not alter the saved assignment or its duration. Printing includes the full passage and restores the prior expanded/collapsed state afterwards.

Version numbers shown in a graphics card are local to that continuous occurrence: its first complete saved preview is `v1`, its next is `v2`, independently of other pieces or recurring uses of the same scene. Version / Compare with, preview captions, parent labels and comparison/request descriptions use this same numbering. Failed render attempts do not consume a displayed saved-version number; retained complete previews follow numeric creation order even after the project reaches ten renders. `Saved ID` in Details and the CLI/exported decisions keep the original project-wide identity. Renumbering the display does not rename files, change frozen inputs, reset approvals or retarget saved requests.

The summary counts each graphics piece once, using its current complete saved version (or the first retained complete version when none is current). Historical approvals and pending decisions remain available in Version / Compare with and exported decisions without affecting the current queue. Graphics shows one piece at a time: use Piece, the previous/next arrows and the position counter to navigate without changing the page address. Leaving a piece pauses its video, VO and alignment auditions, while retaining its selected versions, comments and decisions. Next pending advances through pending candidate clips and graphics pieces, selects the piece's current saved preview and displays its card. It skips reviewed items, wraps after the last item and is disabled when the queue is empty. Print/PDF and Save decisions include every piece and retained version; without JavaScript all cards remain accessible.

Review generation may use local FFmpeg to cache a representative poster from each unchanged saved graphics video. Before Play, the poster shows the animation's contents instead of its potentially empty first frame. Playback still starts from the original beginning with the same paired VO. Posters are derived preview images keyed by the video's actual hash, outside its frozen inputs; they do not change its approval or version. Existing posters are reused; missing or changed videos do not reuse stale images. If the optional decoder is unavailable, the native video controls remain usable. Opening the page does not run FFmpeg or alter the project.

### Continue saved graphics

`graphics-continue --project <PROJECT> [--occurrence <ID> | --request <ID>]` explicitly inspects assignments one at a time under the existing writer lock. `--request` selects the exact saved reference request or its fixed shared targets as described in [reference recovery](#recover-interrupted-reference-work). Without it, existing assignment continuation remains available. It reuses a complete version only after checking frozen artifacts, current assignment/timing/context/style, data bytes, template sources, worker and runtime/profile dependencies. It never submits or polls narration analysis. Unchanged transcript analysis stays saved; known pending or unknown paid outcomes still use the separate narration commands and never trigger blind resubmission.

A verified render interrupted during publication can finish the same version without executing the worker again. An interruption before a durable verified result retains the partial files and reports `repair_required`; it does not call them complete. A foreign publication destination or changed snapshot is preserved and reported. Local changes create a new version only for their dependent occurrence. Documentary `graphics-style` revisions update all assignments. Private pack changes update only custom assignments; old versions and approvals remain historical. A changed version always needs fresh human approval.

Save partial work with `graphics-checkpoint --occurrence <ID> --stage research|authoring|waiting|error --outcome "<actual outcome>" --ref graphics-data/<file> --project <PROJECT>`. Research/authoring needs actual saved files; their hashes and assignment context appear in `status.graphics.items[].work`. A checkpoint preserves work and evidence, rather than executing an arbitrary source file or proving a finished render. Waiting/error checkpoints and unresolved questions pause only that occurrence. Resume after explicitly updating the assignment or saving the next work stage.

After fixing a technical scene-code error, `graphics-render --occurrence <ID> --repair --project <PROJECT>` reserves a repair before execution. The existing manual `graphics-render` retry also consumes this allowance when the last render failed for the same assignment. At most two attempts are retained for the occurrence; continuation and reassignment do not reset them. The narrative assignment must stay unchanged for an explicit repair. There are no automatic code repairs or revision-request processing in continuation. A processed request retains its exact identity/outcome and remains a no-op on reimport. `status` and viewing saved review pages do not render, recover or acquire the writer lock. Write commands may append normal CLI diagnostics even when a result is reused.

### Dated timeline occurrences

Each occurrence has one to six milestones and a title of at most 90 characters. To keep context legible at Full HD, date/label limits are 60/120 characters for one or two milestones, 30/80 for three, 20/80 for four, and 20/50 for five or six. Longer text is refused before saving; shorten a label or use separate occurrences rather than hiding overflow.

Assign `--template timeline` with the same `graphics-assign` context/timing flags, then attach `graphics-timeline --occurrence <ID> --file <PROJECT>/brolls/graphics-data/timeline.json --project <PROJECT>`. The bounded file follows [graphics-timeline.schema.json](../schemas/graphics-timeline.schema.json):

```json
{
  "schema_version": 1,
  "title": "Synthetic chronology",
  "milestones": [
    {"id": "early", "date": "1900", "label": "First synthetic event", "fact_id": "early", "at_s": 10.4},
    {"id": "later", "date": "1950", "label": "Later synthetic event", "fact_id": "later", "at_s": null}
  ]
}
```

For an occurrence at narration 10–12 seconds, `at_s: 10.4` emphasizes its milestone at local frame 12 at 30 fps. These are narration-clock instants, not event durations. Context milestones use null; display spacing is illustrative and claims no proportional duration. One to six editable milestones keep labels legible. Preserve authored milestone order; timed emphasis must be distinct, ordered and inside this occurrence. Estimated drafts keep null instants and their visible estimated label. Retiming outside existing emphasis bounds requires an explicit new timeline file.

Non-synthetic dates and labels require existing `graphics-facts` evidence: each `fact_id` points to a saved value whose `value` is the displayed date and `definition` is the displayed label. Source references, reference dates, saved data hashes and permissions use the normal facts contract. Missing, changed or conflicting evidence pauses only that scene; original narration is retained after a correction. Synthetic test dates are visibly synthetic and are not research evidence. Storyboard labels a milestone with no `at_s` as context only (no narrated emphasis); timed milestones retain their actual narration seconds, including zero.

A recurring motif at distant narration passages receives distinct occurrence ids and independent versions/timing, even when `--scene` and milestone context are shared. Render, compare, request corrections, approve and deliver through the existing workflow. Timeline packages retain the exact template sources, editable milestone props, data/evidence, permitted media/effects and original placement times. Effects stay inside the Full HD clip and VO stays separate. Real pilot appearance, timing quality, listening and Resolve placement remain human acceptance gates.

## Narration analysis

Complete local voice-over transcription through Inworld's documented STT routes: asynchronous by default, or explicit `--sync` for a short complete recording. This saves original recognized text and word timestamps. Analysis does not match scenes, invent confidence scores, or treat a fixture transcript as live acceptance. Passage matching is the separate write command `narration-match`.

Use the already formatted `INWORLD_API_KEY` environment value as HTTP Basic. Do not base64-encode it again. Collection search does not use this key. Only `narration-analyze` and `narration-resume` contact the provider. `status`, `review`, `serve`, saving a comment and `import-review` never submit, poll, download, match or extract.

```powershell
python scripts/gb.py narration-analyze --project "$env:GB_PROJECT" --recording "C:\path\to\complete-vo.wav"
python scripts/gb.py narration-analyze --project "$env:GB_PROJECT" --recording "C:\path\to\complete-vo.wav" --language pt-BR
python scripts/gb.py narration-analyze --project "$env:GB_PROJECT" --recording "C:\path\to\short-complete-vo.wav" --sync
python scripts/gb.py narration-resume --project "$env:GB_PROJECT" --analysis na-1
python scripts/gb.py narration-match --project "$env:GB_PROJECT" --analysis na-1
python scripts/gb.py narration-match --project "$env:GB_PROJECT" --analysis na-1 --occurrence stat-01 --occurrence stat-02
python scripts/gb.py status --project "$env:GB_PROJECT"
python scripts/gb.py review --project "$env:GB_PROJECT"
```

`--recording` is a complete local headered audio file. This slice validates WAV headered PCM identity (`RIFF`/`WAVE`), RIFF chunk bounds and the actual complete PCM data payload before any provider call; header-only or truncated audio is refused. Duration comes from the validated payload. Other encodings are refused. Bounds: nonempty, at most 512 MB, `audioEncoding=AUTO_DETECT`. `--language` is an optional hint. `--analysis` is a saved identity (`na-N` when omitted). After a known failed job, a separate explicitly authorized attempt of the same recording and settings needs a new `--analysis`; completed history is not overwritten. A pending or unknown attempt blocks resubmission of the same recording/settings even under a new analysis name. Preserve it and use its saved operation for recovery when available. `narration-match --analysis` is a completed analysis identity from `narration-analyze`; matching does not assign `na-N`, transcribe, or contact the provider.

The command validates the recording, private snapshot and credential/config, then durably records submit intent. The default `POST https://api.inworld.ai/stt/v1/transcribe:async` sends multipart `transcribeConfig` JSON first (`modelId=inworld/inworld-stt-1`, `includeWordTimestamps=true`), then streams the file with its exact multipart `Content-Length`, without chunked transfer encoding. A returned operation name is saved immediately. `narration-resume` polls `GET https://api.inworld.ai/lro/v1alpha/{operation-name}` and downloads the signed transcript without Authorization.

`--sync` instead sends one request to `POST https://api.inworld.ai/stt/v1/transcribe`, with the same model/config and streamed multipart upload. Its conservative local audio cap is 8 MiB, leaving ample room for multipart config below the documented 16 MiB synchronous request limit; larger inputs are refused before submit intent or any POST. No trimming, chunking, polling, model change or automatic fallback occurs. The final `transcription` response enters the same transcript/word validation and storage used by asynchronous results. Its private durable receipt can recover a saved response after interruption before ledger commit, without a key or provider call. A lost response with no receipt remains unknown. Missing/corrupt completed synchronous artifacts cannot be fetched again because there is no operation handle; existing corrupt bytes are preserved. Switching `--sync` does not change recording/model/language identity: completed results are reused and pending/unknown attempts still block a new submission.

For an unknown submission with no operation handle and no retained response receipt, an editor may explicitly authorize **one deliberate retry**. Preparation sends nothing:

```sh
python scripts/gb.py narration-analyze --project PROJECT --recording EXACT_ORIGINAL --analysis NEW_ID --retry-of UNKNOWN_ID --sync
```

Inspect its exact recording hash, model/language, selected transport, one-POST scope and `confirmation_fingerprint`. Confirm that same command by adding `--confirm-retry FINGERPRINT --by REVIEWER --statement "Explicit authorization; the earlier unknown request may also be charged"`. This is a separate potentially billable request, not recovery of the earlier request. Obtain the editor's concrete authorization before confirming. The full recording bytes and settings must match the original attempt; changing transport is explicit and part of the confirmation. Known handles and retained receipts must use `narration-resume`. The new analysis journals its authorization and link to the original before submission, leaving the original unknown attempt unchanged. A repeated confirmation reuses/resumes that new analysis without another POST. Failure or interruption consumes the single retry; a new identity, a retry of the retry, or a restart does not reset it. Ordinary analyze/resume behavior remains unchanged. This exception has synthetic transport coverage; it is not evidence that a live retry has succeeded.

Inworld documents a payment-method requirement for [asynchronous file uploads](https://docs.inworld.ai/stt/async-transcription); that access condition is distinct from a positive credit balance. The [synchronous route](https://docs.inworld.ai/api-reference/sttAPI/speechtotext/transcribe) supports short recordings. A standard [API key](https://docs.inworld.ai/portal/api-keys) covers STT; Voice/Router write permissions govern voice/configuration changes and are not required for transcription. Local checks do not establish live access for a particular account.

`status.narration` reports recording identity (hash, duration, codec), analysis state, original text, word-timing summary and controlled errors. Storyboard shows the same public fields. Credentials, signed result URLs and private audio/receipt paths stay out of review JSON, logs, diagnostics and examples.

**Reuse and errors.** Unchanged recording bytes and provider settings reuse an intact completed analysis without a provider call and without requiring `INWORLD_API_KEY` merely to read local results. A changed recording or `--language` starts a separate analysis and keeps the old result. Pending, unknown, failed or completed attempts are not silently resubmitted. Timeout, disconnect or an invalid operation handle after intent is `unknown`; resume never POSTs. Known rejection is `failed`. Missing, expired or corrupt results stay unresolved and do not start a new paid job. When a completed analysis has a known operation and its local result file is absent, resume may restore that file through the saved operation; an existing corrupt file is preserved and reported as `ARTIFACT_CORRUPT`. Omitted zero-valued word times mean 0; bool, nonfinite, negative, reversed, out-of-recording bounds or globally backwards start/end times leave timing unresolved while keeping recognized text. Provider language and usage metadata accept only bounded safe scalar fields; nested objects, signed URLs and authorization material are omitted. Confidence is ignored. There is no exactly-once billing promise.

**Matching.** `narration-match --analysis ID` matches assigned original scenario passages to a completed full-track saved result `{transcript, words:[{word,start_ms,end_ms,segment}], artifact_sha256, timing_resolved}`. It does not call the provider, rewrite frozen versions, or copy a confidence field. Repeat `--occurrence ID` in the explicit narrative order to match, including a subset. That listed order is the matching-group context and is not replaced by dictionary insertion order. Omit `--occurrence` only when every assigned occurrence should match in stored order. Rematching or reordering an affected group invalidates obsolete group context without STT. Original scenario and recognized text are preserved; matching uses normalized copies, including Cyrillic punctuation and case, with neighboring anchors and sequence evidence.

States are `resolved`, `uncertain`, `missing` and `stale`. Repeated, omitted, reordered and competing passages stay visible as candidates or uncertainty rather than first-hit selection or a squeeze into chronological order. Only a uniquely supported, high-quality, order-consistent match may auto-resolve under the documented conservative domain rule. Candidates keep stable `c0`, `c1`, … ids, exact source `start_s`/`end_s`, original recognized text, word index bounds, textual/anchor/order evidence and a local matching `score` in [0, 1]. That score is not Inworld confidence. `transcript_sha256` is the complete recognized-result identity (original transcript, each word's original text/`start_ms`/`end_ms`/`segment`, `artifact_sha256`, and the exact boolean `timing_resolved`), kept separate from `scenario_sha256`. Scenario edits, occurrence-order changes or timing overrides rematch without retranscribing unchanged audio. A changed recording or result invalidates only its dependents. Malformed result JSON (array or null where an object is required), missing/unreadable/racing artifacts, or a confidence-bearing payload are actionable blockers or CLI `ValueError`.

Frame conversion uses one convention: `frame = floor(t * fps + 0.5)` for `t >= 0`, `duration_in_frames = max(1, end_frame - start_frame)`, original seconds retained, `frame_rounding=half_up_nonnegative`, error at most one frame. Explicit and estimated bases stay distinct; unresolved matching is not scene timing and blocks that occurrence's delivery.

Bounded candidate VO excerpts, and the matching override excerpt for an accepted manual interval, may be published under `previews/alignment-<occurrence>-<identity>.wav` only during `narration-match` or `graphics-timing-resolve`. Same-context reuse verifies the confined file, hash and bounded duration. Extraction, missing or occupied failures stay explicit; old bytes are preserved and are not served as a current candidate. Frozen evidence does not borrow current audio. The original recording is never served. `status` and Storyboard viewing never extract.

Storyboard offers play/seek of those bounded candidate and override previews with the existing mute/version/end/mobile/print protections. They are exclusive auditions of their own source intervals, which can differ from the rendered version: they pause competing media and are not synchronized to that version's effects video. Frozen version forms stay disabled and context-bound. The current assignment exposes exactly one separately context-bound correction form even when there is no pending delta. `graphics-timing-resolve` and `import-review` `alignment[]` record the human correction with the recording/scenario revision; stale fingerprints do not retarget. Public metadata never includes private paths, credentials or signed URLs. Examples in this guide are labelled synthetic placeholders. Live paid Inworld, actual VO matching quality on the pilot, Remotion renderer, Resolve and human editorial approval remain separate gates.

**Offline vs live.** Public CLI tests use a synthetic WAV and an explicit loopback HTTP fixture (`GETBROLLS_INWORLD_STT_TEST_MODE=1` with `GETBROLLS_INWORLD_STT_TEST_BASE` as a loopback origin). Those variables are not `GB_*` keys and are not loaded from `.env`. Test mode without a loopback origin fails closed; `TEST_BASE` is ignored unless test mode is exactly `1`, so production credentials cannot be silently routed to an arbitrary host. Fixture success is not live Inworld quality, not actual VO alignment, and not ticket-58 acceptance. A real `INWORLD_API_KEY` and the actual complete narration remain a separate human/live gate. Mock worker and synthetic matching proof is offline only; it is not paid transcription, fictional actual approval, or Resolve acceptance.

Private audio lives under `brolls/narration/private/audio/` and is denied by the review server allowlist (`previews/` and `clips/` only). Result artifacts are project-relative under `brolls/narration/results/`.

Storage paths are checked against the resolved project root and refuse symlinks or junctions. Before a new attempt writes a snapshot or submits audio, it checks the planned snapshot, result, receipt and temporary siblings. Occupied result/receipt or temporary files are preserved and block the attempt before any provider request. An identical existing snapshot can be reused. Existing invalid narration history is reported without replacing it.

## AI stills

One Storyboard can contain both AI stills and Remotion graphics. Their reference contexts and decisions keep their exact media/version targets when saved or imported together. Retrying an unconfirmed save or explicit AI launch keeps the original request identity; after a server restart, reopen the page for the current session. The earlier versions and pending requests remain available. Incomplete or ambiguously framed transfers are refused before applying an AI action or publishing a review submission.

The managing agent records original-scenario routing with `ai-plan --file JSON --project PROJECT`. Beat text must occur in the original scenario. Each AI beat needs a visual purpose and exactly three distinct textual scene alternatives. Economy mode is the default: descriptions first, then one still after an explicit launch. Images mode does not generate by itself. Changing comparison mode, choosing a description, typing, or saving does not call a provider and does not lower quality or switch billing. GPT subscription video is not available; video goes through the [Flow handoff](#google-flow-video-handoff). Each beat's visual route (footage, graphics, AI) is decided first by the [visual routes rubric](../references/visual-routes.md); AI never depicts a real identifiable person.

To use Antigravity from the ordinary Storyboard buttons, record `"still_provider": {"route": "antigravity-subscription"}` in the plan. Omitting this setup keeps GPT as the default. An explicit agent launch can instead use `ai-generate-still --beat ID --request-id NONCE --route antigravity-subscription --project PROJECT`; a separate `--model` is refused on both subscription routes. Use Antigravity when the GPT quota is exhausted or the author asks for it. It makes text-only stills: reference-guided launches and **Instruction → Apply** revisions are refused on this route and stay on GPT. Saved `grok-subscription` jobs from older projects stay readable, but launching that route is refused.

The adapter runs the installed Antigravity CLI headless (`agy -p`, one turn in the author's signed-in Google account) with no tool permission. It removes paid API keys (`GEMINI_API_KEY`, `GOOGLE_API_KEY`, `GOOGLE_GENAI_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`) from the child environment, so no key can replace the subscription. The CLI's image-generator subagent saves the image only in its conversation folder (`brain/<conversation>/` under `GETBROLLS_AGY_HOME`, default `~/.gemini/antigravity-cli`); the adapter copies the newest saved PNG/JPEG into the job folder. `GETBROLLS_AGY_BIN` pins the executable; otherwise `agy` is found on `PATH`. A turn that saves no image fails. Quota or upgrade text is a known rejection, never media. A lost turn is recorded as unknown and never resent; `ai-resume` only reads. The measured output was 1344×756, below Full HD ([QUALITY](QUALITY.md#antigravity-headless-still--2026-12-10)); actual retained dimensions remain the evidence of quality.

`ai-select` stores the chosen alternative, an optional comment and the comparison mode. Opening the Storyboard, typing a comment or selecting a description does not call a provider. Unfinished choices on other beats do not block a selected beat.

`ai-generate-still --beat ID --request-id NONCE --project PROJECT` freezes the selected scene, comment and agreed style, then starts one native ChatGPT subscription still through `codex app-server` JSON-RPC (`initialize`, `account/read`, `modelProvider/capabilities/read`, `thread/start`, `turn/start`). Completion requires a local `imageGeneration` item with `savedPath` and a decodable project copy plus original hash. A text answer, process exit or remote handle is not a still. Missing ChatGPT login, `imageGeneration: false` or `usageLimitExceeded` stay visible and never fall back to OpenRouter or API keys. A repeated identical `--request-id` reuses the saved job; changed inputs cannot reuse it. An unknown submit is recorded and `ai-resume` does not send it again.

Native image notifications can include duplicate inline base64 as well as the saved file. The transport admits up to 32 MiB of image bytes, drops that duplicate before queuing, and retains the 1 MiB control-message bound. Originals saved by Codex are accepted only from the exact recorded thread/item PNG location under its home directory, copied into the private job directory and validated without moving or overwriting the native original.

For an unknown native still with a retained thread identity, **Recover saved result; no new generation** or `ai-resume --job JOB_ID --project PROJECT` reads that existing thread with `thread/read`. It starts no thread, inference turn or image-tool call. Recovery requires an exact prompt/turn match and one completed image; absent or ambiguous history stays unknown. Reference and Apply jobs also require the recorded production-phase prompt binding, so an inspection result cannot become a production still. Once a local original and hash are recorded, recovery validates those bytes; a damaged original is refused. Storyboard watches status for a bounded interval after an explicit recovery and displays a completed handoff without another generation request.

`ai-generate-comparison --beat ID --request-id NONCE --project PROJECT` is the explicit three-output launch. The beat must already be in images mode. The command freezes three still jobs on the project's recorded subscription route (GPT by default), one per saved treatment, with the same agreed style and quality. A repeated identical `--request-id` returns the same three jobs. Changed scene, comment, style, provider setup or treatments cannot reuse that identity. Each still completes, fails, or stays unknown on its own; a sibling is not replayed to fill a gap. Switching mode keeps completed stills.

Background AI workers wait up to ten seconds for brief competing project writes before claiming a job or saving provider progress/results. This wait repeats only local lock acquisition, never the provider request. Normal CLI writes still report a busy project immediately; a job remains exclusive to one worker. If an interrupted launch left an intact job `queued` with `not_sent`, explicit recovery dispatches that same unsent job rather than creating another comparison.

After returning to economy mode, retained comparison slots remain available and a later single still can offer **Show the new still**. Opening that offer changes the displayed review target only; the old exact-version decision remains saved and the new still awaits its own decision.

`ai-timing --beat ID --analysis ID --project PROJECT` matches that beat to one completed narration analysis. It does not transcribe, call a narration provider, or create a generation job. A unique recorded interval can resolve; repeated or ambiguous speech stays unresolved until an explicit candidate or bounded correction. Ambiguous candidates show the safe recognized passage and its actual start and end, not only an internal id. `ai-timing-resolve` records one explicit candidate or one bounded start/end correction, with the reviewer and the statement. It does not choose the first candidate. Preparation before a recording exists leaves the stills untouched. A bounded preview, when the interval is resolved and the excerpt checks out, is a short file under `previews/ai-vo-`. Reuse requires the same recording, interval, and profile, a confined regular file, the frozen hash, and a decoded duration within one frame of that interval. Occupied, corrupt, altered, linked, or junction paths stay in place and return an explicit error; they are not served as the preview. `status` and Storyboard viewing recheck that identity and do not extract, repair, or replace audio. The private recording under `narration/private/audio/` stays off static responses and status metadata.

`ai-generate-video --beat ID --version ID --request-id NONCE --model NAME [--tool image_to_video|reference_to_video] [--resolution 720p|1080p] --project PROJECT` is the explicit agent launch. It freezes one exact approved still, the current resolved interval, motion, sound flags, and the `flow-handoff` route, model, tool and resolution before any work. `--model` records the Flow model the editor will select (for example the Veo version Flow shows); it chooses nothing. The Storyboard does not ask the editor to type a model or choose a tool for every clip: it uses the setup recorded in the plan as `"native_video": {"model": "<Flow model name>", "tool": "image_to_video"}` (`reference_to_video` is Flow's Ingredients to Video), or the values already frozen by an explicit command. Details shows that provenance. When no setup is recorded, Generate video does not post and explains what to record; it does not guess a model, switch to a paid API, or create a new starting still. Omitted speech, music, atmosphere, and effects mean those are not requested; atmosphere and effects stay separate from the project narration. A short clip does not claim to cover the whole interval. The same request identity reuses the saved job; a changed still, interval, model, tool, resolution, or sound flag cannot. Still review and video review are different decisions: approving the still does not approve the clip, and reviewing the clip does not change the still. A video note and decision belong to that clip's id and signature. Polling and switching clips keep the exact target and any unsent note. Embedded cover art is distinct from the single moving-video stream. How the clip is produced and imported is described in [Google Flow video handoff](#google-flow-video-handoff).

`ai-approve` and the Storyboard review buttons bind the decision to the exact displayed still (bytes and signature). Selecting a description, a comparison slot, or a successful generation does not approve the image, delete the other stills, or start video. Generated stills are identified as generated, not documentary evidence. The Storyboard shows all three slots, with each image path and per-slot progress or error, without reloading or replacing the unsent comment. Review this still pins that exact image; Show the new still remains the explicit switch for a newer economy result. Generate video and the video decision buttons are separate from those still controls. The video note is a different field from the still comment. Paired narration preview and the retained clip stay paused until the editor plays one of them; starting one pauses the other. Print keeps the timing line, recognized bounds, and the unverified-setup sentence, and hides the players, launch controls, and comment editors. Narrow screens stack those controls.

The authenticated local Storyboard posts `/__ai` for select/generate/review and polls `/__ai/state` without reload, keeping the selected beat and unsent comment. Images mode posts `outputs: 3` only from Generate three stills. A paid OpenRouter route is refused by this HTTP launch; a future paid three-still set still has to be confirmed as a whole before any member can run. Live actions are disabled on a portable HTML file. `status.ai` is read-only: no recovery, tree creation or exclusive lock. Diagnostics stay in the card's Details panel. Full private narration audio stays off ordinary static and status responses.

Use **Instruction → Apply** to revise the exact displayed still. Describe the requested correction, refinement or replacement in ordinary language; no edit/regenerate selector is needed. The earlier result and its original inputs remain available, and the new still starts without approval. **Show the new still** also refreshes its reference controls, so the next attachment targets that selected version while the predecessor's reference stays in history. Uploading a reference or changing its context never starts generation. **Keep reference** saves guidance before the first generation; **Apply** can save a selected file and launch the requested revision in one action. Generate refuses an unsent selected attachment instead of silently omitting it. A portable page cannot transfer files or launch work; after reopening, reselect any file still marked as unsent.

Optional PNG/JPEG images (up to 16 MiB) and MP4/H.264 video (up to 64 MiB) are copied into the private project with the original name, SHA-256 and measured metadata. Describe the reference's purpose in Instruction. Reference options can override its role or give exact video bounds. A single explicit interval in the instruction, such as `3–5 seconds`, `00:03–00:05`, or `с 3 до 5 секунд`, also supplies those bounds. Missing, ambiguous, out-of-range or undecodable intervals are refused; the opening is never substituted. The byte limit is a processing limit, not a product duration rule. The saved video, interval frames, contact sheet, times and hashes remain tied to that source. Native GPT inspection receives actual derived images, and its observations must match the attached bytes, roles and order before production can use them. Analysis cannot generate an image. The Antigravity route accepts no reference; reference-guided launches stay on GPT. Direct reference transfer does not mark a reference inspected or fabricate observations. OpenRouter image reference transfer requires the selected endpoint to advertise a sufficient `input_references.max` for every frozen target/reference frame; unsupported scopes are refused before launch. The transport has synthetic reference-byte/interval coverage, while live OpenRouter reference fidelity remains unverified.

Active guidance persists across text-only revisions until explicitly replaced or removed. Remove acts on the reference shown: beat guidance is canceled at the beat, while an inherited still reference is canceled only for the displayed retained result. Its ancestor and frozen job inputs remain intact. Late upload/preview results cannot erase a newer selected file or change the still captured when Apply was clicked. Upload errors stay visible during status refreshes; choosing another file clears that message. MP4 files may retain an embedded cover image: interval analysis uses their single moving video track, preserving the original bytes. Changed visible contexts are refused on replace/remove. Private previews require the current server-session token and intact hashes; ordinary file URLs cannot expose the original reference store.

References default to **This beat**. Choose **Shared style** only when explicitly requesting project-wide AI guidance; its scope instruction is retained, and future explicit image launches on other AI beats also use that reference. The original owner, media, still binding and frozen history stay intact. Shared-reference notes appear on the other AI cards; manage the attachment in its original scene. Uploading does not regenerate other scenes or approve any media. Removing the shared source removes it from later launches while retaining earlier job inputs.

Public tests use a synthetic native-transport fixture and synthetic PNG/JPEG/MP4. That is not live ChatGPT entitlement, image quality or Resolve acceptance. Do not run `codex login`/`logout` or paid image jobs from this workflow until a separately authorized pilot.

### Google Flow video handoff

Google Flow (Veo) offers no subscription API, so a person runs the generation. Launching a video job writes `brolls/ai-work/<job>/flow/` and generates nothing itself:

- `first-frame.<ext>` — a copy of the exact approved still, checked against its hash;
- `prompt.txt` — the Flow steps: mode (Frames to Video or Ingredients to Video), model, 16:9 aspect, duration, sound flags and the motion prompt;
- `inbox/` — empty, waiting for the downloaded take.

The editor opens Flow with their own signed-in Google account, uploads that exact first frame (no regeneration or edit in Flow), pastes the prompt, generates, picks a take and saves **exactly one** downloaded video (MP4, MOV or WebM) into `inbox/`. Then `ai-resume --job JOB_ID --project PROJECT`, or the Storyboard resume action, imports it through the normal video validation and publishes a pending-review version. An empty inbox keeps the job pending, across restarts. Several files are refused as ambiguous until only the chosen take remains; an empty file is refused. The take stays in the inbox as the source, so a damaged job copy can be imported again, never regenerated.

The requested duration is 4, 6 or 8 seconds: the shortest that covers the resolved interval, capped at 8 s. A longer interval needs an [ordered sequence](#ordered-ai-sequences). Resolution is requested as 720p or 1080p and measured after import; a smaller file is never reported as native Full HD. A queued job rechecks the still approval and the recorded interval before it writes the handoff. Public tests cover the handoff with synthetic media; no live Flow generation is recorded in [QUALITY](QUALITY.md).

### Explicit native GPT session model

For native GPT stills, an optional explicit session model can be recorded in the AI plan as `"still_provider": {"route": "gpt-subscription", "session_model": "MODEL_FROM_YOUR_NATIVE_CATALOG"}`. This selects the Codex model that operates the native image tool; it does not name or replace the image model behind that tool. Read the installed client's `model/list` for a candidate and verify actual access with a separately authorized generation. A catalog entry or `imageGeneration=true` is not proof of account entitlement. If omitted, the existing CLI session default remains in use.

The selection is frozen into economy, comparison and Apply requests, shown in Storyboard and retained in delivery provenance. Inspection and production use the same frozen choice. The adapter passes it only to `thread/start`, leaves global CLI configuration untouched, disables provider/model fallback and refuses a changed returned session model before starting a turn. Changing the project setting does not change saved jobs; a replay with changed frozen scope is refused. A rejected or unsupported model does not select another model or start another generation. Keep exact launch authorization and the saved failure when preparing a new model choice.

Storyboard includes the selected subscription route, image-model setting and explicit session-model setting in the identity of economy, comparison and Apply launches. After a setup change, reopen the regenerated review before making a new explicitly authorized launch. Unchanged setup preserves the identity across reopening and duplicate clicks; changing setup never starts work by itself or resubmits a saved job.

### Explicit paid OpenRouter launches

OpenRouter is a separate paid choice. Keep `OPENROUTER_API_KEY` in the private environment or `.env`, never in an AI plan. For a separate private file, pass `--env-file /path/to/private.env` before the command; an already exported value takes precedence. Loading a key does not authorize generation or change a subscription route. Add explicit model profiles to that plan before running `ai-plan`; for example:

```json
"openrouter": {
  "image": {"model": "bytedance-seed/seedream-4.5", "resolution": "2K"},
  "video": {"model": "google/veo-3.1", "resolution": "1080p", "duration": 6}
}
```

These are example model choices, not access or quality guarantees. Preparation checks current public model/endpoint capabilities and freezes the requested profile. Normal subscription buttons keep their existing route; subscription errors never press the paid buttons. Missing configuration stays unavailable.

For `serve --background`, pass the private file explicitly before `serve`, for example `python scripts/gb.py --env-file PROJECT/private.env serve --background --project PROJECT`. The detached server receives the absolute file path and reloads it; raw exported API keys/tokens/secrets remain excluded from its inherited environment. A foreground command keeps normal exported-value precedence. Stop and restart an existing server after changing its selected configuration; reopening Storyboard does not replace a running server's environment.

In Storyboard, **Prepare paid still launch** freezes one selected economy image or all three comparison alternatives. **Prepare paid video launch** requires an exact approved still and resolved recorded narration; it freezes that first frame, narration identity/interval, motion, sound flags, model, duration and resolution. Preparation performs capability GETs only. Inspect the displayed frozen prompt, reference identities, profile, output count and estimate, then use **Confirm this paid …-output launch**. A simple image-unit tariff can yield a provider estimate; tiered/token/video or absent pricing remains explicitly unknown. An estimate is not a spending cap. Changed/later launches require their own confirmation. Reloading or viewing a prepared launch never confirms it; duplicate preparation/confirmation reuses the intended jobs. Completed and failed attempts remain in history.

The adapter uses the dedicated [Images API](https://openrouter.ai/docs/api/api-reference/images/generate-an-image) and [Videos API](https://openrouter.ai/docs/api/api-reference/video-generation/submit-a-video-generation-request). Three alternatives are three separately journaled one-image requests under one three-output confirmation, retaining partial results. Image/interval-frame references are frozen and staged as actual pixels; raw reference videos are not sent. An advertised input-count/profile shortfall blocks the launch instead of dropping guidance. Video uses `frame_images` with `first_frame`, preserving the exact approved original bytes. Scene soundtrack and project narration remain separate, and still approval never approves a resulting video.

Image requests explicitly select PNG only when the frozen endpoint advertises that format. Otherwise the provider's default applies; the returned original must still validate as PNG or JPEG. This does not change the selected model, provider, resolution, aspect ratio or output count.

Known video requests can use **Recover saved result; no new generation** or `ai-resume --project PROJECT --job JOB_ID`. This polls and retrieves the retained handle without another generation POST. Unknown submissions with no handle remain uncertain and cannot auto-regenerate. The [current retrieval contract](https://openrouter.ai/docs/api/api-reference/video-generation/poll-video-generation-status) distinguishes authenticated content from signed URLs: credentials go only to the fixed API origin and the locally constructed content path for that handle; signed downloads use no bearer. Redirects are refused. Keys, remote error bodies and signed URLs stay out of public state and logs. Actual local decoding/hash/dimensions/duration/FPS/audio determine reviewability; requested 1080p does not turn smaller output into native Full HD. Review each retained result explicitly.

Public transport and browser checks use synthetic/mocked responses. The separately authorized initial image/video pilots and human Resolve test are recorded in [QUALITY](QUALITY.md#integrated-ai-pilot-and-resolve-acceptance--2026-10-22), with their exact model, account-route and quality limits. Those observations do not establish every listed model or general reference fidelity. Each new paid launch still requires its concrete matching confirmation.

### Recover AI work and correct an observed defect

Open **Attempts, recovery and observed defects** on the beat. Every retained attempt shows its result, state and corrective lineage. **Recover saved result; no new generation** retrieves the same known provider handle or publishes the recorded local original. `ai-resume --project PROJECT --job JOB_ID` is the agent equivalent. A request saved before submission offers **Continue this authorized request**: it sends that original frozen operation once. Unknown submission without a usable result identity stays uncertain; recovery cannot turn it into another generation. Provider rejection, interrupted retrieval, changed inputs and missing or changed media remain distinct. Refresh does not recover, generate, confirm or approve.

For a launched partial sequence, **Recover saved clips and assembly** retrieves only recoverable members and reuses intact completed clips. It also finishes local composition after a crash between the last clip commit and sequence publication. Earlier originals, jobs, journal and decisions remain saved. An unfinished download does not consume a corrective attempt. Concurrent recovery of the same job reports that it is already running; wait for that attempt to finish. Missing or changed committed bytes require restoring the exact original or reviewing a new explicitly requested version; they are not silently regenerated. The local server refuses uncommitted, damaged or stale AI output.

If a completed result has an observed visible defect, enter **Observed defect** and the desired correction beside that exact attempt. **Generate one correction of this defect** records the original version, defect, intent and frozen route before generating one additional result. A comparison or sequence shares one allowance across its original members. Reloading, another member or a corrective child cannot reset it. For a sequence, only the selected defective clip is replaced for a new pending-review assembly; other clips and earlier sequence versions remain retained. Ordinary editorial revisions still use the existing prompt/reference revision flow and are distinct from this bounded correction.

**Prepare one paid correction for confirmation** only saves its new scope. Inspect the new frozen prompt, inputs and known or unknown estimate, then confirm that specific paid launch; the original confirmation never authorizes it. Capability or quota errors do not choose another route. Video correction retains the exact approved first-frame bytes and recorded interval: a different scene or starting image must return through still generation/revision and exact still approval. Corrective output and a newly composed sequence need their own human review. Unsent correction text, scene comments and selected reference files stay in the browser during recovery and polling; an unsent file must still be explicitly kept before it becomes input to a new operation.

### Ordered AI sequences

After approving a still and resolving its recorded narration interval, open **Ordered AI sequence** in that beat. Choose the Google Flow handoff or the explicitly configured OpenRouter video profile. **Prepare ordered clip plan** saves a bounded plan without generating video: contiguous frame placements, exact approved first frames, model, resolution, motion and soundtrack flags. Flow clips are 4, 6 or 8 seconds long. The paid route uses its configured supported duration. A plan contains at most 32 clips; longer work needs another explicit plan rather than an unbounded generation loop.

The initial plan repeats the timing-bound approved still. For distinct shots, choose another already approved still of this beat for each later clip, then prepare the changed order. New/unseen images must first pass the ordinary still preparation and exact approval workflow. These ordered shots are separate from the three scene alternatives. First-frame choices and sequence comments survive refresh and reopening. Launch always uses the displayed frozen plan, not later edits to controls.

For the Flow handoff, **Generate these … clips** explicitly prepares that exact set: one handoff folder per clip, each imported from its own `inbox/` with `ai-resume`. OpenRouter instead displays all frozen jobs and a total estimate or an explicit unknown cost; **Confirm this paid …-output launch** confirms the entire sequence. A partial set or changed scope is refused. Viewing, reloading, repeated confirmation or retrying a lost response never grants a new launch. Successful originals remain available beside failed/unknown jobs. Recover a known interrupted request through its saved handle, without another generation POST; unknown submissions without a handle remain uncertain.

An unlaunched sequence plan remains saved and visible without replacing a completed standalone video in **AI handoff**. After that sequence is explicitly launched, its incomplete state blocks fallback to an older standalone video; preparation alone does not grant a launch or hide existing coverage.

When every clip is retained and decodable, local FFmpeg composition conforms frame rate, trims each original from frame zero to its planned placement, preserves order and scene sound, and verifies the exact total frame count. Original bytes, hashes, actual dimensions/durations, source job/still, placements and trims remain recorded. A short clip leaves `coverage_shortfall`; it is not stretched to hide missing coverage. Smaller originals are not enlarged to claim native Full HD. `profile_shortfall` remains visible even when temporal coverage is complete.

The sequence preview mixes the corresponding saved narration excerpt with scene sound. **Sequence for editing** opens the separate video with scene sound and no project narration; speech/music generation remains explicitly controlled by its launch flags. Review this sequence independently with **Approve this sequence**, changes or rejection. Its exact bytes, component originals, approved stills, timing, recording and profile bind that decision. Changed inputs make readiness stale while preserving earlier media and decisions. `status` reports the current sequence state, coverage and shortfalls without recovery or generation, preserving the ledger, journal and media. Portable review export/import carries the exact sequence version/signature and comments. Synthetic production/review checks and the separately completed bounded live sequence/Resolve test are distinguished in [QUALITY](QUALITY.md#integrated-ai-pilot-and-resolve-acceptance--2026-10-22).

### Shared AI handoff for Resolve

`deliver` includes current AI coverage alongside documentary clips and authored graphics, in separate `entrega/ai/BEAT/VERSION-CONTEXT/` packages. An AI video or composed sequence needs its own exact-version human approval and a separate material-use declaration. In the live Storyboard, open **AI handoff**, record the responsible editor, conditions covering output and guided inputs, and the basis for that declaration. Choose `permitted`, `blocked` or `unresolved`, then **Save conditions for this version**. This saves conditions only; it does not approve media, generate, or publish a package. Unsent fields remain bound to that version through polling and reopening. A portable review shows a frozen readiness snapshot; editorial decisions still use the existing export/import workflow, while use conditions require the live server or CLI.

The CLI equivalent, after an explicit human declaration, is:

```sh
python scripts/gb.py ai-material-use --project PROJECT --version VERSION --signature DISPLAYED_SIGNATURE --state permitted --by EDITOR --conditions "Recorded project-use conditions for output and guided inputs" --evidence "Basis for the declaration"
python scripts/gb.py deliver --project PROJECT --dry-run
python scripts/gb.py deliver --project PROJECT
```

Reference access or editorial approval does not establish reuse permission. Native profile, coverage, exact saved bytes, approved starting stills and their revision/reference ancestry, current recording/timing/profile, editorial approval and use conditions are checked separately. Below-profile output is blocked by default. In **AI handoff**, compare actual dimensions/FPS with the project profile, then explicitly check **I accept this version's actual resolution and frame rate for this project** and save the declaration. This accepts only that exact version's quality for the displayed project profile. It cannot waive missing coverage, changed media/inputs, editorial review or unresolved/blocked use conditions. Unchecking it withdraws the exception. Rights-only edits preserve an existing independent quality decision while the version and project profile still match.

The CLI equivalent adds `--accept-profile --profile-fingerprint CURRENT_PROFILE_FINGERPRINT` to `ai-material-use`; obtain that fingerprint from `status.ai.delivery.beats`. Use `--strict-profile` to withdraw the exception. Omit both to preserve the current version's existing quality decision. Changed versions or target profiles cannot inherit it. Accepted shortfalls remain visible as `profile_shortfall_accepted` in status, delivery output, the handoff index and provenance. Original dimensions/FPS and `native_full_hd` are retained; this is no automatic upscale or native Full HD claim. In particular, the [Grok Imagine Video 1.5 Lite model card](https://openrouter.ai/x-ai/grok-imagine-video-1.5-lite) describes its 1080p output as upscaled from 720p, so it is not classified as native Full HD.

Stale output stays listed in `ai_skipped` with reasons; an affected AI beat does not prevent unrelated source or graphics delivery. A changed profile requires a new declaration and applicable media/timing. `status.ai.delivery` and Storyboard distinguish ready, pending, delivered and modified/missing packages without recovery, generation, extraction, project locking or state writes. An AI-only project uses its saved AI plan for handoff guidance instead of asking for documentary candidates.

Each package contains the unchanged production `video.mp4`, separate bounded `narration.wav`, `timing.json`, `provenance.json` and `ORIGEM.md`. A sequence also keeps ordered original clips in `originals/`. Follow the recorded project frame placements and source trim boundaries when importing into Resolve; a single provider clip can extend beyond its used interval. Production video retains scene sound; the project narration is not baked into it. Provenance records actual dimensions, frame rate, duration, hashes, exact review/use decisions, approved source stills, prompts/instructions and available provider input hashes. Raw reference media is not redistributed. No upscale or fill disguises unmet coverage or native Full HD requirements.

Coverage compares elapsed source time with the intended timeline interval, so 48 frames at 24 fps cover two seconds on a 30 fps timeline. In `timing.json`, `trim_start_frame`/`trim_end_frame` use the explicit `trim_frame_rate`; `source_trim` gives corresponding original-media seconds and `source_fps` identifies its measured rate. Sequence composition conforms frame rate locally; source measurements remain in `provenance.json.sources[].actual`, and original clips remain unchanged.

Repeat delivery reuses identical bytes. New versions or changed declarations use distinct package destinations; earlier packages and foreign files remain. A destination link/junction, changed metadata, occupied file or mismatching media reports a conflict before copying that AI package. Restore the exact expected bytes or resolve the destination manually; `deliver` does not overwrite an editor's changes. The current `entrega/README.md` lists current coverage and omissions; an older retained package is not evidence of current readiness. Technical handoff alone does not establish successful Resolve import or editorial acceptance. The human test report and its scope are recorded separately in [QUALITY](QUALITY.md#integrated-ai-pilot-and-resolve-acceptance--2026-10-22).

AI metadata schema 2 adds explicit source/trim clocks and quality decisions. Its package context differs from earlier metadata schemas, so an upgrade writes a new package instead of conflicting with or overwriting the older one.

## Storyboard

For scenario review, use `review --ready-only --project <PROJECT>` after preparing and visually checking each candidate with `preview --narration "<exact scenario line>" --reason "<observed match and limitations>"`. This view includes only candidates with narration and an existing motion GIF (or a prepared image asset). The search journal is collapsed under **Search options and shortfalls**, keeping the prepared previews in view; expand it to inspect raw hits, counts, viewing evidence and limitations. Search thumbnails and failed previews remain in the ledger and in the default full view; filtering does not change decisions. Regenerate the ready view after adding candidates. A scenario quote identifies the intended beat; it is not a verified quotation from the source. Record source speech in its original language and distinguish it from the scenario.

The Storyboard interface, preview/contact-sheet labels, and print/export controls are in English. Scenario narration and source material remain in their original language. The operational language policy is defined in [SKILL.md](../SKILL.md#language-policy). Refreshing a review page preserves existing content and decisions, including CLI rejections. An untouched browser default cannot replace a recorded rejection; an explicit new browser choice remains available for review and import. Changing the relevant source/interval/context invalidates stale decisions as usual. The selector and previous/next controls remain usable after switching clips. Other CLI routes and documentation may still contain Portuguese during the gradual migration.

A standalone review artifact, independent of the landing page. `gb.py review` generates `brolls/review.html` with embedded CSS and JavaScript, system fonts, and images/GIFs in `previews/`.

### Storyboard by beat

When `BRIEF.md` has beats, the page opens with one row per beat in script order:

- the beat's voice window (from Voiceover's `voice.json`, see [Voice timing from Voiceover](#voice-timing-from-voiceover)), its text, route and a voice player; `review` copies each voiced take to `previews/voice/` so the local server can play it, and a take Voiceover flagged says so;
- up to three clips the agent proposed for the beat (its confirmed suitable options first), plus the beat's current graphic and AI still; a clip card opens the clip viewer over the page, a graphic or still's Review button jumps to its full card below;
- folded: the beat's other candidates (raw search hits included, without repeating a proposed video) and the agent's search log.

Clips whose `shot` is not a BRIEF beat fold under "Not tied to a beat", and the flat gallery of every collected clip folds at the bottom. In the clip viewer an approved clip can be marked **Primary clip for this beat**; one beat keeps at most one primary (`review.primary` after `import-review`; two primaries for one beat keep both decisions and drop both marks). A project without BRIEF beats keeps the flat layout.

To serve that generated page locally, start the background server and open a returned URL. Stop it when review is finished. Windows PowerShell:

```powershell
python "$env:GB_SKILL_DIR\scripts\gb.py" serve --background --project "$env:GB_PROJECT"
python "$env:GB_SKILL_DIR\scripts\gb.py" serve --stop --project "$env:GB_PROJECT"
```

`serve --stop` checks the saved server-session identity before terminating the process. On Windows, a successful `stopped: true` waits for complete process termination and release of its log handles. The next start retains the previous log through the existing rotation.

For media files already allowed under `previews/` and `clips/`, GET with a single `Range: bytes` returns `206` with `Accept-Ranges: bytes`, `Content-Range` and the exact requested bytes. This lets the browser seek the effects video, bounded VO preview and bounded alignment excerpts. GET without Range returns the complete file with `200`; HEAD ignores Range and returns only the complete-file headers. Unsatisfiable ranges return `416`. Private narration originals, manifests and directory listings remain inaccessible.

1. Resolve the authorized original and use a distinct `--shot` for each insert.
2. Run `preview` with the interval, `--narration` (the exact supplied script line; omit when absent), and `--reason` (why this source was selected).
3. The selected insert keeps its original aspect ratio; its source and review controls appear alongside it. Gallery animation offers Static, GIF on hover, and GIF on modes. Click the selected preview to pause or play its GIF. Reduced-motion preferences are respected.
4. Choose Approve, Request changes, or Reject. Change requests require a comment; the request can ask for another source. Click Save decisions to save inside the project when using the local server, or download JSON when opened as a portable page. Save decisions does not create a PDF. If the local save cannot complete, the storage status keeps “Could not save to the project; downloaded the file instead.” and the file still downloads. Print / PDF waits for the print images to decode before opening the browser's print dialog; choose its PDF destination and save a static version with sources, narration, decisions and comments. Print images also load during review for native browser printing. An unavailable image does not prevent printing the source and review notes. Graphics cards on the same board list every retained complete version for comparison; their controls are Approve or Request changes, never candidate Reject. Selecting a version updates the timing badge from that frozen context and does not copy an unconfirmed change request onto another version. Frozen alignment forms stay disabled; the current assignment still shows one context-bound correction form. A graphics-only board omits “Nothing here yet. Return to the chat and request clips.” and still exposes Save decisions without a candidate player. Print hides graphics video, bounded VO preview, alignment candidate/override audio and interactive controls while keeping frozen context and recorded decisions. Explicit play/pause/seek/ended and version switches keep the effects video and frozen VO preview within one frame; there is no autoplay and a mute toggle does not record approval. Alignment candidate and manual-override previews are bounded independent auditions with source intervals that can differ from the rendered version; they offer play/seek, pause competing media, and are not synchronized to that version's effects video. Viewing does not extract a new alignment preview or start matching.
5. Import with `import-review --by`. Project identity, item IDs, interval/source signatures, and decision versions (`reviewEpoch`) are validated. Changed intervals or decisions invalidate earlier exports. Optional `alignment[]` rows bind to occurrence/recording/result fingerprints; stale or mismatched corrections skip without retargeting. Regenerate, review, and export again when a review is stale. A pre-2.4 export may use `legacy_review_epoch` while the item remains unchanged; stale decisions never overwrite newer ones.
6. Fetch the final clip after explicit human approval and recorded usage permission. Final MP4s are separate from the Storyboard.

See the [README](../README.md) for configuration, presets, and limitations. `preview` may acquire remote working media through supported acquisition routes; browser-based Instagram requires importing the joined MP4 first. A poster alone, including `--reference-only`, does not demonstrate motion.

The default is `GB_GIF_SCOPE=broll`. An optional presenter screenshot stays static. To review a completed composition of the same insert, use `full` with `--full-preview-file`. The purpose remains reviewing collection choices; no additional editing is required.

## Appendix — legacy utilities

The main flow is `python3 scripts/gb.py <subcommand>` (see [Editorial flow](#editorial-flow)). The scripts below, in `${GB_SKILL_DIR}/scripts/getbrolls/tools/youtube/`, predate the unified CLI and stay in the repository as standalone command-line utilities — they are part neither of the recommended path nor of the flow reviewed through the Storyboard:

- `search.sh "<query>" [n]` → `ID | DURATION | TITLE` on YouTube, without downloading.
- `contact.sh <id> <START-END> <out.jpg> [interval_seg=1.5] [cols=4]` generates a manual contact sheet.
- `frame.sh` extracts an isolated still (the contact sheet's fallback).
- `fetch.sh <id> <START-END> <NN_entity_context> <PROJECT>/brolls` downloads the trimmed segment directly, outside the CLI's ledger/review.
- `verify.sh <PROJECT>/brolls` runs ffprobe/size manually.
- `vertical.sh <in>` reformats an existing clip to 9:16 with a blurred background; it has no equivalent in `gb.py`.

Dependencies: `yt-dlp` + FFmpeg. Using these scripts skips the record in `events.jsonl`, the review signature and `permit`; prefer `gb.py` for any material going to `clips/` or to the Storyboard.

## Private style packs and external authoring

Use a private local folder containing `style.json` and its declared files. Follow the [pack schema](../schemas/graphics-style.schema.json). A minimal synthetic manifest is shown below.

```json
{
  "schema_version": 1,
  "id": "example",
  "colors": {"background": "#101010", "accent": "#FFC000"},
  "fonts": [],
  "text_sizes": {"title": 96, "body": 48},
  "rules": ["rules/layout.md"],
  "logos": {}
}
```

List rules in reading order. A font face needs `family`, numeric `weight`, `style`, `file` and a local `license` text file. Logos map named tokens to PNG, JPEG, WebP or SVG files. Use relative slash-separated paths. File names may use non-Latin letters. Links, junctions, remote assets, duplicate faces and case collisions are rejected. The limits are 256 KiB per text file, 16 MiB per binary and 64 MiB total.

For every font and logo, add a `terms` entry keyed by its exact manifest path. Record actual `rendered_use`, `raw_redistribution`, `conditions` and a nonempty `evidence` array. Rendering and authoring require permitted rendered use and either permitted or restricted redistribution. Supply only license documents that may be included in delivery. The bundled default font license covers only that font.

```powershell
python scripts/gb.py graphics-style --project PROJECT --pack PRIVATE_PACK
python scripts/gb.py graphics-style --project PROJECT --refresh
python scripts/gb.py graphics-author --project PROJECT --occurrence OCC --material-use $declaration
python scripts/gb.py graphics-render --project PROJECT --occurrence OCC
```

The first command remembers the folder in private project configuration and snapshots original bytes under `brolls/graphics-data/styles/`. Refresh only when the external folder changes. Identical bytes reuse the active revision. Rendering uses the snapshot even if the original folder disappears. Only custom scenes receive `props.style` with colors, text sizes, font faces and local logo paths. Rules stay out of props. An ordinary documentary revision returns all assignments to that style.

External authoring is optional and requires the pinned graphics installation, Node and an authenticated author agent: `agy` for the default model or Claude Code (`claude`) for `claude-*` models. Read [external authoring security](SECURITY.md#external-graphics-authoring) first. Set `$declaration` to the operator's JSON material-use declaration with `ref` equal to `graphics-data/AuthorScene.jsx`, both `rendered_use` and `raw_redistribution` explicitly permitted, genuine `evidence` and `conditions`. Omit the hash. The CLI binds the permission to the actual attempt file and computed SHA-256. Inspect the new JSX before the render command.

Pass `--request ID` for an authorized saved revision. The default `--model gemini-4-neon-high` uses a 540-second print timeout per turn. When the finished scene fails validation, the CLI returns the error once to the same agent conversation and validates the corrected files. Each turn is a separate saved run with its own usage. A timeout, an interruption, an agent error or missing local tools are never retried. Use `--timeout` in seconds or `--agent-command` for a test executable. A `claude-*` model runs at high effort through Claude Code without a shell, project instructions or plugins; its quota is not recorded. No automatic fallback occurs. A maintainer can explicitly select a different model. Each run records the handoff hash, model, quota snapshots, available metrics and private diagnostics. Failure preserves bounded partial outputs and leaves the prior scene binding intact. For a failed render with unchanged meaning, use `--repair` when authoring and rendering. The repair continues the conversation that wrote the scene and passes it the render error. It starts a new conversation when the model changed, the conversation was not saved or the last attempt failed. At most two repair renders are allowed.

Keep the normal approval and selection workflow. Delivery includes permitted visual assets, license documents and the frozen runtime manifests. Private rule documents, agent logs and installed modules stay out. Install the recorded dependencies with `npm ci --ignore-scripts` in the delivered package. Run `python rerender.py --check --browser-executable PREPARED_BROWSER` and supply `--held-ref REF=FILE` for each restricted original from `separately-held.json`. Remove `--check` to render. Use only local map data. WebGL and map scenes still need an offline visual trial.
