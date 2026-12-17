# Development guide

## Development setup

Install Docker and Docker Compose on the host. Initialize and start the environment from the checkout. Read-only repository tasks can run without Docker.

```bash
bash scripts/init-worktree-env.sh
bash scripts/compose.sh up --build -d
```

Each worktree needs its own initialization, Compose project, and database volume. The initializer creates local environment files and a project name for the worktree. Do not share or symlink those files between worktrees. Use `bash scripts/compose.sh` to run Compose commands for the current worktree. The database is accessible to the app on the private Compose network, without a host-published port.

## Run tests

With the worktree's app container running, run the Python test suite from the repository root.

```bash
bash scripts/compose.sh exec app uv run pytest
```

After initializing the worktree, run the web interaction suite in the same
pinned Node.js 24 image used by GitHub CI.

```bash
bash scripts/compose.sh run --rm --no-deps -T --interactive=false web-test
```

Compose removes the test container after each run. The container mounts the
worktree's test and game asset directories read-only and runs without a
network connection. The first run may need access to Docker Hub to download
the pinned image.

## Pre-push validation

Before every task-branch push, run these commands from the isolated worktree
against the intended commit.

```bash
bash scripts/compose.sh up --build -d
bash .codex/hooks/stop-validation.sh
```

Require all four checks to pass. The script runs Ruff format, Ruff lint, and
pytest in the worktree's app container and the [web interaction suite](#run-tests)
in the one-off Node container. If a check fails, fix the first diagnostic,
rerun that check, then rerun full validation.

If the script prints `Skipping final validation`, resolve the stack startup
issue before pushing. Confirm that `app` appears in the output of
`bash scripts/compose.sh ps --status running --services`, rerun the script, and
verify that all four checks completed. See the [Compose troubleshooting guide](../.agents/skills/create-worktree/references/compose-troubleshooting.md)
if the worktree configuration needs recovery.

## Stop and clean up the Compose stack

Run cleanup from the root of the worktree you intend to stop. For a routine
manual shutdown, run `bash scripts/compose.sh down` for a path-bound project or
for a legacy project whose ownership you have verified as described below.

