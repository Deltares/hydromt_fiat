"""Some caching function."""

import logging
import os
from pathlib import Path

from hydromt_fiat.data.compress import decompress_file
from hydromt_fiat.data.request import download
from hydromt_fiat.data.sniff import get_fileheader, sniff

logger = logging.getLogger(f"hydromt.{__name__}")


def cacheit(
    uri: str,
    cache_dir: Path,
) -> Path:
    """Cache data.

    Parameters
    ----------
    uri : str
        The uri to the data source.
    cache_dir : Path
        The caching directory.

    Returns
    -------
    Path
        The path to the cached file.
    """
    header = get_fileheader(uri=uri)
    # Sniff for the type of file
    decompressor, _ = sniff(header)

    file = Path(cache_dir, Path(uri).name)
    out_file = file
    # Check for decompressor
    if decompressor is not None:
        out_file = out_file.with_suffix("")

    # Return if the file is there.
    if out_file.is_file():
        logger.info(f"Using the cached file '{out_file.as_posix()}'")
        return out_file

    # Download the raw file, checks if it's already there as well
    logger.info(f"Caching '{uri}' in '{Path(cache_dir).as_posix()}'")
    download(url=uri, file=file)

    if decompressor is None:
        return file
    # If compressed, decompress
    try:
        decompress_file(file=file, decompressor=decompressor, out_file=out_file)
    except BaseException as e:
        os.unlink(out_file)
        raise e

    # Return the outgoing file path
    return out_file
