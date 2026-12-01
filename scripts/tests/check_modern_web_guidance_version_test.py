"""Exercise the release checker without contacting npm or GitHub."""

import io
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import check_modern_web_guidance_version as checker


class ReleaseCheckTest(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.skill = Path(directory.name) / "SKILL.md"
        self.skill.write_text(
            "npx --yes modern-web-guidance@1.0.2 search dialog\n"
            "npx --yes modern-web-guidance@1.0.2 retrieve dialog\n",
            encoding="utf-8",
        )
        command_patch = patch.object(checker, "run_command")
        self.run_command = command_patch.start()
        self.addCleanup(command_patch.stop)
        capture = patch("sys.stdout", new_callable=io.StringIO)
        self.output = capture.start()
        self.addCleanup(capture.stop)

    def check(self) -> None:
        checker.check_release(self.skill, "owner/gomoku")

    def test_missing_skill_skips_before_querying_npm(self) -> None:
        self.skill.unlink()
        self.check()
        self.run_command.assert_not_called()
        self.assertIn("Skipping version check", self.output.getvalue())

    def test_same_or_older_release_does_not_query_github(self) -> None:
        for version in ("1.0.2", "1.0.1"):
            with self.subTest(version=version):
                self.run_command.reset_mock()
                self.run_command.return_value = json.dumps(version)
                self.check()
                self.run_command.assert_called_once()
                self.assertEqual(self.run_command.call_args.args[0], "npm")

    def test_newer_release_opens_issue_with_validation_steps(self) -> None:
        self.run_command.side_effect = [
            '"1.0.10"', "[[]]", "[]", "https://example.test/issues/1",
        ]
        self.check()
        args = self.run_command.call_args.args
        self.assertEqual(args[:5], ("gh", "api", "--method", "POST", "repos/owner/gomoku/issues"))
        self.assertIn("title=Upgrade Modern Web Guidance to 1.0.10", args)
        self.assertIn("`1.0.2`", args[8])
        self.assertIn("`infra/modern-web-guidance-1.0.10`", args[8])
        self.assertIn("Verify guide search and retrieval", args[8])
        self.assertIn("https://example.test/issues/1", self.output.getvalue())

    def test_tracking_issue_on_later_page_prevents_duplicates(self) -> None:
        issue = {
            "title": "Upgrade Modern Web Guidance to 1.1.0",
            "state": "closed",
            "html_url": "https://example.test/issues/10",
        }
        self.run_command.side_effect = ['"1.1.0"', json.dumps([[], [issue]])]
        self.check()
        self.assertEqual(self.run_command.call_count, 2)
        self.assertIn(issue["html_url"], self.output.getvalue())

    def test_matching_open_pr_branch_prevents_duplicates(self) -> None:
        url = "https://example.test/pull/20"
        self.run_command.side_effect = ['"1.1.0"', "[[]]", json.dumps([{"html_url": url}])]
        self.check()
        self.assertEqual(self.run_command.call_count, 3)
        self.assertIn("head=owner:infra/modern-web-guidance-1.1.0", self.run_command.call_args.args)
        self.assertIn(url, self.output.getvalue())

    def test_inconsistent_cli_pins_fail_before_querying_npm(self) -> None:
        self.skill.write_text(
            "npx modern-web-guidance@1.0.2 search dialog\n"
            "npx modern-web-guidance@1.0.3 retrieve dialog\n",
            encoding="utf-8",
        )
        with self.assertRaisesRegex(ValueError, "share one CLI version pin"):
            self.check()
        self.run_command.assert_not_called()

    def test_prerelease_or_invalid_npm_response_fails_before_querying_github(self) -> None:
        for response in ('"1.1.0-beta.1"', '["1.1.0","1.1.1"]'):
            with self.subTest(response=response):
                self.run_command.reset_mock()
                self.run_command.return_value = response
                with self.assertRaisesRegex(ValueError, "stable version"):
                    self.check()
                self.run_command.assert_called_once()

    def test_registry_failure_stops_before_querying_github(self) -> None:
        self.run_command.side_effect = subprocess.CalledProcessError(1, "npm")
        with self.assertRaises(subprocess.CalledProcessError):
            self.check()
        self.run_command.assert_called_once()

    def test_github_failure_stops_without_creating_an_issue(self) -> None:
        self.run_command.side_effect = ['"1.1.0"', subprocess.CalledProcessError(1, "gh")]
        with self.assertRaises(subprocess.CalledProcessError):
            self.check()
        self.assertEqual(self.run_command.call_count, 2)
