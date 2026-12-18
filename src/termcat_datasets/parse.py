"""Parsers for Termcat repertoire files.

A concept is a dict:
  {"num": int, "subareas": [str], "terms": [term...], "definitions": [{"lang","text"}], "notes": [{"lang","text"}]}
A term is a dict:
  {"lang", "term", "forms": [str], "tipus": principal|remissio|equivalent, "jerarquia", "categoria"}
`term` is the raw string (masculine/feminine forms joined by " | "); `forms` splits it.
"""

import html as htmllib
import re
from pathlib import Path

from lxml import etree, html

NBSP = "\xa0"
_TAG = re.compile(r"<[^>]+>")

# Language codes used by TERMCAT (from the XML `llengua` attribute), including pseudo-languages.
LANG_CODES = frozenset(
    "ca es en fr de it pt oc eu gl nl ar cy gn ru zh ja tmh scr sw ptBR ptPT enUS enGB la ro co lad srd rup sa "
    "fi zgh tfng SC cod COD nc TA sbl num for CAS auct TH NAV".split()
)
JERARQUIES = frozenset(
    ["terme pral.", "sin. compl.", "alt. sin.", "sigla", "var. ling.", "abrev.", "den. com.", "den. desest."]
)


def _clean(s: str | None) -> str:
    return " ".join((s or "").replace(NBSP, " ").split())


def _clean_xml(s: str | None) -> str:
    """XML CDATA carries inline markup (<i>...</i>) and escaped entities (&amp;)."""
    return _clean(htmllib.unescape(_TAG.sub("", s or "")))


def make_term(lang: str, term: str, tipus: str, jerarquia: str = "", categoria: str = "") -> dict:
    return {
        "lang": lang,
        "term": term,
        "forms": [f.strip() for f in term.split(" | ") if f.strip()],
        "tipus": tipus,
        "jerarquia": jerarquia,
        "categoria": categoria,
    }


def parse_html(path: Path) -> list[dict]:
    """HTML export: one <tr> per fitxa: num, àrea temàtica (first one only, lowercased), then term groups.

    A group is a language-code cell, the term, and 1-2 more cells: the first group usually carries
    jerarquia + categoria, the others an empty cell; some repertoires omit them. Groups are therefore split on
    language-code cells (jerarquia/categoria values never coincide with a code). The first Catalan term is the
    principal one, further Catalan terms are cross-references (remissió). Unexpected non-empty cells are kept
    in `unparsed` so the build can report them.
    """
    doc = html.parse(str(path))
    concepts = []
    for tr in doc.xpath("//tr[td]"):
        cells = [_clean(td.text_content()) for td in tr.xpath("td")]
        if not cells or not cells[0].isdigit():
            continue
        terms, unparsed, seen_ca, i, n = [], [], False, 2, len(cells)
        while i < n:
            lang = cells[i]
            if lang not in LANG_CODES:
                if lang:
                    unparsed.append(lang)
                i += 1
                continue
            term = cells[i + 1] if i + 1 < n else ""
            j, extra = i + 2, []
            while j < n and cells[j] not in LANG_CODES:
                if cells[j]:
                    extra.append(cells[j])
                j += 1
            jer = extra.pop(0) if extra and extra[0] in JERARQUIES else ""
            cat = extra.pop(0) if extra else ""
            unparsed += extra
            if term:
                if lang == "ca":
                    tipus, seen_ca = ("remissio" if seen_ca else "principal"), True
                else:
                    tipus = "equivalent"
                terms.append(make_term(lang, term, tipus, jer, cat))
            i = j
        concept = {
            "num": int(cells[0]),
            "subareas": [cells[1]] if cells[1] else [],
            "terms": terms,
            "definitions": [],
            "notes": [],
        }
        if unparsed:
            concept["unparsed"] = unparsed
        concepts.append(concept)
    return concepts


def parse_xml(path: Path) -> list[dict]:
    """XML export (cessiodades/fitxes/fitxa)."""
    concepts = []
    for _, fx in etree.iterparse(str(path), tag="fitxa"):
        subareas = []
        for a in fx.findall("areatematica"):
            a = _clean_xml(a.text)
            if a and a not in subareas:
                subareas.append(a)
        concepts.append(
            {
                "num": int(fx.get("num")),
                "subareas": subareas,
                "terms": [
                    make_term(d.get("llengua", ""), _clean_xml(d.text), d.get("tipus", ""),
                              d.get("jerarquia", ""), d.get("categoria", ""))
                    for d in fx.findall("denominacio")
                    if _clean_xml(d.text)
                ],
                "definitions": [{"lang": d.get("llengua", ""), "text": _clean_xml(d.text)}
                                for d in fx.findall("definicio") if _clean_xml(d.text)],
                "notes": [{"lang": n.get("llengua", ""), "text": _clean_xml(n.text)}
                          for n in fx.findall("nota") if _clean_xml(n.text)],
            }
        )
        fx.clear()
    return concepts


def crosscheck(html_concepts: list[dict], xml_concepts: list[dict]) -> list[tuple]:
    """Differences between HTML and XML parses: (num, kind, detail)."""
    h = {c["num"]: c for c in html_concepts}
    x = {c["num"]: c for c in xml_concepts}
    diffs = [(n, "missing_in_html", "") for n in sorted(x.keys() - h.keys())]
    diffs += [(n, "missing_in_xml", "") for n in sorted(h.keys() - x.keys())]
    for n in sorted(h.keys() & x.keys()):
        ht = {(t["lang"], t["term"], t["tipus"]) for t in h[n]["terms"]}
        xt = {(t["lang"], t["term"], t["tipus"]) for t in x[n]["terms"]}
        if ht != xt:
            diffs.append((n, "terms", f"html_only={sorted(ht - xt)} xml_only={sorted(xt - ht)}"))
    return diffs
