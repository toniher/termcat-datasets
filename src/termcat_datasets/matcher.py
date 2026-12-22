"""Find TERMCAT terms in text and suggest preferred Catalan terminology.

Kinds of match (Catalan text only):
- ``nonpreferred``: a Catalan synonym or variant TERMCAT does not prefer; replacements are the
  concept's principal Catalan terms.
- ``foreign``: an English or Spanish term; replacements are the concept's principal Catalan terms.
- ``info``: a principal Catalan term of a selected field; no replacement, only its definition/source.

Matching is case-insensitive longest match over tokens, using the TERMCAT forms (gender forms)
plus rule-based plurals. Offsets are UTF-16 code units, like JavaScript strings.
"""

from __future__ import annotations

import re
import sys
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

LANGS = ("ca", "en", "es")
FOREIGN_LANGS = ("en", "es")
KINDS = ("nonpreferred", "foreign", "info")
MULTI = "Repertoris multidisciplinaris"
MAX_REPLACEMENTS = 5
MAX_TOKENS = 8
# Catalan labels of non-preferred terms; siglas and abbreviations are not flagged.
NONPREFERRED = {"sin. compl.", "alt. sin.", "var. ling.", "den. desest.", "den. com."}
FOREIGN_MIN_CHARS = 5  # single-token foreign terms shorter than this are skipped

TOKEN = re.compile(r"[^\W_]+(?:[-·][^\W_]+)*")
# Only whitespace or an apostrophe may sit between the tokens of one term.
JOINABLE = re.compile(r"\s+|\s*['’]\s*")
BRACKETS = re.compile(r"\s*\[[^\]]*\]|\s+\([^)]*\)")
GENDER = re.compile(r"^(.*\S)\s+[-‑](\w+)$")
UNUSABLE = re.compile(r"[?!¡¿<>=/,;:–\"®&+()]")

STATUS_PRINCIPAL, STATUS_NONPREFERRED, STATUS_OTHER = 0, 1, 2


def norm(token: str) -> str:
    return unicodedata.normalize("NFC", token).replace("ŀ", "l·").replace("Ŀ", "L·").casefold()


def tokens(text: str) -> list[tuple[int, int, str]]:
    """``(start, end, normalized)`` character spans of the tokens of ``text``."""
    return [(m.start(), m.end(), norm(m.group())) for m in TOKEN.finditer(text)]


def expand_form(form: str) -> list[str]:
    """Usable surface strings for a TERMCAT form: brackets dropped, ``absolut -a`` expanded."""
    form = BRACKETS.sub("", unicodedata.normalize("NFC", form)).strip()
    if m := GENDER.match(form):
        base, suffix = m.groups()
        cut = base.rfind(suffix[0])
        last_space = base.rfind(" ")
        fem = base[:cut] + suffix if cut > last_space else base + suffix
        return [base, fem]
    if not form or UNUSABLE.search(form):
        return []
    return [form]


# --- plurals -----------------------------------------------------------------

PREPOSITIONS = {
    "ca": {"de", "del", "dels", "d", "per", "amb", "a", "al", "als", "en", "sense", "sobre", "contra"},
    "es": {"de", "del", "para", "con", "a", "al", "en", "sin", "sobre", "contra", "por"},
    "en": {"of", "for", "in", "on", "with", "to", "from", "by", "against"},
}
ARTICLES = {"el", "la", "els", "les", "l", "lo", "los", "las", "the", "un", "una", "a", "an"}
STRESSED = str.maketrans("àéèíóòú", "aeeioou")


def _plural_ca(w: str) -> str | None:
    for end, rep in (("ca", "ques"), ("ga", "gues"), ("ça", "ces"), ("ja", "ges"), ("gua", "gües"), ("qua", "qües")):
        if w.endswith(end):
            return w[: -len(end)] + rep
    if w.endswith("a"):
        return w[:-1] + "es"
    if w[-1] in "àéèíóòú":
        return w.translate(STRESSED) + "ns"
    if w.endswith(("ès", "és", "ós", "às", "ís", "ús")):
        return w[:-2] + w[-2].translate(STRESSED) + "ssos"
    if w.endswith(("s", "ç", "x", "z")):
        return w[:-1] + {"ç": "ços"}.get(w[-1], w[-1] + "os")
    if w.endswith(("sc", "st", "xt")):
        return w + "s"
    return w + "s"


def _plural_es(w: str) -> str | None:
    if w.endswith("z"):
        return w[:-1] + "ces"
    for acc, plain in (("ión", "iones"), ("ón", "ones"), ("án", "anes"), ("én", "enes"), ("és", "eses"), ("ín", "ines")):
        if w.endswith(acc):
            return w[: -len(acc)] + plain
    if w[-1] in "aeiouáéó":
        return w + "s"
    if w[-1] in "íú":
        return w + "es"
    if w.endswith("s"):
        return None
    return w + "es"


