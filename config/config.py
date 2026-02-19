from collections import defaultdict
import datetime
import logging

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


def arbeidssted_hook(settings):
    arbeidsteder: dict[str, list[str]] = {
        item["key"]: item["values"] for item in settings.er_arbeidssted
    }
    arbeidsteder_i_nace: defaultdict[str, list[str]] = defaultdict(list)

    for tag in (
        tags for item in settings.osm2nacekode for tags in item.get("tags", [])
    ):
        arbeidsteder_i_nace[tag["key"]].append(tag["value"])

    modified = False
    merged: list[dict[str, list[str] | str]] = []
    merged_keys = set(arbeidsteder_i_nace.keys()) | set(arbeidsteder.keys())

    for key in sorted(merged_keys):
        values = set(arbeidsteder.get(key, set()))
        values_in_nace = set(arbeidsteder_i_nace.get(key, set()))
        missing = values_in_nace - values
        for missing_value in sorted(missing):
            modified = True
            logging.warning(
                f'Openstreetmap tagen "{key}"="{missing_value}" finnes i innstilingslisten "osm2nacekode", men mangler i listen "er_arbeidssted"'
            )
        merged.append({"key": key, "values": list(values | values_in_nace)})

    if modified:
        data = {"er_arbeidssted": merged, "dynaconf_merge": True}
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
    post_hooks=[standard_mappe_hook, arbeidssted_hook],
)
