# termcat-datasets

Download, keep up to date and normalise the open terminology of
[TERMCAT — Terminologia oberta](https://www.termcat.cat/ca/terminologia-oberta) into datasets ready for
Hugging Face (Parquet, TSV, TBX), keeping each repertoire's subject field (e.g. *Activitat parlamentària → Dret*).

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
4. **Push**: uploads `data/out/` with a dataset card to a Hugging Face dataset repo.

### Licences

HTML exports are CC BY 3.0; most XML exports are CC BY-ND 3.0 (22 are CC BY). Published data come from the HTML,
enriched with definitions/notes/full sub-areas **only** from XMLs licensed CC BY. CC BY-ND XMLs are used only for
the local cross-check and never published. Keep `data/` out of git (it is in `.gitignore`).

## Setup

Requires [uv](https://docs.astral.sh/uv/).

```sh
uv sync
# only for publishing to Hugging Face:
export HF_REPO_ID=<user-or-org>/termcat-terminologia-oberta
export HF_TOKEN=hf_...            # or run: uv run hf auth login
```

All commands accept `--data-dir PATH` (or `TERMCAT_DATA_DIR`, default `./data`). `uv run termcat --help` and
`uv run termcat <command> --help` list all options.

## Manual run

```sh
uv run termcat update          # catalog -> sync -> build (first run downloads everything, ~380 files)
cat data/CHANGES.md             # what changed (new/updated/removed repertoires, concept deltas)
cat data/out/stats.json         # counts per repertoire, field and language
uv run termcat push             # publish data/out to $HF_REPO_ID (add --private for a test repo)
```

Or step by step: `uv run termcat catalog`, `uv run termcat sync`, `uv run termcat build`, `uv run termcat push`.

## On-demand updates

```sh
uv run termcat catalog --diff                    # what changed upstream (by dateModified), no downloads
uv run termcat sync --dry-run                    # which files would be downloaded (HEAD requests)
uv run termcat update                            # fetch changes; rebuilds only if a file or catalog metadata
                                                 # (field, name, licence) changed ("no changes" otherwise)
uv run termcat update --push                     # same, and publish if something changed
uv run termcat update --force                    # rebuild (and with --push, publish) even if nothing changed
uv run termcat sync --only activitatparlamentaria  # refresh one repertoire (repeat --only for more)
uv run termcat sync --force                      # re-download ignoring ETag/Last-Modified
uv run termcat build --field Dret                # subset build -> data/out-subset/ (or --out-dir DIR)
uv run termcat build --only activitatparlamentaria --out-dir /tmp/ap
```

`update` exits with code 2 if some download failed (the previous copy of those files is still used).

Sizes and timings (Dec 2026): 189 repertoires, ~460 MB raw; a sync of unchanged data takes ~3.5 min (378 conditional
requests, 0.5 s apart, tune with `--delay`); a full build ~1.5 min and ~2 GB RAM; ~298k concepts, ~1.6M pairs.
`data/reports/crosscheck.tsv` lists records present in the XML but missing from the HTML export (they are added
from the XML only when the XML is CC BY) and any HTML cells the parser could not place (`unparsed_html`).

## Periodic updates

### Local (cron or systemd)

`scripts/update.sh` runs `termcat update` with a lock (`flock`, so runs never overlap), logs to
`data/logs/update-*.log`, and adds `--push` when `HF_REPO_ID` is set (publishes only when something changed).
Extra arguments are passed through (e.g. `scripts/update.sh --force`).

Cron (weekly, Monday 04:00) — `crontab -e`:

```cron
0 4 * * 1  cd /path/to/termcat-datasets && HF_REPO_ID=<user>/termcat-terminologia-oberta HF_TOKEN=hf_... scripts/update.sh >/dev/null 2>&1
```

(cron has a minimal `PATH`; if `uv` is not found, add `PATH=$HOME/.local/bin:/usr/bin:/bin` at the top of the crontab.
Prefer storing the token with `uv run hf auth login` over putting it in the crontab.)

systemd user timer — `~/.config/systemd/user/termcat-update.service`:

```ini
[Unit]
Description=Update TERMCAT datasets

[Service]
Type=oneshot
WorkingDirectory=/path/to/termcat-datasets
Environment=PATH=%h/.local/bin:/usr/bin:/bin
Environment=HF_REPO_ID=<user>/termcat-terminologia-oberta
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

### GitHub Actions

`.github/workflows/update.yml` runs weekly and on demand (*Actions → Update TERMCAT datasets → Run workflow*,
with an optional *force* checkbox). It caches `data/` between runs so only changed files are downloaded, and pushes
to Hugging Face only when something changed. Configure in the GitHub repo settings:

- variable `HF_REPO_ID` (Settings → Secrets and variables → Actions → Variables)
- secret `HF_TOKEN` (a Hugging Face token with write access)

Without them the workflow still updates and builds, and uploads `CHANGES.md` and `stats.json` as an artifact.

## Using the data

```python
import pyarrow.parquet as pq
pairs = pq.read_table("data/out/pairs.parquet").to_pandas()
dret_es = pairs[(pairs.field == "Dret") & (pairs.tgt_lang == "es")]
```

Pseudo-languages in `concepts.terms`: `SC` (Catalan sign language video link), `cod` (codes such as E-numbers);
they are excluded from `pairs` and TBX.

## Development

```sh
uv run pytest
RECERCATALA_DIR=... TERMCAT_DATA_DIR=... uv run pytest -m corpus   # full-corpus checks
```

## Terminology discrepancies in Catalan translations
Checks the [Recerca en català](https://zenodo.org/communities/recercatala) corpus (built by its own pipeline) against
TERMCAT, and writes `discrepancies.html` (highlighted) and `discrepancies.tsv` to `data/reports/recercatala/`:

```sh
uv run termcat discrepancies --corpus /path/to/zenodo-dataset-recercatala   # or set RECERCATALA_DIR; --only RECID
```
It reports non-preferred and foreign terms in the Catalan text, and English TERMCAT terms whose Catalan equivalent is
missing from the aligned translation. These are **candidates for review**, not errors. Subject fields per record are in
`src/termcat_datasets/recercatala_fields.tsv`. The reports quote texts under mixed licences: do not publish them.

## Terminology check API
`termcat serve` loads `data/out/concepts.parquet` (Catalan, English and Spanish terms) and serves an HTTP API that
finds TERMCAT terms in Catalan text. It is used by Publia's editor review. Loading takes ~25 s and ~1 GB RAM.

```sh
uv run termcat serve --port 8000                 # needs data/out/concepts.parquet (run `termcat update` first)
HF_REPO_ID=<user>/termcat-terminologia-oberta uv run termcat serve   # or download it from the Hub
curl localhost:8000/fields                       # [{"field": "Dret", "concepts": 12021}, ...]
curl -X POST localhost:8000/check -H 'content-type: application/json' -d '{
  "language": "ca", "fields": ["Dret"], "blocks": [{"id": "b1", "text": "La enmienda oral."}]}'
```
Each match has `block_id`, `start`/`end` (UTF-16 offsets within the block), `original`, `kind`, `replacements`,
`concept_id`, `field`, `repertoire`, `status` (TERMCAT label, e.g. `sin. compl.`), `term_lang`, `definition`,
`source_url` and `license`. Kinds (`kinds` in the request, all by default):
- `nonpreferred`: a Catalan synonym or variant TERMCAT does not prefer (`sin. compl.`, `alt. sin.`, `var. ling.`,
  `den. desest.`, `den. com.`); replacements are the principal Catalan terms;
- `foreign`: an English or Spanish term in Catalan text (skipped when it is also a Catalan form, or is a single token
  shorter than 5 characters); replacements are the principal Catalan terms;
- `info`: a principal Catalan term of a selected field, with several words or a definition; no replacements.

Terms of the selected `fields` are matched; for `nonpreferred` and `foreign` also the *Repertoris multidisciplinaris*.
To limit false alarms:
- a foreign term is ignored when all its words are Catalan ("sense", "molts"), according to Softcatalà's
  [Hunspell dictionary](https://github.com/Softcatala/catalan-dict-tools) (LGPL 2.1 / GPL 2). Loanwords to flag anyway
  (*software*) are listed in `src/termcat_datasets/loanwords.txt`;
- a single-word synonym is ignored when it is also a preferred term in any field ("nous"), or when it only comes from the
  multidisciplinary set, unless TERMCAT rejects it (`den. desest.`).

`termcat update` downloads the dictionary (~780 KB, pinned version) to `data/dict/`. If it is not there, `serve` and
`discrepancies` download it to `~/.cache/termcat-datasets/`, and stop with an error if they cannot.

Matching is case-insensitive longest match over the TERMCAT forms (gender forms expanded) plus rule-based plurals.
Other languages than Catalan get no matches.

Docker: `docker compose up -d --build` serves `./data` on port 8000. Set `TERMCAT_DATA_DIR`, `TERMCAT_PORT`, `HF_REPO_ID` or
`HF_TOKEN` in the shell or in `.env` to change the data directory or port, or to download the data from the Hub.
Without compose: `docker build -t termcat-serve .` then `docker run -p 8000:8000 -v $PWD/data:/data:ro termcat-serve`.
