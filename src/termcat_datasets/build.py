"""Build publishable datasets (Parquet, TSV, TBX) from downloaded raw files."""

import csv
import json
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
from lxml import etree

from .catalog import Repertoire
from .parse import crosscheck, parse_html, parse_xml

LICENSE = {"by": "CC BY 3.0", "by-nd": "CC BY-ND 3.0"}
# Pseudo-languages: kept in concepts, excluded from pairs and TBX.
NON_LINGUISTIC = {
    "SC": "Catalan sign language (video link)", "cod": "code (e.g. E-number)", "COD": "code",
    "nc": "scientific name", "TA": "Terminologia Anatomica (Latin)", "num": "number", "for": "formula",
    "CAS": "CAS registry number", "auct": "author citation", "sbl": "symbol", "TH": "other", "NAV": "other",
}
# TERMCAT code -> BCP 47 tag (TBX xml:lang)
BCP47 = {"ptBR": "pt-BR", "ptPT": "pt-PT", "enUS": "en-US", "enGB": "en-GB", "tfng": "zgh-Tfng", "scr": "sh"}

TERM_T = pa.struct([
    ("lang", pa.string()), ("term", pa.string()), ("forms", pa.list_(pa.string())),
    ("tipus", pa.string()), ("jerarquia", pa.string()), ("categoria", pa.string()),
])
TEXT_T = pa.struct([("lang", pa.string()), ("text", pa.string())])
CONCEPTS_SCHEMA = pa.schema([
    ("concept_id", pa.string()), ("dataset_slug", pa.string()), ("dataset_name", pa.string()),
    ("field", pa.string()), ("subareas", pa.list_(pa.string())), ("terms", pa.list_(TERM_T)),
    ("definitions", pa.list_(TEXT_T)), ("notes", pa.list_(TEXT_T)),
    ("source_format", pa.string()), ("license", pa.string()), ("source_url", pa.string()),
    ("date_modified", pa.string()),
])
PAIR_COLS = ["concept_id", "field", "subareas", "dataset_slug", "ca_term", "ca_tipus", "ca_jerarquia",
             "ca_categoria", "tgt_lang", "tgt_term"]


def load_repertoire(rep: Repertoire, raw_dir: Path, report_rows: list, log=print) -> list[dict]:
    """Concept rows for one repertoire, honouring licences.

    HTML (CC BY) is the primary source. The XML is used only to add definitions/notes and the full
    subarea list when the XML itself is CC BY; otherwise it is only cross-checked locally.
    """
    html_p = raw_dir / rep.slug / f"{rep.slug}.html"
    xml_p = raw_dir / rep.slug / f"{rep.slug}.xml"
    xml_by = rep.license("xml") == "by" and xml_p.exists()
    xml = parse_xml(xml_p) if xml_p.exists() else None
    if html_p.exists() and rep.license("html") == "by":
        concepts, fmt = parse_html(html_p), "html"
        for c in concepts:
            if unparsed := c.pop("unparsed", None):
                report_rows.append((rep.slug, c["num"], "unparsed_html", repr(unparsed)))
    elif xml_by:
        concepts, fmt = xml, "xml"
    else:
        log(f"  ! {rep.slug}: no CC BY file downloaded, skipped")
        return []
    if xml is not None and fmt == "html":
        for num, kind, detail in crosscheck(concepts, xml):
            report_rows.append((rep.slug, num, kind, detail))
        if xml_by:
            by_num = {c["num"]: c for c in xml}
            for c in concepts:
                x = by_num.get(c["num"])
                if x:
                    c.update(definitions=x["definitions"], notes=x["notes"], subareas=x["subareas"] or c["subareas"])
            have = {c["num"] for c in concepts}
            concepts += [dict(x, source="xml") for n, x in sorted(by_num.items()) if n not in have]  # only in XML
    rows = []
    for c in concepts:
        src = c.get("source", fmt)
        rows.append({
            "concept_id": f"{rep.slug}:{c['num']}",
            "dataset_slug": rep.slug,
            "dataset_name": rep.name,
            "field": rep.field,
            "subareas": c["subareas"],
            "terms": c["terms"],
            "definitions": c["definitions"],
            "notes": c["notes"],
            "source_format": src,
            "license": LICENSE.get(rep.license(src), rep.license(src)),
            "source_url": rep.files[src]["url"],
            "date_modified": rep.date_modified,
        })
    return rows


def pairs_of(row: dict):
    ca = [t for t in row["terms"] if t["lang"] == "ca"]
    tgt = [t for t in row["terms"] if t["lang"] not in ("ca", *NON_LINGUISTIC)]
    for c in ca:
        for t in tgt:
            yield {
                "concept_id": row["concept_id"], "field": row["field"], "subareas": row["subareas"],
                "dataset_slug": row["dataset_slug"], "ca_term": c["term"], "ca_tipus": c["tipus"],
                "ca_jerarquia": c["jerarquia"], "ca_categoria": c["categoria"],
                "tgt_lang": t["lang"], "tgt_term": t["term"],
            }


# --- TBX-Basic (ISO 30042:2019, DCA style) ---------------------------------------------------
_POS = [("adv", "adverb"), ("adj", "adjective"), ("v", "verb"), ("n", "noun")]
_GENDER = {"m": "masculine", "f": "feminine"}
_STATUS = {"terme pral.": "preferredTerm-admn-sts", "sin. compl.": "admittedTerm-admn-sts"}