def _plural_en(w: str) -> str | None:
    if len(w) > 1 and w.endswith("y") and w[-2] not in "aeiou":
        return w[:-1] + "ies"
    if w.endswith("is"):
        return w[:-2] + "es"
    if w.endswith(("s", "x", "z", "ch", "sh")):
        return w + "es"
    return w + "s"


PLURAL = {"ca": _plural_ca, "es": _plural_es, "en": _plural_en}


def pluralize(words: list[str], lang: str) -> list[str] | None:
    """Plural of a term's tokens: the head (English) or noun and adjectives (ca/es) before a preposition."""
    cut = next((i for i, w in enumerate(words) if i and w.lower() in PREPOSITIONS[lang]), len(words))
    targets = [cut - 1] if lang == "en" else range(cut)
    out = list(words)
    for i in targets:
        w = words[i]
        if len(w) < 3 or w.lower() in ARTICLES or not w[-1].isalpha():
            continue
        out[i] = PLURAL[lang](w) or w
    return out if out != words else None


def match_case(replacement: str, original: str) -> str:
    if original[:1].isupper() and not original.isupper():
        return replacement[:1].upper() + replacement[1:]
    return replacement


# --- index -------------------------------------------------------------------

@dataclass(slots=True)
class Concept:
    concept_id: str
    field: str
    repertoire: str
    definition: str | None
    source_url: str
    license: str
    preferred: list[list[str]]  # principal Catalan terms, each as its forms (masc, fem)


@dataclass(slots=True)
class Entry:
    concept: int
    lang: str
    status: int
    jerarquia: str
    form_index: int  # which gender form matched
    plural: bool
    tokens: int


@dataclass
class Match:
    block_id: str
    start: int
    end: int
    original: str
    kind: str
    replacements: list[str]
    concept_id: str
    field: str
    repertoire: str
    status: str
    term_lang: str
    definition: str | None
    source_url: str
    license: str


def _status(t: dict) -> int:
    if t["tipus"] == "principal" or t["jerarquia"] == "terme pral.":
        return STATUS_PRINCIPAL
    if t["jerarquia"] in NONPREFERRED:
        return STATUS_NONPREFERRED
    return STATUS_OTHER


