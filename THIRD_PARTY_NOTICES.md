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
- The same optional install adds scene-authoring libraries, installed from npm and not bundled: `@remotion/gsap` and `@remotion/three` 4.0.534 (MIT), GSAP 3.15.1 (GreenSock Standard "no charge" license, not an open-source license: https://gsap.com/standard-license), three 0.187.0 and `@react-three/fiber` 9.8.2 (MIT), d3 7.9.2, topojson-client 3.1.0 and world-atlas 2.0.2 (ISC; world-atlas derives from Natural Earth, public domain), flubber 0.4.2 (MIT), maplibre-gl 6.23.0 and pmtiles 4.5.0 (BSD-3-Clause), and the Oswald 5.3.1 and Inter 5.3.2 fonts (OFL-1.1 via `@fontsource`).
