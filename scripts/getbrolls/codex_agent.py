"""One structured question to a Codex model on the person's own subscription.

The prompt goes in on stdin and the answer must match a JSON schema. The model gets an empty
working folder, a read-only sandbox and no provider keys. Every call leaves one line with its
tokens and time in the project's usage log, so the cost of a step can be reported.
"""

import concurrent.futures
import contextvars
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from .graphics_agent import AGENT_ENV
from .http import ProviderError, SourceRefusedError
from .models import now
from .runtime import record_warning, stderr_tail

VIEWER = "gpt-6-luna"
PLANNER = "gpt-6.3-astra"
EFFORTS = ("low", "medium", "high", "xhigh")
WORKERS = 8
CODEX_ENV = (*AGENT_ENV, "CODEX_HOME", "COMSPEC", "SYSTEMDRIVE")
USAGE_FIELDS = ("input_tokens", "cached_input_tokens", "output_tokens")
_log_lock = threading.Lock()


def obj(**properties):
    """Strict JSON-schema object: every property is required and nothing else is allowed."""
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def array(items):
    return {"type": "array", "items": items}


def enum(*values):
    return {"type": "string", "enum": list(values)}


TEXT = {"type": "string"}
INTEGER = {"type": "integer"}
FLAG = {"type": "boolean"}


def _usage(stdout):
    for line in reversed(stdout.splitlines()):
        if '"turn.completed"' in line:
            try:
                usage = json.loads(line).get("usage") or {}
            except (ValueError, AttributeError):
                return {}
            return {key: usage[key] for key in USAGE_FIELDS if isinstance(usage.get(key), int)}
    return {}


def record(log, row):
    """Add one model call to the usage log of the project."""
    if log is None:
        return
    with _log_lock:
        Path(log).parent.mkdir(parents=True, exist_ok=True)
        with Path(log).open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")


def ask(prompt, schema, *, step, images=(), model=VIEWER, effort="high", timeout=600, log=None):  # noqa: PLR0913 - one keyword per fact the call and its usage record need
    """The model's answer as parsed JSON, or ProviderError when it gave none."""
    exe = shutil.which("codex")
    if not exe:
        raise ProviderError("Codex CLI not found: install it and sign in once with `codex login`.")
    started = time.monotonic()
    row = {"at": now(), "step": step, "model": model, "effort": effort, "images": len(images), "ok": False}
    with tempfile.TemporaryDirectory(prefix="gb-codex-") as folder:
        work = Path(folder)
        (work / "empty").mkdir()
        (work / "schema.json").write_text(json.dumps(schema), encoding="utf-8")
        answer = work / "answer.json"
        argv = [exe, "exec", "-m", model, "-c", f"model_reasoning_effort={effort}", "-s", "read-only"]
        argv += ["--ephemeral", "--skip-git-repo-check", "-C", str(work / "empty"), "--json"]
        argv += ["--output-schema", str(work / "schema.json"), "-o", str(answer)]
        for image in images:
            argv += ["-i", str(image)]
        try:
            done = subprocess.run(
                [*argv, "-"],
                input="Do not run commands or read files.\n" + prompt,
                env={k: os.environ[k] for k in CODEX_ENV if k in os.environ},
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                check=False,
            )
            row.update(_usage(done.stdout))
            if done.returncode or not answer.is_file():
                raise ProviderError(f"{model} gave no answer for {step}: {stderr_tail(done.stderr) or 'no detail'}")
            result = json.loads(answer.read_text(encoding="utf-8"))
            row["ok"] = True
            return result
        except subprocess.TimeoutExpired:
            raise ProviderError(f"{model} did not answer {step} within {timeout} s.") from None
        except ValueError as exc:
            if isinstance(exc, ProviderError):
                raise
            raise ProviderError(f"{model} answered {step} with invalid JSON.") from None
        finally:
            row["seconds"] = round(time.monotonic() - started, 1)
            record(log, row)


def in_parallel(work, jobs, workers=WORKERS):
    """[(job, result or None)] in order; a failed job becomes a warning and never stops the others.

    Only a source that refuses this computer stops the jobs that have not started: they stay undone.
    """
    out, refused = [], threading.Event()

    def run(job):
        if refused.is_set():
            return None
        try:
            return work(job)
        except SourceRefusedError:
            refused.set()
            raise

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        # The context carries the running command, so that a warning inside a job reaches its answer.
        futures = [(job, pool.submit(contextvars.copy_context().run, run, job)) for job in jobs]
        for job, future in futures:
            try:
                out.append((job, future.result()))
            except (ValueError, OSError, subprocess.SubprocessError) as exc:
                record_warning("CHAPTER_ITEM_FAILED", str(exc))
                out.append((job, None))
    return out


def usage_since(log, start_line=0):
    """Totals per step and model from the usage log, counting from `start_line`."""
    path = Path(log)
    if not path.is_file():
        return []
    totals = {}
    for line in path.read_text(encoding="utf-8").splitlines()[start_line:]:
        row = json.loads(line)
        total = totals.setdefault((row["step"], row["model"], row["effort"]), {"calls": 0, "failed": 0})
        total["calls"] += 1
        total["failed"] += not row["ok"]
        for key in USAGE_FIELDS:
            total[key] = total.get(key, 0) + (row.get(key) or 0)
    return [{"step": s, "model": m, "effort": e, **total} for (s, m, e), total in totals.items()]


def usage_lines(log):
    path = Path(log)
    return len(path.read_text(encoding="utf-8").splitlines()) if path.is_file() else 0
