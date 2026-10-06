
# %%
import datetime
import subprocess

import httpx
from config.config import settings

# %%
mappe = settings.gcs.mapper

with httpx.Client() as client:
    response = client.get(
        "https://download.geofabrik.de/europe/norway-latest.osm.pbf",
        follow_redirects=True,
    )
    response.raise_for_status()

    oppdateringsdato_osm = datetime.datetime.strptime(
        response.headers["Last-Modified"], r"%a, %d %b %Y %H:%M:%S %Z"
    )
    (
        mappe.inndata
        / "openstreetmap"
        / f"norway_p{oppdateringsdato_osm:%Y-%m-%d}.osm.pbf"
    ).write_bytes(response.content)

subprocess.run("refresh-buckets")
