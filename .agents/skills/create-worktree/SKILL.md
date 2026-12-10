---
name: create-worktree
description: Create an isolated task worktree and Compose stack, or troubleshoot an existing worktree's local Compose environment.
---

# Create an Isolated Feature Worktree

If a task depends on changes that exist only as uncommitted work, ask whether to continue in the existing worktree or transfer the required changes to a new worktree before creating it. Preserve unrelated changes.

Keep the current worktree and branch unchanged. Use this workflow by default for each new task that changes repository files, including sequential tasks; do not create a worktree for read-only requests. Use the current worktree/branch or another existing branch/worktree only when the user explicitly selects it as the modification target; merely mentioning one for context does not select it. Inspect an explicitly selected target before using it and ask only if it is ambiguous or using it could overwrite or mix unrelated changes.

Before creating a new branch, check whether the task depends on unmerged changes from another branch. If it does, ask the user which branch to use as the base; do not assume that mentioning a branch makes it the work target. Otherwise, create new branches from synchronized `origin/main`, never from the currently checked-out task branch. Derive a short slug and create the checkout under `gomoku-worktrees/<task-slug>`, in the directory alongside the main checkout. Identify that checkout's actual location, including when Git uses a separate directory, and set an absolute destination rather than deriving it from the current worktree or Git metadata path. Use `feature/gomoku-<task-slug>` for product features, `infra/<task-slug>` for worktree, Docker, CI, or other development infrastructure, `fix/<task-slug>` for bug fixes, `docs/<task-slug>` for documentation, and `refactor/<task-slug>` for refactoring without functional changes. If the branch or path already exists and the user has not explicitly selected it as the modification target, inspect it and ask before reusing or changing it.

Use `plan/<task-slug>` when the deliverable is a standalone execution plan, including revisions to an existing plan. Use the prefix for the implementation when the same task also carries out the plan.

```bash
# Product feature example; use origin/main as the base.
# Replace the placeholder with the absolute directory alongside the main checkout.
worktree_root="/absolute/path/to/gomoku-worktrees"
test "$worktree_root" != "/absolute/path/to/gomoku-worktrees" &&
git fetch origin main &&
mkdir -p "$worktree_root" &&
git worktree add "$worktree_root/online-match" -b feature/gomoku-online-match origin/main &&
cd "$worktree_root/online-match" &&
bash scripts/init-worktree-env.sh &&
bash scripts/compose.sh up --build -d
```

For infrastructure work, use the `infra/<task-slug>` branch namespace instead.

Leave existing worktrees in place unless explicitly asked to move them. Moving a worktree changes its canonical path; preserve its existing environment and volume identity and follow the multi-session workflow before any migration.

The initializer creates a private root `.env` with a `COMPOSE_PROJECT_NAME` derived from the readable branch name and a stable hash of the canonical worktree path. This prevents sanitized branch-name collisions and keeps the initialized project name stable if the branch is renamed. It generates a PostgreSQL password when one is missing and copies `src/.env.example` to `src/.env` if needed. Compose reads `COMPOSE_PROJECT_NAME` from the root `.env`; do not put it only in `src/.env`, because service `env_file` values do not select the Compose project. Never symlink either env file from another worktree.

Use `bash scripts/compose.sh` for startup, validation, and cleanup. It passes the root `.env` project name explicitly, so exported shell variables cannot redirect the command. Each Compose project has its own containers, default network, and `postgres_data` volume. The database has no host-published port, and the worktree is mounted into only its own app container. If a future service needs a host-published port, assign a distinct per-worktree host port in the root `.env` before starting it.

Tell the user the branch name, absolute worktree path, and Compose project name so another session can open that directory. A worktree setup request ends at handoff. When delivering completed repository changes, follow the [repository delivery workflow](../../../AGENTS.md#git-and-pull-request-workflow). Merge or remove worktrees only when explicitly authorized.

The resolver uses Docker Compose's dotenv parser with a minimal probe configuration. The initializer serializes concurrent runs, creates and updates environment files atomically, cleans temporary files on exit, and Git ignores `.env.*` temporary files. Existing legacy and directory-default project names remain available so their volumes stay attached. If a default project's database volume exists, preserve its project name and original password or migrate the database explicitly before switching.

For the environment variable split and cleanup behavior, see [worktree isolation reference](references/multi-session-worktrees.md).

Use the [Compose cleanup procedure](../../../docs/development.md#stop-and-clean-up-the-compose-stack) to stop a worktree's stack. For startup, isolation, port, health-check, or skipped-validation problems in an existing worktree, see [Compose troubleshooting](references/compose-troubleshooting.md). Investigate the affected worktree; do not create another worktree solely for read-only diagnosis.
