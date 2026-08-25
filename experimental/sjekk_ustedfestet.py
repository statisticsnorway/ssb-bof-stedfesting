# %%
import duckdb
from itables.widget import ITable


# %% [markdown]
# Bedrifter gammel metode ikke klarer å stedfeste, i det hele tatt (koblingskoden er 'XX')

# %%
ITable(duckdb.sql("""
SELECT navn, karakt, situttak.sn2025_1, situttak.forg_for, situttak.f_adr1, situttak.f_adr2, situttak.f_adr3, situttak.f_postnr, situttak.f_postst, situttak.fkommune, situttak.p_adr1, ut_adr1, num_adr
FROM 
"/buckets/shared/vof/situttak/vof-situasjonsuttak_data/klargjorte-data/parquet/vof-situasjonsuttak_p2026-01_v1.parquet" 
    AS situttak
JOIN
"/buckets/shared/vof/stedfesting/klargjorte-data/parquet/stedfesting-situasjonsuttak_p2026-01_v1.parquet"
    AS stedfestet
    ON situttak.bnr=stedfestet.bnr
WHERE kobling = 'XX'
LIMIT 500;
"""
).df())

# %% [markdown]
# Bedrifter ny metode ikke klarer å stedfeste på adresse, og gammel metode ikke klarer å stedfeste på adresse (dårligere enn 'AX')

# %%
ITable(duckdb.sql("""
SELECT stedfestet.orgnrbed, situttak.navn, situttak.sn2025_1, situttak.forg_for, stedfestet.f_adr1, stedfestet.f_adr2, stedfestet.f_adr3, kobling
FROM 
"/buckets/shared/vof/situttak/vof-situasjonsuttak_data/klargjorte-data/parquet/vof-situasjonsuttak_p2026-01_v1.parquet" 
    AS situttak
JOIN
"/buckets/shared/vof/stedfesting/klargjorte-data/parquet/stedfesting-situasjonsuttak_p2026-01_v1.parquet"
    AS stedfestet
    ON situttak.orgnrbed=stedfestet.orgnrbed
LEFT JOIN
"/buckets/produkt/temp/feilet_stedfesting.parquet"
    AS feilet
    ON feilet.orgnrbed=stedfestet.orgnrbed
WHERE feilet.orgnrbed is null and kobling not like 'A%'
;"""
).df())

# %% [markdown]
# Oppteling av koblingskoder for adresser vi klarer å stedfeste, men ikke eksisterende metode.

# %%
ITable(duckdb.sql(query="""
SELECT kobling, count(*)
FROM 
"/buckets/shared/vof/situttak/vof-situasjonsuttak_data/klargjorte-data/parquet/vof-situasjonsuttak_p2026-01_v1.parquet" 
    AS situttak
JOIN
"/buckets/shared/vof/stedfesting/klargjorte-data/parquet/stedfesting-situasjonsuttak_p2026-01_v1.parquet"
    AS stedfestet
    ON situttak.orgnrbed=stedfestet.orgnrbed
LEFT JOIN
"/buckets/produkt/temp/feilet_stedfesting.parquet"
    AS feilet
    ON feilet.orgnrbed=stedfestet.orgnrbed
WHERE feilet.orgnrbed is null and kobling not like 'A%'
group by kobling
;"""
).df())


# %% [markdown]
# Sammenligning av ny metode og gammel metode for alle adresser.

# %%
query = """
WITH kodeliste AS (
SELECT
    "value" ->> '$.code' as "nærings_kode", 
    "value" ->> '$.parentCode' as nærings_foreldre_kode, 
    ("value" ->> '$.level')::INT as "nivå", 
    "value" ->> '$.shortName' as "næringsbeskrivelse" 
FROM 
    read_json('https://data.ssb.no/api/klass/v1/classifications/6/codesAt?date=2026-01-02', records=false), json_each(json -> '$.codes')
)
SELECT 
    situttak.orgnrbed,
    situttak.navn, situttak.karakt,
    ny.f_adr1, ny.f_adr2, ny.f_adr3, 
    situttak.sn2025_1, 
    kodeliste."nærings_kode" "næringsgruppe n3",
    kodeliste.næringsbeskrivelse as "næringsbeskrivelse n3",
    situttak.forg_for, 
    tantivy_adressenavn, tantivy_nummer, tantivy_bokstav,
    eksisterende.gatenavn as "eksisterende gatenavn", 
    ltrim(eksisterende.hus_bruksnr, '0') as "eksisterende nummer",
    ltrim(eksisterende.bokstav_alfa, '0') as "eksisterende bokstav",
    situttak.f_postnr, situttak.f_postst, situttak.fkommune, eksisterende.kobling
    FROM "/buckets/shared/vof/stedfesting/klargjorte-data/parquet/stedfesting-situasjonsuttak_p2026-01_v1.parquet"
    AS eksisterende
LEFT JOIN
    "/buckets/produkt/temp/velyket_stedfesting.parquet"
    AS ny
    ON eksisterende.orgnrbed=ny.orgnrbed
LEFT JOIN
    "/buckets/shared/vof/situttak/vof-situasjonsuttak_data/klargjorte-data/parquet/vof-situasjonsuttak_p2026-01_v1.parquet"
    AS situttak
    ON eksisterende.orgnrbed=situttak.orgnrbed
LEFT JOIN 
    kodeliste
    ON situttak."sn2025_1"[0:4]=kodeliste."nærings_kode"
;
"""

