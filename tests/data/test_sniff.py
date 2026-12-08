import gzip
from pathlib import Path
from typing import Callable

import pytest

from hydromt_fiat.data.sniff import get_fileheader, sniff
from hydromt_fiat.data.unpack import untar


def test_get_fileheader(tmp_json: Path):
    # Call the function
    header = get_fileheader(tmp_json)
    # Assert the output
    assert header == tmp_json.read_bytes()


def test_get_fileheader_http(tmp_compressed: Callable[[str], Path], local_server: str):
    file = tmp_compressed("gzip")
    # Call the function with a url
    header = get_fileheader(f"{local_server}/{file.name}")
    # Assert the output
    assert header == file.read_bytes()


def test_get_fileheader_str(tmp_json: Path):
    # Call the function with a string uri
    header = get_fileheader(tmp_json.as_posix())
    # Assert the output
    assert header == tmp_json.read_bytes()


def test_get_fileheader_truncated(tmp_path: Path):
    p = Path(tmp_path, "large.bin")
    p.write_bytes(b"\x00" * 1024)
    # Call the function
    header = get_fileheader(p)
    # Assert the output, only the first 512 bytes
    assert len(header) == 512


@pytest.mark.parametrize("name", ["bzip2", "gzip", "lz4", "xz"])
def test_sniff(
    name: str,
    tmp_compressed: Callable[[str], Path],
):
    file = tmp_compressed(name)
    # Call the function
    decompressor, unpacker = sniff(file.read_bytes())
    # Assert the output
    assert decompressor.decompress(file.read_bytes()) == b"Spooky ghost!"
    assert unpacker is None  # Compressed, but not an archive


def test_sniff_archive(tmp_tarfile: Path):
    # Call the function
    decompressor, unpacker = sniff(tmp_tarfile.read_bytes())
    # Assert the output
    assert unpacker is untar
    assert decompressor.decompress(tmp_tarfile.read_bytes()) == gzip.decompress(
        tmp_tarfile.read_bytes()
    )


def test_sniff_no_compression(tmp_json: Path):
    # Call the function with data that is not compressed
    decompressor, unpacker = sniff(tmp_json.read_bytes())
    # Assert the output
    assert decompressor is None
    assert unpacker is None
