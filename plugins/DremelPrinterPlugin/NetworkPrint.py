####################################################################
# Network printing for the Dremel 3D40 / 3D45
#
# The printer runs a small web server on port 80:
#   POST /print_file_uploads   multipart form, field "print_file"  -> stores the file
#   POST /command  "PRINT=<name>"                                  -> starts printing it
#   POST /command  "GETPRINTERSTATUS"                              -> status JSON
# Protocol as documented by https://github.com/lwerner-lshigh/Dremel3D-CuraPrintr
# (Research.md).  Over the network the printer takes plain Marlin g-code.
#
# This plugin is released under the terms of the LGPLv3 or higher.
####################################################################

import io
import json
import re
import threading
import time
import urllib.request
import uuid

from UM.Application import Application
from UM.Logger import Logger
from UM.Message import Message
from UM.Mesh.MeshWriter import MeshWriter
from UM.OutputDevice import OutputDeviceError
from UM.OutputDevice.OutputDevice import OutputDevice
from UM.OutputDevice.OutputDevicePlugin import OutputDevicePlugin
from UM.PluginRegistry import PluginRegistry

DEVICE_ID = "dremel_network_printer"
NETWORK_PRINTERS = ("Dremel3D45", "Dremel3D40")
PREFERENCE = "DremelPrinterPlugin/printer_ip_address"
HTTP_TIMEOUT = 60  # seconds - uploads of large files over wifi can be slow


def printer_base_url(address: str) -> str:
    address = address.strip()
    if not address.startswith("http"):
        address = "http://" + address
    return address.rstrip("/") + "/"


def is_valid_address(address) -> bool:
    if not address or not isinstance(address, str):
        return False
    return re.match(r"^\d{1,3}(\.\d{1,3}){3}(:\d+)?$", address.strip()) is not None


def safe_job_name(name: str) -> str:
    # The printer's file system is picky - keep to plain ASCII and a short length
    name = re.sub(r"[^A-Za-z0-9_-]+", "_", name or "cura_print").strip("_") or "cura_print"
    return name[:40] + ".gcode"


