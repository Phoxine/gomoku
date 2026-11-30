# Run game web interaction tests before pushing

## Goal and scope

Every task-branch push should run the same Node interaction suite that GitHub runs, in addition to the existing Ruff and Python checks. A developer should see the diagnostic if the test container fails to start or a required check fails. Fix the cause and rerun the full validation against the commit that will be pushed.

[PR #102](https://github.com/Phoxine/gomoku/pull/102) passed the local Stop hook and Chrome acceptance but failed the [GitHub Code Quality & Testing job](https://github.com/Phoxine/gomoku/actions/runs/45958152563/job/140369359669). The simulated DOM in the Node suite lacked `dataset`, so all 17 interaction tests stopped during startup. Commit [`0b9368a`](https://github.com/Phoxine/gomoku/commit/0b9368ae279d91274d06671a8bdbbffe107af966) repaired the fixtures and added regression cases. The [GitHub job passed on the fix](https://github.com/Phoxine/gomoku/actions/runs/45958666318/job/140371018205). The suite already exists on main, so the Stop hook change can land independently of PR #102.

## Decisions

- Run `node --test scripts/tests/game_web_interactions_test.js` in the one-off Compose `web-test` service, using the same pinned Node.js 24 image locally and in CI. Keep Ruff and pytest in the isolated Compose app container.
- Mount only the test and game asset directories read-only. Run the test container without a network connection and remove it after each run.
- Run the Node check on every full Stop hook invocation, including documentation-only pushes, once the running-app check passes. Preserve existing skip behavior for sessions without a configured, running app. For any push, the delivery workflow requires the app to be running and rejects a skipped hook.
- Preserve the hook's structured stdout. Print stage progress, Node output, and failure diagnostics to stderr. Container or test failures return a failing status. Keep the GitHub Node test as a separate check after push.

## Milestones

### 1. Draft the developer workflow documentation

Describe the containerized Node and Python checks in [development setup](../../development.md) and [pre-push validation](../../../.agents/skills/create-pr/SKILL.md#3-validate-before-pushing). Document the first-run image pull in [Codex host prerequisites](../../codex/prerequisites.md). Make the delivery instructions require completed Ruff format, Ruff lint, pytest, and Node checks against the intended commit. When a check fails, identify its diagnostic, fix the code, test, or environment as appropriate, and rerun the failing check and the full hook. Review the documented workflow alongside the hook behavior in the implementation PR. Follow the [skill validation workflow](../../../.agents/skills/validate-skill/SKILL.md) for the create-pr skill update.

### 2. Add the Node check and regression coverage

Update [stop-validation.sh](../../../.codex/hooks/stop-validation.sh) after the existing running-app guard to run the [same Compose test service used by GitHub](../../../.github/workflows/ci.yml). Preserve fail-fast behavior and the existing success and skip contracts.

Add version-controlled tests in `scripts/tests/stop_validation_test.py` using the Python standard library. Use a temporary checkout fixture and controlled command stubs to cover the hook's outcomes without starting Docker or modifying the real worktree. Run the new tests in the relevant [CI job](../../../.github/workflows/ci.yml) alongside the real Node interaction test. Control command lookup to verify the hook runs without host Node. Stub the hook's Git worktree lookup so the fixtures also run in the app image without Git.

### 3. Verify failure, recovery, and clean delivery

Run the commands below from the isolated implementation worktree. The shell syntax check, exact Node suite, hook regression suite, and full Stop hook must all pass. Run the [documentation checker](../../../scripts/check-docs.sh) with the intended files staged, then run the full hook against the commit to be pushed.

```bash
bash scripts/compose.sh run --rm --no-deps -T --interactive=false web-test
bash -n .codex/hooks/stop-validation.sh
bash scripts/compose.sh up --build -d
bash scripts/compose.sh exec -T app uv run python -m unittest discover -s /workspace/scripts/tests -p stop_validation_test.py
bash scripts/check-docs.sh
bash .codex/hooks/stop-validation.sh
git diff --check
```

| Case | Expected result |
| --- | --- |
| Running app, passing checks | The hook runs all three Python stages and the Node test container. Exit 0 with the existing success JSON on stdout. |
| Node test container cannot start | The hook exposes Docker's diagnostic on stderr, exits nonzero, and does not report success. |
| Node tests deliberately fail in a fixture | The hook exits nonzero, exposes the failing assertion or diagnostic on stderr, and does not report success. |
| A Python stage fails in a fixture | The hook still exits nonzero and identifies the failed stage. |
| No running app | The hook preserves its skip message. Start the project's app and rerun the full hook before pushing. |
| A failing check is fixed | The targeted check passes, then every required check passes in a fresh full run against the exact intended commit. |

If a check fails, inspect its first diagnostic and reproduce it with the stage's command. Fix an environment failure in the same isolated worktree. Fix an application or fixture failure in the task branch and update the intended commit before repeating full validation. If the hook change itself needs to be reverted, revert the hook, its fixture tests, the CI step that runs them, and the associated documentation together. Preserve existing GitHub coverage and Node checks during recovery.

## Pull requests

| PR | Deliverables and acceptance |
| --- | --- |
| Plan | This execution plan on `plan/stop-validation-node-tests`, with documentation checks and full existing push validation. |
| [Implementation PR #106](https://github.com/Phoxine/gomoku/pull/106) | Hook, shared Node test container, delivery instructions, regression tests, and CI wiring. |

## Progress and review

- [x] 2026-11-27 Identified the local validation gap from PR #102 and the existing GitHub command.
- [x] 2026-11-30 Verified the existing suite on Node.js v24.15.0. All 17 tests passed.
- [x] 2026-11-30 Drafted the host and pre-push documentation, and validated the create-pr skill format.
- [x] 2026-11-30 Implemented and reviewed the hook, then verified it on the isolated Compose stack with host Node.js v24.15.0.
- [x] 2026-11-30 Verified the GitHub CI run and moved this plan to the completed directory.
- [x] 2026-11-30 Switched local and CI web tests to the pinned Compose service and verified the container and hook fixtures.

## Outcomes and retrospective

The original host-Node implementation passed Ruff format, Ruff lint, 290 pytest tests, and 19 Node interaction tests. Its [GitHub CI run](https://github.com/Phoxine/gomoku/actions/runs/46343605989) also passed.

The user then selected the dedicated Node test container so local Stop validation and GitHub CI can use the same Node.js runtime. The follow-up replaces the host version gate with an explicitly targeted Compose service and tests container startup failure and Node assertion failure separately.

The Node.js 24.15.0 container passed all 19 web interaction tests. The five hook fixtures passed, including a run with no host Node on its PATH and recovery from a simulated Node assertion failure. The container follow-up is delivered separately from the merged host-Node PR.
