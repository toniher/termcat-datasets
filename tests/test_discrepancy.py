"""Discrepancy detection on real Recerca en català sentences and TERMCAT concepts (see fixtures/README.md)."""

import json
import os
from pathlib import Path

import pytest

from termcat_datasets.discrepancy import (FIELDS_FILE, PAIRS_FILE, Detector, find_discrepancies, load_fields,
                                          read_jsonl)
from termcat_datasets.dictionary import cache_dir, ensure_dictionary, load_dictionary
from termcat_datasets.matcher import build_index, load_index
from termcat_datasets.report import render_html, write_reports

FIXTURES = Path(__file__).parent / "fixtures"
# (sentence id, kind, highlighted text, first suggestion): reviewed by hand
EXPECTED = {
    ("15261991-abstract-1224", "untranslated_as_termcat", "ancestry", "ascendència"),
    ("15261991-body-1257", "untranslated_as_termcat", "gene flow", "flux gènic"),
    ("15261991-body-1304", "untranslated_as_termcat", "immune response", "resposta immunitària"),
    ("15261991-body-1425", "untranslated_as_termcat", "sample size", "grandària de la mostra"),
    ("15261991-body-1300", "nonpreferred", "freqüències al·lèliques", "freqüències gèniques"),
    ("15261991-body-1348", "nonpreferred", "glòbuls vermells", "eritròcits"),
    ("15876814-abstract-1180", "nonpreferred", "quinases dependents de ciclina", "cinases dependents de ciclina"),
    ("13378787-title-1708", "nonpreferred", "seqüència del genoma", "seqüència genòmica"),
    ("13258939-abstract-1729", "foreign", "Drosophila", "Drosòfila"),
}
# TERMCAT's term is used (possibly inflected): nothing to report for it
ACCEPTED = {("15069025-abstract-1201", "gene expression"), ("15069025-abstract-1202", "transcripts"),
            ("15261991-body-1298", "haplotypes")}


def found(findings):
    return {(f.sentence_id, f.kind, f.original, f.suggestions[0]) for f in findings}


@pytest.fixture(scope="module")
def index():
    return build_index(read_jsonl(FIXTURES / "termcat_concepts.jsonl"))


@pytest.fixture(scope="module")
def corpus(tmp_path_factory):
    root = tmp_path_factory.mktemp("corpus")
    (root / PAIRS_FILE).parent.mkdir(parents=True)
    (root / PAIRS_FILE).write_text((FIXTURES / "recercatala_pairs.jsonl").read_text(encoding="utf-8"), encoding="utf-8")
    return root


@pytest.fixture
def fields_file(tmp_path):
    path = tmp_path / "fields.tsv"
    path.write_text("*\tCiències de la salut\n", encoding="utf-8")
    return path


@pytest.fixture
def findings(index, corpus, fields_file):
    return find_discrepancies(index, corpus, fields_file)


def test_expected_discrepancies(findings):
    assert EXPECTED <= found(findings)
    # a term left in English is reported once, on the Catalan side
    assert not [f for f in findings if f.kind == "untranslated_as_termcat" and f.original == "Drosophila"]


def test_accepted_renderings_are_not_reported(findings):
    reported = {(f.sentence_id, f.original.lower()) for f in findings}
    assert not ACCEPTED & reported


def test_low_quality_skipped_and_adapted_is_low_confidence(index, tmp_path, fields_file):
    row = read_jsonl(FIXTURES / "recercatala_pairs.jsonl")[0]
    (tmp_path / PAIRS_FILE).parent.mkdir(parents=True)

    def run(**changes):
        (tmp_path / PAIRS_FILE).write_text(json.dumps({**row, **changes}), encoding="utf-8")
        return find_discrepancies(index, tmp_path, fields_file)

    assert run(quality="low") == []
    adapted = run(is_adapted=True)
    assert adapted and {f.confidence for f in adapted} == {"low"}


def test_highlight_escapes_and_handles_non_bmp(index):
    text = "😀 <b> Els glòbuls vermells & companyia"
    [f] = Detector(index).check_ca("1", "s", text, "", ["Ciències de la salut"])
    assert f.original == "glòbuls vermells"
    html = render_html([f])
    assert '😀 &lt;b&gt; Els <mark class="nonpreferred">glòbuls vermells</mark> &amp; companyia' in html


def test_reports_written(findings, tmp_path):
    write_reports(findings, tmp_path)
    assert len((tmp_path / "discrepancies.tsv").read_text(encoding="utf-8").splitlines()) == len(findings) + 1
    assert "ascendència" in (tmp_path / "discrepancies.html").read_text(encoding="utf-8")


def test_unknown_field_fails(fields_file):
    with pytest.raises(ValueError, match="unknown field"):
        load_fields(fields_file, {"Dret"})


def test_shipped_fields_file_parses():
    known = {f for line in FIELDS_FILE.read_text(encoding="utf-8").splitlines() if line and line[0] != "#"
             for f in line.split("\t")[1].split(";")}
    assert load_fields(FIELDS_FILE, known)["*"]


@pytest.mark.corpus
def test_full_corpus():
    """Invariants only: both datasets keep changing."""
    corpus, data = os.environ.get("RECERCATALA_DIR"), os.environ.get("TERMCAT_DATA_DIR")
    parquet = Path(data or "") / "out" / "concepts.parquet"
    if not corpus or not data or not (Path(corpus) / PAIRS_FILE).exists() or not parquet.exists():
        pytest.skip("set RECERCATALA_DIR and TERMCAT_DATA_DIR to existing data")
    results = find_discrepancies(load_index(parquet, load_dictionary(ensure_dictionary(cache_dir()))), Path(corpus))
    assert results
    for f in results:
        assert f.original and f.suggestions
        assert f.original.casefold() not in {s.casefold() for s in f.suggestions} or f.kind == "foreign"
    assert EXPECTED <= found(results)
    assert not {"sense", "molts", "i a", "nous"} & {f.original.casefold() for f in results if f.lang == "ca"}
