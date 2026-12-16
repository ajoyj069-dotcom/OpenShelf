import asyncio, json, os, re, shutil, sqlite3, subprocess, threading, time, uuid, zipfile
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, HttpUrl, field_validator, model_validator

# ---------------------------------------------------------------------------
# Configuration (all overridable via environment / Replit Secrets)
# ---------------------------------------------------------------------------
DATA = Path(os.getenv("DATA_DIR", "/data"))
DOWNLOADS = DATA / "downloads"
DB = DATA / "openshelf.sqlite3"

MAX_CONCURRENT = max(1, int(os.getenv("MAX_CONCURRENT_DOWNLOADS", "1")))
MAX_DURATION = max(1, int(os.getenv("MAX_MEDIA_DURATION_SECONDS", "3600")))
MAX_ITEMS_PER_JOB = max(1, int(os.getenv("MAX_ITEMS_PER_JOB", "25")))
MAX_QUEUED_JOBS = max(1, int(os.getenv("MAX_QUEUED_JOBS", "50")))
MAX_FILE_SIZE_MB = max(1, int(os.getenv("MAX_FILE_SIZE_MB", "512")))
MAX_STORAGE_MB = max(0, int(os.getenv("MAX_STORAGE_MB", "0")))      # 0 = unlimited
RATE_LIMIT_PER_HOUR = max(1, int(os.getenv("RATE_LIMIT_PER_HOUR", "60")))
RETENTION_DAYS = max(0, int(os.getenv("RETENTION_DAYS", "0")))      # 0 = keep forever

# Only the currently configured public hosts. Extraction stays unauthenticated:
# no passwords, cookies, session tokens, OAuth, or anti-bot circumvention.
ALLOWED = {"instagram.com", "www.instagram.com", "facebook.com", "www.facebook.com", "m.facebook.com"}
PLATFORM = {"instagram.com": "instagram", "www.instagram.com": "instagram", "facebook.com": "facebook",
            "www.facebook.com": "facebook", "m.facebook.com": "facebook"}

QUALITY_PRESETS = {  # fixed, server-defined presets; users never pass raw CLI options
    "best": None,
    "1080p": "bv*[height<=1080]+ba/b[height<=1080]/bv*+ba/b",
    "720p": "bv*[height<=720]+ba/b[height<=720]/bv*+ba/b",
}
MEDIA_TYPES = {"photos", "videos"}
ACTIVE_STATUSES = ("queued", "claimed", "running", "canceling")

# ---------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------
def connect():
    DATA.mkdir(parents=True, exist_ok=True)
    DOWNLOADS.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB, timeout=30)
    c.row_factory = sqlite3.Row
    c.execute("""CREATE TABLE IF NOT EXISTS jobs(
        id TEXT PRIMARY KEY, url TEXT NOT NULL, urls TEXT DEFAULT '[]',
        status TEXT NOT NULL, created REAL DEFAULT (unixepoch()), started REAL, finished REAL,
        error TEXT, files TEXT DEFAULT '[]', mode TEXT DEFAULT 'single', quality TEXT DEFAULT 'best',
        media TEXT DEFAULT '["photos","videos"]', progress_done INTEGER DEFAULT 0,
        progress_total INTEGER DEFAULT 0, message TEXT)""")
    _migrate(c)
    c.commit()
    return c

def _migrate(c):
    cols = {r["name"] for r in c.execute("PRAGMA table_info(jobs)")}
    additions = {
        "urls": "TEXT DEFAULT '[]'", "mode": "TEXT DEFAULT 'single'", "quality": "TEXT DEFAULT 'best'",
        "media": "TEXT DEFAULT '[\"photos\",\"videos\"]'", "progress_done": "INTEGER DEFAULT 0",
        "progress_total": "INTEGER DEFAULT 0", "message": "TEXT",
    }
    for name, decl in additions.items():
        if name not in cols:
            c.execute(f"ALTER TABLE jobs ADD COLUMN {name} {decl}")