def _post(url: str, body: bytes, content_type: str) -> dict:
    request = urllib.request.Request(url, data = body, method = "POST",
                                     headers = {"Content-Type": content_type, "User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout = HTTP_TIMEOUT) as response:
        text = response.read().decode("utf-8", errors = "replace")
    try:
        return json.loads(text)
    except ValueError:
        return {"message": text}


def _check(result: dict, what: str) -> None:
    # HTTP errors already raised in _post.  The reply body is not documented, so only treat an
    # explicit error code from the printer as a failure.
    code = result.get("error_code")
    if code is not None and str(code) != "200":
        raise RuntimeError("%s failed: %s" % (what, result))


def get_status(base_url: str) -> dict:
    return _post(base_url + "command", b"GETPRINTERSTATUS", "application/x-www-form-urlencoded")


def upload_and_print(base_url: str, job_name: str, gcode: bytes) -> None:
    """Upload g-code to the printer and start it.  Raises on any failure."""
    status = get_status(base_url)
    if str(status.get("status", "")).lower() not in ("ready", ""):
        raise RuntimeError("the printer is not ready (status: %s)" % status.get("status"))

    boundary = uuid.uuid4().hex
    body = io.BytesIO()
    body.write(("--%s\r\nContent-Disposition: form-data; name=\"print_file\"; filename=\"%s\"\r\n"
                "Content-Type: application/octet-stream\r\n\r\n" % (boundary, job_name)).encode())
    body.write(gcode)
    body.write(("\r\n--%s--\r\n" % boundary).encode())
    result = _post(base_url + "print_file_uploads", body.getvalue(), "multipart/form-data; boundary=" + boundary)
    Logger.log("i", "Dremel network print: upload response %s", result)
    _check(result, "upload")

    result = _post(base_url + "command", ("PRINT=" + job_name).encode(), "application/x-www-form-urlencoded")
    Logger.log("i", "Dremel network print: print response %s", result)
    _check(result, "starting the print")


class DremelNetworkOutputDevice(OutputDevice):
    def __init__(self, address: str) -> None:
        super().__init__(DEVICE_ID)
        self._address = address
        self.setName("Dremel network printer")
        self.setShortDescription("Print over network")
        self.setDescription("Send to the Dremel printer at " + address)
        self.setIconName("print")
        self.setPriority(5)
        self._busy = False

    def setAddress(self, address: str) -> None:
        self._address = address
        self.setDescription("Send to the Dremel printer at " + address)

    def requestWrite(self, nodes, file_name = None, limit_mimetypes = False, file_handler = None, filter_by_machine = False, **kwargs) -> None:
        if self._busy:
            raise OutputDeviceError.DeviceBusyError()
        application = Application.getInstance()
        scene = application.getController().getScene()
        if not getattr(scene, "gcode_dict", None):
            raise OutputDeviceError.WriteRequestFailedError("Please slice the model before sending it to the printer.")

        writer = PluginRegistry.getInstance().getPluginObject("GCodeWriter")
        stream = io.StringIO()
        if not writer.write(stream, nodes, MeshWriter.OutputMode.TextMode):
            raise OutputDeviceError.WriteRequestFailedError("Could not create g-code: " + str(writer.getInformation()))
        gcode = stream.getvalue().encode("utf-8")

        job_name = safe_job_name(file_name or application.getPrintInformation().jobName)
        base_url = printer_base_url(self._address)
        self._busy = True
        self.writeStarted.emit(self)
        progress = Message("Sending %s to the Dremel at %s..." % (job_name, self._address), lifetime = 0,
                           dismissable = False, progress = -1, title = "Dremel network print")
        progress.show()

        def worker():
            error = None
            started = time.time()
            try:
                upload_and_print(base_url, job_name, gcode)
            except Exception as e:  # report every failure to the user instead of crashing Cura
                Logger.logException("w", "Dremel network print failed")
                error = str(e)
            application.callLater(self._finished, progress, job_name, error, time.time() - started)

        threading.Thread(target = worker, daemon = True).start()

    def _finished(self, progress, job_name, error, seconds) -> None:
        progress.hide()
        self._busy = False
        if error is None:
            Message("%s was sent to the printer at %s and printing has started." % (job_name, self._address),
                    title = "Dremel network print", message_type = Message.MessageType.POSITIVE).show()
            Logger.log("i", "Dremel network print: %s sent in %.1fs", job_name, seconds)
            self.writeSuccess.emit(self)
        else:
            Message("Could not print over the network: %s\n\nCheck that the printer is on, connected to the same "
                    "network, and that its IP address in Extensions > Dremel Printer Plugin > Preferences is correct."
                    % error, title = "Dremel network print", message_type = Message.MessageType.ERROR).show()
            self.writeError.emit(self)
        self.writeFinished.emit(self)


class DremelNetworkOutputDevicePlugin(OutputDevicePlugin):
    """Shows a 'Print over network' button when a Dremel 3D40/3D45 is active and an IP address is set."""

    def __init__(self) -> None:
        super().__init__()
        self._device = None

    def start(self) -> None:
        application = Application.getInstance()
        preferences = application.getPreferences()
        if preferences.getValue(PREFERENCE) is None:  # empty default - see DremelPrinterPlugin.__init__
            preferences.addPreference(PREFERENCE, "")
        application.globalContainerStackChanged.connect(self.refresh)
        application.getPreferences().preferenceChanged.connect(self._onPreferenceChanged)
        Logger.log("i", "Dremel network print: output device plugin started")
        self.refresh()

    def stop(self) -> None:
        self._removeDevice()

    def _onPreferenceChanged(self, name: str) -> None:
        if name == PREFERENCE:
            self.refresh()

    def refresh(self) -> None:
        application = Application.getInstance()
        stack = application.getGlobalContainerStack()
        address = application.getPreferences().getValue(PREFERENCE)
        wanted = stack is not None and stack.definition.getId() in NETWORK_PRINTERS and is_valid_address(address)
        if not wanted:
            self._removeDevice()
            return
        if self._device is None:
            self._device = DremelNetworkOutputDevice(address)
            self.getOutputDeviceManager().addOutputDevice(self._device)
            Logger.log("i", "Dremel network print: device added for %s", address)
        else:
            self._device.setAddress(address)

    def _removeDevice(self) -> None:
        if self._device is not None:
            self.getOutputDeviceManager().removeOutputDevice(DEVICE_ID)
            self._device = None
