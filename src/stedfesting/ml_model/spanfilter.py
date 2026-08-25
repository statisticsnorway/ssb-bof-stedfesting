from numpy.strings import isdigit
from spacy.tokens.span import Span


from itertools import pairwise
from typing import Any, NamedTuple, cast
from spacy.tokens.doc import Doc

from spacy.language import Language
from spacy.tokens import Doc, Span, SpanGroup
from string import ascii_letters

class IntervalTree:
    def __init__():
        pass

class Interval(NamedTuple):
    start: int
    end: int


def find_spanlabels_for_tokens(spangroup: SpanGroup, doc: Doc):
    labels = [set() for _ in range(len(doc))]

    for span in spangroup:
        for i in range(span.start, span.end):
            labels[i].add(span.label_)

    return labels


def find_uncovered_gaps(spangroup: SpanGroup, doc: Doc) -> list[Span]:
    if len(doc) == 0:
        return []

    if len(spangroup) == 0:
        return [doc[0 : len(doc)]]

    sorted_spans = sorted(spangroup, key=lambda x: x.start)

    merged_intervals: list[Interval | Span] = []
    for span in sorted_spans:
        if not merged_intervals or merged_intervals[-1].end < span.start:
            merged_intervals.append(span)
        else:
            merged_intervals[-1] = Interval(
                merged_intervals[-1].start, max(merged_intervals[-1].end, span.end)
            )

    gaps: list[Span] = []
    if 0 < merged_intervals[0].start:
        span = doc[0 : merged_intervals[0].start]
        gaps.append(span)

    for i, j in pairwise(merged_intervals):
        start = i.end
        end = j.start
        if start < end:
            span = doc[start:end]
            gaps.append(span)

    if merged_intervals[-1].end < len(doc):
        span = doc[merged_intervals[-1].end : len(doc)]
        gaps.append(span)

    return gaps


@Language.component(name="fjern_tomme")
def fjern_tomme(doc: Doc) -> Doc:
    """
    Regelbasert komponent.
    """
    new_spans = []
    scores_for_spans = []

    spangroup = cast(SpanGroup, doc.spans["sc"])

    # iterate through the spans and scores
    for span, span_score in zip(spangroup, spangroup.attrs["scores"]):
        if span.text == "":
            continue

        new_spans.append(span)
        scores_for_spans.append(span_score)

    # write spans and scores
    doc.spans["sc"] = new_spans
    doc.spans["sc"].attrs["scores"] = scores_for_spans
    return doc


@Language.component("fyll_manglende")
def fyll_manglende(doc: Doc) -> Doc:
    """
    Regelbasert komponent.
    """
    gyldige_husnummer = set(ascii_letters + "æøåÆØÅ")
    uncovered_gaps = find_uncovered_gaps(doc.spans["sc"], doc)

    if not uncovered_gaps:
        return doc

    new_spans: list[Span] = list(doc.spans["sc"])
    scores_for_spans: list[float] = list(doc.spans["sc"].attrs["scores"])
    spanlabels: list[set[str]] = find_spanlabels_for_tokens(doc.spans["sc"], doc)

    for gap in uncovered_gaps:
        labels_next_token = spanlabels[gap.end] if len(doc) > gap.end else set()
        labels_previous_token = spanlabels[gap.start - 1] if 1 < gap.start else set()

        if gap.text in gyldige_husnummer and labels_previous_token == "husnummer":
            extra_span = Span(doc, gap.start, gap.end, label="husbokstav")
            new_spans.append(extra_span)
            scores_for_spans.append(1.0)

        elif gap.text.isdigit() and (
            "gatenavn" in labels_previous_token or "husbokstav" in labels_next_token
        ):
            extra_span = Span(doc, gap.start, gap.end, label="husnummer")
            new_spans.append(extra_span)
            scores_for_spans.append(1.0)

        elif "husnummer" in labels_next_token and "husnummer" not in labels_previous_token:
            extra_span = Span(doc, gap.start, gap.end, label="gatenavn")
            new_spans.append(extra_span)
            scores_for_spans.append(1.0)

    # write spans and scores
    doc.spans["sc"] = new_spans
    doc.spans["sc"].attrs["scores"] = scores_for_spans
    return doc
