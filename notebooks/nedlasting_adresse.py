# %%
import json

import pyogrio
from pyarrow import parquet
from pyproj import CRS
import json
from config.config import settings

# %%
mappe = settings.gcs.mapper
periode = settings.periode

# %% [markdown]
# Vi henter veiadresser rett fra Geonorge, og ikke fra adressefila fra S426.
# Dette fordi gatenavnene S426 får fra Nordconsult innholder en rekke tegnsettsfeil.
# "đ" konvertes til "d",
# "ŧ" konvertes til "t",
# "č" konvertes til "c"
# "ž "konvertes til "z".
# Men ikke alle samiske bokstaver gjøres om, "š" gjøres ikke om til "s" og alle akutt aksenter og tødler beholdes, slik at "á" og "Ï" ikke endres på. "ŋ" blir trolig en ugyldig karakter ett eller annet sted underveis, og kommer ut som "¿".

# %% [markdown]
# Kartverket lager en historisk adressefil i midten av desember. Denne er nærmest den sitvasjonsfila vi er ute etter (første i første)
# Fila fra Kartverket innholder kun nåværende adresser, ikke tildigere/historiske.

# %%
periode_geonorge = periode.replace(year=periode.year-1)
url_adresser_geonorge = f"https://nedlasting.geonorge.no/geonorge/Basisdata/MatrikkelenAdresse2025/GML/Basisdata_0000_Norge_25833_MatrikkelenAdresse{periode:%Y}_GML.zip"

meta_adresser, adresser_geonorge = pyogrio.read_arrow(
    url_adresser_geonorge,
    layer="Vegadresse",
    columns=[
        "adresseId",
        "adressekode",
        "adressenavn",
        "adressetilleggsnavn",
        "nummer",
        "bokstav",
        "kommunenummer",
        "postnummer",
        "poststed",
        "grunnkretsnummer",
        "representasjonspunkt",
    ],
    read_geometry=True,
)


# %% [markdown]
# Impementerer selfølgelig en masse greier for å skrive parquet-metadata, 
# kun for den lille ytelselfordelen det er å ikke laste inn alle datene i en Geopandas GeoDataFrame

# %%
def _remove_id_from_member_of_ensembles(json_dict):
    """
    Older PROJ versions will not recognize IDs of datum ensemble members that
    were added in more recent PROJ database versions.

    Cf https://github.com/opengeospatial/geoparquet/discussions/110
    and https://github.com/OSGeo/PROJ/pull/3221

    Mimicking the patch to GDAL from https://github.com/OSGeo/gdal/pull/5872
    """
    for key, value in json_dict.items():
        if isinstance(value, dict):
            _remove_id_from_member_of_ensembles(value)
        elif key == "members" and isinstance(value, list):
            for member in value:
                member.pop("id", None)


def sett_geometadata(tabell, meta):
    geo_metadata = {
        "primary_column": meta["geometry_name"],
        "columns": {
            meta["geometry_name"]: {
                "encoding": "WKB",
                "geometry_types": [meta["geometry_type"]],
                "crs": _remove_id_from_member_of_ensembles(
                    CRS.from_string(meta["crs"]).to_json_dict()
                ),
            }
        },
        "version": "1.1.0",
    }

    metadata = tabell.schema.metadata or {}
    metadata.update({b"geo": json.dumps(geo_metadata).encode("utf-8")})

    return tabell.replace_schema_metadata(metadata)

# %%
filsti = mappe.inndata / "adresser" / f"adresser_geonorge_p{periode:%Y}_v1.parquet"
parquet.write_table(
    sett_geometadata(adresser_geonorge, meta_adresser),
    filsti.as_uri(),
)
