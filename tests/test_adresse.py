import pytest
import pandas as pd
from tantivy import Index
from stedfesting.analyzere import bygg_raw_analyser, enkel_analyser
from stedfesting.innlasting_gatadresse import bygg_skjema, pretokenize
from stedfesting.adresse import GateAdresse, søk_adresser


def lag_adresse_index():
    index = Index(bygg_skjema(), reuse=False)

    små_bokstaver_analyser = bygg_raw_analyser()
    index.register_tokenizer("gatenavn", enkel_analyser)
    index.register_tokenizer("små", enkel_analyser)
    index.register_fast_field_tokenizer("små", små_bokstaver_analyser)

    with index.writer() as writer:

        adresser = [
            GateAdresse("Akersveien", 26, None, 177, "Oslo", 301),
            GateAdresse("Akersveien", 26, "B", 177, "Oslo", 301),
            GateAdresse("Jernbaneplassen", 12, None, 2211, "Kongsvinger", 3401),
            GateAdresse("Ottervegen", 23, None, 2211, "Kongsvinger", 3401),
            GateAdresse("Kronprinsesse Märthas plass", 1, None, 160, "Oslo", 301),
        ]

        for i, adresse in enumerate(adresser, start=1):
            doc = adresse.få_dokument(i)
            writer.add_document(doc)

    index.reload()

    return index


testdata = [
    ("Øvregate", ("øvre", "gate")),
    ("Øvre gata", ("øvre", "gata")),
    ("Sølyalleen ", ("søly", "alleen")),
    ("Maridalsveien", ("maridals", "veien")),
    ("Akersveien", ("akers", "veien")),
    ("Akersv.", ("akersv",)),
    ("Pilestredet ", ("pile", "stredet")),
    ("Parkpassasjen", ("park", "passasjen")),
    ("St Olavs pl", ("st", "sankt", "olavs", "pl", "plass")),
]


@pytest.mark.parametrize("gatenavn,forventet", testdata)
def test_pretokenize(gatenavn, forventet):
    result = tuple(pretokenize(gatenavn))

    assert result == forventet


testdata = [
    (GateAdresse("Akersveien", 26, None, 177, "Oslo", 301), 1),
    (GateAdresse("Akersvn.", 26, None, 177, "Oslo", 301), 1),
    (GateAdresse("Akerveien", 26, None, 177, "Oslo", 301), 1),
    (GateAdresse("Akervegen", 26, None, 177, "Oslo", 301), 1),
    (GateAdresse("Akersveien", 26, "B", 177, "Oslo", 301), 2),
    (GateAdresse("Kr.pr.Marthas pl", 1, None, 160, "Oslo", 301), 5),
]


@pytest.mark.parametrize("adresse,forventet", testdata)
def test_velykket_søk(adresse, forventet):
    index = lag_adresse_index()

    spørring = adresse.få_spørring(index.schema)

    searcher = index.searcher()
    resultat = searcher.search(spørring, count=False)

    assert resultat.hits

    _, address = resultat.hits[0]
    best_doc = searcher.doc(address)
    assert best_doc.get_first("adresseid") == forventet


def test_søk():
    index = lag_adresse_index()

    adresser = pd.Series(
        [
            GateAdresse("Akersveien", 26, None, 177, "Oslo", 301),
        ],
        index=pd.MultiIndex.from_tuples(
            [(974716887, "adr_1")], names=["orgnrbed", None]
        ),
    )

    adr_id, _ = søk_adresser(index, adresser)
    adr_id.item() == 1
