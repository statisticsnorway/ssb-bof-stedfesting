import shapely
import shapely.ops
import tantivy
from tantivy.tantivy import Document
import osmium
import osmium.osm
import geopandas as gpd
import osmium
import osmium.io
import osmium.osm
import osmium.filter
import pyogrio
from pyproj import Transformer, CRS
import numpy as np

from stedfesting.innlasting_gatadresse import gatenavn_analyser


class StedHåndterer(osmium.SimpleHandler):
    def __init__(self, adresser: gpd.GeoDataFrame, skriver: tantivy.IndexWriter):
        self.adresser = gpd.GeoDataFrame(
            {
                "postnummer": adresser["postnummer"],
                "gatenavn": adresser["adressenavn"].map(
                    lambda gatenavn: " ".join(gatenavn_analyser.analyze(gatenavn))
                ),
                "husnummerbokstav": adresser["nummer"].str.cat(
                    adresser["bokstav"].upper()
                ),
                "kommunenummer": adresser["kommunenummer"],
            },
            index=adresser["adresseid"],
            geometry=adresser.geometry,
        )
        self.skriver = skriver
        wgs_proj = CRS.from_espg(4326)
        self.projektorer = Transformer.from_crs(wgs_proj, adresser.crs).transform
        super().__init__()

    def node(self, n: osmium.osm.Node):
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

    def way(self, _):
        pass

    def relation(self, _):
        pass

    def area(self, a: osmium.osm.Area):
        doc = self._dokument(a.tags)
        if not doc:
            return

        osmid = f"{'w' if a.from_way() else 'r'}/{a.orig_id}"
        doc.add_text("openstreetmapid", text=osmid)
        self.skriver.add_document(doc)

    def changeset(self, _):
        pass

    def _legg_til_adresse_id(self, doc: Document, tags: osmium.osm.TagList) -> bool:
        adresse_felt = "addr:postcode", "addr:street", "addr:housenumber"
        if not all(felt in tags for felt in adresse_felt):
            return False

        maske = (
            (self.adresser["postnummer"] == tags["addr:postcode"])
            & (self.adresser["gatenavn"] == " ".join(gatenavn_analyser.analyze(tags["addr:street"])))
            & (self.adresser["husnummerbokstav"] == tags["addr:housenumber"])
        )

        addresse_df = self.adresser[maske]
        try:
            addresseid = addresse_df.loc[maske].index.item()
        except ValueError:
            return False
        kommunenummer = addresse_df.at[addresseid, "kommune"]

        doc.add_integer("addresseid", addresseid)
        doc.add_integer("kommunenummer", kommunenummer)
        return True

    def _legg_til_nærmeste_adresse(self, doc: Document, geom: shapely.Point):
        radnummer = self.adresser.geometry.sindex.nearest(geom, return_all=False)
        addresseid = self.adresser.index[radnummer].item()
        kommunenummer = self.adresser.at[addresseid, "kommune"]

        doc.add_integer("addresseid", addresseid)
        doc.add_integer("kommunenummer", kommunenummer)

    @staticmethod
    def _telefonnummer_til_int(telefonnummer: str):
        tall = int("".join(filter(lambda s: s.isdigit(), telefonnummer)))

        if not (telefonnummer.startswith("+") or telefonnummer.startswith("00")):
            tall += 47 * 10 ** int((np.floor(np.log10(tall)) + 1))

        return tall

    def _dokument(self, tags: osmium.osm.TagList) -> Document | None:
        doc = None
        if any(
            (
                tags.get("amenity")
                in (
                    "fuel",
                    "bank",
                    "cafe",
                    "fast_food",
                    "restaurant",
                    "kindergarden",
                    "school",
                    "college",
                    "university",
                    "cinema",
                ),
                tags.get("shop")
                in (
                    "mall",
                    "department_store",
                    "alcohol",
                    "convenience",
                    "supermarket",
                    "variety_store",
                    "doityourself",
                    "interior_decoration",
                    "kitchen",
                    "florist",
                    "books",
                    "trade",
                    "chemist",
                    "hairdresser",
                    "sports",
                    "electronics",
                    "hardware",
                    "furniture",
                    "agrarian",
                    "garden_centre",
                    "tiles",
                    "optician",
                ),
                tags.get("leisure") in ("fitness_centre", "stadium"),
                tags.get("healthcare") in ("doctor", "pharmacy", "dentist"),
                tags.get("craft") in ("plumber", "electrician"),
                tags.get("tourism") in ("wilderness_hut",),
            )
        ) and any(tag in tags for tag in ("name", "branch")):
            doc = Document()
            if "name" in tags:
                doc.add_text("navn", tags["name"])
            if "branch" in tags and "brand" in tags:
                doc.add_text("kjede", tags["brand"])
                doc.add_text("filial", tags["branch"])
            if "phone" in tags:
                doc.add_integer(
                    "telefonnnummer", self._telefonnummer_til_int(tags["phone"])
                )
            elif "contact:phone" in tags:
                doc.add_integer(
                    "telefonnnummer", self._telefonnummer_til_int(tags["contact:phone"])
                )

        if any(
            (
                tags.get("building") in ("retail",),
                tags.get("landuse") in ("industrial", "commercial"),
                tags.get("man_made") == "pier",
            )
        ) and tags.get("name"):
            doc = Document()
            doc.add_text("navn", tags["name"])

        return doc


def bygg_skjema():
    return (
        tantivy.SchemaBuilder()
        .add_text_field("navn", stored=True, tokenizer_name="default")
        .add_text_field("kjede", stored=True, tokenizer_name="default")
        .add_text_field("filial", stored=True, tokenizer_name="default")
        .add_integer_field("kommunenummer", stored=True)
        .add_integer_field("telefonnnummer", stored=True)
        .add_text_field("wikidata", stored=True, tokenizer_name="raw")
        .add_text_field("openstreetmapid", stored=True, tokenizer_name="raw")
        .add_integer_field("adresseid", stored=True)
        .build()
    )


def bygg_indeks():
    return tantivy.Index(bygg_skjema())


def last_adresser():
    indeks = bygg_indeks()
    skriver = indeks.writer()
    adresser = pyogrio.read_dataframe(
        "zip+https://nedlasting.geonorge.no/geonorge/Basisdata/MatrikkelenAdresse/GML/Basisdata_0000_Norge_25833_MatrikkelenAdresse_GML.zip"
        columns=["adresseId", "adressenavn", "nummer", "bokstav", "postnummer", "kommunenummer"]
    )

    fil = osmium.io.File("https://download.geofabrik.de/europe/norway-latest.osm.pbf")
    StedHåndterer(adresser, skriver).apply_file(
        fil,
        filters=[
            osmium.filter.KeyFilter(
                "amenity",
                "shop",
                "office",
                "craft",
                "building",
                "man_made",
                "tourism",
                "leisure",
                "landuse",
            ),
            osmium.filter.KeyFilter("name", "branch"),
        ],
    )

    skriver.commit()
    skriver.wait_merging_threads()
