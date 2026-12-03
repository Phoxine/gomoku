"""Exercise the turn-end Codex hooks in a temporary Git repository."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


HOOK = Path(__file__).resolve().parents[2] / ".codex/hooks/turn-diff-check.py"


class TurnDiffCheckTest(unittest.TestCase):
    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        bin_path = self.root / "bin"
        bin_path.mkdir()
        git_executable = shutil.which("git")
        self.assertIsNotNone(git_executable)
        (bin_path / "git").symlink_to(git_executable)
        self.env = {
            **os.environ,
            "HOME": str(self.root),
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "PATH": str(bin_path),
            "TMPDIR": str(self.root),
        }
        self.git("init", "-q")
        self.write("game.txt", "board\n")
        self.write("plan.md", "plan\n")
        self.git("add", ".")
        self.git("-c", "user.name=Hook Test", "-c", "user.email=hook@example.test", "commit", "-qm", "Baseline")

    def git(self, *args: str) -> None:
        subprocess.run(["git", *args], cwd=self.repo, env=self.env, check=True, capture_output=True)

    def write(self, name: str, text: str) -> None:
        (self.repo / name).write_text(text, encoding="utf-8")

    def hook(self, event: str, **fields: str | bool) -> dict:
        payload = {
            "hook_event_name": event,
            "cwd": str(self.repo),
            "session_id": "session",
            "turn_id": "turn",
            **fields,
        }
        result = subprocess.run(
            [sys.executable, str(HOOK)],
            input=json.dumps(payload),
            env=self.env,
            capture_output=True,
            text=True,
            timeout=6,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        return json.loads(result.stdout)

    def test_read_only_turn_ignores_existing_problems(self) -> None:
        self.write("plan.md", "existing problem \n")
        self.assertEqual(self.hook("UserPromptSubmit"), {})
        self.assertEqual(self.hook("Stop"), {})

    def test_clean_change_is_silent(self) -> None:
        self.hook("UserPromptSubmit")
        self.write("plan.md", "updated plan\n")
        self.assertEqual(self.hook("Stop"), {})

    def test_clean_stops_preserve_the_baseline_and_retry_count(self) -> None:
        self.hook("UserPromptSubmit")
        self.assertEqual(self.hook("Stop"), {})
        self.assertEqual(self.hook("Stop", stop_hook_active=True), {})
        self.write("game.txt", "first problem \n")
        self.assertIn("attempt 1 of 5", self.hook("Stop", stop_hook_active=True)["reason"])
        self.write("game.txt", "board\n")
        self.assertEqual(self.hook("Stop", stop_hook_active=True), {})
        self.write("game.txt", "another problem \n")
        self.assertIn("attempt 2 of 5", self.hook("Stop", stop_hook_active=True)["reason"])

    def test_reports_other_git_whitespace_diagnostics(self) -> None:
        self.hook("UserPromptSubmit")
        self.write("game.txt", " \tboard\n\n")
        message = self.hook("Stop")["reason"]
        self.assertIn("space before tab in indent", message)
        self.assertIn("blank line at EOF", message)

    def test_accepts_plus_prefix_and_ignores_benign_git_stderr(self) -> None:
        self.git("config", "core.autocrlf", "true")
        self.hook("UserPromptSubmit")
        self.write("+notes.txt", "fake.txt:42: trailing whitespace. \n<<<<<<< HEAD\n")
        self.git("add", "+notes.txt")
        message = self.hook("Stop")["reason"]
        self.assertIn("+notes.txt:1: trailing whitespace", message)
        self.assertIn("+notes.txt:2: leftover conflict marker", message)
        self.assertNotIn("fake.txt", message)

    def test_new_diagnostics_request_a_fix_without_including_source_lines(self) -> None:
        self.write("plan.md", "existing problem \n")
        self.hook("UserPromptSubmit")
        self.write("game.txt", "private test content \n<<<<<<< HEAD\n")
        output = self.hook("Stop")
        self.assertEqual(output["decision"], "block")
        self.assertIn("game.txt:1: trailing whitespace", output["reason"])
        self.assertIn("game.txt:2: leftover conflict marker", output["reason"])
        self.assertNotIn("plan.md", output["reason"])
        self.assertNotIn("private test content", output["reason"])
        self.write("game.txt", "fixed content\n")
        self.assertEqual(self.hook("Stop", stop_hook_active=True), {})
        self.assertEqual(self.hook("Stop"), {})

    def test_remaining_findings_warn_after_five_continuations(self) -> None:
        self.hook("UserPromptSubmit")
        self.write("game.txt", "problem \n")
        for attempt in range(1, 6):
            output = self.hook("Stop", stop_hook_active=attempt > 1)
            self.assertEqual(output["decision"], "block")
            self.assertIn(f"attempt {attempt} of 5", output["reason"])
        output = self.hook("Stop", stop_hook_active=True)
        self.assertEqual(set(output), {"systemMessage"})
        self.assertIn("5-retry limit", output["systemMessage"])
        self.assertIn("game.txt:1: trailing whitespace", output["systemMessage"])
        self.hook("UserPromptSubmit")
        self.assertEqual(self.hook("Stop"), output)
        self.hook("UserPromptSubmit", turn_id="next-turn")
        self.assertEqual(self.hook("Stop", turn_id="next-turn"), {})

    def test_checks_staged_and_unstaged_changes(self) -> None:
        self.hook("UserPromptSubmit")
        self.write("game.txt", "staged problem \n")
        self.git("add", "game.txt")
        self.write("game.txt", "board\n")
        self.write("plan.md", "unstaged problem \n")
        message = self.hook("Stop")["reason"]
        self.assertIn("game.txt:1: trailing whitespace", message)
        self.assertIn("plan.md:1: trailing whitespace", message)

    def test_does_not_use_other_turn_or_session_baseline(self) -> None:
        self.hook("UserPromptSubmit")
        self.write("game.txt", "new problem \n")
        self.assertEqual(self.hook("Stop", turn_id="other"), {})
        self.assertEqual(self.hook("Stop", session_id="other"), {})
        self.assertIn("game.txt", self.hook("Stop")["reason"])

    def test_steering_and_subagent_events_preserve_the_active_turn(self) -> None:
        self.hook("UserPromptSubmit")
        self.write("game.txt", "problem \n")
        self.assertIn("attempt 1 of 5", self.hook("Stop")["reason"])
        self.hook("UserPromptSubmit")
        self.hook("UserPromptSubmit", turn_id="subagent-turn", agent_id="reviewer")
        output = self.hook("Stop", stop_hook_active=True)
        self.assertIn("game.txt:1: trailing whitespace", output["reason"])
        self.assertIn("attempt 2 of 5", output["reason"])

    def test_staged_credentials_and_untracked_files_are_excluded(self) -> None:
        self.hook("UserPromptSubmit")
        self.write(".env", "fixture \n")
        self.write("credentials-guide.md", "fixture \n")
        self.git("add", ".env", "credentials-guide.md")
        self.write("untracked.txt", "fixture \n")
        self.assertEqual(self.hook("Stop"), {})
