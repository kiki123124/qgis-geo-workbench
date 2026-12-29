"""Geo Workbench: QGIS plugin entry point."""


def classFactory(iface):
    from .plugin import GeoWorkbenchPlugin
    return GeoWorkbenchPlugin(iface)
