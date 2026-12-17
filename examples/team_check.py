"""Read-only, fixed-host, no-redirect test. Neither order contents nor request material are printed."""
import argparse
import datetime
import re
import secrets
import hashlib
import hmac
import http.client
import json
import os
import time
import urllib.parse

from transfer_signing import PATH as TRANSFER_PATH, signed_params

PRODUCTS = {"spot": "/api/v3/openOrders", "perpetual": "/fapi/v1/openOrders"}


def check(product, key, secret, symbol="BTCUSDT"):
    if not re.fullmatch(r"[A-Z0-9]{2,24}", symbol):
        raise ValueError("Invalid uppercase symbol")
    now = time.time_ns() // 1_000_000
    if product == "transfer":
        # Query a fresh, unused ID. Never send a write or print the response body.
        request_id = "check-" + secrets.token_hex(16)
        method, wire = signed_params(secret.encode(), request_id, now)
        if method != "GET":
            raise ValueError("Only GET is allowed")
        url = TRANSFER_PATH + "?" + wire.decode("ascii")
    else:
        query = urllib.parse.urlencode(dict(symbol=symbol, recvWindow=5000, timestamp=now))
        signature = hmac.new(secret.encode(), query.encode(), hashlib.sha256).hexdigest()
        url = PRODUCTS[product] + "?" + query + "&signature=" + signature
    client = http.client.HTTPSConnection("api.coinx.one", timeout=8)
    try:
        client.request("GET", url, headers={"X-MBX-APIKEY": key})
        response = client.getresponse()
        data = json.loads(response.read(4 * 1024 * 1024))
        if response.status == 200 and product == "transfer":
            if (isinstance(data, dict) and data.get("requestId") == request_id
                    and data.get("found") is False and data.get("state") == "unknown"):
                return True, response.status, "OK"
        elif response.status == 200 and isinstance(data, list):
            return True, response.status, "OK"
        code = data.get("code") if isinstance(data, dict) else None
        return False, response.status, code if type(code) is int else "unexpected-response"
    except (ValueError, OSError, http.client.HTTPException):
        return False, None, "request-failed"
    finally:
        client.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="COINX API read-only checks")
    parser.add_argument("--symbol", default="BTCUSDT", help="Uppercase symbol for openOrders")
    parser.add_argument("--check-transfer", action="store_true", help="Include signed lookup for an unused request ID")
    options = parser.parse_args()
    if not re.fullmatch(r"[A-Z0-9]{2,24}", options.symbol):
        parser.error("Invalid uppercase symbol")
    k, s = os.getenv("COINX_API_KEY"), os.getenv("COINX_API_SECRET")
    if not k or not s:
        raise SystemExit("Inject COINX_API_KEY and COINX_API_SECRET before starting.")
    success = True
    for name in list(PRODUCTS) + (["transfer"] if options.check_transfer else []):
        ok, status, result = check(name, k, s, options.symbol)
        success &= ok
        print(datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z"), name, status, result)
    raise SystemExit(0 if success else 1)
