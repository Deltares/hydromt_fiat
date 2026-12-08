"""Sniff the data."""

from pathlib import Path
from typing import Callable

import fsspec

from hydromt_fiat.data.compress import detect_compressor
from hydromt_fiat.data.unpack import detect_archiver


def get_fileheader(uri: Path | str):
    """Get the file header from whatever source."""
    # Use fsspec to quickly get the information
    fs, fs_uri = fsspec.url_to_fs(uri, mode="rb")
    with fs.open(fs_uri) as reader:
        header = reader.read(512)
    return header


def sniff(header: bytes) -> tuple[Callable | None, Callable | None]:
    """Sniff a file to see whether it's compressed and/ or an archive.

    Parameters
    ----------
    header : bytes
        The header bytes.

    Returns
    -------
    tuple[Callable | None, Callable | None]
        The resulting decompressor and unpacker functions is applicable.
    """
    decompressor, dkwargs = detect_compressor(header)
    if decompressor is not None:
        data = decompressor(**dkwargs).decompress(header)
    unpacker = detect_archiver(data)
    return decompressor(**dkwargs), unpacker
