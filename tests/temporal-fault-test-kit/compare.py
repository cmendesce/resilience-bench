"""Compares retry under Bernoulli faults and under time-window faults (configs 20-26).

Usage, from the repository root, after run-comparison.sh:
    python3 tests/temporal-fault-test-kit/compare.py

Reads results/2[0-6]-*/ and writes results/comparison.csv (one row per mode, failure rate, library and retry
level) and results/comparison.md (pivot tables plus the expected value for each cell), and prints the markdown.

Columns:
  callFailure      unsuccessfulCalls / totalCalls: what the application sees after retries
  attemptsPerCall  totalRequests / totalCalls: how many HTTP requests each call cost
  envoyFaulted     share of requests Envoy faulted (FI flag) during the scenario: the failure rate actually achieved
  expected         Bernoulli: p ** attempts. Empty for windows, which have no simple closed form
  maxGapS          longest stretch with no request reaching Envoy during the scenario. Above GAP_S the machine or
                   Docker probably paused (e.g. the Mac slept): durations and throughput of that scenario are invalid
"""
import bisect
import csv
import datetime as dt
import glob
import gzip
import json
import os
import re
import statistics

KIT = os.path.dirname(os.path.abspath(__file__))
RESULTS = os.path.join(KIT, 'results')
ACCESS = re.compile(r'\[(.*?)Z\] "\S+ \S+ \S+" (\d+) (\S+) ')
TRANSITION = re.compile(r'fault window (\d+) \(\d+/\d+ in the list\) (on|off) at (\d+) ms')

# Retry levels by Resilience4j maxAttempts / Polly count (count is retries, so attempts = count + 1)
LEVELS = {2: 'weak', 4: 'mid', 6: 'strong'}
LEVEL_ORDER = ['baseline', 'weak', 'mid', 'strong']
ATTEMPTS = {'baseline': 1, 'weak': 2, 'mid': 4, 'strong': 6}
RETRY_SPAN_MS = {'baseline': 0, 'weak': 10, 'mid': 240, 'strong': 2400}
MODES = ['bernoulli', 'short', 'long']
GAP_S = 5


def level_of(row):
    if row['strategy'] == 'baseline':
        return 'baseline'
    if row['strategy'] != 'retry':
        return row['strategy']
    attempts = int(float(row['maxAttempts'])) if row['maxAttempts'] else int(float(row['count'])) + 1
    return LEVELS.get(attempts, f'{attempts} attempts')


def parse_time(s):
    return dt.datetime.fromisoformat(s.replace('Z', ''))


def load_access(folder):
    """Sorted request times and a parallel list of 'faulted by Envoy' flags, over all access logs of a folder."""
    entries = []
    for path in glob.glob(os.path.join(folder, 'accesslog_*.log*')):
        opener = gzip.open(path, 'rt') if path.endswith('.gz') else open(path)
        for line in opener:
            m = ACCESS.match(line)
            if m:
                entries.append((parse_time(m.group(1)), 'FI' in m.group(3)))
    entries.sort()
    return [t for t, _ in entries], [f for _, f in entries]


def transition_lag(folder, windows):
    """Lateness (ms) of every logged on/off transition against the schedule; restarts at each scenario."""
    log = os.path.join(folder, 'scheduler.log')
    if not os.path.exists(log) or not windows:
        return []
    start, duration = windows[0]['start'], windows[0]['duration']
    cycle = start + duration
    lags = []
    for line in open(log):
        m = TRANSITION.search(line)
        if not m:
            continue
        n, kind, actual = int(m.group(1)), m.group(2), int(m.group(3))
        scheduled = (n - 1) * cycle + start + (duration if kind == 'off' else 0)
        lags.append(actual - scheduled)
    return lags


def expected(mode, pct, level, windows):
    p = pct / 100
    if level not in ATTEMPTS:
        return ''
    if mode == 'bernoulli':
        return f'{p ** ATTEMPTS[level]:.3f}'
    # No simple rule for windows: it depends on whether retrying outlasts the fault AND whether the gaps between
    # attempts are shorter than the OK part of the cycle (otherwise attempts can jump over it)
    return ''


