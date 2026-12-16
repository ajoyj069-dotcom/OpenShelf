import json
import time
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

import app.main as m
from app.main import app

URL = "https://www.instagram.com/example/"


def fake_run_download(job_id, urls, quality, media):
    outdir = m.DOWNLOADS / job_id
    outdir.mkdir(parents=True, exist_ok=True)
    (outdir / "example_photo.jpg").write_bytes(b"fake")
    m._set(job_id, status="completed", finished=time.time(), files=json.dumps([f"{job_id}/example_photo.jpg"]),
           progress_done=len(urls), message="1 file(s) saved.")


class ApiTestCase(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        import tempfile
        self.data_dir = Path(tempfile.mkdtemp())
        m.DATA = self.data_dir
        m.DOWNLOADS = self.data_dir / "downloads"
        m.DB = self.data_dir / "test.sqlite3"
        m._HITS.clear()
        self._patcher = mock.patch.object(m, "run_download", fake_run_download)
        self._patcher.start()
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self._patcher.stop()
        import shutil
        shutil.rmtree(self.data_dir, ignore_errors=True)

    def create(self, payload=None, expect=202):
        body = {"url": URL, "confirm_permission": True, **(payload or {})}
        r = self.client.post("/api/jobs", json=body)
        self.assertEqual(r.status_code, expect, r.text)
        return r.json()

    def wait_status(self, job_id, statuses, timeout=15):
        row = None
        for _ in range(timeout * 4):
            row = self.client.get(f"/api/jobs/{job_id}").json()
            if row["status"] in statuses:
                return row
            time.sleep(0.25)
        self.fail(f"job {job_id} never reached {statuses}: {row['status']}")

    def test_health(self):
        r = self.client.get("/health")
        self.assertEqual(r.status_code, 200)
        d = r.json()
        self.assertTrue(d["ok"])
        self.assertTrue(d["storage"]["writable"])

    def test_capabilities(self):
        d = self.client.get("/api/capabilities").json()
        self.assertIn("best", d["quality_presets"])
        self.assertEqual(d["max_items_per_job"], m.MAX_ITEMS_PER_JOB)
        self.assertTrue(d["require_permission_confirmation"])

    def test_create_list_get(self):
        job = self.create()
        self.assertEqual(job["status"], "queued")
        self.assertEqual(job["total_urls"], 1)
        jobs = self.client.get("/api/jobs").json()
        self.assertTrue(any(j["id"] == job["id"] for j in jobs))
        row = self.wait_status(job["id"], {"completed"})
        self.assertEqual(row["files"], [f"{job['id']}/example_photo.jpg"])

    def test_permission_confirmation_required(self):
        r = self.client.post("/api/jobs", json={"url": URL})
        self.assertEqual(r.status_code, 422)
        self.assertIn("permission", json.dumps(r.json()["detail"]).lower())

    def test_invalid_url_rejected(self):
        for bad in ("https://example.com/x", "http://www.instagram.com/x", "ftp://www.instagram.com/x"):
            r = self.client.post("/api/jobs", json={"url": bad, "confirm_permission": True})
            self.assertEqual(r.status_code, 422, bad)

    def test_duplicate_active_job_rejected(self):
        first = self.create()
        r = self.client.post("/api/jobs", json={"url": URL, "confirm_permission": True})
        self.assertEqual(r.status_code, 409)
        self.wait_status(first["id"], {"completed"})

    def test_bulk_caps(self):
        too_many = ["https://www.instagram.com/u%d/" % i for i in range(m.MAX_ITEMS_PER_JOB + 1)]
        r = self.client.post("/api/jobs", json={"urls": too_many, "mode": "bulk", "confirm_permission": True})
        self.assertEqual(r.status_code, 422)

    def test_bulk_within_cap(self):
        links = ["https://www.instagram.com/p/a/", "https://www.facebook.com/pg/posts/b"]
        job = self.create({"urls": links, "mode": "bulk"})
        self.assertEqual(job["total_urls"], 2)
        self.wait_status(job["id"], {"completed"})

    def test_invalid_choices_rejected(self):
        r = self.client.post("/api/jobs", json={"url": URL, "quality": "--exec x", "confirm_permission": True})
        self.assertEqual(r.status_code, 422)
        r = self.client.post("/api/jobs", json={"url": URL, "media": ["audio"], "confirm_permission": True})
        self.assertEqual(r.status_code, 422)

    def test_retry_and_cancel(self):
        job = self.create()
        self.wait_status(job["id"], {"completed"})
        r = self.client.post(f"/api/jobs/{job['id']}/retry")
        self.assertEqual(r.status_code, 202)
        self.wait_status(job["id"], {"completed"})
        queued = self.create({"url": "https://www.instagram.com/cancelme/"})
        r = self.client.post(f"/api/jobs/{queued['id']}/cancel")
        self.assertEqual(r.status_code, 202)
        self.wait_status(queued["id"], {"canceled", "canceling", "completed"})

    def test_delete(self):
        job = self.create()
        self.wait_status(job["id"], {"completed"})
        r = self.client.delete(f"/api/jobs/{job['id']}")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.client.get(f"/api/jobs/{job['id']}").status_code, 404)

    def test_files_listing_and_download(self):
        job = self.create()
        self.wait_status(job["id"], {"completed"})
        listing = self.client.get(f"/api/jobs/{job['id']}/files").json()
        self.assertEqual(listing["files"][0]["name"], "example_photo.jpg")
        r = self.client.get(f"/api/files/{job['id']}/example_photo.jpg")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.content, b"fake")
        archive = self.client.get(f"/api/jobs/{job['id']}/archive")
        self.assertEqual(archive.status_code, 200)
        self.assertTrue(archive.content[:2] == b"PK")

    def test_status_filter(self):
        job = self.create()
        self.wait_status(job["id"], {"completed"})
        done = self.client.get("/api/jobs", params={"status": "completed"}).json()
        self.assertTrue(any(j["id"] == job["id"] for j in done))
        queued = self.client.get("/api/jobs", params={"status": "queued"}).json()
        self.assertFalse(any(j["id"] == job["id"] for j in queued))

    def test_rate_limit(self):
        import collections
        m._HITS["testclient"] = collections.deque([time.time()] * m.RATE_LIMIT_PER_HOUR)
        r = self.client.post("/api/jobs", json={"url": URL, "confirm_permission": True})
        self.assertEqual(r.status_code, 429)
        m._HITS.clear()


if __name__ == "__main__":
    unittest.main()
