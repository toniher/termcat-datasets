"""Softcatalà's Catalan Hunspell dictionary, used to tell Catalan words from foreign ones.

Downloaded on demand (LGPL 2.1 / GPL 2, https://github.com/Softcatala/catalan-dict-tools); never published with the data.
"""

import hashlib
import io
import os
import zipfile
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path

import httpx

from .catalog import make_client

VERSION = "v3.0.9"
URL = f"https://github.com/Softcatala/catalan-dict-tools/releases/download/{VERSION}/ca-hunspell.zip"
SHA256 = "6080d707a66274e099a5a13cf0e639dab8a400d2b0f57950671a2d5f8c577cb7"
FILES = ("catalan.aff", "catalan.dic")


def cache_dir() -> Path:
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "termcat-datasets" / "dict"


def has_dictionary(directory: Path) -> bool:
    return all((directory / f).exists() for f in FILES)


def ensure_dictionary(directory: Path, client: httpx.Client | None = None) -> Path:
    """Download the dictionary into ``directory`` unless it is already there."""
    if has_dictionary(directory):
        return directory
    with client or make_client() as c:
        r = c.get(URL)
        r.raise_for_status()
    if (sha := hashlib.sha256(r.content).hexdigest()) != SHA256:
        raise ValueError(f"{URL}: unexpected SHA-256 {sha}")
    directory.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        for name in FILES:
            tmp = directory / f"{name}.tmp"
            tmp.write_bytes(z.read(name))
            tmp.replace(directory / name)
    return directory


def load_dictionary(directory: Path) -> Callable[[str], bool]:
    """``is_catalan(word)``, trying the word as written and in lower case."""
    from spylls.hunspell import Dictionary

    d = Dictionary.from_files(str(directory / "catalan"))

    @lru_cache(maxsize=50_000)
    def is_catalan(word: str) -> bool:
        word = word.replace("’", "'")
        return d.lookup(word) or d.lookup(word.lower())

    return is_catalan
