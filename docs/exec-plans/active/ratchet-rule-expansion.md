# Expand the Local Ratchet Pilot

## Goal and scope

Give Codex immediate guidance when it runs Docker Compose directly or runs project Python commands on the host. Use `warn` for those command rules. Track whether the web interaction tests passed after the latest edit to the game JavaScript or its test. Start that freshness rule at `shadow` so developers can inspect the results.

Use [PR #124](https://github.com/Phoxine/gomoku/pull/124) as the baseline for the existing Python `tests-fresh` trial. It verified a Compose-aware rule with `ratchet propose` after the built-in template treated successful Compose runs as stale. The follow-up is local and opt-in. It adds no CI job, shared hooks, or Git hook. Keep the current command policy, sandbox, and required pre-push validation in place.

The project's [environment requirements](../../../AGENTS.md#environment-setup-and-testing), [Compose wrapper](../../../scripts/compose.sh), and [test commands](../../development.md#run-tests) define the expected workflow. Use [Ratchet's README](https://github.com/itsthecsguy/ratchet#1-typecheck-your-existing-skills) and [rule format](https://github.com/itsthecsguy/ratchet/blob/v0.4.0/docs/SKILL-FORMAT.md) for candidate rules and fixtures. The original pilot used [Ratchet 0.2.2](https://github.com/itsthecsguy/ratchet/releases/tag/v0.2.2). Use [Ratchet 0.4.0](https://github.com/itsthecsguy/ratchet/releases/tag/v0.4.0) for ongoing trials and record the versions used.

## Milestone 1 — Verify the baseline and hook loading

1. Check the status of PR #124 and inspect the current `origin/main`. Start implementation from an isolated worktree once the pilot rule is available on the selected base. If the pilot is still open, prototype rules in a disposable checkout and record that implementation depends on the pilot. Keep this plan review separate from the pilot's branch.
2. From the implementation worktree, run `git status --short --branch`, `git rev-parse HEAD`, `ratchet --version`, `codex --version`, `ratchet lint`, and `ratchet test`. Confirm the Python rule accepts the two existing Compose pytest forms and its five fixtures pass. Record the existing `W102` diagnostics and compare later lint runs against them.
3. Verify hook registration in a disposable local checkout with `ratchet sync --harness codex` and review the resulting hooks in Codex with `/hooks`. In the original linked-worktree trial, Codex CLI loaded the project hook file from the primary checkout. Confirm which checkout this Codex session loads and which checkout is passed to the hooks before interpreting any result. Verify that the existing Gomoku hooks still run and inspect only Ratchet events from the relevant checkout and session.

Acceptance evidence is the base revision, tool versions, successful baseline fixtures, and a verified way to observe local Codex hook events for the intended checkout.

## Milestone 2 — Use the worktree wrapper for local Compose operations

Create a command rule that identifies direct `docker compose up`, `down`, `exec`, and `run` calls in local Codex tool use. For ordinary `up`, `exec`, and `run` calls, direct Codex to `bash scripts/compose.sh` and retain ordinary operation and service arguments. For `down`, point to the [volume-preserving cleanup procedure](../../../.agents/skills/create-pr/SKILL.md#4-push-the-branch). Use the cleanup helper for a project bound to the worktree path. For a legacy or directory-default project, verify that it belongs to the current worktree before using `bash scripts/compose.sh down`. If ownership is unclear, stop and verify it before shutting down any services.

For commands that select a project, project directory, environment file, or Compose file, point to the documented worktree procedure without generating a replacement command from those arguments. Do the same for operations that require explicit approval, such as removing a database volume. Test a command pattern or YAML matcher against the installed version. Ratchet's `deny` shorthand has only one subcommand slot, so the matcher needs to distinguish Compose operations explicitly.

Use `ratchet propose --prompt` for the candidate workflow and `ratchet propose --stdin --level warn --dry-run` to verify the candidate. Apply the verified candidate with `ratchet propose --stdin --level warn --no-hooks` to produce `.ratchet/checks.yaml` and preserve the Python rule. Refresh hooks separately in the disposable test checkout. Run `ratchet try` on the test commands below as data. For an actual Codex hook test, run the harmless `docker compose up --help` and confirm Codex receives the warning with wrapper guidance and the command still displays its help text. Use the worktree wrapper for real stack operations.

| Expected outcome | Cases to verify |
| --- | --- |
| Warning with wrapper guidance | Direct `up`, `exec`, and `run`, including a supported option before the Compose operation and an operation with service arguments |
| Warning with ownership and cleanup guidance | Direct `down`. Verify that the warning points to the documented procedure and gives no unconditional shutdown command for a legacy project. |
| Warning with static guidance only | A direct operation with a foreign project selector, a Compose file override, or a request to remove volumes |
| No warning | The equivalent worktree-wrapper commands, `docker compose version`, `docker compose ps`, and independently scoped project tooling such as the Modern Web Guidance wrapper |

In the disposable checkout, temporarily promote only the wrapper rule to `enforce`. Repeat `docker compose up --help` and confirm Codex rejects it before execution. Verify that `docker compose version` and an equivalent wrapper help command still run. Return the disposable rule to `warn` after collecting the evidence. The daily pilot uses `warn`.

Acceptance requires correct positive and negative matches, an actionable warning while the harmless command completes at `warn`, and an observed rejection of the same command at `enforce` in the disposable checkout. The CI workflow's intentional direct Compose invocations remain outside this check's local tool-call scope.

## Milestone 3 — Keep project Python commands in the container

Create a narrow command rule for host `uv run pytest` and host `uv sync` in the repository. For pytest, point to `bash scripts/compose.sh exec app uv run pytest`. For dependency installation, point to the [worktree's container setup](../../development.md#development-setup). Keep the [host uv command used by the Codex hooks](../../../.codex/config.toml) and normal read-only tools available. Package changes and approval-sensitive commands stay with the existing workflow.

Use the same `ratchet propose` workflow with `--level warn` and confirm that `ratchet try` reports the intended warning for each host command. Confirm no warning for the documented Compose pytest commands with or without `-T`, for `uv --version`, and for the host hook invocation using `uv run --no-project`. Replay synthetic Codex `PreToolUse` events for the two host commands to verify the warning payload and correction without running those commands. Confirm the existing host hooks still run in a local Codex session.

Acceptance requires an actionable Codex warning payload for both host commands, no warnings on the allowed controls, continued operation of the existing Codex hooks, and passing Python freshness fixtures. Check that the new rule leaves the command suggested by the existing Python freshness rule free of warnings.

## Milestone 4 — Track web interaction test freshness

Add a separate `shadow` freshness rule scoped to [game.js](../../../src/app/static/game/game.js) and the [Node interaction test](../../../scripts/tests/game_web_interactions_test.js). Use the documented pinned Compose test command as the passing evidence.

```bash
bash scripts/compose.sh run --rm --no-deps -T --interactive=false web-test
```

From a disposable worktree, run the command after a harmless in-scope edit, after introducing a temporary failing assertion, and before another in-scope edit. Revert the temporary edits once the evidence is collected. Also exercise an unrelated edit and a diagnostic-only host Node run. The scope stays with the JavaScript interaction suite covered by this test.

| Scenario | Expected event at Codex Stop |
| --- | --- |
| Full Compose web test passes after the latest in-scope edit | No event |
| Full Compose web test fails after the edit | Shadow event |
| An in-scope file changes again after a passing run | Shadow event |
| Only an out-of-scope file changes | No event for the web rule |
| An in-scope edit is followed only by a host Node diagnosis | Shadow event for missing Compose test evidence |

Check both passing and failing cases with the payload actually emitted by the Codex version under test. If it supplies output text without an exit code, verify Ratchet recognizes the Node pass and fail summaries through the Compose wrapper. Label hook replay separately from a live Codex run. Keep the rule out of the pilot if it cannot distinguish these results reliably. The Python and web checks should evaluate independently.

After all acceptance cases behave as expected, review the `shadow` events from ordinary Codex sessions. Check whether the end-of-turn event would have prompted a useful rerun and note any events while work was still in progress. Promote the web rule to `warn` only when passing Compose runs stay quiet, failed or stale runs are recorded as expected, and the reminder is useful without frequently interrupting ongoing work. If the evidence is inconclusive, continue the `shadow` trial and record what needs further verification.

## Delivery and acceptance

Run validation commands from each implementation worktree. Each rule change should include passing and failing fixtures in `.ratchet/checks.yaml`, pass `ratchet test`, introduce no new `ratchet lint` findings, and demonstrate the intended local hook behavior. When a change adds or alters setup or diagnostics guidance, update the applicable [development guide](../../development.md) or [Codex prerequisites](../../codex/prerequisites.md) and run `bash scripts/check-docs.sh`. Before a future authorized push, use the project's [full pre-push validation](../../../.agents/skills/create-pr/SKILL.md#3-validate-before-pushing).

| Intended implementation PR | Deliverable and merge order |
| --- | --- |
| Local Compose wrapper | Milestones 1 and 2. Start after the pilot baseline is available. Confirm the matcher and that Codex receives the wrapper warning without interrupting the command. |
| Container-only Python commands | Milestone 3. Verify warnings for both host commands and no warnings for the allowed commands. Rebase on the latest accepted rules so the shared YAML and both Python rules can be validated together. |
| Web interaction test freshness | Milestone 4. Keep this independently reviewable and open it only after recording reliable Compose and Codex evidence. Rebase onto the latest accepted rules before final validation. |

Leave `no-env-edits` deferred. Its template missed Git staging. If revisited,
test staged filenames without opening protected files. Leave protected-branch
policy, architecture boundaries, and migration decisions with their current
controls.

The `no-down-v` rule matches volume removal through direct Docker Compose and
the worktree wrapper. A setup trial with all destructive commands spelled out
as prohibitions proposed rules for both forms, but those rules also blocked
`--volumes=false`. The version installed with `ratchet propose` distinguishes
enabled volume removal. The migration skill describes the approval required
for those commands.

## Recovery

- If `ratchet propose` rejects a candidate or the matcher flags a documented workflow, inspect the failing example in the isolated checkout. Revise the candidate there and rerun its fixtures before replacing generated output.
- If the expected hook event is absent, confirm the project hook file Codex loads, its trust state, and the checkout and session associated with the event before changing the matcher. To suspend a trial, run `ratchet off` in the disposable checkout. Confirm the existing Gomoku hooks still run. If a rule was already delivered, propose a targeted revert that preserves the earlier pilot.
- If a test run is interrupted, check the implementation worktree status and inspect its Compose services before retrying. If the temporary stack needs to be stopped, use the [volume-preserving cleanup procedure](../../../.agents/skills/create-pr/SKILL.md#4-push-the-branch). Before retrying a test that uses `exec`, confirm `app` appears in `bash scripts/compose.sh ps --status running --services`. If `app` is stopped or was removed during cleanup, start it with `bash scripts/compose.sh up --build -d app` and check that it is running before retrying. The one-off `web-test` starts its own container.

## Progress and decisions

- [x] 2026-12-10. Identified three local candidates from the project instructions, the existing Codex controls, and the PR #124 pilot. Drafted the execution plan for review.
- [x] 2026-12-10. Confirmed `warn` for the daily Compose wrapper pilot and a separate `enforce` test in a disposable checkout.
- [x] 2026-12-10. Confirmed `warn` for the two host Python commands, with coverage for the Compose and host hook commands that should remain free of warnings.
- [x] 2026-12-10. Reviewed the scope, acceptance cases, delivery order, and recovery steps.
- [x] 2026-12-14. Verified the pilot baseline and the Compose wrapper rule in the local test environment.
- [x] 2026-12-14. Validated the host Python command rules at `warn`.
- [x] 2026-12-14. Validated the web interaction test freshness rule at `shadow`.
- [ ] Observe web freshness events during ordinary Codex work and decide whether to promote the rule.

## Outcomes and retrospective

### Web interaction test freshness

Live Codex CLI 0.177.4 sessions in a disposable checkout used Ratchet 0.3.0
and the pinned Node 24.15.0 Compose image. The Codex `PostToolUse` payload
contained output text without a separate exit code. A passing run
(`ℹ pass 26`, `ℹ fail 0`) after an in-scope edit stayed quiet. A deliberate
failing assertion (`ℹ pass 26`, `ℹ fail 1`), an edit after a passing run, and
a passing host-only Node diagnosis each produced a web freshness event at
`Stop`. An unrelated documentation edit produced no web freshness event.
The temporary edits were reverted.

Keep the rule at `shadow` while observing ordinary Codex work. The controlled
sessions showed how the rule handles passing, failing, and stale test runs.
During the trial, check whether the events coincide with a useful rerun and
how often they occur while work is still in progress.

### Ratchet 0.4.0 verification

On 2026-12-21, Ratchet 0.4.0 passed all 133 rule fixtures. Lint reported
zero stale references. Live Codex CLI 0.179.0 sessions in an isolated
worktree passed all 27 Compose web tests after an in-scope edit without
a freshness event. A deliberate failing assertion and a new edit after
a passing run each produced a `shadow` event at `Stop`.

The trial temporarily set `require.capture_exit: true`. The
[0.4.0 hook implementation](https://github.com/itsthecsguy/ratchet/blob/v0.4.0/crates/ratchet-hook/src/codex.rs#L293-L316)
skips command wrapping for `shadow` rules, so the results validate the
existing output-based behavior. The trial configuration and test edits
were reverted.

### Earlier milestones

The Compose wrapper trial started from `aee7d1b315a3f172dd466a7df21b116ac26750c0`,
which includes PR #124. Ratchet 0.2.2 and Codex CLI 0.177.4 passed the five
Python baseline fixtures and 17 Compose command fixtures. Lint reported the
same two `W102` findings for credential staging and volume deletion.

In a disposable clone, Codex showed a `PreToolUse` warning and
`docker compose up --help` displayed its help. In the linked worktree,
`/hooks` showed the primary checkout's `.codex/hooks.json` and
`.codex/config.toml` as active. Ratchet read the linked worktree's rules
and recorded the `enforce` rejection in that worktree's event log.
`docker compose version` and `bash scripts/compose.sh up --help` both
succeeded. The existing Git diff diagnostics hook still ran. The test
worktree's rule was returned to `warn`.

Codex displays the first sentence of the Ratchet warning, so the wrapper
guidance is in that sentence. Ratchet's normalized command text strips
argument boundaries. A quoted override containing spaces can miss a warning,
and a quoted value ending in an operation name can trigger a warning on a
read-only command. Keep the rule advisory and record this limitation in the
Codex prerequisites.

After upgrading to Ratchet 0.3.0, all 22 fixtures passed again. The baseline
and the implementation both reported one `W102` for volume deletion.
The live warning, rejection, and control commands behaved the same way on
0.3.0. The quoted override limitation also reproduced.

PR #127 review identified a gap for Docker's global `--context` flag before
`compose`. The follow-up covers both flag forms and adds a read-only control
with both `--context` and `--profile`.

On base `4e24a27`, Ratchet 0.3.0 passed 11 new host Python fixtures and all
25 existing fixtures. Lint still reported the single volume-deletion
`W102`. A dry run and replayed Codex `PreToolUse` events produced the
intended guidance for `uv run pytest` and `uv sync` without executing
either command. Both Compose pytest forms, the host hook invocation, and
`uv --version` stayed quiet. In a live Codex CLI 0.177.4 session in a
disposable clone, the project hooks were active, the existing Git diff
diagnostics ran, and the `uv --version` control completed without a
Ratchet warning.
