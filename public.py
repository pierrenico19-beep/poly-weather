"""Small HTTP client for public market and weather data."""

import gzip
import json
import time
import urllib.error
import urllib.parse
import urllib.request

GAMMA = "https://gamma-api.polymarket.com"
DATA = "https://data-api.polymarket.com/v2"
CLOB = "https://clob.polymarket.com"


def get(url, *, body=None, retry_rate_limit=True, before_read=None, **params):
    if params:
        url += "?" + urllib.parse.urlencode(params, doseq=True)
    if body is not None and url != CLOB + "/books":
        raise ValueError("Only the public read-only books endpoint accepts a body")
    req = urllib.request.Request(
        url,
        None if body is None else json.dumps(body).encode(),
        {
            "User-Agent": "poly-weather/1.0 (public research)",
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Accept-Encoding": "gzip",
        },
    )
    for attempt in range(3):
        if before_read is not None:
            before_read()
        try:
            with urllib.request.urlopen(req, timeout=18) as r:
                data = r.read()
                return json.loads(
                    gzip.decompress(data)
                    if r.headers.get("Content-Encoding") == "gzip"
                    else data
                )
        except (OSError, EOFError, ValueError) as exc:
            if attempt == 2 or (
                isinstance(exc, urllib.error.HTTPError)
                and exc.code < 500
                and exc.code != 408
                and (exc.code != 429 or not retry_rate_limit)
            ):
                raise
            time.sleep(2**attempt)
