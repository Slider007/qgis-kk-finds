import json
import math
import os
import time
from urllib.parse import urlencode

from qgis.core import (
    NULL,
    Qgis,
    QgsBlockingNetworkRequest,
    QgsCategorizedSymbolRenderer,
    QgsClassificationJenks,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsDistanceArea,
    QgsFeature,
    QgsFeatureRequest,
    QgsFeatureSink,
    QgsField,
    QgsFields,
    QgsFillSymbol,
    QgsGeometry,
    QgsGradientColorRamp,
    QgsGraduatedSymbolRenderer,
    QgsMarkerSymbol,
    QgsPalLayerSettings,
    QgsPointXY,
    QgsProcessingAlgorithm,
    QgsProcessingException,
    QgsProcessingLayerPostProcessorInterface,
    QgsProcessingParameterBoolean,
    QgsProcessingParameterEnum,
    QgsProcessingParameterExtent,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterFeatureSource,
    QgsProcessingParameterField,
    QgsProcessingParameterNumber,
    QgsProperty,
    QgsRectangle,
    QgsRendererCategory,
    QgsSpatialIndex,
    QgsSymbol,
    QgsTextFormat,
    QgsVectorLayer,
    QgsVectorLayerSimpleLabeling,
)
from qgis.PyQt.QtGui import QColor
from qgis.PyQt.QtCore import QCoreApplication, QMetaType, QUrl
from qgis.PyQt.QtNetwork import QNetworkRequest

from .. import core

PLUGIN_DIR = os.path.dirname(os.path.dirname(__file__))
WGS84 = QgsCoordinateReferenceSystem("EPSG:4326")
USER_AGENT = b"AltanEco-QGIS-kk_finds/1.0 (+https://github.com/Slider007/qgis-kk-finds)"
INAT = "https://api.inaturalist.org/v1/observations"
GBIF = "https://api.gbif.org/v1/occurrence/search"
INAT_TAXA = {"plants": "47126,47170", "animals": "1"}      # Plantae, Fungi; Animalia
GBIF_KINGDOMS = {"plants": ["6", "5"], "animals": ["1"]}  # Plantae, Fungi; Animalia
GBIF_MAX = 100000                                           # дальше GBIF не листает

# группа: (форма значка, цвет)
STYLE = {"plants": ("circle", "#2e8b57"), "fungi": ("circle", "#a0522d"), "birds": ("triangle", "#1f77b4"),
         "mammals": ("square", "#d62728"), "reptiles": ("diamond", "#8c8c00"), "amphibians": ("diamond", "#17becf"),
         "fish": ("pentagon", "#003f88"), "insects": ("star", "#ff7f0e"), "invertebrates": ("cross_fill", "#9467bd")}


def _fields(spec):
    # у строк длина 0 — без ограничения: латинские названия с синонимами в ареалах КК до 390 знаков
    fields = QgsFields()
    for name, typ, length, prec in spec:
        f = QgsField(name, typ)
        if length:
            f.setLength(length)
        if prec is not None:
            f.setPrecision(prec)
        fields.append(f)
    return fields


T = QMetaType.Type
FIND_FIELDS = [("source", T.QString, 0, None), ("id", T.QString, 0, None), ("lat_name", T.QString, 0, None),
               ("ru_name", T.QString, 0, None), ("group", T.QString, 0, None), ("kk_cat", T.QString, 0, None),
               ("rf_cat", T.QString, 0, None), ("date", T.QString, 0, None), ("acc_m", T.Double, 12, 0),
               ("obscured", T.Bool, 0, None), ("uch", T.QString, 0, None), ("dist_m", T.Double, 12, 0),
               ("note", T.QString, 0, None), ("url", T.QString, 0, None)]
RANGE_FIELDS = [("kind", T.QString, 0, None), ("n", T.QString, 0, None), ("lat_name", T.QString, 0, None),
                ("ru_name", T.QString, 0, None), ("taxon_class", T.QString, 0, None),
                ("kk2017", T.QString, 0, None), ("kk_cat", T.QString, 0, None), ("rf_cat", T.QString, 0, None),
                ("name", T.QString, 0, None), ("rng_type", T.QString, 0, None), ("uch", T.QString, 0, None),
                ("dist_m", T.Double, 12, 0)]
