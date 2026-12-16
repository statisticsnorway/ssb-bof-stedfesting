# %%
import pandas as pd
import geopandas as gpd
from pyarrow import compute as pc
from klass import KlassClassification
from config.config import settings

# %% [markdown]
# Kode for å få hele datasettet fra Nordconsult til å ligne på det fra Geonorge.
# (Hvis man senere ønsker å bytte datakilden tilbake.)

# %%
mappe = settings.gcs.mapper
periode = settings.periode

# %%
# %% [markdown]
# Henter kodeliste for Postnummerområder fra Klass (klassifikasjon 616) med ssb-klass-python.

# %%
kodeliste = KlassClassification(616).get_codes(from_date=f"{periode:%Y}")
poststed = kodeliste.data["name"].rename("poststed").set_axis(kodeliste.data["code"])

# %%
adresse = (
    gpd.read_parquet(
        f"gs://ssb-pop-mat-gb-data-delt-adresse-pii-prod/adresse/klargjorte-data/adresse_p{periode:%Y-%m}_v1.parquet",
        columns=[
            "id",
            "gatenavn",
            "gate_gaardsnr",
            "hus_bruksnr",
            "bokstav_festenr",
            "kommunenr",
            "kretsnr_grunnkrets",
            "kretsnr_postkrets",
            "adressepunkt",
        ],
        filters=pc.field("id").is_valid()
        & pc.field("utgaatt_dato_ssb").is_null()
        & pc.field("gatenavn").is_valid(),
    )
    .astype(
        {
            "id": pd.UInt64Dtype(),
            "gate_gaardsnr": pd.UInt64Dtype(),
            "hus_bruksnr": pd.UInt64Dtype(),
        }
    )
    .assign(
        **{
            # Postnummere har 8 siffere i datasettet, postnummere skal bare ha 4
            "kretsnr_postkrets": pd.col("kretsnr_postkrets").str[-4:],
            # Grunnkretsnummere har 8 siffere i datasetter, slik det skal ha, men de 4 første er kun nuller,
            # og ikke kommunnummeret til grunnkretsen, slik det skal være.
            "kretsnr_grunnkrets": pd.col("kommunenr").str.cat(
                pd.col("kretsnr_grunnkrets").str[-4:]
            ),
            "bokstav_festenr": pd.col("bokstav_festenr").mask(
                pd.col("bokstav_festenr") == "0000"
            ),
        }
    )
    .rename(
        columns={
            "id": "adresseId",
            "gatenavn": "adressenavn",
            "gate_gaardsnr": "adressekode",
            "hus_bruksnr": "nummer",
            "bokstav_festenr": "bokstav",
            "kommunenr": "kommunenummer",
            "kretsnr_grunnkrets": "grunnkretsnummer",
            "kretsnr_postkrets": "postnummer",
        }
    )
    .join(poststed, on="postnummer")
)

filsti = mappe.inndata / "adresser" / f"adresser_intern_p{periode:%Y}_v1.parquet"
adresse.to_parquet(filsti.as_uri(), index=False)

# %%
df = (
    pd.read_parquet(
        f"gs://ssb-pop-mat-gb-data-delt-adresse-pii-prod/adresse/klargjorte-data/adresse_p{periode:%Y-%m}_v1.parquet",
        columns=["id", "gatenavn", "hus_bruksnr", "bokstav_festenr"],
        filters=pc.field("id").is_valid()
        & pc.field("utgaatt_dato_ssb").is_valid()
        & pc.field("gatenavn").is_valid(),
    )
    .astype(
        {
            "id": pd.UInt64Dtype(),
            "hus_bruksnr": pd.UInt64Dtype(),
        }
    )
    .assign(
        **{
            "bokstav_festenr": pd.col("bokstav_festenr").mask(
                pd.col("bokstav_festenr") == "0000"
            ),
        }
    )
    .drop_duplicates()
    .rename(
        columns={
            "id": "adresseId",
            "gatenavn": "adressenavn",
            "hus_bruksnr": "nummer",
            "bokstav_festenr": "bokstav",
        }
    )
    .merge(adresse, on="adresseId", suffixes=("_historisk", ""), how="inner")
    .loc[
        (pd.col("adressenavn_historisk") != pd.col("adressenavn"))
        | (pd.col("nummer_historisk") != pd.col("nummer"))
        | (
            (pd.col("bokstav_historisk") != pd.col("bokstav"))
            & ~(pd.col("bokstav_historisk").isna()
            & pd.col("bokstav").isna())
        )
    ]
)

# %%
