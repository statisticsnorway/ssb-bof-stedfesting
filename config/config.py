import datetime
from pydoc import ttypager

import dateutil.parser
from dynaconf import Dynaconf
from dynaconf import add_converter
from dynaconf.vendor.box.box import Box
from upath import UPath
from upath.implementations.cloud import GCSPath


add_converter("upath", UPath)
add_converter("date", lambda s: dateutil.parser.isoparse(s).date())


def standard_mappe_hook(settings):
    datatilstander = "inndata", "klargjorte-data", "statistikk", "utdata"
    datatilstand_nøkler = "inndata", "klargjort", "statistikk", "utdata"
    produkt_bøtte = settings.gcs.bøtter.produkt
    produktnavn = settings.produktnavn
    mappestier = {
        nøkkel: produkt_bøtte / produktnavn / datatilstand
        for datatilstand, nøkkel in zip(datatilstander, datatilstand_nøkler)
    }

    if "mapper" in settings.gcs:
        mappestier |= settings.gcs.mapper.to_dict()

    data = {"gcs": {"mapper": mappestier}, "dynaconf_merge": True}

    return data


class GCSMapper(Box):
    inndata: GCSPath
    klargjort: GCSPath
    statistikk: GCSPath
    utdata: GCSPath
    midlertidig: GCSPath
    frasky: GCSPath
    rutenett: GCSPath
    bosattpunkt: GCSPath
    kart: GCSPath


class GCSBøtter(Box):
    produkt: GCSPath
    delt: GCSPath
    frasky: GCSPath
    kart: GCSPath


class GoogleCloudServices(Box):
    bøtter: GCSBøtter
    mapper: GCSMapper


class Innstillinger(Dynaconf):
    dapla_team: str
    produktnavn: str
    periode: datetime.date
    gcs: GoogleCloudServices


settings: Innstillinger = Innstillinger(
    settings_files=["settings.toml"],
    includes=[
        "forkortelser.yaml",
        "gatenavnendelser.yaml",
        "er_arbeidssted.yaml",
        "osm2nacekode.yaml",
    ],
    envvar_prefix="DYNACONF",
    post_hooks=[standard_mappe_hook],
)
