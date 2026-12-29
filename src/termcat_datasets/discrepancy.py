"""Terminology discrepancies between Catalan translations (Recerca en català) and TERMCAT.

Two checks, both producing candidates for human review:
- Catalan text: non-preferred and foreign terms, as found by ``matcher.Index.check``;
- EN↔CA pairs: an English TERMCAT term none of whose Catalan terms appears in the translation
  (kind ``untranslated_as_termcat``).
"""

from __future__ import annotations

import json
import unicodedata
from dataclasses import dataclass, replace
from pathlib import Path

from .matcher import FOREIGN_MIN_CHARS, JOINABLE, MISSING, MULTI, Index, Match, tokens

FIELDS_FILE = Path(__file__).with_name("recercatala_fields.tsv")
PAIRS_FILE = "data/release/recercatala_en_ca.json"
MONO_FILE = "data/release/catalan_monolingual.jsonl"
KIND = "untranslated_as_termcat"


@dataclass(frozen=True)
class Finding:
    recid: str
    sentence_id: str
    kind: str
    confidence: str  # high | low
    lang: str  # language of ``text``, where the highlighted span is: "ca" or "en"
    start: int  # Python string indices into ``text``
    end: int
    text: str
    other: str  # the sentence in the other language ("" for monolingual text)
    suggestions: tuple[str, ...]
    field: str
    status: str
    concept_id: str
    source_url: str

    @property
    def original(self) -> str:
        return self.text[self.start:self.end]


def read_jsonl(path: Path) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def load_fields(path: Path, known: set[str]) -> dict[str, list[str]]:
    """``recid -> fields`` from the TSV; ``*`` is the default."""
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        recid, fields = line.split("\t")
        out[recid] = [f.strip() for f in fields.split(";")]
        if unknown := [f for f in out[recid] if f not in known]:
            raise ValueError(f"{path}: unknown field(s) for {recid}: {', '.join(unknown)}")
    if "*" not in out:
        raise ValueError(f"{path}: missing default '*' row")
    return out


