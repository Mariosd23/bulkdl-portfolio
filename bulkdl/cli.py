"""CLI entry point for bulkdl."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import click
from rich.console import Console

from bulkdl.core import resolve_links, download_all, run
from bulkdl.parsers.privatebin import PrivateBinParser
from bulkdl.parsers.text import TextParser

console = Console()


async def _collect_urls(sources: tuple[str, ...], paste: str | None) -> list[str]:
    """Gather URLs from all provided sources."""
    urls: list[str] = []

    for src in sources:
        if src.startswith("http://") or src.startswith("https://"):
            if PrivateBinParser.can_handle(src):
                console.print(f"[cyan]Parsing paste:[/cyan] {src}")
                from playwright.async_api import async_playwright

                async with async_playwright() as pw:
                    browser = await pw.chromium.launch(headless=True)
                    ctx = await browser.new_context()
                    page = await ctx.new_page()
                    paste_urls = await PrivateBinParser.extract(page, src)
                    urls.extend(paste_urls)
                    console.print(
                        f"  Found [bold]{len(paste_urls)}[/bold] links in paste"
                    )
                    await browser.close()
            else:
                urls.append(src)
        elif Path(src).is_file():
            console.print(f"[cyan]Reading file:[/cyan] {src}")
            file_urls = TextParser.extract(src)
            urls.extend(file_urls)
            console.print(f"  Found [bold]{len(file_urls)}[/bold] links")
        else:
            urls.append(src)

    if paste:
        console.print(f"[cyan]Parsing paste:[/cyan] {paste}")
        from playwright.async_api import async_playwright

        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True)
            ctx = await browser.new_context()
            page = await ctx.new_page()
            paste_urls = await PrivateBinParser.extract(page, paste)
            urls.extend(paste_urls)
            console.print(f"  Found [bold]{len(paste_urls)}[/bold] links in paste")
            await browser.close()

    if not urls and not sys.stdin.isatty():
        console.print("[cyan]Reading from stdin...[/cyan]")
        stdin_urls = TextParser.extract(sys.stdin.read())
        urls.extend(stdin_urls)

    return urls


@click.command()
@click.argument("sources", nargs=-1)
@click.option("--paste", "-p", help="PrivateBin paste URL to extract links from.")
@click.option("--output", "-o", default="./downloads", type=click.Path(),
              help="Output directory (default: ./downloads).")
@click.option("--connections", "-c", default=16, type=int,
              help="Connections per file for aria2c (default: 16).")
@click.option("--parallel-resolve", "-pr", default=3, type=int,
              help="Max concurrent link resolutions (default: 3).")
@click.option("--parallel-download", "-pd", default=2, type=int,
              help="Max concurrent file downloads (default: 2).")
@click.option("--resolve-only", "-r", is_flag=True,
              help="Only resolve links (print direct URLs, don't download).")
@click.option("--links-file", "-l", type=click.Path(exists=True),
              help="Text file with one URL per line.")
@click.option("--headed", is_flag=True,
              help="Run browser in headed (visible) mode — helps with stubborn Cloudflare.")
def main(
    sources: tuple[str, ...],
    paste: str | None,
    output: str,
    connections: int,
    parallel_resolve: int,
    parallel_download: int,
    resolve_only: bool,
    links_file: str | None,
    headed: bool,
) -> None:
    """bulkdl — Fast batch downloader with Cloudflare bypass.

    \b
    SOURCES can be:
      - Direct file-hoster URLs (datanodes.to, fuckingfast.co, ...)
      - PrivateBin paste URLs (auto-detected, decrypted in-browser)
      - Text files containing URLs (one per line)

    \b
    Examples:
      bulkdl https://paste.fitgirl-repacks.site/?abc123#decryptionKey
      bulkdl --paste https://paste.fitgirl-repacks.site/?abc123#decryptionKey -o ~/Games
      bulkdl -l links.txt -o ~/Downloads
      cat urls.txt | bulkdl -o /data/downloads
      bulkdl --headed https://datanodes.to/abc/file.rar
    """
    console.print("\n[bold blue]bulkdl[/bold blue] — Fast batch downloader\n")

    all_sources = list(sources)
    if links_file:
        all_sources.append(links_file)

    urls = asyncio.run(_collect_urls(tuple(all_sources), paste))

    if not urls:
        console.print("[red]No URLs found. Provide URLs, paste links, or a file.[/red]")
        raise SystemExit(1)

    console.print(f"[bold]{len(urls)}[/bold] URLs to process.\n")

    headless = not headed
    dest = Path(output).expanduser().resolve()

    if resolve_only:
        resolved = asyncio.run(
            resolve_links(urls, concurrency=parallel_resolve, headless=headless)
        )
        for rf in resolved:
            console.print(f"{rf.filename}\t{rf.direct_url}")
    else:
        paths = asyncio.run(
            run(
                urls, dest,
                resolve_concurrency=parallel_resolve,
                download_concurrency=parallel_download,
                connections=connections,
                headless=headless,
            )
        )
        console.print(
            f"[bold green]Done![/bold green] {len(paths)} files saved to {dest}"
        )


if __name__ == "__main__":
    main()
