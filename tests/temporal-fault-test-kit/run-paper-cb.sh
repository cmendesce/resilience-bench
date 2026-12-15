#!/usr/bin/env bash
# Runs the Circuit Breaker configs under time-window faults (41: 75%, then 40: 25%) in the background, so it keeps
# going after an SSH session ends. Same commands as run-paper-retry.sh, which does the work:
#
#   tests/temporal-fault-test-kit/run-paper-cb.sh start    # start in the background and return
#   tests/temporal-fault-test-kit/run-paper-cb.sh status   # running or finished, current config and scenario
#   tests/temporal-fault-test-kit/run-paper-cb.sh logs     # follow the log (Ctrl-C stops following, not the run)
#   tests/temporal-fault-test-kit/run-paper-cb.sh stop     # stop the run and remove the containers
#   tests/temporal-fault-test-kit/run-paper-cb.sh run      # run in the foreground instead
#
# Results go to results/<config>/, the log to results/paper-cb.log, and when the run ends both folders are packed
# into results/paper-cb-results.tar.gz.
RUN_NAME=paper-cb RUN_CONFIGS="41-paper-cb-windowed-75 40-paper-cb-windowed-25" RUN_SCRIPT="$0" \
  exec "$(cd "$(dirname "$0")" && pwd)/run-paper-retry.sh" "$@"
