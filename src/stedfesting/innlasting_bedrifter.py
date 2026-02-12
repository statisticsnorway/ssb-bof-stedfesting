import re
from typing import ClassVar, Self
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
import httpx
import pyogrio
from tempfile312 import NamedTemporaryFile
from pyproj import Transformer, CRS
import numpy as np


from config.config import settings
from stedfesting.innlasting_gatadresse import enkel_analyser


class StedHåndterer(osmium.SimpleHandler):
    NACE_CODE_MAPPING: ClassVar[dict[osmium.osm.Tag, str]] = {
        osmium.osm.Tag(tag["key"], tag["value"]): item["nace"]
        for item in settings.osm2nacekode
        for tag in item.get("tags", [])
    }

    def __init__(self: Self, adresser: gpd.GeoDataFrame, skriver: tantivy.IndexWriter):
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
        wgs_proj = CRS.from_epsg(4326)
        self.projektorer = Transformer.from_crs(wgs_proj, adresser.crs).transform
        super().__init__()

    def node(self: Self, n: osmium.osm.Node):
        doc = self._dokument(n.tags)
        if not doc:
            return

        osmid = f"n/{n.id}"
        doc.add_text("openstreetmapid", osmid)
        har_adresse = self._legg_til_adresse_id(doc, n.tags)
        if not har_adresse:
            plassering = shapely.Point(n.location.lat, n.location.lon)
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

        osmid = f"{'w' if a.from_way() else 'r'}/{a.orig_id}"
        doc.add_text("openstreetmapid", text=osmid)
        self.skriver.add_document(doc)

    def changeset(self: Self, _):
        pass

    def _legg_til_adresse_id(self: Self, doc: Document, tags: osmium.osm.TagList) -> bool:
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

        doc.add_unsigned("adresseid", adresseid)
        doc.add_unsigned("postnummer", int(postnummer))
        doc.add_unsigned("kommunenummer", int(kommunenummer))
        return True

    def _legg_til_nærmeste_adresse(self: Self, doc: Document, geom: shapely.Point):
        radnummer = self.adresser.geometry.sindex.nearest(geom, return_all=False)[0, 0]
        adresseid = self.adresser.index[radnummer].item()
        kommunenummer = self.adresser.at[adresseid, "kommunenummer"]
        postnummer = self.adresser.at[adresseid, "postnummer"]

        doc.add_unsigned("adresseid", adresseid)
        doc.add_unsigned("postnummer", int(postnummer))
        doc.add_unsigned("kommunenummer", int(kommunenummer))

    def _legg_til_telefonummer(self, doc: Document, telefonnummer: str):
        split = re.split(r"[,;]", telefonnummer)
        for t in split:
            doc.add_unsigned("telefonnummer",self._telefonnummer_til_int64(t))

    @staticmethod
    def _telefonnummer_til_int64(telefonnummer: str) -> int:
        
        tall = int("".join(filter(lambda s: s.isdigit(), telefonnummer)))

        if not telefonnummer.startswith(("+", "(+", "0")):
            tall += 47 * 10 ** int((np.floor(np.log10(tall)) + 1))

        tall %= 2**64

        return tall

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

    @staticmethod
    def _få_nace_code(tags: osmium.osm.TagList) -> str | None:
        nace_code = None

        for tag in tags:
            try:
                nace_code = self.NACE_CODE_MAPPING[tag]
            except KeyError:
                continue
            else:
                break

        return nace_code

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
            nace_code = self._få_nace_code(tags)
            if nace_code:
                doc.add_text("nace_kode", nace_code)

        if self._er_annet_sted(tags) and tags.get("name"):
            doc = Document()
            doc.add_text("navn", tags["name"])

        return doc


def bygg_skjema():
    return (
        tantivy.SchemaBuilder()
        .add_text_field("navn", stored=True, tokenizer_name="default")
        .add_text_field("kjede", stored=True, tokenizer_name="default")
        .add_text_field("filial", stored=True, tokenizer_name="default")
        .add_unsigned_field("kommunenummer", stored=True)
        .add_unsigned_field("telefonnnummer", stored=True)
        # .add_text_field("wikidata", stored=True, tokenizer_name="raw")
        .add_text_field("nace_kode", stored=True, tokenizer_name="raw")
        .add_text_field("openstreetmapid", stored=True, tokenizer_name="raw")
        .add_unsigned_field("postnummer", stored=True)
        .add_unsigned_field("adresseid", stored=True)
        .build()
    )


def bygg_indeks():
    return tantivy.Index(bygg_skjema())


def last_osm():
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

    with indeks.writer() as skriver:

        fil = osmium.io.File(
            "/buckets/produkt/inndata/openstreetmap/norway-260208.osm.pbf"
        )
        StedHåndterer(adresser, skriver).apply_file(
            fil,
            filters=[
                osmium.filter.KeyFilter(
                    *(tag["key"] for tag in settings.er_arbeidssted),
                    "building",
                    "landuse",
                    "man_made",
                ),
                osmium.filter.KeyFilter("name", "branch"),
            ],
        )

    indeks.reload()

    return indeks


# %%
indeks = last_osm()
