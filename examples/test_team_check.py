import unittest
from unittest.mock import patch
from team_check import check, PRODUCTS


class CheckTests(unittest.TestCase):
    @patch("team_check.http.client.HTTPSConnection")
    def test_get_only_and_no_order_disclosure(self, conn):
        client = conn.return_value
        result = client.getresponse.return_value
        result.status = 200
        result.read.return_value = b'[{"id":"private"}]'
        for product, path in PRODUCTS.items():
            self.assertEqual(check(product, "x", "y"), (True, 200, "OK"))
            self.assertEqual(client.request.call_args.args[0], "GET")
            self.assertEqual(client.request.call_args.args[1].split("?")[0], path)
            conn.assert_called_with("api.coinx.one", timeout=8)

    @patch("team_check.http.client.HTTPSConnection")
    def test_fail_closed_and_no_redirect(self, conn):
        client = conn.return_value
        result = client.getresponse.return_value
        result.status = 302
        result.read.return_value = b'{}'
        self.assertFalse(check("spot", "x", "y")[0])
        client.request.assert_called_once()
        result.status = 401
        result.read.return_value = b'{"code":-2015,"msg":"sensitive"}'
        self.assertEqual(check("perpetual", "x", "y"), (False, 401, -2015))
        result.read.return_value = b'invalid'
        self.assertFalse(check("spot", "x", "y")[0])

    @patch("team_check.http.client.HTTPSConnection")
    def test_selected_market_and_optional_read_only_lookup(self, conn):
        import json
        from urllib.parse import parse_qs, urlsplit
        client = conn.return_value
        response = client.getresponse.return_value
        response.status = 200
        response.read.return_value = b"[]"
        for product in PRODUCTS:
            self.assertTrue(check(product, "x", "y", "XRPUSDT")[0])
            self.assertIn("symbol=XRPUSDT&", client.request.call_args.args[1])
        with self.assertRaises(ValueError):
            check("spot", "x", "y", "XRPUSDT&uid=9")
        self.assertFalse(check("transfer", "x", "y")[0])

        def unused(_):
            method, url = client.request.call_args.args
            self.assertEqual(method, "GET")
            self.assertEqual(urlsplit(url).path, "/sapi/v1/asset/transfer")
            q = parse_qs(urlsplit(url).query)
            self.assertEqual(set(q), {"requestId", "timestamp", "recvWindow", "signature"})
            return json.dumps({"state":"unknown", "requestId":q["requestId"][0], "found":False}).encode()

        response.read.side_effect = unused
        self.assertEqual(check("transfer", "x", "y"), (True, 200, "OK"))