@dataclass
class Index:
    concepts: list[Concept] = field(default_factory=list)
    keys: dict[str, list[Entry]] = field(default_factory=dict)
    ca_forms: set[str] = field(default_factory=set)
    field_counts: Counter = field(default_factory=Counter)
    max_tokens: int = 1

    def add_concept(self, row: dict) -> None:
        terms = [t for t in row["terms"] if t["lang"] in LANGS]
        if not any(t["lang"] == "ca" for t in terms):
            return
        defs = [d["text"] for d in row.get("definitions") or [] if d["lang"] == "ca"]
        preferred = []
        for t in terms:
            if t["lang"] == "ca" and _status(t) == STATUS_PRINCIPAL:
                forms = [f for raw in (t["forms"] or [t["term"]]) for f in expand_form(raw)]
                if forms:
                    preferred.append(forms)
        idx = len(self.concepts)
        self.concepts.append(Concept(row["concept_id"], sys.intern(row["field"]), sys.intern(row["dataset_name"]), defs[0] if defs else None,
                                     sys.intern(row["source_url"]), sys.intern(row["license"]), preferred))
        self.field_counts[row["field"]] += 1
        for t in terms:
            status = _status(t)
            if t["jerarquia"] in ("sigla", "abrev."):
                continue
            forms = [f for raw in (t["forms"] or [t["term"]]) for f in expand_form(raw)]
            for fi, form in enumerate(forms):
                words = [m.group() for m in TOKEN.finditer(form)]
                if not words or len(words) > MAX_TOKENS:
                    continue
                if t["lang"] != "ca" and len(words) == 1 and words[0].isupper():
                    continue  # sigla-like
                variants = [(words, False)]
                if plural := pluralize(words, t["lang"]):
                    variants.append((plural, True))
                for ws, is_plural in variants:
                    key = " ".join(norm(w) for w in ws)
                    if t["lang"] == "ca":
                        self.ca_forms.add(key)
                    self.keys.setdefault(key, []).append(
                        Entry(idx, sys.intern(t["lang"]), status, sys.intern(t["jerarquia"]), fi, is_plural, len(ws)))
                    self.max_tokens = max(self.max_tokens, len(ws))

    def fields(self) -> list[dict]:
        return [{"field": f, "concepts": n} for f, n in sorted(self.field_counts.items())]

    # --- matching ---

    def _scope(self, entry: Entry, kind: str, fields: set[str]) -> int | None:
        """Priority of ``entry`` for the selected fields (lower is better), or None when out of scope."""
        f = self.concepts[entry.concept].field
        if f in fields:
            return 0
        if kind != "info" and f == MULTI:
            return 1
        return None

    def _replacements(self, entries: list[Entry], original: str) -> list[str]:
        out: list[str] = []
        for e in entries:
            for forms in self.concepts[e.concept].preferred:
                form = forms[min(e.form_index, len(forms) - 1)] if e.lang == "ca" else forms[0]
                if e.plural:
                    form = " ".join(pluralize(form.split(" "), "ca") or [form])
                form = match_case(form, original)
                if norm(form) != norm(original) and form not in out:
                    out.append(form)
        return out[:MAX_REPLACEMENTS]

    def _classify(self, key: str, entries: list[Entry], fields: set[str], kinds: set[str], original: str,
                  ntokens: int):
        """``(kind, entries in priority order)`` for a candidate span, or None."""
        ca = [e for e in entries if e.lang == "ca"]
        if ca:
            if any(e.status == STATUS_PRINCIPAL and self._scope(e, "nonpreferred", fields) is not None for e in ca):
                if "info" not in kinds:
                    return None
                scoped = [e for e in ca if e.status == STATUS_PRINCIPAL and self._scope(e, "info", fields) is not None]
                scoped = [e for e in scoped if ntokens > 1 or self.concepts[e.concept].definition]
                return ("info", scoped) if scoped else None
            if "nonpreferred" in kinds:
                scoped = sorted((e for e in ca if e.status == STATUS_NONPREFERRED
                                 and self._scope(e, "nonpreferred", fields) is not None),
                                key=lambda e: self._scope(e, "nonpreferred", fields))
                if scoped and self._replacements(scoped, original):
                    return "nonpreferred", scoped
            return None
        if "foreign" not in kinds or key in self.ca_forms:
            return None
        if ntokens == 1 and len(original) < FOREIGN_MIN_CHARS:
            return None
        scoped = sorted((e for e in entries if e.lang in FOREIGN_LANGS
                         and self._scope(e, "foreign", fields) is not None),
                        key=lambda e: self._scope(e, "foreign", fields))
        if scoped and self._replacements(scoped, original):
            return "foreign", scoped
        return None

    def check(self, block_id: str, text: str, fields: list[str], kinds: list[str] | None = None) -> list[Match]:
        selected, wanted = set(fields), set(kinds or KINDS)
        toks = tokens(text)
        joinable = [bool(JOINABLE.fullmatch(text[a[1]:b[0]])) for a, b in zip(toks, toks[1:])]
        utf16 = _utf16_offsets(text)
        out: list[Match] = []
        i = 0
        while i < len(toks):
            found = None
            for n in range(min(self.max_tokens, len(toks) - i), 0, -1):
                if n > 1 and not all(joinable[i:i + n - 1]):
                    continue
                key = " ".join(t[2] for t in toks[i:i + n])
                entries = self.keys.get(key)
                if not entries:
                    continue
                original = text[toks[i][0]:toks[i + n - 1][1]]
                if result := self._classify(key, entries, selected, wanted, original, n):
                    found = (n, original, *result)
                    break
                if any(e.lang == "ca" for e in entries):
                    found = (n, original, None, [])  # known Catalan term: consume it, suggest nothing
                    break
            if not found:
                i += 1
                continue
            n, original, kind, entries = found
            if kind:
                top = entries[0]
                c = self.concepts[top.concept]
                out.append(Match(
                    block_id=block_id, start=utf16[toks[i][0]], end=utf16[toks[i + n - 1][1]], original=original,
                    kind=kind, replacements=[] if kind == "info" else self._replacements(entries, original),
                    concept_id=c.concept_id, field=c.field, repertoire=c.repertoire,
                    status=top.jerarquia, term_lang=top.lang, definition=c.definition,
                    source_url=c.source_url, license=c.license))
            i += n
        return out


def _utf16_offsets(text: str) -> list[int]:
    """UTF-16 offset of every character index of ``text`` (and of its end)."""
    out, pos = [], 0
    for ch in text:
        out.append(pos)
        pos += 2 if ord(ch) > 0xFFFF else 1
    out.append(pos)
    return out


def build_index(rows) -> Index:
    index = Index()
    for row in rows:
        index.add_concept(row)
    return index


COLUMNS = ["concept_id", "dataset_name", "field", "terms", "definitions", "source_url", "license"]


def load_index(path: Path) -> Index:
    import pyarrow.parquet as pq

    table = pq.read_table(path, columns=COLUMNS)
    index = Index()
    for batch in table.to_batches(max_chunksize=20000):
        for row in batch.to_pylist():
            index.add_concept(row)
    return index
