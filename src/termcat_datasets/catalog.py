"""Termcat open-terminology catalog, read from the JSON-LD DataCatalog embedded in the index page."""

import json
import re
from dataclasses import asdict, dataclass
from pathlib import PurePosixPath

import httpx

INDEX_URL = "https://www.termcat.cat/ca/terminologia-oberta"
USER_AGENT = "termcat-datasets/0.1 (+https://www.termcat.cat/ca/terminologia-oberta)"
FORMATS = {"text/html": "html", "application/xml": "xml"}

_JSONLD = re.compile(r'<script type="application/ld\+json">(.*?)</script>', re.S)
# Repertoires whose JSON-LD description has an empty or missing "(Field)" part.
FIELD_OVERRIDES = {"dret": "Dret"}
_FIELD = re.compile(r"\(([^()]*)\)\.\s*TERMCAT")


@dataclass
class Repertoire:
    slug: str
    name: str
    field: str
    date_modified: str
    files: dict  # fmt -> {"url": ..., "license": "by" | "by-nd" | ...}

    def license(self, fmt: str) -> str | None:
        return self.files.get(fmt, {}).get("license")


def license_code(url: str) -> str:
    """'https://creativecommons.org/licenses/by-nd/3.0/' -> 'by-nd'."""
    m = re.search(r"/licenses/([^/]+)/", url or "")
    return m.group(1) if m else (url or "unknown")


def parse_catalog(html: str) -> list[Repertoire]:
    data = None
    for block in _JSONLD.findall(html):
        obj = json.loads(block)
        if obj.get("@type") == "DataCatalog":
            data = obj
            break
    if data is None:
        raise RuntimeError("DataCatalog JSON-LD not found in index page; the page layout changed")
    reps = {}
    for ds in data.get("dataset", []):
        fields = _FIELD.findall(ds.get("description", ""))
        files, slug = {}, None
        for dist in ds.get("distribution", []):
            fmt = FORMATS.get(dist.get("encodingFormat"))
            if not fmt:
                continue
            url = dist["contentUrl"]
            slug = slug or PurePosixPath(url).stem
            files[fmt] = {"url": url, "license": license_code(dist.get("license"))}
        if not slug:
            continue
        reps[slug] = Repertoire(
            slug=slug,
            name=ds["name"],
            field=(fields[-1].strip() if fields else "") or FIELD_OVERRIDES.get(slug, ""),
            date_modified=ds.get("dateModified", ""),
            files=files,
        )
    return sorted(reps.values(), key=lambda r: r.slug)


def fetch_catalog(client: httpx.Client) -> list[Repertoire]:
    r = client.get(INDEX_URL)
    r.raise_for_status()
    return parse_catalog(r.text)


def save_catalog(reps: list[Repertoire], path, snapshot: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"source": INDEX_URL, "snapshot": snapshot, "repertoires": [asdict(r) for r in reps]}
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")


def load_catalog(path) -> list[Repertoire]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    return [Repertoire(**r) for r in payload["repertoires"]]


def make_client() -> httpx.Client:
    return httpx.Client(
        headers={"User-Agent": USER_AGENT},
        timeout=httpx.Timeout(60.0, connect=20.0),
        follow_redirects=True,
        transport=httpx.HTTPTransport(retries=3),
    )