# ---------------------------------------------------------------------------
# URL validation
# ---------------------------------------------------------------------------
def validate_url(value):
    p = urlparse(str(value).strip())
    host = (p.hostname or "").lower()
    if p.scheme != "https" or host not in ALLOWED or not p.path or p.username or p.password:
        raise ValueError("Enter an HTTPS public Instagram or Facebook profile, page, or post URL.")
    if any(ch.isspace() for ch in str(value)):
        raise ValueError("URL must not contain whitespace.")
    return str(value)

def platform_of(value):
    return PLATFORM.get((urlparse(str(value)).hostname or "").lower(), "unknown")

# ---------------------------------------------------------------------------
# yt-dlp argument construction (fixed presets only; no user-supplied flags)
# ---------------------------------------------------------------------------
def build_ytdlp_args(url, outdir, quality="best", media=("photos", "videos")):
    filters = [f"duration <= {MAX_DURATION}", f"filesize_approx <= {MAX_FILE_SIZE_MB * 1000 * 1000}"]
    media = {m for m in media if m in MEDIA_TYPES}
    if media == {"photos"}:
        filters.append("vcodec = 'none'")
    elif media == {"videos"}:
        filters.append("vcodec != 'none'")
    args = ["yt-dlp", "--no-warnings", "--ignore-errors", "--no-overwrites", "--restrict-filenames",
            "--yes-playlist", "--no-abort-on-error", "--write-info-json", "--newline",
            "--playlist-items", f"1:{MAX_ITEMS_PER_JOB}",
            "--match-filter", " & ".join(filters),
            "-o", str(outdir / "%(uploader).60B_%(id)s.%(ext)s")]
    fmt = QUALITY_PRESETS.get(quality)
    if fmt:
        args += ["-f", fmt]
    args.append(url)
    return args

# ---------------------------------------------------------------------------
# Job runner
# ---------------------------------------------------------------------------
RUNNING_PROCS = {}
CANCEL_FLAGS = set()

def _set(job_id, **fields):
    c = connect()
    c.execute(f"UPDATE jobs SET {', '.join(k + '=?' for k in fields)} WHERE id=?",
              (*fields.values(), job_id))
    c.commit()
    c.close()

def _scan_files(job_id):
    outdir = DOWNLOADS / job_id
    if not outdir.is_dir():
        return []
    return sorted(str(p.relative_to(DOWNLOADS)) for p in outdir.rglob("*")
                  if p.is_file() and not p.name.endswith((".part", ".ytdl", ".zip")))

def run_download(job_id, urls, quality, media):
    _set(job_id, status="running", started=time.time())
    outdir = DOWNLOADS / job_id
    outdir.mkdir(parents=True, exist_ok=True)
    failures = []
    try:
        for i, url in enumerate(urls):
            if job_id in CANCEL_FLAGS:
                _set(job_id, status="canceled", finished=time.time(),
                     message="Canceled by user.")
                return
            cmd = build_ytdlp_args(url, outdir, quality, media)
            try:
                proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
                RUNNING_PROCS[job_id] = proc
                output, _ = proc.communicate(timeout=30 * 60)
                if job_id in CANCEL_FLAGS:
                    _set(job_id, status="canceled", finished=time.time(), message="Canceled by user.")
                    return
                if proc.returncode != 0:
                    failures.append(f"{url}: yt-dlp exited {proc.returncode}. "
                                    "The platform may block anonymous retrieval from a server.")
            except subprocess.TimeoutExpired:
                proc.kill()
                failures.append(f"{url}: timed out after 30 minutes.")
            finally:
                RUNNING_PROCS.pop(job_id, None)
            files = _scan_files(job_id)
            _set(job_id, progress_done=i + 1, files=json.dumps(files),
                 message=f"Processed {i + 1}/{len(urls)} links.")
        files = _scan_files(job_id)
        if files:
            _set(job_id, status="completed", finished=time.time(), error=None, files=json.dumps(files),
                 message=f"{len(files)} file(s) saved.")
        else:
            _set(job_id, status="failed", finished=time.time(), files="[]",
                 error="; ".join(failures) or
                 "No anonymously accessible media was found. The platform may restrict automated "
                 "access to a server, or the account may be private. This app cannot bypass "
                 "platform restrictions.")
    except Exception as e:  # never leave a job stuck
        _set(job_id, status="failed", finished=time.time(), error=str(e)[:3000])
    finally:
        RUNNING_PROCS.pop(job_id, None)
        CANCEL_FLAGS.discard(job_id)

