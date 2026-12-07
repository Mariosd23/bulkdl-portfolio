"""Resolver for fuckingfast.co — supports its HTMX and legacy download flows."""

from __future__ import annotations

import re
from urllib.parse import urljoin, urlparse

from playwright.async_api import Page

from bulkdl.resolvers.base import BaseResolver, ResolvedFile

# Legacy pages embedded the URL in window.open("https://dl.fuckingfast.co/dl/...").
DL_URL_RE = re.compile(r'window\.open\("(https://dl\.fuckingfast\.co/dl/[^"]+)"\)')


class FuckingfastResolver(BaseResolver):
    """Extract the direct URL without clicking the ad-supported download button."""

    @staticmethod
    def can_handle(url: str) -> bool:
        return "fuckingfast.co" in (urlparse(url).hostname or "")

    @staticmethod
    async def resolve(page: Page, url: str) -> ResolvedFile:
        # Filename is typically in the page title or URL fragment.
        frag = urlparse(url).fragment
        filename = frag if frag else urlparse(url).path.rsplit("/", 1)[-1]

        await page.goto(url, wait_until="domcontentloaded", timeout=30_000)

        # Current pages use HTMX: POSTing the button's hx-post URL returns the
        # direct link in the HX-Redirect response header. Run fetch inside the
        # page so Cloudflare sees the same browser, cookies, and request headers
        # as a normal click; Playwright's separate API request client gets a 403.
        direct_url = None
        trigger = page.locator("[hx-post$='/go']").first
        if await trigger.count():
            post_url = await trigger.get_attribute("hx-post")
            if post_url:
                result = await page.evaluate(
                    """async (postUrl) => {
                        const response = await fetch(postUrl, {
                            method: 'POST',
                            headers: {'HX-Request': 'true'},
                        });
                        return {
                            status: response.status,
                            directUrl: response.headers.get('hx-redirect'),
                        };
                    }""",
                    urljoin(url, post_url),
                )
                if result["status"] != 200:
                    raise RuntimeError(
                        f"FuckingFast download request failed with HTTP {result['status']} for {url}"
                    )
                direct_url = result["directUrl"]

        # Keep compatibility with older pages that still expose inline JS.
        if not direct_url:
            content = await page.content()
            match = DL_URL_RE.search(content)
            if match:
                direct_url = match.group(1)

        if not direct_url:
            raise RuntimeError(f"Could not resolve dl.fuckingfast.co URL for {url}")

        # Try to get the displayed filename.
        try:
            title = await page.title()
            if title and len(title) > 3:
                filename = title
        except Exception:
            pass

        return ResolvedFile(
            direct_url=direct_url,
            filename=filename,
            original_url=url,
        )
