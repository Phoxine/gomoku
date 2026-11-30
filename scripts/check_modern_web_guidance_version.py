"""Open one GitHub issue per newer stable Modern Web Guidance release."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path


SKILL = Path(".agents/skills/modern-web-guidance/SKILL.md")
STABLE_VERSION = r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"


def version_key(version: str) -> tuple[int, ...]:
    if not re.fullmatch(STABLE_VERSION, version):
        raise ValueError(f"Expected a stable version in major.minor.patch form: {version!r}")
    return tuple(map(int, version.split(".")))


def run_command(*args: str) -> str:
    return subprocess.run(
        args, check=True, stdout=subprocess.PIPE, text=True, timeout=60
    ).stdout.strip()


def check_release(skill: Path, repository: str) -> None:
    try:
        guidance = skill.read_text(encoding="utf-8")
    except FileNotFoundError:
        print("Modern Web Guidance skill is absent. Skipping version check.")
        return

    commands = re.findall(r"\bmodern-web-guidance@(\S+)\s+(search|retrieve)\b", guidance)
    pins = {version for version, _ in commands}
    if len(pins) != 1 or {command for _, command in commands} != {"search", "retrieve"}:
        raise ValueError("Expected search and retrieve to share one CLI version pin.")
    current = pins.pop()
    current_key = version_key(current)
    latest = json.loads(
        run_command(
            "npm", "view", "modern-web-guidance@latest", "version", "--json",
            "--registry=https://registry.npmjs.org", "--fetch-retries=0",
            "--fetch-timeout=10000",
        )
    )
    if not isinstance(latest, str):
        raise ValueError("npm did not return exactly one stable version.")
    if version_key(latest) <= current_key:
        print(f"No upgrade needed. Pinned {current}, npm latest {latest}.")
        return

    owner, _, _ = repository.partition("/")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository):
        raise ValueError("GITHUB_REPOSITORY must identify the repository as OWNER/NAME.")
    title = f"Upgrade Modern Web Guidance to {latest}"
    branch = f"infra/modern-web-guidance-{latest}"
    issues = json.loads(run_command(
        "gh", "api", "--paginate", "--slurp",
        f"repos/{repository}/issues?state=all&per_page=100",
    ))
    for page in issues:
        for issue in page:
            if issue["title"] == title and (
                "pull_request" not in issue or issue["state"] == "open"
            ):
                print(f"Upgrade already tracked: {issue['html_url']}")
                return

    pulls = json.loads(run_command(
        "gh", "api", "--method", "GET", f"repos/{repository}/pulls",
        "-f", "state=open", "-f", f"head={owner}:{branch}",
    ))
    if pulls:
        print(f"Upgrade PR already open: {pulls[0]['html_url']}")
        return

    body = f"""Modern Web Guidance is pinned at `{current}`. npm latest is `{latest}`.

- Review the [upstream release](https://github.com/GoogleChrome/modern-web-guidance/releases/tag/v{latest}) and confirm the minimum Node.js version.
- Update both CLI pins in `{SKILL}` in an isolated worktree on `{branch}`.
- Verify guide search and retrieval with telemetry disabled, and exercise the skill in a browser UI development task.
- Run the repository's pre-push checks and open an upgrade PR linked to this issue.
"""
    url = run_command(
        "gh", "api", "--method", "POST", f"repos/{repository}/issues",
        "-f", f"title={title}", "-f", f"body={body}", "--jq", ".html_url",
    )
    print(f"Created upgrade issue: {url}")


if __name__ == "__main__":
    try:
        check_release(SKILL, os.environ.get("GITHUB_REPOSITORY", ""))
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(f"Modern Web Guidance version check failed: {error}")
