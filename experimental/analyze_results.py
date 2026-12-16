# %%
from pathlib import Path

import duckdb
from itables.widget import ITable
import duckdb_core_ext_httpfs

# %%
con = duckdb.connect(
    config={
        "extension_directories": [
            duckdb_core_ext_httpfs.get_extensions_dir(),
            Path("~/.duckdb/extensions").expanduser().__fspath__()
        ]
    }
)
con.execute(
    """
LOAD httpfs; LOAD gcs;
CREATE SECRET gcp (TYPE gcp, PROVIDER credential_chain);
"""
);

# %% [markdown]
# # Koblingskoder
# * A1 Koblet til bokstavtro gatenavn, husnummer, husbokstav, postnummer og kommunenummer
# * A2 Koblet til tilnærmet gatenavn, husnummer, husbokstav, postnummer og kommunenummer
# * A3 Koblet til tilnærmet gatenavn, husnummer, husbokstav og kommunenummer men *ikke* postnummer
# * A4 Koblet til tilnærmet gatenavn, husnummer, postnummer og kommunenummer men *ikke* husbokstav
# * A5 Koblet til tilnærmet gatenavn, husnummer, husbokstav og kommunenummer men *ikke* husbokstav eller postnummer
# * L1 er koblet til landbruksregisteret
# * M1 er en koblet til en egen liste fra Brønnynsudsregisteret (gjelder 2 stk per 1. januar 2026)
# * N1 er koblet til byggningstypen, hvis det f.eks kun finnes en skole eller et sykehjem på postnummeret
# * R1 og R2 er koblet til eieren av enkeltpersonforetakets adresse. Dette gjøre kun for vise næringsgrupper.
# (Hvilket NACE koder?, og gjøres dette selv man har en annen kobling?)
# * V1 er koblet til en manuellt laget liste som ikke vedlikeholdes lengre (gjelder 144 bedrifter per 1. januar 2026)
# * V2 er utgått. Dette var annen manuell laget liste over butikker inne på Oslo lufthavn, Gardermoen.
# * Bedrifter med W* som koblingskode er ikke ordentlig stedfestet, men fått en tildelt en grunnkrets
# * W1 tildeler en grunnkrets fra historiske adresser fra adresserregisteret, som mangler et koordinat (gjelder 2 bedrifter per 1. januar 2026)
# * W2 tildeler en grunnkrets fra tilnærmet gatenavn, når det gatenavnet kun eksiterer i én grunnkrets i en gitt kommune, og kommunenummeret
# * W3 tildeler en grunnkrets fra et stedsnavn (fra hvor !?), postnummer og kommunernummer
# * W4 tildeler en bedrift samme grunnkrets som majoriteten av bedriftene fra steg L1 har, med samme postnummer og kommunenummer
# (Ekslusivt steg L1, eller opptil steg L1?)
# * W5 tildeler en bedrift samme grunnkrets som majoriteten av bedriftene kommunenummer med samme kommunenummer
# (Fremdels kun steg L1 eller anderles nå?)
# * XX er ikke stedfestet overhode.

# %%

# %% [markdown]
# Bedrifter ny metode klarer å stedfeste,
# og gammel metode ikke klarer å stedfeste (Starter på 'W' eller er 'XX)

# %%
ITable(
    con.sql(
        """
SELECT 
    situttak.orgnrbed, 
    situttak.navn, 
    situttak.sn2025_1, 
    situttak.forg_for, 
    situttak.f_adr1, 
    situttak.f_adr2, 
    situttak.f_adr3, 
    vellykket.adressenavn,
    vellykket.bokstav,
    vellykket.nummer,
    kobling
FROM 
read_parquet('gs://ssb-vof-data-delt-situttak-prod/vof-situasjonsuttak_data/klargjorte-data/parquet/vof-situasjonsuttak_p2026-01_v1.parquet')
    AS situttak
LEFT JOIN
read_parquet('gs://ssb-vof-data-delt-stedfesting-prod/klargjorte-data/parquet/stedfesting-situasjonsuttak_p2026-01_v1.parquet')
    AS stedfestet
    ON situttak.orgnrbed=stedfestet.orgnrbed
LEFT JOIN
read_parquet('gs://ssb-bof-stedfesting-data-produkt-prod/temp/vellyket_stedfesting_p2026_v6.parquet')
    AS vellykket
    ON vellykket.orgnrbed=stedfestet.orgnrbed
WHERE vellykket.orgnrbed is not null and (kobling like 'W%' or kobling = 'XX')
;"""
    ).df()
)


