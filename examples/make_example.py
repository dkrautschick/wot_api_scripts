# -*- coding: utf-8 -*-
"""Write examples/beispiel_export.json: a made-up garage in the format of the client mod.

    python examples/make_example.py

Useful for trying the web UI before the mod is installed: enter the path of
the generated file under "Einstellungen" > "Export-Datei des Mods".
The data is invented; it is produced by the mod's own export code from
stand-in objects (tests/fakes.py).
"""
from __future__ import unicode_literals

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from tests import fakes  # noqa: E402  (also puts mod/ on the path)

import mod_garage_export as mod  # noqa: E402


def variant(base, int_cd, tag, name, nation, tier, vehicle_type, premium=False):
    vehicle = base()
    vehicle.intCD, vehicle.name, vehicle.userName, vehicle.shortUserName = int_cd, tag, name, name
    vehicle.nationName, vehicle.level, vehicle.type, vehicle.isPremium = nation, tier, vehicle_type, premium
    return vehicle


def main():
    vehicles = [
        fakes.tiger(),
        fakes.t34(),
        variant(fakes.tiger, 52225, 'germany:G51_Lowe', 'Löwe', 'germany', 8, 'heavyTank', premium=True),
        variant(fakes.tiger, 7169, 'ussr:R45_IS-7', 'IS-7', 'ussr', 10, 'heavyTank'),
        variant(fakes.t34, 2849, 'usa:A34_M24_Chaffee', 'M24 Chaffee', 'usa', 5, 'lightTank'),
        variant(fakes.tiger, 11537, 'germany:G37_Ferdinand', 'Ferdinand', 'germany', 8, 'AT-SPG'),
        variant(fakes.t34, 3649, 'france:F16_Bat_Chatillon155_58', 'Bat.-Châtillon 155 58', 'france', 10, 'SPG'),
    ]
    document = fakes.sample_export()
    document['vehicles'] = mod.build_export(vehicles, items=fakes.Items())['vehicles']
    path = os.path.join(ROOT, 'examples', 'beispiel_export.json')
    mod.write_export(document, path)
    print('Geschrieben: %s' % path)


if __name__ == '__main__':
    main()