def main():
    out = []
    lag_notes = []
    for folder in sorted(glob.glob(os.path.join(RESULTS, '2[0-6]-*'))):
        name = os.path.basename(folder)
        results_csv = os.path.join(folder, 'results.csv')
        if not os.path.exists(results_csv):
            print(f'skipping {name}: no results.csv')
            continue
        cfg = json.load(open(os.path.join(KIT, 'configs', name + '.json')))
        windows = cfg['fault'].get('windows')
        mode = 'bernoulli' if not windows else ('short' if '-short-' in name else 'long')
        times, faulted = load_access(folder)

        lags = transition_lag(folder, windows)
        if lags:
            lags.sort()
            lag_notes.append(f'| {name} | {len(lags)} | {statistics.median(lags)} | '
                             f'{lags[int(len(lags) * 0.95)]} | {lags[-1]} |')

        # One scenario = one client config in one round at one failure rate; its rows are the users
        scenarios = {}
        for r in csv.DictReader(open(results_csv)):
            pct = int(r['faultPercentage']) if mode == 'bernoulli' else int(re.search(r'-(\d+)$', name).group(1))
            key = (mode, pct, r['lib'], level_of(r), r['round'])
            scenarios.setdefault(key, []).append(r)

        groups = {}
        for key, rows in scenarios.items():
            s = lambda f: sum(float(r[f]) for r in rows)
            begin = min(parse_time(r['startTime']) for r in rows)
            end = max(parse_time(r['endTime']) for r in rows)
            lo, hi = bisect.bisect_left(times, begin), bisect.bisect_right(times, end)
            g = groups.setdefault(key[:4], dict.fromkeys(
                ['calls', 'failedCalls', 'requests', 'successTime', 'successRequests', 'throughput',
                 'contention', 'users', 'envoyRequests', 'envoyFaulted', 'durationMs', 'scenarios', 'maxGapS'], 0))
            window = times[lo:hi]
            gap = max(((b - a).total_seconds() for a, b in zip(window, window[1:])), default=0)
            g['maxGapS'] = max(g['maxGapS'], round(gap, 1))
            g['calls'] += s('totalCalls')
            g['failedCalls'] += s('unsuccessfulCalls')
            g['requests'] += s('totalRequests')
            g['successTime'] += s('successTime')
            g['successRequests'] += s('successfulRequests')
            g['throughput'] += s('throughput')
            g['contention'] += s('contentionRate')
            g['users'] += len(rows)
            g['envoyRequests'] += hi - lo
            g['envoyFaulted'] += sum(faulted[lo:hi])
            g['durationMs'] += (end - begin).total_seconds() * 1000
            g['scenarios'] += 1

        for (mode_, pct, lib, level), g in groups.items():
            out.append({
                'mode': mode_, 'failurePct': pct, 'lib': lib, 'level': level,
                'faultWindowMs': windows[0]['duration'] if windows else '',
                'callFailure': round(g['failedCalls'] / g['calls'], 4),
                'attemptsPerCall': round(g['requests'] / g['calls'], 3),
                'envoyFaulted': round(g['envoyFaulted'] / g['envoyRequests'], 4) if g['envoyRequests'] else '',
                'expected': expected(mode_, pct, level, windows),
                'successTimePerRequestMs': round(g['successTime'] / g['successRequests'], 2) if g['successRequests'] else '',
                'throughputPerScenario': round(g['throughput'] / g['scenarios'], 1),
                'contentionRate': round(g['contention'] / g['users'], 3),
                'scenarioDurationS': round(g['durationMs'] / g['scenarios'] / 1000, 1),
                'rounds': g['scenarios'],
                'maxGapS': g['maxGapS'],
            })

    if not out:
        print('no results yet: run run-comparison.sh first')
        return
    out.sort(key=lambda r: (MODES.index(r['mode']), r['failurePct'], r['lib'], LEVEL_ORDER.index(r['level'])
                            if r['level'] in LEVEL_ORDER else 9))
    with open(os.path.join(RESULTS, 'comparison.csv'), 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(out[0]))
        w.writeheader()
        w.writerows(out)

    index = {(r['mode'], r['failurePct'], r['lib'], r['level']): r for r in out}
    pcts = sorted({r['failurePct'] for r in out})
    libs = sorted({r['lib'] for r in out})
    cols = [(m, p) for p in pcts for m in MODES]
    header = '| lib | level | ' + ' | '.join(f'{p}% {m}' for m, p in cols) + ' |'
    sep = '|---|---|' + '---|' * len(cols)

    def table(title, field, with_expected=False):
        lines = [f'### {title}', '', header, sep]
        for lib in libs:
            for level in LEVEL_ORDER:
                cells = []
                for m, p in cols:
                    r = index.get((m, p, lib, level))
                    cell = '' if not r else str(r[field])
                    if r and with_expected and r['expected']:
                        cell += f' ({r["expected"]})'
                    if r and r['maxGapS'] > GAP_S:
                        cell += ' ⚠'
                    cells.append(cell)
                lines.append(f'| {lib} | {level} | ' + ' | '.join(cells) + ' |')
        return lines + ['']

    md = ['# Bernoulli vs time windows, with retry', '',
          'short = 212 ms cycle, long = 1,972 ms cycle. Retry time: weak ~10 ms, mid ~240 ms, strong ~2.4 s.', '']
    md += [f'⚠ = no request reached Envoy for more than {GAP_S} s during the scenario (the machine or Docker paused): '
           'its duration and throughput are invalid; rerun it.', '']
    md += table('Failure rate after retries (expected in parentheses)', 'callFailure', with_expected=True)
    md += table('HTTP requests per call', 'attemptsPerCall')
    md += table('Share of requests Envoy actually faulted', 'envoyFaulted')
    md += table('Success time per request (ms)', 'successTimePerRequestMs')
    md += table('Scenario duration (s)', 'scenarioDurationS')
    if lag_notes:
        md += ['### Window transition lateness vs schedule (ms)', '',
               '| config | transitions | median | p95 | max |', '|---|---|---|---|---|'] + lag_notes + ['']
    text = '\n'.join(md)
    open(os.path.join(RESULTS, 'comparison.md'), 'w').write(text)
    print(text)


if __name__ == '__main__':
    main()