GRID_FIELDS = [("cell", T.Int, 0, None), ("species", T.Int, 0, None), ("plants", T.Int, 0, None),
               ("animals", T.Int, 0, None), ("kk_max", T.QString, 0, None), ("found", T.Int, 0, None),
               ("names", T.QString, 0, None), ("uch", T.QString, 0, None), ("dist_m", T.Double, 12, 0)]


class StylePostProcessor(QgsProcessingLayerPostProcessorInterface):
    """Значки по группам, подписи «вид (год)», подсказка со ссылкой; стиль пишется и в GeoPackage."""

    instances = []   # держать ссылки, иначе сборщик мусора удалит объект до вызова

    def __init__(self, ranges=False, grid=False):
        super().__init__()
        self.ranges = ranges
        self.grid = grid

    def postProcessLayer(self, layer, context, feedback):
        if not isinstance(layer, QgsVectorLayer):
            return
        if self.grid:
            # классы по фактическому разбросу: у крупных ареалов КК в клетке бывает и 60, и 110 видов
            ren = QgsGraduatedSymbolRenderer("species")
            ren.setSourceSymbol(QgsFillSymbol.createSimple({"outline_color": "120,120,120,255", "outline_width": "0.2"}))
            ren.setClassificationMethod(QgsClassificationJenks())
            ren.updateClasses(layer, 5)
            ren.updateColorRamp(QgsGradientColorRamp(QColor(255, 237, 160), QColor(189, 0, 38)))
            lo = None
            for i, rng in enumerate(ren.ranges()):   # целые числа: следующий класс — со следующего числа
                lo = math.ceil(rng.lowerValue()) if lo is None else lo
                hi = math.floor(rng.upperValue())
                ren.updateRangeLabel(i, "Видов КК в клетке: " + (str(lo) if lo == hi else "{}–{}".format(lo, hi)))
                lo = hi + 1
            layer.setRenderer(ren)
            layer.setOpacity(0.6)
            pal = QgsPalLayerSettings()
            pal.fieldName = "species"
            fmt = QgsTextFormat()
            fmt.setSize(9)
            pal.setFormat(fmt)
            layer.setLabeling(QgsVectorLayerSimpleLabeling(pal))
            layer.setLabelsEnabled(True)
            layer.setMapTipTemplate('<b>Видов КК: [% "species" %]</b> (растений [% "plants" %], животных '
                                    '[% "animals" %]); высшая категория ККК: [% coalesce("kk_max", "—") %]<br>'
                                    'Подтверждено находками: [% "found" %]<br>[% replace("names", \'; \', \'<br>\') %]')
        elif self.ranges:
            cats = []
            for kind, color, label in (("plants", "46,139,87", "растения"), ("animals", "230,126,34", "животные")):
                # без заливки: на одну клетку сетки приходятся десятки видов, заливка копится в сплошной цвет
                sym = QgsFillSymbol.createSimple({"style": "no", "outline_color": color + ",255",
                                                  "outline_width": "0.4"})
                cats.append(QgsRendererCategory(kind, sym, "Ареал КК: " + label))
            layer.setRenderer(QgsCategorizedSymbolRenderer("kind", cats))
            layer.setMapTipTemplate('<b>[% "ru_name" %]</b><br><i>[% "lat_name" %]</i><br>'
                                    'ККК 2017: [% "kk2017" %]; [% "rng_type" %]<br>[% "name" %]')
        else:
            cats = []
            for grp, (shape, color) in STYLE.items():
                sym = QgsMarkerSymbol.createSimple({"name": shape, "color": color, "outline_color": "#ffffff",
                                                    "size": "3"})
                # сдвинутые координаты — бледные: это не место находки
                sym.setDataDefinedProperty(QgsSymbol.Property.Opacity,
                                           QgsProperty.fromExpression('if("obscured", 35, 100)'))
                cats.append(QgsRendererCategory(grp, sym, core.GROUP_RU[grp]))
            layer.setRenderer(QgsCategorizedSymbolRenderer("group", cats))
            pal = QgsPalLayerSettings()
            pal.fieldName = ("coalesce(\"ru_name\", \"lat_name\") || "
                             "if(\"date\" is null, '', ' (' || left(\"date\", 4) || ')')")
            pal.isExpression = True
            fmt = QgsTextFormat()
            fmt.setSize(8)
            pal.setFormat(fmt)
            layer.setLabeling(QgsVectorLayerSimpleLabeling(pal))
            layer.setLabelsEnabled(True)
            layer.setMapTipTemplate(
                '<b>[% coalesce("ru_name", "lat_name") %]</b><br><i>[% "lat_name" %]</i><br>'
                'ККК: [% coalesce("kk_cat", "—") %]; ККРФ: [% coalesce("rf_cat", "—") %]'
                '[% if("note" is null, \'\', \'<br>\' || "note") %]<br>'
                '[% "source" %], [% coalesce("date", "без даты") %]'
                '[% if("obscured", \'<br><b>координаты сдвинуты</b>\', \'\') %]<br>'
                '<a href="[% "url" %]">[% "url" %]</a>')
        layer.triggerRepaint()
        if layer.dataProvider().name() == "ogr" and ".gpkg" in layer.source().lower():
            save = getattr(layer, "saveStyleToDatabaseV2", None) or layer.saveStyleToDatabase   # V2 — QGIS 4
            save("default", "Стиль модуля «Краснокнижные находки»", True, "")


