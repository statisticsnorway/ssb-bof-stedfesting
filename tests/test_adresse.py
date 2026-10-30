import logging
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
import pandas as pd
from tantivy import Index, Query
from stedfesting.analyzere import bygg_raw_analyser, enkel_analyser
from stedfesting.innlasting_gatadresse import bygg_skjema, pre_tokenize
from stedfesting.adresse import (
    GateAdresse,
    forretningadresse_fra_situtakk,
    søk_adresser,
)
from stedfesting.adresse import GateAdresseSpenn

logger = logging.getLogger(__name__)


@pytest.fixture()
def adresse_index():

    index = Index(bygg_skjema(), reuse=False)

    små_bokstaver_analyser = bygg_raw_analyser()
    index.register_tokenizer("gatenavn", enkel_analyser)
    index.register_tokenizer("små", enkel_analyser)
    index.register_fast_field_tokenizer("gatenavn", små_bokstaver_analyser)
    index.register_fast_field_tokenizer("små", små_bokstaver_analyser)

    with index.writer() as writer:

        adresser = [
            GateAdresse("Akersveien", 26, None, 177, "Oslo", 301),
            GateAdresse("Akersveien", 28, "B", 177, "Oslo", 301),
            GateAdresse("Jernbaneplassen", 12, None, 2211, "Kongsvinger", 3401),
            GateAdresse("Ottervegen", 23, None, 2211, "Kongsvinger", 3401),
            GateAdresse("Kronprinsesse Märthas plass", 1, None, 160, "Oslo", 301),
            GateAdresse("Akersveien", 27, None, 177, "Oslo", 301),
            GateAdresse("Bakerveien", 28, None, 177, "Oslo", 301),
            GateAdresse("Akersveien", 28, None, 177, "Oslo", 301),
        ]

        for i, adresse in enumerate(adresser, start=1):
            doc = adresse.få_dokument(i)
            writer.add_document(doc)

    index.reload()

    return index


testdata = [
    ("Øvregate", ("øvre", "gate", "g", "gt")),
    ("Øvre gata", ("øvre", "gata", "g", "gt")),
    ("Sølyalleen ", ("søly", "alleen")),
    ("Maridalsveien", ("maridals", "veien", "vn")),
    ("Akersveien", ("akers", "veien", "vn")),
    ("Akersv.", ("akersv",)),
    ("Pilestredet ", ("pile", "stredet")),
    ("Parkpassasjen", ("park", "passasjen")),
    ("St Olavs pl", ("st", "sankt", "olavs", "pl", "plass")),
]

@pytest.mark.parametrize("gatenavn,forventet", testdata)
def test_pretokenize(gatenavn, forventet):
    result = tuple(t.text for t in pre_tokenize(gatenavn).tokens)

    assert result == forventet


testdata = [
    # Presis match
    (GateAdresse("Akersveien", 26, None, 177, "Oslo", 301), 1), 
    (GateAdresse("Akersvn.", 26, None, 177, "Oslo", 301), 1),
    # Skrivefeil, Akers og Aker bør matche, enten innefor en levenshtein distanse på 2 eller med stemming.
    (GateAdresse("Akerveien", 26, None, 177, "Oslo", 301), 1),
    (GateAdresse("Akervegen", 26, None, 177, "Oslo", 301), 1),
    # Skal ikke matche Akersveien 28, uten "B"
    (GateAdresse("Akersveien", 28, "B", 177, "Oslo", 301), 2), 
    (GateAdresse("Kr.pr.Marthas pl", 1, None, 160, "Oslo", 301), 5),
    # Skal ikke matche Bakerveien (Baker og Aker er innefor en levenshtein distanse på 2)
    (GateAdresse("Akersveien", 27, None, 177, "Oslo", 301), 6),
]

# Ved feil kan disse testene passere ikke-deterministisk (dvs. gi en falsk posetiv).
# Derfor kjøres de flere ganger.
@pytest.mark.repeat(6)
@pytest.mark.parametrize(("adresse", "forventet"), testdata)
def test_velykket_søk(
    adresse_index: Index, adresse: GateAdresse | GateAdresseSpenn, forventet
):

    spørring = adresse.få_spørring(adresse_index.schema)
    logger.info(spørring)

    searcher = adresse_index.searcher()
    resultat = searcher.search(spørring, count=False, limit=1)

    assert resultat.hits

    _, docadress = resultat.hits[0]


    forventet_dok = Query.term_query(adresse_index.schema, "adresseid", forventet)
    forventet_res = searcher.search(forventet_dok, count=False, limit=1)
    _, forventet_docadress = forventet_res.hits[0]

    logger.info(spørring.explain(searcher, docadress).to_json())
    logger.info(spørring.explain(searcher, forventet_docadress).to_json())

    assert searcher.fast_field_values("adresseid", [docadress])[0] == forventet


def test_søk(adresse_index: Index):

    adresser = pd.Series(
        [
            GateAdresse("Akersveien", 26, None, 177, "Oslo", 301),
        ],
        index=pd.MultiIndex.from_tuples(
            [(974716887, "adr_1")], names=["orgnrbed", None]
        ),
    )

    adr_id, _ = søk_adresser(adresse_index, adresser)
    assert adr_id.item() == 1


def test_ta_ut_adresse():
    df = pd.DataFrame.from_records(
        [
            {
                "orgnrbed": "98212345",
                "f_adr1": "Grønnegata 18 - 20",
                "f_adr2": pd.NA,
                "f_adr3": pd.NA,
                "f_postnr": 1253,
                "f_postst": "OSLO",
                "fkommune": 301,
            }
        ],
    ).astype(pd.StringDtype())
    forventet = GateAdresseSpenn("Grønnegata", 18, 20, 1253, "OSLO", 301)
    resultat = forretningadresse_fra_situtakk(df)

    assert resultat.item() == forventet
