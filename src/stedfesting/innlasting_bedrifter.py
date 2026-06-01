import datetime
from pathlib import Path
import re
from typing import ClassVar, Self, cast
import shapely
import shapely.ops
import tantivy
from tantivy.tantivy import Document
import pandas as pd
import geopandas as gpd
import osmium
import osmium.io
import osmium.osm
import osmium.filter
import pyogrio
import phonenumbers
from pyproj import Transformer, CRS
import numpy as np
import logging


from config.config import settings
from stedfesting.analyzere import bygg_firmanavn_analyser
from stedfesting.innlasting_gatadresse import enkel_analyser

logger = logging.getLogger(__name__)


def telefonnummer_til_int64(telefonnummer: str) -> int:

    parsed = phonenumbers.parse(telefonnummer, "NO")
    tall = cast(int, parsed.national_number)

    # Hindrer overflow (største mulige tall tantivy kan håndtere)
    # (Kan endres til 64, hvis det byttes til unsigned integer)
    tall %= 2**63

    return tall


class StedHåndterer(osmium.SimpleHandler):
    NACE_CODE_MAPPING: ClassVar[dict[osmium.osm.Tag, str]] = {
        osmium.osm.Tag(tag["key"], tag["value"]): item["nace"]
        for item in settings.osm2nacekode
        for tag in item.get("tags", [])
    }

    def __init__(
        self: Self,
        adresser: gpd.GeoDataFrame,
        postnummerområder: gpd.GeoDataFrame,
        skriver: tantivy.IndexWriter,
    ):
        self.adresser = gpd.GeoDataFrame(
            {
                "adresseId": adresser["adresseId"],
                "postnummer": adresser["postnummer"],
                "gatenavn": adresser["adressenavn"].map(
                    lambda gatenavn: " ".join(enkel_analyser.analyze(gatenavn))
                ),
                "husnummerbokstav": adresser["nummer"]
                .astype(pd.StringDtype())
                .str.cat(adresser["bokstav"].str.upper()),
                "kommunenummer": adresser["kommunenummer"],
            },
            geometry=adresser.geometry,
        ).set_index("adresseId")
        self.skriver = skriver
        self.postnummerområder = postnummerområder
        wgs_proj = CRS.from_epsg(4326)
        self.projektorer = Transformer.from_crs(
            wgs_proj, adresser.crs, always_xy=True
        ).transform
        super().__init__()

    def node(self: Self, n: osmium.osm.Node):
        doc = self._dokument(n.tags)
        if not doc:
            return

        osmid = f"n/{n.id}"
        doc.add_text("openstreetmapid", osmid)
        har_adresse = self._legg_til_adresse_id(doc, n.tags)
        if not har_adresse:
            plassering = shapely.Point(n.location.lon, n.location.lat)
            plassering = shapely.ops.transform(self.projektorer, plassering)
            self._legg_til_nærmeste_adresse(doc, plassering)

        self.skriver.add_document(doc)

    def way(self: Self, _):
        pass

    def relation(self: Self, _):
        pass

    def area(self: Self, a: osmium.osm.Area):
        doc = self._dokument(a.tags)
        if not doc:
            return

        har_adresse = self._legg_til_adresse_id(doc, a.tags)
        if not har_adresse:
            polygon = shapely.geometry.shape(a)
            polygon = shapely.ops.transform(self.projektorer, polygon)
            # TODO: Avgrense søket til adresser inne i flata
            plassering = polygon.representative_point()
            self._legg_til_nærmeste_adresse(doc, plassering)

        osmid = f"{'w' if a.from_way() else 'r'}/{a.orig_id}"
        doc.add_text("openstreetmapid", text=osmid)
        self.skriver.add_document(doc)

    def changeset(self: Self, _):
        pass

    def _legg_til_adresse_id(
        self: Self, doc: Document, tags: osmium.osm.TagList
    ) -> bool:
        adresse_felt = {"addr:postcode", "addr:street", "addr:housenumber"}
        if not set(tags).issuperset(adresse_felt):
            return False

        maske = (
            (self.adresser["postnummer"] == tags["addr:postcode"])
            & (
                self.adresser["gatenavn"]
                == " ".join(enkel_analyser.analyze(tags["addr:street"]))
            )
            & (self.adresser["husnummerbokstav"] == tags["addr:housenumber"].upper())
        )

        addresse_df = self.adresser[maske]
        try:
            adresseid = addresse_df.loc[maske].index.item()
        except ValueError:
            return False
        kommunenummer = addresse_df.at[adresseid, "kommunenummer"]
        postnummer = self.adresser.at[adresseid, "postnummer"]

        doc.add_integer("adresseid", adresseid)
        doc.add_integer("postnummer", int(postnummer))
        doc.add_integer("kommunenummer", int(kommunenummer))
        return True

    def _legg_til_nærmeste_adresse(self: Self, doc: Document, geom: shapely.Point):
        # Nærmeste adresse kan noen ganger være i et annet postnummer,
        # hvis POIen er i et sort butikklokale, og det er mange boligadresser over gata.
        # f.eks Kiwi på Karlsrud, hvor adressen er i helt andre enden av bygget en det inngangen til butikken er.
        # For å sørge for at vi finner en adresse i samme postnummer, må vi sjekke hvilket portnummmerområde vi er i først.

        # TODO: Hente inn bygningsflater, og avgrense søket til adresser som er i samme bygning som POIen.
        radnummere = self.postnummerområder.geometry.sindex.query(
            geom, predicate="intersects"
        )

        try:
            radnummer = radnummere[0]
        except IndexError:
            logger.info(f"{geom} ikke i et postnummerområde, for doc {doc.to_dict()}")
            radnummer = self.adresser.sindex.nearest(geom, return_all=False)[1, 0]
            adresseid = self.adresser.index[radnummer]
            postnummer = self.adresser.at[adresseid, "postnummer"]
        else:
            postnummer = self.postnummerområder.index[radnummer]
            adresser_i_postnummer = cast(
                gpd.GeoSeries,
                self.adresser.geometry.loc[self.adresser["postnummer"] == postnummer],
            )

            if len(adresser_i_postnummer) == 0:
                radnummer = self.adresser.sindex.nearest(geom, return_all=False)[1, 0]
                adresseid = self.adresser.index[radnummer]
                postnummer = self.adresser.at[adresseid, "postnummer"]

            else:
                radnummer = adresser_i_postnummer.sindex.nearest(
                    geom, return_all=False
                )[1, 0]
                adresseid = adresser_i_postnummer.index[radnummer]

        kommunenummer = self.adresser.at[adresseid, "kommunenummer"]

        doc.add_integer("adresseid", adresseid)
        doc.add_integer("postnummer", int(postnummer))
        doc.add_integer("kommunenummer", int(kommunenummer))

    def _legg_til_telefonummer(self, doc: Document, telefonnummer: str):
        split = re.split(r"[,;]", telefonnummer)
        for t in split:
            doc.add_integer("telefonnummer", telefonnummer_til_int64(t))

    @staticmethod
    def _er_arbeidssted(tags: osmium.osm.TagList) -> bool:
        return any(
            (tags.get(tag["key"]) in tag["values"]) for tag in settings.er_arbeidssted
        )

    @staticmethod
    def _er_annet_sted(tags: osmium.osm.TagList) -> bool:
        return any(
            (
                tags.get("building") in ("retail",),
                tags.get("landuse") in ("industrial", "commercial"),
                tags.get("man_made") == "pier",
            )
        )

    @classmethod
    def _få_nace_kode(cls: type[Self], tags: osmium.osm.TagList) -> str | None:
        nace_kode = None

        for tag in tags:
            try:
                nace_kode = cls.NACE_CODE_MAPPING[tag]
            except KeyError:
                continue
            else:
                break

        return nace_kode

    def _dokument(self: Self, tags: osmium.osm.TagList) -> Document | None:
        doc = None
        if self._er_arbeidssted(tags) and any(
            tag in tags for tag in ("name", "branch")
        ):
            doc = Document()
            if "name" in tags:
                doc.add_text("navn", tags["name"])
            if "branch" in tags and "brand" in tags:
                doc.add_text("kjede", tags["brand"])
                doc.add_text("filial", tags["branch"])
            if "phone" in tags:
                self._legg_til_telefonummer(doc, tags["phone"])
            elif "contact:phone" in tags:
                self._legg_til_telefonummer(doc, tags["contact:phone"])
            nace_kode = self._få_nace_kode(tags)
            if nace_kode:
                doc.add_text("nace_kode", nace_kode)
            if "ref:NO:orgnr" in tags:
                try:
                    orgnummer = int(tags["ref:NO:orgnr"].replace(" ", ""))
                except ValueError:
                    pass
                else:
                    doc.add_integer("orgnummmer", orgnummer)

        if self._er_annet_sted(tags) and tags.get("name"):
            doc = Document()
            doc.add_text("navn", tags["name"])

        return doc


