# %%
from pathlib import Path
import pandas as pd
import pyarrow.compute as pc
from itables.widget import ITable
import pyogrio
import tantivy
from stedfesting.adresse import forretningadresse_fra_situtakk, søk_adresser
from stedfesting.bedrift import bedrift_fra_situtakk, søk_bedrifter
from stedfesting.innlasting_gatadresse import last_adresser
from stedfesting.innlasting_bedrifter import bygg_skjema, last_osm

# %%
situtakk = pd.read_parquet(
    "/buckets/shared/vof/situttak/vof-situasjonsuttak_data/klargjorte-data/parquet/vof-situasjonsuttak_p2026-01_v1.parquet",
    dtype_backend="pyarrow",
    columns=[
        "orgnrbed",
        "navn",
        "karakt",
        "f_adr1",
        "f_adr2",
        "f_adr3",
        "f_postnr",
        "f_postst",
        "p_postnr",
        "fkommune",
        "pkommune",
        "telefon",
        "org_form",
        "forg_for",
        "sn2025_1",
    ],
    filters=(pc.field("status") == "B")
    & (pc.field("org_form") == "BEDR")
    & pc.field("fkommune").is_valid()
    & ~pc.field("fkommune").isin(["2311", "2321"]),
)

# %%
veiadresser = pyogrio.read_dataframe(
    "https://nedlasting.geonorge.no/geonorge/Basisdata/MatrikkelenAdresse/GML/Basisdata_0000_Norge_25833_MatrikkelenAdresse_GML.zip",
    layer="Vegadresse",
    columns=["adresseId", "adressenavn", "nummer", "bokstav"],
    read_geometry=False,
).set_index("adresseId")

# %%
# situtakk = situtakk.sample(60_000)
enkle_adresser = forretningadresse_fra_situtakk(situtakk)

# %%
søkeindeks_osm = last_adresser()

# %%
søkeindeks_osm = tantivy.Index(
    bygg_skjema(),
    Path("~/work/tantivy-index/bedrift").expanduser().__fspath__(),
    reuse=True,
)
søkeindeks_osm.searcher().num_docs

# %%
resultat, score = søk_adresser(søkeindeks, enkle_adresser)

# %%
vellyket = (
    situtakk.set_index("orgnrbed")
    .join([resultat, score], how="inner")
    .dropna(subset=["adresse_id", "score"], axis="index")
    .join(veiadresser, on="adresse_id")
)

# %%
vellyket.to_parquet("/buckets/produkt/temp/vellyket_stedfesting_p2026.parquet")

# %%
søkeindeks_osm = last_osm()

# %%
søkeindeks_osm = tantivy.Index(
    bygg_skjema(),
    Path("~/work/tantivy-index/bedrift").expanduser().__fspath__(),
    reuse=True,
)
søkeindeks_osm.searcher().num_docs

# %%
bedrifter = bedrift_fra_situtakk(situtakk)

# %%
resultat, score = søk_bedrifter(søkeindeks_osm, bedrifter)

# %%
vellyket_osm = (
    situtakk.set_index("orgnrbed")
    .join([resultat, score], how="inner")
    .dropna(subset=["adresse_id", "score"], axis="index")
    .join(veiadresser, on="adresse_id")
)


# %%
vellyket_osm.to_parquet(
    "/buckets/produkt/temp/vellyket_stedfesting_openstreetmap_p2026.parquet"
)

# %%
ITable(
    vellyket_osm[
        [
            "navn",
            "karakt",
            "f_adr1",
            "f_adr2",
            "f_adr3",
            "score",
            "adressenavn",
            "nummer",
            "bokstav",
        ]
    ]
)

# %%
ITable(
    vellyket_osm.loc[
        vellyket_osm["navn"].str.contains("VINMONOPOLET"),
        [
            "navn",
            "karakt",
            "f_adr1",
            "f_adr2",
            "f_adr3",
            "score",
            "adressenavn",
            "bokstav",
            "nummer",
        ],
    ]
)
# %%