def _plain(word: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", word) if not unicodedata.combining(c))


def _rendered(key: str, ca_words: list[str]) -> bool:
    """Whether every content word of ``key`` has a close variant in ``ca_words`` (africà ~ africanes).

    Compared by prefix, ignoring accents: the TERMCAT forms do not list every adjective inflection.
    """
    words = [_plain(w) for w in key.split()]
    content = [w for w in words if len(w) > 3] or words
    return all(any(c.startswith(w[: max(4, len(w) - 2)]) for c in ca_words) for w in content)


def _index_from_utf16(text: str) -> dict[int, int]:
    pos, out = 0, {0: 0}
    for i, ch in enumerate(text):
        pos += 2 if ord(ch) > 0xFFFF else 1
        out[pos] = i + 1
    return out


def _doubtful(f: Finding) -> bool:
    """A foreign term that is not in the English sentence was probably not left untranslated."""
    words, other = (" ".join(t[2] for t in tokens(s)) for s in (f.original, f.other))
    return f.kind == "foreign" and f" {words} " not in f" {other} "


class Detector:
    def __init__(self, index: Index):
        self.index = index
        self.ca_keys: dict[int, tuple[str, ...]] = {}  # tuples: a set per concept takes ~100 MB
        for key, entries in index.keys.items():
            for concept in {e.concept for e in entries if e.lang == "ca"}:
                self.ca_keys[concept] = (*self.ca_keys.get(concept, ()), key)

    def check_ca(self, recid: str, sentence_id: str, text: str, other: str, fields: list[str],
                 adapted: bool = False) -> list[Finding]:
        at = _index_from_utf16(text)
        out = []
        for m in self.index.check(sentence_id, text, fields, ["nonpreferred", "foreign"]):
            f = Finding(recid, sentence_id, m.kind, "high", "ca", at[m.start], at[m.end], text, other,
                        tuple(m.replacements), m.field, m.status, m.concept_id, m.source_url)
            if adapted or _doubtful(f):
                f = replace(f, confidence="low")
            out.append(f)
        return out

    def check_pair(self, recid: str, sentence_id: str, en: str, ca: str, fields: list[str],
                   adapted: bool = False) -> list[Finding]:
        out = []
        for start, end, top, confidence, suggestions in self._unrendered(en, ca, fields):
            c = self.index.concepts[top.concept]
            out.append(Finding(recid, sentence_id, KIND, "low" if adapted else confidence, "en", start, end,
                               en, ca, suggestions, c.field, top.jerarquia, c.concept_id, c.source_url))
        return out

    def missing(self, block_id: str, en: str, ca: str, fields: list[str]) -> list[Match]:
        """High-confidence ``untranslated_as_termcat`` terms, once each, as API matches.

        Which Catalan words are wrong is unknown, so the matches are empty spans at the end of ``ca``.
        Terms left in English are skipped: ``Index.check`` reports those where they are.
        """
        at = len(ca.encode("utf-16-le")) // 2
        ca_text = f" {' '.join(t[2] for t in tokens(ca))} "
        out: dict[str, Match] = {}
        for start, end, top, confidence, suggestions in self._unrendered(en, ca, fields):
            c, original = self.index.concepts[top.concept], en[start:end]
            left = f" {' '.join(t[2] for t in tokens(original))} " in ca_text
            if confidence != "high" or left or c.concept_id in out:
                continue
            out[c.concept_id] = Match(
                block_id=block_id, start=at, end=at, original=original, kind=MISSING, replacements=list(suggestions),
                concept_id=c.concept_id, field=c.field, repertoire=c.repertoire, status=top.jerarquia,
                term_lang=top.lang, definition=c.definition, source_url=c.source_url, license=c.license)
        return list(out.values())

    def _unrendered(self, en: str, ca: str, fields: list[str]):
        """``(start, end, entry, confidence, suggestions)`` of the English terms without a TERMCAT rendering."""
        ix = self.index
        toks = tokens(en)
        joinable = [bool(JOINABLE.fullmatch(en[a[1]:b[0]])) for a, b in zip(toks, toks[1:])]
        ca_words = [_plain(w) for t in tokens(ca) for w in {t[2], *t[2].split("-")}]  # nord-africà
        i = 0
        while i < len(toks):
            for n in range(min(ix.max_tokens, len(toks) - i), 0, -1):
                if n > 1 and not all(joinable[i:i + n - 1]):
                    continue
                key = " ".join(t[2] for t in toks[i:i + n])
                entries = [e for e in ix.keys.get(key, []) if e.lang == "en"]
                if not entries:
                    continue
                start, end = toks[i][0], toks[i + n - 1][1]
                if f := self._missing(entries, en[start:end], n, ca_words, fields):
                    yield start, end, *f
                i += n
                break
            else:
                i += 1

    def _missing(self, entries, original: str, ntokens: int, ca_words: list[str], fields: list[str]):
        """``(entry, confidence, suggestions)`` when the English term has no TERMCAT rendering in ``ca_words``."""
        ix = self.index
        if original.lower().startswith("to "):  # verb entries ("to find"), which match any infinitive
            return None
        if ntokens == 1 and len(original) < FOREIGN_MIN_CHARS:
            return None
        scoped = [e for e in entries if ix.concepts[e.concept].field in fields]
        in_field = bool(scoped)
        scoped = scoped or [e for e in entries if ix.concepts[e.concept].field == MULTI]
        if not scoped:
            return None
        # a translation is accepted if it is a Catalan form of any concept with this English term, except the first
        # word alone of the scoped term: "aprenentatge" (another field) for "aprenentatge automàtic"
        own = {k for e in scoped for k in self.ca_keys.get(e.concept, ())}
        heads = {k.split()[0] for k in own if " " in k} - own
        if any(_rendered(k, ca_words) for e in entries for k in self.ca_keys.get(e.concept, ()) if k not in heads):
            return None
        suggestions = ix._replacements(scoped, original)
        if not suggestions:
            return None
        # a single word is only trusted when it is a term of the field with one possible translation
        renderings = {tuple(ix.concepts[e.concept].preferred[0]) for e in entries if ix.concepts[e.concept].preferred}
        confidence = "high" if ntokens > 1 or (in_field and len(renderings) == 1) else "low"
        return scoped[0], confidence, tuple(suggestions)


def find_discrepancies(index: Index, corpus: Path, fields_file: Path = FIELDS_FILE,
                       only: list[str] | None = None) -> list[Finding]:
    """Run both checks over the corpus release files under ``corpus``."""
    fields = load_fields(fields_file, set(index.field_counts))
    detector = Detector(index)
    out: list[Finding] = []
    pairs = read_jsonl(corpus / PAIRS_FILE)
    for row in pairs:
        recid = row["zenodo_recid"]
        if row["quality"] == "low" or (only and recid not in only):
            continue
        en, ca = row["translation"]["en"], row["translation"]["ca"]
        sel, adapted = fields.get(recid, fields["*"]), row["is_adapted"]
        found = detector.check_ca(recid, row["id"], ca, en, sel, adapted)
        # a term left in English is already reported on the Catalan side
        left = {f.original.casefold() for f in found if f.kind == "foreign"}
        found += [f for f in detector.check_pair(recid, row["id"], en, ca, sel, adapted)
                  if f.original.casefold() not in left]
        out += found
    mono = corpus / MONO_FILE
    for i, row in enumerate(read_jsonl(mono) if mono.exists() else []):
        recid = row["recid"]
        if not only or recid in only:
            out += detector.check_ca(recid, f"{recid}-mono-{i}", row["text"], "", fields.get(recid, fields["*"]))
    return out