def recover_stale_jobs():
    """On startup no worker is running, so any claimed/running job is stale."""
    c = connect()
    c.execute("UPDATE jobs SET status='queued', message='Recovered after restart.' "
              "WHERE status IN ('claimed','running')")
    c.execute("UPDATE jobs SET status='canceled', finished=unixepoch(), "
              "message='Canceled before restart.' WHERE status='canceling'")
    c.commit()
    c.close()

# ---------------------------------------------------------------------------
# Maintenance: storage limit + retention
# ---------------------------------------------------------------------------
def dir_size_bytes(path):
    return sum(p.stat().st_size for p in Path(path).rglob("*") if p.is_file())

def sweep(c):
    if RETENTION_DAYS > 0:
        cutoff = time.time() - RETENTION_DAYS * 86400
        rows = c.execute("SELECT id FROM jobs WHERE finished IS NOT NULL AND finished < ? "
                         "AND status IN ('completed','failed','canceled','expired')", (cutoff,)).fetchall()
        for row in rows:
            shutil.rmtree(DOWNLOADS / row["id"], ignore_errors=True)
            c.execute("DELETE FROM jobs WHERE id=?", (row["id"],))
    if MAX_STORAGE_MB > 0:
        limit = MAX_STORAGE_MB * 1000 * 1000
        while dir_size_bytes(DOWNLOADS) > limit:
            row = c.execute("SELECT id FROM jobs WHERE status='completed' ORDER BY finished ASC LIMIT 1").fetchone()
            if not row:
                break
            shutil.rmtree(DOWNLOADS / row["id"], ignore_errors=True)
            c.execute("UPDATE jobs SET status='expired', message='Removed by retention policy.' WHERE id=?", (row["id"],))

# ---------------------------------------------------------------------------
# Rate limiting (in-memory, per IP)
# ---------------------------------------------------------------------------
_HITS = defaultdict(deque)
_RATE_LOCK = threading.Lock()

def rate_limited(ip):
    now = time.time()
    with _RATE_LOCK:
        q = _HITS[ip]
        while q and now - q[0] > 3600:
            q.popleft()
        if len(q) >= RATE_LIMIT_PER_HOUR:
            return True
        q.append(now)
        return False

# ---------------------------------------------------------------------------
# API models
# ---------------------------------------------------------------------------
class JobIn(BaseModel):
    url: HttpUrl | None = None
    urls: list[HttpUrl] | None = None
    mode: str = "single"
    quality: str = "best"
    media: list[str] = ["photos", "videos"]
    confirm_permission: bool = False

    @field_validator("mode")
    @classmethod
    def _mode(cls, v):
        if v not in ("single", "bulk"):
            raise ValueError("mode must be 'single' or 'bulk'.")
        return v

    @field_validator("quality")
    @classmethod
    def _quality(cls, v):
        if v not in QUALITY_PRESETS:
            raise ValueError(f"quality must be one of {sorted(QUALITY_PRESETS)}.")
        return v

    @field_validator("media")
    @classmethod
    def _media(cls, v):
        if not v or not set(v) <= MEDIA_TYPES:
            raise ValueError(f"media must be a non-empty subset of {sorted(MEDIA_TYPES)}.")
        return sorted(set(v))

    @model_validator(mode="after")
    def _links(self):
        links = [str(u) for u in (self.urls or ([self.url] if self.url else []))]
        if not links:
            raise ValueError("Provide a public Instagram or Facebook URL.")
        if len(links) > MAX_ITEMS_PER_JOB:
            raise ValueError(f"At most {MAX_ITEMS_PER_JOB} links per job.")
        if self.mode == "single" and len(links) > 1:
            raise ValueError("Single mode accepts one URL; use mode='bulk'.")
        if not self.confirm_permission:
            raise ValueError("Confirm you own this media or have permission to save it "
                             "(confirm_permission: true).")
        self.resolved_urls = [validate_url(u) for u in links]
        self.url = self.resolved_urls[0]
        return self

