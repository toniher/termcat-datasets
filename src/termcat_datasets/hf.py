"""Hugging Face dataset card and upload."""

import json
from pathlib import Path

from huggingface_hub import HfApi

# TERMCAT language codes that are not valid ISO 639 codes for the Hub metadata.
HUB_LANG = {"ptBR": "pt", "ptPT": "pt", "enUS": "en", "enGB": "en", "tfng": "zgh", "scr": "hbs"}
PUBLISHED = ["README.md", "concepts.parquet", "pairs.parquet", "pairs.tsv", "termcat.tbx", "stats.json"]

CARD = """---
license: cc-by-3.0
language: [{languages}]
pretty_name: TERMCAT Terminologia oberta
tags: [terminology, catalan, glossary, tbx]
configs:
- config_name: concepts
  data_files: concepts.parquet
  default: true
- config_name: pairs
  data_files: pairs.parquet
---

# TERMCAT Terminologia oberta

Terminology from the open-data repertoires of [TERMCAT, Centre de Terminologia](https://www.termcat.cat/ca/terminologia-oberta),
normalised into machine-readable files. Snapshot: **{snapshot}** — {repertoires} repertoires, {concepts} concepts,
{pairs} Catalan↔target term pairs.

## Licence and attribution

Source: TERMCAT, Centre de Terminologia — <https://www.termcat.cat/ca/terminologia-oberta>.
Licensed under [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/). Only files that TERMCAT distributes under
CC BY are used: the HTML export of every repertoire, plus the XML export (definitions, notes, full subject sub-areas)
only for repertoires whose XML is itself CC BY. Content distributed only under CC BY-ND is **not** included.
Each row carries its `license` and `source_url`.

## Files

- `concepts.parquet` (config `concepts`): one row per terminological record (*fitxa*).
  `concept_id` (`<dataset_slug>:<num>`), `dataset_slug`, `dataset_name`, `field` (TERMCAT subject field, e.g. *Dret*),
  `subareas`, `terms` (list of `lang`, `term`, `forms` — masculine/feminine split on ` | ` —, `tipus`
  [`principal`/`remissio`/`equivalent`], `jerarquia` [`terme pral.`, `sin. compl.`, `sigla`…], `categoria`
  [`n m`, `adj`, `v tr`…]), `definitions`, `notes`, `source_format`, `license`, `source_url`, `date_modified`.
  Pseudo-languages: `SC` = Catalan sign language video link, `cod` = code (e.g. E-number).
- `pairs.parquet` / `pairs.tsv` (config `pairs`): one row per Catalan term × target-language term of the same concept,
  with `field` and `subareas`, for lookup and translation consistency checks.
- `termcat.tbx`: TBX-Basic (ISO 30042:2019) with `subjectField` per concept.
- `stats.json`: counts per repertoire, field and language.

## Usage

```python
from datasets import load_dataset
pairs = load_dataset("{repo_id}", "pairs", split="train")
dret = pairs.filter(lambda r: r["field"] == "Dret" and r["tgt_lang"] == "es")
```

## Fields

{field_table}
"""


def write_card(out_dir: Path, repo_id: str) -> Path:
    stats = json.loads((out_dir / "stats.json").read_text(encoding="utf-8"))
    langs = sorted({"ca", *(HUB_LANG.get(l, l) for l in stats["pairs_per_lang"])})
    table = "| field | concepts |\n|---|---|\n" + "\n".join(
        f"| {f} | {n} |" for f, n in sorted(stats["per_field"].items()))
    card = CARD.format(languages=", ".join(langs), field_table=table, repo_id=repo_id, **{
        k: stats[k] for k in ("snapshot", "repertoires", "concepts", "pairs")})
    path = out_dir / "README.md"
    path.write_text(card, encoding="utf-8")
    return path


def push(out_dir: Path, repo_id: str, *, private: bool = False, token: str | None = None) -> str:
    write_card(out_dir, repo_id)
    api = HfApi(token=token)
    api.create_repo(repo_id, repo_type="dataset", private=private, exist_ok=True)
    snapshot = json.loads((out_dir / "stats.json").read_text())["snapshot"]
    info = api.upload_folder(folder_path=str(out_dir), repo_id=repo_id, repo_type="dataset",
                             allow_patterns=PUBLISHED, commit_message=f"TERMCAT snapshot {snapshot}")
    return str(info)
