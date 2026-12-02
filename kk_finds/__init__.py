def classFactory(iface):
    from .plugin import KkFindsPlugin
    return KkFindsPlugin(iface)
