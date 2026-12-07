"""Link source parsers — extract download URLs from paste sites, text files, etc."""

from bulkdl.parsers.privatebin import PrivateBinParser
from bulkdl.parsers.text import TextParser

__all__ = ["PrivateBinParser", "TextParser"]
