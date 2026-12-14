import bz2
import gzip
import json
import lzma
import tarfile
import zipfile
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from typing import Callable, Generator

import lz4.frame
import pytest

from hydromt_fiat.data.get import LIB_DATA_DIR


# File fixtures
@pytest.fixture
def tmp_json(tmp_path: Path) -> Path:
    data = {"foo": "bar", "spooky": "ghost"}
    p = Path(tmp_path, "tmp.json")
    with open(p, "w") as writer:
        json.dump(data, writer)
    return p


@pytest.fixture
def tmp_txt(tmp_path: Path) -> Path:
    p = Path(tmp_path, "tmp.txt")
    with open(p, "w") as writer:
        writer.write("Spooky ghost!")
    return p


## Archive fixtures
@pytest.fixture
def tmp_tarfile(
    tmp_path: Path,
    tmp_json: Path,
    tmp_txt: Path,
) -> Path:
    p = Path(tmp_path, "tmp.tar.gz")
    with tarfile.open(
        p,
        "w:gz",
    ) as writer:
        writer.add(tmp_json, tmp_json.name)
        writer.add(tmp_txt, tmp_txt.name)
    return p


@pytest.fixture
def tmp_zipfile(
    tmp_path: Path,
    tmp_json: Path,
    tmp_txt: Path,
) -> Path:
    p = Path(tmp_path, "tmp.zip")
    with zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as writer:
        writer.write(tmp_json, tmp_json.name)
        writer.write(tmp_txt, tmp_txt.name)
    return p


## Server fixtures
@pytest.fixture
def local_server(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Generator[str, None, None]:
    # Never route the local requests through a (system) proxy
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    # Serve the temporary directory, so any fixture file is available over http
    handler = partial(SimpleHTTPRequestHandler, directory=tmp_path)
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()


## Compression fixtures
@pytest.fixture
def tmp_compressed(
    tmp_path: Path,
    tmp_txt: Path,
) -> Callable[[str], Path]:
    compressors = {
        "bzip2": (bz2.compress, "bz2"),
        "gzip": (gzip.compress, "gz"),
        "lz4": (lz4.frame.compress, "lz4"),
        "xz": (lzma.compress, "xz"),
    }

    def _compressed(name: str) -> Path:
        compressor, suffix = compressors[name]
        p = Path(tmp_path, f"{tmp_txt.name}.{suffix}")
        p.write_bytes(compressor(tmp_txt.read_bytes()))
        return p

    return _compressed


# Data
@pytest.fixture(scope="session")
def registry() -> dict[str, dict[str, str]]:
    with open(Path(LIB_DATA_DIR, "registry.json"), "r") as reader:
        data = json.loads(reader.read())
    return data
