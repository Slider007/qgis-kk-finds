"""Проверки модуля без интерфейса QGIS и без сети. Запуск: tests/run_tests.sh

Ответы iNaturalist и GBIF — сохраненные образцы в tests/data (охват Адлер – Хоста).
"""

import datetime
import json
import os
import shutil
import sys
import unittest
import warnings

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from qgis.PyQt.QtCore import QCoreApplication, QSettings  # noqa: E402

PROFILE = os.path.join(HERE, "_profile")
OUT = os.path.join(HERE, "_out")
DATA = os.path.join(HERE, "data")
shutil.rmtree(PROFILE, ignore_errors=True)
shutil.rmtree(OUT, ignore_errors=True)
os.makedirs(OUT, exist_ok=True)
QSettings.setDefaultFormat(QSettings.Format.IniFormat)
QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, PROFILE)
ORG = "kk-finds-tests"
QCoreApplication.setOrganizationName(ORG)
QCoreApplication.setApplicationName(ORG)

from qgis.core import (  # noqa: E402
    QgsApplication,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsFeature,
    QgsGeometry,
    QgsPointXY,
    QgsProject,
    QgsRectangle,
    QgsVectorLayer,
)
from qgis.PyQt import sip  # noqa: E402
from qgis.PyQt.QtCore import QObject  # noqa: E402
from qgis.PyQt.QtWidgets import QMainWindow, QMenu, QToolBar  # noqa: E402

app = QgsApplication([], True, PROFILE)
if os.environ.get("QGIS_PREFIX_PATH"):
    app.setPrefixPath(os.environ["QGIS_PREFIX_PATH"], True)
app.initQgis()

for path in os.environ.get("PYTHONPATH", "").split(os.pathsep):
    plugins = os.path.join(path, "plugins")
    if os.path.isdir(os.path.join(plugins, "processing")) and plugins not in sys.path:
        sys.path.append(plugins)
import processing  # noqa: E402
from processing.core.Processing import Processing  # noqa: E402

Processing.initialize()

with warnings.catch_warnings():
    warnings.simplefilter("error", DeprecationWarning)
    import kk_finds  # noqa: E402
    from kk_finds import core  # noqa: E402
    from kk_finds.processing import finds_algorithm  # noqa: E402
    from kk_finds.processing.provider import KkFindsProvider  # noqa: E402

PROVIDER = KkFindsProvider()   # ссылку держать: иначе сборщик мусора удалит алгоритмы
QgsApplication.processingRegistry().addProvider(PROVIDER)
ALG = "kkfinds:finds"
BOOK = core.RedBook()
INAT = json.load(open(os.path.join(DATA, "inat.json"), encoding="utf-8"))
GBIF = json.load(open(os.path.join(DATA, "gbif.json"), encoding="utf-8"))


