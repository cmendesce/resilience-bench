"""Compares the paper's Retry grid under time-window faults with the same grid under Bernoulli faults.

Usage, from the repository root, after running configs 30-31 with run-comparison.sh:
    python3 tests/temporal-fault-test-kit/compare-paper.py

Follows the paper's method (On the performance impact of Retry and Circuit Breaker, Section 3.3): for each library,
workload and failure rate, each of the 125 Retry configs gets the median execution time and median response time
(successTimePerRequest) over its virtual users, min-max normalised into RET and RRT, combined into
RP = sqrt(RET^2 + RRT^2) / sqrt(2). Lower is better.

The Bernoulli side is the paper's dataset, data/retry-circuitbreaker-2026/dataset_rt_f*_u*.csv (other machine,
succRequests 10). Rankings are compared, not absolute times, because the workloads and machines differ.

Writes results/paper-comparison.csv (one row per config and scenario) and results/paper-comparison.md.
"""
import bisect
import csv
import datetime as dt
import glob
import math
import os
import re
import statistics

KIT = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(KIT))
RESULTS = os.path.join(KIT, 'results')
PAPER = os.path.join(ROOT, 'data', 'retry-circuitbreaker-2026')
ACCESS = re.compile(r'\[(.*?)Z\] "\S+ \S+ \S+" (\d+) (\S+) ')
ANCHORS = {'Min': (1, 10, 1.1), 'Med': (5, 50, 1.5), 'Max': (9, 90, 1.9)}
TOP = 5


def config_of(r):
    """(maxRetries, backoffInterval, backoffMult) in the paper's naming, or None for baseline rows."""
    if r['strategy'] != 'retry':
        return None
    if r['lib'] == 'polly':
        return int(float(r['count'])), int(float(r['sleepDuration'])), round(float(r['exponentialBackoffPow']), 1)
    return int(float(r['maxAttempts'])) - 1, int(float(r['initialIntervalMillis'])), round(float(r['multiplier']), 1)


def load_access(folder):
    entries = []
    for path in glob.glob(os.path.join(folder, 'accesslog_*.log')):
        for line in open(path):
            m = ACCESS.match(line)
            if m:
                entries.append((dt.datetime.fromisoformat(m.group(1)), 'FI' in m.group(3)))
    entries.sort()
    return [t for t, _ in entries], [f for _, f in entries]


def load_run(folder, pct_from_name=None):
    """{(lib, users, pct, config): metrics} for one results folder, with the Envoy-measured fault share."""
    times, faulted = load_access(folder)
    groups = {}
    for r in csv.DictReader(open(os.path.join(folder, 'results.csv'))):
        pct = pct_from_name or int(r['faultPercentage'])
        groups.setdefault((r['lib'], int(r['users']), pct, config_of(r)), []).append(r)
    out = {}
    for key, rows in groups.items():
        begin = min(dt.datetime.fromisoformat(r['startTime']) for r in rows)
        end = max(dt.datetime.fromisoformat(r['endTime']) for r in rows)
        lo, hi = bisect.bisect_left(times, begin), bisect.bisect_right(times, end)
        window = times[lo:hi]
        calls = sum(int(r['totalCalls']) for r in rows)
        out[key] = {
            'execMs': statistics.median(float(r['totalExecutionTime']) for r in rows),
            'respMs': statistics.median(float(r['successTimePerRequest']) for r in rows),
            'callFailure': sum(int(r['unsuccessfulCalls']) for r in rows) / calls if calls else None,
            'envoyFaulted': sum(faulted[lo:hi]) / (hi - lo) if hi > lo else None,
            'maxGapS': max(((b - a).total_seconds() for a, b in zip(window, window[1:])), default=0),
        }
    return out


def load_paper():
    out = {}
    for path in glob.glob(os.path.join(PAPER, 'dataset_rt_f*_u*.csv')):
        for r in csv.DictReader(open(path)):
            config = (int(r['maxRetries']), int(r['backoffInterval']), round(float(r['backoffMult']), 1))
            out[(r['lib'], int(r['users']), int(r['faultPercentage']), config)] = {
                'execMs': float(r['totalExecutionTime']), 'respMs': float(r['successTimePerRequest'])}
    return out


def add_relative(data):
    """Adds RET, RRT and RP within each (lib, users, pct) scenario, over the retry configs only."""
    scenarios = {}
    for key in data:
        if key[3] is not None:
            scenarios.setdefault(key[:3], []).append(key)
    for keys in scenarios.values():
        for metric, rel in (('execMs', 'RET'), ('respMs', 'RRT')):
            values = [data[k][metric] for k in keys]
            lo, hi = min(values), max(values)
            for k in keys:
                data[k][rel] = (data[k][metric] - lo) / (hi - lo) if hi > lo else 0.0
        for k in keys:
            data[k]['RP'] = math.hypot(data[k]['RET'], data[k]['RRT']) / math.sqrt(2)


