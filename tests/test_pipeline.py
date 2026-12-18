import shutil
from pathlib import Path

import pyarrow.parquet as pq
from lxml import etree

from termcat_datasets.build import build
from termcat_datasets.catalog import Repertoire, parse_catalog
from termcat_datasets.parse import crosscheck, parse_html, parse_xml

FX = Path(__file__).parent / "fixtures"


def test_catalog_fields_and_licences():
    reps = {r.slug: r for r in parse_catalog((FX / "index.html").read_text())}
    ap = reps["activitatparlamentaria"]
    assert ap.field == "Dret" and ap.name == "Activitat parlamentària"
    assert ap.license("html") == "by" and ap.license("xml") == "by-nd"
    fp = reps["administracioigestiofp"]
    assert fp.field == "Economia. Empresa" and fp.license("xml") == "by"
    assert reps["dret"].field == "Dret"  # empty "()" in JSON-LD -> override


def test_html_parse():
    c = {x["num"]: x for x in parse_html(FX / "sample.html")}
    assert c[1]["subareas"] == ["organització i funcionament"]
    assert [(t["lang"], t["term"], t["tipus"]) for t in c[1]["terms"]][:2] == [
        ("ca", "absència", "principal"), ("oc", "abséncia", "equivalent")]
    assert c[1]["terms"][0]["categoria"] == "n f"
    syn = c[2]["terms"][1]
    assert (syn["lang"], syn["tipus"], syn["jerarquia"]) == ("ca", "remissio", "sin. compl.")
    assert c[3]["terms"][0]["forms"] == ["administrador parlamentari", "administradora parlamentària"]


def test_xml_parse_and_crosscheck():
    x = {c["num"]: c for c in parse_xml(FX / "sample.xml")}
    assert x[1]["definitions"][0]["lang"] == "ca"
    assert x[2]["subareas"] == ["Antioxidant", "Conservant"]
    assert x[2]["notes"] == [{"lang": "ca", "text": "Nota de prova."}]
    assert "β-ascorbic acid" in [t["term"] for t in x[2]["terms"]]  # <i> markup stripped
    assert crosscheck(parse_html(FX / "sample.html"), parse_xml(FX / "sample.xml")) == []


def _raw(tmp_path, slug):
    d = tmp_path / "raw" / slug
    d.mkdir(parents=True)
    shutil.copy(FX / "sample.html", d / f"{slug}.html")
    shutil.copy(FX / "sample.xml", d / f"{slug}.xml")


def _rep(slug, xml_license):
    base = f"https://www.termcat.cat/Thor/files/diccionaris/{slug}"
    return Repertoire(slug, slug.title(), "Dret", "2026-12-14",
                      {"html": {"url": base + ".html", "license": "by"},
                       "xml": {"url": base + ".xml", "license": xml_license}})


def test_build_respects_licences(tmp_path):
    _raw(tmp_path, "nd")
    _raw(tmp_path, "byxml")
    stats = build([_rep("nd", "by-nd"), _rep("byxml", "by")], tmp_path / "raw", tmp_path / "out",
                  tmp_path / "reports", "2026-12-18", log=lambda *_: None)
    assert stats["concepts"] == 6 and stats["crosscheck_diffs"] == 0
    rows = {r["concept_id"]: r for r in pq.read_table(tmp_path / "out" / "concepts.parquet").to_pylist()}
    assert rows["nd:1"]["definitions"] == [] and rows["nd:2"]["notes"] == []  # BY-ND XML not used
    assert rows["byxml:1"]["definitions"] and rows["byxml:2"]["subareas"] == ["Antioxidant", "Conservant"]
    assert {r["license"] for r in rows.values()} == {"CC BY 3.0"}
    assert rows["nd:1"]["field"] == "Dret"

    pairs = pq.read_table(tmp_path / "out" / "pairs.parquet").to_pylist()
    assert not {p["tgt_lang"] for p in pairs} & {"SC", "cod"}
    assert {"ca_term": "absència", "tgt_lang": "es", "tgt_term": "ausencia"}.items() <= next(
        p for p in pairs if p["concept_id"] == "nd:1" and p["tgt_lang"] == "es").items()
    # concept 2: 2 ca terms x (es, en) = 4 pairs
    assert sum(p["concept_id"] == "nd:2" for p in pairs) == 4

    tbx = etree.parse(str(tmp_path / "out" / "termcat.tbx"))
    ns = {"t": "urn:iso:std:iso:30042:ed-2"}
    assert len(tbx.xpath("//t:conceptEntry", namespaces=ns)) == 6
    assert tbx.xpath("//t:conceptEntry[@id='nd-1']/t:descrip[@type='subjectField']/text()", namespaces=ns) == ["Dret"]
    assert not tbx.xpath("//t:langSec[@xml:lang='SC']", namespaces=ns)


def test_xml_only_records_need_cc_by(tmp_path):
    for slug in ("nd", "byxml"):
        d = tmp_path / "raw" / slug
        d.mkdir(parents=True)
        (d / f"{slug}.html").write_text((FX / "sample.html").read_text().replace("<tr><td>3</td>", "<tr><td>X</td>"))
        shutil.copy(FX / "sample.xml", d / f"{slug}.xml")
    build([_rep("nd", "by-nd"), _rep("byxml", "by")], tmp_path / "raw", tmp_path / "out", tmp_path / "reports",
          "2026-12-18", log=lambda *_: None)
    rows = {r["concept_id"]: r for r in pq.read_table(tmp_path / "out" / "concepts.parquet").to_pylist()}
    assert "nd:3" not in rows
    assert rows["byxml:3"]["source_format"] == "xml" and rows["byxml:3"]["source_url"].endswith(".xml")
    assert rows["byxml:1"]["source_format"] == "html"
