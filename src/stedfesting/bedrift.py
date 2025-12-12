from dataclasses import dataclass
from tantivy import Document, Occur, Query, Index, Schema, Searcher


@dataclass
class Bedrift:
    def få_spørring(self, schema: Schema):
        spørringer: list[Query] = [
            Query.term_query(schema, "navn", self.navn)
        ]
        Query.disjunction_max_query(
            spørringer
        )