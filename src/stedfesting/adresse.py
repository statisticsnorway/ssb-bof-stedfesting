import pyarrow
import tantivy
from functools import partial
from itertools import chain
from typing import ClassVar, Self
import pandas as pd
from pandas.api.typing import NAType
from dataclasses import dataclass
import re
from html import unescape
from tantivy import Document, Occur, Query, Index, Schema, Searcher

from stedfesting.innlasting_gatadresse import pretokenize

unicode_html_escape = re.compile(r"&#\d{1,4};")
# Slår ut på 'v ', kan stå for vestre, isedenfor ved v/skal være trygt
motager = re.compile(r"^(?:c[\/\\.]?o|℅|ved|att)\b|^v[\/\\.]", flags=re.IGNORECASE)

# \-‐-— tar med forskellige tegn for streker slik som kobinert-bindestrek og minustegn, uttvetydelig bindestrek, tankestrek med flere.
# (første streken er bokstavelig, det tredje brukes til å angi et spenn av karakterer)
adressemønster = re.compile(
    r"\b(?P<gatenavn>[\w\/\\\s.\-‐-—’'`´]+)\s+(?P<husnummer>\d+)(?:\s*(?P<husbokstav>[a-z]))?\b",
    flags=re.IGNORECASE,
)
adressespennmønster = re.compile(
    r"\b(?P<gatenavn>[\w\/\\\s.\-‐-—’'`´]+)\s+(?P<fra_husnummer>\d+)[\/\\\-‐-—](?P<til_husnummer>\d+)",
    flags=re.IGNORECASE,
)
postboksmønster = re.compile(
    r"\b(postboks|boks|p[\/\\.]?b)\s*\d{1,4}\b", flags=re.IGNORECASE
)
aksjeselskap = re.compile(r"\ba[\/\\.]?s$", flags=re.IGNORECASE)
gård = re.compile(r"\bgård$", flags=re.IGNORECASE)

@dataclass(slots=True)
class GateAdresse:
    ARROW_TYPE: ClassVar[pyarrow.DataType] = pyarrow.struct(
        [
            pyarrow.field("gatenavn", pyarrow.string(), nullable=False),
            pyarrow.field("husnummer", pyarrow.int64(), nullable=False),
            pyarrow.field("husbokstav", pyarrow.string(), nullable=True),
            pyarrow.field("postnummer", pyarrow.int64(), nullable=False),
            pyarrow.field("poststed", pyarrow.string(), nullable=False),
            pyarrow.field("kommunenummer", pyarrow.int64(), nullable=False),
        ]
    )

    gatenavn: str
    husnummer: int
    husbokstav: str | None | NAType
    postnummer: int
    poststed: str
    kommunenummer: int

    def få_spørring(self, schema: Schema):
        gatetokens = pretokenize(self.gatenavn)
        gatenavnspørringer: list[tuple[Occur, Query]] = [
            (
                Occur.Must,
                (
                    Query.fuzzy_term_query(schema, "gatenavn", token, distance=2)
                    # Bruker ikke fuzzy søk på nummere i gatenavn, slik at Gate 3 i Målselv ikke gir treff på Gate 1
                    if not any(tegn.isdigit() for tegn in token)
                    else Query.term_query(schema, "gatenavn", token)
                ),
            )
            for token in gatetokens
        ]
        adressesprøringer: list[tuple[Occur, Query]] = [
            (Occur.Must, Query.boolean_query(gatenavnspørringer)),
            (Occur.Must, Query.term_query(schema, "husnummer", self.husnummer)),
            (Occur.Must, Query.term_query(schema, "postnummer", self.postnummer)),
        ]
        if not pd.isna(self.husbokstav):
            adressesprøringer.append(
                (
                    Occur.Must,
                    Query.term_query(
                        schema, "husbokstav", self.husbokstav.lower().strip()
                    ),
                )
            )
        else:
            adressesprøringer.append(
                (Occur.MustNot, Query.term_query(schema, "husbokstav", "b"))
            )

        return Query.boolean_query(adressesprøringer)

    def få_dokument(self, adresseid) -> Document:
        doc = Document()
        gatenavn = " ".join(pretokenize(self.gatenavn))
        doc.add_text("gatenavn", gatenavn)
        doc.add_integer("husnummer", self.husnummer)
        if not pd.isna(self.husbokstav):
            doc.add_text("husbokstav", self.husbokstav)
        doc.add_integer("postnummer", self.postnummer)
        doc.add_text("poststed", self.poststed)
        doc.add_integer("kommunenummer", self.kommunenummer)
        doc.add_integer("adresseid", adresseid)
        return doc

    def to_pyarrow_scalar(self):
        pyarrow.scalar(
            {
                "gatenavn": self.gatenavn,
                "husnummer": self.husnummer,
                "husbokstav": self.husbokstav if not pd.isna(self.husbokstav) else None,
                "postnummer": self.postnummer,
                "poststed": self.poststed,
                "kommunenummer": self.kommunenummer,
            },
            type=self.ARROW_TYPE
        )


