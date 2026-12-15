# ResilienceBench temporal-fault smoke-test kit

This is a small **runtime verification plan** for time-window faults (`feat/time-window-faults`, with relative window starts and `repeat` from `feat/relative-fault-windows`). It is not the journal experiment matrix and its example timings are illustrative only. Run one configuration at a time in a disposable/local environment because scenarios change shared Envoy runtime settings.

## Contents

| File | Purpose | Main pass criteria |
|---|---|---|
| `configs/01-abort-single-window.json` | One 100% 503 window; baseline, Retry, Circuit Breaker in Polly and Resilience4j | Window transitions occur, requests fail inside and succeed outside, all six scenarios cover the window |
| `configs/02-abort-repeated-windows-reset.json` | Two abort windows, two rounds; the second starts 1,000 ms after the first ends (on at 500 and 2,500 ms) | Both windows are observed per round; each scenario resets the clock; no fault leaks |
| `configs/03-abort-percentage-expansion.json` | 50% and 100% inside one window | Scenario groups are `f50u5` and `f100u5`; partial and full faulting differ as expected |
| `configs/04-delay-window-boundary.json` | Delay active for a short window, with a longer injected delay | A request selected inside the window remains delayed even if the window ends; later requests are not delayed |
| `configs/05-bernoulli-regression-no-windows.json` | Existing Bernoulli mode, no `windows` key | Old mode remains unchanged; temporal-only result fields are absent |
| `configs/06-short-scenario-missed-window.json` | Workload completes before the first window | Warning and 0/0 started/completed counts; treat this as an intentionally incomplete diagnostic run |
| `configs/07-abort-repeat.json` | One window with `repeat`: up 1,000 ms, down 1,000 ms, until the scenario ends | Windows keep cycling for the whole scenario (on at 1,000, 3,000, 5,000 ms...); the counts include every cycle; the fault is off after the scenario |
| `invalid-configs/*.json` | Negative start, zero duration, `repeat` that is not a boolean, `repeat` without `windows`, `repeat` with every `start` at 0 | Startup validation fails before executing scenarios |

Cockatiel is omitted because the feature PR description notes a separate, pre-existing client issue.

## How to run

The kit ships a Compose override, [`docker-compose.yaml`](./docker-compose.yaml), that runs everything locally: it mounts the selected test config into the scheduler and stores results on the local file system (`DISK_PATH`), so no AWS credentials or S3 bucket are needed and the repository's `docker-compose.yaml` stays untouched.

1. From the repository root, pick a config with `TEST_CONFIG` (a path relative to this folder) and run it:

   ```sh
   TEST_CONFIG=configs/01-abort-single-window.json \
     docker compose -f docker-compose.yaml -f tests/temporal-fault-test-kit/docker-compose.yaml \
     up --build --abort-on-container-exit --exit-code-from scheduler scheduler
   ```

   Naming the `scheduler` service starts only it and its dependencies (server, Polly, Resilience4j), so the Cockatiel client is not built. Use `docker-compose` instead of `docker compose` if that is the installed CLI.
2. Results are written to `tests/temporal-fault-test-kit/results/<testId>/` (ignored by git). Inspect them together with the scheduler logs and Envoy access logs. Copy each run's results, `scheduler.log` and `exit_code` into `results/<config name>/`, as in the committed results, and run `python3 tests/temporal-fault-test-kit/check_results.py` to check them against the pass criteria below.
3. Tear the environment down before the next config, so Envoy starts with a clean runtime:

   ```sh
   docker compose -f docker-compose.yaml -f tests/temporal-fault-test-kit/docker-compose.yaml down
   ```

   Each file has a unique `testId`, so results from different configs do not overwrite each other.
4. For each file in `invalid-configs/`, run it the same way (e.g. `TEST_CONFIG=invalid-configs/invalid-zero-duration.json`) and check for a clear startup validation error and no client scenario execution; the scheduler exits with a non-zero code.

## Bernoulli vs time windows, with retry (configs 20-26)

These configs compare retry under the same failure rate (25/50/75%) delivered in two ways: Bernoulli (each request fails independently) and repeating time windows (100% faults for part of each cycle). The point is to see whether the window length, compared with how long a retry config keeps retrying, decides which mode is harsher. Faults are 500 aborts with 50 users and `rounds: 1` (a pilot; raise `rounds` to 3 for the main run).

