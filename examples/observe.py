"""Read public BTC rules, depth and recent trades only. Python 3.10+, curl."""
import argparse
import json
import math
import subprocess
import time
from datetime import datetime, timezone
from decimal import Decimal, getcontext
from urllib.parse import urlparse

getcontext().prec = 80
BASE = 'https://api.coinx.one'
DEPTH = {'spot': 'https://coinx.one/smd/v1/depth?symbol=btcusdt&limit=5',
         'perpetual': 'https://coinx.one/fmd/v1/depth?symbol=e_btcusdt&limit=5'}
API = {'spot': BASE + '/api/v3', 'perpetual': BASE + '/fapi/v1'}


def utc(ms):
    return datetime.fromtimestamp(ms // 1000, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def get(url):
    if urlparse(url).netloc not in {'coinx.one', 'api.coinx.one'} or not url.startswith('https://'):
        raise ValueError('unexpected host')
    # Ignore .curlrc, never follow redirects, never send credentials.
    p = subprocess.run(['curl', '-q', '-fsS', '--max-time', '10', '--write-out', '\n%{time_total}',
                        url], capture_output=True, check=True, timeout=12)
    body, seconds = p.stdout.rsplit(b'\n', 1)
    return json.loads(body, parse_float=Decimal), int(Decimal(seconds.decode('ascii')) * 1000)


def percentile(seq, pct):
    return sorted(seq)[math.ceil(len(seq) * pct / 100) - 1] if seq else None


def window(rows, end, duration=900_000, cap=1000):
    start = end - duration
    unique = {}
    for r in rows:
        key = str(r['id'])
        if key in unique and unique[key] != r:
            raise ValueError('conflicting trade ID')
        unique[key] = r
    ordered = sorted(unique.values(), key=lambda r: r['time'])
    selected = [r for r in ordered if start <= r['time'] < end]
    result = {'start': utc(start), 'end_exclusive': utc(end), 'rows': len(rows),
              'last_returned_trade': utc(ordered[-1]['time']) if ordered else None,
              'possibly_truncated': len(rows) >= cap and ordered[0]['time'] >= start,
              'observed_count': len(selected)}
    for field, name in [('qty', 'BTC'), ('quoteQty', 'USDT')]:
        result[name] = format(sum((Decimal(r[field]) for r in selected), Decimal(0)), 'f')
    return result


def depth_sample(book, expected):
    seq = book['lastUpdateId']
    if book['symbol'] != expected or type(seq) is not int or seq < 0:
        raise ValueError('wrong book or sequence')
    best = []
    for key in ('bids', 'asks'):
        levels = book[key]
        if not isinstance(levels, list) or not levels:
            raise ValueError('missing side')
        previous = None
        for row in levels:
            if not isinstance(row, list) or len(row) != 2 or not all(isinstance(x, str) for x in row):
                raise ValueError('expected price and quantity strings')
            price, qty = map(Decimal, row)
            if not all(x.is_finite() and x > 0 for x in (price, qty)):
                raise ValueError('invalid level')
            if previous is None:
                best.append(price)
            elif (price >= previous if key == 'bids' else price <= previous):
                raise ValueError('unsorted or duplicate price')
            previous = price
    if best[0] >= best[1]:
        raise ValueError('crossed book')
    return seq


def main(n):
    result = {'samples_per_market': n, 'gateway_time': utc(get(BASE + '/mmapi/v1/time')[0]['serverTime'])}
    for product, base in API.items():
        info, _ = get(base + '/exchangeInfo')
        btc = next(x for x in info['symbols'] if x['symbol'] == 'BTCUSDT')
        result[product] = {'trading': sorted(x['symbol'] for x in info['symbols'] if x['status'] == 'TRADING'),
                           'btc_rules': {k: btc[k] for k in ('status', 'contractSize', 'filters') if k in btc}}
    times = {p: [] for p in API}
    seq = {p: [] for p in API}
    result['sample_start'] = utc(time.time_ns() // 1_000_000)
    for i in range(n):
        for product, url in DEPTH.items():
            try:
                book, ms = get(url)
                seq[product].append(depth_sample(book, 'btcusdt' if product == 'spot' else 'e_btcusdt'))
                times[product].append(ms)
            except (subprocess.SubprocessError, ValueError, KeyError, IndexError, TypeError, ArithmeticError):
                continue
        if i + 1 < n:
            time.sleep(1)
    result['sample_end'] = utc(time.time_ns() // 1_000_000)
    # Same UTC cutoff for both markets. Drop the last incomplete minute.
    end = get(BASE + '/api/v3/time')[0]['serverTime'] // 60_000 * 60_000
    for product, base in API.items():
        t = times[product]
        result[product]['depth'] = dict(valid=len(t), invalid_or_failed=n-len(t),
                                         distinct_sequences=len(set(seq[product])),
                                         p50_ms=percentile(t, 50), p95_ms=percentile(t, 95))
        result[product]['trades'] = window(get(base + '/trades?symbol=BTCUSDT&limit=1000')[0], end)
    print(json.dumps(result, indent=2, ensure_ascii=False, default=str))
    if any(len(t) != n for t in times.values()) or any(result[p]['trades']['possibly_truncated'] for p in API):
        raise SystemExit('Missing or partial results. Do not present these as complete samples.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--samples', type=int, default=3, choices=range(1, 31))
    main(parser.parse_args().samples)
