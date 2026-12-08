"""Simple compression module."""

import bz2
import logging
import lzma
import os
import zlib
from enum import Enum
from pathlib import Path
from typing import Any, Protocol

import lz4.frame
from tqdm import tqdm

from hydromt_fiat.utils import BAR_FORMAT

MAGIC = {
    b"BZh": "bzip2",
    b"\x1f\x8b": "gzip",
    b"\x04\x22\x4d\x18": "lz4",
    b"\xfd7zXZ\x00": "xz",
    b"\x28\xb5\x2f\xfd": "zstd",
}

logger = logging.getLogger(f"hydromt.{__name__}")


class Decompressors(Enum):
    """Simple decompressors enum."""

    bzip2 = bz2.BZ2Decompressor
    gzip = zlib.decompressobj
    lz4 = lz4.frame.LZ4FrameDecompressor
    xz = lzma.LZMADecompressor


class DecompressorsKwargs(Enum):
    """Simple decompressors enum."""

    bzip2 = {}
    gzip = {"wbits": 16 + zlib.MAX_WBITS}
    lz4 = {}
    xz = {}


class Decompressor(Protocol):
    """Typing class for decompressors."""

    def decompress(self, data: bytes) -> bytes:
        """Decompress the data."""
        ...


def detect_compressor(
    header: bytes,
) -> tuple[Decompressor, dict[str, Any]] | tuple[None, dict[str, Any]]:
    """Detect compression."""
    if len(header) < 8:
        raise ValueError("Header smaller than 8 bytes")
    for b, c in MAGIC.items():
        if header.startswith(b):
            logger.info(f"Detected {c} compression")
            return (
                getattr(Decompressors, c).value,
                getattr(DecompressorsKwargs, c).value,
            )
    return None, {}


def decompress_file(file: Path, decompressor: Decompressor, out_file: Path) -> None:
    """Decompress data."""
    # Get the size of the compressed data
    size = file.stat().st_size
    logger.info(f"Decompressing {file.name} to {out_file.name}")
    # Decompress the data
    with (
        open(out_file, "wb") as writer,
        open(file, "rb") as reader,
        tqdm(total=size, ascii="-#", ncols=68, bar_format=BAR_FORMAT) as pbar,
    ):
        for data in iter(lambda: reader.read(100 * 1024**2), b""):
            writer.write(decompressor.decompress(data))
            pbar.update(len(data))

    # Unlink the compressed data
    os.unlink(file)
    assert out_file.is_file()
