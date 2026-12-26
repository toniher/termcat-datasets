# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Downloads TERMCAT's open terminology (~189 repertoires, HTML + XML exports) and normalises it into local Parquet/TSV/TBX datasets in `data/out/`. Uploading them to Hugging Face is an optional extra, not the main use. README.md covers all CLI options, scheduling (cron/systemd) and timings.

## Commands

```sh
uv sync
uv run pytest -q                                          # offline, uses tests/fixtures
uv run pytest -q tests/test_pipeline.py::test_html_parse  # single test
uv run termcat build                                      # rebuild from data/raw, no network (~1.5 min, ~2 GB RAM)
uv run termcat build --only <slug> --out-dir /tmp/x       # quick check of a parser/build change on real data
uv run termcat update                                     # catalog -> sync -> build (~3.5 min of requests even if nothing changed)
```

No linter is configured. Only `termcat push`, `update --push` and `scripts/update.sh` with `HF_REPO_ID` set upload anything.

## Licence rule (hard constraint)

Only CC BY content may go into `data/out/`, which is meant to be redistributable. HTML exports are CC BY, but most XML exports are CC BY-ND: those may only be used for the local cross-check. Three places enforce this:

- `build.load_repertoire` uses XML data (definitions, notes, full subareas, XML-only records) only when `rep.license("xml") == "by"`; each row records its own `source_format` and `license`.
- `data/reports/crosscheck.tsv` may quote BY-ND text, so it lives outside `data/out/`.
- `hf.PUBLISHED` is an upload allowlist. A new output file must be added there to be published.

`data/` is gitignored for the same reason; never commit it.

## Pipeline

`cli.py` wires the stages; each stage communicates through files in `data/` (`--data-dir` / `TERMCAT_DATA_DIR`):

1. `catalog.py`: parses the JSON-LD `DataCatalog` in the TERMCAT index page into `Repertoire` objects -> `catalog.json`. The subject field is extracted by regex from the description; `FIELD_OVERRIDES` fills in empty ones.
2. `download.py`: conditional GETs -> `raw/<slug>/<slug>.{html,xml}`, state in `manifest.json` (saved per repertoire, so interrupted syncs resume). "Updated" means the SHA-256 changed.
3. `parse.py`: both parsers return the same concept/term dict shape (see module docstring), joined on `num`.
4. `build.py`: concepts, pairs (every Catalan term × every target term), TBX, `stats.json`.
5. `hf.py` (optional): generates the dataset card from `stats.json` and uploads `data/out/`.

### Things that are easy to break

- `update` rebuilds when catalog metadata or raw file hashes differ from those recorded in `data/state.json` by the last build into `data/out/`, and pushes when the repo's last recorded push is not the current build. Anything new that affects build output must be added to `cli._inputs`. Changes to the code itself are not detected: use `build` or `update --force`.
- Every `build`, including subset builds and `--out-dir`, overwrites `data/reports/crosscheck.tsv`.
- HTML rows have no reliable column layout. `parse_html` splits term groups on cells matching `LANG_CODES`, so an unknown language code is not recognised as a new group. Leftover cells appear as `unparsed_html` in the crosscheck report; check it after parser changes.
- A new TERMCAT language code goes in `parse.LANG_CODES`, and where relevant `build.NON_LINGUISTIC` (pseudo-languages, excluded from pairs and TBX), `build.BCP47` (TBX tags) and `hf.HUB_LANG` (Hub metadata).
- Changing `CONCEPTS_SCHEMA` or `PAIR_COLS` also requires updating the column descriptions in `hf.CARD`.
