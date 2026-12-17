"""Resolve uri argument for OSM data catalog sources."""

import logging
from pathlib import Path

from hydromt.data_catalog.uri_resolvers import URIResolver

__all__ = ["OSMResolver"]

__hydromt_eps__ = ["OSMResolver"]

logger = logging.getLogger(f"hydromt.{__name__}")


class OSMResolver(URIResolver):
    """Resolve uri argument for OSM data catalog sources."""

    name = "osm_resolver"

    def resolve(self, uri, **kwargs) -> list[str]:
        """Resolve OSM uri argument."""
        uri = Path(uri).stem
        logger.debug(f"Resolved the OSM uri to '{uri}'")
        return [uri]
