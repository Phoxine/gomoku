# Codex Host Prerequisites

Install `uv` on the host before using Codex with this repository. The
PreToolUse hook runs the command policy through `uv`; the hook reports a clear
error and exits if `uv` is unavailable.

## Turn-end Git diff check

The Git diff hook uses Git and the host Python available through `uv`.
It records diagnostics when a turn starts and checks for new findings at the
end of the turn. It checks staged and working-tree diffs against `HEAD` in the
session's checkout. Git includes new files once they are staged. The hook
excludes `.env`, `.env.*`, `*.pem`, `*.key`, and `*credentials*` paths,
as well as files under `.aws/` directories. Moving an existing issue to a
different line can produce a new finding.
When new issues appear, the hook asks Codex to fix them in the same turn,
up to five times. If issues remain after the fifth attempt, the hook shows a
warning and the turn can finish. Findings contain locations and labels.
The session's baseline is stored in a private temporary directory and
replaced when the next turn starts. It stays available if another Stop hook
asks Codex to continue after a clean check.

See the development guide for [Docker and Compose setup](../development.md#development-setup),
[Python and Node test runs](../development.md#run-tests), and
[pre-push validation](../development.md#pre-push-validation).

## Optional: install Ratchet for local trials

Follow [Ratchet's installation guide](https://github.com/itsthecsguy/ratchet#install--update)
for your platform. The local trial is verified with
[Ratchet 0.4.0](https://github.com/itsthecsguy/ratchet/releases/tag/v0.4.0). Run
`ratchet --version` in the environment where you launch Codex to confirm the
installed version. For a Homebrew installation, use
`brew upgrade itsthecsguy/tap/ratchet` to upgrade. Follow the
[Ratchet rule workflow](../development.md#maintain-ratchet-rules) when changing
the project rules.

To opt in, run the preview from the primary checkout. Review each proposed rule
and its enforcement level before installing it.

```bash
ratchet setup --harness codex --dry-run
```

If you want to install the proposed rules, run
`ratchet setup --harness codex` and choose a level at the prompt. Pressing
Enter selects `enforce`, which can block matching commands. Setup writes the
accepted rules to `.ratchet/checks.yaml`, checks their test cases, and
synchronizes the Codex hooks. If you only want to enable the rules already in
`.ratchet/checks.yaml`, run `ratchet sync --harness codex` to register the hooks.

Open the Codex CLI in the primary checkout and use `/hooks` to review and
approve the generated hooks on first use. Codex CLI 0.175.0 also loads the
primary checkout's project hooks in linked worktrees, so this approval applies
there too. Keep the generated `.codex/hooks.json` local to the primary checkout
and the rules you want to use in each checkout's `.ratchet/checks.yaml`.
See the [Codex hooks guide](https://learn.chatgpt.com/docs/hooks#where-codex-looks-for-hooks).

Run the same setup preview to check for additional installable rules. A result
of `0 new rules` means setup found no automatic proposals. Use
`ratchet lint --all` to inspect guidance Ratchet identifies as unchecked.
Some guidance requires judgment, such as verifying that a user authorized a
PR reply. To add a custom rule for a specific command, follow the
[Ratchet rule format](https://github.com/itsthecsguy/ratchet/blob/v0.4.0/docs/SKILL-FORMAT.md)
and use `ratchet test` to run its test cases. Use `ratchet try "<command>"`
to simulate how the rule would respond to a command.

An existing approved hook picks up rule changes for events it already handles.
For example, a new Bash command rule can use the existing Bash hook. When a
custom rule needs a new hook, add the rule to the primary checkout's
`.ratchet/checks.yaml` in the custom-rule step above before running
`ratchet sync --harness codex` from the primary checkout. Sync generates hooks
from that checkout's plan. A write rule defined only in a linked worktree needs
an `apply_patch` matcher generated from a write rule in the primary plan before
Ratchet can check `apply_patch` edits in that worktree. Start a new Codex CLI
session and use `/hooks` to review and approve any new or changed hook.

The web interaction freshness check records a `shadow` event at Codex Stop
if `game.js` or its Node interaction test changed since the last passing
[Compose web test](../development.md#run-tests). Inspect these local events
with `ratchet log --rule web-interaction-tests-fresh`. The Python and web
freshness rules use `shadow` and infer success from test output. Ratchet 0.4.0
adds `require.capture_exit` for Unix Codex sessions. It wraps eligible test
commands to record their exit status and skips that wrapping for
`shadow` rules. See the
[0.4.0 changelog](https://github.com/itsthecsguy/ratchet/blob/v0.4.0/CHANGELOG.md).

The local Compose check warns on direct `docker compose up`, `down`, `exec`,
and `run` calls from Codex, including when `--context` precedes `compose`.
Confirm the intended Docker context before using the wrapper. For worktree
project setup, follow
[Development setup](../development.md#development-setup). For the
`compose.web.yaml` override, see [Play locally](../development.md#play-locally).
For shutdown, follow the
[volume-preserving cleanup procedure](../development.md#stop-and-clean-up-the-compose-stack).
Ratchet splits compound commands and normalizes executable names before
matching command rules. It also removes quotes and joins each command's
arguments. The `no-down-v` check stops interpreting option values at common
subcommand words such as `exec` and `run`. If a quoted value contains one of
those words, Ratchet can still miss or unexpectedly block a command. The
Compose wrapper warning has similar limits. Explicit approval is still
required for volume removal.

The host Python checks warn when Codex directly runs `uv run pytest` or
`uv sync`. Run pytest from the worktree root with
`bash scripts/compose.sh exec -T app uv run pytest`. Keep pytest options such
as `--collect-only` and adjust relative paths for the app container's working
directory, `/workspace/src`. For example, use `tests/game_service_test.py`
inside the container to select `src/tests/game_service_test.py` from the
worktree root. For dependency setup, follow
[Development setup](../development.md#development-setup) to build the worktree
containers. The Codex hooks' host `uv run --no-project` command is outside
these checks.

## Optional: allow writes to task worktrees

When using the `workspace-write` sandbox, you can add the shared task worktree
directory to your personal `~/.codex/config.toml`. Replace the example with the
absolute path to `gomoku-worktrees` on your machine:

```toml
[sandbox_workspace_write]
writable_roots = ["/absolute/path/to/gomoku-worktrees"]
```

If the table or `writable_roots` already exists, update it rather than adding a
duplicate, and preserve any existing paths. This grants write access to all
contents of that directory. Start a new Codex session and verify its effective
permissions; managed policies may restrict them. Git worktree creation also
updates shared Git metadata and may still require approval.

## Optional: allow routine Compose cleanup without a prompt

The host cleanup helper is for a local Docker Unix socket and worktrees that use
Gomoku's path-bound Compose project names. It stops and removes that worktree's
Compose containers and networks, while retaining its database volume.

Review `scripts/stop-local-stack-host.py` in a trusted checkout, then install a
copy outside Codex's writable roots. Run this once on each machine:

```bash
/usr/bin/python3 --version
install -d -m 700 "$HOME/.local/libexec/gomoku"
install -m 500 scripts/stop-local-stack-host.py "$HOME/.local/libexec/gomoku/stop-local-stack.py"
```

Set the following values in `$HOME/.local/libexec/gomoku/cleanup.json`. Use
absolute paths and the socket for the same local engine used by Compose.
`command -v docker` gives the executable path, and `docker context inspect`
shows the current context's endpoint.

```json
{
  "repository_root": "/absolute/path/to/gomoku",
  "worktrees_root": "/absolute/path/to/gomoku-worktrees",
  "docker_binary": "/usr/local/bin/docker",
  "docker_host": "unix:///absolute/path/to/docker.sock"
}
```

Add this rule to `~/.codex/rules/default.rules`, substituting your actual home
directory. Keep the installed helper and its configuration outside the paths
Codex can write.

```python
prefix_rule(
    pattern = ["/usr/bin/python3", "-I", "-S", "/absolute/home/.local/libexec/gomoku/stop-local-stack.py"],
    decision = "allow",
)
```

Open a new Codex session and run the exact command below from the root of the
worktree you intend to stop, substituting the same absolute path as in the rule.
The helper accepts no arguments and checks that the checkout is registered as a
Gomoku worktree before contacting Docker.

```bash
/usr/bin/python3 -I -S /absolute/home/.local/libexec/gomoku/stop-local-stack.py
```

See the [Compose cleanup procedure](../development.md#stop-and-clean-up-the-compose-stack)
for partial startup, leftover networks, and legacy projects.
