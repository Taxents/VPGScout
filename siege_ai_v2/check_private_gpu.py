"""Exercise private CUDA checkpoint recovery using the local ACG–DP goal sequence."""
import json
import re
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from . import private_import as imp
from .baseline import LAB, ROOT, save
from .camera_resume import CHUNK


def main():
    if imp.is_fc27_running():
        raise RuntimeError("Gaming guard active")
    clip = ROOT / 'ACG-DP video clips' / '03-winning-goal-test.mp4'
    key, _ = imp.identify(str(clip))
    original = imp.progress
    interrupted = []

    def pause(stage, pct, msg):
        original(stage, pct, msg)
        match = re.search(r': (\d+)/(\d+) frames', msg)
        if stage == 'STAGE_1_2' and match and int(match[1]) >= CHUNK:
            interrupted.append(int(match[1]))
            raise InterruptedError

    LAB.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=LAB) as tmp:
        root = Path(tmp)
        args = root, str(clip), 'ACG PCS', 'DP ESPORT', 'Retry'
        with patch.object(imp, 'progress', pause):
            rid, state = imp.ingest(*args)
        cache = root / '.private' / key / 'detector-cache.sqlite'
        assert interrupted and state == 'saved' and cache.is_file() and not (root / rid).exists()
        with closing(sqlite3.connect(cache)) as c:
            assert c.execute('SELECT first_frame FROM vod_camera_chunks').fetchall() == [(0,)]
        assert imp.ingest(*args) == (rid, 'ready')
        report = root / rid / 'match_analysis.json'
        data = json.loads(report.read_text(encoding='utf8'))
        metrics = data['coverage']['camera_checkpoints']
        assert metrics['restored'] == CHUNK and not cache.exists()
        assert data['scope'] == 'private' and not data['coverage']['named_tracks']
        stamp = report.stat().st_mtime_ns
        assert imp.ingest(*args) == (rid, 'ready') and report.stat().st_mtime_ns == stamp
        audit = data['possession']['control_diagnostics']
        assert sum(audit['samples'].values()) == len(data['frames'])
        assert sum(audit['contacts'].values()) == sum(
            v for k,v in audit['samples'].items() if k.endswith('_contact'))
        coverage = data['coverage']['reconstruction']
        assert coverage['live_samples'] == sum(f['vis'] for f in data['frames'])
        assert not coverage['duplicate_track_samples']
        result = dict(control=audit, reconstruction=coverage, key=key, samples=len(data['frames']), interrupted=interrupted,
                      checkpoints=metrics, idempotent=True, scope=data['scope'])
    save(LAB / 'private-retry-check.json', result)
    print(result)


if __name__ == '__main__':
    main()