# ---------------------------------------------------------------------------
# Worker
# ---------------------------------------------------------------------------
async def worker():
    last_sweep = 0.0
    while True:
        try:
            c = connect()
            if time.time() - last_sweep > 60:
                sweep(c)
                last_sweep = time.time()
            active = c.execute("SELECT COUNT(*) AS n FROM jobs WHERE status IN ('claimed','running')").fetchone()["n"]
            slots = max(0, MAX_CONCURRENT - active)
            rows = c.execute("SELECT id, urls, quality, media FROM jobs WHERE status='queued' "
                             "ORDER BY created LIMIT ?", (slots,)).fetchall()
            for row in rows:
                changed = c.execute("UPDATE jobs SET status='claimed' WHERE id=? AND status='queued'",
                                    (row["id"],)).rowcount
                if changed:
                    urls = json.loads(row["urls"] or "[]")
                    media = json.loads(row["media"] or '["photos","videos"]')
                    asyncio.create_task(asyncio.to_thread(
                        run_download, row["id"], urls, row["quality"], media))
            c.commit()
            c.close()
        except Exception:
            pass
        await asyncio.sleep(2)

@asynccontextmanager
async def lifespan(app):
    recover_stale_jobs()
    connect()
    task = asyncio.create_task(worker())
    yield
    task.cancel()

app = FastAPI(title="OpenShelf", version="1.2.0", lifespan=lifespan)
STATIC = Path(__file__).parent.parent / "static"
app.mount("/static", StaticFiles(directory=STATIC), name="static")

@app.get("/", response_class=HTMLResponse)
def home():
    return (STATIC / "index.html").read_text()

@app.get("/health")
def health():
    writable = False
    try:
        DATA.mkdir(parents=True, exist_ok=True)
        probe = DATA / ".healthprobe"
        probe.write_text("ok")
        probe.unlink()
        writable = True
    except Exception:
        pass
    used_mb = round(dir_size_bytes(DOWNLOADS) / 1e6, 1) if DOWNLOADS.is_dir() else 0
    return {"ok": writable, "service": "openshelf", "readiness": writable,
            "platforms": ["instagram", "facebook"],
            "storage": {"writable": writable, "path": str(DATA), "used_mb": used_mb,
                        "limit_mb": MAX_STORAGE_MB or None}}

@app.get("/api/capabilities")
def capabilities():
    try:
        import yt_dlp
        version = yt_dlp.version.__version__
    except Exception:
        version = "unknown"
    return {
        "platforms": {"instagram": ["profile", "post"], "facebook": ["page", "post"]},
        "access": "Anonymous access only. No passwords, cookies or session tokens. Private "
                  "accounts and login-gated content are not supported and cannot be bypassed.",
        "quality_presets": sorted(QUALITY_PRESETS),
        "media_types": sorted(MEDIA_TYPES),
        "max_items_per_job": MAX_ITEMS_PER_JOB,
        "max_queued_jobs": MAX_QUEUED_JOBS,
        "max_file_size_mb": MAX_FILE_SIZE_MB,
        "max_media_duration_seconds": MAX_DURATION,
        "yt_dlp_version": version,
        "require_permission_confirmation": True,
    }

BLOCK_HINT = ("The platform did not return anonymously accessible media for a server request. "
              "OpenShelf cannot bypass login walls, private accounts or anti-bot checks. "
              "Try a direct public post URL instead of a profile, or retry later.")

