#%%
import pandas as pd
import pyarrow.compute as pc
from stedfesting.ml_model.npl import prosseser


situtakk = pd.read_parquet(
    "gs://ssb-vof-data-delt-situttak-prod/vof-situasjonsuttak_data/klargjorte-data/parquet/vof-situasjonsuttak_p2026-01_v1.parquet",
    dtype_backend="pyarrow",
    columns=[
        "orgnrbed",
        "f_adr1",
        "f_adr2",
        "f_adr3",
        "f_postnr",
        "f_postst",
        "fkommune",
    ],
    filters=(pc.field("status") == "B")
    & (pc.field("org_form") == "BEDR")
    & pc.field("fkommune").is_valid()
    & ~pc.field("fkommune").isin(["2311", "2321"]),
)

fritekstadresse = (
    situtakk["f_adr1"]
    .str.cat(situtakk[["f_adr2", "f_adr3"]], sep="\n", na_rep="", join="left")
    .str.strip("\n")
)

fritekstadresse = fritekstadresse[
    fritekstadresse.notna() & (fritekstadresse != "")
]

funnet_adresser = prosseser(fritekstadresse)

antall_funnet = funnet_adresser.dropna().size

print(f"Number of successfully found/parsed addresses: {antall_funnet}")