class FindsAlgorithm(QgsProcessingAlgorithm):
    AREAS = "AREAS"
    UCH_FIELD = "UCH_FIELD"
    EXTENT = "EXTENT"
    BUFFER = "BUFFER"
    INAT = "INAT"
    GBIF = "GBIF"
    PLANTS = "PLANTS"
    RED_PLANTS = "RED_PLANTS"
    ANIMALS = "ANIMALS"
    RED_ANIMALS = "RED_ANIMALS"
    EDITION = "EDITION"
    OUTPUT = "OUTPUT"
    RANGES = "RANGES"
    GRID = "GRID"

    def tr(self, s):
        return QCoreApplication.translate("FindsAlgorithm", s)

    def createInstance(self):
        return FindsAlgorithm()

    def name(self):
        return "finds"

    def displayName(self):
        return self.tr("Краснокнижные находки (iNaturalist, GBIF, ареалы КК)")

    def group(self):
        return ""

    def groupId(self):
        return ""

    def shortHelpString(self):
        return self.tr(
            "Выгружает наблюдения растений, грибов и животных из iNaturalist и GBIF у участков (с буфером) "
            "или в охвате карты, отмечает виды Красной книги Краснодарского края и Красной книги РФ, "
            "считает расстояние до ближайшего участка и добавляет ареалы видов Красной книги КК "
            "с сайта redbook.krasnodar.ru.\n\n"
            "Флажки «только краснокнижные» оставляют лишь виды из перечней; без них выгружаются все наблюдения "
            "группы, а у краснокнижных заполнены категории.\n\n"
            "Перечни ККК: до 31.12.2026 — постановления № 1028 и № 1029, с 01.01.2027 — № 695 и № 696 "
            "(«по дате» выбирает действующие на сегодня). ККРФ — приказы Минприроды № 320 и № 162.\n\n"
            "Бледные значки (obscured) — координаты сдвинуты: редкие виды iNaturalist прячет в пределах ~20 км, "
            "у других точность хуже 1 км. Такая точка — не находка у участка.\n\n"
            "Нужен интернет; для крупного охвата загрузка занимает несколько минут "
            "(iNaturalist просит не чаще 1 запроса в секунду).")

    def initAlgorithm(self, config=None):
        self.addParameter(QgsProcessingParameterFeatureSource(
            self.AREAS, self.tr("Участки (полигоны)"), [Qgis.ProcessingSourceType.VectorPolygon],
            optional=True))
        self.addParameter(QgsProcessingParameterField(
            self.UCH_FIELD, self.tr("Поле с номером участка (пусто — номер объекта)"),
            parentLayerParameterName=self.AREAS, optional=True))
        self.addParameter(QgsProcessingParameterExtent(
            self.EXTENT, self.tr("Охват (если участки не заданы)"), optional=True))
        buf = QgsProcessingParameterNumber(self.BUFFER, self.tr("Буфер вокруг участков, м"),
                                           Qgis.ProcessingNumberParameterType.Double, 1000, minValue=0)
        buf.setMetadata({"widget_wrapper": {"decimals": 0}})
        self.addParameter(buf)
        self.addParameter(QgsProcessingParameterBoolean(self.INAT, self.tr("Источник: iNaturalist"), True))
        self.addParameter(QgsProcessingParameterBoolean(self.GBIF, self.tr("Источник: GBIF"), True))
        self.addParameter(QgsProcessingParameterBoolean(self.PLANTS, self.tr("Растения и грибы"), True))
        self.addParameter(QgsProcessingParameterBoolean(
            self.RED_PLANTS, self.tr("…только краснокнижные растения и грибы"), True))
        self.addParameter(QgsProcessingParameterBoolean(self.ANIMALS, self.tr("Животные"), True))
        self.addParameter(QgsProcessingParameterBoolean(
            self.RED_ANIMALS, self.tr("…только краснокнижные животные"), True))
        self.addParameter(QgsProcessingParameterEnum(
            self.EDITION, self.tr("Перечни Красной книги КК"),
            [self.tr("по дате (действующие на день расчета)")] + [label for _, label in core.EDITIONS],
            defaultValue=0))
        self.addParameter(QgsProcessingParameterFeatureSink(
            self.OUTPUT, self.tr("Находки"), Qgis.ProcessingSourceType.VectorPoint))
        self.addParameter(QgsProcessingParameterFeatureSink(
            self.RANGES, self.tr("Ареалы видов Красной книги КК"), Qgis.ProcessingSourceType.VectorPolygon,
            optional=True, createByDefault=True))
        self.addParameter(QgsProcessingParameterFeatureSink(
            self.GRID, self.tr("Ареалы КК — сводка по клеткам"), Qgis.ProcessingSourceType.VectorPolygon,
            optional=True, createByDefault=True))

    # --- сеть -----------------------------------------------------------------------------------------
    def _get(self, url, feedback, pause=0.0):
        if pause:
            wait = self._last + pause - time.monotonic()
            while wait > 0 and not feedback.isCanceled():
                time.sleep(min(wait, 0.2))
                wait = self._last + pause - time.monotonic()
        self._last = time.monotonic()
        req = QNetworkRequest(QUrl(url))
        req.setRawHeader(b"User-Agent", USER_AGENT)
        req.setRawHeader(b"Accept", b"application/json")
        for attempt in range(3):
            if feedback.isCanceled():
                return None
            net = QgsBlockingNetworkRequest()
            err = net.get(req, True, feedback)
            reply = net.reply()
            status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
            host = QUrl(url).host()
            if feedback.isCanceled():   # отмена обрывает запрос — это не ошибка сети
                return None
            if err == QgsBlockingNetworkRequest.ErrorCode.NoError:
                try:
                    return json.loads(bytes(reply.content()).decode("utf-8"))
                except ValueError:   # страница-заглушка вместо данных
                    raise QgsProcessingException(self.tr("{} ответил не данными, а страницей. Повторите позже; "
                                                         "если не пройдет — проверьте прокси или VPN.").format(host))
            # перегрузка или обрыв связи (кода HTTP нет) — подождать и повторить
            if (status is None or status in (429, 500, 502, 503, 504)) and attempt < 2:
                feedback.pushInfo(self.tr("Сервис занят, повтор через 5 с…"))
                end = time.monotonic() + 5
                while time.monotonic() < end and not feedback.isCanceled():
                    time.sleep(0.2)
                continue
            raise QgsProcessingException(self.tr("Не удалось получить данные с {} ({}). Проверьте интернет "
                                                 "и повторите позже.").format(host, net.errorMessage()))

    def _inat(self, bbox, kinds, feedback):
        params = {"swlat": bbox.yMinimum(), "swlng": bbox.xMinimum(), "nelat": bbox.yMaximum(),
                  "nelng": bbox.xMaximum(), "taxon_id": ",".join(INAT_TAXA[k] for k in kinds),
                  "locale": "ru", "per_page": 200, "order_by": "id", "order": "asc",
                  "captive": "false"}   # без садовых, культурных и животных в неволе
        out, last_id, total = [], 0, None
        while not feedback.isCanceled():
            data = self._get(INAT + "?" + urlencode(dict(params, id_above=last_id)), feedback, pause=1.0)
            if not data:
                break
            total = total if total is not None else data.get("total_results", 0)
            res = data.get("results") or []
            if not res:
                break
            out.extend(r for r in map(core.inat_record, res) if r)
            last_id = res[-1]["id"]
            feedback.setProgress(min(45, 45 * len(out) / max(total, 1)))
            feedback.pushInfo(self.tr("iNaturalist: {} из {}").format(len(out), total))
        return out

    def _gbif(self, bbox, kinds, skip_inat, feedback):
        base = [("decimalLatitude", "%f,%f" % (bbox.yMinimum(), bbox.yMaximum())),
                ("decimalLongitude", "%f,%f" % (bbox.xMinimum(), bbox.xMaximum())),
                ("hasCoordinate", "true"), ("occurrenceStatus", "PRESENT")]
        base += [("kingdomKey", k) for kind in kinds for k in GBIF_KINGDOMS[kind]]
        out, offset, more = [], 0, False
        while not feedback.isCanceled() and offset < GBIF_MAX:
            limit = min(300, GBIF_MAX - offset)   # offset + limit больше 100 000 GBIF отклоняет (код 400)
            data = self._get(GBIF + "?" + urlencode(base + [("limit", limit), ("offset", offset)]), feedback,
                             pause=0.2)
            if not data:
                break
            for o in data.get("results") or []:
                if skip_inat and o.get("datasetKey") == core.INAT_DATASET:
                    continue    # то же наблюдение уже взято из iNaturalist
                r = core.gbif_record(o)
                if r:
                    out.append(r)
            offset += limit
            count = data.get("count", 0)
            feedback.setProgress(45 + min(35, 35 * offset / max(min(count, GBIF_MAX), 1)))
            feedback.pushInfo(self.tr("GBIF: {} из {}").format(min(offset, count), count))
            more = not data.get("endOfRecords", True)
            if not more:
                break
        if more and offset >= GBIF_MAX:
            feedback.reportError(self.tr("GBIF отдает не больше 100 000 записей — уменьшите охват."))
        return out

    @staticmethod
    def _on_load(context, dest, name, order, pp):
        """Имя слоя в проекте (и при выводе в файл), порядок (ареалы под находками) и стиль."""
        details = context.layerToLoadOnCompletionDetails(dest)
        details.name, details.forceName, details.layerSortKey = name, True, order
        StylePostProcessor.instances.append(pp)   # держать ссылку до вызова
        details.setPostProcessor(pp)

    @staticmethod
    def _grid(sink, sp_geoms, uch, buffer_m, bbox, crs, utm, nearest, context):
        """Ровная сетка по участкам с буфером (или охвату): в каждой клетке — виды КК, чьи ареалы ее покрывают."""
        to_utm = QgsCoordinateTransform(crs, utm, context.transformContext())
        if uch:
            parts = []
            for _, g in uch:
                gu = QgsGeometry(g)
                gu.transform(to_utm)
                parts.append(gu.buffer(buffer_m, 8))
            zone = QgsGeometry.unaryUnion(parts)
        else:
            zone = QgsGeometry.fromRect(QgsCoordinateTransform(WGS84, utm, context.transformContext())
                                        .transformBoundingBox(bbox))
        ext = zone.boundingBox()
        # клетка — «круглое» значение, около 1/25 охвата
        side = max(ext.width(), ext.height()) / 25
        cell = next((c for c in (100, 200, 250, 500, 1000, 2000, 2500, 5000, 10000, 20000, 50000) if c >= side), 100000)
        index = QgsSpatialIndex(QgsSpatialIndex.Flag.FlagStoreFeatureGeometries)
        for i, (g, *_) in enumerate(sp_geoms):
            f = QgsFeature(i)
            f.setGeometry(g)
            index.addFeature(f)
        back = QgsCoordinateTransform(utm, crs, context.transformContext())
        x0 = math.floor(ext.xMinimum() / cell) * cell
        y0 = math.floor(ext.yMinimum() / cell) * cell
        n = 0
        y = y0
        while y < ext.yMaximum():
            x = x0
            while x < ext.xMaximum():
                sq = QgsGeometry.fromRect(QgsRectangle(x, y, x + cell, y + cell))
                x += cell
                if not sq.intersects(zone):
                    continue
                sp = {}
                for i in index.intersects(sq.boundingBox()):
                    g, name, kind, cat, found = sp_geoms[i]
                    if g.intersects(sq) and not g.touches(sq):
                        sp[name] = (kind, cat, found)
                if not sp:
                    continue
                n += 1
                sq.transform(back)
                num, d = nearest(sq) if uch else (None, None)
                cats = sorted(v[1] for v in sp.values() if v[1])
                out = QgsFeature(_fields(GRID_FIELDS))
                out.setGeometry(sq)
                for k, v in {"cell": n, "species": len(sp), "plants": sum(v[0] == "plants" for v in sp.values()),
                             "animals": sum(v[0] == "animals" for v in sp.values()),
                             "kk_max": cats[0] if cats else None, "found": sum(v[2] for v in sp.values()),
                             "names": "; ".join(nm + (" — " + v[1] if v[1] else "") + (" (найден)" if v[2] else "")
                                                for nm, v in sorted(sp.items(), key=lambda i: (i[1][1] or "9", i[0]))),
                             "uch": num, "dist_m": None if d is None else round(d)}.items():
                    out[k] = v
                sink.addFeature(out, QgsFeatureSink.Flag.FastInsert)
            y += cell
        return n

    # --- расчет ---------------------------------------------------------------------------------------
    def processAlgorithm(self, parameters, context, feedback):
        self._last = 0.0
        areas = self.parameterAsSource(parameters, self.AREAS, context)
        uch_field = self.parameterAsString(parameters, self.UCH_FIELD, context)
        buffer_m = self.parameterAsDouble(parameters, self.BUFFER, context)
        use_inat = self.parameterAsBoolean(parameters, self.INAT, context)
        use_gbif = self.parameterAsBoolean(parameters, self.GBIF, context)
        kinds = [k for k, p in (("plants", self.PLANTS), ("animals", self.ANIMALS))
                 if self.parameterAsBoolean(parameters, p, context)]
        red_only = {"plants": self.parameterAsBoolean(parameters, self.RED_PLANTS, context),
                    "animals": self.parameterAsBoolean(parameters, self.RED_ANIMALS, context)}
        ed = self.parameterAsEnum(parameters, self.EDITION, context)
        edition = core.edition_for() if ed == 0 else core.EDITIONS[ed - 1][0]
        if not kinds:
            raise QgsProcessingException(self.tr("Отметьте растения и грибы, животных или обе группы."))
        if not (use_inat or use_gbif):
            raise QgsProcessingException(self.tr("Отметьте хотя бы один источник: iNaturalist или GBIF."))

        # участки → геометрии в их СК и охват поиска в градусах
        uch = []   # (номер, геометрия в СК участков)
        if areas is not None and areas.featureCount() == 0:
            raise QgsProcessingException(self.tr("В слое участков нет объектов (или не выделено ни одного при флажке "
                                                 "«Только выделенные объекты»). Выделите участки или снимите флажок."))
        if areas is not None:
            crs = areas.sourceCrs()
            to_wgs = QgsCoordinateTransform(crs, WGS84, context.transformContext())
            idx_field = areas.fields().indexOf(uch_field) if uch_field else -1
            box = QgsRectangle()
            box.setNull()
            for f in areas.getFeatures():
                g = f.geometry()
                if g is None or g.isEmpty():
                    continue
                if not g.isGeosValid():
                    g = g.makeValid()
                num = f.attribute(idx_field) if idx_field >= 0 else None
                num = "" if num is None or num == NULL else str(num).strip()   # NULL в 3.40 — не None
                uch.append((num or str(f.id()), g))
                gw = QgsGeometry(g)
                gw.transform(to_wgs)
                box.combineExtentWith(gw.boundingBox())
            if not uch:
                raise QgsProcessingException(self.tr("У объектов слоя участков нет геометрии — выберите слой с полигонами участков."))
            dlat = buffer_m / 111320.0
            dlon = buffer_m / (111320.0 * max(math.cos(math.radians(box.center().y())), 0.1))
            bbox = QgsRectangle(box.xMinimum() - dlon, box.yMinimum() - dlat,
                                box.xMaximum() + dlon, box.yMaximum() + dlat)
        else:
            extent = self.parameterAsExtent(parameters, self.EXTENT, context)
            if extent.isNull() or extent.isEmpty():
                raise QgsProcessingException(self.tr("Задайте слой участков или охват карты."))
            crs = self.parameterAsExtentCrs(parameters, self.EXTENT, context)
            if not crs.isValid():
                crs = context.project().crs() if context.project() else WGS84
            bbox = QgsCoordinateTransform(crs, WGS84, context.transformContext()).transformBoundingBox(extent)
        if bbox.width() * bbox.height() > 4:
            feedback.reportError(self.tr("Охват больше ~4 квадратных градусов — загрузка займет десятки минут. Чтобы быстрее, "
                                       "уменьшите охват или буфер."))

        book = core.RedBook()
        to_out = QgsCoordinateTransform(WGS84, crs, context.transformContext())
        dist = QgsDistanceArea()
        dist.setSourceCrs(crs, context.transformContext())
        ell = context.ellipsoid()
        dist.setEllipsoid(ell if ell and ell.upper() != "NONE" else "EPSG:7030")   # «NONE» — расчет в градусах
        index = QgsSpatialIndex(QgsSpatialIndex.Flag.FlagStoreFeatureGeometries)   # соседи по контурам, не по рамкам
        for i, (_, g) in enumerate(uch):
            f = QgsFeature(i)
            f.setGeometry(g)
            index.addFeature(f)

        def nearest(geom):
            """(номер ближайшего участка, расстояние, м) для геометрии в СК участков."""
            best = (None, None)
            for i in index.nearestNeighbor(geom, 5):
                num, g = uch[i]
                if g.intersects(geom):
                    return num, 0.0
                p1 = g.nearestPoint(geom).asPoint()
                p2 = geom.nearestPoint(g).asPoint()
                d = dist.measureLine(p1, p2)
                if best[1] is None or d < best[1]:
                    best = (num, d)
            return best

        # находки
        recs = []
        if use_inat:
            recs += self._inat(bbox, kinds, feedback)
        if use_gbif and not feedback.isCanceled():
            recs += self._gbif(bbox, kinds, use_inat, feedback)
        if feedback.isCanceled():
            return {}

        fields = _fields(FIND_FIELDS)
        sink, dest = self.parameterAsSink(parameters, self.OUTPUT, context, fields,
                                          Qgis.WkbType.Point, crs)
        if sink is None:
            raise QgsProcessingException(self.invalidSinkError(parameters, self.OUTPUT))
        kept = red = shifted = 0
        found_keys = set()
        for n, r in enumerate(recs):
            if feedback.isCanceled():
                break
            listed = core.apply_redbook(r, book, edition)
            kind = "plants" if r["group"] in ("plants", "fungi") else ("animals" if r["group"] else None)
            if kind not in kinds or (red_only[kind] and not listed):
                continue
            geom = QgsGeometry.fromPointXY(QgsPointXY(r["lon"], r["lat"]))
            geom.transform(to_out)
            num, d = nearest(geom) if uch else (None, None)
            if uch and d is not None and d > buffer_m:
                continue
            f = QgsFeature(fields)
            f.setGeometry(geom)
            for name, *_ in FIND_FIELDS:
                f[name] = {"uch": num, "dist_m": None if d is None else round(d)}.get(name, r.get(name))
            sink.addFeature(f, QgsFeatureSink.Flag.FastInsert)
            kept += 1
            red += listed
            if listed and not r["obscured"]:   # вид КК встречен у участка — для сводки по клеткам
                kk = book.find(*r["names"]).get(edition)
                if kk:
                    found_keys.add(core.key(kk["lat"]))
            shifted += bool(r["obscured"])
            if n % 500 == 0:
                feedback.setProgress(80 + 15 * n / max(len(recs), 1))
        feedback.pushInfo(self.tr("Находок: {}, из них видов Красных книг: {}, со сдвинутыми координатами: {}.")
                          .format(kept, red, shifted))
        if context.willLoadLayerOnCompletion(dest):
            self._on_load(context, dest, self.tr("Находки"), 2, StylePostProcessor())
        results = {self.OUTPUT: dest}

        # ареалы КК
        rsink, rdest = self.parameterAsSink(parameters, self.RANGES, context, _fields(RANGE_FIELDS),
                                            Qgis.WkbType.MultiPolygon, crs)
        gsink, gdest = self.parameterAsSink(parameters, self.GRID, context, _fields(GRID_FIELDS),
                                            Qgis.WkbType.MultiPolygon, crs)
        # ареалы для сводки — в UTM по центру охвата: сетка клеток в метрах
        zone = 32600 + int((bbox.center().x() + 180) // 6) + 1 + (100 if bbox.center().y() < 0 else 0)
        utm = QgsCoordinateReferenceSystem("EPSG:{}".format(zone))
        to_utm = QgsCoordinateTransform(crs, utm, context.transformContext())
        sp_geoms = []   # (геометрия в UTM, название, kind, категория ККК, найден ли у участка)
        if rsink is not None or gsink is not None:
            opts = QgsVectorLayer.LayerOptions(context.transformContext())
            opts.forceReadOnly = True   # иначе GDAL в QGIS 3.40 пишет в файл модуля при каждом запуске
            rl = QgsVectorLayer(os.path.join(PLUGIN_DIR, "ranges.gpkg") + "|layername=ranges", "ranges", "ogr", opts)
            if not rl.isValid():
                raise QgsProcessingException(self.tr("Не найден файл ареалов ranges.gpkg в папке модуля — переустановите модуль "
                                                     "или снимите вывод «Ареалы видов Красной книги КК»."))
            to_crs = QgsCoordinateTransform(rl.crs(), crs, context.transformContext())
            nr = 0
            for f in rl.getFeatures(QgsFeatureRequest().setFilterRect(bbox)):
                if f["kind"] not in kinds:
                    continue
                g = f.geometry()
                g.transform(to_crs)
                inside, dmin = [], None
                if uch:
                    for num, ug in uch:
                        if ug.intersects(g):
                            inside.append(num)
                    if not inside:
                        _, dmin = nearest(g)
                        if dmin is None or dmin > buffer_m:
                            continue
                hit = book.find(f["lat_name"])
                kk, rf = hit.get(edition), hit.get("rf")
                out = QgsFeature(_fields(RANGE_FIELDS))
                out.setGeometry(g)
                vals = {"uch": ", ".join(inside) or None, "dist_m": 0 if inside else (round(dmin) if dmin else None),
                        "kk_cat": kk["cat"] if kk else None, "rf_cat": rf["cat"] if rf else None}
                for name, *_ in RANGE_FIELDS:
                    out[name] = vals[name] if name in vals else f[name]
                if rsink is not None and rsink.addFeature(out, QgsFeatureSink.Flag.FastInsert):
                    nr += 1
                gu = QgsGeometry(g)
                gu.transform(to_utm)
                sp_geoms.append((gu, f["ru_name"] or f["lat_name"], f["kind"], vals["kk_cat"],
                                 bool(kk) and core.key(kk["lat"]) in found_keys))
        if rsink is not None:
            feedback.pushInfo(self.tr("Контуров ареалов КК: {}.").format(nr))
            if context.willLoadLayerOnCompletion(rdest):
                self._on_load(context, rdest, self.tr("Ареалы видов Красной книги КК"), 1,
                              StylePostProcessor(ranges=True))
            results[self.RANGES] = rdest
        if gsink is not None:
            n = self._grid(gsink, sp_geoms, uch, buffer_m, bbox, crs, utm, nearest, context)
            feedback.pushInfo(self.tr("Клеток со сводкой ареалов: {}.").format(n))
            if context.willLoadLayerOnCompletion(gdest):
                self._on_load(context, gdest, self.tr("Ареалы КК — сводка по клеткам"), 0,
                              StylePostProcessor(grid=True))
            results[self.GRID] = gdest
        feedback.setProgress(100)
        return results
