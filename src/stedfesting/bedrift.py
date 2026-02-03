from dataclasses import dataclass
from tantivy import Document, Occur, Query, Index, Schema, Searcher
import tantivy

from stedfesting.analyzere import enkel_analyser


@dataclass
class Bedrift:
    navn: str
    avdeling: str
    nace1_sn07: str
    telefonnummer: int


    def få_spørring(self, schema: Schema):
        tokens = enkel_analyser.analyze(self.navn)

        spørringer: list[Query] = []
        spørringer.extend(
            Query.term_query(schema, "navn", token) for token in tokens
        )
        spørringer.extend(
            Query.term_query(schema, "navn", token) for token in tokens
        )

        Query.disjunction_max_query(
            spørringer
        )