def bygg_skjema():
    return (
        tantivy.SchemaBuilder()
        .add_text_field("navn", stored=True, tokenizer_name="firmanavn")
        .add_text_field("kjede", stored=True, tokenizer_name="firmanavn")
        .add_text_field("filial", stored=True, tokenizer_name="firmanavn")
        # Bruker altid "signed integer" (i64), istedenfor "unsigned integer" (u64), p.g.a feil i tantivy bindingene.
        # Kan byttes ut når ny versjon av tantivy-py er publisert.
        # https://github.com/quickwit-oss/tantivy-py/pull/642
        .add_integer_field("kommunenummer", stored=True, indexed=True)
        .add_integer_field("telefonnummer", stored=True, indexed=True)
        .add_text_field("nace_kode", stored=True, tokenizer_name="raw")
        .add_integer_field("postnummer", stored=True, indexed=True)
        .add_integer_field("adresseid", stored=True)
        .add_integer_field("orgnummer", stored=True, indexed=True, fast=True)
        .build()
    )


def bygg_indeks(path=Path("~/work/tantivy-index/bedrift")):
    path = path.expanduser()
    path.mkdir(parents=True, exist_ok=True)
    index = tantivy.Index(bygg_skjema(), str(path), reuse=False)

    firmanavn_analyser = bygg_firmanavn_analyser()
    index.register_tokenizer("firmanavn", firmanavn_analyser)
    return index


