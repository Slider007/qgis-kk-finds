import os

from qgis.core import Qgis, QgsApplication, QgsVectorLayer
from qgis.PyQt.QtGui import QIcon

from . import altan_toolbar

try:  # Qt6 / QGIS 4: QAction живёт в QtGui
    from qgis.PyQt.QtGui import QAction
except ImportError:  # Qt5 / QGIS 3
    from qgis.PyQt.QtWidgets import QAction

PLUGIN_DIR = os.path.dirname(__file__)
ALG = "kkfinds:finds"
UCH_NAMES = ("uch", "участок", "уч", "номер", "nomer", "num", "№", "n")


class KkFindsPlugin:
    def __init__(self, iface):
        self.iface = iface
        self.action = None
        self.provider = None

    def initProcessing(self):
        # QGIS вызывает initProcessing() сам и ещё раз из initGui(): второй провайдер не нужен
        if self.provider is not None:
            return
        from .processing.provider import KkFindsProvider

        provider = KkFindsProvider()
        if QgsApplication.processingRegistry().addProvider(provider):
            self.provider = provider

    def initGui(self):
        self.initProcessing()
        self.action = QAction(QIcon(os.path.join(PLUGIN_DIR, "icon.svg")),
                              "Краснокнижные находки (iNaturalist, GBIF, ареалы КК)", self.iface.mainWindow())
        self.action.setToolTip("Находки растений и животных у участков из iNaturalist и GBIF: "
                               "виды Красных книг КК и РФ, расстояние до участка, ареалы КК")
        self.action.triggered.connect(self.run)
        altan_toolbar.add_action(self.iface, self.action)
        altan_toolbar.add_to_menu(self.iface, self.action)

    def unload(self):
        if self.action:
            altan_toolbar.remove_from_menu(self.iface, self.action)
            altan_toolbar.remove_action(self.iface, self.action)
            self.action.deleteLater()
            self.action = None
        if self.provider:
            QgsApplication.processingRegistry().removeProvider(self.provider)
            self.provider = None

    def run(self):
        import processing

        params = {}
        layer = self.iface.activeLayer()   # активный полигональный слой — участки
        if isinstance(layer, QgsVectorLayer) and layer.geometryType() == Qgis.GeometryType.Polygon:
            params["AREAS"] = layer.id()
            names = {f.name().lower(): f.name() for f in layer.fields()}
            field = next((names[n] for n in UCH_NAMES if n in names), None)   # поле с номером участка
            if field:
                params["UCH_FIELD"] = field
        processing.execAlgorithmDialog(ALG, params)
