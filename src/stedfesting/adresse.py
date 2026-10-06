import pyarrow
import tantivy
from functools import partial
from itertools import chain
from typing import ClassVar, Self, cast
import pandas as pd
from pandas.api.typing import NAType
from dataclasses import dataclass
import re
from tantivy import Document, Occur, Query, Index, Schema, Searcher

from stedfesting.innlasting_gatadresse import pretokenize

# Slår ut på 'v ', kan stå for vestre, isedenfor ved v/skal være trygt
motager = re.compile(r"^(?:c[\/\\.]?o|℅|ved|att)\b|^v[\/\\.]", flags=re.IGNORECASE)

# \-‐-— tar med forskellige tegn for streker slik som kobinert-bindestrek og minustegn, uttvetydelig bindestrek, tankestrek med flere.
# (første streken er bokstavelig, det tredje brukes til å angi et spenn av karakterer)
adressemønster = re.compile(
    r"\b(?P<gatenavn>[\w\/\\\s.\-‐-—’'`´]+)\s+(?P<husnummer>\d+)(?:\s*(?P<husbokstav>[a-z]))?\b",
    flags=re.IGNORECASE,
)
adressespennmønster = re.compile(
    r"\b(?P<gatenavn>[\w\/\\\s.\-‐-—’'`´]+)\s+(?P<fra_husnummer>\d+)\s*[\/\\\-‐-—]\s*(?P<til_husnummer>\d+)\b",
    flags=re.IGNORECASE,
)
postboksmønster = re.compile(
    r"\b(postboks|boks|p[\/\\.]?b)\s*\d{1,4}\b", flags=re.IGNORECASE
)
aksjeselskap = re.compile(r"\ba[\/\\.]?s$", flags=re.IGNORECASE)
gård = re.compile(r"\bgård$", flags=re.IGNORECASE)


def bygg_gatenavnspørring(gatenavn, skjema) -> list[tuple[Occur, Query]]:
    gatetokens = pretokenize(gatenavn)
    return [
        (
            Occur.Must,
            (
                Query.fuzzy_term_query(skjema, "gatenavn", token, distance=2)
                # Bruker ikke fuzzy søk på nummere i gatenavn, slik at Gate 3 i Målselv ikke gir treff på Gate 1
                if not any(tegn.isdigit() for tegn in token)
                else Query.term_query(skjema, "gatenavn", token)
            ),
        )
        for token in gatetokens
    ]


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
        gatenavnspørringer = bygg_gatenavnspørring(self.gatenavn, schema)
        husnummer_spørring: Query = (
            Query.term_query(
                schema,
                "husbokstav",
                self.husbokstav.lower().strip(),
                index_option="basic",
            )
            if not pd.isna(self.husbokstav)
            else Query.boolean_query(
                [(Occur.MustNot, Query.exists_query("husbokstav"))]
            )
        )
        kommunenummer_spørring = (
            Query.term_query(schema, "kommunenummer", self.kommunenummer)
            # De regionale spesialkodene brukes ulikt i matrikkelen og bedrifts- og foretaksregisteret
            # F.eks brukes Spitsbergen 2111 i BOF (etter SSBs standard) og Svalbard 2100 i Matrikkelen (Etter Kartverkets standard)
            #
            # https://register.geonorge.no/sosi-kodelister/inndelinger/inndelingsbase/kommunenummer/2100
            if not (2100 <= self.kommunenummer < 3000)
            else Query.range_query(
                schema, "kommunenummer", tantivy.FieldType.Integer, 2100, 2999
            )
        )

        return Query.boolean_query(
            subqueries=[
                (Occur.Must, Query.boolean_query(gatenavnspørringer)),
                (Occur.Must, Query.term_query(schema, "husnummer", self.husnummer)),
                (Occur.Should, husnummer_spørring),
                (Occur.Must, Query.term_query(schema, "postnummer", self.postnummer)),
                (Occur.Must, kommunenummer_spørring),
            ]
        )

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
        return pyarrow.scalar(
            {
                "gatenavn": self.gatenavn,
                "husnummer": self.husnummer,
                "husbokstav": self.husbokstav if not pd.isna(self.husbokstav) else None,
                "postnummer": self.postnummer,
                "poststed": self.poststed,
                "kommunenummer": self.kommunenummer,
            },
            type=self.ARROW_TYPE,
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

    def __post_init__(self: Self):
        if self.fra_husnummer > self.til_husnummer:
            self.fra_husnummer, self.til_husnummer = (
                self.til_husnummer,
                self.fra_husnummer,
            )

    def få_spørring(self: Self, schema: Schema) -> Query:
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
            (Occur.Must, Query.term_query(schema, "kommunenummer", self.kommunenummer)),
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
            type=self.ARROW_TYPE,
        )


def forretningadresse_fra_situtakk(situtakk: pd.DataFrame):
    adresselinje_felt = ["f_adr1", "f_adr2", "f_adr3"]
    situtakk = situtakk.set_index("orgnrbed")

    adresselinjer = cast(
        pd.Series, situtakk[adresselinje_felt].stack().astype(pd.StringDtype())
    )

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
        .apply(lambda r: GateAdresse(*r), axis=1, result_type="reduce")  # type: ignore[reportCallIssue]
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
        .apply(
            lambda r: GateAdresseSpenn(*r), axis=1, result_type="reduce"
        )  #  type: ignore[reportCallIssue]
    )

    return enkle_adresser.combine(
        spenn_adresser, lambda a1, a2: a1 if pd.isna(a2) else a2
    )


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
        resultat = søker.search(spørring, count=False)

        if resultat.hits:
            return resultat.hits[0]

    return None, None


def søk_adresser(søke_indeks: Index, adresser: pd.Series):
    søker = søke_indeks.searcher()
    skjema = søke_indeks.schema

    adresser_gruppert = adresser.groupby(level="orgnrbed").aggregate(list)
    score, result = zip(
        *adresser_gruppert.map(
            partial(_søk_gateaddresse, søker=søker, skjema=skjema),
        )
    )
    dokument_id = pd.Series(result, index=adresser_gruppert.index)
    not_na = dokument_id[dokument_id.notna()]
    adresse_id = søker.fast_field_values("adresseid", not_na.values)
    adresse_id_serie = pd.Series(adresse_id, index=not_na.index, name="adresseid").reindex(
        dokument_id.index
    )

    score_serie = pd.Series(score, index=adresser_gruppert.index, name="score")

    return adresse_id_serie, score_serie
