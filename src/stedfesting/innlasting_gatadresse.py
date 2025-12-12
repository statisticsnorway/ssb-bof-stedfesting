from collections.abc import Iterator, Generator
import itertools


from tantivy.tantivy import TextAnalyzer
import tantivy
from tantivy import Filter
import fiona
from importlib_resources import files


def bygg_gate_analyser():
    return (
        tantivy.TextAnalyzerBuilder(tantivy.Tokenizer.simple())
        .filter(Filter.lowercase())
        .build()
    )


gatenavn_analyser: TextAnalyzer = bygg_gate_analyser()


def bygg_små_bokstaver_analyser():
    return (
        tantivy.TextAnalyzerBuilder(tantivy.Tokenizer.raw())
        .filter(Filter.lowercase())
        .build()
    )


def bygg_skjema():
    return (
        tantivy.SchemaBuilder()
        .add_text_field("gatenavn", stored=True, tokenizer_name="gatenavn")
        .add_integer_field("husnummer", stored=True, indexed=True)
        .add_text_field("husbokstav", stored=True, tokenizer_name="små")
        .add_integer_field("postnummer", stored=True, indexed=True)
        .add_text_field("poststed", stored=True, tokenizer_name="små")
        .add_integer_field("kommunenummer", stored=True, indexed=True)
        .add_integer_field("adresseid", stored=True)
        .build()
    )


def bygg_indeks():
    index = tantivy.Index(bygg_skjema())

    små_bokstaver_analyser = bygg_små_bokstaver_analyser()
    index.register_tokenizer("gatenavn", gatenavn_analyser)
    index.register_tokenizer("små", små_bokstaver_analyser)

    return index


def last_endelser() -> set[str]:
    linjer = (files() / "gatenavnendelser.txt").read_text().splitlines()
    return set(linjer)


gatenavnendelser_stem = last_endelser()


def last_forkortelser() -> dict[str, list[str]]:
    linjer = (files() / "forkortelser.txt").read_text().splitlines()
    return {(col := linje.split(";"))[0]: col[1:] for linje in linjer}


forkortelser = last_forkortelser()


def token_forkortelser(token) -> Generator[str, None, None]:
    """Finner forkortelser i ordlista, og legger til potensielle betydninger.

    Eksempelvis blir tokenet "v" om til tokenene "v", "veg", "vei", "vest" og "vestre"
    Å gjøre om et token til flere kalles multiplexing. https://www.elastic.co/docs/reference/text-analysis/analysis-multiplexer-tokenfilter.
    """
    yield token

    if token in forkortelser:
        yield from forkortelser[token]


def token_suffix_spliter(token) -> Generator[str, None, None]:
    """Splitter token med endelser funnet i ordlista i to.

    Eksempelvis blir tokenet "akersgata" om til "stor" og "gata".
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
    gatenavntokens = gatenavn_analyser.analyze(text=gatenavn)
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


def last_adresser():
    "Henter gateadresser fra Geonorge, og bygger søkeindeksen vår"

    index = bygg_indeks()

    with (
        fiona.open(
            "zip+https://nedlasting.geonorge.no/geonorge/Basisdata/MatrikkelenAdresse/GML/Basisdata_0000_Norge_25833_MatrikkelenAdresse_GML.zip",
            layer="Vegadresse",
            driver="GML",
            # where="kommunenummer=301",
        ) as adressefil,
        index.writer() as writer,
    ):
        for adresse in adressefil:
            egenskaper = adresse.properties
            doc = tantivy.Document()
            gatenavn = egenskaper["adressenavn"]
            # Preprossesering - vi deler opp særskrevne gatenavn
            # Skulle gjerne ungått at de blir tokenizert igjen
            gatenavn = " ".join(pretokenize(gatenavn))
            doc.add_text("gatenavn", gatenavn)
            doc.add_integer("husnummer", egenskaper["nummer"])
            if egenskaper["bokstav"]:
                doc.add_text("husbokstav", egenskaper["bokstav"])
            doc.add_integer("postnummer", egenskaper["postnummer"])
            doc.add_text("poststed", egenskaper["poststed"])
            doc.add_integer("kommunenummer", egenskaper["kommunenummer"])
            doc.add_integer("adresseid", egenskaper["adresseId"])
            writer.add_document(doc)

    index.reload()

    return index
