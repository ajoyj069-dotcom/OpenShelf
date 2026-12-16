import json
import time
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

import app.main as m
from app.main import app


class PathSafetyTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.data_dir = Path(tempfile.mkdtemp())
        self._backup = (m.DATA, m.DOWNLOADS, m.DB)
        m.DATA = self.data_dir
        m.DOWNLOADS = self.data_dir / "downloads"
        m.DB = self.data_dir / "test.sqlite3"
        self.job = "job123"
        d = m.DOWNLOADS / self.job
        d.mkdir(parents=True, exist_ok=True)
        (d / "media.jpg").write_bytes(b"img")
        secret = self.data_dir / "secret.txt"
        secret.write_text("secret")
        self.secret = secret
        self.client = TestClient(app)
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None, None, None)
        m.DATA, m.DOWNLOADS, m.DB = self._backup
        import shutil
        shutil.rmtree(self.data_dir, ignore_errors=True)

    def test_valid_file_download(self):
        r = self.client.get(f"/api/files/{self.job}/media.jpg")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.content, b"img")

    def test_traversal_blocked(self):
        for path in ("../secret.txt", "..%2Fsecret.txt", "a/../../secret.txt", "/../secret.txt"):
            r = self.client.get(f"/api/files/{self.job}/{path}")
            self.assertEqual(r.status_code, 404, path)

    def test_unknown_file_404(self):
        self.assertEqual(self.client.get(f"/api/files/{self.job}/nope.jpg").status_code, 404)

    def test_legacy_stored_relative_paths_resolve(self):
        """Files recorded as relative paths (legacy schema) must still download."""
        rel = f"{self.job}/media.jpg"
        c = m.connect()
        c.execute("INSERT INTO jobs(id,url,status,files) VALUES(?,?,?,?)",
                  (self.job, "https://www.instagram.com/x/", "completed", json.dumps([rel])))
        c.commit(); c.close()
        listing = self.client.get(f"/api/jobs/{self.job}/files").json()
        self.assertEqual(listing["files"][0]["path"], rel)
        r = self.client.get(f"/api/files/{rel}")
        self.assertEqual(r.status_code, 200)


if __name__ == "__main__":
    unittest.main()
