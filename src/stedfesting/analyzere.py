from tantivy import Filter, TextAnalyzerBuilder, TextAnalyzer, Tokenizer

ORG_FORMER = [
    "aafy",
    "ados",
    "anna",
    "ans",
    "as",
    "asa",
    "ba",
    "bbl",
    "bedr",
    "bo",
    "brl",
    "da",
    "enk",
    "eofg",
    "esek",
    "fkf",
    "fli",
    "fylk",
    "gfs",
    "ikjp",
    "iks",
    "kbo",
    "kf",
    "kirk",
    "komm",
    "ks",
    "ktrf",
    "nuf",
    "opmv",
    "orgl",
    "pers",
    "pk",
    "pre",
    "sa",
    "sam",
    "se",
    "sf",
    "spa",
    "stat",
    "sti",
    "sær",
    "tvam",
    "utla",
    "vpfo",
]

STOP_ORD = ["og", "asavd", "avd", "avdeling", "filial", "no", *ORG_FORMER]


def bygg_enkel_analyser():
    return TextAnalyzerBuilder(Tokenizer.simple()).filter(Filter.lowercase()).build()


def bygg_firmanavn_analyser():
    return (
        TextAnalyzerBuilder(Tokenizer.simple())
        .filter(
            Filter.custom_stopword(
                STOP_ORD
            )
        )
        .filter(Filter.lowercase())
        .build()
    )


def bygg_raw_analyser():
    return TextAnalyzerBuilder(Tokenizer.raw()).filter(Filter.lowercase()).build()


enkel_analyser: TextAnalyzer = bygg_enkel_analyser()
firmanavn_analyser: TextAnalyzer = bygg_firmanavn_analyser()
