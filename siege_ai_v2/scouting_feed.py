"""Short-lived, paced public VPG reads for one scan.

Reuse a TLS connection while processing a batch. There is never a transaction
held over a request. Another worker's provider cooldown takes precedence.
"""
from datetime import timezone
from email.utils import parsedate_to_datetime
import http.client
import json
import time
import urllib.request


def cooling(db):
    return db is not None and bool(db.execute(
        "SELECT 1 FROM vpg_cooldown WHERE id=1 AND retry_after>?", (time.time(),)
    ).fetchone())


def retry_after(db, headers):
    if db is None:
        return
    value = (headers or {}).get("Retry-After", "").strip()
    now = time.time()
    try:
        if value.isdigit():
            until = now + int(value)
        else:
            date = parsedate_to_datetime(value)
            until = (date if date.tzinfo else date.replace(tzinfo=timezone.utc)).timestamp()
    except (TypeError, ValueError, OverflowError, OSError):
        until = now + 900
    with db:
        db.execute("""INSERT INTO vpg_cooldown VALUES(1,?)
            ON CONFLICT(id) DO UPDATE SET retry_after=max(retry_after,excluded.retry_after)""",
            (max(until, now+60),))


class Session:
    def __init__(self, db, headers, fallback, *, interval=.25, timeout=10):
        self.db = db
        self.headers = headers
        self.interval = interval
        self.timeout = timeout
        self.ready = 0.
        self.client = None
        self.fallback = fallback
        # Honour system proxies through the original urllib transport.
        self.proxy = bool(urllib.request.getproxies().get("https"))

    def close(self):
        if self.client is not None:
            self.client.close()
            self.client = None

    def __call__(self, path):
        if cooling(self.db):
            return None
        wait = self.ready-time.monotonic()
        if wait > 0:
            time.sleep(wait)
            if cooling(self.db):
                return None
        self.ready = time.monotonic()+self.interval
        if self.proxy:
            return self.fallback(path, timeout=self.timeout, conn=self.db)
        # A load balancer may retire an idle socket between result pages. One
        # reconnect is safe for a GET. Never retry a provider refusal here.
        for attempt in range(2):
            reused = self.client is not None
            try:
                if not reused:
                    self.client = http.client.HTTPSConnection("api.virtualprogaming.com", timeout=self.timeout)
                self.client.request("GET", "/public/"+path.lstrip("/"), headers=self.headers)
                with self.client.getresponse() as response:
                    if response.status in (429, 503):
                        retry_after(self.db, response.headers)
                    if response.status != 200:
                        self.close()
                        return None
                    data = response.read()
                return json.loads(data)
            except (OSError, http.client.HTTPException):
                self.close()
                if not reused or attempt or cooling(self.db):
                    return None
            except ValueError:
                self.close()
                return None
