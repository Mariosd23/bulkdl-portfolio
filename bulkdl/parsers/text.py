"""Parse download links from a plain-text file (one URL per line)."""

from __future__ import annotations

import re
from pathlib import Path

URL_RE = re.compile(r"https?://\S+")


class TextParser:
    """Read a text file / stdin and return all HTTP(S) URLs found."""

    @staticmethod
    def extract(source: str | Path) -> list[str]:
        text = Path(source).read_text() if Path(source).is_file() else source
        return URL_RE.findall(text)
