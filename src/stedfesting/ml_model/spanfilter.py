from typing import cast
from spacy.tokens.doc import Doc

from spacy.language import Language
from spacy.tokens import Doc, Span, SpanGroup
from string import ascii_letters


@Language.component("overlapping_span_filter")
def overlapping_span_filter(doc: Doc) -> Doc:
    """
    Regelbasert komponent som fjerner overlappende spen med identiske merker.

    Basert på svar til https://support.prodi.gy/t/how-to-restrict-nested-spans-of-same-label-type-in-spancat/5323/5
    """
    filtred_spans = []
    scores_for_spans = []

    spangroup = cast(SpanGroup, doc.spans["sc"])

    # iterate through the spans and scores
    for span, span_score in zip(spangroup, spangroup.attrs["scores"]):
        # Identify any nested spans of same label type
        if any(
            (span.label_ == other.label_)
            and span != other
            and (span.start >= other.start)
            and (span.end <= other.end)
            for other in spangroup
        ):
            continue

        filtred_spans.append(span)
        scores_for_spans.append(span_score)

    doc.spans["sc"] = SpanGroup(
        doc, name="sc", spans=filtred_spans, attrs={"scores": scores_for_spans}
    )
    return doc


@Language.component("ta_med_husbokstav")
def ta_med_husbokstav(doc: Doc) -> Doc:
    """
    Regelbasert komponent.
    """
    gyldige_husnummer = set(ascii_letters + "æøåÆØÅ")

    new_spans = []
    scores_for_spans = []

    spangroup = cast(SpanGroup, doc.spans["sc"])
    husbokstav_span = [span for span in spangroup if span.label_ == "husbokstav"]

    # iterate through the spans and scores
    for span, span_score in zip(spangroup, spangroup.attrs["scores"]):
        new_spans.append(span)
        scores_for_spans.append(span_score)

        if span.label_ != "husnummer":
            continue

        next_token = doc[span.end] if len(doc) > span.end else None

        if next_token is None or next_token.text not in gyldige_husnummer:
            continue

        if any((other.start <= span.end < other.end) for other in husbokstav_span):
            continue

        extra_span = Span(doc, span.end, span.end + 1, label="husbokstav")
        new_spans.append(extra_span)
        scores_for_spans.append(1.0)

    # write spans and scores
    doc.spans["sc"] = new_spans
    doc.spans["sc"].attrs["scores"] = scores_for_spans
    return doc
