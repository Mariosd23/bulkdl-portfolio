"""Extract download links from PrivateBin paste pages using Playwright."""

from __future__ import annotations

import re
from urllib.parse import urlparse

from playwright.async_api import Page


class PrivateBinParser:
    """Open an encrypted PrivateBin paste in a real browser and scrape links."""

    PASTE_HOSTS = {
        "paste.fitgirl-repacks.site",
        "privatebin.net",
        "bin.disroot.org",
        "paste.centos.org",
    }

    @classmethod
    def can_handle(cls, url: str) -> bool:
        host = urlparse(url).hostname or ""
        if host in cls.PASTE_HOSTS:
            return True
        return "privatebin" in host or "paste" in host

    @staticmethod
    async def extract(page: Page, url: str) -> list[str]:
        """Navigate to *url* in *page*, wait for decryption, return all links."""
        await page.goto(url, wait_until="networkidle", timeout=30_000)
        # PrivateBin decrypts client-side; wait for the paste content to appear
        await page.wait_for_selector("article, #prettyprint, .well, #pasteContent",
                                     timeout=15_000)
        # Grab every <a> whose href looks like a file-hoster link
        anchors = await page.query_selector_all("article a[href], #prettyprint a[href]")
        links: list[str] = []
        for a in anchors:
            href = await a.get_attribute("href")
            if href and re.match(r"https?://", href):
                links.append(href)
        return links
