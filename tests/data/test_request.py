from pathlib import Path

import pytest
import requests

from hydromt_fiat.data.request import download


def test_download(tmp_path: Path, tmp_txt: Path, local_server: str):
    p = Path(tmp_path, "download.txt")
    # Call the function
    download(url=f"{local_server}/{tmp_txt.name}", file=p)
    # Assert the output
    assert p.read_bytes() == tmp_txt.read_bytes()


def test_download_exists(tmp_path: Path, tmp_txt: Path, local_server: str):
    p = Path(tmp_path, "download.txt")
    p.write_bytes(b"Gentle ghost!")  # Same size, different content
    # Call the function
    download(url=f"{local_server}/{tmp_txt.name}", file=p)
    # Assert the file is left as is
    assert p.read_bytes() == b"Gentle ghost!"


def test_download_exists_unequal(tmp_path: Path, tmp_txt: Path, local_server: str):
    p = Path(tmp_path, "download.txt")
    p.write_bytes(b"Friendly")  # Not the same size
    # Call the function
    download(url=f"{local_server}/{tmp_txt.name}", file=p)
    # Assert the file is overwritten
    assert p.read_bytes() == tmp_txt.read_bytes()


def test_download_errors(tmp_path: Path, local_server: str):
    p = Path(tmp_path, "download.txt")
    # A not found url should raise
    with pytest.raises(requests.HTTPError, match="404"):
        download(url=f"{local_server}/missing.txt", file=p)
    assert not p.exists()
