"""`termcat` command line: catalog | sync | build | push | update."""

import json
import os
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Annotated, Optional

import typer

from . import catalog as cat
from .build import build as build_datasets
from .download import load_manifest, save_manifest, sync as sync_files

app = typer.Typer(add_completion=False, no_args_is_help=True, help=__doc__)

DataDir = Annotated[Path, typer.Option("--data-dir", envvar="TERMCAT_DATA_DIR", help="Working directory for all data.")]
Only = Annotated[Optional[list[str]], typer.Option("--only", help="Repertoire slug (repeatable), e.g. activitatparlamentaria.")]
Field = Annotated[Optional[list[str]], typer.Option("--field", help="TERMCAT field (repeatable), e.g. Dret.")]
RepoId = Annotated[Optional[str], typer.Option("--repo-id", envvar="HF_REPO_ID", help="Hugging Face dataset repo, e.g. user/termcat.")]


def _paths(d: Path) -> dict:
    return {"catalog": d / "catalog.json", "manifest": d / "manifest.json", "state": d / "state.json", "raw": d / "raw",
            "out": d / "out", "reports": d / "reports", "changes": d / "CHANGES.md"}


def _refresh_catalog(d: Path) -> list[cat.Repertoire]:
    with cat.make_client() as client:
        reps = cat.fetch_catalog(client)
    cat.save_catalog(reps, _paths(d)["catalog"], date.today().isoformat())
    return reps


def _snapshot(d: Path) -> str:
    return json.loads(_paths(d)["catalog"].read_text())["snapshot"]


def _load_state(p: dict) -> dict:
    """What data/out was built from, and which build each Hub repo has:
    {"inputs", "complete", "built_at", "pushed": {repo_id: built_at}}."""
    return load_manifest(p["state"])


def _inputs(p: dict) -> dict:
    """Everything a build depends on, per repertoire: catalog metadata and raw file hashes."""
    man = load_manifest(p["manifest"])
    return {r.slug: {"meta": [r.name, r.field, r.files],
                     "sha256": {fmt: f["sha256"] for fmt, f in man.get(r.slug, {}).get("files", {}).items()}}
            for r in cat.load_catalog(p["catalog"])}


def _diff_inputs(old: dict, new: dict) -> dict:
    both = sorted(old.keys() & new.keys())
    return {"new": sorted(new.keys() - old.keys()), "removed": sorted(old.keys() - new.keys()),
            "updated": [s for s in both if old[s]["sha256"] != new[s]["sha256"]],
            "metadata": [s for s in both if old[s]["meta"] != new[s]["meta"]]}


@app.command()
def catalog(data_dir: DataDir = Path("data"),
            diff: Annotated[bool, typer.Option(help="Compare live catalog with the last sync (no downloads).")] = False):
    """Fetch the list of repertoires (name, field, date, licences) into data/catalog.json."""
    reps = _refresh_catalog(data_dir)
    fields = sorted({r.field for r in reps})
    typer.echo(f"{len(reps)} repertoires, {len(fields)} fields -> {_paths(data_dir)['catalog']}")
    if diff:
        man = load_manifest(_paths(data_dir)["manifest"])
        live = {r.slug: r for r in reps}
        for s in sorted(live.keys() - man.keys()):
            typer.echo(f"  new       {s}")
        for s in sorted(man.keys() - live.keys()):
            typer.echo(f"  removed   {s}")
        for s in sorted(live.keys() & man.keys()):
            if live[s].date_modified != man[s].get("date_modified"):
                typer.echo(f"  modified  {s}  {man[s].get('date_modified')} -> {live[s].date_modified}")


@app.command()
def sync(data_dir: DataDir = Path("data"), only: Only = None,
         force: Annotated[bool, typer.Option(help="Re-download ignoring ETag/Last-Modified.")] = False,
         dry_run: Annotated[bool, typer.Option(help="Only report what would be downloaded (HEAD requests).")] = False,
         delay: Annotated[float, typer.Option(help="Seconds between requests.")] = 0.5) -> dict:
    """Download new or changed HTML/XML files into data/raw/<slug>/."""
    p = _paths(data_dir)
    reps = _refresh_catalog(data_dir)
    if only and (unknown := set(only) - {r.slug for r in reps}):
        raise typer.BadParameter(f"unknown slug(s): {', '.join(sorted(unknown))}")
    with cat.make_client() as client:
        report = sync_files(client, reps, p["raw"], p["manifest"], only=only, force=force, dry_run=dry_run,
                            delay=delay, log=typer.echo)
    typer.echo(" ".join(f"{k}={len(v)}" for k, v in report.items()) + (" (dry run)" if dry_run else ""))
    return report


