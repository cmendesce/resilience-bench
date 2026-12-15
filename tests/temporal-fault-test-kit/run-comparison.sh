#!/usr/bin/env bash
# Runs kit configs one at a time, with a clean stack for each. With no arguments, runs the pilot configs (20-26);
# for the paper's Retry and Circuit Breaker configs (30-31, 40-41) use run-paper.sh, which runs this script in the background.
#
# Usage, from anywhere:
#   tests/temporal-fault-test-kit/run-comparison.sh              # every 2x config not yet run successfully
#   tests/temporal-fault-test-kit/run-comparison.sh 26-windowed-long-75 20-bernoulli   # only these
#   FORCE=1 tests/temporal-fault-test-kit/run-comparison.sh      # rerun even the ones that already passed
#
# Each run leaves results/<config>/ with the scheduler's output, scheduler.log and exit_code.
# Then: python3 tests/temporal-fault-test-kit/check_results.py && python3 tests/temporal-fault-test-kit/compare.py
set -uo pipefail

KIT="$(cd "$(dirname "$0")" && pwd)"

# On macOS, keep the machine (and Docker's VM) awake: a sleep pauses every container and leaves gaps in the results
if [ "$(uname)" = "Darwin" ] && [ -z "${CAFFEINATED:-}" ] && command -v caffeinate >/dev/null; then
  CAFFEINATED=1 exec caffeinate -dimsu "$0" "$@"
fi
ROOT="$(cd "$KIT/../.." && pwd)"
cd "$ROOT"

if docker compose version >/dev/null 2>&1; then DC=(docker compose); else DC=(docker-compose); fi
DC+=(-f docker-compose.yaml -f tests/temporal-fault-test-kit/docker-compose.yaml)

if [ $# -gt 0 ]; then
  names=("$@")
else
  # Slowest first: 75% failures need the most requests, so problems show up early
  names=(26-windowed-long-75 23-windowed-short-75 20-bernoulli 25-windowed-long-50 22-windowed-short-50
         24-windowed-long-25 21-windowed-short-25)
fi

built=""
for name in "${names[@]}"; do
  out="$KIT/results/$name"
  if [ -z "${FORCE:-}" ] && [ "$(cat "$out/exit_code" 2>/dev/null)" = "0" ]; then
    echo "== $name: already done, skipping (FORCE=1 to rerun)"
    continue
  fi
  echo "== $name: starting at $(date '+%H:%M:%S')"
  rm -rf "$out"
  "${DC[@]}" down --remove-orphans >/dev/null 2>&1
  TEST_CONFIG="configs/$name.json" "${DC[@]}" up ${built:---build} --abort-on-container-exit \
    --exit-code-from scheduler scheduler
  code=$?
  built="--no-build"
  mkdir -p "$out"
  echo "$code" > "$out/exit_code"
  "${DC[@]}" logs --no-color --no-log-prefix scheduler > "$out/scheduler.log" 2>&1
  "${DC[@]}" down --remove-orphans >/dev/null 2>&1
  echo "== $name: exit $code at $(date '+%H:%M:%S')"
done
