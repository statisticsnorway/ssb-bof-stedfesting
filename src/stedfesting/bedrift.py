from dataclasses import dataclass
from functools import partial
import re
from typing import Self, cast
from tantivy import Document, Occur, Query, Index, Schema, Searcher
import pandas as pd
from pandas.api.typing import NAType
from stedfesting.analyzere import enkel_analyser, firmanavn_analyser
from stedfesting.innlasting_bedrifter import telefonnummer_til_int64


# Ordliste, som tyder på at oppgitt adresse viser til et sted eller en bygning, og ikke en gateadresse.
# f.eks "Ski storsenter"
# Målet er å trene en maksinlæringsmodell til å gjennkjenne dette (med Spacy)
ORDLISTE_STED = [
    "senter",
    "storsenter",
    "kjøpesenter",
    "butikksenter",
    "shoppingsenter",
    "helsesenter",
    "legesenter",
    "bydelssenter",
    "tannlegesenter",
    "næringssenter",
    "skole",
    "barneskole",
    "ungdomskole",
    "videregående",
    "vgs",
    "høyskole",
    "universitet",
    "industriområde",
    "næringsområde",
    "industripark",
    "næringspark",
    "handelspark",
    "innovasjonspark",
    "næringshage",
    "bygg",
    "skur",
    "pier",
    "gård",
    "gard",
]
ER_STED = re.compile(rf"\b({r'|'.join(ORDLISTE_STED)})\b")


@dataclass(slots=True)
class Bedrift:
    navn: str
    filial: str | None | NAType
    sn2025_1: str | None | NAType
    telefonnummer: int | None | NAType
    sted: str | None | NAType
    kommunenummer: int
    postnummer: int
    orgnummer: int
    foretak_orgnummer: int

    def få_spørring(self: Self, schema: Schema):
        tokens_navn = firmanavn_analyser.analyze(self.navn)
        delspørringer = []

        # Søker etter bedriftsnavn, kjede og filal
        navn_spørringer: list[Query] = []
        navn_spørringer.extend(
            (
                Query.fuzzy_term_query(schema, "navn", token)
                if (len(token) > 2) and not token.isdigit()
                else Query.term_query(schema, "navn", token)
            )
            for token in tokens_navn
        )
        navn_spørringer.extend(
            (
                Query.fuzzy_term_query(schema, "kjede", token)
                if (len(token) > 2) and not token.isdigit()
                else Query.term_query(schema, "kjede", token)
            )
            for token in tokens_navn
        )
        if not pd.isna(self.filial):
            tokens_filial = firmanavn_analyser.analyze(self.filial)
            navn_spørringer.extend(
                (
                    Query.fuzzy_term_query(schema, "navn", token)
                    if (len(token) > 2) and not token.isdigit()
                    else Query.term_query(schema, "navn", token)
                )
                for token in tokens_filial
            )
            navn_spørringer.extend(
                (
                    Query.fuzzy_term_query(schema, "filial", token)
                    if (len(token) > 2) and not token.isdigit()
                    else Query.term_query(schema, "filial", token)
                )
                for token in tokens_filial
            )

        if not pd.isna(self.telefonnummer):
            navn_spørringer.append(
                Query.term_query(schema, "telefonnummer", self.telefonnummer)
            )

        navn_spørring = Query.boolean_query(
            [(Occur.Should, q) for q in navn_spørringer]
        )

        if not pd.isna(self.sn2025_1):
            navn_spørring = Query.boolean_query(
                [
                    (Occur.Must, navn_spørring),
                    (
                        Occur.Should,
                        (Query.term_query(schema, "nace_kode", self.sn2025_1)),
                    ),
                ]
            )

        delspørringer.append(navn_spørring)

        orgnummer_spørring = Query.boolean_query(
            [
                (Occur.Should, Query.term_query(schema, "orgnummer", self.orgnummer)),
                (
                    Occur.Should,
                    Query.term_query(schema, "orgnummer", self.foretak_orgnummer),
                ),
            ]
        )

        delspørringer.append(orgnummer_spørring)

        if not pd.isna(self.sted):
            tokens_sted = enkel_analyser.analyze(self.sted)
            sted_spørringer = [
                Query.fuzzy_term_query(schema, "navn", token) for token in tokens_sted
            ]
            sted_spørring = Query.boolean_query(
                [(Occur.Should, q) for q in sted_spørringer]
            )

            delspørringer.append(sted_spørring)

        return Query.boolean_query(
            [
                (
                    Occur.Must,
                    Query.disjunction_max_query(delspørringer),
                ),
                (
                    Occur.Must,
                    Query.term_query(schema, "kommunenummer", self.kommunenummer),
                ),
                (Occur.Must, Query.term_query(schema, "postnummer", self.postnummer)),
            ]
        )

    def få_dokument(self: Self, adresseid: int) -> Document:
        doc = Document()

        doc.add_text("kjede", self.navn)
        if not pd.isna(self.filial):
            doc.add_text("filial", self.filial)
        if not pd.isna(self.sn2025_1):
            doc.add_text("nace_kode", self.sn2025_1)
        if not pd.isna(self.telefonnummer):
            doc.add_unsigned("telefonnummer", self.telefonnummer)
        doc.add_unsigned("kommunenummer", self.kommunenummer)
        doc.add_unsigned("postnummer", self.postnummer)
        doc.add_unsigned("adresseid", adresseid)

        return doc