@app.get("/api/metadata")
def metadata(url: str, request: Request):
    if rate_limited(request.client.host if request.client else "anon"):
        raise HTTPException(429, "Too many requests. Try again later.")
    try:
        url = validate_url(url)
    except ValueError as e:
        raise HTTPException(400, str(e))
    cmd = ["yt-dlp", "-J", "--flat-playlist", "--no-warnings", "--socket-timeout", "20",
           "--playlist-items", "1:6", url]
    proc = None
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        payload = json.loads(proc.stdout.strip().splitlines()[-1]) if proc.stdout.strip() else None
    except Exception:
        payload = None
    if not payload:
        err = ((proc.stderr or "")[-300:]) if proc is not None else "no extractor output"
        raise HTTPException(422, BLOCK_HINT + f" (extractor output: {err})")
    entries = payload.get("entries") or [payload]
    entries = [e for e in entries if e]
    return {
        "platform": platform_of(url),
        "title": payload.get("title"),
        "uploader": payload.get("uploader") or payload.get("channel"),
        "thumbnail": payload.get("thumbnail"),
        "estimated_items": payload.get("playlist_count") or len(entries),
        "preview": [{"title": e.get("title"), "thumbnail": e.get("thumbnail"),
                     "duration": e.get("duration")} for e in entries[:6]],
        "note": "Preview comes from the public extractor and does not guarantee a successful download.",
    }

@app.post("/api/jobs", status_code=202)
def create_job(body: JobIn, request: Request):
    if rate_limited(request.client.host if request.client else "anon"):
        raise HTTPException(429, "Too many requests. Try again later.")
    c = connect()
    queued = c.execute("SELECT COUNT(*) AS n FROM jobs WHERE status='queued'").fetchone()["n"]
    if queued >= MAX_QUEUED_JOBS:
        c.close()
        raise HTTPException(429, f"Queue is full (max {MAX_QUEUED_JOBS} waiting jobs). Retry later.")
    for u in body.resolved_urls:
        dup = c.execute("SELECT id FROM jobs WHERE status IN ('queued','claimed','running','canceling') "
                        "AND (url=? OR urls LIKE ?)", (u, f"%{u}%")).fetchone()
        if dup:
            c.close()
            raise HTTPException(409, f"A job for {u} is already queued or running (job {dup['id']}).")
    job_id = uuid.uuid4().hex
    c.execute("INSERT INTO jobs(id,url,urls,status,mode,quality,media,progress_total) "
              "VALUES(?,?,?,?,?,?,?,?)",
              (job_id, body.url, json.dumps(body.resolved_urls), "queued", body.mode,
               body.quality, json.dumps(body.media), len(body.resolved_urls)))
    c.commit()
    c.close()
    return {"id": job_id, "status": "queued", "total_urls": len(body.resolved_urls)}

def _job_row(job_id):
    c = connect()
    row = c.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    c.close()
    if not row:
        raise HTTPException(404, "Job not found")
    return row

def _serialize(row):
    d = dict(row)
    files = json.loads(d.pop("files") or "[]")
    d["urls"] = json.loads(d.pop("urls") or "[]")
    d["media"] = json.loads(d.pop("media") or "[]")
    d["files"] = files
    d["download_url"] = f"/api/jobs/{row['id']}/archive" if row["status"] == "completed" and files else None
    return d

@app.get("/api/jobs")
def list_jobs(status: str | None = Query(None), q: str | None = Query(None), limit: int = Query(100, ge=1, le=500)):
    c = connect()
    sql = "SELECT * FROM jobs"
    conds, args = [], []
    if status:
        conds.append("status=?"); args.append(status)
    if q:
        conds.append("(url LIKE ? OR urls LIKE ?)"); args.extend((f"%{q}%", f"%{q}%"))
    if conds:
        sql += " WHERE " + " AND ".join(conds)
    sql += " ORDER BY created DESC LIMIT ?"
    args.append(limit)
    rows = c.execute(sql, args).fetchall()
    c.close()
    return [_serialize(r) for r in rows]

