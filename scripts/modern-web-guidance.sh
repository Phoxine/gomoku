#!/usr/bin/env bash
set -euo pipefail

offline=()
if [[ "${1:-}" == --offline ]]; then
  offline+=(--offline)
  shift
fi
if [[ "$#" != 3 || ! "$1" =~ ^modern-web-guidance@[0-9]+\.[0-9]+\.[0-9]+$ ||
      ( "$2" != search && "$2" != retrieve ) || -z "$3" || "$3" == -* ]]; then
  echo "Usage: bash scripts/modern-web-guidance.sh [--offline] modern-web-guidance@X.Y.Z {search|retrieve} VALUE" >&2
  exit 2
fi

root="$(git rev-parse --show-toplevel)"
cd "$root"
root="$(pwd -P)"
path_hash="$(printf '%s' "$root" | git hash-object --stdin)"
project="gomoku_guidance_${path_hash:0:16}"

# The CLI reports an absolute TMPDIR path for long guides. Mount the same
# location on both sides so that path remains readable after the container exits.
umask 077
output_root="$root/.modern-web-guidance"
mkdir -p "$output_root"
output_dir="$(mktemp -d "$output_root/run.XXXXXXXX")"

exec docker compose --env-file /dev/null -f compose.guidance.yaml --project-name "$project" \
  run --rm --no-deps -T --interactive=false \
  --volume "$output_dir:$output_dir" --env "TMPDIR=$output_dir" web-guidance "${offline[@]+"${offline[@]}"}" "$@"
