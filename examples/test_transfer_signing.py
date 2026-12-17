import hashlib
import hmac
import secrets
import unittest
from decimal import Decimal

from transfer_signing import signed_params


class SigningTests(unittest.TestCase):
    args = (secrets.token_bytes(32), "demo-transfer-0001", 1700000000000)
    common = b"requestId=demo-transfer-0001&timestamp=1700000000000&recvWindow=5000"

    def test_method_path_and_raw_bytes_are_bound(self):
        for direction in (None, "MAIN_UMFUTURE", "UMFUTURE_MAIN"):
            kwargs = {"direction": direction, "amount": "10.25"} if direction else {}
            method, wire = signed_params(*self.args, **kwargs)
            expected_method = "POST" if direction else "GET"
            expected = (f"type={direction}&asset=USDT&amount=10.25&".encode() if direction else b"") + self.common
            mac = hmac.new(self.args[0], expected_method.encode() + b"\n/sapi/v1/asset/transfer\n" + expected,
                           hashlib.sha256).hexdigest().encode()
            self.assertEqual(method, expected_method)
            self.assertTrue(hmac.compare_digest(wire, expected + b"&signature=" + mac))

    def test_exact_decimal_strings(self):
        for amount in (str(Decimal("0.1") + Decimal("0.2")), "0.0000000000000011", "999999999999.9999999999999999"):
            _, wire = signed_params(*self.args, direction="UMFUTURE_MAIN", amount=amount)
            self.assertTrue(f"&amount={amount}&".encode() in wire)

    def test_invalid_payload_cannot_be_signed(self):
        for amount in ("0", "-1", "1e2", 1, "1000000000000", "0.000000000000001", "1.00000000000000001", "1&asset=BTC", None):
            with self.assertRaises(ValueError):
                signed_params(*self.args, direction="UMFUTURE_MAIN", amount=amount)
        with self.assertRaises(ValueError):
            signed_params(*self.args, amount="1")
        with self.assertRaises(ValueError):
            signed_params(self.args[0], "demo-transfer-0001&asset=BTC", self.args[2])
