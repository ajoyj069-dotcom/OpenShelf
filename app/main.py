import asyncio, json, os, sqlite3, subprocess, uuid
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlparse
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, HttpUrl, field_validator

DATA = Path(os.getenv("DATA_DIR", "/data"))
DOWNLOADS = DATA / "downloads"
DB = DATA / "openshelf.sqlite3"
MAX_CONCURRENT = max(1, int(os.getenv("MAX_CONCURRENT_DOWNLOADS", "1")))
MAX_DURATION = int(os.getenv("MAX_MEDIA_DURATION_SECONDS", "3600"))
ALLOWED = {"instagram.com", "www.instagram.com", "facebook.com", "www.facebook.com", "m.facebook.com"}

def connect():
    DATA.mkdir(parents=True, exist_ok=True); DOWNLOADS.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB, timeout=30); c.row_factory = sqlite3.Row
    c.execute("""CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,url TEXT NOT NULL,status TEXT NOT NULL,created REAL DEFAULT (unixepoch()),started REAL,finished REAL,error TEXT,files TEXT DEFAULT '[]')""")
    c.commit(); return c

def validate_url(value):
    p = urlparse(str(value))
    host = (p.hostname or "").lower()
    if p.scheme != "https" or host not in ALLOWED or not p.path or p.username or p.password:
        raise ValueError("Enter an HTTPS public Instagram or Facebook profile, page, or post URL.")
    return str(value)

class JobIn(BaseModel):
    url: HttpUrl
    @field_validator("url")
    @classmethod
    def supported(cls, v): validate_url(str(v)); return v

def run_download(job_id, url):
    c = connect(); c.execute("UPDATE jobs SET status='running',started=unixepoch() WHERE id=?", (job_id,)); c.commit(); c.close()
    outdir = DOWNLOADS / job_id; outdir.mkdir(parents=True, exist_ok=True)
    cmd = ["yt-dlp", "--no-warnings", "--ignore-errors", "--no-overwrites", "--restrict-filenames",
           "--match-filter", f"duration <= {MAX_DURATION}", "-o", str(outdir / "%(uploader).60B_%(id)s.%(ext)s"),
           "--write-info-json", "--yes-playlist", "--no-abort-on-error", url]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=6*60*60)
        found = [str(p.relative_to(DOWNLOADS)) for p in outdir.iterdir() if p.is_file() and not p.name.endswith((".part", ".ytdl"))]
        status = "completed" if found else "failed"
        err = None if found else ((proc.stderr or proc.stdout)[-3000:] or "No anonymously accessible media was found. The platform may restrict automated access.")
        c = connect(); c.execute("UPDATE jobs SET status=?,finished=unixepoch(),error=?,files=? WHERE id=?", (status,err,json.dumps(found),job_id)); c.commit(); c.close()
    except Exception as e:
        c = connect(); c.execute("UPDATE jobs SET status='failed',finished=unixepoch(),error=? WHERE id=?", (str(e)[:3000],job_id)); c.commit(); c.close()

async def worker():
    while True:
        c = connect()
        active = c.execute("SELECT COUNT(*) AS n FROM jobs WHERE status IN ('claimed','running')").fetchone()["n"]
        slots = max(0, MAX_CONCURRENT - active)
        rows = c.execute("SELECT id,url FROM jobs WHERE status='queued' ORDER BY created LIMIT ?", (slots,)).fetchall()
        for row in rows:
            changed = c.execute("UPDATE jobs SET status='claimed' WHERE id=? AND status='queued'", (row["id"],)).rowcount
            if changed: asyncio.create_task(asyncio.to_thread(run_download, row["id"], row["url"]))
        c.commit(); c.close()
        await asyncio.sleep(2)

@asynccontextmanager
async def lifespan(app):
    connect()
    task = asyncio.create_task(worker())
    yield
    task.cancel()

app = FastAPI(title="OpenShelf", version="1.1.0", lifespan=lifespan)
STATIC = Path(__file__).parent.parent / "static"
app.mount("/static", StaticFiles(directory=STATIC), name="static")

@app.get("/", response_class=HTMLResponse)
def home(): return (STATIC / "index.html").read_text()

@app.get("/health")
def health(): return {"ok": True, "service": "openshelf", "platforms": ["instagram", "facebook"]}

@app.post("/api/jobs", status_code=202)
def create_job(body: JobIn):
    url = validate_url(str(body.url)); job_id = uuid.uuid4().hex
    c = connect(); c.execute("INSERT INTO jobs(id,url,status) VALUES(?,?,'queued')", (job_id,url)); c.commit(); c.close()
    return {"id": job_id, "status": "queued"}

@app.get("/api/jobs")
def list_jobs():
    c = connect(); rows = c.execute("SELECT * FROM jobs ORDER BY created DESC LIMIT 100").fetchall(); c.close()
    return [dict(r) | {"files": json.loads(r["files"] or "[]")} for r in rows]

@app.get("/api/jobs/{job_id}")
def get_job(job_id: str):
    c = connect(); row = c.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone(); c.close()
    if not row: raise HTTPException(404, "Job not found")
    return dict(row) | {"files": json.loads(row["files"] or "[]")}

@app.get("/api/files/{job_id}/{filename:path}")
def get_file(job_id: str, filename: str):
    root = (DOWNLOADS / job_id).resolve(); target = (root / filename).resolve()
    if root not in target.parents or not target.is_file(): raise HTTPException(404, "File not found")
    return FileResponse(target, filename=target.name)
