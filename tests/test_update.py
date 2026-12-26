"""`termcat update` must rebuild/push whatever the last build/push does not cover."""

import shutil
from pathlib import Path

import pytest

from termcat_datasets import cli, dictionary, hf
from termcat_datasets.catalog import Repertoire, save_catalog
from termcat_datasets.download import save_manifest

FIX = Path(__file__).parent / "fixtures"


@pytest.fixture
def env(tmp_path, monkeypatch):
    class Env:
        data, field, sha, builds, pushes = tmp_path, "Dret", "1", 0, 0

        def update(self, **kw):
            cli.update(data_dir=tmp_path, delay=0, **kw)

    e = Env()
    (tmp_path / "raw/a").mkdir(parents=True)
    shutil.copy(FIX / "sample.html", tmp_path / "raw/a/a.html")

    def refresh(d):
        reps = [Repertoire("a", "A", e.field, "2026-01-01", {"html": {"url": "http://x/a.html", "license": "by"}})]
        save_catalog(reps, d / "catalog.json", "2026-01-01")
        return reps

    def sync_files(client, reps, raw, manifest, **kw):
        save_manifest({"a": {"files": {"html": {"sha256": e.sha}}}}, manifest)
        return {"new": [], "updated": [], "unchanged": ["a"], "removed": [], "failed": []}

    real_build = cli.build_datasets

    def build(*a, **kw):
        e.builds += 1
        return real_build(*a, **kw)

    def push(*a, **kw):
        e.pushes += 1
        return "ok"

    monkeypatch.setattr(cli, "_refresh_catalog", refresh)
    monkeypatch.setattr(cli, "sync_files", sync_files)
    monkeypatch.setattr(cli, "build_datasets", build)
    monkeypatch.setattr(hf, "push", push)
    monkeypatch.setattr(dictionary, "ensure_dictionary", lambda path: None)  # no network
    e.update()
    assert e.builds == 1
    return e


def test_no_changes(env):
    env.update()
    assert env.builds == 1


def test_changes_seen_by_separate_commands(env):
    env.field = "Economia"
    cli.catalog(data_dir=env.data, diff=True)
    env.update()
    assert env.builds == 2
    assert "- metadata: a" in (env.data / "CHANGES.md").read_text()
    env.sha = "2"
    cli.sync(data_dir=env.data)
    env.update()
    assert env.builds == 3
    assert "- updated: a" in (env.data / "CHANGES.md").read_text()
    env.update()
    assert env.builds == 3


def test_failed_build_is_retried(env, monkeypatch):
    def boom(*a, **kw):
        raise RuntimeError("build")

    with monkeypatch.context() as m:
        m.setattr(cli, "build_datasets", boom)
        with pytest.raises(RuntimeError):
            env.update(force=True)
    env.update()
    assert env.builds == 2


def test_failed_push_is_retried_without_rebuild(env, monkeypatch):
    def boom(*a, **kw):
        raise RuntimeError("push")

    with monkeypatch.context() as m:
        m.setattr(hf, "push", boom)
        with pytest.raises(RuntimeError):
            env.update(push_=True, repo_id="u/r")
    env.update(push_=True, repo_id="u/r")
    env.update(push_=True, repo_id="u/r")
    assert (env.builds, env.pushes) == (1, 1)


def test_subset_build_leaves_state_alone(env):
    cli.build(data_dir=env.data, only=["a"])
    env.update()
    assert env.builds == 2  # initial + subset only
