"""Окна модуля для scripts/ui_snap.py из навыка qgis-ui-review.

Окно модуля строит Processing по описанию параметров алгоритма — снимаем именно их,
потому что ничего другого пользователь не видит.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN_ROOT = os.path.dirname(HERE)
sys.path.insert(0, PLUGIN_ROOT)

for _p in os.environ.get("PYTHONPATH", "").split(os.pathsep):
    if os.path.isdir(os.path.join(_p, "plugins")):
        sys.path.append(os.path.join(_p, "plugins"))

from qgis.gui import QgsBrowserGuiModel, QgsMapCanvas, QgsMessageBar  # noqa: E402
from qgis.PyQt.QtWidgets import QMainWindow  # noqa: E402

from qgis.core import (  # noqa: E402
    QgsApplication,
    QgsCoordinateReferenceSystem,
    QgsFeature,
    QgsGeometry,
    QgsProject,
    QgsVectorLayer,
)

CRS = "EPSG:32637"


def _layers():
    """Слой участков в проекте: без него список «Участки» пуст."""
    project = QgsProject.instance()
    if project.mapLayers():
        return
    project.setCrs(QgsCoordinateReferenceSystem(CRS))
    layer = QgsVectorLayer("Polygon?crs={}&field=uch:string".format(CRS), "Участки работ", "memory")
    feature = QgsFeature(layer.fields())
    feature.setGeometry(QgsGeometry.fromWkt("POLYGON((580000 4815000,580200 4815000,580200 4814800,"
                                            "580000 4814800,580000 4815000))"))
    feature.setAttributes(["1"])
    layer.dataProvider().addFeatures([feature])
    project.addMapLayer(layer)
    _layers.layer = layer


def _provider():
    from kk_finds.processing.provider import KkFindsProvider
    registry = QgsApplication.processingRegistry()
    if registry.providerById("kkfinds") is None:
        provider = KkFindsProvider()
        registry.addProvider(provider)
        _provider.keep = provider  # ссылку надо держать, иначе провайдер исчезнет


class Iface:
    """Минимальный iface: окно Processing без него не строится."""

    def __init__(self):
        self.window = QMainWindow()
        self.canvas = QgsMapCanvas(self.window)
        self.canvas.setDestinationCrs(QgsCoordinateReferenceSystem(CRS))
        self.bar = QgsMessageBar(self.window)
        self.browser = QgsBrowserGuiModel()

    def mainWindow(self):
        return self.window

    def mapCanvas(self):
        return self.canvas

    def messageBar(self):
        return self.bar

    def activeLayer(self):
        return None

    def browserModel(self):
        return self.browser

    def messageTimeout(self):
        return 5


def _iface():
    import qgis.utils
    if getattr(qgis.utils, "iface", None) is None:
        qgis.utils.iface = _iface.keep = Iface()
    return qgis.utils.iface


def _dialog(with_layer):
    iface = _iface()
    from processing.core.Processing import Processing
    import processing.tools.general as general
    general.iface = iface  # модуль забрал iface при импорте, когда он был пуст
    Processing.initialize()
    _provider()
    _layers()
    import processing
    dialog = processing.createAlgorithmDialog("kkfinds:finds",
                                              {"AREAS": _layers.layer.id()} if with_layer else {})
    dialog.show()
    dialog.resize(680, 720)
    return dialog


def windows():
    return [("находки_с_участками", lambda: _dialog(True)), ("находки_пустое", lambda: _dialog(False))]
