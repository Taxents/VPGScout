"""Exercise process lifetime, revocation and restart against a disposable queue."""
from contextlib import closing
from pathlib import Path
import sqlite3,subprocess,sys,tempfile
from unittest import TestCase
from .queue_lease import Lease,worker_lock,recover_interrupted,LostLease
from .auto_queue import ensure_auto_queue_schema


class WorkerRestart(TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.db=self.root/'queue.sqlite'
        self.c=sqlite3.connect(self.db)
        self.addCleanup(self.c.close)
        ensure_auto_queue_schema(self.c)
        self.c.execute("INSERT INTO vod_processing_queue(match_id,home_team,away_team) VALUES(15,'H','A')")
        self.c.commit()

    def claim(self,lock):
        job=Lease(15,self.root)
        with self.c:
            self.c.execute('BEGIN IMMEDIATE')
            job.claim(self.c,lock)
        return job

    def recover(self,lock):
        with self.c:
            self.c.execute('BEGIN IMMEDIATE')
            return recover_interrupted(self.c,lock)

    def test_lock_or_foreign_generation(self):
        with worker_lock(self.db) as lock:
            job=self.claim(lock)
            with worker_lock(self.db) as other:self.assertIsNone(other)
            job.update(self.c,progress_pct=45)
        with worker_lock(self.root/'foreign.sqlite') as wrong:
            self.assertEqual(self.recover(wrong),0)
        with worker_lock(self.db) as lock:
            self.assertEqual(self.recover(lock),1)
            self.assertEqual(self.recover(lock),0)
            replacement=self.claim(lock)
            with self.assertRaises(LostLease):job.update(self.c,progress_pct=100)
            replacement.update(self.c,status='REVIEW')
            self.assertEqual(self.c.execute('SELECT count(*) FROM vod_worker_owners').fetchone()[0],0)

    def test_legacy_and_skip(self):
        job=self.claim(None)
        with worker_lock(self.db) as lock:
            self.assertEqual(self.recover(lock),0)
            job.update(self.c,status='QUEUED')
            self.claim(lock)
            with self.c:self.c.execute("UPDATE vod_processing_queue SET status='SKIPPED_USER'")
        with worker_lock(self.db) as lock:self.assertEqual(self.recover(lock),0)
        self.assertEqual(self.c.execute('SELECT status FROM vod_processing_queue').fetchone()[0],'SKIPPED_USER')

    def test_child_exit_releases_lock(self):
        cmd="""from siege_ai_v2.queue_lease import Lease,worker_lock
import os,sqlite3,sys
from pathlib import Path
p=Path(sys.argv[1])
with worker_lock(p) as lock:
 c=sqlite3.connect(p)
 c.execute('BEGIN IMMEDIATE')
 job=Lease(15,p.parent)
 job.claim(c,lock)
 c.commit()
 print('claimed',flush=True)
 if sys.stdin.readline().strip()=='exit':os._exit(23)
"""
        with subprocess.Popen([sys.executable,'-c',cmd,str(self.db)],stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE,text=True) as child:
            try:
                self.assertEqual(child.stdout.readline().strip(),'claimed')
                with worker_lock(self.db) as second:self.assertIsNone(second)
            finally:child.communicate('exit\n',timeout=15)
            self.assertEqual(child.returncode,23)
        with worker_lock(self.db) as lock:
            self.assertEqual(self.recover(lock),1)
            self.assertEqual(self.c.execute('SELECT status,progress_pct FROM vod_processing_queue').fetchone(),('QUEUED',0))

