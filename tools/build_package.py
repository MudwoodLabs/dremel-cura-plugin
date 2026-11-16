#!/usr/bin/env python3
#####################################################################
# build_package.py
#####################################################################
#  Cross-platform alternative to make_release.py.  Builds the
#  .curapackage file (for drag & drop installation into Cura) using
#  only the python standard library - it does not regenerate
#  README.pdf, it just ships the one that is checked in.
#
#  Usage:   python3 tools/build_package.py [output directory]
#
# This source is released under the terms of the LGPLv3 or higher.
#####################################################################
import json
import os
import sys
import zipfile
import io

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLUGIN_SRC = os.path.join(REPO, "plugins", "DremelPrinterPlugin")
RESOURCES = os.path.join(REPO, "resources")
PLUGIN_ARC = "files/plugins/DremelPrinterPlugin"


def build_resources_zip() -> bytes:
    """The zip of printer definitions, extruders, materials, meshes and
    quality profiles that the plugin unpacks into Cura's config folder."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for sub in ("definitions", "extruders", "materials", "meshes"):
            folder = os.path.join(RESOURCES, sub)
            for name in sorted(os.listdir(folder)):
                z.write(os.path.join(folder, name), name)
        quality = os.path.join(RESOURCES, "quality")
        for printer in sorted(os.listdir(quality)):
            for name in sorted(os.listdir(os.path.join(quality, printer))):
                z.write(os.path.join(quality, printer, name), printer + "/" + name)
    return buf.getvalue()


def main() -> None:
    out_dir = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(REPO, "RELEASE")
    os.makedirs(out_dir, exist_ok=True)

    with open(os.path.join(PLUGIN_SRC, "plugin.json")) as f:
        version = json.load(f)["version"]
    with open(os.path.join(RESOURCES, "package.json")) as f:
        package_version = json.load(f)["package_version"]
    if version != package_version:
        sys.exit("plugin.json version %s does not match package.json version %s" % (version, package_version))

    out_file = os.path.join(out_dir, "Cura-Dremel-Plugin-%s.curapackage" % version)
    with zipfile.ZipFile(out_file, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(os.path.join(RESOURCES, "package.json"), "package.json")
        z.write(os.path.join(REPO, "LICENSE"), "LICENSE")
        z.write(os.path.join(REPO, "docs", "icon.png"), "icon.png")
        for name in sorted(os.listdir(PLUGIN_SRC)):
            path = os.path.join(PLUGIN_SRC, name)
            if os.path.isfile(path):
                z.write(path, PLUGIN_ARC + "/" + name)
        z.write(os.path.join(REPO, "LICENSE"), PLUGIN_ARC + "/LICENSE")
        readme_pdf = os.path.join(REPO, "README.pdf")
        if os.path.isfile(readme_pdf):
            z.write(readme_pdf, PLUGIN_ARC + "/README.pdf")
        z.writestr(PLUGIN_ARC + "/DremelPrinterPlugin.zip", build_resources_zip())
    print(out_file)


if __name__ == "__main__":
    main()
