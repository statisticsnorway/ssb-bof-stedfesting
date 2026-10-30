from collections.abc import Iterable, Iterator, Generator
import itertools
from pathlib import Path
from tantivy.tantivy import Token
from typing import cast

from collections import defaultdict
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
        .add_integer_field("adresseid", fast=True, indexed=True)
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


def _speil_forkortelser(forkortelser) -> dict[str, list[str]]:

    forkortelse_til_ord = cast(dict[str, list[str]], forkortelser)
    ord_til_forkortelse: defaultdict[str, list[str]] = defaultdict(list)
    for forkortelse, ordliste in forkortelse_til_ord.items():
        for ord in ordliste:
            ord_til_forkortelse[ord].append(forkortelse)
    return forkortelse_til_ord | ord_til_forkortelse


gatenavnendelser_stem = cast(list[str], settings.gatenavnendelser)
forkortelser = _speil_forkortelser(settings.forkortelser)


def token_forkortelser(token: tantivy.Token) -> Generator[tantivy.Token, None, None]:
    """Finner forkortelser i ordlista, og legger til potensielle betydninger.

    En forkortelse kan ha flere betydninger, og ett ord kan ha flere forkortelser.
    Eksempelvis blir tokenet "v" om til tokenene "v", "veg", "vei", "vest" og "vestre",
    mens gate blir til forkortelsen "gate", "gt" og "g".
    Å gjøre om ett token til flere kalles multiplexing. 
    https://www.elastic.co/docs/reference/text-analysis/analysis-multiplexer-tokenfilter.
    """
    yield token

    if token.text in forkortelser:
        yield from (
            tantivy.Token(
                forkortelse,
                position=token.position,
                char_offset_from=token.char_offset_from,
                char_offset_to=token.char_offset_to
            )
            for forkortelse in forkortelser[token.text]
        )


def token_suffix_spliter(token: tantivy.Token) -> Generator[tantivy.Token, None, None]:
    """Splitter token med endelser funnet i ordlista i to.

    Sammensatte ord er vanlig i norske gatenavn
    Eksempelvis blir tokenet "akersgata" om til "akers" og "gata".
    """
    for endelse in gatenavnendelser_stem:
        if token.text.endswith(endelse) and (len(token.text) != len(endelse)):
            yield tantivy.Token(
                token.text.removesuffix(endelse),
                position=token.position,
                char_offset_from=token.char_offset_from,
            )
            yield tantivy.Token(
                endelse,
                position=token.position,
                char_offset_from=token.char_offset_from,
                char_offset_to=token.char_offset_to
            )
            break

    else:
        yield token


def pre_tokenize(gatenavn) -> tantivy.PreTokenizedString:
    """
    Tokeniserer teksten og bruker token filters, før det skrives til index.

    Siden vi hverken får registert egene tokenizerere eller det Tantivy kaller "token filters",
    som justerer tokeniseringen etterpå, med Tantivys python bindinger,
    (Da måtte vi laget og vedlikeholdt vår en egen Tantivy-py distrubusjon, se https://github.com/quickwit-oss/tantivy-py/issues/25),
    implementerer vi "token filters" på Python siden.
    """
    tokenisert = enkel_analyser.pre_tokenize(text=gatenavn)
    token_filters = token_suffix_spliter, token_forkortelser
    tokens = tokenisert.tokens
    for token_filter in token_filters:
        tokens = list(itertools.chain.from_iterable(map(token_filter, tokens)))
    return tantivy.PreTokenizedString(tokenisert.text, tokens)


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
            gatenavn = pre_tokenize(gatenavn)
            doc.add_pre_tokenized_text("gatenavn", gatenavn)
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
