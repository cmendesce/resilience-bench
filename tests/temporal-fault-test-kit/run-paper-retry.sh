#!/usr/bin/env bash
# Runs the paper's Retry grid under time-window faults (configs 31 and 30) in the background, so it keeps going
# after an SSH session ends.
#
# Usage, from anywhere:
#   tests/temporal-fault-test-kit/run-paper-retry.sh start    # start in the background and return
#   tests/temporal-fault-test-kit/run-paper-retry.sh status   # running or finished, current config and scenario
#   tests/temporal-fault-test-kit/run-paper-retry.sh logs     # follow the log (Ctrl-C stops following, not the run)
#   tests/temporal-fault-test-kit/run-paper-retry.sh stop     # stop the run and remove the containers
#   tests/temporal-fault-test-kit/run-paper-retry.sh run      # run in the foreground instead
#
# Results go to tests/temporal-fault-test-kit/results/<config>/ (results.csv, access logs, scheduler.log, exit_code).
# When the run ends they are also packed into results/paper-retry-results.tar.gz, ready to copy, e.g.:
#   scp server:resilience-bench/tests/temporal-fault-test-kit/results/paper-retry-results.tar.gz .
# A config that already finished with exit code 0 is skipped on the next start; FORCE=1 reruns it.
#
# run-paper-cb.sh uses this script for the Circuit Breaker configs (41 and 40), through RUN_NAME and RUN_CONFIGS.
# Only one run can use Docker at a time, so start refuses while any other run of this kit is going.
set -uo pipefail

KIT="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$KIT/../.." && pwd)"
RUN_NAME="${RUN_NAME:-paper-retry}"
read -r -a CONFIGS <<< "${RUN_CONFIGS:-31-paper-retry-windowed-75 30-paper-retry-windowed-25}"
export RUN_NAME RUN_CONFIGS="${CONFIGS[*]}"   # so the background copy runs the same set
SCRIPT="${RUN_SCRIPT:-$0}"                    # the script the user called, for messages
LOG="$KIT/results/$RUN_NAME.log"
PIDFILE="$KIT/results/$RUN_NAME.pid"
ARCHIVE="$KIT/results/$RUN_NAME-results.tar.gz"

running_pid() {
  local pid
  pid="$(cat "$PIDFILE" 2>/dev/null)" || return 1
  [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null && echo "$pid"
}

compose() {
  if docker compose version >/dev/null 2>&1; then
    (cd "$ROOT" && docker compose -f docker-compose.yaml -f tests/temporal-fault-test-kit/docker-compose.yaml "$@")
  else
    (cd "$ROOT" && docker-compose -f docker-compose.yaml -f tests/temporal-fault-test-kit/docker-compose.yaml "$@")
  fi
}

case "${1:-}" in
  start)
    if pid="$(running_pid)"; then
      echo "already running (pid $pid); see: $SCRIPT status"
      exit 1
    fi
    for other in "$KIT"/results/*.pid; do
      opid="$(cat "$other" 2>/dev/null)"
      if [ "$other" != "$PIDFILE" ] && [ -n "$opid" ] && kill -0 "$opid" 2>/dev/null; then
        echo "another run is using Docker: $(basename "$other" .pid) (pid $opid); wait for it or stop it first"
        exit 1
      fi
    done
    mkdir -p "$KIT/results"
    # setsid gives the run its own session, so closing the SSH session doesn't stop it, and stop can end the
    # whole process group. macOS has no setsid; nohup alone is enough there.
    if command -v setsid >/dev/null; then
      nohup setsid "$0" run >> "$LOG" 2>&1 < /dev/null &
    else
      nohup "$0" run >> "$LOG" 2>&1 < /dev/null &
    fi
    echo $! > "$PIDFILE"
    echo "started in the background (pid $!), logging to $LOG"
    echo "check it with: $SCRIPT status   (or: $SCRIPT logs)"
    ;;

  run)
    echo "== run started at $(date '+%Y-%m-%d %H:%M:%S')"
    "$KIT/run-comparison.sh" "${CONFIGS[@]}"
    (cd "$KIT/results" && tar -czf "$ARCHIVE" "${CONFIGS[@]}" 2>/dev/null)
    echo "== exit codes: $(for c in "${CONFIGS[@]}"; do printf '%s=%s ' "$c" "$(cat "$KIT/results/$c/exit_code" 2>/dev/null || echo none)"; done)"
    echo "== results packed in $ARCHIVE"
    echo "== run finished at $(date '+%Y-%m-%d %H:%M:%S')"
    ;;

  status)
    if pid="$(running_pid)"; then
      echo "running (pid $pid)"
    else
      echo "not running"
    fi
    grep -E '^== ' "$LOG" 2>/dev/null | tail -4
    grep -E 'processing scenario' "$LOG" 2>/dev/null | tail -1 | sed -E 's/.*(group\[[^]]*\] processing scenario [0-9]+\/[0-9]+).*/current: \1/'
    for c in "${CONFIGS[@]}"; do
      [ -f "$KIT/results/$c/exit_code" ] && echo "$c: exit $(cat "$KIT/results/$c/exit_code")"
    done
    ;;

  logs)
    tail -n 50 -F "$LOG"
    ;;

  stop)
    if pid="$(running_pid)"; then
      pgid="$(ps -o pgid= -p "$pid" | tr -d ' ')"
      if [ "$pgid" = "$pid" ]; then
        kill -TERM -- "-$pgid" 2>/dev/null   # the whole run: this script, run-comparison.sh and docker compose
      else
        pkill -TERM -P "$pid" 2>/dev/null
        kill -TERM "$pid" 2>/dev/null
      fi
      echo "stopped pid $pid"
    else
      echo "not running"
    fi
    rm -f "$PIDFILE"
    compose down --remove-orphans >/dev/null 2>&1 && echo "containers removed"
    ;;

  *)
    awk 'NR > 1 && !/^#/ { exit } NR > 1 { sub(/^# ?/, ""); print }' "$SCRIPT"
    exit 1
    ;;
esac