def _tbx_notes(t: dict) -> list[tuple[str, str]]:
    out = []
    cat = t["categoria"].split()
    if cat:
        out.append(("partOfSpeech", next((v for k, v in _POS if cat[0] == k), "other")))
        g = [_GENDER[x.strip(",")] for x in cat[1:] if x.strip(",") in _GENDER]
        if len(g) == 1:
            out.append(("grammaticalGender", g[0]))
    if t["jerarquia"] == "sigla":
        out.append(("termType", "acronym"))
    if t["jerarquia"] in _STATUS:
        out.append(("administrativeStatus", _STATUS[t["jerarquia"]]))
    return out


def write_tbx(rows: list[dict], path: Path, snapshot: str) -> None:
    XML_LANG = "{http://www.w3.org/XML/1998/namespace}lang"
    hdr = etree.Element("tbxHeader")
    fd = etree.SubElement(hdr, "fileDesc")
    etree.SubElement(etree.SubElement(fd, "titleStmt"), "title").text = "TERMCAT Terminologia oberta"
    etree.SubElement(etree.SubElement(fd, "sourceDesc"), "p").text = (
        f"TERMCAT, Centre de Terminologia. https://www.termcat.cat/ca/terminologia-oberta "
        f"(snapshot {snapshot}). Licence CC BY 3.0.")
    # Children are serialised without namespace; they inherit the root's default TBX namespace.
    with open(path, "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n'
                '<tbx xmlns="urn:iso:std:iso:30042:ed-2" type="TBX-Basic" style="dca" xml:lang="ca">\n')
        f.write(etree.tostring(hdr, encoding="unicode") + "\n<text><body>\n")
        for row in rows:
            ce = etree.Element("conceptEntry", id=row["concept_id"].replace(":", "-"))
            etree.SubElement(ce, "descrip", type="subjectField").text = row["field"]
            for sub in row["subareas"]:
                etree.SubElement(ce, "note").text = f"àrea temàtica: {sub}"
            langs = [t["lang"] for t in row["terms"] if t["lang"] not in NON_LINGUISTIC]
            for lang in dict.fromkeys(langs):
                ls = etree.SubElement(ce, "langSec", {XML_LANG: BCP47.get(lang, lang)})
                for d in row["definitions"]:
                    if d["lang"] == lang:
                        etree.SubElement(ls, "descrip", type="definition").text = d["text"]
                for n in row["notes"]:
                    if n["lang"] == lang:
                        etree.SubElement(ls, "note").text = n["text"]
                for t in row["terms"]:
                    if t["lang"] != lang:
                        continue
                    ts = etree.SubElement(ls, "termSec")
                    etree.SubElement(ts, "term").text = t["term"]
                    for typ, val in _tbx_notes(t):
                        etree.SubElement(ts, "termNote", type=typ).text = val
            f.write(etree.tostring(ce, encoding="unicode") + "\n")
        f.write("</body></text>\n</tbx>\n")


def build(reps: list[Repertoire], raw_dir: Path, out_dir: Path, reports_dir: Path, snapshot: str,
          *, fields: list[str] | None = None, only: list[str] | None = None, log=print) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    reports_dir.mkdir(parents=True, exist_ok=True)
    rows, xcheck = [], []
    for rep in reps:
        if (only and rep.slug not in only) or (fields and rep.field not in fields):
            continue
        rows.extend(load_repertoire(rep, raw_dir, xcheck, log))

    pq.write_table(pa.Table.from_pylist(rows, schema=CONCEPTS_SCHEMA), out_dir / "concepts.parquet")
    pairs = [p for r in rows for p in pairs_of(r)]
    pq.write_table(pa.Table.from_pylist(pairs).select(PAIR_COLS) if pairs else pa.table({c: [] for c in PAIR_COLS}),
                   out_dir / "pairs.parquet")
    with open(out_dir / "pairs.tsv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(PAIR_COLS)
        for p in pairs:
            w.writerow([" ; ".join(p[c]) if c == "subareas" else p[c] for c in PAIR_COLS])
    write_tbx(rows, out_dir / "termcat.tbx", snapshot)

    # Local-only report (may quote BY-ND XML content): never published.
    with open(reports_dir / "crosscheck.tsv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(["dataset_slug", "num", "kind", "detail"])
        w.writerows(xcheck)

    stats = {
        "snapshot": snapshot,
        "repertoires": len({r["dataset_slug"] for r in rows}),
        "concepts": len(rows),
        "pairs": len(pairs),
        "with_definitions": sum(1 for r in rows if r["definitions"]),
        "crosscheck_diffs": len(xcheck),
        "per_dataset": {},
        "per_field": {},
        "pairs_per_lang": {},
    }
    for r in rows:
        stats["per_dataset"][r["dataset_slug"]] = stats["per_dataset"].get(r["dataset_slug"], 0) + 1
        stats["per_field"][r["field"]] = stats["per_field"].get(r["field"], 0) + 1
    for p in pairs:
        stats["pairs_per_lang"][p["tgt_lang"]] = stats["pairs_per_lang"].get(p["tgt_lang"], 0) + 1
    (out_dir / "stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    return stats