def ranks(values):
    order = sorted(range(len(values)), key=lambda i: values[i])
    r = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        for k in range(i, j + 1):
            r[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return r


def spearman(a, b):
    ra, rb = ranks(a), ranks(b)
    ma, mb = statistics.mean(ra), statistics.mean(rb)
    cov = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    den = math.sqrt(sum((x - ma) ** 2 for x in ra) * sum((y - mb) ** 2 for y in rb))
    return cov / den if den else float('nan')


def main():
    windowed = {}
    for folder in sorted(glob.glob(os.path.join(RESULTS, '3[01]-paper-retry-windowed-*'))):
        if os.path.exists(os.path.join(folder, 'results.csv')):
            windowed.update(load_run(folder, int(folder.rsplit('-', 1)[1])))
    if not windowed:
        print('no results yet: run configs 30-31 first')
        return
    refs = {'paper': load_paper()}
    for data in [windowed, *refs.values()]:
        add_relative(data)

    rows, md = [], ['# Paper Retry grid: time windows vs Bernoulli', '',
                    'RP = relative performance (paper, Eq. 3), lower is better. Rankings are compared within each '
                    'library, workload and failure rate. `paper` = the paper\'s Bernoulli dataset (other machine, '
                    '10 successful calls per user).', '']
    header = ['lib', 'users', 'fault %', 'measured fault share (baseline)', 'call failure (median config)']
    for ref in refs:
        header += [f'Spearman RP vs {ref}', f'top-{TOP} overlap vs {ref}']
    header += ['best windowed config'] + [f'best {ref} config' for ref in refs]
    header += [f'{a} RP windowed / ' + ' / '.join(refs) for a in ANCHORS]
    md += ['| ' + ' | '.join(header) + ' |', '|' + '---|' * len(header)]
    gap_warnings = []

    for scenario in sorted({k[:3] for k in windowed}):
        keys = sorted(k for k in windowed if k[:3] == scenario and k[3] is not None)
        base = windowed.get((*scenario, None), {})
        cells = [scenario[0], str(scenario[1]), str(scenario[2]),
                 f'{base["envoyFaulted"]:.2f}' if base.get('envoyFaulted') is not None else '',
                 f'{statistics.median(windowed[k]["callFailure"] for k in keys):.3f}']
        best = {'windowed': min(keys, key=lambda k: windowed[k]['RP'])}
        for ref, data in refs.items():
            shared = [k for k in keys if k in data]
            if len(shared) < 3:
                cells += ['', '']
                continue
            rho = spearman([windowed[k]['RP'] for k in shared], [data[k]['RP'] for k in shared])
            top_w = set(sorted(shared, key=lambda k: windowed[k]['RP'])[:TOP])
            top_r = set(sorted(shared, key=lambda k: data[k]['RP'])[:TOP])
            best[ref] = min(shared, key=lambda k: data[k]['RP'])
            cells += [f'{rho:.2f}', f'{len(top_w & top_r)}/{TOP}']
        cells += ['{}r {}ms x{}'.format(*best['windowed'][3])] + \
                 ['{}r {}ms x{}'.format(*best[ref][3]) if ref in best else '' for ref in refs]
        for anchor in ANCHORS.values():
            key = (*scenario, anchor)
            values = [windowed.get(key, {}).get('RP')] + [d.get(key, {}).get('RP') for d in refs.values()]
            cells.append(' / '.join('' if v is None else f'{v:.2f}' for v in values))
        md.append('| ' + ' | '.join(cells) + ' |')

        for k in keys:
            w = windowed[k]
            if w['maxGapS'] > 5:
                gap_warnings.append(f'{k}: no traffic for {w["maxGapS"]:.0f} s')
            row = {'lib': k[0], 'users': k[1], 'faultPct': k[2], 'maxRetries': k[3][0],
                   'backoffInterval': k[3][1], 'backoffMult': k[3][2]}
            for name, data in [('windowed', windowed), *refs.items()]:
                d = data.get(k, {})
                for metric in ('execMs', 'respMs', 'RET', 'RRT', 'RP'):
                    row[f'{name}_{metric}'] = round(d[metric], 4) if metric in d else ''
            row['windowed_callFailure'] = round(w['callFailure'], 4)
            row['windowed_envoyFaulted'] = round(w['envoyFaulted'], 4) if w['envoyFaulted'] is not None else ''
            row['windowed_maxGapS'] = round(w['maxGapS'], 1)
            rows.append(row)

    if gap_warnings:
        md += ['', f'⚠ {len(gap_warnings)} configs had no traffic for more than 5 s (machine or Docker paused); '
               'their times are invalid: ' + '; '.join(gap_warnings[:10])]
    with open(os.path.join(RESULTS, 'paper-comparison.csv'), 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    text = '\n'.join(md) + '\n'
    open(os.path.join(RESULTS, 'paper-comparison.md'), 'w').write(text)
    print(text)


if __name__ == '__main__':
    main()
