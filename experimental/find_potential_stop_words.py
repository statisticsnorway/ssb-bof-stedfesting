# %%
from collections import Counter
import re
from IPython.display import display
import pandas as pd
import pyarrow.compute as pc
from config.config import settings
from stedfesting.analyzere import bygg_enkel_analyser, bygg_firmanavn_analyser

# %%
path = (
    settings.gcs.bøtter.situttak
    / "vof-situasjonsuttak_data/klargjorte-data/parquet"
    / f"vof-situasjonsuttak_p{settings.periode:%Y-%m}_v1.parquet"
)
df = pd.read_parquet(
    path.as_uri(),
    columns=["navn", "karakt"],
    dtype_backend="pyarrow",
    filters=(pc.field("status") == "B")
    & (pc.field("org_form") == "BEDR")
    & pc.field("fkommune").is_valid()
    & ~pc.field("fkommune").isin(["2311", "2321"]),
)

fult_navn_serie = df["navn"].str.cat(df["karakt"], sep=" ", na_rep="")
analyzer = bygg_firmanavn_analyser()
conter = Counter()
for fult_navn in fult_navn_serie:
    if pd.isna(fult_navn):
        continue
    conter.update(analyzer.analyze(fult_navn))

display(conter)

# %%
df = pd.read_parquet(
    path.as_uri(),
    columns=["f_adr1", "f_adr2", "f_adr3"],
    dtype_backend="pyarrow",
    filters=(pc.field("status") == "B")
    & (pc.field("org_form") == "BEDR")
    & pc.field("fkommune").is_valid()
    & ~pc.field("fkommune").isin(["2311", "2321"]),
)

adresse_serie = df["f_adr1"].str.cat(df[["f_adr2", "f_adr3"]], sep=" ", na_rep="", join="outer")
analyzer = bygg_enkel_analyser()
conter = Counter()
husnummer_mønster = re.compile(r"\d+|\d*[a-zæøå]")
for adresse in adresse_serie:
    if pd.isna(adresse):
        continue
    tokens = analyzer.analyze(adresse)
    tokens = filter(lambda t: not husnummer_mønster.fullmatch(t), tokens)
    conter.update(tokens)

display(conter)

# %%
mønster = re.compile("hage$")
{k:v for k, v in conter.items() if mønster.search(k)}
# %%