@app.get("/api/jobs/{job_id}")
def get_job(job_id: str):
    return _serialize(_job_row(job_id))

@app.post("/api/jobs/{job_id}/retry", status_code=202)
def retry_job(job_id: str):
    row = _job_row(job_id)
    if row["status"] in ACTIVE_STATUSES:
        raise HTTPException(409, f"Job is {row['status']}; cancel it before retrying.")
    _set(job_id, status="queued", error=None, message=None, finished=None,
         progress_done=0, started=None)
    return {"id": job_id, "status": "queued"}

@app.post("/api/jobs/{job_id}/cancel", status_code=202)
def cancel_job(job_id: str):
    row = _job_row(job_id)
    if row["status"] in ("completed", "failed", "canceled", "expired"):
        raise HTTPException(409, f"Job already {row['status']}.")
    if row["status"] in ("running", "claimed", "canceling"):
        CANCEL_FLAGS.add(job_id)
        _set(job_id, status="canceling", message="Canceling…")
    else:
        _set(job_id, status="canceled", finished=time.time(), message="Canceled by user.")
    return {"id": job_id, "status": "canceled" if row["status"] == "queued" else "canceling"}

@app.delete("/api/jobs/{job_id}")
def delete_job(job_id: str):
    _job_row(job_id)
    if job_id in RUNNING_PROCS:
        raise HTTPException(409, "Job is still running; cancel it first.")
    shutil.rmtree(DOWNLOADS / job_id, ignore_errors=True)
    c = connect()
    c.execute("DELETE FROM jobs WHERE id=?", (job_id,))
    c.commit()
    c.close()
    return {"id": job_id, "deleted": True}

@app.get("/api/jobs/{job_id}/files")
def list_job_files(job_id: str):
    row = _job_row(job_id)
    out = []
    for rel in json.loads(row["files"] or "[]"):
        p = DOWNLOADS / rel
        entry = {"path": rel, "name": Path(rel).name,
                 "size": p.stat().st_size if p.is_file() else None,
                 "kind": "image" if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp") else "media",
                 "title": None, "thumbnail": None, "duration": None}
        info = p.with_name(p.name + ".info.json")
        if not info.is_file():
            info = p.with_suffix(".info.json")
        if info.is_file():
            try:
                meta = json.loads(info.read_text())
                entry |= {"title": meta.get("title"), "duration": meta.get("duration"),
                          "thumbnail": meta.get("thumbnail")}
            except Exception:
                pass
        out.append(entry)
    return {"job_id": job_id, "files": out}

@app.get("/api/jobs/{job_id}/archive")
def job_archive(job_id: str):
    row = _job_row(job_id)
    if row["status"] != "completed":
        raise HTTPException(409, "Archive is only available for completed jobs.")
    files = [f for f in json.loads(row["files"] or "[]")]
    if not files:
        raise HTTPException(404, "No files to archive.")
    zpath = DOWNLOADS / job_id / "archive.zip"
    if not zpath.is_file() or zpath.stat().st_mtime < max((DOWNLOADS / f).stat().st_mtime for f in files):
        with zipfile.ZipFile(zpath, "w", zipfile.ZIP_STORED) as z:
            for f in files:
                z.write(DOWNLOADS / f, arcname=Path(f).name)
    return FileResponse(zpath, filename=f"openshelf-{job_id[:8]}.zip", media_type="application/zip")

@app.get("/api/files/{job_id}/{filename:path}")
def get_file(job_id: str, filename: str):
    root = (DOWNLOADS / job_id).resolve()
    target = (root / filename).resolve()
    if root not in target.parents or not target.is_file() or target.name == "archive.zip":
        raise HTTPException(404, "File not found")
    return FileResponse(target, filename=target.name)
