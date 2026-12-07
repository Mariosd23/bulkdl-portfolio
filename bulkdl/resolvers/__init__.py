"""Hoster resolvers — navigate file-hoster pages and extract direct download URLs."""

from bulkdl.resolvers.base import BaseResolver
from bulkdl.resolvers.datanodes import DatanodesResolver
from bulkdl.resolvers.fuckingfast import FuckingfastResolver
from bulkdl.resolvers.generic import GenericResolver

RESOLVERS: list[type[BaseResolver]] = [
    DatanodesResolver,
    FuckingfastResolver,
    GenericResolver,  # fallback
]


def get_resolver(url: str) -> type[BaseResolver]:
    for cls in RESOLVERS:
        if cls.can_handle(url):
            return cls
    return GenericResolver
