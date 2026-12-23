"""Non-interactive agent transport. Never inherit provider credentials."""

import json
import math
import os
import re
import subprocess

QUOTA_COLUMNS = 4
# The agent CLI keeps its own sign-in and settings under the user profile, so it needs the profile and
# temp locations; provider API keys and other variables stay out.
AGENT_ENV = (
    "PATH",
    "SYSTEMROOT",
    "WINDIR",
    "PATHEXT",
    "LANG",
    "USERPROFILE",
    "HOMEDRIVE",
    "HOMEPATH",
    "HOME",
    "APPDATA",
    "LOCALAPPDATA",
    "TEMP",
    "TMP",
)
MAX_METRIC = 100000000000
PROMPT = "Read packet.json and contract.txt. Follow the style rules. Write only AuthorScene.jsx and content.json in this directory. Do not execute code or access other directories."
RETRY_PROMPT = (
    "Your scene was rejected: {error}\n"
    "The working directory is now {work}. It holds the same inputs and your last AuthorScene.jsx and content.json. "
    "Fix this problem there and keep the design and meaning unchanged. Write only AuthorScene.jsx and content.json in "
    "this directory. Do not execute code or access other directories."
)
CONVERSATION = r"[A-Za-z0-9][A-Za-z0-9-]{0,99}"


def parse_usage(text):
    limits = []
    for line in text.splitlines():
        fields = line.split("\t")
        if len(fields) != QUOTA_COLUMNS or not re.fullmatch(r"(?:100|[1-9]?\d)%", fields[2]):
            continue
        limits.append(
            {
                "group": fields[0][:100],
                "limit": fields[1][:100],
                "remaining_percent": int(fields[2][:-1]),
                "reset_at": fields[3][:100],
            }
        )
    return {"limits": limits[:32], "raw": text[:4096]}


def _call(work, argv, timeout):
    env = {k: os.environ[k] for k in AGENT_ENV if k in os.environ}
    return subprocess.run(  # noqa: S603 - explicit executable and argv without a shell
        argv,
        cwd=work,
        env=env,
        timeout=timeout,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


def quota(work, exe):
    try:
        result = _call(work, [exe, "usage"], 30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return parse_usage(result.stdout) if result.returncode == 0 else None


def is_claude(model):
    return model.startswith("claude-")


def _argv(work, args):
    """Both agents write files only: neither gets a shell, and both can continue a saved conversation."""
    resume = args.resume
    prompt = RETRY_PROMPT.format(error=resume["error"], work=work) if resume else PROMPT
    if is_claude(args.model):
        return [
            args.agent_command or "claude",
            "-p",
            prompt,
            "--model",
            args.model,
            "--effort",
            "high",
            "--safe-mode",
            "--tools",
            "Read,Write,Edit,Glob,Grep",
            "--permission-mode",
            "acceptEdits",
            "--output-format",
            "json",
            *(["--resume", resume["conversation_id"]] if resume else []),
        ]
    timeout = args.timeout
    return [
        args.agent_command or "agy",
        "-p",
        prompt,
        "--model",
        args.model,
        "--mode",
        "accept-edits",
        *(["--conversation", resume["conversation_id"]] if resume else ["--new-project"]),
        "--output-format",
        "json",
        "--print-timeout",
        f"{timeout // 60}m" if timeout % 60 == 0 else f"{timeout}s",
    ]


def _metrics(response, args):
    """Return conversation id, tokens in, tokens out and milliseconds for this turn alone, unchecked."""
    usage = response.get("usage")
    usage = usage if isinstance(usage, dict) else {}
    if is_claude(args.model):
        fresh = [usage.get("input_tokens"), usage.get("cache_creation_input_tokens", 0)]
        tokens_in = sum(fresh) if all(type(n) is int for n in fresh) else None
        return response.get("session_id"), tokens_in, usage.get("output_tokens"), response.get("duration_ms")
    duration = response.get("duration_seconds")
    if type(duration) in (float, int) and math.isfinite(duration):
        duration = round(duration * 1000)
    values = [usage.get("input_tokens"), usage.get("output_tokens"), duration]
    conversation = response.get("conversation_id")
    if args.resume and conversation == args.resume["conversation_id"]:
        # agy reports totals for the whole conversation, so a resumed turn subtracts the earlier ones.
        spent = args.resume["spent"]
        values = [
            value - spent[key] if type(value) is int else None
            for key, value in zip(("tokens_in", "tokens_out", "duration_ms"), values, strict=True)
        ]
    return conversation, *values


def look(work, prompt, model, timeout=600):
    """(answer text, usage) of one question about the files in `work`; the agent gets no shell."""
    argv = ["agy", "-p", prompt, "--model", model, "--mode", "accept-edits", "--new-project"]
    argv += ["--output-format", "json", "--print-timeout", f"{timeout}s"]
    result = _call(work, argv, timeout + 5)
    response = json.loads(result.stdout) if result.returncode == 0 else {}
    if not isinstance(response, dict) or not isinstance(response.get("response"), str):
        raise ValueError(f"{model} gave no answer.")
    usage = response.get("usage")
    return response["response"], usage if isinstance(usage, dict) else {}


def invoke(work, args, run, diagnostics):
    """Run one turn. `args.resume` is empty or holds the conversation id, the error and what it already consumed."""
    exe = args.agent_command or "agy"
    run["quota_before"] = None if is_claude(args.model) else quota(work, exe)
    try:
        result = _call(work, _argv(work, args), args.timeout + 5)
        run["exit_code"] = result.returncode
        diagnostics.update(stdout=result.stdout[:8192], stderr=result.stderr[:4096])
        if result.returncode:
            raise ValueError("Author agent failed.")
        response = json.loads(result.stdout)
        if not isinstance(response, dict):
            raise ValueError("Expected an agent JSON object.")
        if response.get("is_error"):
            raise ValueError("Author agent failed.")
        conversation, *values = _metrics(response, args)
        if isinstance(conversation, str) and re.fullmatch(CONVERSATION, conversation):
            run["conversation_id"] = conversation
        for field, value in zip(("tokens_in", "tokens_out", "duration_ms"), values, strict=True):
            if type(value) is int and 0 <= value < MAX_METRIC:
                run[field] = value
    finally:
        run["quota_after"] = None if is_claude(args.model) else quota(work, exe)
