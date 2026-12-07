"""Download orchestrator — resolves links concurrently then downloads them."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Sequence

from playwright.async_api import Browser, BrowserContext, Page, async_playwright
from rich.console import Console
from rich.table import Table

from bulkdl.downloader import download_file, make_progress
import bulkdl.downloader as dl_mod
from bulkdl.resolvers import get_resolver
from bulkdl.resolvers.base import ResolvedFile
from bulkdl.stealth import CHROMIUM_ARGS, STEALTH_INIT_SCRIPT

console = Console()


async def _make_context(browser: Browser) -> BrowserContext:
    """Create a browser context with stealth settings and ad blocking."""
    ctx = await browser.new_context(
        accept_downloads=True,
        user_agent=(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/125.0.0.0 Safari/537.36"
        ),
        viewport={"width": 1280, "height": 720},
        java_script_enabled=True,
        locale="en-US",
        timezone_id="America/New_York",
    )
    await ctx.add_init_script(STEALTH_INIT_SCRIPT)
    return ctx


async def _resolve_one(
    browser: Browser,
    url: str,
    semaphore: asyncio.Semaphore,
) -> ResolvedFile | None:
    """Resolve a single URL in its own browser context (isolated cookies)."""
    resolver_cls = get_resolver(url)
    async with semaphore:
        ctx = await _make_context(browser)
        page = await ctx.new_page()

        # Block popup windows from ads
        async def _close_popup(popup: Page) -> None:
            try:
                await popup.close()
            except Exception:
                pass

        page.on("popup", _close_popup)

        try:
            resolved = await resolver_cls.resolve(page, url)
            resolved.original_url = url
            console.print(
                f"  [green]OK[/green] {resolved.filename} -> {resolved.direct_url[:80]}..."
            )
            return resolved
        except Exception as e:
            console.print(f"  [red]FAIL[/red] {url}: {e}")
            return None
        finally:
            await ctx.close()


async def resolve_links(
    urls: Sequence[str],
    concurrency: int = 3,
    headless: bool = True,
) -> list[ResolvedFile]:
    """Resolve multiple hoster URLs concurrently using browsers."""
    console.print(f"\n[bold]Resolving {len(urls)} links...[/bold]\n")
    sem = asyncio.Semaphore(concurrency)
    resolved: list[ResolvedFile] = []

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(
            headless=headless,
            args=CHROMIUM_ARGS,
        )
        tasks = [_resolve_one(browser, u, sem) for u in urls]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        for r in results:
            if isinstance(r, ResolvedFile):
                resolved.append(r)
            elif isinstance(r, Exception):
                console.print(f"  [red]FAIL[/red] Error: {r}")
        await browser.close()

    console.print(
        f"\n[bold green]{len(resolved)}/{len(urls)}[/bold green] links resolved.\n"
    )
    return resolved


async def download_all(
    resolved: list[ResolvedFile],
    dest: Path,
    connections: int = 16,
    concurrency: int = 2,
) -> list[Path]:
    """Download all resolved files to *dest* with progress bars."""
    console.print(f"[bold]Downloading {len(resolved)} files to {dest}[/bold]\n")

    prog = make_progress()
    dl_mod.progress = prog
    sem = asyncio.Semaphore(concurrency)
    paths: list[Path] = []

    with prog:
        async def _dl(rf: ResolvedFile) -> Path | None:
            task_id = prog.add_task("download", fname=rf.filename, total=None)
            async with sem:
                try:
                    p = await download_file(
                        rf.direct_url, dest, rf.filename, connections, task_id
                    )
                    prog.update(task_id, completed=prog.tasks[task_id].total or 0)
                    return p
                except Exception as e:
                    prog.update(task_id, description=f"[red]FAIL[/red]")
                    console.print(f"  [red]FAIL[/red] {rf.filename}: {e}")
                    return None

        results = await asyncio.gather(*[_dl(rf) for rf in resolved])
        paths = [p for p in results if p is not None]

    console.print(
        f"\n[bold green]{len(paths)}/{len(resolved)}[/bold green] files downloaded to {dest}\n"
    )
    return paths


async def run(
    urls: list[str],
    dest: Path,
    resolve_concurrency: int = 3,
    download_concurrency: int = 2,
    connections: int = 16,
    headless: bool = True,
) -> list[Path]:
    """Full pipeline: resolve then download."""
    resolved = await resolve_links(urls, concurrency=resolve_concurrency, headless=headless)
    if not resolved:
        console.print("[red]No links could be resolved.[/red]")
        return []

    # Show summary table
    table = Table(title="Resolved Files")
    table.add_column("#", style="dim")
    table.add_column("Filename")
    table.add_column("Direct URL", max_width=60)
    for i, rf in enumerate(resolved, 1):
        table.add_row(str(i), rf.filename, rf.direct_url[:60] + "...")
    console.print(table)
    console.print()

    return await download_all(resolved, dest, connections, download_concurrency)
