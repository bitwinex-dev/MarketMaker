"""Offline COINX USDT transfer signing. No credentials are read, no network calls are made."""
import hashlib
import hmac
import re
import secrets
from decimal import Decimal

PATH = "/sapi/v1/asset/transfer"


def signed_params(secret: bytes, request_id: str, timestamp_ms: int, *,
                  direction: str | None = None, amount: str | None = None) -> tuple[str, bytes]:
    """Return method and final wire bytes. Supply both direction and amount for a POST, neither for a GET."""
    if not secret or not re.fullmatch(r"[A-Za-z0-9-]{16,64}", request_id):
        raise ValueError("A secret and a valid requestId are required")
    if type(timestamp_ms) is not int or timestamp_ms <= 0:
        raise ValueError("Supply the current UTC timestamp in milliseconds")
    if direction is None and amount is None:
        method, raw = "GET", ""
    else:
        if direction not in ("MAIN_UMFUTURE", "UMFUTURE_MAIN"):
            raise ValueError("Invalid USDT transfer direction")
        if (not isinstance(amount, str) or not re.fullmatch(r"[0-9]{1,12}(?:[.][0-9]{1,16})?", amount)
                or Decimal(amount) <= Decimal("0.000000000000001")):
            raise ValueError("Invalid USDT decimal string")
        method, raw = "POST", f"type={direction}&asset=USDT&amount={amount}&"
    raw += f"requestId={request_id}&timestamp={timestamp_ms}&recvWindow=5000"
    message = f"{method}\n{PATH}\n{raw}".encode("ascii")
    signature = hmac.new(secret, message, hashlib.sha256).hexdigest()
    return method, f"{raw}&signature={signature}".encode("ascii")


if __name__ == "__main__":
    # A synthetic test vector only. Persist your own unique ID before sending a new operation.
    demo = (secrets.token_bytes(32), "demo-transfer-0001")
    for ts, args in ((1700000000000, {"direction": "MAIN_UMFUTURE", "amount": "10.25"}), (1700000001000, {})):
        method, wire = signed_params(*demo, ts, **args)
        print(method, PATH, wire.split(b"&signature=")[0].decode("ascii"), "[signature omitted]")
