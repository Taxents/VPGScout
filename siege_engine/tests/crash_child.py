"""Crash injection is only callable on the temporary copy created by test_recovery."""
from contextlib import closing
import os
from pathlib import Path
import sys
import tempfile

import numpy as np

from siege_ai_v2.queue_lease import worker_lock
from siege_engine import jobs
from siege_engine.publication import Decision, decide, read_state
from siege_engine.store import connect

STOP = 73


def crash_job(folder, capability, stage, number, mid, uid):
    folder = Path(folder).resolve(strict=True)
    if (folder.parent != Path(tempfile.gettempdir()).resolve() or not folder.name.startswith("studio-crash-")
            or (folder / "test-only").read_text() != capability):
        raise ValueError("This utility requires a temporary crash test")
    db = folder / "test.sqlite"
    if db.is_symlink() or db.resolve().parent != folder:
        raise ValueError("Not a scratch library")
    with worker_lock(db) as owner, closing(connect(db)) as c:
        if not owner:
            raise RuntimeError("The test did not acquire the database permit")
        job = jobs.claim(c, owner, selected=number)
        job.progress(c, 15, stage)
        if stage == "decode":
            from siege_engine.vision.decoder import frames, inspect
            for f in frames(inspect(folder / "test.mp4"), backend="av", threads=1):
                if f.tick == 8:
                    os._exit(STOP)
        elif stage == "solve":
            from siege_engine.tracking.solver import solve
            from siege_engine.vision.observations import Observations
            o = Observations.empty(mid, 64, (1,30), origin_pts=0, clock="test")
            o.live[:] = True
            o.pts[:] = np.arange(len(o.pts))
            calls = 0

            def checkpoint():
                nonlocal calls
                calls += 1
                if calls == 3:
                    os._exit(STOP)

            solve(o, pulse=checkpoint)
        elif stage == "commit":
            def abort(tx):
                job.finish(tx, "PUBLISHED", "uncommitted")
                if not tx.in_transaction:
                    raise RuntimeError("Crash missed the transaction")
                os._exit(STOP)
            rev = c.execute("SELECT revision_sha FROM video_active WHERE match_id=?", (mid,)).fetchone()[0]
            prev, held = read_state(c, mid, uid)
            decide(c, Decision(mid, uid, rev, prev, not held), before_commit=abort)
        raise RuntimeError(f"No crash during {stage}")


if __name__ == "__main__":
    crash_job(*sys.argv[1:4], *map(int, sys.argv[4:]))