@dataclass(slots=True)
class GateAdresseSpenn:
    ARROW_TYPE: ClassVar[pyarrow.DataType] = pyarrow.struct(
        [
            pyarrow.field("gatenavn", pyarrow.string(), nullable=False),
            pyarrow.field("fra_husnummer", pyarrow.int64(), nullable=False),
            pyarrow.field("til_husnummer", pyarrow.int64(), nullable=False),
            pyarrow.field("postnummer", pyarrow.int64(), nullable=False),
            pyarrow.field("poststed", pyarrow.string(), nullable=False),
            pyarrow.field("kommunenummer", pyarrow.int64(), nullable=False),
        ]
    )

    gatenavn: str
    fra_husnummer: int
    til_husnummer: int
    postnummer: int
    poststed: str
    kommunenummer: int

    def __post_init__(self):
        if self.fra_husnummer > self.til_husnummer:
            self.fra_husnummer, self.til_husnummer = (
                self.til_husnummer,
                self.fra_husnummer,
            )

    def få_spørring(self, schema: Schema):
        gatetokens = pretokenize(self.gatenavn)
        gatenavnspørringer: list[tuple[Occur, Query]] = [
            (
                Occur.Should,
                Query.fuzzy_term_query(schema, "gatenavn", token, distance=2),
            )
            for token in gatetokens
        ]
        adressesprøringer: list[tuple[Occur, Query]] = [
            (Occur.Must, Query.boolean_query(gatenavnspørringer)),
            (
                Occur.Must,
                Query.range_query(
                    schema,
                    "husnummer",
                    tantivy.FieldType.Integer,
                    self.fra_husnummer,
                    self.til_husnummer,
                ),
            ),
            (Occur.Must, Query.term_query(schema, "postnummer", self.postnummer)),
        ]

        return Query.boolean_query(adressesprøringer)

    def to_pyarrow_scalar(self):
        return pyarrow.scalar(
            {
                "gatenavn": self.gatenavn,
                "fra_husnummer": self.fra_husnummer,
                "til_husnummer": self.til_husnummer,
                "postnummer": self.postnummer,
                "poststed": self.poststed,
                "kommunenummer": self.kommunenummer,
            },
            type=self.ARROW_TYPE
        )


def forretningadresse_fra_situtakk(situtakk: pd.DataFrame):
    adresselinje_felt = ["f_adr1", "f_adr2", "f_adr3"]
    situtakk = situtakk.set_index("orgnrbed")

    adresselinjer = situtakk[adresselinje_felt].stack().astype(pd.StringDtype())

    # Noen ganger skrives det flere adresselinjer på samme linje, avskilt med komma.
    # f.eks Skoleveien 8, leilighet H 0108
    # Antagelig fordi det kun er lov med 3 adresselinjer i enhetsregisteret
    # adresselinjer = adresselinjer.str.split(",|,", expand=True).stack()

    # Noen adresselinjer innholde «html unicode escape»-sekvenser. Vi tolker disse.
    mask = adresselinjer.str.contains(unicode_html_escape)
    adresselinjer.loc[mask] = adresselinjer.loc[mask].map(unescape)

    # Fjerne postbokser og nummer
    linjer_renset = adresselinjer.str.replace(postboksmønster, "", regex=True)

    treff = linjer_renset.str.extractall(adressemønster)

    enkle_adresser = (
        treff.dropna(how="all")
        .join(situtakk[["f_postnr", "f_postst", "fkommune"]], on="orgnrbed")
        .astype(
            {
                "husnummer": pd.Int32Dtype(),
                "f_postnr": pd.Int32Dtype(),
                "fkommune": pd.Int32Dtype(),
            }
        )
        .apply(lambda r: GateAdresse(*r), axis=1, result_type="reduce")
    )

    treff = linjer_renset.str.extractall(adressespennmønster)

    spenn_adresser = (
        treff.dropna(how="all")
        .join(situtakk[["f_postnr", "f_postst", "fkommune"]], on="orgnrbed")
        .astype(
            {
                "fra_husnummer": pd.Int32Dtype(),
                "til_husnummer": pd.Int32Dtype(),
                "f_postnr": pd.Int32Dtype(),
                "fkommune": pd.Int32Dtype(),
            }
        )
        .apply(lambda r: GateAdresseSpenn(*r), axis=1, result_type="reduce")
    )

    return pd.concat((enkle_adresser, spenn_adresser), axis=0).sort_index()


def _sorter_adresser(adresser: list[GateAdresse]):
    """Sorter adresser vi har størst tro på at er ekte, først"""
    if len(adresser) == 1:
        return adresser

    lite_troverdige_adresser = []
    troverdige_adresser = []
    for gateadresse in reversed(adresser):
        if motager.match(gateadresse.gatenavn) or aksjeselskap.match(
            gateadresse.gatenavn
        ):
            lite_troverdige_adresser.append(gateadresse)
        else:
            troverdige_adresser.append(gateadresse)

    return chain(troverdige_adresser, lite_troverdige_adresser)


def _søk_gateaddresse(adresser: list[GateAdresse], skjema: Schema, søker: Searcher):

    for gateadresse in _sorter_adresser(adresser):
        spørring = gateadresse.få_spørring(skjema)
        resultat = søker.search(spørring)

        if resultat.hits:
            score, plassering = resultat.hits[0]
            best_doc: Document = søker.doc(plassering)
            return score, best_doc.get_first("adresseid")

    return None, None


def søk_adresser(søke_indeks: Index, adresser: pd.Series):
    søker = søke_indeks.searcher()
    skjema = søke_indeks.schema

    adresser_gruppert = adresser.groupby(level="orgnrbed").aggregate(list)
    result = (
        adresser_gruppert.to_frame()
        .apply(
            partial(_søk_gateaddresse, søker=søker, skjema=skjema),
            axis=1,
            result_type="expand",
        )
        .rename(columns={0: "score", 1: "adresse_id"})
    )
    return result
