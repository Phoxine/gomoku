"""Exercise the Stop hook in a temporary worktree without Docker or Node."""

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


HOOK = Path(__file__).resolve().parents[2] / ".codex/hooks/stop-validation.sh"
PYTHON_CHECKS = (
    "compose exec -T app uv run ruff format --check app/ tests/",
    "compose exec -T app uv run ruff check app/ tests/",
    "compose exec -T app uv run pytest",
)
NODE_TEST = "node --test scripts/tests/game_web_interactions_test.js"
CHECKS = ("compose ps --status running --services", "node --version", *PYTHON_CHECKS, NODE_TEST)


class StopValidationTest(unittest.TestCase):
    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        self.worktree = self.root / "worktree"
        self.worktree.mkdir()
        bin_path = self.root / "bin"
        bin_path.mkdir()
        for name in ("bash", "grep"):
            executable = shutil.which(name)
            self.assertIsNotNone(executable, f"{name} is required by the Stop hook")
            (bin_path / name).symlink_to(executable)
        (self.worktree / "scripts").mkdir()
        (self.worktree / "compose.yaml").touch()
        (self.worktree / ".env").touch()
        self.log = self.root / "commands"
        self.env = {
            "PATH": str(bin_path),
            "WORKTREE": str(self.worktree),
            "COMMAND_LOG": str(self.log),
            "NODE_VERSION": "v24.0.0",
            "RUNNING_SERVICES": "app\ndb",
        }
        self.stub(bin_path / "git", '[[ "$*" == "rev-parse --show-toplevel" ]] || exit 1\nprintf "%s\\n" "$WORKTREE"')
        self.stub(self.worktree / "scripts/resolve-compose-project-name.sh", "echo test-project")
        self.stub(self.worktree / "scripts/compose.sh", '''
printf 'compose %s\n' "$*" >> "$COMMAND_LOG"
if [[ "$*" == "ps --status running --services" ]]; then
  printf '%s\n' "$RUNNING_SERVICES"
elif [[ "$*" == "${FAIL_COMPOSE_STAGE:-}" ]]; then
  echo "Python check fixture failed"
  exit 1
fi
''')
        self.stub(bin_path / "node", '''
[[ "$PWD" == "$WORKTREE" ]] || exit 1
printf 'node %s\n' "$*" >> "$COMMAND_LOG"
if [[ "$#" == 1 && "$1" == "--version" ]]; then
  if [[ "${FAIL_NODE_VERSION:-}" == 1 ]]; then
    exit 1
  fi
  echo "$NODE_VERSION"
elif [[ "$#" == 2 && "$1" == "--test" && "$2" == "scripts/tests/game_web_interactions_test.js" ]]; then
  if [[ "${FAIL_NODE_TEST:-}" == 1 ]]; then
    echo "not ok 1 - fixture interaction"
    exit 1
  fi
  echo "ok 1 - fixture interaction"
else
  exit 1
fi
''')

    def stub(self, path: Path, body: str) -> None:
        path.write_text("#!/bin/bash\n" + body + "\n", encoding="utf-8")
        path.chmod(0o755)

    def run_hook(self, **env: str) -> subprocess.CompletedProcess[str]:
        if self.log.exists():
            self.log.unlink()
        return subprocess.run(
            ["bash", str(HOOK)],
            cwd=self.root,
            env=self.env | env,
            capture_output=True,
            text=True,
            timeout=10,
        )

    def commands(self) -> tuple[str, ...]:
        return tuple(self.log.read_text(encoding="utf-8").splitlines())

    def assert_success(self, result: subprocess.CompletedProcess[str]) -> None:
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "{}\n")
        self.assertIn("ok 1 - fixture interaction", result.stderr)
        self.assertEqual(self.commands(), CHECKS)

    def assert_failure(self, result: subprocess.CompletedProcess[str], diagnostic: str) -> None:
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertIn(diagnostic, result.stderr)

    def test_supported_node_runs_all_four_checks(self) -> None:
        for version in ("v24.0.0", "v26.1.2"):
            with self.subTest(version=version):
                self.assert_success(self.run_hook(NODE_VERSION=version))

    def test_missing_node_stops_before_tests(self) -> None:
        (self.root / "bin/node").unlink()
        result = self.run_hook()
        self.assert_failure(result, "Node.js is missing from PATH")
        self.assertIn("Node.js 24 or later", result.stderr)
        self.assertIn("docs/codex/prerequisites.md", result.stderr)
        self.assertEqual(self.commands(), CHECKS[:1])

    def test_unsupported_node_stops_before_tests(self) -> None:
        for version in ("v23.99.0", "unexpected output", "v24.0.0-rc.1"):
            with self.subTest(version=version):
                result = self.run_hook(NODE_VERSION=version)
                self.assert_failure(result, "unsupported Node.js version")
                self.assertIn("version 24 or later", result.stderr)
                self.assertIn("docs/codex/prerequisites.md", result.stderr)
                self.assertEqual(self.commands(), CHECKS[:2])

    def test_failed_version_command_stops_before_tests(self) -> None:
        result = self.run_hook(FAIL_NODE_VERSION="1")
        self.assert_failure(result, "node --version could not run")
        self.assertEqual(self.commands(), CHECKS[:2])

    def test_failed_node_suite_is_reported_and_a_fixed_retry_passes(self) -> None:
        result = self.run_hook(FAIL_NODE_TEST="1")
        self.assert_failure(result, "Node.js game web interaction tests failed")
        self.assertIn("not ok 1 - fixture interaction", result.stderr)
        self.assertEqual(self.commands(), CHECKS)
        self.assert_success(self.run_hook())

    def test_failed_python_stage_skips_remaining_stages(self) -> None:
        for index, stage in enumerate(PYTHON_CHECKS):
            with self.subTest(stage=stage):
                result = self.run_hook(FAIL_COMPOSE_STAGE=stage.removeprefix("compose "))
                self.assert_failure(result, "Python check fixture failed")
                self.assertEqual(self.commands(), CHECKS[:3 + index])

    def test_no_app_skips_even_when_node_is_missing(self) -> None:
        (self.root / "bin/node").unlink()
        result = self.run_hook(RUNNING_SERVICES="db")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "{}\n")
        self.assertIn("Skipping final validation: Docker Compose app service is not running", result.stderr)
        self.assertEqual(self.commands(), CHECKS[:1])
