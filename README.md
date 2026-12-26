# termcat-datasets

Download, keep up to date and normalise the open terminology of
[TERMCAT — Terminologia oberta](https://www.termcat.cat/ca/terminologia-oberta) into reusable
datasets (Parquet, TSV, TBX), keeping each repertoire's subject field (e.g. *Activitat parlamentària → Dret*).

## How it works

1. **Catalog**: the index page embeds a JSON-LD `DataCatalog` with every repertoire (≈189): name, field,
   `dateModified`, and HTML/XML download URLs with their licences. Saved to `data/catalog.json`.
2. **Sync**: downloads `https://www.termcat.cat/Thor/files/diccionaris/<slug>.{html,xml}` into `data/raw/<slug>/`,
   using conditional requests (ETag / Last-Modified) so unchanged files are not downloaded again.
   State is kept in `data/manifest.json`.
3. **Build**: writes to `data/out/`:
   - `concepts.parquet`: one row per record (*fitxa*) with field, sub-areas, terms per language, definitions.
   - `pairs.parquet`, `pairs.tsv`: Catalan term ↔ target-language term, with field.
   - `termcat.tbx`: TBX-Basic (ISO 30042) with `subjectField`.
   - `stats.json`; plus `data/reports/crosscheck.tsv` (local HTML↔XML consistency check).

The results are local files in `data/out/`. They can optionally be [published to Hugging Face](#optional-publishing-to-hugging-face).

### Licences

HTML exports are CC BY 3.0; most XML exports are CC BY-ND 3.0 (22 are CC BY). The datasets are built from the HTML,
enriched with definitions/notes/full sub-areas **only** from XMLs licensed CC BY. CC BY-ND XMLs are used only for
the local cross-check and never end up in `data/out/`. Keep `data/` out of git (it is in `.gitignore`).

## Setup

Requires [uv](https://docs.astral.sh/uv/).

```sh
uv sync
```

All commands accept `--data-dir PATH` (or `TERMCAT_DATA_DIR`, default `./data`). `uv run termcat --help` and
`uv run termcat <command> --help` list all options.

## Manual run

```sh
uv run termcat update          # catalog -> sync -> build (first run downloads everything, ~380 files)
cat data/CHANGES.md             # what changed (new/updated/removed repertoires, concept deltas)
cat data/out/stats.json         # counts per repertoire, field and language
```

Or step by step: `uv run termcat catalog`, `uv run termcat sync`, `uv run termcat build`.

## On-demand updates

```sh
uv run termcat catalog --diff                    # what changed upstream (by dateModified), no downloads
uv run termcat sync --dry-run                    # which files would be downloaded (HEAD requests)
uv run termcat update                            # fetch changes; rebuilds only if a file or catalog metadata
                                                 # (field, name, licence) changed ("no changes" otherwise)
uv run termcat update --force                    # rebuild even if nothing changed
uv run termcat sync --only activitatparlamentaria  # refresh one repertoire (repeat --only for more)
uv run termcat sync --force                      # re-download ignoring ETag/Last-Modified
uv run termcat build --field Dret                # subset build -> data/out-subset/ (or --out-dir DIR)
uv run termcat build --only activitatparlamentaria --out-dir /tmp/ap
```

`update` compares against the last build (recorded in `data/state.json`), so changes fetched by a separate
`catalog` or `sync`, and failed builds, are picked up by the next run.

`update` exits with code 2 if some download failed (the previous copy of those files is still used).

Sizes and timings (Dec 2026): 189 repertoires, ~460 MB raw; a sync of unchanged data takes ~3.5 min (378 conditional
requests, 0.5 s apart, tune with `--delay`); a full build ~1.5 min and ~2 GB RAM; ~298k concepts, ~1.6M pairs.
`data/reports/crosscheck.tsv` lists records present in the XML but missing from the HTML export (they are added
from the XML only when the XML is CC BY) and any HTML cells the parser could not place (`unparsed_html`).

## Periodic updates

`scripts/update.sh` runs `termcat update` with a lock (`flock`, so runs never overlap) and logs to
`data/logs/update-*.log`.
Extra arguments are passed through (e.g. `scripts/update.sh --force`).

Cron (weekly, Monday 04:00) — `crontab -e`:

```cron
0 4 * * 1  cd /path/to/termcat-datasets && scripts/update.sh >/dev/null 2>&1
```

(cron has a minimal `PATH`; if `uv` is not found, add `PATH=$HOME/.local/bin:/usr/bin:/bin` at the top of the crontab.)

systemd user timer — `~/.config/systemd/user/termcat-update.service`:

```ini
[Unit]
Description=Update TERMCAT datasets

[Service]
Type=oneshot
WorkingDirectory=/path/to/termcat-datasets
Environment=PATH=%h/.local/bin:/usr/bin:/bin
ExecStart=/path/to/termcat-datasets/scripts/update.sh
```

`~/.config/systemd/user/termcat-update.timer`:

```ini
[Unit]
Description=Weekly TERMCAT datasets update

[Timer]
OnCalendar=Mon *-*-* 04:00
Persistent=true

[Install]
WantedBy=timers.target
```

```sh
systemctl --user daemon-reload && systemctl --user enable --now termcat-update.timer
systemctl --user start termcat-update.service   # run now, on demand
journalctl --user -u termcat-update.service     # logs
```

## Using the data

```python
import pyarrow.parquet as pq
pairs = pq.read_table("data/out/pairs.parquet").to_pandas()
dret_es = pairs[(pairs.field == "Dret") & (pairs.tgt_lang == "es")]
```

Pseudo-languages in `concepts.terms`: `SC` (Catalan sign language video link), `cod` (codes such as E-numbers);
they are excluded from `pairs` and TBX.

## Optional: publishing to Hugging Face

`data/out/` can be uploaded, with a generated dataset card, to a Hugging Face dataset repo. Nothing is uploaded
unless you ask for it as follows:

```sh
uv run hf auth login                              # or set HF_TOKEN
export HF_REPO_ID=<user-or-org>/<dataset>         # or pass --repo-id
uv run termcat push                               # upload the current build (--private creates a private repo)
uv run termcat update --push                      # update, then upload if the repo lacks the current build
```

For periodic runs, `scripts/update.sh` adds `--push` whenever `HF_REPO_ID` is set in its environment.

## Development

```sh
uv run pytest
```
