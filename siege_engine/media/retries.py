"""Persist bounded retries for derived media. Caller owns the video permit."""
import time

from ..store import table

TABLE = "studio_media_retries"
SCHEMA = """CREATE TABLE IF NOT EXISTS studio_media_retries(
    kind TEXT NOT NULL, item TEXT NOT NULL, attempts INTEGER NOT NULL,
    reason TEXT NOT NULL, retry_utc INTEGER NOT NULL,
    PRIMARY KEY(kind,item)) WITHOUT ROWID"""


def install(c):
    # Early v3 rehearsals predate this optional table. Do not migrate a
    # standby connection. The working process installs it under its permit.
    if not table(c, TABLE):
        if c.in_transaction:
            raise RuntimeError("Cannot install media queue in a read snapshot")
        c.execute(SCHEMA)


def defer(c, kind, key, reason, *, minimum=300):
    if not c.in_transaction:
        raise RuntimeError("Retry must commit with its job")
    row = c.execute("SELECT attempts FROM studio_media_retries WHERE kind=? AND item=?",
                    (kind, key)).fetchone()
    attempt = min(16, 1 + (row[0] if row else 0))
    delay = min(86400, minimum * 2**(attempt-1))
    c.execute("""INSERT INTO studio_media_retries VALUES(?,?,?,?,?)
        ON CONFLICT(kind,item) DO UPDATE SET attempts=excluded.attempts,
        reason=excluded.reason,retry_utc=excluded.retry_utc""",
        (kind, key, attempt, reason, int(time.time()) + delay))


def clear(c, kind, key):
    c.execute("DELETE FROM studio_media_retries WHERE kind=? AND item=?", (kind, key))
