# Copyright (c) 2015 Ultimaker B.V.
# Cura is released under the terms of the LGPLv3 or higher.

from . import DremelPrinterPlugin
from . import NetworkPrint

from UM.i18n import i18nCatalog
catalog = i18nCatalog("cura")

def getMetaData():
    return {
        "mesh_writer": {
            "output": [{
                "extension": "g3drem",
                "description": catalog.i18nc("@item:inlistbox", "g3drem File"),
                "mime_type": "application/x-g3drem",
                "mode": DremelPrinterPlugin.DremelPrinterPlugin.OutputMode.BinaryMode
            }]
        }
    }

def register(app):
    plugin = DremelPrinterPlugin.DremelPrinterPlugin()
    # The output device is listed first: Uranium remembers the LAST object registered for a plugin id
    # as "the" plugin object, and that must stay the main DremelPrinterPlugin.
    return { "output_device": NetworkPrint.DremelNetworkOutputDevicePlugin(),
             "mesh_writer": plugin,
             "extension": plugin}