# %% [markdown]
# Oppteling av koblingskoder for adresser vi klarer å stedfeste.

# %%
ITable(
    con.sql(
        query="""
SELECT kobling, count(*) as antall
FROM 
read_parquet('gs://ssb-vof-data-delt-situttak-prod/vof-situasjonsuttak_data/klargjorte-data/parquet/vof-situasjonsuttak_p2026-01_v1.parquet')
    AS situttak
JOIN
read_parquet('gs://ssb-vof-data-delt-stedfesting-prod/klargjorte-data/parquet/stedfesting-situasjonsuttak_p2026-01_v1.parquet')
    AS stedfestet
    ON situttak.orgnrbed=stedfestet.orgnrbed
LEFT JOIN
read_parquet('gs://ssb-bof-stedfesting-data-produkt-prod/temp/vellyket_stedfesting_p2026_v6.parquet')
    AS vellykket
    ON vellykket.orgnrbed=stedfestet.orgnrbed
WHERE vellykket.orgnrbed is not null
group by kobling
;"""
    ).df()
)

# %% [markdown]
# Visning av bedrifter der gammel metode gir perfekt match, men ny metode feiler.

# %%
ITable(
    con.sql(
        query="""
SELECT
    situttak.orgnrbed, 
    situttak.navn, 
    situttak.forg_for, 
    situttak.f_adr1, 
    situttak.f_adr2, 
    situttak.f_adr3, 
    stedfestet.gatenavn,
    cast(stedfestet.hus_bruksnr as int) as husnummmer,
    NULLIF(stedfestet.bokstav_alfa, '0000') as bokstav,
    adresse.gatenavn,
    cast(adresse.hus_bruksnr as int) as a_husnummer,
    adresse.bokstav_festenr as a_bokstav 
FROM 
read_parquet('gs://ssb-vof-data-delt-situttak-prod/vof-situasjonsuttak_data/klargjorte-data/parquet/vof-situasjonsuttak_p2026-01_v1.parquet')
    AS situttak
JOIN
read_parquet('gs://ssb-vof-data-delt-stedfesting-prod/klargjorte-data/parquet/stedfesting-situasjonsuttak_p2026-01_v1.parquet')
    AS stedfestet
    ON situttak.orgnrbed=stedfestet.orgnrbed
LEFT JOIN
read_parquet('gs://ssb-bof-stedfesting-data-produkt-prod/temp/vellyket_stedfesting_p2026_v6.parquet')
    AS vellykket
    ON vellykket.orgnrbed=stedfestet.orgnrbed
LEFT JOIN 
read_parquet('gs://ssb-pop-mat-gb-data-delt-adresse-pii-prod/adresse/klargjorte-data/adresse_p2026-01_v1.parquet') 
    AS adresse
    ON stedfestet.id = adresse.id OR stedfestet.num_adr = adresse.adr_21[:17]
WHERE vellykket.orgnrbed is null and stedfestet.kobling = 'A1' and adresse.utgaatt_dato_ssb is null
ORDER BY stedfestet.orgnrbed
;"""
    ).df()
)


# %% [markdown]
# Oppteling av koblingskoder for adresser vi ikke klarer å stedfeste.

