import os

from qgis.core import QgsProcessingProvider
from qgis.PyQt.QtGui import QIcon

from .finds_algorithm import FindsAlgorithm

PLUGIN_DIR = os.path.dirname(os.path.dirname(__file__))


class KkFindsProvider(QgsProcessingProvider):
    def id(self):
        return "kkfinds"

    def name(self):
        return "Краснокнижные находки"

    def icon(self):
        return QIcon(os.path.join(PLUGIN_DIR, "icon.svg"))

    def loadAlgorithms(self):
        self.addAlgorithm(FindsAlgorithm())
