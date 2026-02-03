from tantivy import Filter, TextAnalyzerBuilder, TextAnalyzer, Tokenizer

def bygg_enkel_analyser():
    return (
        TextAnalyzerBuilder(Tokenizer.simple())
        .filter(Filter.lowercase())
        .build()
    )


def bygg_raw_analyser():
    return (
        TextAnalyzerBuilder(Tokenizer.raw())
        .filter(Filter.lowercase())
        .build()
    )


enkel_analyser: TextAnalyzer = bygg_enkel_analyser()