| Config | Fault | Cycle | 25% off/on | 50% off/on | 75% off/on |
|---|---|---|---|---|---|
| `20-bernoulli` | `percentage: [25, 50, 75]`, no windows | | | | |
| `21`-`23-windowed-short-*` | windows, `repeat`, 100% | 212 ms | 159 / 53 | 106 / 106 | 53 / 159 |
| `24`-`26-windowed-long-*` | windows, `repeat`, 100% | 1,972 ms | 1,479 / 493 | 986 / 986 | 493 / 1,479 |

Each config runs the same 8 clients: no-retry baseline and three retry levels, for both Polly and Resilience4j. The Polly values give about the same waits, because Polly's first sleep is `sleepDuration × pow` and Resilience4j's is `initialIntervalMillis`.

| Level | Resilience4j (`maxAttempts`, `initialIntervalMillis`, `multiplier`) | Polly (`count`, `sleepDuration`, `exponentialBackoffPow`) | Total retry time |
|---|---|---|---|
| weak | 2, 10, 1.1 | 1, 9, 1.1 | about 10 ms |
| mid | 4, 50, 1.5 | 3, 33, 1.5 | about 240 ms |
| strong | 6, 90, 1.9 | 5, 47, 1.9 | about 2.4 s |

Expected failure rate after retries: Bernoulli gives pⁿ for n attempts. With windows, it is about p when retries end before the fault window does and about 0 when they outlast it. So mid retry should do better than Bernoulli with short windows and worse with long ones. The cycle lengths do not divide evenly into the 10/50/90 ms backoff values, so attempts don't keep landing in the same part of the cycle.

Run everything, then check and compare:

```sh
tests/temporal-fault-test-kit/run-comparison.sh        # about 1.5-2.5 h; skips configs that already passed
python3 tests/temporal-fault-test-kit/check_results.py
python3 tests/temporal-fault-test-kit/compare.py       # writes results/comparison.md and results/comparison.csv
```

`compare.py` reports, for each mode, failure rate, library and retry level: the failure rate after retries, HTTP requests per call, the share of requests Envoy actually faulted (from the `FI` flag in the access log, so the short windows are judged on the rate they really achieved), success time, and how late the window transitions were.

## Paper Retry grid under time windows (configs 30-31)

These configs repeat the Retry experiment of *On the performance impact of Retry and Circuit Breaker* (data in `data/retry-circuitbreaker-2026`) with time-window faults instead of Bernoulli faults. The retry values and the per-library mapping are the paper's: initial backoff 10/30/50/70/90 ms, multiplier 1.1-1.9, 1/3/5/7/9 retries (Resilience4j `maxAttempts` = retries + 1). That gives 125 configs per library, run at 50/100/150 users with 503 aborts and `rounds: 1`, plus a no-retry baseline per library.

| Config | Fault |
|---|---|
| `30-paper-retry-windowed-25` | 200 ms cycle: 150 ms OK, 50 ms of 503s, repeating |
| `31-paper-retry-windowed-75` | 200 ms cycle: 50 ms OK, 150 ms of 503s, repeating |

The Bernoulli side is the paper's own dataset; no Bernoulli run is repeated here.

Why 200 ms: the paper's workload is fixed (10 successful calls per user), so runs are short: the paper's medians are about 0.6-1.8 s at 25% and 2.4 s at 75%. The cycle has to be short enough that a run covers several cycles (2.8-12 at 200 ms; a 1,000 ms cycle would give 0.6-2.4, and at 25% with 50 users almost every run would end inside the first 750 ms OK slot, before any fault). It can't be much shorter either, because the scheduler switches the fault a few ms late. The fault windows (50 or 150 ms) fall inside the range of the grid's retry times (10 ms to about 32 s) and backoff gaps (10-90 ms at first), so the grid covers both outcomes: retries that end inside the fault window and retries that outlast it. At 25%, 7-10% of configs stop retrying before a 50 ms window ends; at 75%, 26-30% stop before a 150 ms window ends. A round cycle is safe: every first backoff gap is shorter than one cycle, and later gaps grow by 1.1-1.9x, so they rarely land on exact multiples of 200 ms.