class NamesTest(unittest.TestCase):
    def test_latin_names(self):
        cases = {
            "Stratiotes aloides L. 1753": ["Stratiotes aloides"],
            "Paeonia x litvinskjae Kem.-Nath. 1961": ["Paeonia × litvinskjae"],
            "Orchis ? penzigiana A.Camus, 1928": ["Orchis × penzigiana"],
            "x Sorbocotoneaster pozdnjakovii": ["× Sorbocotoneaster pozdnjakovii"],
            "Bellevalia speciosa Woronow ex Grossh. 1925 [Bellevalia sarmatica Pall. ex Misc. 1930]":
                ["Bellevalia speciosa", "Bellevalia sarmatica"],
            "Paeonia wittmanniana Hartwiss ex Lindl. 1846 [P. abchasica Miscz. 1930; "
            "P. daurica subsp. wittmanniana (Hartwiss ex Lindl.) D.Y. Hong]":
                ["Paeonia wittmanniana", "Paeonia abchasica", "Paeonia daurica wittmanniana"],
            "Gavia аrсtica аrсtica (Linnaeus, 1758)": ["Gavia arctica arctica"],     # кириллица из ГАРАНТ
            "Cololejeunea rossettiana(C. Massal.) Schiffn. 1893": ["Cololejeunea rossettiana"],
            "Carabus (Tribax) circassicus Ganglbauer, 1886": ["Carabus circassicus"],  # подрод в скобках
            "Isoёtes lacustris (кроме популяций Республики Карелия)": ["Isoëtes lacustris"],
            "Asplenium adiantum-nigrum L. 1753": ["Asplenium adiantum-nigrum"],
            "Ophrys apifera de Candolle": ["Ophrys apifera"],                          # частица автора — не подвид
            "Campanula sarmatica Ker Gawl. 1817 subsp. Woronowii (Charadze) Ogan. 1995":  # подвид после автора
                ["Campanula sarmatica woronowii"],
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(core.latin_names(text), expected)

    def test_find(self):
        def kk(name, edition="kk2017"):
            rec = BOOK.find(name).get(edition)
            return rec and rec["lat"]
        self.assertEqual(kk("Paeonia × litvinskjae"), "Paeonia × litvinskjae")       # гибрид ×
        self.assertEqual(kk("Paeonia x litvinskjae"), "Paeonia × litvinskjae")       # гибрид x
        self.assertEqual(kk("PAEONIA LITVINSKJAE"), "Paeonia × litvinskjae")         # регистр, без знака
        self.assertEqual(kk("Paeonia abchasica"), "Paeonia wittmanniana")            # синоним
        self.assertEqual(kk("Paeonia daurica wittmanniana"), "Paeonia wittmanniana")  # синоним «P. daurica subsp.»
        self.assertEqual(kk("Paeonia caucasica (Schipcz.) Schipcz."), "Paeonia caucasica")   # с автором (GBIF)
        self.assertEqual(kk("Gavia arctica"), "Gavia arctica arctica")               # в перечне подвид
        self.assertEqual(kk("Aquila chrysaetos daphanea"), "Aquila chrysaetos")       # наблюдение до подвида
        self.assertIsNone(kk("Quercus robur"))          # у растений охраняется подвид (pedunculiflora), не вид
        self.assertEqual(kk("Zerynthia caucasica"), "Allancastria caucasica")         # название iNaturalist
        self.assertEqual(kk("Chroicocephalus genei"), "Larus genei")                  # принятое название GBIF
        self.assertIsNone(kk("Buxus sempervirens"))     # GBIF сводит B. colchica в B. sempervirens — не берем
        self.assertEqual(kk("Helleborus orientalis"), "Helleborus caucasicus")   # ручной синоним H. caucasicus (решение 2026-12-02)
        self.assertIsNone(kk("Pinus brutia"))           # подвид pityusa сведен в вид — не берем
        self.assertEqual(kk("Isoetes lacustris", "rf"), "Isoëtes lacustris")          # диакритика
        self.assertIsNone(kk("Prunus laurocerasus"))
        self.assertEqual(kk("Panthera pardus ciscaucasica", "kk2027"), "Panthera pardus ciscaucasica")  # «Pantera» в № 696
        self.assertEqual(BOOK.find("Panthera pardus")["rf"]["cat"], "1, КР, I")       # № 162: категория у подвидов
        self.assertIn("1, КР, II", BOOK.find("Acipenser ruthenus")["rf"]["cat"])     # № 162: популяции
        self.assertIn("rf", BOOK.find("Aquila chrysaetos"))
        self.assertEqual(BOOK.find(None, "", "Aquila heliaca")["kk2027"]["cat"], "3, У, III")

    def test_editions(self):
        self.assertEqual(core.edition_for(datetime.date(2026, 12, 31)), "kk2017")
        self.assertEqual(core.edition_for(datetime.date(2027, 1, 1)), "kk2027")
        for lst, low in (("kk2017", 1000), ("kk2027", 1100), ("rf", 1150)):
            self.assertGreater(len(BOOK.data[lst]), low)
            self.assertEqual({r["group"] for r in BOOK.data[lst]} - set(core.GROUP_RU), set())


class ApiTest(unittest.TestCase):
    def test_inat(self):
        recs = [core.inat_record(o) for o in INAT["results"]]
        recs = [r for r in recs if r]
        self.assertGreater(len(recs), 30)
        self.assertTrue(all(r["url"].startswith("https://www.inaturalist.org/observations/") for r in recs))
        shifted = [r for r in recs if r["obscured"]]
        self.assertGreaterEqual(len(shifted), 10)    # в образце 10 наблюдений с taxon_geoprivacy=obscured
        toad = next(r for r in recs if r["lat_name"] == "Bufo verrucosissimus")
        self.assertEqual(toad["group"], "amphibians")
        self.assertTrue(core.apply_redbook(toad, BOOK, "kk2017"))
        self.assertTrue(toad["kk_cat"])
        self.assertIsNone(core.inat_record({"id": 1, "taxon": None, "geojson": None}))

    def test_gbif(self):
        recs = [r for r in map(core.gbif_record, GBIF["results"]) if r]
        self.assertEqual(len(recs), len(GBIF["results"]))
        self.assertTrue(all(r["group"] for r in recs))
        r = core.gbif_record({"key": 7, "decimalLatitude": 43.5, "decimalLongitude": 39.9, "kingdom": "Plantae",
                              "species": "Paeonia caucasica", "coordinateUncertaintyInMeters": 5000,
                              "eventDate": "2020-05-01T10:00:00"})
        self.assertEqual((r["group"], r["date"], r["obscured"]), ("plants", "2020-05-01", True))
        self.assertTrue(core.apply_redbook(r, BOOK, "kk2027"))
        self.assertEqual(r["ru_name"], "Пион кавказский")
        self.assertIsNone(r["note"])
        r = core.gbif_record({"key": 9, "decimalLatitude": 43.5, "decimalLongitude": 39.9, "kingdom": "Animalia",
                              "class": "Aves", "species": "Chroicocephalus genei"})
        self.assertTrue(core.apply_redbook(r, BOOK, "kk2017"))
        self.assertEqual(r["note"], "в перечне: Larus genei")
        r = core.gbif_record({"key": 8, "decimalLatitude": 43.5, "decimalLongitude": 39.9, "kingdom": "Animalia",
                              "class": "Aves", "species": "Aquila heliaca", "issues": ["ZERO_COORDINATE"]})
        self.assertEqual((r["group"], r["obscured"]), ("birds", True))
        # «точность увеличена до 81 м» (GBIF 3955268848) — точка точная; сокрытие без точности — сдвинута
        base = {"key": 9, "decimalLatitude": 43.5, "decimalLongitude": 39.9, "kingdom": "Plantae",
                "species": "Pterocarya fraxinifolia",
                "informationWithheld": "Coordinate uncertainty increased to 81m for this occurrence"}
        self.assertFalse(core.gbif_record(dict(base, coordinateUncertaintyInMeters=81.0))["obscured"])
        self.assertTrue(core.gbif_record(base)["obscured"])


def fake_get(self, url, feedback, pause=0.0):
    """Сеть подменена образцами: первая страница — данные, дальше пусто."""
    if "inaturalist" in url:
        return INAT if "id_above=0" in url else {"total_results": len(INAT["results"]), "results": []}
    return dict(GBIF, endOfRecords=True)


def areas_layer(lon, lat, half=100):
    """Квадратный участок № 7 со стороной 2·half м вокруг точки (СК UTM 37N)."""
    crs = QgsCoordinateReferenceSystem("EPSG:32637")
    tr = QgsCoordinateTransform(QgsCoordinateReferenceSystem("EPSG:4326"), crs, QgsProject.instance())
    p = tr.transform(QgsPointXY(lon, lat))
    lyr = QgsVectorLayer("Polygon?crs=EPSG:32637&field=uch:string", "Участки", "memory")
    f = QgsFeature(lyr.fields())
    f.setGeometry(QgsGeometry.fromRect(QgsRectangle(p.x() - half, p.y() - half, p.x() + half, p.y() + half)))
    f["uch"] = "7"
    lyr.dataProvider().addFeatures([f])
    return lyr


class AlgorithmTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.real_get = finds_algorithm.FindsAlgorithm._get
        finds_algorithm.FindsAlgorithm._get = fake_get
        toad = next(o for o in INAT["results"] if o["taxon"]["name"] == "Bufo verrucosissimus")
        cls.toad = toad
        cls.areas = areas_layer(*toad["geojson"]["coordinates"])

    @classmethod
    def tearDownClass(cls):
        finds_algorithm.FindsAlgorithm._get = cls.real_get

    def run_alg(self, **kw):
        params = {"AREAS": self.areas, "UCH_FIELD": "uch", "BUFFER": 1000, "INAT": True, "GBIF": True,
                  "PLANTS": True, "RED_PLANTS": True, "ANIMALS": True, "RED_ANIMALS": True, "EDITION": 1,
                  "OUTPUT": "memory:", "RANGES": "memory:", "GRID": None}
        params.update(kw)
        return processing.run(ALG, params)

    def test_red_only(self):
        res = self.run_alg()
        lyr = res["OUTPUT"]
        self.assertEqual([f.name() for f in lyr.fields()], [n for n, *_ in finds_algorithm.FIND_FIELDS])
        feats = list(lyr.getFeatures())
        self.assertTrue(feats)
        self.assertTrue(all(f["kk_cat"] or f["rf_cat"] for f in feats))    # только виды перечней
        toad = [f for f in feats if f["id"] == str(self.toad["id"])]
        self.assertEqual(len(toad), 1)
        self.assertEqual((toad[0]["uch"], toad[0]["dist_m"]), ("7", 0))
        self.assertEqual(toad[0]["ru_name"], "Жаба колхидская")
        self.assertTrue(all(f["dist_m"] <= 1000 for f in feats))
        ranges = res["RANGES"]
        self.assertGreater(ranges.featureCount(), 0)                      # участок в Адлере — ареалы есть
        self.assertTrue(any(f["uch"] == "7" for f in ranges.getFeatures()))

    def test_all_and_groups(self):
        everything = self.run_alg(RED_PLANTS=False, RED_ANIMALS=False, BUFFER=100000)["OUTPUT"]
        red = self.run_alg(BUFFER=100000)["OUTPUT"]
        self.assertGreater(everything.featureCount(), red.featureCount())
        plants = self.run_alg(ANIMALS=False, RED_PLANTS=False, BUFFER=100000)["OUTPUT"]
        self.assertTrue(plants.featureCount())
        self.assertEqual({f["group"] for f in plants.getFeatures()} - {"plants", "fungi"}, set())
        gbif_only = self.run_alg(INAT=False, RED_PLANTS=False, RED_ANIMALS=False, BUFFER=100000)["OUTPUT"]
        self.assertEqual({f["source"] for f in gbif_only.getFeatures()}, {"GBIF"})

    def test_extent_mode_and_errors(self):
        res = self.run_alg(AREAS=None, EXTENT="39.87,40.03,43.42,43.56 [EPSG:4326]", RED_PLANTS=False,
                           RED_ANIMALS=False)
        self.assertGreater(res["OUTPUT"].featureCount(), 30)
        self.assertTrue(all(not f["uch"] and not f["dist_m"] for f in res["OUTPUT"].getFeatures()))   # без участков
        from qgis.core import QgsProcessingException
        with self.assertRaises(QgsProcessingException):
            self.run_alg(AREAS=None)
        with self.assertRaises(QgsProcessingException):
            self.run_alg(PLANTS=False, ANIMALS=False)

    def test_style_saved_to_gpkg(self):
        path = os.path.join(OUT, "находки.gpkg")
        self.run_alg(OUTPUT=path, RANGES="memory:", RED_PLANTS=False, RED_ANIMALS=False)
        lyr = QgsVectorLayer(path, "Находки", "ogr")
        self.assertTrue(lyr.isValid())
        finds_algorithm.StylePostProcessor().postProcessLayer(lyr, None, None)
        self.assertEqual(lyr.renderer().classAttribute(), "group")
        self.assertTrue(lyr.labelsEnabled())
        reopened = QgsVectorLayer(path, "Находки", "ogr")
        self.assertEqual(reopened.renderer().classAttribute(), "group")      # стиль из GeoPackage

    def test_long_range_names_written(self):
        """Длинные названия и статусы ареалов КК (до 390 знаков) пишутся целиком: в QGIS 4 поле с длиной их отбрасывало."""
        for dest in ("memory:", os.path.join(OUT, "ареалы.gpkg")):
            res = self.run_alg(RANGES=dest)
            lyr = res["RANGES"] if not isinstance(res["RANGES"], str) else QgsVectorLayer(res["RANGES"], "r", "ogr")
            longest = max(len(f["kk2017"] or "") for f in lyr.getFeatures())
            self.assertGreater(longest, 30, dest)

    def test_ranges_grid(self):
        """Сводка: ровная сетка у участков, в клетке — виды, чьи ареалы ее покрывают."""
        res = self.run_alg(GRID="memory:")
        ranges, grid = res["RANGES"], res["GRID"]
        self.assertGreater(grid.featureCount(), 0)
        rs = [(f.geometry(), f["ru_name"] or f["lat_name"]) for f in ranges.getFeatures()]
        for f in grid.getFeatures():
            inner = f.geometry().buffer(-1e-9, 2)   # без касаний по краю
            expect = {nm for g, nm in rs if g.intersects(inner)}
            self.assertEqual(f["species"], len(expect))
            self.assertEqual(f["species"], f["plants"] + f["animals"])
            self.assertLessEqual(f["found"], f["species"])
            self.assertEqual(len(f["names"].split("; ")), f["species"])
        finds_algorithm.StylePostProcessor(grid=True).postProcessLayer(grid, None, None)
        self.assertEqual(grid.renderer().classAttribute(), "species")
        rngs = grid.renderer().ranges()
        self.assertTrue(rngs)
        lo = min(f["species"] for f in grid.getFeatures())
        hi = max(f["species"] for f in grid.getFeatures())
        self.assertAlmostEqual(rngs[0].lowerValue(), lo)    # классы по фактическому разбросу
        self.assertAlmostEqual(rngs[-1].upperValue(), hi)

    def test_ranges_style_colors(self):
        """Ареалы — зеленые/оранжевые контуры без заливки (#rrggbbaa Qt читал как #aarrggbb, заливка копилась)."""
        lyr = QgsVectorLayer("Polygon?crs=EPSG:4326&field=kind:string", "a", "memory")
        finds_algorithm.StylePostProcessor(ranges=True).postProcessLayer(lyr, None, None)
        from qgis.PyQt.QtCore import Qt
        cats = lyr.renderer().categories()   # держать: символы живут в копиях категорий
        layers = {c.value(): c.symbol().symbolLayer(0) for c in cats}
        self.assertEqual(layers["plants"].strokeColor().getRgb(), (46, 139, 87, 255))
        self.assertEqual(layers["animals"].strokeColor().getRgb(), (230, 126, 34, 255))
        self.assertTrue(all(sl.brushStyle() == Qt.BrushStyle.NoBrush for sl in layers.values()))

    def test_ranges_file_read_only(self):
        """Файл ареалов модуля открывается только на чтение: GDAL из 3.40 иначе пишет в него при закрытии."""
        opened = []
        real = finds_algorithm.QgsVectorLayer

        def spy(*args):
            opened.append(args)
            return real(*args)

        spy.LayerOptions = real.LayerOptions
        finds_algorithm.QgsVectorLayer = spy
        try:
            self.run_alg()
        finally:
            finds_algorithm.QgsVectorLayer = real
        ranges = [a for a in opened if "ranges.gpkg" in a[0]]
        self.assertEqual(len(ranges), 1)
        self.assertTrue(len(ranges[0]) > 3 and ranges[0][3].forceReadOnly)

    def test_null_uch_number(self):
        """Пустой номер участка (NULL в 3.40) — номер объекта, а не текст «NULL»."""
        lyr = areas_layer(*self.toad["geojson"]["coordinates"])
        from qgis.core import NULL
        lyr.dataProvider().changeAttributeValues({next(lyr.getFeatures()).id(): {0: NULL}})   # в 3.40 — QVariant
        fid = next(lyr.getFeatures()).id()
        feats = list(self.run_alg(AREAS=lyr)["OUTPUT"].getFeatures())
        self.assertTrue(feats)
        self.assertEqual({f["uch"] for f in feats}, {str(fid)})

    def test_ellipsoid_none(self):
        """Эллипсоид проекта «NONE» и участки в градусах — расстояния все равно в метрах."""
        from qgis.core import QgsProcessingContext
        lon, lat = self.toad["geojson"]["coordinates"]
        lyr = QgsVectorLayer("Polygon?crs=EPSG:4326&field=uch:string", "Участки", "memory")
        f = QgsFeature(lyr.fields())
        f.setGeometry(QgsGeometry.fromRect(QgsRectangle(lon - 0.001, lat - 0.001, lon + 0.001, lat + 0.001)))
        f["uch"] = "7"
        lyr.dataProvider().addFeatures([f])
        ctx = QgsProcessingContext()
        ctx.setProject(QgsProject.instance())
        ctx.setEllipsoid("NONE")
        params = {"AREAS": lyr, "UCH_FIELD": "uch", "BUFFER": 100000, "INAT": True, "GBIF": True, "PLANTS": True,
                  "RED_PLANTS": True, "ANIMALS": True, "RED_ANIMALS": True, "EDITION": 1,
                  "OUTPUT": "memory:", "RANGES": "memory:"}
        dists = [f["dist_m"] for f in processing.run(ALG, params, context=ctx)["OUTPUT"].getFeatures()]
        self.assertGreater(max(dists), 1000)       # в градусах все были бы меньше 1

    def test_layer_names_and_order(self):
        """В проекте — «Находки» над «Ареалами», даже при выводе в файл."""
        from qgis.core import QgsProcessingContext
        ctx = QgsProcessingContext()
        ctx.setProject(QgsProject.instance())
        out = os.path.join(OUT, "finds.gpkg")
        params = {"AREAS": self.areas, "UCH_FIELD": "uch", "BUFFER": 1000, "INAT": True, "GBIF": True,
                  "PLANTS": True, "RED_PLANTS": True, "ANIMALS": True, "RED_ANIMALS": True, "EDITION": 1,
                  "OUTPUT": out, "RANGES": os.path.join(OUT, "ranges.gpkg")}
        alg = QgsApplication.processingRegistry().createAlgorithmById(ALG)
        params = {k: v for k, v in params.items()}
        for name in ("OUTPUT", "RANGES"):
            from qgis.core import QgsProcessingOutputLayerDefinition
            d = QgsProcessingOutputLayerDefinition(params[name], QgsProject.instance())
            params[name] = d
        res = processing.run(alg, params, context=ctx)
        det = ctx.layersToLoadOnCompletion()
        self.assertEqual(det[res["OUTPUT"]].name, "Находки")
        self.assertEqual(det[res["RANGES"]].name, "Ареалы видов Красной книги КК")
        self.assertTrue(det[res["OUTPUT"]].forceName)
        self.assertGreater(det[res["OUTPUT"]].layerSortKey, det[res["RANGES"]].layerSortKey)


    def test_nearest_by_shape_not_bbox(self):
        """Ближайший участок — по контуру: рамки длинных косых участков не заслоняют настоящего соседа."""
        lon, lat = self.toad["geojson"]["coordinates"]
        tr = QgsCoordinateTransform(QgsCoordinateReferenceSystem("EPSG:4326"),
                                    QgsCoordinateReferenceSystem("EPSG:32637"), QgsProject.instance())
        p = tr.transform(QgsPointXY(lon, lat))
        lyr = QgsVectorLayer("Polygon?crs=EPSG:32637&field=uch:string", "Участки", "memory")
        feats = []
        for o in (3000, -3000, 3500, -3500, 4000, -4000):   # рамки накрывают точку, сами полосы — за 2 км и дальше
            f = QgsFeature(lyr.fields())
            f.setGeometry(QgsGeometry.fromWkt("POLYGON(({0} {1},{2} {3},{4} {5},{6} {7},{0} {1}))".format(
                p.x() - 5000, p.y() - 5000 + o, p.x() + 5000, p.y() + 5000 + o,
                p.x() + 5000, p.y() + 5000 + o + 10, p.x() - 5000, p.y() - 5000 + o + 10)))
            f["uch"] = "полоса %d" % o
            feats.append(f)
        f = QgsFeature(lyr.fields())
        f.setGeometry(QgsGeometry.fromRect(QgsRectangle(p.x() + 50, p.y() - 25, p.x() + 100, p.y() + 25)))
        f["uch"] = "рядом"
        feats.append(f)
        lyr.dataProvider().addFeatures(feats)
        out = self.run_alg(AREAS=lyr, RANGES=None)["OUTPUT"]
        toad = [x for x in out.getFeatures() if x["id"] == str(self.toad["id"])][0]
        self.assertEqual((toad["uch"], toad["dist_m"]), ("рядом", 50))

    def test_inat_without_captive(self):
        urls = []
        alg = finds_algorithm.FindsAlgorithm()
        alg._get = lambda url, feedback, pause=0.0: urls.append(url)
        alg._inat(QgsRectangle(39, 43, 40, 44), ["plants"], NetTest.Feedback())
        self.assertIn("captive=false", urls[0])

    def test_empty_selection_message(self):
        from qgis.core import QgsProcessingException, QgsProcessingFeatureSourceDefinition
        lyr = areas_layer(39.95, 43.5)
        QgsProject.instance().addMapLayer(lyr)
        try:
            lyr.removeSelection()
            with self.assertRaises(QgsProcessingException) as cm:
                self.run_alg(AREAS=QgsProcessingFeatureSourceDefinition(lyr.id(), True))
            self.assertIn("выделено", str(cm.exception))
        finally:
            QgsProject.instance().removeMapLayer(lyr.id())


class NetTest(unittest.TestCase):
    """Сеть без интернета: лимит GBIF, страница вместо данных."""

    class Feedback:
        def __init__(self):
            self.errors = []

        def isCanceled(self):
            return False

        def setProgress(self, p):
            pass

        def pushInfo(self, m):
            pass

        def reportError(self, m, fatal=False):
            self.errors.append(m)

    def test_gbif_offset_limit(self):
        """GBIF отклоняет offset + limit > 100 000: последняя страница короче, предупреждение есть."""
        urls = []

        def get(url, feedback, pause=0.0):
            urls.append(url)
            return {"count": 250000, "results": [], "endOfRecords": False}

        alg = finds_algorithm.FindsAlgorithm()
        alg._get = get
        fb = self.Feedback()
        alg._gbif(QgsRectangle(39, 43, 40, 44), ["plants"], False, fb)
        from urllib.parse import parse_qs, urlparse
        last = parse_qs(urlparse(urls[-1]).query)
        self.assertLessEqual(int(last["offset"][0]) + int(last["limit"][0]), 100000)
        self.assertEqual(len(fb.errors), 1)

    def test_gbif_no_warning_when_complete(self):
        alg = finds_algorithm.FindsAlgorithm()
        alg._get = lambda url, feedback, pause=0.0: {"count": 5, "results": [], "endOfRecords": True}
        fb = self.Feedback()
        alg._gbif(QgsRectangle(39, 43, 40, 44), ["plants"], False, fb)
        self.assertEqual(fb.errors, [])

    def test_network_error_retried(self):
        """Обрыв связи (кода HTTP нет) повторяется, а не обрывает всю загрузку."""
        calls = []

        class Reply:
            def attribute(self, a):
                return None

            def content(self):
                return b'{"ok": 1}'

        class Net:
            def get(self, req, force, feedback):
                calls.append(1)
                return (finds_algorithm.QgsBlockingNetworkRequest.ErrorCode.NetworkError if len(calls) == 1
                        else finds_algorithm.QgsBlockingNetworkRequest.ErrorCode.NoError)

            def reply(self):
                return Reply()

            def errorMessage(self):
                return "timeout"

        class Clock:   # без настоящих 5 с ожидания
            t = 0.0

            def monotonic(self):
                Clock.t += 10
                return Clock.t

            def sleep(self, s):
                pass

        real_net, real_time = finds_algorithm.QgsBlockingNetworkRequest, finds_algorithm.time
        Net.ErrorCode = real_net.ErrorCode
        finds_algorithm.QgsBlockingNetworkRequest, finds_algorithm.time = Net, Clock()
        try:
            alg = finds_algorithm.FindsAlgorithm()
            alg._last = 0.0
            from qgis.core import QgsProcessingFeedback
            self.assertEqual(alg._get("https://api.gbif.org/x", QgsProcessingFeedback()), {"ok": 1})
        finally:
            finds_algorithm.QgsBlockingNetworkRequest, finds_algorithm.time = real_net, real_time
        self.assertEqual(len(calls), 2)

    def test_ranges_token_not_in_errors(self):
        """Сбой сайта Красной книги после получения токена — токена нет в тексте ошибки и трассировке."""
        import io
        import traceback
        import urllib.error
        sys.path.insert(0, os.path.join(os.path.dirname(HERE), "tools"))
        import build_ranges
        token = "SECRET-TOKEN-123"

        def urlopen(req, timeout=0):
            if "authenticateGuest" in req.full_url:
                return io.BytesIO(json.dumps({"token": token}).encode())
            raise urllib.error.HTTPError(req.full_url, 500, "Server Error", {}, io.BytesIO(b"fail"))

        real = build_ranges.urllib.request.urlopen
        build_ranges.urllib.request.urlopen = urlopen
        os.environ.pop("RB_SSH", None)
        try:
            with self.assertRaises(urllib.error.HTTPError) as cm:
                build_ranges.call("/v1/DataApi/x/data/", {})
            text = str(cm.exception) + "".join(traceback.format_exception(type(cm.exception), cm.exception, cm.exception.__traceback__))
        finally:
            build_ranges.urllib.request.urlopen = real
        self.assertNotIn(token, text)

    def test_page_instead_of_json(self):
        """Страница-заглушка вместо JSON — понятная ошибка, а не трассировка."""
        from qgis.core import QgsProcessingException, QgsProcessingFeedback
        page = os.path.join(OUT, "stub.html")
        with open(page, "w") as fh:
            fh.write("<html>Сервис недоступен</html>")
        alg = finds_algorithm.FindsAlgorithm()
        alg._last = 0.0
        with self.assertRaises(QgsProcessingException) as cm:
            alg._get("file://" + page, QgsProcessingFeedback())
        self.assertIn("страницей", str(cm.exception))


class Bar:
    def __init__(self):
        self.messages = []

    def pushMessage(self, *a, **k):
        self.messages.append(a)


class Iface(QObject):
    def __init__(self):
        super().__init__()
        self.window = QMainWindow()
        self.menu = []
        self.plugin_menu = QMenu("Модули")
        self.layer = None

    def mainWindow(self): return self.window
    def messageBar(self): return Bar()
    def activeLayer(self): return self.layer
    def addToolBar(self, name):
        bar = QToolBar(name)
        self.window.addToolBar(bar)
        sip.transferback(bar)
        return bar
    def pluginMenu(self): return self.plugin_menu
    def addPluginToMenu(self, m, a): self.menu.append((m, a.text()))
    def removePluginMenu(self, m, a): self.menu.remove((m, a.text()))


class PluginTest(unittest.TestCase):
    def test_button(self):
        iface = Iface()
        plugin = kk_finds.classFactory(iface)
        plugin.initProcessing()   # провайдер уже есть (PROVIDER) — второй отвергается
        plugin.initGui()
        self.assertEqual(len(iface.menu), 1)
        calls = []
        real = processing.execAlgorithmDialog
        processing.execAlgorithmDialog = lambda alg, params: calls.append((alg, params))
        try:
            iface.layer = areas_layer(39.95, 43.5)
            plugin.run()
        finally:
            processing.execAlgorithmDialog = real
        self.assertEqual(calls, [(ALG, {"AREAS": iface.layer.id(), "UCH_FIELD": "uch"})])   # поле подставлено
        plugin.unload()
        self.assertEqual(iface.menu, [])


if __name__ == "__main__":
    result = unittest.main(exit=False, verbosity=2).result
    app.exitQgis()
    sys.exit(0 if result.wasSuccessful() else 1)