df = duckdb.sql(query).df()
ITable(df)

# %%
df.to_excel("/buckets/frasky/vof_sted_analyse_v3.xlsx")

# %% [markdown]
# Sammenligning av søk i Openstreemap mot og gammel metode for alle adresser.

# %%
query = """
WITH kodeliste AS (
SELECT
    "value" ->> '$.code' as "nærings_kode", 
    "value" ->> '$.parentCode' as nærings_foreldre_kode, 
    ("value" ->> '$.level')::INT as "nivå", 
    "value" ->> '$.shortName' as "næringsbeskrivelse" 
FROM 
    read_json('https://data.ssb.no/api/klass/v1/classifications/6/codesAt?date=2026-01-02', records=false), json_each(json -> '$.codes')
)
SELECT 
    situttak.orgnrbed,
    situttak.navn, situttak.karakt,
    ny.f_adr1, ny.f_adr2, ny.f_adr3, 
    situttak.sn2025_1, 
    kodeliste."nærings_kode" "næringsgruppe n3",
    kodeliste.næringsbeskrivelse as "næringsbeskrivelse n3",
    situttak.forg_for, 
    adressenavn, nummer, bokstav,
    eksisterende.gatenavn as "eksisterende gatenavn", 
    ltrim(eksisterende.hus_bruksnr, '0') as "eksisterende nummer",
    ltrim(eksisterende.bokstav_alfa, '0') as "eksisterende bokstav",
    situttak.f_postnr, situttak.f_postst, situttak.fkommune, eksisterende.kobling
    FROM "/buckets/shared/vof/stedfesting/klargjorte-data/parquet/stedfesting-situasjonsuttak_p2026-01_v1.parquet"
    AS eksisterende
LEFT JOIN
    "/buckets/produkt/temp/vellyket_stedfesting_openstreetmap_p2026.parquet"
    AS ny
    ON eksisterende.orgnrbed=ny.orgnrbed
LEFT JOIN
    "/buckets/shared/vof/situttak/vof-situasjonsuttak_data/klargjorte-data/parquet/vof-situasjonsuttak_p2026-01_v1.parquet"
    AS situttak
    ON eksisterende.orgnrbed=situttak.orgnrbed
LEFT JOIN 
    kodeliste
    ON situttak."sn2025_1"[0:4]=kodeliste."nærings_kode"
;
"""

df = duckdb.sql(query).df()
ITable(df)

# %%
df.to_excel("/buckets/frasky/vof_sted_openstreetmap_analyse_v1.xlsx")

# %% [markdown]
# Telling av hvor mange bedrifter som mangler informasjon.

# %%
query = """
SELECT 
    sum("navn" is null) as "mangler navn",  
    sum("karakt" is null) as "mangler filial", 
    sum("f_adr1" is null and "f_adr2" is null and "f_adr3" is null) as "mangler foretnings adresse",
    sum("f_postnr" is null and "p_postnr" is null) as "mangler postnummer", 
    sum("fkommune" is null and "pkommune" is null) as "mangler kommunenummer", 
    sum("sn2025_1" is null) as "mangler nace code", 
    FROM "/buckets/shared/vof/situttak/vof-situasjonsuttak_data/klargjorte-data/parquet/vof-situasjonsuttak_p2026-01_v1.parquet"
    AS situttak
WHERE
    "status" = 'B' AND "org_form" = 'BEDR';
;
"""
df = duckdb.sql(query).df()
ITable(df)
