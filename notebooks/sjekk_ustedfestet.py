# %%
import duckdb
from itables.widget import ITable


# %%
ITable(duckdb.sql("""
SELECT navn, karakt, off_nav1, off_nav2, off_nav3, situttakk.f_adr1, situttakk.f_adr2, situttakk.f_adr3, situttakk.f_postnr, situttakk.f_postst, situttakk.fkommune, situttakk.p_adr1, ut_adr1, num_adr
FROM 
"/buckets/shared/vof/situttak/vof-situasjonsuttak_data/klargjorte-data/parquet/vof-situasjonsuttak_p2025-01_v1.parquet" 
    AS situttakk
JOIN
"/buckets/shared/vof/stedfesting/klargjorte-data/parquet/stedfesting-situasjonsuttak_p2025-01_v1.parquet"
    AS stedfestet
    ON situttakk.bnr=stedfestet.bnr
WHERE kobling like 'XX'
LIMIT 500;
"""
).df())

# %%
ITable(duckdb.sql("""
SELECT stedfestet.orgnrbed, situttakk.navn, stedfestet.f_adr1, stedfestet.f_adr2, stedfestet.f_adr3, kobling
FROM 
"/buckets/shared/vof/situttak/vof-situasjonsuttak_data/klargjorte-data/parquet/vof-situasjonsuttak_p2025-01_v1.parquet" 
    AS situttakk
JOIN
"/buckets/shared/vof/stedfesting/klargjorte-data/parquet/stedfesting-situasjonsuttak_p2025-01_v1.parquet"
    AS stedfestet
    ON situttakk.orgnrbed=stedfestet.orgnrbed
LEFT JOIN
"/buckets/produkt/temp/feilet_stedfesting.parquet"
    AS feilet
    ON feilet.orgnrbed=stedfestet.orgnrbed
WHERE feilet.orgnrbed is null and kobling not like 'A%'
;"""
).df())

# %%
ITable(duckdb.sql("""
SELECT kobling, count(*)
FROM 
"/buckets/shared/vof/situttak/vof-situasjonsuttak_data/klargjorte-data/parquet/vof-situasjonsuttak_p2025-01_v1.parquet" 
    AS situttakk
JOIN
"/buckets/shared/vof/stedfesting/klargjorte-data/parquet/stedfesting-situasjonsuttak_p2025-01_v1.parquet"
    AS stedfestet
    ON situttakk.orgnrbed=stedfestet.orgnrbed
LEFT JOIN
"/buckets/produkt/temp/feilet_stedfesting.parquet"
    AS feilet
    ON feilet.orgnrbed=stedfestet.orgnrbed
WHERE feilet.orgnrbed is null and kobling not like 'A%'
group by kobling
;"""
).df())

# %%
