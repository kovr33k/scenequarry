---
name: scenequarry-setup
description: Installs SceneQuarry's dependencies in the plugin folder and reports the doctor's verdict.
---

# Set up SceneQuarry

Prepare the plugin installation on this machine and give the user a short verdict. Run the commands below in order, one at a time, and stop at the first failure, showing its real output.

1. Check the prerequisites without installing anything:

```sh
bash "${CLAUDE_PLUGIN_ROOT}/scripts/install.sh" --check
```

On Windows, use `powershell -ExecutionPolicy Bypass -File "${CLAUDE_PLUGIN_ROOT}/scripts/install.ps1" -Check`. If an executable is missing (`MISSING:`), ask the user to install it through the system's official package manager as described in `${CLAUDE_PLUGIN_ROOT}/docs/GUIDE.md`, then repeat this step.

2. Run the full installer for the operating system:

```sh
bash "${CLAUDE_PLUGIN_ROOT}/scripts/install.sh"
```

On Windows, use `powershell -ExecutionPolicy Bypass -File "${CLAUDE_PLUGIN_ROOT}/scripts/install.ps1"`. It creates `.venv/` and `.tools/` inside the plugin folder, fetches yt-dlp/EJS and the Playwright CLI, and changes no global installation.

3. Diagnose the result:

```sh
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gb.py" doctor
```

On Windows, use `python` instead of `python3`.

4. Read the JSON `summary` object and answer the user in **one line**: how many capabilities are `ok`, what appears in `missing` with the command that fixes each item, and what is only `optional` (for example a missing `PEXELS_API_KEY`). Never invent results: cite only what `doctor` returned.

Remind the user to repeat `/scenequarry-setup` after each `/plugin update`, because the dependencies live in the plugin's versioned folder. Optional Pexels/Pixabay keys live in the environment or in a `.env` outside that folder, passed at the parser root: `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gb.py" --env-file PATH <subcommand> …`. AI stills need the user's own subscription CLIs (Codex for GPT, `agy` for Antigravity); `doctor` does not sign in to either.