def last_osm(osm_dato: datetime.date):
    indeks = bygg_indeks()

    adresser = pyogrio.read_dataframe(
        "zip+https://nedlasting.geonorge.no/geonorge/Basisdata/MatrikkelenAdresse/GML/Basisdata_0000_Norge_25833_MatrikkelenAdresse_GML.zip",
        columns=[
            "adresseId",
            "adressenavn",
            "nummer",
            "bokstav",
            "postnummer",
            "kommunenummer",
        ],
        layer="Vegadresse",
    )

    # with NamedTemporaryFile("w+b", suffix=".osm.pbf", delete_on_close=False) as tempfile:
    #     with httpx.Client() as client:
    #         response = client.get("https://download.geofabrik.de/europe/norway-latest.osm.pbf")
    #         tempfile.write(response.content)
    #
    #    tempfile.close()

    postnummerområder = gpd.read_parquet(
        "gs://ssb-bef-regional-data-delt-geodata-prod/regioner_data/klargjorte-data/postnummerområde_p2026-01_v1.parquet",
        to_pandas_kwargs=dict(types_mapper=pd.ArrowDtype),
    )[["flate"]]
    # Fails with columns=["post_nr", "flate"] arguments.

    with indeks.writer() as skriver:

        fil = osmium.io.File(
            f"/buckets/produkt/inndata/openstreetmap/norway_p{osm_dato:%Y-%m-%d}.osm.pbf"
        )
        StedHåndterer(adresser, postnummerområder, skriver).apply_file(
            fil,
            filters=[
                osmium.filter.KeyFilter(
                    *(tag["key"] for tag in settings.er_arbeidssted),
                    "building",
                    "landuse",
                    "man_made",
                ),
                osmium.filter.KeyFilter("name", "branch"),
                osmium.filter.GeoInterfaceFilter(),
            ],
        )

    indeks.reload()

    return indeks
