"""Offline checks for the examples and the synthetic vectors in the guides."""
import hashlib
import hmac
import json
import re
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from depth_stream import apply
from observe import depth_sample, get, percentile, window

ROOT = Path(__file__).resolve().parents[1]


class ReportTests(unittest.TestCase):
    def test_window_exact_sum_and_boundaries(self):
        first = dict(id=9007199254740993, time=1000, qty='0.00003', quoteQty='1.1234567890123456789')
        second = dict(id=9007199254740994, time=1999, qty='0.00002', quoteQty='2.9')
        rows = [second, first, first, dict(first, id=3, time=999), dict(second, id=4, time=2000)]
        result = window(rows, 2000, duration=1000, cap=5)
        self.assertEqual((result['observed_count'], result['BTC'], result['USDT']),
                         (2, '0.00005', '4.0234567890123456789'))
        self.assertFalse(result['possibly_truncated'])

    def test_conflicting_trades_fail(self):
        trade = dict(id=1, time=2000, qty='1', quoteQty='100')
        with self.assertRaises(ValueError):
            window([trade, dict(trade, qty='2')], 3000)

    def test_stale_and_capped(self):
        trade = dict(id=1, time=1000, qty='1', quoteQty='100')
        self.assertTrue(window([trade], 2000, duration=1000, cap=1)['possibly_truncated'])
        stale = window([trade], 1_000_000, cap=1)
        self.assertEqual(stale['observed_count'], 0)
        self.assertFalse(stale['possibly_truncated'])
        self.assertEqual(stale['last_returned_trade'], '1970-01-01T00:00:01Z')
        self.assertIsNone(window([], 1_000_000)['last_returned_trade'])

    def test_percentiles(self):
        self.assertEqual(percentile(range(20, 0, -1), 95), 19)
        self.assertEqual(percentile([40, 30, 20, 10], 50), 20)
        self.assertIsNone(percentile([], 50))

    @patch('observe.subprocess.run')
    def test_get_has_no_external_or_authenticated_target(self, run):
        for url in ('https://not.coinx.one/', 'http://coinx.one/', 'https://demo@api.coinx.one/'):
            with self.assertRaises(ValueError):
                get(url)
        run.assert_not_called()
        run.return_value.stdout = b'{"amount":0.002}\n0.0999'
        self.assertEqual(get('https://api.coinx.one/mmapi/v1/time'), ({'amount': Decimal('0.002')}, 99))


class DepthTests(unittest.TestCase):
    def setUp(self):
        self.snap = dict(symbol='btcusdt', lastUpdateId=5, bids=[['99', '1'], ['98', '2']], asks=[['100', '1']])
        self.book = [{Decimal(p): Decimal(q) for p, q in self.snap[k]} for k in ('bids', 'asks')]
        self.event = dict(e='depthUpdate', s='BTCUSDT', U=6, u=8, b=[['99', '0'], ['98', '3']], a=[])

    def test_snapshot(self):
        self.assertEqual(depth_sample(self.snap, 'btcusdt'), 5)
        for invalid in (dict(lastUpdateId=True), dict(lastUpdateId=-1), dict(symbol='ethusdt'),
                        dict(asks=[]), dict(asks=[['99', '1']]), dict(bids=[['98']]),
                        dict(asks=[['100', '0']]), dict(asks=[['100', 'Infinity']]),
                        dict(bids=[['97', '1'], ['98', '1']])):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                depth_sample({**self.snap, **invalid}, 'btcusdt')

    def test_absolute_sizes_delete_and_duplicate(self):
        self.assertEqual(apply(self.book, 5, self.event, 'btcusdt'), 8)
        self.assertEqual(self.book[0], {Decimal('98'): Decimal('3')})
        duplicate = dict(self.event, b=[['98', '5']])
        self.assertEqual(apply(self.book, 8, duplicate, 'btcusdt'), 8)
        self.assertEqual(self.book[0][Decimal('98')], Decimal('3'))

    def test_bad_update_never_leaves_partial_book(self):
        initial = [side.copy() for side in self.book]
        for invalid in (dict(e='resync'), dict(U=7), dict(s='ethusdt'), dict(U=False),
                        dict(U=9, u=8), dict(u=-1), dict(a=[['98', '1']]), dict(a=[['100', '0']]),
                        dict(a=[['100', '-1']]), dict(a=[['100', 'NaN']])):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                apply(self.book, 5, {**self.event, **invalid}, 'btcusdt')
            self.assertEqual(self.book, initial)


class DocumentationTests(unittest.TestCase):
    def test_classic_signature(self):
        guide = (ROOT / 'docs/spot.md').read_text(encoding='utf-8')
        fields = dict(symbol='btcusdt', page='1', pageSize='200', api_key='demo', time='1700000000000')
        plain = ''.join(k + fields[k] for k in sorted(fields)) + 'demo-only'
        self.assertIn(plain, guide)
        self.assertIn(hashlib.md5(plain.encode(), usedforsecurity=False).hexdigest(), guide)

    def test_futures_signature(self):
        guide = (ROOT / 'docs/perpetual.md').read_text(encoding='utf-8')
        query = 'symbol=BTCUSDT&recvWindow=5000&timestamp=1700000000000'
        self.assertIn(query, guide)
        self.assertIn(hmac.digest(b'demo-only', query.encode(), 'sha256').hex(), guide)

    def test_batch_fixture_is_mixed_and_preserves_id(self):
        guide = (ROOT / 'docs/perpetual.md').read_text(encoding='utf-8')
        batch, = [json.loads(s) for s in re.findall(r'```json\n(\[.*?\])\n```', guide, re.S)]
        self.assertEqual(batch[0]['orderId'], 3456789012345678901)
        self.assertEqual(batch[1]['code'], -4116)
        self.assertNotIn('orderId', batch[1])

    def test_public_snapshots_and_doc_examples(self):
        for p in (ROOT / 'data').glob('*.json'):
            json.loads(p.read_text(encoding='utf-8'))
        for p in ROOT.rglob('*.md'):
            text = p.read_text(encoding='utf-8')
            for block in re.findall(r'```json\n(.*?)\n```', text, re.S):
                json.loads(block)
            for link in re.findall(r'\]\(([^)]+)\)', text):
                if not link.startswith(('https://', '#')):
                    self.assertTrue((p.parent / link.split('#')[0]).is_file(), (p, link))


if __name__ == '__main__':
    unittest.main()
