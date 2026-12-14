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
for your platform. Run `ratchet --version` in the environment where you launch
Codex to confirm the binary is on your path.

To opt in, make sure the primary checkout contains `.ratchet/checks.yaml`,
then run this command from its root to register or refresh Ratchet's Codex hooks.

```bash
ratchet sync --harness codex
```

Open the Codex CLI in the primary checkout and use `/hooks` to review and
approve the generated hooks on first use. Codex CLI 0.175.0 also loads the
primary checkout's project hooks in linked worktrees, so this approval applies
there too. Keep `.ratchet/checks.yaml` in each linked worktree where you want
Ratchet to check test freshness. Keep the generated `.codex/hooks.json` local
to the primary checkout. See the [Codex hooks guide](https://learn.chatgpt.com/docs/hooks#where-codex-looks-for-hooks).

The web interaction freshness check records a `shadow` event at Codex Stop
if `game.js` or its Node interaction test changed since the last passing
[Compose web test](../development.md#run-tests). Inspect these local events
with `ratchet log --rule web-interaction-tests-fresh`.

The local Compose check warns on direct `docker compose up`, `down`, `exec`,
and `run` calls from Codex, including when `--context` precedes `compose`.
Refresh and review the hooks after receiving the rule so Codex loads its
`PreToolUse` handler. Confirm the intended Docker context before using the
wrapper. For worktree project setup, follow
[Development setup](../development.md#development-setup). For the
`compose.web.yaml` override, see [Play locally](../development.md#play-locally).
For shutdown, follow the
[volume-preserving cleanup procedure](../development.md#stop-and-clean-up-the-compose-stack).
Quoted override values with spaces can cause a missed or unexpected warning
when Ratchet's matcher loses the original argument boundaries.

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
