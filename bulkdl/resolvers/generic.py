"""Generic fallback resolver — clicks the most prominent download button."""

from __future__ import annotations

import asyncio
from urllib.parse import urlparse

from playwright.async_api import Download, Page

from bulkdl.resolvers.base import BaseResolver, ResolvedFile


class GenericResolver(BaseResolver):
    """Fallback resolver: looks for any download button / link on the page."""

    @staticmethod
    def can_handle(_url: str) -> bool:
        return True  # always matches as fallback

    @staticmethod
    async def resolve(page: Page, url: str) -> ResolvedFile:
        path = urlparse(url).path
        filename = path.rsplit("/", 1)[-1] if "/" in path else "download"

        await page.goto(url, wait_until="networkidle", timeout=30_000)
        await page.evaluate("window.open = () => null;")

        download_url: str | None = None

        async def _capture(dl: Download) -> None:
            nonlocal download_url
            download_url = dl.url

        page.on("download", _capture)

        # Try common download button selectors
        for sel in [
            "button:has-text('Download')",
            "a:has-text('Download')",
            "a[download]",
            "a[href*='/dl/']",
            "a[href*='download']",
        ]:
            loc = page.locator(sel).first
            if await loc.count():
                await loc.click()
                for _ in range(20):
                    if download_url:
                        break
                    await asyncio.sleep(0.5)
                if download_url:
                    break

        if not download_url:
            raise RuntimeError(f"Could not resolve direct URL for {url}")

        return ResolvedFile(
            direct_url=download_url,
            filename=filename,
            original_url=url,
        )
