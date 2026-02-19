import pytest
from tantivy import Query, Index
from stedfesting.analyzere import bygg_firmanavn_analyser
from stedfesting.bedrift import Bedrift
from stedfesting.innlasting_bedrifter import bygg_skjema


def lag_bedrift_index():
    index = Index(bygg_skjema())
    
    firmanavn_analyser = bygg_firmanavn_analyser()
    index.register_tokenizer("firmanavn", firmanavn_analyser)

    with index.writer() as writer:

        bedrifter = [
            Bedrift(
                "Statistisk sentralbyråd",
                None,
                "84.110",
                4721090000,
                None,
                301,
                131,
            ),
            Bedrift(
                "Statistisk sentralbyråd",
                None,
                "84.110",
                None,
                "Jernbaneplassen",
                3401,
                2211,
            ),
            Bedrift(
                "COOP Extra",
                "Kongsvinger",
                "47.111",
                None,
                None,
                3401,
                2212,
            ),
        ]

        for i, bedrift in enumerate(bedrifter, start=1):
            doc = bedrift.få_dokument(i)
            writer.add_document(doc)

    index.reload()

    return index


testdata = [
    (
        Bedrift(
            "Statistisk sentralbyråd",
            None,
            "84.110",
            4721090000,
            None,
            301,
            131,
        ),
        1,
    ),
    (
        Bedrift(
            "Statistisk sentralbyråd",
            "Avd. Kongsvinger",
            None,
            None,
            "Jernbaneplassen",
            3401,
            2211,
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
