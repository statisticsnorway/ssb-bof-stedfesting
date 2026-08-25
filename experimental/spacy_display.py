# %%
import spacy
import pandas as pd
import pyarrow.compute as pc
from spacy import displacy
import stedfesting.ml_model as _

NLP = spacy.load("/buckets/produkt/ml_model/checkpoints/20260727134011/model-best")
com = NLP.add_pipe("fyll_manglende")
#NLP.initialize()

# %%
colours = {
    "gatenavn": "linear-gradient(90deg, #CF7895, #d53369)",
    "husnummer": "linear-gradient(90deg, #9ACF7E, #53d30d)",
    "husbokstav": "linear-gradient(90deg, #E2EBA7, #ffe66b)",
    "postboks": "#00ad90",
    "bruksenhet": "#0d17a0",
    "adressat person": "#e15ff2",
    "adressat bedrift": "#a00d39",
    "bygning": "#0d17a0",
    "sted": "#5CDBD3",
}

# %%
df = pd.read_parquet(
    "gs:///ssb-vof-data-delt-situttak-prod/vof-situasjonsuttak_data/klargjorte-data/parquet/vof-situasjonsuttak_p2026-01_v1.parquet",
    columns=["navn", "karakt", "orgnrbed", "f_adr1", "f_adr2", "f_adr3"],
    dtype_backend="pyarrow",
    filters=(pc.field("status") == "B")
    & (pc.field("org_form") == "BEDR")
    & pc.field("fkommune").is_valid()
    & ~pc.field("fkommune").isin(["2311", "2321"]),
)

# %%
navn = df["navn"].str.cat(df["karakt"], sep="\n", na_rep="", join="left").set_axis(df["orgnrbed"])

# %%
adressetekst = df["f_adr1"].str.cat(df[["f_adr2", "f_adr3"]], sep="\n", na_rep="", join="left").str.strip("\n").set_axis(df["orgnrbed"])
adressetekst = adressetekst.loc[adressetekst.notna() & ~adressetekst.str.fullmatch(r"[\n\w]+")]

# %%
orgnummer = "974714647"
doc, = NLP.pipe([adressetekst.loc[orgnummer]])
doc.set_ents(entities=spacy.util.filter_spans(doc.spans["sc"]))
doc.user_data["title"] = f"{navn.loc[orgnummer]} (orgnr: {orgnummer})"
displacy.render(docs=doc, style="ent", options={"colors": colours})

# %%
sample = adressetekst.sample(15)
documents = list(NLP.pipe(sample))

for doc, orgnummer in zip(documents, sample.index):
    doc.set_ents(entities=spacy.util.filter_spans(doc.spans["sc"]))
    doc.user_data["title"] = f"{navn.loc[orgnummer]} (orgnr: {orgnummer})"

displacy.render(docs=documents, style="ent", options={"colors": colours})

# %%
analysis = NLP.analyze_pipes(pretty=True)

# %%
