from IPython.display import display
import duckdb
from duckdb_extensions import import_extension

from stedfesting.utvelgelse import kontrolert_stratifisert_utvelging

import_extension("httpfs")

spørring = r"""
WITH 
    kodeliste AS (
    SELECT
        "value" ->> '$.code' as "nærings_kode", 
        "value" ->> '$.parentCode' as nærings_foreldre_kode, 
        ("value" ->> '$.level')::INT as "nivå", 
        "value" ->> '$.shortName' as "næringsbeskrivelse" 
    FROM 
        read_json('https://data.ssb.no/api/klass/v1/classifications/6/codesAt?date=2026-01-02', records=false), json_each(json -> '$.codes')
    )
SELECT 
    situttakk.navn, 
    situttakk.karakt, 
    concat_ws(e'\n', situttakk.f_adr1, situttakk.f_adr2, situttakk.f_adr3) as "oppgitt adresse", 
    stedfestet.gatenavn as "funnet gatenavn", 
    ltrim(stedfestet.hus_bruksnr, '0') as "funnet husnummer",
    ltrim(stedfestet.bokstav_alfa, '0') as "funnet husbokstav",
    situttakk.f_postnr as postnummer, 
    situttakk.f_postst as poststed, 
    situttakk.fkommune as kommune, 
    stedfestet.kobling[0:1] as kobling,
    situttakk."sn2025_1" as "næringsgruppe",
    kodeliste."nærings_kode" "næringsgruppe n3",
    kodeliste.næringsbeskrivelse as "næringsbeskrivelse n3",
    regexp_matches("oppgitt adresse", '^(?:c[\/\\.]?o|℅|ved|att)\b|^v[\/\\.]') as "innholder motager",
FROM
    '/buckets/shared/vof/situttak/vof-situasjonsuttak_data/klargjorte-data/parquet/vof-situasjonsuttak_p2026-01_v1.parquet' 
    AS situttakk
JOIN
    '/buckets/shared/vof/stedfesting/klargjorte-data/parquet/stedfesting-situasjonsuttak_p2026-01_v1.parquet'
    AS stedfestet
    ON situttakk.orgnrbed=stedfestet.orgnrbed
LEFT JOIN 
    kodeliste
    ON situttakk."sn2025_1"[0:4]=kodeliste."nærings_kode"
"""

df = duckdb.query(spørring).df()
variabler = ["næringsgruppe n3", "kobling", "innholder motager"]
# %%
utvalg = kontrolert_stratifisert_utvelging(df, variabler, 500)
display(utvalg.head())
display(utvalg["næringsgruppe n3"].value_counts())
display(utvalg["kobling"].value_counts())
display(utvalg["innholder motager"].value_counts())


# %%
