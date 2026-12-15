#!/usr/bin/env bash
# Runs the time-window scenarios of the paper in sequence, in the background, so the run keeps going after an SSH
# session ends: Retry (31: 75%, 30: 25%), Circuit Breaker reduced grid (41: 75%, 40: 25%), then Circuit Breaker
# with the original experiment's implementations and parameters (51: 75%, 50: 25%).
#
# Usage, from anywhere:
#   tests/temporal-fault-test-kit/run-paper.sh start    # start in the background and return
#   tests/temporal-fault-test-kit/run-paper.sh status   # running or finished, current config and scenario
#   tests/temporal-fault-test-kit/run-paper.sh logs     # follow the log (Ctrl-C stops following, not the run)
#   tests/temporal-fault-test-kit/run-paper.sh stop     # stop the run and remove the containers
#   tests/temporal-fault-test-kit/run-paper.sh run      # run in the foreground instead
#
# Results go to tests/temporal-fault-test-kit/results/<config>/ (results.csv, access logs, scheduler.log, exit_code)
# and the log to results/paper.log. When the run ends, the result folders are packed into results/paper-results.tar.gz,
# ready to copy, e.g.:
#   scp server:resilience-bench/tests/temporal-fault-test-kit/results/paper-results.tar.gz .
# A config that already finished with exit code 0 is skipped, so start resumes an interrupted run; FORCE=1 reruns
# everything. To run only some configs: CONFIGS="51-paper-cb-original-windowed-75 50-paper-cb-original-windowed-25" run-paper.sh start
set -uo pipefail

KIT="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$KIT/../.." && pwd)"
read -r -a RUN_CONFIGS <<< "${CONFIGS:-31-paper-retry-windowed-75 30-paper-retry-windowed-25 41-paper-cb-windowed-75 40-paper-cb-windowed-25 51-paper-cb-original-windowed-75 50-paper-cb-original-windowed-25}"
export CONFIGS="${RUN_CONFIGS[*]}"   # so the background copy runs the same configs
LOG="$KIT/results/paper.log"
PIDFILE="$KIT/results/paper.pid"
ARCHIVE="$KIT/results/paper-results.tar.gz"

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
      echo "already running (pid $pid); see: $0 status"
      exit 1
    fi
    mkdir -p "$KIT/results"
    # setsid gives the run its own session, so closing the SSH session doesn't stop it, and stop can end the
    # whole process group. macOS has no setsid; nohup alone is enough there.
    if command -v setsid >/dev/null; then
      nohup setsid "$0" run >> "$LOG" 2>&1 < /dev/null &
    else
      nohup "$0" run >> "$LOG" 2>&1 < /dev/null &
    fi
    echo $! > "$PIDFILE"
    echo "started in the background (pid $!): ${RUN_CONFIGS[*]}"
    echo "logging to $LOG; check it with: $0 status   (or: $0 logs)"
    ;;

  run)
    echo "== run started at $(date '+%Y-%m-%d %H:%M:%S'): ${RUN_CONFIGS[*]}"
    "$KIT/run-comparison.sh" "${RUN_CONFIGS[@]}"
    done_dirs=()
    for c in "${RUN_CONFIGS[@]}"; do
      [ -d "$KIT/results/$c" ] && done_dirs+=("$c")
    done
    if [ ${#done_dirs[@]} -gt 0 ]; then
      (cd "$KIT/results" && tar -czf "$ARCHIVE" "${done_dirs[@]}")
      echo "== results packed in $ARCHIVE"
    fi
    echo "== exit codes: $(for c in "${RUN_CONFIGS[@]}"; do printf '%s=%s ' "$c" "$(cat "$KIT/results/$c/exit_code" 2>/dev/null || echo none)"; done)"
    echo "== run finished at $(date '+%Y-%m-%d %H:%M:%S')"
    ;;

  status)
    if pid="$(running_pid)"; then
      echo "running (pid $pid)"
    else
      echo "not running"
    fi
    grep -E '^== ' "$LOG" 2>/dev/null | tail -3
    grep -E 'processing scenario' "$LOG" 2>/dev/null | tail -1 | sed -E 's/.*(group\[[^]]*\] processing scenario [0-9]+\/[0-9]+).*/current: \1/'
    for c in "${RUN_CONFIGS[@]}"; do
      echo "$c: $( [ -f "$KIT/results/$c/exit_code" ] && echo "exit $(cat "$KIT/results/$c/exit_code")" || echo "not finished")"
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
    awk 'NR > 1 && !/^#/ { exit } NR > 1 { sub(/^# ?/, ""); print }' "$0"
    exit 1
    ;;
esac
