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
