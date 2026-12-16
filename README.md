# BOF-geocoding

This is the main-repo for a new methodology for geocoding local kind-of-activity units (LKAUs) in the Business and Enterprise Register (BoF),
developed as part of the EU supported project 101195773 – "2024–NO–GEOS–VOF"

## On language
Some of the code comments, variables, modules, and file names are in Norwegian.

## How to run
Prerequisites
You need Python 3.12 or newer, and poetry installed on your system.

Install the project with poetry
```poetry install```

The scripts assumes your on Statistics Norways dataplatform,
with access the project GCS buckets.
You may want to change the file path used, if you want to try to run it elsewhere.

To download addresses from the National Geo Data Portal
run the test script "download_address.py"
```poetry run notebooks/download_address.py```

To download the latest OpenStreetMap data for Norway
run the test script "download_openstreetmap.py"
```poetry run notebooks/download_openstreetmap.py```

The script "geocode" creates two search indexes, one for addresses, and one for POIs,
searches those indexes, and creates to results files.
