import bz2
import lzma
import zlib
from pathlib import Path
from typing import Callable

import lz4.frame
import pytest

from hydromt_fiat.data.compress import decompress_file, detect_compressor


@pytest.mark.parametrize(
    ("name", "decompressor", "kwargs"),
    [
        ("bzip2", bz2.BZ2Decompressor, {}),
        ("gzip", zlib.decompressobj, {"wbits": 16 + zlib.MAX_WBITS}),
        ("lz4", lz4.frame.LZ4FrameDecompressor, {}),
        ("xz", lzma.LZMADecompressor, {}),
    ],
)
def test_detect_compressor(
    name: str,
    decompressor: Callable,
    kwargs: dict,
    tmp_compressed: Callable[[str], Path],
):
    header = tmp_compressed(name).read_bytes()
    # Call the function
    d, k = detect_compressor(header)
    # Assert the output
    assert d is decompressor
    assert k == kwargs


def test_detect_compressor_no_compression(tmp_json: Path):
    # Call the function with data that is not compressed
    d, k = detect_compressor(tmp_json.read_bytes())
    # Assert the output
    assert d is None
    assert k == {}


def test_detect_compressor_errors():
    # The header is too short to detect anything
    with pytest.raises(
        ValueError,
        match="Header smaller than 8 bytes",
    ):
        detect_compressor(b"\x1f\x8b")


def test_detect_compressor_archive(tmp_zipfile: Path):
    # Call the function with an archive, which is not a compression
    d, k = detect_compressor(tmp_zipfile.read_bytes())
    # Assert the output
    assert d is None
    assert k == {}


@pytest.mark.parametrize("name", ["bzip2", "gzip", "lz4", "xz"])
def test_decompress_file(
    name: str,
    tmp_path: Path,
    tmp_compressed: Callable[[str], Path],
):
    file = tmp_compressed(name)
    out_file = Path(tmp_path, "out.txt")
    decompressor, kwargs = detect_compressor(file.read_bytes())
    # Call the function
    decompress_file(file=file, decompressor=decompressor(**kwargs), out_file=out_file)
    # Assert the output
    assert out_file.read_text() == "Spooky ghost!"
    assert not file.exists()  # The compressed file is removed