All workload parameters are the paper's (`succRequests: 10`, `maxRequests: 500`); only `rounds` differs (1, not 10). Caveat: with 10 successful calls, a user finishes in about 0.2-1 s on this machine, which is only 1-5 cycles. The cycle starts with its OK part, so at 25% some users may finish inside the first 150 ms, before any fault. When analysing, check the share of requests Envoy actually faulted (the `FI` flag in the access logs) for each workload.

`run-paper.sh` runs these configs and the Circuit Breaker configs below and configs 50-51 in sequence (31, 30, 41, 40, 51, 50), in the background (it keeps going after an SSH session ends):

```sh
tests/temporal-fault-test-kit/run-paper.sh start    # returns at once
tests/temporal-fault-test-kit/run-paper.sh status   # running or finished, current config and scenario
tests/temporal-fault-test-kit/run-paper.sh logs     # follow the log; Ctrl-C stops following, not the run
tests/temporal-fault-test-kit/run-paper.sh stop     # stop the run and remove the containers
```

Each config writes `results/<config>/` (results.csv, Envoy access logs, scheduler.log, exit_code). The whole run's output goes to `results/paper.log`, and when the run ends the result folders are packed into `results/paper-results.tar.gz` for copying. Starting again skips configs that already finished with exit code 0, so it resumes an interrupted run; `FORCE=1` reruns everything. To run only some configs, list them in `CONFIGS`, e.g. `CONFIGS="51-paper-cb-original-windowed-75 50-paper-cb-original-windowed-25" tests/temporal-fault-test-kit/run-paper.sh start`. `python3 tests/temporal-fault-test-kit/check_results.py` checks the window timing and result counts.

## Circuit Breaker under time windows (configs 40-41)

Complements the Retry configs above with the same fault windows, workload and single round, for a reduced set of Circuit Breaker configs.

| Config | Fault |
|---|---|
| `40-paper-cb-windowed-25` | 200 ms cycle: 150 ms OK, 50 ms of 503s, repeating |
| `41-paper-cb-windowed-75` | 200 ms cycle: 50 ms OK, 150 ms of 503s, repeating |

Workload: 50 and 150 users, 10 successful calls per user, `maxRequests: 500`, `rounds: 1`. Each config also runs one no-retry baseline per library.

| Library | Varied | Fixed | Configs |
|---|---|---|---|
| Polly (simple circuit breaker) | `durationOfBreaking` 100/300/500 ms × `exceptionsAllowedBeforeBreaking` (consecutive failures) 2/18 | | 6 |
| Resilience4j | `waitDurationInOpenState` 100/300/500 ms × `failureRateThreshold` 10/90% × `minimumNumberOfCalls` 2/10 | `slidingWindowSize` 10, `permittedNumberOfCallsInHalfOpenState` 1, `slowCallRateThreshold` 100%, `slowCallDurationThreshold` 1000 ms | 12 |

That is 18 configs × 2 workloads = 36 runs per fault scenario, plus 4 baselines (40 scenarios per config, 80 in all).

These configs use Polly's simple circuit breaker and Resilience4j's default count-based window, not the implementations of the original experiment, so they are not directly comparable with it; configs 50-51 are. They run after the Retry configs with `tests/temporal-fault-test-kit/run-paper.sh start` (see above). Results go to `results/40-...` and `results/41-...`.

Notes for the analysis:
- 100, 300 and 500 ms are all 100 ms past a multiple of the 200 ms cycle, so the half-open probe always lands 100 ms later in the cycle than the moment the circuit opened. The three durations differ only in how many whole cycles they skip (0, 1 or 2).
- A call rejected by an open circuit sends no HTTP request. It counts as an unsuccessful call, not toward `maxRequests`, and the client calls again at once (as in the original experiment).

## Circuit Breaker, original implementations, under time windows (configs 50-51)

