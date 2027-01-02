import ast
import os
import re
import shutil
import subprocess
import unicodedata
import unittest

# The skill's personal folder goes to a temporary one: no test touches ~/.getbrolls.
import _isolation  # noqa: F401  (import side effect: sets GB_HOME)
from _paths import ROOT

# Local machine path: Unix (/Users, /home, with or without an uppercase user) and
# Windows (C:\Users\...), plus the marker of the agent's temporary worktree.
LOCAL_PATH_PATTERN = re.compile(
    r"/Users/[A-Za-z0-9._-]+/|[A-Za-z]:\\Users\\[A-Za-z0-9._-]+|/private/tmp/[A-Za-z0-9]|/home/[A-Za-z0-9._-]+/|claude-501"
)

# Extensions scanned when looking for a local path inside tracked content.
LOCAL_PATH_SCAN_SUFFIXES = (
    ".md",
    ".py",
    ".json",
    ".yml",
    ".yaml",
    ".toml",
    ".txt",
    ".sh",
    ".ps1",
    ".canvas",
    ".svg",
    ".html",
    ".css",
    ".js",
    ".cfg",
    ".ini",
)


def github_slug(heading):
    value = unicodedata.normalize("NFC", heading.strip().lower())
    value = re.sub(r"[^\w\- ]", "", value, flags=re.UNICODE)
    return value.replace(" ", "-")


# Destinations the AGENTS.md hub must route: one per audience or purpose.
HUB_TARGETS = (
    "SKILL.md",
    "skills/scenequarry/SKILL.md",
    "agents/openai.yaml",
    "commands/scenequarry-setup.md",
    "GEMINI.md",
    "docs/GUIDE.md",
    "docs/QUALITY.md",
    "CONTRIBUTING.md",
    "docs/SECURITY.md",
    "CHANGELOG.md",
    "README.md",
    "references/visual-routes.md",
)

# Per-agent invocation: the hub names each installation's real command.
HUB_INVOCATIONS = (
    "$scenequarry",
    "/scenequarry",
    "/plugin marketplace add kovr33k/scenequarry",
    "/scenequarry:scenequarry",
    "/scenequarry-setup",
)


class AgentsHubTests(unittest.TestCase):
    def test_hub_links_every_entry_point_and_names_each_invocation(self):
        agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        links = {raw.strip().strip("<>").partition("#")[0] for raw in re.findall(r"\[[^\]]+\]\(([^)]+)\)", agents)}
        missing = [target for target in HUB_TARGETS if target not in links]
        self.assertEqual([], missing, "hub sem link para: " + ", ".join(missing))
        for marker in HUB_INVOCATIONS:
            self.assertIn(marker, agents, f"hub sem o acionamento: {marker}")

    def test_blind_test_eval_is_published_and_routed(self):
        for relative in (
            "eval/README.md",
            "eval/rubric.md",
            "eval/runs/TEMPLATE.md",
        ):
            self.assertTrue((ROOT / relative).is_file(), f"ausente: {relative}")
        agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        links = {raw.strip().strip("<>").partition("#")[0] for raw in re.findall(r"\[[^\]]+\]\(([^)]+)\)", agents)}
        self.assertIn("eval/README.md", links, "hub sem link para a medição editorial")

    def test_agent_routers_point_to_the_hub(self):
        for name in ("CLAUDE.md", "GEMINI.md", "README.md"):
            text = (ROOT / name).read_text(encoding="utf-8")
            self.assertIn("(AGENTS.md)", text, f"{name} não referencia AGENTS.md")

    def test_routers_stay_thin_and_do_not_restate_the_hub(self):
        claude = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
        self.assertIn("(SKILL.md)", claude, "CLAUDE.md deve nomear o contrato de operação")
        self.assertLess(len(claude.splitlines()), 20, "CLAUDE.md deixou de ser roteador")


