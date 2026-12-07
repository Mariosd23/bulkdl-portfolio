"""FastAPI dashboard for bulkdl — paste a link, press download, watch progress."""

from __future__ import annotations

import asyncio
import json
import sys
import uuid
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import AsyncIterator

# Add parent to path so we can import bulkdl
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse

from bulkdl.core import resolve_links
from bulkdl.downloader import download_file
from bulkdl.parsers.privatebin import PrivateBinParser
from bulkdl.resolvers.base import ResolvedFile
import bulkdl.downloader as dl_mod

# ---------------------------------------------------------------------------
# In-memory job store
# ---------------------------------------------------------------------------

@dataclass
class Job:
    id: str
    paste_url: str
    status: str = "queued"
    total_links: int = 0
    resolved: int = 0
    downloaded: int = 0
    failed: int = 0
    messages: list[dict] = field(default_factory=list)
    resolved_files: list[dict] = field(default_factory=list)
    output_dir: str = "./downloads"
    task: asyncio.Task | None = None


_jobs: dict[str, Job] = {}
_connections: set[WebSocket] = set()


async def _broadcast(job_id: str, msg: dict) -> None:
    payload = {"job_id": job_id, **msg}
    dead = set()
    for ws in list(_connections):
        try:
            await ws.send_json(payload)
        except Exception:
            dead.add(ws)
    _connections.difference_update(dead)


async def _send(ws: WebSocket, job_id: str, msg: dict) -> None:
    await ws.send_json({"job_id": job_id, **msg})


# ---------------------------------------------------------------------------
# Background worker
# ---------------------------------------------------------------------------

async def _worker(job: Job) -> None:
    """Run the full pipeline for a job."""
    try:
        job.status = "parsing"
        await _broadcast(job.id, {"type": "status", "status": "parsing", "message": "Opening paste..."})

        from playwright.async_api import async_playwright

        urls: list[str] = []
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True)
            ctx = await browser.new_context()
            page = await ctx.new_page()
            urls = await PrivateBinParser.extract(page, job.paste_url)
            await browser.close()

        job.total_links = len(urls)
        await _broadcast(job.id, {"type": "status", "status": "resolving", "total": len(urls), "message": f"Found {len(urls)} links"})

        if not urls:
            job.status = "error"
            await _broadcast(job.id, {"type": "error", "message": "No links found in paste"})
            return

        # Resolve links
        job.status = "resolving"
        resolved = await resolve_links(urls, concurrency=3, headless=True)
        job.resolved = len(resolved)
        job.resolved_files = [
            {"filename": r.filename, "direct_url": r.direct_url, "original_url": r.original_url}
            for r in resolved
        ]

        for r in resolved:
            await _broadcast(job.id, {"type": "resolved", "filename": r.filename, "url": r.direct_url[:80] + "..."})

        if not resolved:
            job.status = "error"
            await _broadcast(job.id, {"type": "error", "message": "No links could be resolved"})
            return

        # Download
        job.status = "downloading"
        dest = Path(job.output_dir).expanduser().resolve()
        dest.mkdir(parents=True, exist_ok=True)

        sem = asyncio.Semaphore(2)

        async def _dl_one(rf: ResolvedFile) -> None:
            async with sem:
                try:
                    await _broadcast(job.id, {"type": "download_start", "filename": rf.filename})
                    path = await download_file(rf.direct_url, dest, rf.filename, connections=16)
                    job.downloaded += 1
                    await _broadcast(job.id, {"type": "download_done", "filename": rf.filename, "path": str(path)})
                except Exception as e:
                    job.failed += 1
                    await _broadcast(job.id, {"type": "download_fail", "filename": rf.filename, "error": str(e)})

        await asyncio.gather(*[_dl_one(rf) for rf in resolved])
        job.status = "done"
        await _broadcast(job.id, {"type": "status", "status": "done", "message": f"Done! {job.downloaded} downloaded, {job.failed} failed"})

    except Exception as e:
        job.status = "error"
        await _broadcast(job.id, {"type": "error", "message": str(e)})


