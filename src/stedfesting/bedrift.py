from dataclasses import dataclass
from typing import Self
from tantivy import Document, Occur, Query, Index, Schema, Searcher
import tantivy
import pandas as pd
from pandas.api.typing import NAType
from stedfesting.analyzere import enkel_analyser, firmanavn_analyser


@dataclass(slots=True)
class Bedrift:
    navn: str
    filial: str | None | NAType
    nace1_sn07: str | None | NAType
    telefonnummer: int | None | NAType
    sted: str | None | NAType
    kommunenummer: int
    postnummer: int

    def få_spørring(self: Self, schema: Schema):
        tokens_navn = firmanavn_analyser.analyze(self.navn)

        bedrift_spørringer: list[Query] = []
        bedrift_spørringer.extend(
            Query.fuzzy_term_query(schema, "navn", token) for token in tokens_navn
        )
        bedrift_spørringer.extend(
            Query.fuzzy_term_query(schema, "kjede", token) for token in tokens_navn
        )
        if not pd.isna(self.filial):
            tokens_filial = firmanavn_analyser.analyze(self.filial)
            bedrift_spørringer.extend(
                Query.fuzzy_term_query(schema, "filial", token)
                for token in tokens_filial
            )
        if not pd.isna(self.telefonnummer):
            bedrift_spørringer.append(
                Query.term_query(schema, "telefonnummer", self.telefonnummer)
            )

        bedrift_spørring = Query.boolean_query(
            [
                (
                    Occur.Must,
                    Query.boolean_query(
                        [(Occur.Should, q) for q in bedrift_spørringer]
                    ),
                ),
                (
                    Occur.Should,
                    (
                        Query.term_query(schema, "nace_code", self.nace1_sn07)
                        if not pd.isna(self.nace1_sn07)
                        else Query.empty_query()
                    ),
                ),
            ]
        )

        if not pd.isna(self.sted):
            tokens_sted = enkel_analyser.analyze(self.sted)
            sted_spørringer = [
                Query.fuzzy_term_query(schema, "navn", token) for token in tokens_sted
            ]
            sted_spørring = Query.boolean_query(
                [(Occur.Should, q) for q in sted_spørringer]
            )
        else:
            sted_spørring = Query.empty_query()

        return Query.boolean_query(
            [
                (
                    Occur.Must,
                    Query.disjunction_max_query([bedrift_spørring, sted_spørring]),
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
        if not pd.isna(self.nace1_sn07):
            doc.add_text("nace_code", self.nace1_sn07)
        if not pd.isna(self.telefonnummer):
            doc.add_unsigned("telefonnummer", self.telefonnummer)
        doc.add_unsigned("kommunenummer", self.kommunenummer)
        doc.add_unsigned("postnummer", self.kommunenummer)
        doc.add_unsigned("adresseid", adresseid)

        return doc