class RepositoryDocumentationTests(unittest.TestCase):
    def test_relative_markdown_links_and_anchors_resolve(self):
        documents = {path.resolve(): path.read_text(encoding="utf-8") for path in ROOT.glob("*.md")}
        anchors = {
            path: {github_slug(match) for match in re.findall(r"^#{1,6}\s+(.+?)\s*$", text, re.MULTILINE)}
            for path, text in documents.items()
        }
        problems = []
        for source, text in documents.items():
            for raw in re.findall(r"\[[^\]]+\]\(([^)]+)\)", text):
                target = raw.strip().strip("<>")
                if "://" in target or target.startswith("mailto:"):
                    continue
                filename, separator, fragment = target.partition("#")
                destination = (source.parent / filename).resolve() if filename else source
                if not destination.is_file():
                    problems.append(f"{source.name}: arquivo ausente: {raw}")
                    continue
                if separator and destination in anchors and fragment not in anchors[destination]:
                    problems.append(f"{source.name}: âncora ausente: {raw}")
        self.assertEqual([], problems, "\n".join(problems))

    def test_official_repository_clone_is_documented(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("https://github.com/kovr33k/scenequarry", readme)
        self.assertIn("git clone", readme)

    def test_readme_is_the_single_english_overview_with_author_credit(self):
        self.assertFalse((ROOT / "README.en.md").exists(), "README.md is the only overview")
        self.assertFalse((ROOT / ".env.example.pt-BR").exists(), ".env.example is the only settings example")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("<h1>SceneQuarry</h1>", readme)
        self.assertIn("kovr33k", readme)
        self.assertIn("https://github.com/kovr33k", readme)

    def test_native_windows_entrypoints_are_present_and_documented(self):
        installer = ROOT / "scripts/install.ps1"
        playwright = ROOT / "scripts/playwright.ps1"
        self.assertTrue(installer.is_file())
        self.assertTrue(playwright.is_file())
        self.assertIn(".venv\\Scripts\\python.exe", installer.read_text(encoding="utf-8"))
        self.assertIn("playwright-cli.cmd", playwright.read_text(encoding="utf-8"))
        self.assertIn("Invoke-Native", installer.read_text(encoding="utf-8"))
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("macOS and Windows", readme)
        self.assertIn("scripts/install.ps1", readme)

    def test_ci_runs_once_on_the_maintained_windows_python(self):
        workflow = (ROOT / ".github/workflows/test.yml").read_text(encoding="utf-8")
        self.assertNotIn("macos-latest", workflow)
        self.assertNotIn("ubuntu-latest", workflow)
        self.assertIn("windows-latest", workflow)
        self.assertNotIn("matrix", workflow)
        self.assertEqual(workflow.count("python-version:"), 1)
        self.assertIn("python-version: '3.14.4'", workflow)
        self.assertIn("./scripts/install.ps1\n", workflow)
        # Git Bash e PowerShell conferem a sintaxe no runner Windows.
        self.assertIn("bash -n", workflow)
        self.assertIn("[scriptblock]::Create", workflow)

    def test_full_ci_requires_a_pull_request_without_duplicate_push_runs(self):
        workflow = (ROOT / ".github/workflows/test.yml").read_text(encoding="utf-8")
        self.assertRegex(workflow, r"(?m)^on:\n  pull_request:")
        self.assertNotRegex(workflow, r"(?m)^  push:")
        self.assertIn("python -m unittest discover -s tests -v", workflow)

    def test_ci_caches_pip_and_npm_and_checks_the_skill_mirror(self):
        workflow = (ROOT / ".github/workflows/test.yml").read_text(encoding="utf-8")
        self.assertIn("cache: 'pip'", workflow)
        self.assertIn("cache: 'npm'", workflow)
        self.assertIn("gen_skill_mirror.py --check", workflow)

    def test_quality_stack_is_configured_and_runs_in_ci(self):
        # Lint and type check are part of the contribution contract: versioned config,
        # pinned tools and the same battery in the CI Windows job.
        config = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        for marker in ("[tool.ruff]", "[tool.pyright]", "line-length = 120", 'pythonVersion = "3.11"'):
            self.assertIn(marker, config, marker)
        dev = (ROOT / "requirements-dev.txt").read_text(encoding="utf-8")
        self.assertRegex(dev, r"(?m)^ruff==\d+\.\d+")
        self.assertRegex(dev, r"(?m)^pyright==\d+\.\d+")
        runtime = (ROOT / "requirements.txt").read_text(encoding="utf-8").lower()
        for tool in ("ruff", "pyright"):
            self.assertNotIn(tool, runtime, "ferramenta de dev não entra no runtime")
        workflow = (ROOT / ".github/workflows/test.yml").read_text(encoding="utf-8")
        self.assertIn("python -m pip install -r requirements-dev.txt", workflow)
        for step in ("ruff check .", "ruff format --check .", "pyright"):
            self.assertIn(step, workflow, step)

    def test_local_quality_commands_exist_for_both_platforms(self):
        shell = ROOT / "scripts/check.sh"
        powershell = ROOT / "scripts/check.ps1"
        self.assertTrue(shell.is_file())
        self.assertTrue(powershell.is_file())
        # On Windows the available `bash` is WSL's or Git Bash, which does not always understand
        # a `D:\...` path: CI uses Git Bash with relative paths on Windows.
        if os.name != "nt" and shutil.which("bash"):
            parsed = subprocess.run(
                ["bash", "-n", str(shell)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(0, parsed.returncode, parsed.stderr)
        text = shell.read_text(encoding="utf-8")
        for step in (
            "ruff check",
            "ruff format --check",
            "pyright",
            "gen_skill_mirror.py --check",
            "check_anchors.py",
            "unittest discover -s tests",
        ):
            self.assertIn(step, text, step)
        windows = powershell.read_text(encoding="utf-8")
        for step in (
            "ruff check",
            "ruff format --check",
            "pyright",
            "gen_skill_mirror.py",
            "check_anchors.py",
            "unittest",
        ):
            self.assertIn(step, windows, step)
        contributing = (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
        self.assertIn("scripts/check.sh", contributing)

    def test_delivery_has_no_parallel_artifact_or_reference_trees(self):
        # `references/` is the plugin's official copy folder since 2.4; what stays
        # forbidden is a second delivery tree or a singular `reference/`.
        for name in ("artifacts", "dist", "reference", "broll", "instagram"):
            self.assertFalse((ROOT / name).exists(), name)
        names = {p.name for p in (ROOT / "references").iterdir() if p.is_file()}
        self.assertLessEqual({"glossary.md", "response-templates.md", "visual-routes.md"}, names)
        self.assertTrue(all(name.endswith(".md") for name in names), names)
        scripts = ROOT / "scripts"
        self.assertEqual(
            ["getbrolls", "graphics"],
            sorted(
                path.name
                for path in scripts.iterdir()
                if path.is_dir() and path.name != "__pycache__" and not path.name.startswith(".")
            ),
        )

    def test_public_source_has_no_legacy_product_identity(self):
        legacy = "auto" + "edit"
        problems = []
        others = {".git", "node_modules", "__pycache__"}  # history, installed packages and caches are not the source
        for path in ROOT.rglob("*"):
            if not path.is_file() or others & set(path.parts) or path.suffix in {".pyc", ".png"}:
                continue
            if legacy in path.name.lower() or legacy in path.read_text(encoding="utf-8", errors="ignore").lower():
                problems.append(str(path.relative_to(ROOT)))
        self.assertEqual([], problems)

    def test_security_documents_egress_and_absence_of_telemetry(self):
        security = (ROOT / "docs" / "SECURITY.md").read_text(encoding="utf-8")
        for marker in (
            "PyPI",
            "npm ci --ignore-scripts",
            "yt-dlp/curl",
            "No telemetry",
        ):
            self.assertIn(marker, security, marker)

    def test_installers_name_the_validated_python_range(self):
        shell = (ROOT / "scripts/install.sh").read_text(encoding="utf-8")
        powershell = (ROOT / "scripts/install.ps1").read_text(encoding="utf-8")
        self.assertIn("validated on Python 3.11–3.13", shell)
        self.assertIn("validated on Python 3.11-3.13", powershell)
        self.assertIn("exit 1", shell)
        self.assertIn("throw", powershell)

    def test_powershell_installer_python_snippets_have_no_double_quotes(self):
        # Windows PowerShell 5.1 strips inner double quotes when passing
        # arguments to native executables, so `python -c '... "x" ...'`
        # reaches Python as `... x ...` and raises SyntaxError (issue #23).
        # Single quotes escaped as '' survive in both 5.1 and 7.
        import re

        powershell = (ROOT / "scripts/install.ps1").read_text(encoding="utf-8")
        snippets = re.findall(r"'-c',\s*'((?:[^']|'')*)'", powershell)
        snippets += re.findall(r"-c\s+'((?:[^']|'')*)'", powershell)
        self.assertGreaterEqual(len(snippets), 3, powershell)
        for snippet in snippets:
            self.assertNotIn('"', snippet, snippet)

    def test_readmes_require_the_whole_stack_before_use(self):
        for name, heading in (("README.md", "### 0. Install the whole stack"),):
            readme = (ROOT / name).read_text(encoding="utf-8")
            self.assertIn(heading, readme)
            self.assertLess(readme.index(heading), readme.index("### 1. "))
            self.assertIn("libfreetype", readme)
            self.assertIn("brew install python ffmpeg node git curl", readme)
            self.assertIn("winget install", readme)
            self.assertIn("contact_sheet.labels: true", readme)

    def test_installers_warn_about_missing_drawtext(self):
        for name in ("scripts/install.sh", "scripts/install.ps1"):
            script = (ROOT / name).read_text(encoding="utf-8")
            self.assertIn("drawtext", script)
            self.assertIn("libfreetype", script)

    def test_contribution_templates_are_present(self):
        bug = ROOT / ".github/ISSUE_TEMPLATE/bug_report.md"
        config = ROOT / ".github/ISSUE_TEMPLATE/config.yml"
        pull_request = ROOT / ".github/PULL_REQUEST_TEMPLATE.md"
        for path in (bug, config, pull_request):
            self.assertTrue(path.is_file(), str(path))
        report = bug.read_text(encoding="utf-8")
        for marker in ("Operating system", "python3 --version", "gb.py doctor"):
            self.assertIn(marker, report, marker)
        self.assertIn("brolls/getbrolls.log", report)
        settings = config.read_text(encoding="utf-8")
        self.assertIn("blank_issues_enabled: true", settings)
        self.assertIn("/security/advisories/new", settings)
        for name, label in (("feature_request.md", "labels: enhancement"), ("question.md", "labels: question")):
            text = (ROOT / ".github/ISSUE_TEMPLATE" / name).read_text(encoding="utf-8")
            self.assertIn(label, text, name)
        template = pull_request.read_text(encoding="utf-8")
        for command in (
            "bash scripts/install.sh --check",
            "python3 scripts/gb.py doctor",
            "python3 -m unittest discover -s tests -v",
        ):
            self.assertIn(command, template, command)

    def test_no_internal_working_material_is_tracked(self):
        """Plans, discovery and agent state are working material, not part of
        the public skill: they stay out of the repository and inside .gitignore.
        What is tracked must not cite a machine path either."""
        tracked = (
            subprocess.run(
                ["git", "ls-files", "-z"],
                cwd=ROOT,
                check=True,
                capture_output=True,
            )
            .stdout.decode("utf-8")
            .split("\0")
        )
        forbidden_prefixes = (
            "docs/superpowers/",
            "docs/discovery/",
            ".superpowers/",
            ".claude/",
            ".agents/",
            ".codex/",
            ".playwright-cli/",
        )
        for path in tracked:
            if path.startswith(forbidden_prefixes):
                self.fail(f"material interno rastreado: {path}")
        ignore = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
        for prefix in forbidden_prefixes:
            self.assertIn(prefix, ignore, f".gitignore sem {prefix}")
        # A real machine path, not the `/Users/...` example from the rule in AGENTS.md.
        for path in tracked:
            if path == "tests/test_repository.py":
                continue  # the pattern itself
            if not path or not path.endswith(LOCAL_PATH_SCAN_SUFFIXES):
                continue
            text = (ROOT / path).read_text(encoding="utf-8", errors="replace")
            self.assertIsNone(LOCAL_PATH_PATTERN.search(text), f"caminho local em {path}")

    def test_local_path_pattern_catches_windows_and_uppercase_user_dirs(self):
        """Regression of the hardened regex: covers a Windows path and a user with
        an uppercase letter, without depending on `git ls-files`; the assertion is
        about the pattern itself. Synthetic examples, not real machine paths."""
        matching_samples = (
            r"C:\Users\Foo\projeto\notas.md",
            "/Users/Fulano/workspace/nota.md",
            "/home/Fulano/projetos/nota.md",
        )
        for sample in matching_samples:
            self.assertIsNotNone(LOCAL_PATH_PATTERN.search(sample), sample)
        for suffix in (".canvas", ".svg", ".html"):
            self.assertIn(suffix, LOCAL_PATH_SCAN_SUFFIXES, suffix)

    def test_release_workflow_uses_gh_cli_and_the_pinned_checkout(self):
        release = (ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
        tests = (ROOT / ".github/workflows/test.yml").read_text(encoding="utf-8")
        pinned = re.search(r"actions/checkout@[0-9a-f]{40}", tests)
        self.assertIsNotNone(pinned, "test.yml sem actions/checkout fixado por SHA de 40 dígitos")
        assert pinned is not None
        checkout = pinned.group(0)
        self.assertIn(checkout, release)
        for marker in (
            "tags:",
            "contents: write",
            "windows-latest",
            "shell: pwsh",
            "actions: read",
            "GH_TOKEN: ${{ secrets.GITHUB_TOKEN }}",
            "gh release view",
            "--verify-tag",
            "--notes-file",
            "CHANGELOG notes",
            # The gate before publishing is the preflight, called against the
            # already checked tree (on a tag push, the tag's own commit):
            # coherent version, docs and the offline suite live inside it
            # (tests/test_repository.py::PreflightTests checks the script itself).
            "./scripts/preflight.ps1",
            '-Version "$env:VERSION"',
            "-CiRepository",
            "--prerelease",
        ):
            self.assertIn(marker, release, marker)
        # A manual dispatch would validate a commit other than the published tag;
        # only the tag push may trigger the release.
        self.assertNotIn("workflow_dispatch", release)
        self.assertNotIn("ubuntu-latest", release)
        self.assertNotIn("bash scripts/preflight.sh", release)
        self.assertIn("git merge-base --is-ancestor HEAD origin/main", release)
        for line in release.splitlines():
            if "uses:" in line:
                self.assertRegex(line, r"actions/[\w-]+@[0-9a-f]{40}")
        for marker in ("windows-verification-", "--record-ci", "actions/upload-artifact@"):
            self.assertIn(marker, tests)
        self.assertGreater(tests.index("--record-ci"), tests.index("node --check assets/review.js"))

    def test_preflight_script_exists_and_contains_the_release_gates(self):
        preflight = ROOT / "scripts" / "preflight.py"
        powershell = ROOT / "scripts" / "preflight.ps1"
        self.assertTrue(preflight.is_file())
        self.assertTrue(powershell.is_file())
        text = preflight.read_text(encoding="utf-8")
        for marker in (
            "--ref",
            "--version",
            "__version__",
            "--no-hardlinks",
            "gen_skill_mirror.py",
            "check_anchors.py",
            "test_version_coherence.py",
            "test_repository.py",
            "full_checks(root)",
            "scripts/check.ps1",
            "PREFLIGHT OK",
        ):
            self.assertIn(marker, text, marker)
        self.assertNotIn("git archive", text)
        self.assertIn("preflight.py", powershell.read_text(encoding="utf-8"))

    def test_python_text_io_declares_utf8_explicitly(self):
        problems = []
        for path in (ROOT / "scripts").rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                if not isinstance(node.func, ast.Attribute):
                    continue
                if node.func.attr not in {"read_text", "write_text"}:
                    continue
                if not any(keyword.arg == "encoding" for keyword in node.keywords):
                    problems.append(f"{path.relative_to(ROOT)}:{node.lineno}")
        self.assertEqual([], problems, "I/O de texto sem UTF-8 explícito")

    def test_text_subprocesses_declare_utf8_explicitly(self):
        problems = []
        for path in (ROOT / "scripts").rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                if not isinstance(node.func, ast.Attribute):
                    continue
                if node.func.attr != "run":
                    continue
                keywords = {keyword.arg: keyword.value for keyword in node.keywords}
                text_mode = keywords.get("text") or keywords.get("universal_newlines")
                if not isinstance(text_mode, ast.Constant) or text_mode.value is not True:
                    continue
                if "encoding" not in keywords:
                    problems.append(f"{path.relative_to(ROOT)}:{node.lineno}")
        self.assertEqual([], problems, "subprocesso textual sem UTF-8 explícito")


if __name__ == "__main__":
    unittest.main()
