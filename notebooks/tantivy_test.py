# %%
import pandas as pd
import pyarrow.compute as pc
from itables.widget import ITable
from stedfesting.adresse import forretningadresse_fra_situtakk, søk_adresser
from stedfesting.innlasting_gatadresse import last_adresser
import pyogrio

situtakk = pd.read_parquet(
    "/buckets/shared/vof/situttak/vof-situasjonsuttak_data/klargjorte-data/parquet/vof-situasjonsuttak_p2025-01_v1.parquet",
    dtype_backend="pyarrow",
    columns=[
        "orgnrbed",
        "navn",
        "off_nav1",
        "off_nav2",
        "off_nav3",
        "off_nav4",
        "off_nav5",
        "f_adr1",
        "f_adr2",
        "f_adr3",
        "f_postnr",
        "f_postst",
        "fkommune",
        "org_form",
        "forg_for",
        "nace1_sn07",
    ],
    filters=(pc.field("status") == "B")
    & (pc.field("org_form") == "BEDR")
    & pc.field("fkommune").is_valid()
    & ~pc.field("fkommune").isin(["2311", "2321"]),
)

# %%
# situtakk = situtakk.sample(60_000)
enkle_adresser = forretningadresse_fra_situtakk(situtakk)

# %%
søkeindeks = last_adresser()

# %%
resultat = søk_adresser(søkeindeks, enkle_adresser).rename("adresse_id")


# %%
veiadresser = pyogrio.read_dataframe(
    "https://nedlasting.geonorge.no/geonorge/Basisdata/MatrikkelenAdresse/GML/Basisdata_0000_Norge_25833_MatrikkelenAdresse_GML.zip",
    layer="Vegadresse",
    columns=["adresseId", "adressenavn", "nummer", "bokstav"],
    read_geometry=False,
).set_index("adresseId")

# %%
vellyket = resultat[resultat.notna()]
feilet = resultat[resultat.isna()]

# %%
vellyket = vellyket.to_frame().join(veiadresser, on="adresse_id", how="left")


# %%
(situtakk
    .join(vellyket.rename(columns="tantivy_{}".format), how="inner", on="orgnrbed")
    .to_parquet("/buckets/produkt/temp/velyket_stedfesting_p2025_v2.parquet")
)
(situtakk
    .loc[situtakk["orgnrbed"].isin(feilet.index)]
    .to_parquet("/buckets/produkt/temp/feilet_stedfesting_p2025_v2.parquet")
)

# %%
feilet_uttak = pd.read_parquet("/buckets/produkt/temp/feilet_stedfesting_p2025_v2.parquet")
ITable(feilet_uttak)

# %%
