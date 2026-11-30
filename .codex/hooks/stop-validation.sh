#!/usr/bin/env bash
set -euo pipefail

repo_root="$(git rev-parse --show-toplevel)"
cd "$repo_root"

compose_file=""
for candidate in compose.yaml compose.yml docker-compose.yaml docker-compose.yml; do
  if [[ -f "$candidate" ]]; then
    compose_file="$candidate"
    break
  fi
done

if [[ -z "$compose_file" ]]; then
  echo "Skipping final validation: no Docker Compose file was found at the repository root." >&2
  printf '{}\n'
  exit 0
fi

env_file="$repo_root/.env"
if [[ ! -f "$env_file" ]]; then
  echo "Skipping final validation: this worktree has no root .env file." >&2
  printf '{}\n'
  exit 0
fi

if ! project_name="$(bash "$repo_root/scripts/resolve-compose-project-name.sh" "$env_file")"; then
  echo "Final validation failed: unable to resolve this worktree's Compose project." >&2
  exit 2
fi
if [[ -z "$project_name" ]]; then
  echo "Skipping final validation: root .env has no nonempty COMPOSE_PROJECT_NAME." >&2
  printf '{}\n'
  exit 0
fi

compose=(bash "$repo_root/scripts/compose.sh")

if ! running_services="$("${compose[@]}" ps --status running --services)"; then
  echo "Final validation failed: unable to query Docker Compose services for this worktree." >&2
  exit 2
fi

if ! grep -qx app <<< "$running_services"; then
  echo "Skipping final validation: Docker Compose app service is not running for this worktree." >&2
  printf '{}\n'
  exit 0
fi

if ! command -v node >/dev/null; then
  echo "Final validation failed: Node.js is missing from PATH. Install Node.js 24 or later and verify with node --version. See docs/codex/prerequisites.md." >&2
  exit 2
fi

if ! node_version="$(node --version)"; then
  echo "Final validation failed: node --version could not run. Select Node.js 24 or later. See docs/codex/prerequisites.md." >&2
  exit 2
fi
if [[ ! "$node_version" =~ ^v([1-9][0-9]*)\.[0-9]+\.[0-9]+$ ]] || (( BASH_REMATCH[1] < 24 )); then
  printf 'Final validation failed: unsupported Node.js version %q. Use a stable release at version 24 or later. See docs/codex/prerequisites.md.\n' "$node_version" >&2
  exit 2
fi

# 1. Validate code formatting
echo "🧼 Checking code formatting with ruff..." >&2
"${compose[@]}" exec -T app uv run ruff format --check app/ tests/ >&2 || exit 2

# 2. Perform static analysis and linting
echo "🔍 Linting code with ruff..." >&2
"${compose[@]}" exec -T app uv run ruff check app/ tests/ >&2 || exit 2

# 3. Execute unit tests
echo "🧪 Running unit tests with pytest..." >&2
"${compose[@]}" exec -T app uv run pytest >&2 || exit 2

# 4. Verify game web interactions on the host
echo "🧪 Running Node.js game web interaction tests..." >&2
if ! node --test scripts/tests/game_web_interactions_test.js >&2; then
  echo "Final validation failed: Node.js game web interaction tests failed." >&2
  exit 2
fi

printf '{}\n'
