# %%
from typing import cast

import pandas as pd
from pyarrow import compute as pc
import datetime
from pathlib import Path
import pandas as pd
import pyarrow.compute as pc
from itables.widget import ITable
import tantivy
from stedfesting.adresse import forretningadresse_fra_situtakk, søk_adresser
from stedfesting.bedrift import bedrift_fra_situtakk, søk_bedrifter
from stedfesting.innlasting_gatadresse import (
    last_adresser,
    bygg_skjema as bygg_adresse_skjema,
)
from stedfesting.innlasting_bedrifter import (
    last_osm,
    bygg_skjema as bygg_bedrift_skjema,
)
from config.config import settings

# %%
mappe = settings.gcs.mapper
periode = settings.periode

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
filsti = (
    mappe.inndata / "adresser" / f"adresser_intern_p{periode:%Y}_v1.parquet"
)
veiadresser = pd.read_parquet(
    filsti.as_uri(),
    columns=[
        "adresseId",
        "adressenavn",
        "nummer",
        "bokstav",
        "kommunenummer",
        "adressekode",
    ],
).set_index("adresseId")


# %% [markdown]
# Tar nå kun 30 sekunder🙂

# %%
søkeindeks_adresse = last_adresser()

# %%
søkeindeks_adresse = tantivy.Index(
    bygg_adresse_skjema(),
    Path("~/work/tantivy-index/gateadresse").expanduser().__fspath__(),
    reuse=True,
)
søkeindeks_adresse.searcher().num_docs

# %%
# situtakk = situtakk.sample(60_000)
enkle_adresser = forretningadresse_fra_situtakk(situtakk)

# %% [markdown]
# Tar 45 minutter.
# TODO lage batch API for tantivy for å få opp farta.

# %%
resultat, score = søk_adresser(søkeindeks_adresse, enkle_adresser)

# %%
vellyket = (
    situtakk.set_index("orgnrbed")
    .join([resultat, score], how="inner")
    .dropna(subset=["adresse_id", "score"], axis="index")
    .join(
        veiadresser[[
            "adressenavn",
            "nummer",
            "bokstav",
        ]],
        on="adresse_id",
    )
)

# %%
vellyket.to_parquet("/buckets/produkt/temp/vellyket_stedfesting_p2026_v4.parquet")

# %%
def forklar(adresse_id, orgnummer: str, adresser: pd.Series):
    matcher = adresser.loc[orgnummer]
    forklaring = []
    søker = søkeindeks_adresse.searcher()
    skjema = søkeindeks_adresse.schema
    for a in matcher:
        spørring = cast(tantivy.Query, a.få_spørring(skjema))
        eksakt_spørring = tantivy.Query.term_query(skjema, "adresseid", adresse_id)
        _, docadress = søker.search(eksakt_spørring).hits[0]
        
        try:
            forklaring.append(spørring.explain(søker, docadress))
        except ValueError:
            continue

    return forklaring

f = forklar(133197088, "921617992", enkle_adresser)[0]

# %%
oppdateringsdato_osm = datetime.date(2026, 4, 19)
søkeindeks_osm = last_osm(oppdateringsdato_osm)

# %%
søkeindeks_osm = tantivy.Index(
    bygg_bedrift_skjema(),
    Path("~/work/tantivy-index/bedrift").expanduser().__fspath__(),
    reuse=True,
)
søkeindeks_osm.searcher().num_docs

# %%
count = søkeindeks_osm.searcher().aggregate(
    tantivy.Query.all_query(),
    {"antall": {"value_count": {"field": "orgnummer"}}},
)
count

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
