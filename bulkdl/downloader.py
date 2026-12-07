"""Fast file downloader with multi-connection support and progress tracking.

Uses aria2c when available (best performance: 16 connections per file),
falls back to httpx streaming with resume support.
"""

from __future__ import annotations

import asyncio
import shutil
import subprocess
from pathlib import Path

import httpx
from rich.progress import (
    BarColumn,
    DownloadColumn,
    Progress,
    TaskID,
    TextColumn,
    TimeRemainingColumn,
    TransferSpeedColumn,
)

# Shared progress bar instance — created once in CLI
progress: Progress | None = None


def _has_aria2c() -> bool:
    return shutil.which("aria2c") is not None


async def download_aria2c(
    url: str,
    dest: Path,
    filename: str,
    connections: int = 16,
    task_id: TaskID | None = None,
) -> Path:
    """Download *url* to *dest/filename* using aria2c for maximum speed."""
    dest.mkdir(parents=True, exist_ok=True)
    cmd = [
        "aria2c",
        "--dir", str(dest),
        "--out", filename,
        f"--split={connections}",
        f"--max-connection-per-server={connections}",
        "--min-split-size=1M",
        "--continue=true",
        "--auto-file-renaming=false",
        "--allow-overwrite=true",
        "--summary-interval=1",
        "--console-log-level=error",
        "--download-result=hide",
        url,
    ]

    async def run(command: list[str]) -> tuple[int, bytes, bytes]:
        proc = await asyncio.create_subprocess_exec(
            *command,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout, stderr = await proc.communicate()
        except asyncio.CancelledError:
            proc.kill()
            await proc.wait()
            raise
        return proc.returncode, stdout, stderr

    returncode, stdout, stderr = await run(cmd)
    error_text = (stdout + stderr).decode(errors="replace")

    # Some FuckingFast responses ignore the requested range end and return
    # everything through EOF. Aria2 rejects that response for segmented
    # downloads. Restart only this file with one connection and no stale
    # multi-connection control file, whose saved ranges would fail again.
    if returncode != 0 and "Invalid range header" in error_text:
        control_file = dest / f"{filename}.aria2"
        if control_file.exists():
            control_file.unlink()
        fallback_cmd = cmd.copy()
        fallback_cmd[fallback_cmd.index(f"--split={connections}")] = "--split=1"
        fallback_cmd[
            fallback_cmd.index(f"--max-connection-per-server={connections}")
        ] = "--max-connection-per-server=1"
        fallback_cmd[fallback_cmd.index("--continue=true")] = "--continue=false"
        returncode, stdout, stderr = await run(fallback_cmd)
        error_text = (stdout + stderr).decode(errors="replace")

    if returncode != 0:
        raise RuntimeError(f"aria2c failed (rc={returncode}): {error_text}")
    return dest / filename


async def download_httpx(
    url: str,
    dest: Path,
    filename: str,
    task_id: TaskID | None = None,
) -> Path:
    """Stream-download *url* to *dest/filename* using httpx with resume."""
    dest.mkdir(parents=True, exist_ok=True)
    filepath = dest / filename
    headers: dict[str, str] = {}
    mode = "wb"
    initial = 0

    # Resume support
    if filepath.exists():
        initial = filepath.stat().st_size
        headers["Range"] = f"bytes={initial}-"
        mode = "ab"

    async with httpx.AsyncClient(
        follow_redirects=True, timeout=httpx.Timeout(30, read=300)
    ) as client:
        async with client.stream("GET", url, headers=headers) as resp:
            if resp.status_code == 416:
                # Already fully downloaded
                return filepath
            resp.raise_for_status()

            total = None
            cl = resp.headers.get("content-length")
            if cl:
                total = int(cl) + initial

            if progress and task_id is not None:
                progress.update(task_id, total=total, completed=initial)

            with open(filepath, mode) as f:
                async for chunk in resp.aiter_bytes(chunk_size=1024 * 256):
                    f.write(chunk)
                    if progress and task_id is not None:
                        progress.advance(task_id, len(chunk))

    return filepath


async def download_file(
    url: str,
    dest: Path,
    filename: str,
    connections: int = 16,
    task_id: TaskID | None = None,
) -> Path:
    """Download a file using the best available method."""
    if _has_aria2c():
        return await download_aria2c(url, dest, filename, connections, task_id)
    return await download_httpx(url, dest, filename, task_id)


def make_progress() -> Progress:
    """Create a Rich progress bar for downloads."""
    return Progress(
        TextColumn("[bold blue]{task.fields[fname]}", justify="right"),
        BarColumn(bar_width=30),
        "[progress.percentage]{task.percentage:>3.0f}%",
        DownloadColumn(),
        TransferSpeedColumn(),
        TimeRemainingColumn(),
    )
