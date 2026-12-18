"""Incremental download of repertoire files with conditional GET (ETag / Last-Modified)."""

import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

from .catalog import Repertoire


def load_manifest(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def save_manifest(manifest: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(manifest, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    tmp.replace(path)


def _get(client: httpx.Client, method: str, url: str, headers: dict, attempts: int = 4) -> httpx.Response:
    for i in range(attempts):
        try:
            r = client.request(method, url, headers=headers)
            if r.status_code < 500:
                return r
        except httpx.TransportError:
            if i == attempts - 1:
                raise
        time.sleep(2**i)
    r.raise_for_status()
    return r


def sync(
    client: httpx.Client,
    reps: list[Repertoire],
    raw_dir: Path,
    manifest_path: Path,
    *,
    only: list[str] | None = None,
    force: bool = False,
    dry_run: bool = False,
    delay: float = 0.5,
    log=print,
) -> dict:
    """Download new/changed files. Returns report {new, updated, unchanged, removed, failed} of slugs."""
    manifest = load_manifest(manifest_path)
    report = {k: [] for k in ("new", "updated", "unchanged", "removed", "failed")}
    targets = [r for r in reps if not only or r.slug in only]
    if not only:
        live = {r.slug for r in reps}
        report["removed"] = sorted(s for s in manifest if s not in live)

    for rep in targets:
        entry = manifest.get(rep.slug, {})
        changed_status = "updated" if entry else "new"
        status = "unchanged"
        try:
            for fmt, info in rep.files.items():
                old = entry.get("files", {}).get(fmt, {})
                path = raw_dir / rep.slug / f"{rep.slug}.{fmt}"
                headers = {}
                if not force and path.exists() and old.get("url") == info["url"]:
                    if old.get("etag"):
                        headers["If-None-Match"] = old["etag"]
                    if old.get("last_modified"):
                        headers["If-Modified-Since"] = old["last_modified"]
                r = _get(client, "HEAD" if dry_run else "GET", info["url"], headers)
                time.sleep(delay)
                if r.status_code == 304 or (dry_run and headers and r.headers.get("etag") == old.get("etag")):
                    continue
                r.raise_for_status()
                if dry_run:
                    status = changed_status
                    continue
                body = r.content
                sha = hashlib.sha256(body).hexdigest()
                if sha != old.get("sha256"):
                    status = changed_status
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(body)
                entry.setdefault("files", {})[fmt] = {
                    "url": info["url"],
                    "license": info["license"],
                    "etag": r.headers.get("etag"),
                    "last_modified": r.headers.get("last-modified"),
                    "sha256": sha,
                    "size": len(body),
                    "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                }
        except httpx.HTTPError as e:
            log(f"  ! {rep.slug}: {e}")
            report["failed"].append(rep.slug)
            continue
        report[status].append(rep.slug)
        if status != "unchanged":
            log(f"  {status:9} {rep.slug}")
        if not dry_run:
            entry.update(name=rep.name, field=rep.field, date_modified=rep.date_modified)
            manifest[rep.slug] = entry
            save_manifest(manifest, manifest_path)  # save per repertoire: interrupted syncs resume

    if not dry_run:
        for slug in report["removed"]:
            manifest.pop(slug, None)
        save_manifest(manifest, manifest_path)
    return report
