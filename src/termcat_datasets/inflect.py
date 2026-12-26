"""Rule-based feminine and plural forms for TERMCAT terms (Catalan, Spanish, English).

The exception lists cover the vocabulary of the TERMCAT datasets; they are not a full inflection lexicon.
Catalan plurals are shown to users as suggestions; Spanish and English ones are only used for matching.
"""

from __future__ import annotations

import re

TOKEN = re.compile(r"[^\W_]+(?:[-·][^\W_]+)*")

PREPOSITIONS = {
    "ca": {"de", "del", "dels", "d", "per", "amb", "a", "al", "als", "en", "sense", "sobre", "contra", "entre",
           "segons", "sota"},
    "es": {"de", "del", "para", "con", "a", "al", "en", "sin", "sobre", "contra", "por", "entre", "según", "bajo"},
    "en": {"of", "for", "in", "on", "with", "to", "from", "by", "against", "at", "per"},
}
ARTICLES = {"el", "la", "els", "les", "l", "lo", "los", "las", "the", "un", "una", "a", "an"}

PLAIN = str.maketrans("àáèéíïòóúü", "aaeeiioouu")
GRAVE = str.maketrans("aeiou", "àèíòú")  # Catalan accent of a stressed open vowel
ACUTE = str.maketrans("aeiou", "áéíóú")


# --- feminine ----------------------------------------------------------------

def feminine(base: str, suffix: str) -> str | None:
    """Feminine of the last word of ``base`` from TERMCAT's abbreviated ending: ``agrari``, ``ària`` -> ``agrària``.

    The ending replaces the tail that best matches it (ignoring accents) and is no longer than it.
    """
    head, sep, word = base.rpartition(" ")
    plain, end = word.lower().translate(PLAIN), suffix.lower().translate(PLAIN)
    if end == "a":  # -a is added to the masculine: analògic -a, alumne -a, francès -a
        if plain[-1] in "oe":
            word = word[:-1]
        elif re.search(r"[àèéíòóú]s$", word):
            word = word[:-2] + word[-2:].translate(PLAIN)
        return head + sep + word + suffix

    def common(i: int) -> int:
        n = 0
        while n < min(len(plain) - i, len(end)) and plain[i + n] == end[n]:
            n += 1
        return n

    starts = [i for i in range(max(0, len(word) - len(end)), len(word)) if plain[i] == end[0]]
    if starts:
        i = max(starts, key=lambda i: (common(i), i))
        if word[i] in "ïü" and suffix[0] in "iu":  # eixarreït -ida -> eixarreïda
            suffix = word[i] + suffix[1:]
        return head + sep + word[:i] + suffix
    if suffix.isascii() and suffix[0] in "aeiou" and plain[-1] not in "aeiou":  # abat -essa
        return base + suffix
    return None


# --- plurals -----------------------------------------------------------------

CA_IRREGULAR = {
    # monosyllables with a dropped -n
    "pa": "pans", "pla": "plans", "gra": "grans", "sa": "sans", "va": "vans", "bla": "blans", "mà": "mans",
    "ple": "plens", "fre": "frens", "be": "bens", "bé": "béns", "vi": "vins", "pi": "pins", "fi": "fins",
    "lli": "llins", "bri": "brins", "bo": "bons", "so": "sons", "to": "tons", "do": "dons", "tro": "trons",
    "bru": "bruns",
    # singulars in unstressed or unaccented -s; any other unaccented -s is taken as invariable or already plural
    **{w: w + "sos" for w in ("pas", "nas", "gras", "tas", "os", "cos", "gos", "mos", "gros", "tros", "ros", "rus")},
    **{w: w + "os" for w in (
        "gas", "cas", "vas", "ras", "mas", "pes", "mes", "pres", "gris", "llis", "pis", "bus", "fus", "fals", "dors",
        "tors", "impuls", "cens", "dens", "tens", "intens", "extens", "immens", "consens", "suspens", "propens",
        "incens", "ascens", "descens", "dispers", "immers")},
    "ús": "usos", "ós": "óssos", "falç": "falçs", "calç": "calçs",
    **{w: w for w in ("més", "només", "després")},
}
# Stressed final vowel without a dropped -n: cafès, menús, esquís
CA_ADD_S = re.compile(
    r"(sof|maharaj|jacarand|^pap|^mam)à$|(caf|comit|canap|beb|obo|perqu|bid|buf|xal)è$|é$"
    r"|(?<!com)(?<!oport)(?<!import)(?<!dej)(?<!br)ú$|((?<!alm)(?<!mol)esqu|bistur|colibr|^tit|^agut)í$")
