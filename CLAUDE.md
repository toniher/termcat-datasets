# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Downloads TERMCAT's open terminology (≈189 repertoires), normalises it into local Parquet/TSV/TBX datasets in `data/out/`,
and serves a terminology check API used by Publia's editor review. Uploading to Hugging Face is an optional extra, not
the main use. README.md has the full CLI options, scheduling and API reference.

## Commands
```sh
uv sync
uv run pytest                                             # offline, uses tests/fixtures; < 1 s
uv run pytest tests/test_matcher.py::test_plural_rules    # single test
uv run termcat build --only activitatparlamentaria --out-dir /tmp/ap   # quick build of one repertoire
uv run termcat update                                     # catalog -> sync -> build
uv run termcat serve --port 8000                          # needs data/out/concepts.parquet; ~25 s to load, ~1 GB RAM
```
No linter or type checker is configured. Only `termcat push`, `update --push` and `scripts/update.sh` with `HF_REPO_ID`
set upload anything. `catalog`, `sync` (even `--dry-run`) and `update` hit termcat.cat; a full first
sync is ~380 files / ~460 MB. `data/` is gitignored, so a new worktree has none: pass `--data-dir` or set
`TERMCAT_DATA_DIR` to reuse another checkout's.

## Licence rule (hard constraint)
Only CC BY content may go into `data/out/`, which is meant to be redistributable. HTML exports are CC BY; most XML exports are CC BY-ND and may only be used for the
local cross-check. This is enforced in several places that must stay consistent:
- `build.load_repertoire`: HTML is the primary source; XML definitions, notes, sub-areas and XML-only records are merged
  only when that XML is `by`. Rows carry their own `source_format`, `license` and `source_url`.
- `data/reports/crosscheck.tsv` may quote BY-ND text, so it lives outside `data/out/`.
- `hf.PUBLISHED` is the upload allow-list; a new output file is not published until added there.

`tests/test_pipeline.py` covers the first point. Never commit anything from `data/`.

## Pipeline (`catalog` → `download` → `parse` → `build` → `hf`)
`cli.py` wires the modules together.
- **Catalog** comes from JSON-LD embedded in the index page; the subject field is regex-extracted from the description,
  with `FIELD_OVERRIDES` for repertoires where it is empty.
- **Sync** uses ETag/Last-Modified, but "updated" means the SHA-256 changed. The manifest is saved after each repertoire,
  so interrupted syncs resume.
- **Parse**: both parsers return the same concept/term dicts (documented at the top of `parse.py`), using TERMCAT's own
  vocabulary: `tipus` (principal/remissio/equivalent), `jerarquia` (`terme pral.`, `sin. compl.`, …), `categoria`.
  HTML rows are split into term groups on language-code cells, so a new TERMCAT language must be added to `LANG_CODES`;
  otherwise its cells end up as `unparsed_html` in the crosscheck report.
- Language codes are TERMCAT's, not ISO, and include pseudo-languages. Related maps: `build.NON_LINGUISTIC` (excluded
  from pairs and TBX), `build.BCP47` (TBX), `hf.HUB_LANG` (dataset card).

Gotchas:
- `update` rebuilds when catalog metadata or raw file hashes differ from those recorded in `data/state.json` by the last
  build into `data/out/`, and `--push` uploads when the repo's last recorded push is not the current build. Anything new
  that affects build output must be added to `cli._inputs`. Code changes are not detected: after changing parser or
  build code, run `termcat build` or `update --force`.
- Every build, including subset builds (`--only`/`--field`) and `--out-dir`, overwrites `data/reports/crosscheck.tsv`.

## Translation discrepancies (`discrepancy` → `report`)
`termcat discrepancies` checks the external Recerca en català corpus (`RECERCATALA_DIR`, read-only). It reuses
`Index.check` on the Catalan text and adds an EN↔CA check (`untranslated_as_termcat`). Confidence heuristics live in
`discrepancy.py`, not in the matcher; the API's `missing` kind (`Detector.missing`) uses them too. `tests/fixtures/*.jsonl` are the one exception to "never
commit data": attributed CC BY excerpts only. Full-corpus test: `uv run pytest -m corpus` with `RECERCATALA_DIR` and
`TERMCAT_DATA_DIR` set.

## Terminology check API (`inflect` → `matcher` → `serve`)
- `matcher.load_index` reads `concepts.parquet` into an in-memory `Index`: normalised token string → `Entry` list. All
  inflection happens at index time: `expand_form` expands gender forms (`absolut -a`) and `pluralize` adds plurals.
  Text is only tokenised and case-folded, never lemmatised, so a missed inflected form is fixed in `inflect.py`.
- `Index.check` does greedy longest match. `_classify` picks the kind (`nonpreferred`, `foreign`, `info`); a known Catalan
  term with nothing to suggest still consumes its tokens, so shorter terms inside it are not flagged.
- Scope is the requested fields, plus *Repertoris multidisciplinaris* as a lower-priority fallback for `nonpreferred` and
  `foreign`.
- False-alarm rules are in `Index._classify`: foreign terms made only of Catalan words are dropped (`Index.is_catalan`,
  from `dictionary.py`; exceptions in `loanwords.txt`), and single-word synonyms must be unambiguous. Without
  `is_catalan` (as in most tests) the first rule is off; the CLI always loads it through `cli._load_index`.
- The dictionary is LGPL/GPL and pinned by version and SHA-256. Do not commit it or add it to `hf.PUBLISHED`.
- Match offsets are UTF-16 code units (for JavaScript clients), not Python string indices.
- `inflect.py` is rules plus exception lists tuned to the TERMCAT vocabulary. Catalan plurals are shown to users as
  replacements, so they must be spelled correctly; Spanish and English ones are only used for matching. Add cases to
  `test_plural_rules` / `test_feminine` when changing rules.
- Columns renamed in `build.CONCEPTS_SCHEMA` also need updating in `matcher.COLUMNS`, and column changes there or in
  `PAIR_COLS` in the descriptions in `hf.CARD`.
