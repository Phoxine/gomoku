"""Give Codex bounded attempts to fix new Git diff diagnostics at turn end."""

import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
from pathlib import Path


DIAGNOSTIC = re.compile(
    r"^.+:\d+: (?:(?P<source>trailing whitespace|space before tab in indent|"
    r"indent with spaces|tab in indent|no newline at the end of file)"
    r"(?:, [a-zA-Z ]+)*\.|new blank line at EOF\.|leftover conflict marker)$"
)
EXCLUDED_PATHS = (
    ":(exclude,glob)**/.env",
    ":(exclude,glob)**/.env.*",
    ":(exclude,glob)**/*.pem",
    ":(exclude,glob)**/*.key",
    ":(exclude,glob)**/.aws/**",
    ":(exclude,glob)**/*credentials*",
)
# Keep checkout discovery and diff checks independent of the caller's repository.
GIT_LOCATION_VARIABLES = (
    "GIT_COMMON_DIR",
    "GIT_DIR",
    "GIT_INDEX_FILE",
    "GIT_OBJECT_DIRECTORY",
    "GIT_WORK_TREE",
)
MAX_WARNINGS = 8
MAX_RETRIES = 5


def git(root: Path, *args: str) -> subprocess.CompletedProcess[bytes]:
    env = {**os.environ, "LC_ALL": "C", "GIT_OPTIONAL_LOCKS": "0"}
    for name in GIT_LOCATION_VARIABLES:
        env.pop(name, None)
    return subprocess.run(
        ["git", "-c", "core.quotePath=true", *args],
        cwd=root,
        env=env,
        capture_output=True,
        timeout=2,
    )


def diagnostics(root: Path) -> set[str]:
    findings = set()
    for revision in ("HEAD", "--cached"):
        result = git(
            root, "diff", "--no-ext-diff", "--no-textconv", "--no-color",
            "--check", revision, "--", *EXCLUDED_PATHS,
        )
        if result.returncode not in {0, 2}:
            raise ValueError("Git diff check unavailable")
        # Git also prints the source line for whitespace findings. Keep only
        # locations and diagnostic labels in the cache and in hook output.
        lines = iter(result.stdout.decode("utf-8", errors="replace").split("\n"))
        for line in lines:
            match = DIAGNOSTIC.fullmatch(line)
            if match:
                findings.add(line)
                if match["source"]:
                    next(lines, None)
    return findings


def baseline_path(root: Path, session_id: str) -> Path:
    directory = Path(tempfile.gettempdir()) / f"gomoku-turn-diff-{os.getuid()}"
    directory.mkdir(mode=0o700, exist_ok=True)
    metadata = directory.lstat()
    if (
        not stat.S_ISDIR(metadata.st_mode)
        or metadata.st_uid != os.getuid()
        or stat.S_IMODE(metadata.st_mode) != 0o700
    ):
        raise ValueError("Hook cache directory is not private")
    key = json.dumps([str(root), session_id]).encode()
    return directory / hashlib.sha256(key).hexdigest()


def save_baseline(path: Path, baseline: dict) -> None:
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as saved:
        temporary = Path(saved.name)
        try:
            json.dump(baseline, saved)
            saved.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def check_turn(event: dict) -> dict[str, str]:
    event_name = event.get("hook_event_name")
    if event_name not in ("UserPromptSubmit", "Stop") or event.get("agent_id"):
        return {}
    cwd, session_id, turn_id = (event.get(key) for key in ("cwd", "session_id", "turn_id"))
    if not all(isinstance(value, str) and value for value in (cwd, session_id, turn_id)):
        return {}

    result = git(Path(cwd), "rev-parse", "--show-toplevel")
    if result.returncode != 0:
        return {}
    root = Path(os.fsdecode(result.stdout.removesuffix(b"\n"))).resolve()
    path = baseline_path(root, session_id)

    try:
        baseline = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        baseline = None
    matching_turn = isinstance(baseline, dict) and baseline.get("turn_id") == turn_id

    if event_name == "UserPromptSubmit":
        if not matching_turn:
            save_baseline(path, {"turn_id": turn_id, "findings": sorted(diagnostics(root)), "retries": 0})
        return {}

    if not matching_turn:
        return {}
    # Another Stop hook can continue the same turn after a clean check or warning.
    # Keep the baseline and retry count until the next turn starts.
    new_findings = sorted(diagnostics(root) - set(baseline["findings"]))
    if not new_findings:
        return {}
    message = "\n".join(new_findings[:MAX_WARNINGS])
    if len(new_findings) > MAX_WARNINGS:
        message += f"\n…and {len(new_findings) - MAX_WARNINGS} more."
    summary = f"Git diff check found new issues:\n{message}"
    retries = baseline["retries"]
    if retries >= MAX_RETRIES:
        return {"systemMessage": f"Git diff check reached its {MAX_RETRIES}-retry limit.\n{summary}"}
    baseline["retries"] = retries + 1
    save_baseline(path, baseline)
    return {
        "decision": "block",
        "reason": (
            f"{summary}\nFix the issues introduced by this turn within the task scope "
            f"(attempt {retries + 1} of {MAX_RETRIES}). "
            "Verify the diff again and report any remaining findings."
        ),
    }


if __name__ == "__main__":
    try:
        output = check_turn(json.load(sys.stdin))
    except (OSError, ValueError, TypeError, KeyError, AttributeError, subprocess.TimeoutExpired):
        # Let the turn finish when the local check is unavailable.
        output = {}
    print(json.dumps(output))
