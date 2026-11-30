# Run game web interaction tests before pushing

## Goal and scope

Every task-branch push should run the same Node interaction suite that GitHub runs, in addition to the existing Ruff and Python checks. A developer should see an actionable failure if Node.js is missing, its version is unsupported, or any required check fails. Fix the cause and rerun the full validation against the commit that will be pushed.

[PR #102](https://github.com/Phoxine/gomoku/pull/102) passed the local Stop hook and Chrome acceptance but failed the [GitHub Code Quality & Testing job](https://github.com/Phoxine/gomoku/actions/runs/45958152563/job/140369359669). The simulated DOM in the Node suite lacked `dataset`, so all 17 interaction tests stopped during startup. Commit [`0b9368a`](https://github.com/Phoxine/gomoku/commit/0b9368ae279d91274d06671a8bdbbffe107af966) repaired the fixtures and added regression cases. The [GitHub job passed on the fix](https://github.com/Phoxine/gomoku/actions/runs/45958666318/job/140371018205). The suite already exists on main, so the Stop hook change can land independently of PR #102.

## Decisions

- Use the host Node.js executable to run the repository-owned `node --test scripts/tests/game_web_interactions_test.js` command from the worktree root. It uses the built-in Node test runner. Keep Ruff and pytest in the isolated Compose app container.
- Use stable Node.js 24 or later as the local validation baseline, verified on Node.js 24. Document the minimum and check it before running tests. Report the missing executable or unsupported version with the expected minimum and a link or path to the host prerequisites.
- Run the Node check on every full Stop hook invocation, including documentation-only pushes, once the running-app check passes. Preserve existing skip behavior for sessions without a configured, running app. For any push, the delivery workflow requires the app to be running and rejects a skipped hook.
- Preserve the hook's structured stdout. Print stage progress, Node output, and failure diagnostics to stderr. Missing Node.js, an unsupported version, and any failed check return a failing status. Keep the existing GitHub Node test as a separate check after push.

## Milestones

### 1. Draft the developer workflow documentation

Draft the Node.js prerequisite and `node --version` verification in [Codex host prerequisites](../../codex/prerequisites.md). Describe the host-side Node test and containerized Python checks in [development setup](../../development.md) and [pre-push validation](../../../.agents/skills/create-pr/SKILL.md#3-validate-before-pushing). Make the delivery instructions require completed Ruff format, Ruff lint, pytest, and Node checks against the intended commit. When a check fails, identify its diagnostic, fix the code, test, or environment as appropriate, and rerun the failing check and the full hook. Review the documented workflow alongside the hook behavior in the implementation PR. Follow the [skill validation workflow](../../../.agents/skills/validate-skill/SKILL.md) for the create-pr skill update.

### 2. Add the Node check and regression coverage

Update [stop-validation.sh](../../../.codex/hooks/stop-validation.sh) after the existing running-app guard. Validate the Node prerequisite before running the test stages and run the [same suite and command used by GitHub](../../../.github/workflows/ci.yml). Preserve fail-fast behavior and the existing success and skip contracts. Check the installed version reliably and make an unsupported version distinguishable from a test failure.

Add version-controlled tests in `scripts/tests/stop_validation_test.py` using the Python standard library. Use a temporary checkout fixture and controlled command stubs to cover the hook's outcomes without starting Docker or modifying the real worktree. Run the new tests in the relevant [CI job](../../../.github/workflows/ci.yml) alongside the real Node interaction test. Keep fixture setup local to the tests. Control command lookup so the missing-Node case cannot see a real Node executable. Stub the hook's Git worktree lookup so the fixtures also run in the app image without Git.

### 3. Verify failure, recovery, and clean delivery

Run the commands below from the isolated implementation worktree. The shell syntax check, exact Node suite, hook regression suite, and full Stop hook must all pass. Run the [documentation checker](../../../scripts/check-docs.sh) with the intended files staged, then run the full hook against the commit to be pushed.

```bash
node --version
node --test scripts/tests/game_web_interactions_test.js
bash -n .codex/hooks/stop-validation.sh
bash scripts/compose.sh up --build -d
bash scripts/compose.sh exec -T app uv run python -m unittest discover -s /workspace/scripts/tests -p stop_validation_test.py
bash scripts/check-docs.sh
bash .codex/hooks/stop-validation.sh
git diff --check
```

| Case | Expected result |
| --- | --- |
| Supported Node, running app, passing checks | The hook runs the exact Node command and all three Python stages. Exit 0 with the existing success JSON on stdout. |
| Node missing or unsupported, with app running | The hook exits nonzero and names the prerequisite and minimum version. The developer installs or selects a supported Node before retrying. |
| Node tests deliberately fail in a fixture | The hook exits nonzero, exposes the failing assertion or diagnostic on stderr, and does not report success. |
| A Python stage fails in a fixture | The hook still exits nonzero and identifies the failed stage. |
| No running app | The hook preserves its skip message. Start the project's app and rerun the full hook before pushing. |
| A failing check is fixed | The targeted check passes, then every required check passes in a fresh full run against the exact intended commit. |

If a check fails, inspect its first diagnostic and reproduce it with the stage's command. Fix an environment failure in the same isolated worktree. Fix an application or fixture failure in the task branch and update the intended commit before repeating full validation. If the hook change itself needs to be reverted, revert the hook, its fixture tests, the CI step that runs them, and the associated documentation together. Preserve existing GitHub coverage and Node checks during recovery.

## Pull requests

| PR | Deliverables and acceptance |
| --- | --- |
| Plan | This execution plan on `plan/stop-validation-node-tests`, with documentation checks and full existing push validation. |
| [Implementation PR #106](https://github.com/Phoxine/gomoku/pull/106) | Hook, host prerequisites, delivery instructions, regression tests, and CI wiring for the new hook tests. |

## Progress and review

- [x] 2026-11-27 Identified the local validation gap from PR #102 and the existing GitHub command.
- [x] 2026-11-30 Verified the existing suite on Node.js v24.15.0. All 17 tests passed.
- [x] 2026-11-30 Drafted the host and pre-push documentation, and validated the create-pr skill format.
- [x] 2026-11-30 Implemented and reviewed the hook, then verified it on the isolated Compose stack with host Node.js v24.15.0.
- [x] 2026-11-30 Verified the GitHub CI run and moved this plan to the completed directory.

## Outcomes and retrospective

The full Stop hook passed Ruff format, Ruff lint, 290 pytest tests, and 19 Node interaction tests using host Node.js v24.15.0.

The seven hook fixture tests passed in the app container. Missing Node, unsupported and malformed versions, and a failing version command stopped validation before the test stages. A simulated Node assertion was visible on stderr with exit status 2. Running the same fixture with the failure removed passed all stages and returned the success JSON. Each Python stage still fails fast, and a stopped app still returns the existing skip response.

The [GitHub CI run for implementation commit `ba3fcec`](https://github.com/Phoxine/gomoku/actions/runs/46343605989) passed. The Code Quality & Testing job ran both the real Node interaction suite and the Stop hook fixtures. The local hook now covers the same interaction suite before push.
