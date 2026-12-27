"""Dellivery sandbox adapter. Rate limits are shared by all callers for each key."""
import collections
import datetime as dt
import email.utils
import hashlib
import json
import os
import random
import threading
import time
import urllib.error
import urllib.parse
import urllib.request


class TmsError(Exception):
    def __init__(self, status):
        super().__init__(f"TMS request failed ({status})")
        self.status = status


class TMS:
    _lock = threading.Lock()
    _windows = {}
    def __init__(self, key):
        self.key = key
        self.scope = hashlib.sha256(key.encode()).hexdigest()
        self.base = os.getenv("TMS_BASE_URL", "https://d2fx6o52qv8n2b.cloudfront.net").rstrip("/")

    def _reserve(self, deadline):
        while True:
            with self._lock:
                window = self._windows.setdefault(self.scope, collections.deque())
                now = time.monotonic()
                while window and now - window[0] >= 60:
                    window.popleft()
                if len(window) < 30:
                    window.append(now)
                    return
                delay = 60 - (now - window[0]) + .02
            if time.monotonic() + delay > deadline:
                raise TmsError(429)
            time.sleep(delay)

    def request(self, path, body=None, operation=None):
        headers = {"Authorization": "Bearer " + self.key, "Accept": "application/json"}
        if body is not None:
            if not operation:
                raise ValueError("A TMS write requires a stable operation ID")
            headers.update({"Content-Type": "application/json", "Idempotency-Key": operation})
        payload = json.dumps(body).encode() if body is not None else None
        start = time.monotonic()
        for attempt in range(5):
            self._reserve(start + 22)
            retry_after = 0
            try:
                req = urllib.request.Request(self.base + path, payload, headers)
                with urllib.request.urlopen(req, timeout=4) as response:
                    raw = response.read()
                    return json.loads(raw) if raw else {}
            except urllib.error.HTTPError as exc:
                status = exc.code
                if status not in (408, 429) and status < 500:
                    raise TmsError(status) from None
                header = exc.headers.get("Retry-After", "")
                try:
                    retry_after = float(header)
                except ValueError:
                    try:
                        retry_after = (email.utils.parsedate_to_datetime(header)
                                       - dt.datetime.now(dt.timezone.utc)).total_seconds()
                    except (TypeError, ValueError):
                        pass
            except (OSError, ValueError):
                status = 503
            delay = max(retry_after, .2 * 2 ** attempt + random.random() * .15)
            if attempt == 4 or time.monotonic() + delay > start + 22:
                raise TmsError(status)
            time.sleep(delay)

    def lookup(self, awb):
        result = self.request("/v1/ndr?" + urllib.parse.urlencode({"awb": awb}))
        return next((event for event in result["data"] if event["awb"] == awb), None)

    def page(self, page):
        return self.request("/v1/ndr?" + urllib.parse.urlencode(
            {"status": "open", "page": page, "per_page": 50}))

    def shipment(self, awb):
        return self.request("/v1/shipments/" + urllib.parse.quote(awb, safe=""))

    def pincode(self, value):
        result = self.request("/v1/pincodes/" + value)
        return result.get("valid") is True and result.get("serviceable") is True

    def write(self, awb, action, payload, operation):
        return self.request("/v1/shipments/" + urllib.parse.quote(awb, safe="") + "/" + action,
                            payload, operation)
