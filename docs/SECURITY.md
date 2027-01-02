---
type: documentation
status: current
created: 2026-09-15
updated: 2026-12-23
tags: [scenequarry]
---

# Security and privacy

Do not commit `.env`, originals, private manifests or client review exports. Review the tree before publishing. The example server listens on localhost only. Do not distribute `.venv/`, `.tools/`, browser profiles, cookies or signed CDN pairs. The installers fetch dependencies from the official registries.

Projects/JSON are trusted local data. Do not run the skill as a public service accepting arbitrary URLs, paths or manifests. The internal HTTP transport for APIs/downloads resolves and validates every IP before connecting, connects to the validated IPs without a second resolution, keeps the HTTPS certificate/hostname and blocks redirects. It does not use the environment's/system's automatic proxies. This protection is not network isolation for external processes such as yt-dlp, FFmpeg or the browser.

The review does not authenticate who clicked: import requires human attribution with `--by`. The importer checks the content signature and the decision version (`reviewEpoch`) to prevent old exports from replacing later decisions. Files without a decision version must be regenerated through the Storyboard; do not edit the JSON to get around a refusal.

## Where the data goes

| Moment | Destinations | What travels |
|---|---|---|
| Installation | PyPI (the set pinned in `requirements.txt`), the npm registry (`package-lock.json`), an optional Chrome/browser in a separate step | Only the dependency downloads. `npm ci --ignore-scripts` downloads no browser and runs no package scripts. |
| Execution | YouTube, TikTok and Instagram CDNs through yt-dlp/curl; the Pexels, Pixabay, Wikimedia Commons and NASA APIs | The requested URL, the search terms and, when there is one, the key of the chosen library. |
| Chapter commands (`chapter-wanted`, `-gather`, `-plan`, `-fragments`, `-draft`) | OpenAI through your signed-in Codex CLI; for the draft, Google through your signed-in Antigravity CLI | The narration of the chapter, titles and publishers of the dossier conclusions behind it, frames, titles and subtitles of the found public videos; for the draft, the small film with the voice. No keys, project paths or decisions. |
| Never leaves | Projects, imported originals, review JSON, keys, `.env`, sessions and signed CDN pairs | They stay on the local disk; the skill sends none of this information to third parties. |

No telemetry: the skill sends data to no service of its own. There is no author endpoint, usage collection or automatic error report; all traffic goes to the source you chose or to the official dependency registries.

To report vulnerabilities, use GitHub's private report under **Security → Report a vulnerability**, enabled in this repository. Do not publish secrets or client data in public issues. No contact address is assumed in this package.

## External graphics authoring

Treat the configured executable, its account and every generated JSX file as a code execution boundary. Review packet text, prompts, reference analysis, rules and permitted assets for secrets and permission to send them to the model. Never put secrets in these inputs. The CLI starts each attempt in a new temporary directory, filters inherited environment variables and supplies a reduced packet, local contract, optional style with its samples and permitted files. `chapter-graphics` adds the titles, the publishers and sheets of frames of up to four found clips. The project pointer, complete handoff, output attempts and diagnostic logs stay private. A retry or repair sends the error text, without URLs and absolute paths, to the saved agent conversation, which the provider keeps under its own retention rules. Quota output and model responses may themselves contain sensitive text. Keep them out of shared reports.

A working directory provides no operating-system isolation. An agent may still read other files, access an existing login, execute tools or contact the network. Run it under a separate restricted account or sandbox with only the attempt directory and required provider access. Treat rule documents and model output as untrusted. Review the JSX and editable data before running or distributing them. Check for private text copied into outputs. Static JSX parsing limits imports and detects common dynamic loaders but cannot prove safe execution or deterministic rendering. Sandbox the renderer separately, restrict file access to the frozen inputs and pinned runtime, and deny external network access while allowing local rendering. Apply the same controls to delivered rerenders.
