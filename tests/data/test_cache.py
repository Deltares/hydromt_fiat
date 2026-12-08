import shutil
import zlib
from pathlib import Path
from typing import Callable

import pytest
from pytest_mock import MockerFixture

from hydromt_fiat.data.cache import cacheit

URL = "http://localhost/data/tmp.txt.gz"


def _download_from(source: Path) -> Callable[[str, Path], None]:
    # Mimic the download function by copying a local file
    def _download(url: str, file: Path) -> None:
        shutil.copy(source, file)

    return _download


def test_cacheit(
    tmp_path: Path,
    mocker: MockerFixture,
    tmp_json: Path,
):
    mocker.patch(
        "hydromt_fiat.data.cache.get_fileheader", return_value=tmp_json.read_bytes()
    )
    mocker.patch("hydromt_fiat.data.cache.sniff", return_value=(None, None))
    mock_download = mocker.patch(
        "hydromt_fiat.data.cache.download", side_effect=_download_from(tmp_json)
    )
    cache_dir = Path(tmp_path, "cache")
    cache_dir.mkdir()
    # Call the function
    out = cacheit(uri="http://localhost/data/tmp.json", cache_dir=cache_dir)
    # Assert the output
    mock_download.assert_called_once()
    assert out == Path(cache_dir, "tmp.json")
    assert out.read_bytes() == tmp_json.read_bytes()


def test_cacheit_compressed(
    tmp_path: Path,
    tmp_compressed: Callable[[str], Path],
    local_server: str,
):
    file = tmp_compressed("gzip")
    cache_dir = Path(tmp_path, "cache")
    cache_dir.mkdir()
    # Call the function
    out = cacheit(uri=f"{local_server}/{file.name}", cache_dir=cache_dir)
    # Assert the output, decompressed and the compressed file removed
    assert out == Path(cache_dir, "tmp.txt")
    assert out.read_text() == "Spooky ghost!"
    assert not Path(cache_dir, "tmp.txt.gz").exists()


def test_cacheit_exists(
    tmp_path: Path,
    mocker: MockerFixture,
    tmp_compressed: Callable[[str], Path],
):
    file = tmp_compressed("gzip")
    mocker.patch(
        "hydromt_fiat.data.cache.get_fileheader", return_value=file.read_bytes()
    )
    mock_download = mocker.patch("hydromt_fiat.data.cache.download")
    cache_dir = Path(tmp_path, "cache")
    cache_dir.mkdir()
    cached = Path(cache_dir, "tmp.txt")
    cached.write_text("Cached ghost!")
    # Call the function
    out = cacheit(uri=URL, cache_dir=cache_dir)
    # Assert the output, nothing is downloaded
    mock_download.assert_not_called()
    assert out == cached
    assert out.read_text() == "Cached ghost!"


def test_cacheit_errors(
    tmp_path: Path,
    mocker: MockerFixture,
    tmp_compressed: Callable[[str], Path],
):
    file = tmp_compressed("gzip")
    corrupt = Path(tmp_path, "corrupt.gz")
    corrupt.write_bytes(file.read_bytes()[:10] + b"\x00" * 64)
    mocker.patch(
        "hydromt_fiat.data.cache.get_fileheader", return_value=file.read_bytes()
    )
    mocker.patch(
        "hydromt_fiat.data.cache.download", side_effect=_download_from(corrupt)
    )
    cache_dir = Path(tmp_path, "cache")
    cache_dir.mkdir()
    # The data cannot be decompressed
    with pytest.raises(zlib.error):
        cacheit(uri=URL, cache_dir=cache_dir)
    # Assert no partly decompressed file is left behind
    assert not Path(cache_dir, "tmp.txt").exists()
