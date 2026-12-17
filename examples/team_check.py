"""Read-only, fixed-host, no-redirect test. Neither order contents nor request material are printed."""
import datetime
import hashlib
import hmac
import http.client
import json
import os
import time
import urllib.parse

PRODUCTS = {"spot": "/api/v3/openOrders", "perpetual": "/fapi/v1/openOrders"}


def check(product, key, secret):
    path = PRODUCTS[product]
    query = urllib.parse.urlencode(dict(symbol="BTCUSDT", recvWindow=5000, timestamp=time.time_ns() // 1_000_000))
    signature = hmac.new(secret.encode(), query.encode(), hashlib.sha256).hexdigest()
    client = http.client.HTTPSConnection("api.coinx.one", timeout=8)
    try:
        client.request("GET", path + "?" + query + "&signature=" + signature, headers={"X-MBX-APIKEY": key})
        response = client.getresponse()
        data = json.loads(response.read(4 * 1024 * 1024))
        if response.status == 200 and isinstance(data, list):
            return True, response.status, "OK"
        code = data.get("code") if isinstance(data, dict) else None
        return False, response.status, code if type(code) is int else "unexpected-response"
    except (ValueError, OSError, http.client.HTTPException):
        return False, None, "request-failed"
    finally:
        client.close()


if __name__ == "__main__":
    k, s = os.getenv("COINX_API_KEY"), os.getenv("COINX_API_SECRET")
    if not k or not s:
        raise SystemExit("Inject COINX_API_KEY and COINX_API_SECRET before starting.")
    success = True
    for name in PRODUCTS:
        ok, status, result = check(name, k, s)
        success &= ok
        print(datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z"), name, status, result)
    raise SystemExit(0 if success else 1)
