# -*- coding: utf-8 -*-
"""The client mod's export logic, run against stand-in game objects.

Runs under Python 3 and under Python 2.7 (the interpreter of the game client).
"""
from __future__ import unicode_literals

import io
import json
import os
import shutil
import tempfile
import unittest

from tests import fakes

import mod_garage_export as mod


class ExportTest(unittest.TestCase):

    def setUp(self):
        self.document = mod.build_export(
            [fakes.tiger()],
            barracks=[fakes.tankman(99, 'Hans Müller', 'driver', in_tank=False)],
            depot={'equipment': mod.dump_depot_items({1: fakes.opt_device(5, 'camouflageNet', 'Tarnnetz', count=3),
                                                      2: fakes.opt_device(6, 'stereoscope', 'Scherenfernrohr', count=0)})},
            items=fakes.Items(),
            meta={'account': {'name': 'Tester', 'databaseID': 500123}})
        self.tiger = self.document['vehicles'][0]

    def test_document_frame(self):
        self.assertEqual(self.document['schema'], 1)
        self.assertEqual(self.document['source'], 'client')
        self.assertEqual(self.document['account']['databaseID'], 500123)
        self.assertEqual(self.document['errors'], [])

    def test_vehicle_basics(self):
        self.assertEqual(self.tiger['intCD'], 5377)
        self.assertEqual(self.tiger['name'], 'Tiger I')
        self.assertEqual(self.tiger['nation'], 'germany')
        self.assertEqual(self.tiger['tier'], 7)
        self.assertEqual(self.tiger['type'], 'heavyTank')
        self.assertEqual(self.tiger['modules']['gun']['name'], '8,8 cm Kw.K. 43 L/71')

    def test_equipment_keeps_slot_order_and_empty_slots(self):
        equipment = self.tiger['equipment']
        self.assertEqual([e['name'] for e in equipment['installed']],
                         ['Geschützansetzer', 'Verbesserte Lüftung', 'Entspiegelte Optik'])
        self.assertEqual(equipment['installed'][1]['kind'], 'deluxe')
        self.assertEqual(equipment['installed'][0]['categories'], ['firepower'])
        # second loadout: last slot is empty and stays in place as None
        self.assertEqual(len(equipment['setups']), 2)
        self.assertIsNone(equipment['setups'][1][2])
        self.assertEqual(equipment['setups'][1][1]['name'], 'Verbesserte Härtung')
        self.assertEqual(self.tiger['equipmentSlots'][0], {'categories': ['firepower'], 'isDynamic': False})

    def test_consumables_directives_shells(self):
        self.assertEqual([c and c['tag'] for c in self.tiger['consumables']['installed']],
                         ['smallRepairkit', 'smallMedkit', None])
        self.assertEqual(self.tiger['directives']['installed'], [None])
        self.assertEqual([(s['name'], s['count']) for s in self.tiger['shells']['installed']],
                         [('Pzgr. 39/43', 60), ('Pzgr. 40/43', 20)])

    def test_crew_with_skills(self):
        crew = self.tiger['crew']
        self.assertEqual(len(crew), 4)
        commander = crew[0]
        self.assertEqual(commander['roles'], ['commander', 'radioman'])
        tankman = commander['tankman']
        self.assertEqual(tankman['name'], 'Otto Bäcker')
        self.assertEqual([(s['name'], s['level'], s['isFree']) for s in tankman['skills']],
                         [('Sechster Sinn', 100, True), ('Waffenbrüder', 63, False)])
        # perks of the second role; an unused perk slot stays as None
        self.assertEqual(tankman['bonusSkills']['radioman'][0]['name'], 'Funkpeilung')
        self.assertIsNone(tankman['bonusSkills']['radioman'][1])
        self.assertEqual(tankman['totalXP'], 987654)
        # empty seats are reported, not dropped
        self.assertIsNone(crew[2]['tankman'])
        self.assertEqual(crew[2]['roles'], ['driver'])

    def test_stats(self):
        stats = self.tiger['stats']
        self.assertEqual((stats['battles'], stats['wins'], stats['losses'], stats['survived']), (200, 110, 85, 70))
        self.assertEqual(stats['avgDamage'], 1234.5)           # averages keep their fraction
        self.assertEqual(stats['maxDamage'], 4321)
        self.assertIsNone(stats['shots'])                      # getter missing in this client: field stays empty

    def test_field_modifications_and_condition(self):
        self.assertEqual(self.tiger['fieldModifications'],
                         {'exists': True, 'completion': 'partial', 'receivedSteps': 3, 'totalSteps': 8})
        condition = self.tiger['condition']
        self.assertEqual(condition['state'], 'undamaged')
        self.assertTrue(condition['acceleratedCrewTraining'])
        self.assertEqual(condition['sellPriceCredits'], 695000)
        self.assertIsNone(condition['rentLeftTime'])
        # a vehicle without field modifications
        t34 = mod.dump_vehicle(fakes.t34())
        self.assertEqual(t34['fieldModifications']['exists'], False)

    def test_full_depot_and_balances(self):
        document = fakes.sample_export()
        depot = document['depot']
        # only owned shells; an id the client cannot resolve is kept with its count
        self.assertEqual([(s['name'], s['count']) for s in depot['shells']], [(None, 5), ('Pzgr. 39/43', 120)])
        self.assertEqual(depot['shells'][1]['type'], 'ARMOR_PIERCING')
        self.assertEqual(depot['crewBooks'][0]['count'], 4)
        self.assertEqual((depot['reserves'][0]['name'], depot['reserves'][0]['count']), ('+50 % Erfahrung', 7))
        self.assertEqual(depot['blueprints'], {'universal': 42, 'national': {'germany': 12, 'ussr': 3}})
        self.assertEqual(document['balances']['bonds'], 9100)
        self.assertEqual(document['balances']['premiumExpiresAt'], 1800000000)
        self.assertEqual(document['dismissed'][0]['name'], 'Fritz Lang')

    def test_barracks_and_depot(self):
        self.assertEqual(self.document['barracks'][0]['name'], 'Hans Müller')
        self.assertFalse(self.document['barracks'][0]['isInTank'])
        # items with a count of zero are not in the depot
        self.assertEqual([(e['name'], e['count']) for e in self.document['depot']['equipment']], [('Tarnnetz', 3)])

    def test_renamed_attributes_cost_fields_not_the_export(self):
        document = mod.build_export([fakes.broken_vehicle(), fakes.tiger()])
        self.assertEqual(len(document['vehicles']), 2)
        t34 = [v for v in document['vehicles'] if v['intCD'] == 1][0]
        self.assertEqual(t34['name'], 'T-34')
        self.assertIsNone(t34['nation'])
        self.assertEqual(t34['crew'], [])
        self.assertEqual(t34['equipment'], {'installed': [], 'active': 0, 'setups': []})

    def test_byte_strings_from_the_client_become_text(self):
        vehicle = fakes.tiger()
        vehicle.userName = 'Löwe'.encode('utf-8')        # the client returns UTF-8 bytes
        vehicle.shortUserName = b'\xff\xfekaputt'       # not valid UTF-8
        dumped = mod.dump_vehicle(vehicle)
        self.assertEqual(dumped['name'], 'Löwe')
        self.assertIn('kaputt', dumped['shortName'])

    def test_write_is_valid_json_and_replaces_old_file(self):
        folder = tempfile.mkdtemp()
        try:
            path = os.path.join(folder, 'sub', 'garage_export_500123.json')
            mod.write_export({'schema': 1, 'old': True}, path)
            mod.write_export(self.document, path)
            with io.open(path, 'r', encoding='utf-8') as handle:
                loaded = json.load(handle)
            self.assertEqual(loaded['vehicles'][0]['crew'][0]['tankman']['name'], 'Otto Bäcker')
            self.assertNotIn('old', loaded)
            self.assertEqual(os.listdir(os.path.dirname(path)), ['garage_export_500123.json'])
        finally:
            shutil.rmtree(folder)

    def test_loader_entry_points_exist_and_survive_missing_game(self):
        # gui.mods calls init() and fini(); outside the client they must not raise.
        mod.init()
        mod.fini()


if __name__ == '__main__':
    unittest.main()
