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
NODE_TEST = "compose run --rm --no-deps -T --interactive=false web-test"
CHECKS = ("compose ps --status running --services", *PYTHON_CHECKS, NODE_TEST)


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
elif [[ "$#" == 6 && "$1" == run && "$2" == --rm && "$3" == --no-deps &&
        "$4" == -T && "$5" == --interactive=false && "$6" == web-test ]]; then
  [[ "$PWD" == "$WORKTREE" ]] || exit 1
  if [[ "${FAIL_WEB_TEST_START:-}" == 1 ]]; then
    echo "fixture failed to start web-test" >&2
    exit 125
  fi
  if [[ "${FAIL_NODE_TEST:-}" == 1 ]]; then
    echo "not ok 1 - fixture interaction"
    exit 1
  fi
  echo "ok 1 - fixture interaction"
elif [[ "$1" != exec ]]; then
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

    def test_runs_all_four_checks_without_host_node(self) -> None:
        self.assert_success(self.run_hook())

    def test_failed_web_test_start_is_reported(self) -> None:
        result = self.run_hook(FAIL_WEB_TEST_START="1")
        self.assert_failure(result, "web-test container or Node.js game web interaction tests failed")
        self.assertIn("fixture failed to start web-test", result.stderr)
        self.assertEqual(self.commands(), CHECKS)

    def test_failed_node_suite_is_reported_and_a_fixed_retry_passes(self) -> None:
        result = self.run_hook(FAIL_NODE_TEST="1")
        self.assert_failure(result, "web-test container or Node.js game web interaction tests failed")
        self.assertIn("not ok 1 - fixture interaction", result.stderr)
        self.assertEqual(self.commands(), CHECKS)
        self.assert_success(self.run_hook())

    def test_failed_python_stage_skips_remaining_stages(self) -> None:
        for index, stage in enumerate(PYTHON_CHECKS):
            with self.subTest(stage=stage):
                result = self.run_hook(FAIL_COMPOSE_STAGE=stage.removeprefix("compose "))
                self.assert_failure(result, "Python check fixture failed")
                self.assertEqual(self.commands(), CHECKS[:2 + index])

    def test_no_app_skips_before_running_test_container(self) -> None:
        result = self.run_hook(RUNNING_SERVICES="db")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "{}\n")
        self.assertIn("Skipping final validation: Docker Compose app service is not running", result.stderr)
        self.assertEqual(self.commands(), CHECKS[:1])
