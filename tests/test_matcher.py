import pytest
from fastapi.testclient import TestClient

from termcat_datasets.inflect import pluralize, pluralize_form
from termcat_datasets.matcher import build_index, expand_form
from termcat_datasets.serve import create_app


def t(lang, term, tipus="equivalent", jerarquia="", forms=None):
    return {"lang": lang, "term": term, "forms": forms or [term], "tipus": tipus, "jerarquia": jerarquia,
            "categoria": ""}


def concept(cid, field, terms, definition=None):
    return {"concept_id": cid, "dataset_name": cid.split(":")[0].title(), "field": field, "terms": terms,
            "definitions": [{"lang": "ca", "text": definition}] if definition else [],
            "source_url": f"https://example.org/{cid}", "license": "CC BY 3.0"}


ROWS = [
    concept("salut:1", "Ciències de la salut", [
        t("ca", "acollida", "principal", "terme pral."),
        t("ca", "acolliment", "remissio", "sin. compl."),
        t("es", "acogida"), t("en", "reception")], definition="Acció d'acollir."),
    concept("salut:2", "Ciències de la salut", [
        t("ca", "aprenentatge automàtic", "principal", "terme pral."),
        t("en", "machine learning")]),
    concept("salut:3", "Ciències de la salut", [
        t("ca", "esmena oral", "principal", "terme pral."), t("es", "enmienda oral"), t("es", "oral")]),
    concept("dret:1", "Dret", [
        t("ca", "esmena", "principal", "terme pral."), t("es", "enmienda")]),
    concept("multi:1", "Repertoris multidisciplinaris", [
        t("ca", "programari", "principal", "terme pral."), t("en", "software")]),
    concept("multi:2", "Repertoris multidisciplinaris", [
        t("ca", "parsejar", "remissio", "den. desest."), t("ca", "analitzar", "principal", "terme pral.")]),
    concept("salut:4", "Ciències de la salut", [
        t("ca", "pacient", "principal", "terme pral."), t("es", "paciente"), t("es", "cultura"),
        t("ca", "cultura", "principal", "terme pral.")]),
]
SALUT = ["Ciències de la salut"]


def kinds(matches):
    return [(m.kind, m.original, m.replacements) for m in matches]


def test_expand_form():
    assert expand_form("exempt -a") == ["exempt", "exempta"]
    assert expand_form("absoluto ‑ta") == ["absoluto", "absoluta"]
    assert expand_form("ombudsman [m]") == ["ombudsman"]
    assert expand_form("wholesaler/retailer") == []


def test_pluralize():
    assert pluralize(["objectiu", "operatiu"], "ca") == ["objectius", "operatius"]
    assert pluralize(["acció"], "ca") == ["accions"]
    assert pluralize(["esmena", "de", "llei"], "ca") == ["esmenes", "de", "llei"]
    assert pluralize(["rate", "of", "change"], "en") == ["rates", "of", "change"]
    assert pluralize(["enmienda"], "es") == ["enmiendas"]


@pytest.mark.parametrize("form, feminine", [
    ("absolut -a", "absoluta"), ("analògic -a", "analògica"), ("abocat -ada", "abocada"), ("adaptat -ada", "adaptada"),
    ("agrari -ària", "agrària"), ("casolà -ana", "casolana"), ("nerviós -osa", "nerviosa"), ("boví -ina", "bovina"),
    ("citogen -ògena", "citògena"), ("epigin -ígina", "epígina"), ("eixarreït -ida", "eixarreïda"),
    ("jutge -essa", "jutgessa"), ("catador -a", "catadora"), ("prematuro -a", "prematura"), ("agrario -ria", "agraria"),
    ("manipulador -a d'aliments", "manipuladora d'aliments"),
])
def test_feminine(form, feminine):
    assert expand_form(form) == [form.replace(" -" + form.split(" -")[1].split(" ")[0], ""), feminine]


def test_feminine_without_match_keeps_masculine():
    assert expand_form("paràleg -òloga") == ["paràleg"]


