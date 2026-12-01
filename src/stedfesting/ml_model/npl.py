from dataclasses import dataclass
from typing import ClassVar
import pyarrow as pa
import spacy
from spacy.tokens import Doc
import pandas as pd
from multidict import MultiDict

NLP = spacy.load("/buckets/produkt/ml_model/latest-model")
NLP.add_pipe("fyll_manglende")


@dataclass(slots=True)
class Adresse:
    ARROW_TYPE: ClassVar[pa.DataType] = pa.struct(
        [
            pa.field("gatenavn", pa.string(), nullable=False),
            pa.field("husnummer", pa.int64(), nullable=False),
            pa.field("husbokstav", pa.string(), nullable=True),
        ]
    )

    gatenavn: str
    husnummer: int
    husbokstav: str | None

    def to_pyarrow_scalar(self):
        return pa.scalar(
            {
                "gatenavn": self.gatenavn,
                "husnummer": self.husnummer,
                "husbokstav": self.husbokstav if not pd.isna(self.husbokstav) else None,
            },
            type=self.ARROW_TYPE,
        )


@dataclass(slots=True)
class AdresseSpenn:
    ARROW_TYPE: ClassVar[pa.DataType] = pa.struct(
        [
            pa.field("gatenavn", pa.string(), nullable=False),
            pa.field("fra_husnummer", pa.int64(), nullable=False),
            pa.field("til_husnummer", pa.int64(), nullable=False),
        ]
    )

    gatenavn: str
    fra_husnummer: int
    til_husnummer: int

    def to_pyarrow_scalar(self):
        return pa.scalar(
            {
                "gatenavn": self.gatenavn,
                "fra_husnummer": self.fra_husnummer,
                "til_husnummer": self.til_husnummer,
            },
            type=self.ARROW_TYPE,
        )


UNION_TYPE = pa.sparse_union(
    [
        pa.field("adresse", Adresse.ARROW_TYPE),
        pa.field("adressespenn", AdresseSpenn.ARROW_TYPE),
    ]
)


def doc_til_adresse(doc: Doc) -> Adresse | AdresseSpenn | None:
    span_map = MultiDict((span.label_, span.text) for span in doc.spans["sc"])
    try:
        gatenavn = span_map.getone("gatenavn")
    except KeyError:
        return None
    try:
        husnummere = span_map.getall("husnummer")
    except KeyError:
        return None
    try:
        husnummere = tuple(map(int, husnummere))
    except ValueError as e:
        print(f"Kunne ikke konvertere {e.args[0]}")
        return None
    if len(husnummere) == 1:
        husbokstav = span_map.getone("husbokstav", None)
        return Adresse(gatenavn, husnummere[0], husbokstav)
    else:
        fra_husnummer = max(husnummere)
        til_husnummer = min(husnummere)
        return AdresseSpenn(gatenavn, fra_husnummer, til_husnummer)


def prosseser(fritekstadresse: pd.Series):
    dokumenter = NLP.pipe(fritekstadresse)
    adresser = list(map(doc_til_adresse, dokumenter))
    return pd.Series(
        adresser,
        index=fritekstadresse.index,
    )
