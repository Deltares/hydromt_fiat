"""Data request methods."""

import logging
from pathlib import Path

import requests
from tqdm import tqdm

from hydromt_fiat.utils import BAR_FORMAT

logger = logging.getLogger(f"hydromt.{__name__}")


def download(url: str, file: Path) -> None:
    """Download data to a file.

    Parameters
    ----------
    file : Path
        The file to write to.
    """
    # Download the data with requests
    response = requests.get(url, stream=True)
    response.raise_for_status()

    # Quickly get the total size for the progress bar
    size = int(response.headers.get("content-length", 0))

    # Download in chunks
    flag = file.is_file() and file.stat().st_size == size
    if not flag:
        logger.info(
            f"Downloading {file.name} ({round(size / 1024**2, 2)} MB) to {file.parent}"
        )
        with (
            open(file, "wb") as writer,
            tqdm(total=size, ascii="-#", ncols=68, bar_format=BAR_FORMAT) as pbar,
        ):
            for chunk in response.iter_content(chunk_size=100 * 1024**2):
                chunk_size = writer.write(chunk)
                pbar.update(chunk_size)

    # Assert the output file
    assert file.is_file()
    assert file.stat().st_size == size