For a direct comparison with the original Circuit Breaker experiment, these configs keep its implementations and parameters and vary only the break duration. The original runs used the client code of upstream branch `jss-experiments` (commit `3199033`); this branch's clients now include it:
- Polly: `AdvancedCircuitBreakerAsync` (failure ratio over a sampling window) when `ExceptionsAllowedBeforeBreaking` is not set; the simple circuit breaker otherwise. `DurationOfBreak` is the original name; `durationOfBreaking` (configs 40-41) still works.
- Resilience4j: `slidingWindowType` is configurable (default `COUNT_BASED`), and parameters left out keep the library defaults, as in the original client.

| Config | Fault |
|---|---|
| `50-paper-cb-original-windowed-25` | 200 ms cycle: 150 ms OK, 50 ms of 503s, repeating |
| `51-paper-cb-original-windowed-75` | 200 ms cycle: 50 ms OK, 150 ms of 503s, repeating |

| Library | Varied | Fixed (original values) |
|---|---|---|
| Polly (advanced circuit breaker) | `DurationOfBreak` 100/300/500 ms | `FailureThreshold` 0.3, `MinimumThroughput` 2, `SamplingDuration` 30000 ms |
| Resilience4j | `waitDurationInOpenState` 100/300/500 ms | `failureRateThreshold` 30, `minimumNumberOfCalls` 2, `slidingWindowType` TIME_BASED, `slidingWindowSize` 30000 (seconds, for a time-based window), `permittedNumberOfCallsInHalfOpenState` 1; slow-call settings at library defaults |

Threshold 30% with 2 minimum calls is one setting of the original grid that ranks well for both libraries in the original data (mean RP over break 100/300/500 ms, 25% and 75% failures, 50 and 150 users: 3rd of 25 for Polly, 2nd of 25 for Resilience4j), and the paper finds 2 minimum calls dominates the best configurations.

Workload: 50 and 150 users, 10 successful calls per user, `maxRequests: 500`, `rounds: 1`. 2 libraries × 3 durations × 2 workloads = 12 runs per fault scenario, 24 in all. No baselines: configs 40-41 run them under the same windows. Results go to `results/50-...` and `results/51-...`.

## Pass/fail checklist

### Abort windows and repeated windows
- `faultWindows` matches the configured schedule. Each `start` counts from the end of the previous window (the first one, from the scenario start).
- `faultWindowsStarted` and `faultWindowsCompleted` equal the configured window count; `scenarioDurationMs` covers the final window.
- Logs show transitions close to the intended times. Record scheduled-versus-actual transition timing if available.
- Envoy access logs show injected 503/`FI` responses during windows and successful forwarding outside them. Inspect requests near boundaries separately.
- A sanity request after the scenario succeeds, demonstrating cleanup.
- For repeated windows, verify every window in every round rather than relying on aggregate counts.

### Repeating windows
- The scheduler log shows the window turning on every 2,000 ms (1,000 ms up plus 1,000 ms down) until the scenario ends, without drift.
- `faultWindowsStarted` is about `scenarioDurationMs / 2000`, and `faultWindowsCompleted` is equal to it or one less. `faultRepeat` is `True`.
- No missed-window warning, since the list (one window) finishes at least once.
- Envoy access logs show injected 503s only inside the windows.

### Percentage expansion
- Both expected groups (`f50u5` and `f100u5`) are present.
- For 50%, some but not necessarily exactly half of requests inside the window fail; for 100%, all eligible requests should fail except boundary races.
- Outside windows, injected aborts should be zero.

### Delay boundary
- A request selected for delay inside the window keeps the assigned delay even when its completion falls after deactivation.
- Requests arriving after deactivation do not incur the injected delay.
- Delay is disabled after scenario completion.

### Bernoulli regression and missed-window diagnostic
- Without `windows`, behavior matches the prior per-request fault mode and temporal-only columns are absent.
- The short scenario warns and reports zero windows started/completed. This is not a valid experimental observation.

### Invalid input
- Each invalid file fails fast with a clear startup/validation error; no client scenarios begin.

## Publication-data safeguard

The current feature PR catches/logs exceptions from the Envoy transition call. Before collecting data for a paper, transition errors should make the run visibly invalid instead of being counted as successful transitions, while cleanup still attempts to disable fault injection. Keep the raw scheduler and Envoy logs for these smoke tests.