After a successful push or a partial startup, use
`bash scripts/stop-local-stack.sh` for a path-bound project. It verifies that
the configured project name matches the worktree path before running Compose
down. Approve Docker access if prompted. For routine Codex cleanup with the
optional host helper configured, use its exact installed command. See the
[host helper setup](codex/prerequisites.md#optional-allow-routine-compose-cleanup-without-a-prompt).

If a network remains after all project containers are removed, the installed
host helper lacks a container to verify ownership. Use
`bash scripts/stop-local-stack.sh` to check the path-bound project name and
clean up its network.

For a legacy or directory-default project, verify ownership before using
`bash scripts/compose.sh down` from the owning worktree. Match the configured
project name to the resources' `com.docker.compose.project` labels and any
containers' `com.docker.compose.project.working_dir` labels to the canonical
worktree path. For a leftover legacy network without containers, confirm the
project's ownership from the worktree configuration and project history. Leave
the resources in place if ownership remains uncertain.

These cleanup commands remove containers and the project network and retain the
database volume. Obtain explicit authorization before deleting a database
volume, including with `down -v`, `down --volumes`, or direct volume removal.
For Codex sessions with the [optional Ratchet hooks](codex/prerequisites.md#optional-install-ratchet-for-local-trials),
the `no-down-v` rule blocks matching volume-removal commands through direct
Docker Compose and the worktree wrapper, including repeated short flags such
as `-vv`, the deprecated `--volume` and `--workdir` aliases, and option values
such as `-f "my compose.yaml"`. A separate flag later in the
command that sets volume removal to false does not cancel a Ratchet match for
an earlier enabled flag. The quoted-argument limitation in the prerequisites
also applies. The user can approve a specific blocked command with
`ratchet approve` after confirming the target and intended deletion.

## Maintain Ratchet rules

You can edit `.ratchet/checks.yaml` directly or use Ratchet to write it. To
install a custom rule through Ratchet, write the candidate in a separate file.
Preview it with
`ratchet propose --file <candidate> --level <level> --dry-run`, then use
`ratchet propose --file <candidate> --level <level> --no-hooks` to install
the accepted rule at the same level. Review automatic proposals before
accepting them with `ratchet setup`. Use `ratchet promote` or `ratchet demote`
for level changes. See the
[Ratchet command reference](https://github.com/itsthecsguy/ratchet#commands).

Before committing a hand-written or modified rule, review the diff and verify
its behavior:

1. Run `ratchet lint` and resolve new findings relevant to the change.
2. Include positive and negative examples in the rule. Run `ratchet test`
   and confirm it lists the changed rule and passes its examples.
3. For command rules, use `ratchet try` with complete commands as people run
   them. Check expected triggers and allowed controls, including options that
   affect the result. For other rule types, validate with representative
   inputs such as file changes or test-result traces. For changes that rely
   on hook behavior, replay representative hook events in a disposable checkout.

Apply the same behavior checks to generated rules when accepting them.

## Browser UI guidance

Use the [Modern Web Guidance skill](../.agents/skills/modern-web-guidance/SKILL.md) when writing or reviewing browser UI. Its [CLI wrapper](../scripts/modern-web-guidance.sh) runs the pinned package and disables telemetry in a [one-off Node container](../compose.guidance.yaml). It needs Docker Compose on the host. It can run before worktree environment initialization.

The first invocation may pull the image from Docker Hub and download the CLI from npm. The worktree's guidance project keeps a dedicated npm cache volume for later runs. When the CLI writes a long guide to a temporary file, read it at the reported path under `.modern-web-guidance/`. These ignored files can be removed after use. The guidance container mounts only its output directory and its npm cache.

## Django management commands

After [starting the isolated worktree environment](#development-setup), use these commands to check Django configuration and apply migrations.

```bash
bash scripts/compose.sh exec app uv run python manage.py check
bash scripts/compose.sh exec app uv run python manage.py migrate
```

The app container receives `DJANGO_SECRET_KEY` and `DEBUG` from its local environment and `DATABASE_URL` from Compose. `DEBUG` defaults to `False` and accepts `True` or `False`; the secret key and PostgreSQL URL are required. The base Compose configuration does not publish an app port. Configure an appropriate secret, allowed hosts, and deployment settings for any non-local deployment.

## Play locally

Initialize the isolated worktree environment following [Development setup](#development-setup). Set a distinct `APP_PORT` in the worktree's root `.env` and `DEBUG=True` in `src/.env`.

An exported `APP_PORT` takes precedence over the value in the worktree's root `.env`. To use the port from `.env`, run `unset APP_PORT` before starting the web stack.

Start the web stack and apply migrations.

```bash
bash scripts/compose.sh -f compose.web.yaml up -d
bash scripts/compose.sh exec app uv run python manage.py migrate
```

Open `http://localhost:<APP_PORT>/`. The web override publishes the development server on the host's loopback address (`127.0.0.1`). The same browser restores its last game, and the game ID can be used to load a game manually. The interface supports two players taking turns on one device. See the [local two-player specification](product-specs/local-two-player-game.md) for gameplay and current limitations.

See [how to stop the stack and keep saved games](#stop-and-clean-up-the-compose-stack).

### Start the local server with one command

From the checkout, run the startup script.

```bash
bash scripts/start-local-server.sh
```

The script creates a local root `.env` with this checkout's Compose project name and a database password when one does not exist, then starts the web stack and applies migrations. It defaults to port `8000`. To use another port, follow the [port settings above](#play-locally). You can also specify a port when starting the server, for example with `APP_PORT=8766 bash scripts/start-local-server.sh`. The script refuses to create a new project when it detects the legacy `gomoku` database volume without its environment file, preserving that volume. See [how to stop the stack and keep saved games](#stop-and-clean-up-the-compose-stack).

## Review contributor templates

When a change affects a contributor workflow, a validation requirement, or required handoff information, review the templates people and agents use for that workflow. Start with the [GitHub pull request template](../.github/pull_request_template.md) and the [create-pr fallback](../.agents/skills/create-pr/SKILL.md#5-create-the-pr). Check any relevant issue or plan templates and any fallback copies in skills or documentation.

Update affected templates and their fallback copies in the same PR when the instructions or checklist items need to change. In the PR's Validation section, name the templates reviewed and record what changed or why the existing wording still applies. Limit edits to templates used by the affected workflow.

## Modern Web Guidance release checks

The [version check workflow](../.github/workflows/modern-web-guidance-version.yml) runs on the default branch on Mondays at 09:00 Taipei time. It can also be run manually from the default branch in GitHub Actions. It reads the project's CLI pin and compares it with npm's stable release. If the skill has yet to land on the default branch, the check skips. A registry or GitHub error fails the run so it can be investigated and retried.

A newer version creates a version-specific upgrade issue unless it finds a matching tracking issue or an open PR on `infra/modern-web-guidance-<version>`. Use that branch name when starting an upgrade manually. The issue lists the upstream release and the validation steps for the upgrade PR.

## Python container image updates

The [app Dockerfile](../docker/Dockerfile) and the [local documentation checker](../scripts/check-docs.sh) each pin the `python:3.14-slim` image by digest. Keep the pins explicit so each entry point can run independently and its image version is visible in the file that uses it.

Update both pins in the same PR for routine image refreshes, including security updates. If an update applies to only one container, explain the reason in the PR. Rebuild the app and run the [worktree validation steps](../.agents/skills/create-pr/SKILL.md#3-validate-before-pushing). Run `bash scripts/check-docs.sh` from the repository root to check Markdown and run the checker regression tests with the tooling image.

## Python coverage in pull requests

Open the GitHub Actions workflow run from the pull request's **Checks** tab and look for **Python line coverage** on the **Summary** page. For file and line details, download `python-coverage` from **Artifacts**. The archive contains `coverage.xml` for the commit tested by that run and is available for 14 days. It includes lines in `src/app` recorded during pytest and its Python subprocesses, including Django integration tests.

CI requires at least 90% overall Python line coverage, calculated from the exact line counts. When pytest passes and coverage falls below 90%, the quality check fails while the summary and XML remain available for diagnosis.
