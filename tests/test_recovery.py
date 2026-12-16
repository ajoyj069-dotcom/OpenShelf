import json
import unittest

import app.main as m


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        import tempfile, shutil
        self.data_dir = tempfile.mkdtemp()
        self._backup = (m.DATA, m.DOWNLOADS, m.DB)
        m.DATA = m.DATA.__class__(self.data_dir)
        m.DOWNLOADS = m.DATA / "downloads"
        m.DB = m.DATA / "test.sqlite3"
        self._cleanup = shutil.rmtree

    def tearDown(self):
        m.DATA, m.DOWNLOADS, m.DB = self._backup
        self._cleanup(self.data_dir, ignore_errors=True)

    def _insert(self, job_id, status):
        c = m.connect()
        c.execute("INSERT INTO jobs(id,url,urls,status,progress_total) VALUES(?,?,?,?,1)",
                  (job_id, "https://www.instagram.com/x/", json.dumps(["https://www.instagram.com/x/"]), status))
        c.commit(); c.close()

    def _status(self, job_id):
        c = m.connect()
        row = c.execute("SELECT status, message FROM jobs WHERE id=?", (job_id,)).fetchone()
        c.close()
        return row["status"], row["message"]

    def test_stale_running_requeued(self):
        self._insert("stale1", "running")
        self._insert("stale2", "claimed")
        self._insert("stale3", "canceling")
        self._insert("stale4", "queued")
        m.recover_stale_jobs()
        self.assertEqual(self._status("stale1"), ("queued", "Recovered after restart."))
        self.assertEqual(self._status("stale2"), ("queued", "Recovered after restart."))
        self.assertEqual(self._status("stale3")[0], "canceled")
        self.assertEqual(self._status("stale4")[0], "queued")

    def test_terminal_statuses_untouched(self):
        self._insert("done", "completed")
        self._insert("bad", "failed")
        m.recover_stale_jobs()
        self.assertEqual(self._status("done")[0], "completed")
        self.assertEqual(self._status("bad")[0], "failed")

    def test_schema_migration_adds_new_columns(self):
        """An existing legacy database (old columns only) must keep working."""
        import sqlite3
        conn = sqlite3.connect(m.DB)
        conn.execute("""CREATE TABLE jobs(id TEXT PRIMARY KEY, url TEXT NOT NULL,
            status TEXT NOT NULL, created REAL DEFAULT (unixepoch()), started REAL,
            finished REAL, error TEXT, files TEXT DEFAULT '[]')""")
        conn.execute("INSERT INTO jobs(id,url,status) VALUES('legacy','https://www.instagram.com/x/','completed')")
        conn.commit(); conn.close()
        c = m.connect()  # triggers migration
        row = c.execute("SELECT * FROM jobs WHERE id='legacy'").fetchone()
        c.close()
        self.assertIsNotNone(row)
        self.assertIn("progress_total", row.keys())

    def test_rate_limit_window(self):
        import collections, time as t
        m._HITS.clear()
        m._HITS["ip"] = collections.deque([t.time()] * m.RATE_LIMIT_PER_HOUR)
        self.assertTrue(m.rate_limited("ip"))
        m._HITS.clear()


if __name__ == "__main__":
    unittest.main()