@app.command()
def build(data_dir: DataDir = Path("data"), only: Only = None, field: Field = None,
          out_dir: Annotated[Optional[Path], typer.Option(help="Default: data/out, or data/out-subset when filtering.")] = None) -> dict:
    """Parse raw files and write concepts/pairs Parquet, pairs TSV and TBX."""
    p = _paths(data_dir)
    if not p["catalog"].exists():
        raise typer.BadParameter("no catalog yet: run `termcat sync` first")
    out = out_dir or (data_dir / "out-subset" if (only or field) else p["out"])
    main_out = out.resolve() == p["out"].resolve()
    if main_out:  # stays incomplete if the build fails, so `update` rebuilds
        state = {**_load_state(p), "complete": False}
        save_manifest(state, p["state"])
    stats = build_datasets(cat.load_catalog(p["catalog"]), p["raw"], out, p["reports"], _snapshot(data_dir),
                           fields=field, only=only, log=typer.echo)
    typer.echo(f"{stats['repertoires']} repertoires, {stats['concepts']} concepts, {stats['pairs']} pairs, "
               f"{stats['with_definitions']} with definitions, {stats['crosscheck_diffs']} HTML/XML diffs -> {out}")
    if main_out:
        state.update(inputs=_inputs(p), complete=not (only or field),
                     built_at=datetime.now(timezone.utc).isoformat())
        save_manifest(state, p["state"])
    return stats


@app.command()
def push(data_dir: DataDir = Path("data"), repo_id: RepoId = None,
         private: Annotated[bool, typer.Option(help="Create the repo as private.")] = False):
    """Upload data/out to a Hugging Face dataset repo (needs HF_TOKEN or `hf auth login`)."""
    if not repo_id:
        raise typer.BadParameter("set --repo-id or HF_REPO_ID")
    from .hf import push as hf_push
    p = _paths(data_dir)
    typer.echo(hf_push(p["out"], repo_id, private=private, token=os.environ.get("HF_TOKEN")))
    state = _load_state(p)
    if "built_at" in state:
        state.setdefault("pushed", {})[repo_id] = state["built_at"]
        save_manifest(state, p["state"])


def _log_changes(p: dict, report: dict, old: dict, new: dict) -> None:
    lines = [f"## {new['snapshot']}", ""]
    for k in ("new", "updated", "removed", "metadata", "failed"):
        if report.get(k):
            lines.append(f"- {k}: {', '.join(report[k])}")
    lines.append(f"- totals: concepts {old.get('concepts', 0)} -> {new['concepts']}, pairs {old.get('pairs', 0)} -> {new['pairs']}")
    od, nd = old.get("per_dataset", {}), new["per_dataset"]
    for s in sorted(od.keys() | nd.keys()):
        if od.get(s, 0) != nd.get(s, 0):
            lines.append(f"  - {s}: {od.get(s, 0)} -> {nd.get(s, 0)}")
    prev = p["changes"].read_text(encoding="utf-8") if p["changes"].exists() else "# Changes\n\n"
    head, _, rest = prev.partition("\n\n")
    p["changes"].write_text(f"{head}\n\n" + "\n".join(lines) + "\n\n" + rest, encoding="utf-8")


@app.command()
def update(data_dir: DataDir = Path("data"),
           force: Annotated[bool, typer.Option(help="Rebuild (and push) even if nothing changed.")] = False,
           push_: Annotated[bool, typer.Option("--push", help="Push to Hugging Face if the repo lacks the current build.")] = False,
           repo_id: RepoId = None, delay: float = 0.5):
    """catalog -> sync -> build (-> push). Builds or pushes only what the last build or push does not cover."""
    p = _paths(data_dir)
    if push_ and not repo_id:
        raise typer.BadParameter("--push needs --repo-id or HF_REPO_ID")
    report = sync(data_dir=data_dir, only=None, force=False, dry_run=False, delay=delay)
    state = _load_state(p)
    if "inputs" in state:  # report changes since the last build, not just since the last sync
        report.update(_diff_inputs(state["inputs"], _inputs(p)))
    changed = any(report.get(k) for k in ("new", "updated", "removed", "metadata"))
    stale = changed or not state.get("complete") or not (p["out"] / "concepts.parquet").exists()
    if stale or force:
        stats_p = p["out"] / "stats.json"
        old = json.loads(stats_p.read_text()) if stats_p.exists() else {}
        new = build(data_dir=data_dir, only=None, field=None, out_dir=None)
        _log_changes(p, report, old, new)
    else:
        typer.echo("no changes")
    if push_:
        state = _load_state(p)
        if state.get("pushed", {}).get(repo_id) != state["built_at"]:
            push(data_dir=data_dir, repo_id=repo_id, private=False)
    if report["failed"]:
        typer.echo(f"failed downloads: {', '.join(report['failed'])}", err=True)
        raise typer.Exit(2)


def main():
    app()
