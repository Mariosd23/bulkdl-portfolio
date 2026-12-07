"""Resolver for datanodes.to — handles reCAPTCHA + free-download countdown."""

from __future__ import annotations

import asyncio
from urllib.parse import urlparse

from playwright.async_api import Download, Page

from bulkdl.resolvers.base import BaseResolver, ResolvedFile


class DatanodesResolver(BaseResolver):
    """datanodes.to free-download flow:

    1. Visit file page → redirects to ``/download`` with ``file_code`` cookie
    2. Click **Free Download** (1st click eaten by ad popup, 2nd click starts countdown)
    3. Button shows "Preparing... N" countdown (5 s)
    4. Button becomes **Start Download** → click → triggers browser download
    """

    @staticmethod
    def can_handle(url: str) -> bool:
        return "datanodes.to" in (urlparse(url).hostname or "")

    @staticmethod
    async def resolve(page: Page, url: str) -> ResolvedFile:
        path = urlparse(url).path
        filename = path.rsplit("/", 1)[-1] if "/" in path else "download"

        await page.goto(url, wait_until="networkidle", timeout=30_000)

        # Wait for Vue app to render the Free Download button
        btn_sel = "button:has-text('Free Download')"
        await page.wait_for_selector(btn_sel, timeout=15_000)

        btn = page.locator(btn_sel).first

        # First click — opens an ad popup (blocked by our handler).
        # The actual download flow doesn't start on this click.
        await page.evaluate("window.open = () => null;")
        await btn.click()
        await asyncio.sleep(1)

        # Check if countdown already started
        btns = await page.evaluate(
            "() => [...document.querySelectorAll('button')].map(b => b.innerText.trim())"
        )
        still_free = any("Free Download" in b for b in btns)

        if still_free:
            # Second click — this one actually starts the countdown
            await page.evaluate("window.open = () => null;")
            await btn.click()
            await asyncio.sleep(1)

        # Wait for "Start Download" to appear (countdown takes ~5s)
        for _ in range(20):
            btns = await page.evaluate(
                "() => [...document.querySelectorAll('button')].map(b => b.innerText.trim())"
            )
            if any("Start Download" in b for b in btns):
                break
            await asyncio.sleep(1)
        else:
            raise RuntimeError(f"Countdown never finished for {url}")

        # Click Start Download and capture the download URL
        start_btn = page.locator("button:has-text('Start Download')").first
        await page.evaluate("window.open = () => null;")

        try:
            async with page.expect_download(timeout=15_000) as dl_info:
                await start_btn.click()
            dl = await dl_info.value
            direct_url = dl.url
            if dl.suggested_filename:
                filename = dl.suggested_filename
            await dl.cancel()
        except Exception:
            raise RuntimeError(f"Download not triggered for {url}")

        return ResolvedFile(
            direct_url=direct_url,
            filename=filename,
            original_url=url,
        )