CA_SINGLE_S = re.compile(  # envasos, anglesos, avisos, nerviosos, autobusos
    r"(env|oc|gimn|biog)às$|(?<!inter)(?<!esp)(?<!estr)(?<!palmar)(?<!baupr)ès$"
    r"|(?<!past)(?<!mass)(?<!xass)(?<!tap)(?<!cany)(?<!tam)(?<!vern)(?<!^an)(?<!^pan)(?<!narc)(?<!pedr)(?<!mest)"
    r"(?<!post)(?<!^com)(?<!^decom)(?<!^mac)(?<!^col)(?<!bord)(?<!(?<!para)d)ís$"
    r"|(?<!esb)(?<!anf)ós$|(p|cl)òs$"
    r"|(?<!barn)(?<!tram)(?<!cusc)(?<!arcab)(?<!tal)(?<!gamar)(?<!^cam)(?<!lor)(?<!lar)(?<!emb)(?<!carn)ús$")
CA_PLURAL = re.compile(r"(esqu|bistur)ís$|(men|bamb)ús$|(crudit|pat|sufl)és$")  # plurals of the loans above
HIATUS = re.compile(r"(?:[aeo]|(?<![gq])u)í(s?)$")  # país, veí, but not maniquí


def _accent_penult(w: str, table: dict[int, str], coda: str) -> str | None:
    """``w`` with its penultimate vowel accented, for unaccented paroxytones whose plural needs it."""
    m = re.fullmatch(rf"(.*?)([aeiou])((?:qu|gu(?=[ei])|[^aeiou])+{coda})", w)
    if not m or w.translate(PLAIN) != w or (m[2] in "iu" and re.search(r"[aeo]$", m[1])):
        return None
    return m[1] + m[2].translate(table) + m[3]


def _plural_ca(w: str) -> str:
    if w in CA_IRREGULAR:
        return CA_IRREGULAR[w]
    if CA_PLURAL.search(w):
        return w
    for end, rep in (("ca", "ques"), ("ga", "gues"), ("ça", "ces"), ("ja", "ges"), ("gua", "gües"), ("qua", "qües")):
        if w.endswith(end):
            return w[: -len(end)] + rep
    if w.endswith("a"):
        return w[:-1] + "es"
    if CA_ADD_S.search(w):
        return w + "s"
    if m := HIATUS.search(w):  # país -> països, veí -> veïns
        return w[: m.start() + 1] + ("ïsos" if m[1] else "ïns")
    if w[-1] in "àèíòóú":
        return w[:-1] + w[-1].translate(PLAIN) + "ns"
    if re.search(r"[àèéíòóú]s$", w):
        return w[:-2] + w[-2].translate(PLAIN) + ("sos" if CA_SINGLE_S.search(w) else "ssos")
    if w.endswith(("curs", "vers")):
        return w + "os"
    if w.endswith("s"):
        return w
    if w.endswith("ç") or (w.endswith("x") and w.translate(PLAIN) == w):  # peixos, but índexs
        return w + "os"
    # examen -> exàmens, androgin -> andrògins
    return (_accent_penult(w, GRAVE, "en|(?:[^d]g|g|m)in") or w) + "s"


