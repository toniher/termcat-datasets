import hashlib
import io
import zipfile

import httpx
import pytest

from termcat_datasets import dictionary

AFF = "SET UTF-8\r\nFLAG long\r\nSFX 00 Y 1\r\nSFX 00 ar ava ar\r\n"
DIC = "3\r\ncalcular/00\r\nsense\r\nOxford\r\n"


@pytest.fixture
def server(monkeypatch):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("catalan.aff", AFF)
        z.writestr("catalan.dic", DIC)
        z.writestr("../evil.txt", "x")
    monkeypatch.setattr(dictionary, "SHA256", hashlib.sha256(buf.getvalue()).hexdigest())
    calls = []

    def client():
        return httpx.Client(transport=httpx.MockTransport(
            lambda req: calls.append(req.url) or httpx.Response(200, content=buf.getvalue())))
    return client, calls


def test_download_once_and_lookup(server, tmp_path):
    client, calls = server
    where = dictionary.ensure_dictionary(tmp_path / "dict", client())
    dictionary.ensure_dictionary(where, client())
    assert len(calls) == 1 and sorted(p.name for p in where.iterdir()) == ["catalan.aff", "catalan.dic"]
    is_catalan = dictionary.load_dictionary(where)
    assert all(map(is_catalan, ["calculava", "Sense", "SENSE", "Oxford"]))
    assert not is_catalan("machine")


def test_wrong_checksum_is_rejected(server, tmp_path, monkeypatch):
    monkeypatch.setattr(dictionary, "SHA256", "0" * 64)
    with pytest.raises(ValueError, match="SHA-256"):
        dictionary.ensure_dictionary(tmp_path, server[0]())
    assert not dictionary.has_dictionary(tmp_path)


def test_update_reports_a_failed_dictionary_download(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from termcat_datasets import cli

    def fail(directory):
        raise httpx.ConnectError("offline")

    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "concepts.parquet").touch()
    (tmp_path / "state.json").write_text('{"complete": true}')  # last build finished
    monkeypatch.setattr(cli, "sync", lambda **kw: {"failed": []})
    monkeypatch.setattr(dictionary, "ensure_dictionary", fail)
    r = CliRunner().invoke(cli.app, ["update", "--data-dir", str(tmp_path)])
    assert r.exit_code == 2 and "no changes" in r.output and "offline" in r.output
