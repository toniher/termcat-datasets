"""HTML and TSV reports of terminology discrepancies (local review only: they quote the source texts)."""

from __future__ import annotations

import csv
from collections import Counter, defaultdict
from html import escape
from pathlib import Path

from .discrepancy import KIND, Finding

LABELS = {"nonpreferred": "Forma no preferent", "foreign": "Terme en una altra llengua",
          KIND: "Equivalent TERMCAT absent"}
CONTEXT = 200  # characters shown around a match in long (monolingual) texts
CSS = """body{font:15px/1.5 system-ui,sans-serif;max-width:60em;margin:2em auto;padding:0 1em}
table{border-collapse:collapse}td,th{border:1px solid #ccc;padding:2px 8px;text-align:left}
mark{padding:0 2px;border-radius:2px}.nonpreferred{background:#ffe08a}.foreign{background:#b8d8ff}
.untranslated_as_termcat{background:#ffc2c2}.item{margin:1em 0;border-left:3px solid #ccc;padding-left:.8em}
.other{color:#666}small{color:#666}"""


def _snippet(f: Finding) -> str:
    start, end = 0, len(f.text)
    if end > 3 * CONTEXT:
        start, end = max(0, f.start - CONTEXT), min(end, f.end + CONTEXT)
    return (("…" if start else "") + escape(f.text[start:f.start])
            + f'<mark class="{f.kind}">{escape(f.original)}</mark>'
            + escape(f.text[f.end:end]) + ("…" if end < len(f.text) else ""))


def _item(f: Finding) -> str:
    other = f'<div class="other">{escape(f.other)}</div>' if f.other else ""
    link = (f'<a href="{escape(f.source_url)}">{escape(f.concept_id)}</a>'
            if f.source_url.startswith("https://") else escape(f.concept_id))
    return (f'<div class="item"><div lang="{f.lang}">{_snippet(f)}</div>{other}'
            f'<small>{LABELS[f.kind]}{" (" + escape(f.status) + ")" if f.status else ""} → '
            f'<b>{escape(", ".join(f.suggestions))}</b> · {escape(f.field)} · {link} · {escape(f.sentence_id)}'
            '</small></div>')


def _summary(findings: list[Finding]) -> str:
    count: Counter = Counter()
    docs: defaultdict = defaultdict(set)
    for f in findings:
        key = (f.original.casefold(), f.kind, ", ".join(f.suggestions))
        count[key] += 1
        docs[key].add(f.recid)
    rows = "".join(f'<tr><td><mark class="{k[1]}">{escape(k[0])}</mark></td><td>{escape(k[2])}</td>'
                   f'<td>{n}</td><td>{len(docs[k])}</td></tr>' for k, n in count.most_common())
    return f"<table><tr><th>Terme</th><th>TERMCAT</th><th>Aparicions</th><th>Documents</th></tr>{rows}</table>"


def _by_document(findings: list[Finding]) -> str:
    docs: defaultdict = defaultdict(list)
    for f in findings:
        docs[f.recid].append(f)
    return "".join(f'<h3><a href="https://zenodo.org/records/{escape(r)}">{escape(r)}</a> ({len(fs)})</h3>'
                   + "".join(map(_item, fs)) for r, fs in sorted(docs.items()))


def render_html(findings: list[Finding]) -> str:
    high = [f for f in findings if f.confidence == "high"]
    low = [f for f in findings if f.confidence != "high"]
    legend = " ".join(f'<mark class="{k}">{v}</mark>' for k, v in LABELS.items())
    return (f'<!doctype html><html lang="ca"><meta charset="utf-8"><title>Discrepàncies terminològiques</title>'
            f"<style>{CSS}</style><h1>Discrepàncies terminològiques amb TERMCAT</h1>"
            f"<p>Candidats per a revisió manual, no errors confirmats. {legend}</p>"
            f"<p>{len(high)} de confiança alta, {len(low)} de confiança baixa.</p>"
            f"<h2>Resum</h2>{_summary(high)}<h2>Per document</h2>{_by_document(high)}"
            f"<details><summary>Confiança baixa ({len(low)})</summary>{_by_document(low)}</details></html>")


def write_reports(findings: list[Finding], out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "discrepancies.html").write_text(render_html(findings), encoding="utf-8")
    with open(out_dir / "discrepancies.tsv", "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, delimiter="\t", lineterminator="\n")
        w.writerow(["recid", "sentence_id", "kind", "confidence", "original", "suggestions", "field", "concept_id",
                    "sentence"])
        w.writerows([f.recid, f.sentence_id, f.kind, f.confidence, f.original, " ; ".join(f.suggestions), f.field,
                     f.concept_id, " ".join(f.text.split())] for f in findings)
