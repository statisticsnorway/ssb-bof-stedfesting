# %% [markdown]
# Sjekker for forsjeller mellom adresser fra Geonorge og adresser fra Nordconsult
# – fordi det er problemer med dataene fra Nordconsult, bruker vi adresser fra Geonorge.

# %%
from IPython.display import display
from config.config import settings
from pyarrow import compute as pc
import pandas as pd

# %%
mappe = settings.gcs.mapper
periode = settings.periode


filsti = mappe.inndata / "adresser" / f"adresser_geonorge_p{periode:%Y}_v1.parquet"
veiadresser_geonorge = pd.read_parquet(
    filsti.as_uri(),
    columns=[
        "adressenavn",
        "adressekode",
        "kommunenummer",
    ],
).astype({"adressekode": pd.UInt64Dtype(), "kommunenummer": pd.UInt64Dtype()})


# %%
veiadresser_intern = pd.read_parquet(
    "gs://ssb-pop-mat-gb-data-delt-adresse-pii-prod/adresse/klargjorte-data/adresse_p2026-08_v1.parquet",
    columns=[
        "gatenavn",
        "gate_gaardsnr",
        "kommunenr",
    ],
    filters=pc.field("utgaatt_dato_ssb").is_null() & pc.field("gatenavn").is_valid(),
).astype(
    {
        "gate_gaardsnr": pd.UInt64Dtype(),
        "kommunenr": pd.UInt64Dtype(),
    }
)

# %%
gatenavn_geonorge = (
    veiadresser_geonorge.drop_duplicates()
    .astype({"adressekode": pd.UInt64Dtype(), "kommunenummer": pd.UInt64Dtype()})
    .set_index(["kommunenummer", "adressekode"])
)
gatenavn_intern = veiadresser_intern.drop_duplicates().set_index(
    ["kommunenr", "gate_gaardsnr"]
)
sammen = pd.concat(
    (
        gatenavn_geonorge[~gatenavn_geonorge.index.duplicated(keep=False)],
        gatenavn_intern,
    ),
    join="inner",
    axis=1,
)

display(sammen.loc[pd.col("gatenavn") != pd.col("adressenavn")].sort_index().style)

# %%
