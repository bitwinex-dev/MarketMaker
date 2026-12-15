"""Public BTC depth only. Python 3.10+, websockets 15.x. No credentials."""
import asyncio
import json
from decimal import Decimal
from time import monotonic
from urllib.request import getproxies, proxy_bypass

from websockets.asyncio.client import connect
from observe import DEPTH, depth_sample, get


def apply(book, last, event, symbol):
    if event.get('e') == 'resync':
        raise ValueError('resync requested')
    if event.get('e') != 'depthUpdate' or not isinstance(event.get('s'), str) or event['s'].lower() != symbol:
        raise ValueError('wrong event or symbol')
    if any(type(event.get(k)) is not int or event[k] < 0 for k in ('U', 'u')) or event['u'] < event['U']:
        raise ValueError('invalid sequence')
    if event['u'] <= last:
        return last
    if event['U'] != last + 1:
        raise ValueError('gap: discard this book and subscribe again')
    updated = [side.copy() for side in book]
    for side, updates in zip(updated, [event['b'], event['a']]):
        if not isinstance(updates, list):
            raise ValueError('invalid changes')
        for row in updates:
            if not isinstance(row, list) or len(row) != 2 or not all(type(x) in (str, Decimal, int) for x in row):
                raise ValueError('expected price and quantity')
            price, qty = map(Decimal, row)
            if not price.is_finite() or not qty.is_finite() or price <= 0 or qty < 0:
                raise ValueError('invalid level')
            if qty == 0:
                side.pop(price, None)
            else:
                side[price] = qty
    if not all(updated) or max(updated[0]) >= min(updated[1]):
        raise ValueError('book exhausted or crossed: resync')
    book[:] = updated
    return event['u']


async def run(product, prefix, symbol):
    # Prefer the configured HTTPS proxy when both HTTP and SOCKS are advertised.
    proxies = getproxies()
    proxy = None if proxy_bypass('ws.coinx.one') else proxies.get('wss') or proxies.get('https') or True
    async with connect(f'wss://ws.coinx.one/{prefix}/v1/ws', proxy=proxy, open_timeout=12, close_timeout=3) as ws:
        await ws.send(json.dumps({'method': 'SUBSCRIBE', 'params': [symbol + '@depth'], 'id': 1}))
        ack = json.loads(await asyncio.wait_for(ws.recv(), 10))
        if ack.get('id') != 1 or 'result' not in ack or ack['result'] is not None:
            raise ValueError('subscription not acknowledged')
        # websockets buffers messages while the snapshot request runs.
        snap, _ = await asyncio.to_thread(get, DEPTH[product].replace('limit=5', 'limit=100'))
        last = depth_sample(snap, symbol)
        book = [{Decimal(p): Decimal(q) for p, q in snap[key]} for key in ('bids', 'asks')]
        end = monotonic() + 60
        updates = 0
        while (remaining := end - monotonic()) > 0:
            try:
                data = await asyncio.wait_for(ws.recv(), remaining)
            except asyncio.TimeoutError:
                break
            sequence = apply(book, last, json.loads(data, parse_float=Decimal), symbol)
            updates += int(sequence > last)
            last = sequence
        print(product, 'ack=true seconds=60 updates=', updates, 'last_sequence=', last)
        if not updates:
            raise RuntimeError('no new depth updates observed')


async def main():
    await asyncio.gather(run('spot', 'smd', 'btcusdt'), run('perpetual', 'fmd', 'e_btcusdt'))


if __name__ == '__main__':
    asyncio.run(main())
