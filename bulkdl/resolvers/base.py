"""Base class for file-hoster resolvers."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

from playwright.async_api import Page


@dataclass
class ResolvedFile:
    """A resolved direct-download URL with metadata."""

    direct_url: str
    filename: str
    size_bytes: int | None = None
    original_url: str = ""


class BaseResolver(ABC):
    """Navigate a hoster's download page and extract the direct download URL."""

    @staticmethod
    @abstractmethod
    def can_handle(url: str) -> bool:
        """Return True if this resolver knows how to handle *url*."""
        ...

    @staticmethod
    @abstractmethod
    async def resolve(page: Page, url: str) -> ResolvedFile:
        """Open *url* in *page*, walk through the download flow, return a
        :class:`ResolvedFile` with the direct-download URL."""
        ...