# %%
ITable(
    con.sql(
        query="""
SELECT kobling, count(*) as antall
FROM 
read_parquet('gs://ssb-vof-data-delt-situttak-prod/vof-situasjonsuttak_data/klargjorte-data/parquet/vof-situasjonsuttak_p2026-01_v1.parquet') 
    AS situttak
JOIN
read_parquet('gs://ssb-vof-data-delt-stedfesting-prod/klargjorte-data/parquet/stedfesting-situasjonsuttak_p2026-01_v1.parquet')
    AS stedfestet
    ON situttak.orgnrbed=stedfestet.orgnrbed
LEFT JOIN
read_parquet('gs://ssb-bof-stedfesting-data-produkt-prod/temp/vellyket_stedfesting_p2026_v6.parquet')
    AS vellykket
    ON vellykket.orgnrbed=stedfestet.orgnrbed
WHERE vellykket.orgnrbed is null
group by kobling
;"""
    ).df()
)

# %% [markdown]
# Opptelling alle koblingskoder

# %%
ITable(
    con.sql(
        query="""
SELECT kobling, count(*)
FROM read_parquet('gs://ssb-vof-data-delt-stedfesting-prod/klargjorte-data/parquet/stedfesting-situasjonsuttak_p2026-01_v1.parquet')
group by kobling
;"""
    ).df()
)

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
    adressenavn, nummer, bokstav,
    eksisterende.gatenavn as "eksisterende gatenavn", 
    ltrim(eksisterende.hus_bruksnr, '0') as "eksisterende nummer",
    ltrim(eksisterende.bokstav_alfa, '0') as "eksisterende bokstav",
    situttak.f_postnr, situttak.f_postst, situttak.fkommune, eksisterende.kobling
    FROM read_parquet('gs://ssb-vof-data-delt-stedfesting-prod/klargjorte-data/parquet/stedfesting-situasjonsuttak_p2026-01_v1.parquet')
    AS eksisterende
LEFT JOIN
    read_parquet('gs://ssb-bof-stedfesting-data-produkt-prod/temp/vellyket_stedfesting_p2026_v6.parquet')
    AS ny
    ON eksisterende.orgnrbed=ny.orgnrbed
LEFT JOIN
    read_parquet('gs://ssb-vof-data-delt-situttak-prod/vof-situasjonsuttak_data/klargjorte-data/parquet/vof-situasjonsuttak_p2026-01_v1.parquet')
    AS situttak
    ON eksisterende.orgnrbed=situttak.orgnrbed
LEFT JOIN 
    kodeliste
    ON situttak."sn2025_1"[0:4]=kodeliste."nærings_kode"
;
"""

df = con.sql(query).df()
ITable(df)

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
    FROM read_parquet('gs://ssb-vof-data-delt-stedfesting-prod/klargjorte-data/parquet/stedfesting-situasjonsuttak_p2026-01_v1.parquet')
    AS eksisterende
LEFT JOIN
    read_parquet('gs://ssb-bof-stedfesting-data-produkt-prod/temp/vellyket_stedfesting_openstreetmap_p2026.parquet')
    AS ny
    ON eksisterende.orgnrbed=ny.orgnrbed
LEFT JOIN
    read_parquet('gs://ssb-vof-data-delt-situttak-prod/vof-situasjonsuttak_data/klargjorte-data/parquet/vof-situasjonsuttak_p2026-01_v1.parquet')
    AS situttak
    ON eksisterende.orgnrbed=situttak.orgnrbed
LEFT JOIN 
    kodeliste
    ON situttak."sn2025_1"[0:4]=kodeliste."nærings_kode"
;
"""

df = con.sql(query).df()
ITable(df)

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
    FROM read_parquet('gs://ssb-vof-data-delt-situttak-prod/vof-situasjonsuttak_data/klargjorte-data/parquet/vof-situasjonsuttak_p2026-01_v1.parquet')
    AS situttak
WHERE
    "status" = 'B' AND "org_form" = 'BEDR';
;
"""
df = con.sql(query).df()
ITable(df)
