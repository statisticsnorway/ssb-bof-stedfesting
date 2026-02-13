# %%
import pandas as pd
import pyarrow.compute as pc
from itables.widget import ITable
import pyogrio
from stedfesting.adresse import forretningadresse_fra_situtakk, søk_adresser
from stedfesting.bedrift import bedrift_fra_situtakk, søk_bedrifter
from stedfesting.innlasting_gatadresse import last_adresser
from stedfesting.innlasting_bedrifter import last_osm

# %%
situtakk = pd.read_parquet(
    "/buckets/shared/vof/situttak/vof-situasjonsuttak_data/klargjorte-data/parquet/vof-situasjonsuttak_p2025-01_v1.parquet",
    dtype_backend="pyarrow",
    columns=[
        "orgnrbed",
        "navn",
        "karakt",
        "f_adr1",
        "f_adr2",
        "f_adr3",
        "f_postnr",
        "p_postnr",
        "f_postst",
        "fkommune",
        "pkommune",
        "telefon",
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
resultat, score = søk_adresser(søkeindeks, enkle_adresser)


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
vellyket = pd.concat([vellyket, score], axis="columns", join="inner").join(veiadresser, on="adresse_id", how="left")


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
søkeindeks_sted = last_osm()

# %%
bedrifter = bedrift_fra_situtakk(situtakk)

# %%
resultat, score = søk_bedrifter(søkeindeks, bedrifter)