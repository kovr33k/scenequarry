"""Antigravity subscription stills through the installed `agy` CLI in headless print mode.

`agy -p` runs one turn in the user's signed-in Google account. Its built-in image-generator
subagent saves each image in the conversation's artifact folder (`brain/<conversation_id>/`).
The adapter grants no tool permission, removes API keys from the child environment so no paid
key can be used instead of the subscription, and copies the newest saved image into the job folder.
A turn that saves no image fails; an upgrade or quota message is never treated as media.
"""

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from .runtime import redact

BIN_ENV = "GETBROLLS_AGY_BIN"
HOME_ENV = "GETBROLLS_AGY_HOME"
ROUTE = "antigravity-subscription"
TRANSPORT = "agy-headless"
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg")
MAX_IMAGE_BYTES = 32 * 1024 * 1024
# Keys that would let the CLI fall back to paid API billing instead of the subscription login.
BILLING_KEYS = ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GOOGLE_GENAI_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY")
QUOTA_WORDS = ("quota", "rate limit", "limit exceeded", "resource_exhausted")
INSTRUCTION = (
    "Call your image generation tool exactly once with the description below and stop. "
    "Do not make variations, refinements or retries, even if you would prefer another take. "
    "Do not run commands, edit files or ask questions; leave the image in your artifacts. "
    "Reply with one short line naming the saved image.\n\nDescription:\n"
)


def _home():
    raw = os.environ.get(HOME_ENV)
    return Path(raw).expanduser() if raw else Path.home() / ".gemini" / "antigravity-cli"


def _command():
    pinned = os.environ.get(BIN_ENV)
    if pinned:
        path = Path(pinned).expanduser().resolve()
        if not path.is_file():
            raise ValueError(f"{BIN_ENV} points to a missing file: {path}.")
        return [sys.executable, str(path)] if path.suffix == ".py" else [str(path)]
    binary = shutil.which("agy")
    if not binary:
        raise ValueError("The Antigravity CLI (agy) is not installed or not on PATH. No image was requested.")
    return [binary]


def _child_env():
    env = {key: value for key, value in os.environ.items() if key not in BILLING_KEYS}
    env.setdefault("NO_COLOR", "1")
    return env


def _image_kind(data):
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    return None


def _saved_images(conversation, started):
    folder = _home() / "brain" / conversation
    if not folder.is_dir():
        return []
    found = [
        f
        for f in folder.iterdir()
        if f.is_file() and not f.is_symlink() and f.suffix.lower() in IMAGE_SUFFIXES and f.stat().st_mtime >= started
    ]
    return sorted(found, key=lambda f: f.stat().st_mtime)


def _failure(status, message, code, remote=None):
    return {"status": status, "error": message, "code": code, "remote": remote or {"transport": TRANSPORT}}


def _run(argv, workdir, budget):
    """Run the headless turn; return (payload, stderr) or an outcome dict on failure."""
    try:
        proc = subprocess.run(  # noqa: S603 - fixed argv; the prompt is one argument, never shell text.
            argv,
            cwd=workdir,
            env=_child_env(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=budget + 60,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return _failure("unknown", "The Antigravity image turn did not finish in time; it was not resent.", "unknown")
    except OSError as exc:
        return _failure("failed", f"The Antigravity CLI could not start: {redact(str(exc))}", "transport")
    text = (proc.stdout or "").strip()
    try:
        payload = json.loads(text.splitlines()[-1]) if text else {}
    except json.JSONDecodeError:
        payload = {}
    return (payload if isinstance(payload, dict) else {}), (proc.stderr or text or "no output")


def _retain(images, workdir, conversation, remote):
    chosen = images[-1]
    data = chosen.read_bytes()
    suffix = _image_kind(data)
    if not data or len(data) > MAX_IMAGE_BYTES or suffix is None:
        return _failure("failed", "The Antigravity image is not a bounded PNG or JPEG file.", "artifact", remote)
    dest = workdir / f"antigravity-{conversation}{suffix}"
    if not dest.exists():
        dest.write_bytes(data)
    elif dest.read_bytes() != data:
        return _failure("failed", "A different retained Antigravity image already exists.", "artifact", remote)
    remote |= {"artifact_name": chosen.name, "saved_images": len(images)}
    return {"status": "complete", "path": str(dest), "remote": remote}


def generate_still(prompt, workdir, *, timeout, on_submitted=None):
    """Run one headless image turn and retain its newest saved image inside `workdir`."""
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    try:
        command = _command()
    except ValueError as exc:
        return _failure("unsupported", str(exc), "unsupported")
    budget = max(30, int(timeout))
    argv = [
        *command,
        "-p",
        INSTRUCTION + prompt,
        "--output-format",
        "json",
        "--print-timeout",
        f"{budget}s",
        "--disable-slash-commands",
    ]
    started = time.time() - 1
    if on_submitted is not None:
        on_submitted({"transport": TRANSPORT, "phase": "running"})
    ran = _run(argv, workdir, budget)
    if isinstance(ran, dict):
        return ran
    payload, stderr = ran
    conversation = payload.get("conversation_id")
    remote = {"transport": TRANSPORT, "conversationId": conversation, "status": payload.get("status")}
    quota = any(word in f"{payload.get('response') or ''} {stderr}".lower() for word in QUOTA_WORDS)
    images = _saved_images(str(conversation), started) if conversation else []
    if images:
        return _retain(images, workdir, conversation, remote)
    if quota:
        # The turn reached the account and was refused: a known rejection, never resent automatically.
        return _failure("quota", "The Antigravity subscription quota is exhausted.", "quota", remote) | {
            "submit_outcome": "rejected"
        }
    if not conversation:
        detail = redact(stderr.strip())[:300]
        return _failure("failed", f"The Antigravity CLI returned no conversation: {detail}", "transport", remote)
    return _failure("failed", "The Antigravity turn finished without a saved image.", "missing_file", remote)


def retrievable(job):
    """A submitted turn whose worker stopped before recording the result (no new turn is ever sent)."""
    remote = job.get("remote") or {}
    request = job.get("request") or {}
    return (
        request.get("route") == ROUTE
        and request.get("kind") == "image"
        and remote.get("transport") == TRANSPORT
        and job.get("state") in {"remote_pending", "downloading"}
    )


def retrieve(job, workdir, *, timeout):
    """Collect the image this job's turn already retained in its folder; never run another turn."""
    del timeout
    remote = dict(job.get("remote") or {})
    kept = sorted(
        f
        for f in Path(workdir).glob("antigravity-*")
        if f.is_file() and not f.is_symlink() and f.suffix.lower() in IMAGE_SUFFIXES
    )
    if len(kept) == 1:
        return {"status": "complete", "path": str(kept[0]), "remote": remote | {"recovered": True}}
    if kept:
        return _failure(
            "failed", "Several retained Antigravity images; keep the one to use and resume.", "ambiguous", remote
        )
    return _failure(
        "unknown", "The interrupted Antigravity turn left no retained image; it was not resent.", "unknown", remote
    )