# ---------------------------------------------------------------------------
# FastAPI app
# ---------------------------------------------------------------------------

@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    yield
    for job in _jobs.values():
        if job.task and not job.task.done():
            job.task.cancel()


app = FastAPI(title="bulkdl dashboard", lifespan=_lifespan)


@app.get("/", response_class=HTMLResponse)
async def index() -> str:
    return INDEX_HTML


@app.post("/api/download")
async def api_download(paste_url: str, output_dir: str = "./downloads") -> dict:
    job_id = str(uuid.uuid4())[:8]
    job = Job(id=job_id, paste_url=paste_url, output_dir=output_dir)
    _jobs[job_id] = job
    job.task = asyncio.create_task(_worker(job))
    return {"job_id": job_id, "status": "queued"}


@app.get("/api/jobs")
async def api_jobs() -> list[dict]:
    return [
        {
            "id": j.id,
            "status": j.status,
            "paste_url": j.paste_url,
            "total_links": j.total_links,
            "resolved": j.resolved,
            "downloaded": j.downloaded,
            "failed": j.failed,
        }
        for j in _jobs.values()
    ]


@app.get("/api/jobs/{job_id}")
async def api_job(job_id: str) -> dict | None:
    j = _jobs.get(job_id)
    if not j:
        return None
    return {
        "id": j.id,
        "status": j.status,
        "paste_url": j.paste_url,
        "total_links": j.total_links,
        "resolved": j.resolved,
        "downloaded": j.downloaded,
        "failed": j.failed,
        "resolved_files": j.resolved_files,
    }


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket) -> None:
    await ws.accept()
    _connections.add(ws)
    try:
        for j in _jobs.values():
            await _send(ws, j.id, {"type": "status", "status": j.status, "total": j.total_links, "resolved": j.resolved, "downloaded": j.downloaded, "failed": j.failed})
        while True:
            data = await ws.receive_text()
            msg = json.loads(data)
            if msg.get("action") == "download":
                paste_url = msg.get("paste_url", "")
                output_dir = msg.get("output_dir", "./downloads")
                if not paste_url:
                    await ws.send_json({"type": "error", "message": "No paste URL provided"})
                    continue
                job_id = str(uuid.uuid4())[:8]
                job = Job(id=job_id, paste_url=paste_url, output_dir=output_dir)
                _jobs[job_id] = job
                job.task = asyncio.create_task(_worker(job))
                await _send(ws, job_id, {"type": "status", "status": "queued"})
    except WebSocketDisconnect:
        _connections.discard(ws)
    except Exception:
        _connections.discard(ws)


# ---------------------------------------------------------------------------
# HTML frontend
# ---------------------------------------------------------------------------

