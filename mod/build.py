# -*- coding: utf-8 -*-
"""
Build the client mod package:  dist/wot_toolset.garage_export_<version>.wotmod

    python2.7 mod/build.py

The World of Tanks client runs Python 2.7 and its mod loader only picks up
compiled ``mod_*.pyc`` files, so the compile step needs a Python 2.7
interpreter. Started with Python 3, this script looks for one and hands
over; if there is none it says so and stops.

A .wotmod package is a ZIP archive WITHOUT compression whose content sits
below ``res/``. The client mounts every package it finds in
``<game>/mods/<game version>/``.
"""
from __future__ import print_function

import os
import py_compile
import re
import subprocess
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SOURCE = os.path.join(HERE, 'mod_garage_export.py')
DIST = os.path.join(ROOT, 'dist')
BUILD = os.path.join(ROOT, 'build')

MOD_ID = 'wot_toolset.garage_export'
# Path of the compiled module inside the package.
PYC_ARCNAME = 'res/scripts/client/gui/mods/mod_garage_export.pyc'
# Fixed timestamp so that two builds of the same source are byte-identical.
ZIP_DATE = (2024, 1, 1, 0, 0, 0)

META_XML = u"""<root>
    <id>{mod_id}</id>
    <version>{version}</version>
    <name>Garage Export</name>
    <description>Writes the garage (vehicles, equipment, crew) to a local JSON file for the WoT toolset.</description>
</root>
"""


def read_version():
    with open(SOURCE, 'rb') as handle:
        text = handle.read().decode('utf-8')
    match = re.search(r"^MOD_VERSION\s*=\s*'([^']+)'", text, re.M)
    if not match:
        raise SystemExit('MOD_VERSION not found in %s' % SOURCE)
    return match.group(1)


def package_name(version):
    return '%s_%s.wotmod' % (MOD_ID, version)


def _add(archive, arcname, data):
    info = zipfile.ZipInfo(arcname, ZIP_DATE)
    info.compress_type = zipfile.ZIP_STORED
    info.external_attr = (0o644 << 16) if not arcname.endswith('/') else (0o755 << 16) | 0x10
    archive.writestr(info, data)


def build_package(pyc_path, out_path, version):
    """Pack the compiled module and meta.xml into an uncompressed .wotmod."""
    with open(pyc_path, 'rb') as handle:
        pyc = handle.read()
    out_dir = os.path.dirname(out_path)
    if out_dir and not os.path.isdir(out_dir):
        os.makedirs(out_dir)
    archive = zipfile.ZipFile(out_path, 'w', zipfile.ZIP_STORED)
    try:
        # Explicit folder entries, the way 7-Zip and similar archivers write them.
        # Packages without them have been reported not to load in the client.
        parts = PYC_ARCNAME.split('/')[:-1]
        for depth in range(1, len(parts) + 1):
            _add(archive, '/'.join(parts[:depth]) + '/', b'')
        _add(archive, PYC_ARCNAME, pyc)
        _add(archive, 'meta.xml', META_XML.format(mod_id=MOD_ID, version=version).encode('utf-8'))
    finally:
        archive.close()
    return out_path


def compile_module():
    if not os.path.isdir(BUILD):
        os.makedirs(BUILD)
    pyc_path = os.path.join(BUILD, 'mod_garage_export.pyc')
    # dfile: the file name shown in tracebacks inside the client's python.log
    py_compile.compile(SOURCE, cfile=pyc_path, dfile='mod_garage_export.py', doraise=True)
    return pyc_path


def find_python27():
    candidates = [['py', '-2.7'], ['python2.7'], ['python2']]
    for command in candidates:
        try:
            output = subprocess.check_output(command + ['-c', 'import sys; print(sys.version_info[:2])'],
                                             stderr=subprocess.STDOUT)
        except (OSError, subprocess.CalledProcessError):
            continue
        if b'(2, 7)' in output:
            return command
    return None


def main():
    if sys.version_info[:2] != (2, 7):
        python27 = find_python27()
        if python27 is None:
            print('Python 2.7 wird zum Kompilieren des Mods gebraucht und wurde nicht gefunden.\n'
                  'Installiere Python 2.7.18 (https://www.python.org/downloads/release/python-2718/)\n'
                  'oder lass das Paket von GitHub Actions bauen (.github/workflows/build-mod.yml).',
                  file=sys.stderr)
            return 1
        return subprocess.call(python27 + [os.path.abspath(__file__)] + sys.argv[1:])

    version = read_version()
    pyc_path = compile_module()
    out_path = build_package(pyc_path, os.path.join(DIST, package_name(version)), version)
    print('Gebaut: %s' % out_path)
    return 0


if __name__ == '__main__':
    sys.exit(main())
