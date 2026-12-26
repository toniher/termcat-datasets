# Fixtures for test_discrepancy.py

- `recercatala_pairs.jsonl`: sentence pairs from the Zenodo community
  [Recerca en català](https://zenodo.org/communities/recercatala). The Catalan translations are CC BY 4.0
  (`zenodo_doi`); only rows whose English source is also CC BY are included (`source_doi`, `source_license`).
- `termcat_concepts.jsonl`: concepts from [TERMCAT Terminologia oberta](https://www.termcat.cat/ca/terminologia-oberta),
  CC BY 3.0 (`source_url` per row). Reduced to Catalan, English and Spanish terms, without definitions.

The other files (`index.html`, `sample.*`) are for `test_pipeline.py`. Never add CC BY-ND or CC BY-NC content.
