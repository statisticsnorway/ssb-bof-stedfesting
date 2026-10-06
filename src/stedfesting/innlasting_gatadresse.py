from collections.abc import Iterable, Iterator, Generator
import itertools
from pathlib import Path

from pyarrow import parquet
import pyarrow
import tantivy

from stedfesting.analyzere import bygg_raw_analyser, enkel_analyser
from config.config import settings

mappe = settings.gcs.mapper
periode = settings.periode


def bygg_skjema():
    # Bruker altid "signed integer" (i64), istedenfor "unsigned integer" (u64), p.g.a feil i tantivy bindingene.
    # Kan byttes ut når ny versjon av tantivy-py er publisert.
    # https://github.com/quickwit-oss/tantivy-py/pull/642
    return (
        tantivy.SchemaBuilder()
        .add_text_field("gatenavn", stored=True, fast=True, tokenizer_name="gatenavn")
        .add_integer_field("husnummer", stored=True, indexed=True, fast=True)
        .add_text_field(
            "husbokstav",
            stored=True,
            fast=True,
            tokenizer_name="små",
            index_option="basic",
        )
        .add_integer_field("postnummer", stored=True, indexed=True, fast=True)
        .add_text_field(
            "poststed",
            stored=True,
            tokenizer_name="små",
            index_option="basic",
        )
        .add_integer_field("kommunenummer", stored=True, indexed=True, fast=True)
        .add_integer_field("adresseid", indexed=True, fast=True)
        .build()
    )


def bygg_indeks(path=Path("~/work/tantivy-index/gateadresse")):
    path = path.expanduser()
    path.mkdir(parents=True, exist_ok=True)
    index = tantivy.Index(bygg_skjema(), str(path), reuse=False)

    små_bokstaver_analyser = bygg_raw_analyser()
    index.register_tokenizer("gatenavn", enkel_analyser)
    index.register_tokenizer("små", små_bokstaver_analyser)
    index.register_fast_field_tokenizer("gatenavn", små_bokstaver_analyser)
    index.register_fast_field_tokenizer("små", små_bokstaver_analyser)

    return index


gatenavnendelser_stem = set(settings.gatenavnendelser)
forkortelser = settings.forkortelser


def token_forkortelser(token) -> Generator[str, None, None]:
    """Finner forkortelser i ordlista, og legger til potensielle betydninger.

    Eksempelvis blir tokenet "v" om til tokenene "v", "veg", "vei", "vest" og "vestre"
    Å gjøre om ett token til flere kalles multiplexing. https://www.elastic.co/docs/reference/text-analysis/analysis-multiplexer-tokenfilter.
    """
    yield token

    if token in forkortelser:
        yield from forkortelser[token]


def token_suffix_spliter(token) -> Generator[str, None, None]:
    """Splitter token med endelser funnet i ordlista i to.

    Eksempelvis blir tokenet "akersgata" om til "akers" og "gata".
    Dette øker treffprosenten, slik at akersveien kan gi treff på akersgata.
    """
    for endelse in gatenavnendelser_stem:
        if token.endswith(endelse) and (token != endelse):
            yield token.removesuffix(endelse)
            yield endelse
            break

    else:
        yield token


def pretokenize(gatenavn) -> Iterator[str]:
    """
    Disse oprasjonene bør gjøres ved å lage egnende token filter for Tantivy i Rust.
    Men på grunn av manglende ferdigheter i nevnte programeringsspråk, og fordi Tantinys Python bindinger ikke har noen måte å registere utvidelser på
    (Man må lage sin egen distribusjon av Tantinypy for å inkludere de, se https://github.com/quickwit-oss/tantivy-py/issues/25)
    så gjøres tokenisering to ganger, først i Python og så i Rust.
    """
    gatenavntokens = enkel_analyser.analyze(text=gatenavn)
    return itertools.chain.from_iterable(
        (
            token_suffix_spliter(token)
            for token in (
                itertools.chain.from_iterable(
                    token_forkortelser(token) for token in gatenavntokens
                )
            )
        )
    )


def itertuples_pyarrow(record_batches: Iterable[pyarrow.RecordBatch]):
    """Solution from https://github.com/apache/arrow/issues/28689"""
    yield from itertools.chain.from_iterable(
        zip(*map(lambda col: col.to_pylist(), batch.columns))
        for batch in record_batches
    )


def last_adresser():
    "Henter adresser, og bygger søkeindeksen vår"

    index = bygg_indeks()

    filsti = mappe.inndata / "adresser" / f"adresser_intern_p{periode:%Y}_v1.parquet"

    with index.writer() as writer, parquet.ParquetFile(filsti.as_uri()) as adressefil:
        batches = adressefil.iter_batches(
            columns=[
                "adressenavn",
                "nummer",
                "bokstav",
                "postnummer",
                "poststed",
                "kommunenummer",
                "adresseId",
            ]
        )
        for adresse in itertuples_pyarrow(batches):
            doc = tantivy.Document()
            (
                gatenavn,
                husnummer,
                husbokstav,
                postnummer,
                poststed,
                kommunenummer,
                adresseid,
            ) = adresse
            # Preprossesering - vi deler opp særskrevne gatenavn
            # Skulle gjerne ungått at de blir tokenizert igjen
            gatenavn = " ".join(pretokenize(gatenavn))
            doc.add_text("gatenavn", gatenavn)
            doc.add_integer("husnummer", husnummer)
            if husbokstav:
                doc.add_text("husbokstav", husbokstav)
            doc.add_integer("postnummer", int(postnummer))
            doc.add_text("poststed", poststed)
            doc.add_integer("kommunenummer", int(kommunenummer))
            doc.add_integer("adresseid", adresseid)
            writer.add_document(doc)

    index.reload()

    return index