def bedrift_fra_situtakk(situtakk: pd.DataFrame) -> pd.Series:
    situtakk = situtakk.set_index("orgnrbed")

    bedrift_felt = [
        "navn",
        "karakt",
        "sn2025_1",
        "telefonnummer",
        "sted",
        "komm_nr",
        "post_nr",
    ]
    adresselinje_felt = ["f_adr1", "f_adr2", "f_adr3"]

    adresselinjer = cast(
        pd.Series, situtakk[adresselinje_felt].stack().astype(pd.StringDtype())
    )

    steder = (
        adresselinjer.loc[adresselinjer.str.contains(ER_STED, regex=True)]
        .groupby(level=0)
        .agg("\n".join)
    )

    kommunenummer = situtakk["fkommune"].combine_first(situtakk["pkommune"])
    postnummer = situtakk["f_postnr"].combine_first(situtakk["p_postnr"])
    telefonnummer = situtakk["telefon"].map(telefonnummer_til_int64, na_action="ignore")

    bedrift_df = pd.concat(
        [
            situtakk["navn"],
            situtakk["karakt"],
            situtakk["sn2025_1"],
            telefonnummer,
            steder,
            kommunenummer.astype(pd.Int64Dtype()),
            postnummer.astype(pd.Int64Dtype()),
        ],
        axis="columns",
        keys=bedrift_felt,
    )

    return bedrift_df.loc[
        bedrift_df["komm_nr"].notna() & bedrift_df["post_nr"].notna()
    ].apply(lambda r: Bedrift(*r), axis=1, result_type="reduce")


def _søk_bedrift(bedrift: Bedrift, skjema: Schema, søker: Searcher):

    spørring = bedrift.få_spørring(skjema)
    resultat = søker.search(spørring)

    if resultat.hits:
        score, plassering = resultat.hits[0]
        best_doc: Document = søker.doc(plassering)
        return score, best_doc.get_first("adresseid")

    return None, None


def søk_bedrifter(søke_indeks: Index, bedrifter: pd.Series):
    søker = søke_indeks.searcher()
    skjema = søke_indeks.schema

    score, result = zip(
        *bedrifter.map(
            partial(_søk_bedrift, søker=søker, skjema=skjema),
        )
    )
    return (
        pd.Series(result, index=bedrifter.index, name="adresse_id"),
        pd.Series(score, index=bedrifter.index, name="score"),
    )