ES_IRREGULAR = {
    "régimen": "regímenes", "espécimen": "especímenes", "carácter": "caracteres", "club": "clubes", "más": "más",
    **{w: w + "es" for w in ("gas", "gris", "bus", "mes", "tos")},
}


def _plural_es(w: str) -> str:
    if w in ES_IRREGULAR:
        return ES_IRREGULAR[w]
    if w.endswith("z"):
        return w[:-1] + "ces"
    if m := re.search(r"[áéíóú][ns]$", w):  # acción -> acciones, común -> comunes, but país -> países
        hiatus = re.search(r"[aeo][íú][ns]$", w)
        return w + "es" if hiatus else w[: m.start()] + m[0].translate(PLAIN) + "es"
    if w[-1] in "aeiouáéó" or re.search(r"(men|champ)ú$|(esqu|bistur)í$", w):
        return w + "s"
    if w.endswith("s") or (w.endswith("x") and w.translate(PLAIN) != w):  # crisis, tórax
        return w
    if w.endswith("n"):  # examen -> exámenes
        return (_accent_penult(w, ACUTE, "[aeio]n") or w) + "es"
    if w[-1] in "íúlrdjyx" or w.endswith(("ch", "sh")):
        return w + "es"
    return w + "s"  # tests, robots


EN_MAN = re.compile(r"(?<!^hu)(?<!^ger)(?<!ro)(?<!^ra)(?<!cay)(?<!cai)(?<!anda)(?<!sha)(?<!otto)(?<!tali)(?<!rai)man$")
EN_IRREGULAR = (("child", "children"), ("tooth", "teeth"), ("foot", "feet"), ("mouse", "mice"), ("louse", "lice"),
                ("leaf", "leaves"), ("half", "halves"), ("calf", "calves"), ("shelf", "shelves"), ("wolf", "wolves"),
                ("knife", "knives"), ("life", "lives"), ("wife", "wives"))


def _plural_en(w: str) -> str:
    if EN_MAN.search(w):
        return w[:-3] + "men"
    for end, rep in EN_IRREGULAR:
        if w.endswith(end):
            return w[: -len(end)] + rep
    if len(w) > 1 and w.endswith("y") and w[-2] not in "aeiou":
        return w[:-1] + "ies"
    if w.endswith("is"):
        return w[:-2] + "es"
    if w.endswith(("s", "x", "z", "ch", "sh")):
        return w + "es"
    return w + "s"


PLURAL = {"ca": _plural_ca, "es": _plural_es, "en": _plural_en}


def _plural_word(w: str, lang: str) -> str:
    low = w.lower()
    if low in ARTICLES or not w[-1].isalpha() or (len(w) < 3 and not (lang == "ca" and low in CA_IRREGULAR)):
        return w
    if len(w) > 1 and w.isupper():  # siglas do not inflect in Catalan and Spanish: ADN, PCR
        return w + "s" if lang == "en" else w
    plural = PLURAL[lang](low)
    keep = next((i for i, (a, b) in enumerate(zip(low, plural)) if a != b), min(len(low), len(plural)))
    return w[:keep] + plural[keep:]


def pluralize(words: list[str], lang: str) -> list[str] | None:
    """Plural of a term's tokens: the head (English) or noun and adjectives (ca/es) before a preposition."""
    cut = next((i for i, w in enumerate(words) if i and w.lower() in PREPOSITIONS[lang]), len(words))
    targets = [cut - 1] if lang == "en" else range(cut)
    out = list(words)
    for i in targets:
        out[i] = _plural_word(words[i], lang)
    return out if out != words else None


def pluralize_form(form: str, lang: str) -> str:
    """``form`` in plural, keeping its spacing and apostrophes: ``posició d'equilibri`` -> ``posicions d'equilibri``."""
    spans = list(TOKEN.finditer(form))
    out, pos = "", 0
    for m, w in zip(spans, pluralize([m.group() for m in spans], lang) or [m.group() for m in spans]):
        out += form[pos:m.start()] + w
        pos = m.end()
    return out + form[pos:]