INDEX_HTML = """
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>bulkdl dashboard</title>
<style>
:root {
  --bg: #0d1117;
  --bg2: #161b22;
  --fg: #c9d1d9;
  --accent: #58a6ff;
  --accent2: #238636;
  --danger: #f85149;
  --warn: #d29922;
  --border: #30363d;
  --radius: 10px;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
  background: var(--bg);
  color: var(--fg);
  min-height: 100vh;
}
.container { max-width: 900px; margin: 0 auto; padding: 40px 20px; }
h1 { margin: 0 0 8px; font-size: 2rem; }
h1 span { color: var(--accent); }
p.sub { margin: 0 0 30px; color: #8b949e; }
.card {
  background: var(--bg2);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 24px;
  margin-bottom: 20px;
}
input[type="text"] {
  width: 100%;
  padding: 12px 14px;
  font-size: 1rem;
  background: var(--bg);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  color: var(--fg);
  outline: none;
}
input[type="text"]:focus { border-color: var(--accent); }
.row { display: flex; gap: 12px; margin-top: 14px; }
button {
  padding: 12px 22px;
  font-size: 1rem;
  font-weight: 600;
  border: none;
  border-radius: var(--radius);
  cursor: pointer;
  transition: opacity .2s;
}
button:hover { opacity: .85; }
.btn-primary { background: var(--accent2); color: #fff; }
.btn-secondary { background: var(--bg); color: var(--fg); border: 1px solid var(--border); }
.status {
  margin-top: 14px;
  padding: 12px;
  border-radius: var(--radius);
  font-size: .9rem;
  display: none;
}
.status.show { display: block; }
.status.info { background: rgba(88,166,255,.1); border: 1px solid var(--accent); }
.status.success { background: rgba(35,134,54,.15); border: 1px solid var(--accent2); }
.status.error { background: rgba(248,81,73,.1); border: 1px solid var(--danger); }
.status.warn { background: rgba(210,153,34,.1); border: 1px solid var(--warn); }

.jobs { margin-top: 20px; }
.job {
  background: var(--bg2);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 16px;
  margin-bottom: 12px;
}
.job-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; }
.job-id { font-family: monospace; color: var(--accent); font-size: .85rem; }
.job-status {
  font-size: .75rem;
  text-transform: uppercase;
  font-weight: 700;
  padding: 4px 10px;
  border-radius: 20px;
  letter-spacing: .5px;
}
.status-queued { background: rgba(139,148,158,.15); color: #8b949e; }
.status-parsing { background: rgba(88,166,255,.1); color: var(--accent); }
.status-resolving { background: rgba(88,166,255,.15); color: var(--accent); }
.status-downloading { background: rgba(210,153,34,.15); color: var(--warn); }
.status-done { background: rgba(35,134,54,.15); color: var(--accent2); }
.status-error { background: rgba(248,81,73,.15); color: var(--danger); }

.progress-bar {
  height: 8px;
  background: var(--bg);
  border-radius: 4px;
  overflow: hidden;
  margin: 8px 0;
}
.progress-fill {
  height: 100%;
  background: linear-gradient(90deg, var(--accent), var(--accent2));
  width: 0%;
  transition: width .3s ease;
}
.files { margin-top: 10px; font-size: .85rem; max-height: 300px; overflow-y: auto; }
.file { display: flex; justify-content: space-between; padding: 4px 0; border-bottom: 1px solid var(--border); }
.file:last-child { border-bottom: none; }
.file-name { color: var(--fg); word-break: break-all; }
.file-state { font-size: .75rem; padding: 2px 8px; border-radius: 4px; flex-shrink: 0; margin-left: 8px; }
.state-resolved { background: rgba(88,166,255,.1); color: var(--accent); }
.state-downloading { background: rgba(210,153,34,.1); color: var(--warn); }
.state-done { background: rgba(35,134,54,.1); color: var(--accent2); }
.state-fail { background: rgba(248,81,73,.1); color: var(--danger); }

.stats { display: flex; gap: 20px; margin-top: 8px; font-size: .85rem; color: #8b949e; flex-wrap: wrap; }
</style>
</head>
<body>
<div class="container">
  <h1><span>bulk</span>dl dashboard</h1>
  <p class="sub">Paste a PrivateBin link, press download, watch it work.</p>

  <div class="card">
    <input type="text" id="pasteUrl" placeholder="https://paste.fitgirl-repacks.site/?..." autocomplete="off">
    <div class="row">
      <button class="btn-primary" id="btnDownload" onclick="startDownload()">Download</button>
      <button class="btn-secondary" onclick="clearAll()">Clear</button>
    </div>
    <div class="status" id="status"></div>
  </div>

  <div class="jobs" id="jobs"></div>
</div>

<script>
const ws = new WebSocket(`ws://${location.host}/ws`);
const jobs = {};

ws.onopen = () => console.log('ws connected');
ws.onmessage = (ev) => {
  const data = JSON.parse(ev.data);
  updateJob(data.job_id, data);
};
ws.onclose = () => {
  setStatus('WebSocket disconnected. Refresh to reconnect.', 'error');
};

function setStatus(msg, type='info') {
  const el = document.getElementById('status');
  el.textContent = msg;
  el.className = 'status show ' + type;
}

function startDownload() {
  const url = document.getElementById('pasteUrl').value.trim();
  if (!url) { setStatus('Paste a URL first!', 'warn'); return; }
  setStatus('Starting...', 'info');
  ws.send(JSON.stringify({ action: 'download', paste_url: url, output_dir: './downloads' }));
  document.getElementById('pasteUrl').value = '';
}

function clearAll() {
  document.getElementById('jobs').innerHTML = '';
  for (const k in jobs) delete jobs[k];
  setStatus('', 'info');
  document.getElementById('status').className = 'status';
}

function updateJob(id, data) {
  if (!jobs[id]) {
    jobs[id] = { files: {}, total: 0, resolved: 0, downloaded: 0, failed: 0 };
    const el = document.createElement('div');
    el.className = 'job';
    el.id = 'job-' + id;
    el.innerHTML = `
      <div class="job-header">
        <span class="job-id">${id}</span>
        <span class="job-status status-queued" id="st-${id}">queued</span>
      </div>
      <div class="progress-bar"><div class="progress-fill" id="prog-${id}"></div></div>
      <div class="stats" id="stats-${id}">Links: 0 | Resolved: 0 | Downloaded: 0 | Failed: 0</div>
      <div class="files" id="files-${id}"></div>
    `;
    document.getElementById('jobs').prepend(el);
  }

  const j = jobs[id];
  const st = document.getElementById('st-' + id);
  const prog = document.getElementById('prog-' + id);
  const stats = document.getElementById('stats-' + id);
  const files = document.getElementById('files-' + id);

  if (data.type === 'status') {
    st.textContent = data.status;
    st.className = 'job-status status-' + data.status;
    if (data.total !== undefined) j.total = data.total;
    if (data.resolved !== undefined) j.resolved = data.resolved;
    if (data.downloaded !== undefined) j.downloaded = data.downloaded;
    if (data.failed !== undefined) j.failed = data.failed;
  }
  if (data.type === 'resolved') {
    j.resolved++;
    j.files[data.filename] = 'resolved';
    const row = document.createElement('div');
    row.className = 'file';
    row.id = 'f-' + id + '-' + encodeURIComponent(data.filename);
    row.innerHTML = `<span class="file-name">${data.filename}</span><span class="file-state state-resolved">resolved</span>`;
    files.appendChild(row);
  }
  if (data.type === 'download_start') {
    j.files[data.filename] = 'downloading';
    const row = document.getElementById('f-' + id + '-' + encodeURIComponent(data.filename));
    if (row) {
      row.querySelector('.file-state').className = 'file-state state-downloading';
      row.querySelector('.file-state').textContent = 'downloading';
    }
  }
  if (data.type === 'download_done') {
    j.downloaded++;
    j.files[data.filename] = 'done';
    const row = document.getElementById('f-' + id + '-' + encodeURIComponent(data.filename));
    if (row) {
      row.querySelector('.file-state').className = 'file-state state-done';
      row.querySelector('.file-state').textContent = 'done';
    }
  }
  if (data.type === 'download_fail') {
    j.failed++;
    j.files[data.filename] = 'fail';
    const row = document.getElementById('f-' + id + '-' + encodeURIComponent(data.filename));
    if (row) {
      row.querySelector('.file-state').className = 'file-state state-fail';
      row.querySelector('.file-state').textContent = 'failed';
    }
  }
  if (data.type === 'error') {
    setStatus(data.message, 'error');
    st.className = 'job-status status-error';
    st.textContent = 'error';
  }

  const totalFiles = j.total || 1;
  const done = j.downloaded + j.failed;
  const pct = Math.round((done / totalFiles) * 100);
  prog.style.width = pct + '%';
  stats.textContent = `Links: ${j.total} | Resolved: ${j.resolved} | Downloaded: ${j.downloaded} | Failed: ${j.failed}`;

  if (data.status === 'done') {
    setStatus(`Job ${id} complete! ${j.downloaded} downloaded, ${j.failed} failed.`, 'success');
  }
}

document.getElementById('pasteUrl').addEventListener('keydown', e => {
  if (e.key === 'Enter') startDownload();
});
</script>
</body>
</html>
"""


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=2323)
