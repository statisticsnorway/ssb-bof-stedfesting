import pytest
from tantivy import Query, Index, Document
from stedfesting.analyzere import bygg_firmanavn_analyser
from stedfesting.bedrift import Bedrift
from stedfesting.innlasting_bedrifter import bygg_skjema


def lag_bedrift_index():
    index = Index(bygg_skjema())
    
    firmanavn_analyser = bygg_firmanavn_analyser()
    index.register_tokenizer("firmanavn", firmanavn_analyser)

    with index.writer() as writer:

        bedrifter = [
            Document.from_dict({
                "navn": "Statistisk sentralbyrå",
                "nace_kode": "84.110",
                "telefonnummer": 4721090000,
                "kommunenummer": 301,
                "postnummer": 131,
            }, index.schema),
            Document.from_dict({
                "navn": "Statistisk sentralbyrå",
                "nace_kode": "84.110",
                "sted": "Jernbaneplassen",
                "kommunenummer": 3401,
                "postnummer": 2211,
            }, index.schema),
            Document.from_dict({
                "kjede": "COOP Extra",
                "filial": "Kongsvinger",
                "nace_kode": "47.111",
                "kommunenummer": 3401,
                "postnummer": 2212,
            }, index.schema),
        ]

        for i, doc in enumerate(bedrifter, start=1):
            doc.add_unsigned("adresseid", i)
            writer.add_document(doc)

    index.reload()

    return index


testdata = [
    (
        Bedrift(
            "Statistisk sentralbyrå",
            None,
            "84.110",
            4721090000,
            None,
            301,
            131,
            974716895,
            972417807
        ),
        1,
    ),
    (
        Bedrift(
            "Statistisk sentralbyrå",
            "Avd. Kongsvinger",
            None,
            None,
            "Jernbaneplassen",
            3401,
            2211,
            974716895,
            972417807
        ),
        2,
    ),
    (
        Bedrift(
            "COOP ØST SA",
            "AVD 2483 EXTRA KONGSVINGER",
            "47.111",
            None,
            None,
            3401,
            2212,
            995703564,
            948432617,
        ),
        3,
    ),
]

@pytest.mark.parametrize(("bedrift", "forventet"), testdata)
def test_velykket_søk(bedrift, forventet):
    index = lag_bedrift_index()

    spørring = bedrift.få_spørring(index.schema)

    searcher = index.searcher()

    resultat = searcher.search(spørring)

    assert resultat.hits

    _, address = resultat.hits[0]
    best_doc = searcher.doc(address)
    assert best_doc.get_first("adresseid") == forventet