@pytest.mark.parametrize("lang, pairs", [
    ("ca", """país:països veí:veïns avís:avisos compromís:compromisos pastís:pastissos passadís:passadissos
        paradís:paradisos anglès:anglesos interès:interessos procés:processos nerviós:nerviosos esbós:esbossos
        anticòs:anticossos repòs:reposos autobús:autobusos talús:talussos matalàs:matalassos envàs:envasos
        gas:gasos cos:cossos ús:usos recurs:recursos univers:universos intens:intensos peix:peixos índex:índexs
        cafè:cafès comitè:comitès setè:setens paté:patés menú:menús comú:comuns esquí:esquís maniquí:maniquins
        pla:plans vi:vins català:catalans examen:exàmens origen:orígens patogen:patògens liquen:líquens
        androgin:andrògins tren:trens braç:braços aigua:aigües País:Països"""),
    ("es", """país:países común:comunes acción:acciones autobús:autobuses examen:exámenes orden:órdenes
        régimen:regímenes tren:trenes fax:faxes gas:gases test:tests menú:menús luz:luces"""),
    ("en", "human:humans woman:women child:children tooth:teeth analysis:analyses body:bodies"),
])
def test_plural_rules(lang, pairs):
    pairs = [p.split(":") for p in pairs.split()]
    assert [pluralize([w], lang) for w, _ in pairs] == [[p] for _, p in pairs]


def test_invariable_words_are_not_pluralized():
    for w in ("sistemes", "instruments", "virus", "temps", "ADN", "portaesquís", "submenús"):
        assert pluralize([w], "ca") is None
    assert pluralize(["crisis"], "es") is None and pluralize(["tórax"], "es") is None


def test_pluralize_form_stops_at_elided_preposition():
    assert pluralize_form("posició d'equilibri", "ca") == "posicions d'equilibri"


def test_plural_suggestion_is_spelled_correctly():
    ix = build_index([concept("dret:2", "Dret", [
        t("ca", "país", "principal", "terme pral."), t("es", "nación"), t("en", "country")])])
    assert kinds(ix.check("b", "Les naciones.", ["Dret"])) == [("foreign", "naciones", ["països"])]


def test_nonpreferred_with_plural_and_case():
    ix = build_index(ROWS)
    assert kinds(ix.check("b", "Els Acolliments són bons.", SALUT)) == [
        ("nonpreferred", "Acolliments", ["Acollides"])]


def test_longest_match_and_foreign():
    ix = build_index(ROWS)
    ms = ix.check("b", "Fem machine learning i una enmienda oral.", SALUT)
    assert kinds(ms) == [("foreign", "machine learning", ["aprenentatge automàtic"]),
                         ("foreign", "enmienda oral", ["esmena oral"])]
    assert ms[0].term_lang == "en" and ms[0].repertoire == "Salut"


def test_field_scope_and_multidisciplinary_fallback():
    ix = build_index(ROWS)
    # "enmienda" alone is only in Dret: out of scope for health; software comes from the multidisciplinary set
    assert kinds(ix.check("b", "La enmienda i el software.", SALUT)) == [("foreign", "software", ["programari"])]
    assert kinds(ix.check("b", "La enmienda.", ["Dret"])) == [("foreign", "enmienda", ["esmena"])]


def test_foreign_filters():
    ix = build_index(ROWS)
    # "cultura" is also Catalan; "oral" is a short single token
    assert ix.check("b", "La cultura oral.", SALUT, kinds=["foreign"]) == []


def test_info_needs_definition_or_several_tokens():
    ix = build_index(ROWS)
    assert kinds(ix.check("b", "L'acollida del pacient.", SALUT, kinds=["info"])) == [("info", "acollida", [])]
    assert ix.check("b", "L'acollida.", SALUT, kinds=["info"])[0].definition == "Acció d'acollir."


def test_utf16_offsets_and_joinable_gaps():
    ix = build_index(ROWS)
    text = "😀 àcollida, acolliment. machine. learning"
    ms = ix.check("b", text, SALUT)
    assert kinds(ms) == [("nonpreferred", "acolliment", ["acollida"])]
    m = ms[0]
    assert (m.start, m.end) == (text.index("acolliment") + 1, text.index("acolliment") + 1 + len("acolliment"))


def test_desestimated_suggests_preferred():
    ix = build_index(ROWS)
    assert kinds(ix.check("b", "Cal parsejar el fitxer.", SALUT)) == [("nonpreferred", "parsejar", ["analitzar"])]


def test_api():
    client = TestClient(create_app(build_index(ROWS)))
    assert {"field": "Dret", "concepts": 1} in client.get("/fields").json()
    body = {"language": "ca-ES", "fields": SALUT, "blocks": [{"id": "b1", "text": "El acolliment."}]}
    r = client.post("/check", json=body).json()
    assert r["matches"][0]["block_id"] == "b1" and r["matches"][0]["replacements"] == ["acollida"]
    assert client.post("/check", json={**body, "language": "en-US"}).json() == {"matches": []}
    assert client.post("/check", json={**body, "fields": ["Nope"]}).status_code == 400
