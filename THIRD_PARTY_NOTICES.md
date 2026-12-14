---
type: documentation
status: current
created: 2026-09-15
updated: 2026-12-12
tags: [scenequarry]
---

# Third-party notices

The editorial process, the Bash utilities and the Instagram collector are part of **SceneQuarry**. The skill's code uses MIT as in `LICENSE`; external dependencies keep their own licenses.

The distribution contains instructions, commands, custom scripts and its own interface. It includes no third-party libraries, executables or typefaces; the HTML uses the system fonts.

- Python and FFmpeg are external dependencies, not distributed with the skill. Their licenses keep applying to their respective distributions.
- No video, poster or real collected material is part of the repository. New collections keep the providers' conditions and need credits/evidence in the project.

- yt-dlp and EJS are external dependencies, installed by the installer from PyPI; their own licenses apply.
- curl-cffi, cffi and pycparser are external PyPI dependencies for yt-dlp's TikTok transport. Their own licenses and binary notices apply; no library or compiled binary is bundled in this repository.
- The Bash utilities and the Instagram collector are the project's own code. They are not copies of the yt-dlp, Playwright or FFmpeg libraries.
- Playwright/browser, Node/Deno and curl are external dependencies, not included as binaries.
- Optional graphics rendering uses Remotion 4.0.534, React 19.3.0 and IBM Plex Sans 5.3.0 (OFL-1.1 via `@fontsource/ibm-plex-sans`) installed under `scripts/graphics`; those packages and font files are not bundled in this repository. Selected local font bytes are copied into a private version input only after that optional install.
