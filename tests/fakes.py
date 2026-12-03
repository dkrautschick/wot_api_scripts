# -*- coding: utf-8 -*-
"""Stand-ins for the client's GUI item classes.

They carry the attributes the mod reads from the real classes
(gui.shared.gui_items.Vehicle, Tankman, artefacts, vehicle_equipment) so the
export code can run outside the game. Runs under Python 2.7 and 3.
"""
from __future__ import unicode_literals

import os
import sys
from collections import OrderedDict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'mod'))


class Obj(object):
    """Attribute bag."""

    def __init__(self, **attrs):
        for key, value in attrs.items():
            setattr(self, key, value)


def artefact(int_cd, tag, name, **extra):
    return Obj(intCD=int_cd, name=tag, userName=name, **extra)


def opt_device(int_cd, tag, name, categories=(), kind='regular', level=1, count=0):
    return artefact(
        int_cd, tag, name,
        isDeluxe=kind == 'deluxe', isTrophy=kind == 'trophy', isModernized=kind == 'modernized',
        isRegular=kind == 'regular', level=level, inventoryCount=count,
        descriptor=Obj(categories=set(categories)))


class Equipment(object):
    """Like _Equipment: iterating yields an item or None per slot."""

    def __init__(self, items):
        self._items = list(items)

    def __iter__(self):
        return iter(self._items)

    def __len__(self):
        return len(self._items)


class Collector(object):
    """Like _EquipmentCollector / _OptDevicesCollector."""

    def __init__(self, setups, active=0, slots=()):
        self.installed = Equipment(setups[active])
        self.setupLayouts = Obj(
            layoutIndex=active,
            setups=dict((idx, Equipment(items)) for idx, items in enumerate(setups)))
        self.slots = list(slots)

    def getSlot(self, idx):
        return Obj(item=self.slots[idx], isDynamic=False)


def skill(tag, name, level=100, active=True):
    return Obj(name=tag, userName=name, level=level, isSkillActive=active, isRelevant=True)


def tankman(inv_id, name, role, skills=(), bonus=None, in_tank=True, efficiency=1.0, free=0,
            native_cd=5377, native_name='Tiger I', nation_id=1):
    descriptor = Obj(freeXP=1234)
    descriptor.totalXP = lambda: 987654
    return Obj(
        invID=inv_id, fullUserName=name, rankUserName='Leutnant', role=role,
        roleUserName=role.capitalize(), roleLevel=100, nationID=nation_id, isFemale=False,
        isInTank=in_tank, vehicleInvID=7 if in_tank else -1,
        vehicleNativeDescr=Obj(type=Obj(compactDescr=native_cd, userString=native_name, shortUserString=native_name)),
        skillsEfficiency=efficiency, currentVehicleSkillsEfficiency=efficiency if in_tank else None,
        descriptor=descriptor, newSkillsCount=(0, 0), selectedFreeSkillsCount=free,
        skills=list(skills), bonusSkills=bonus or OrderedDict())


def module(int_cd, tag, name, level):
    return Obj(intCD=int_cd, name=tag, userName=name, level=level)


def tiger():
    """A fully equipped vehicle with a complete crew and two equipment loadouts."""
    rammer = opt_device(1, 'tankRammer', 'Geschützansetzer', ['firepower'])
    vents = opt_device(2, 'improvedVentilation', 'Verbesserte Lüftung', ['survivability'], kind='deluxe')
    optics = opt_device(3, 'coatedOptics', 'Entspiegelte Optik', ['scouting'])
    hardening = opt_device(4, 'improvedConfiguration', 'Verbesserte Härtung', ['survivability'])
    slots = [Obj(categories={'firepower'}), Obj(categories={'survivability'}), Obj(categories=set())]
    commander = tankman(
        11, 'Otto Bäcker', 'commander',
        skills=[skill('commander_sixthSense', 'Sechster Sinn'), skill('brotherhood', 'Waffenbrüder', 63)],
        bonus=OrderedDict([('radioman', [skill('radioman_finder', 'Funkpeilung', 40), None])]), free=1)
    gunner = tankman(12, 'Karl Weiß', 'gunner', skills=[skill('gunner_smoothTurret', 'Ruhige Hand')])
    return Obj(
        intCD=5377, invID=7, name='germany:G04_PzVI_Tiger_I', userName='Tiger I', shortUserName='Tiger I',
        nationName='germany', level=7, type='heavyTank', roleLabel='role_HT_universal',
        isPremium=False, isElite=True, isFavorite=True, isRented=False, isCrewFull=False, xp=4200,
        hasTurrets=True,
        gun=module(21, '_88mm_KwK_43_L71', '8,8 cm Kw.K. 43 L/71', 8),
        turret=module(22, 'Tiger_I_Turm_2', 'Pz.Kpfw. Tiger Ausf. E', 7),
        engine=module(23, 'Maybach_HL_230_TRM_P45', 'Maybach HL 230 TRM P45', 8),
        chassis=module(24, 'Tiger_I_2', 'Pz.Kpfw. Tiger Ausf. E', 7),
        radio=module(25, 'FuG_12', 'FuG 12', 9),
        optDevices=Collector([[rammer, vents, optics], [rammer, hardening, None]], slots=slots),
        consumables=Collector([[artefact(31, 'smallRepairkit', 'Kleiner Reparaturkasten'),
                                artefact(32, 'smallMedkit', 'Kleiner Verbandkasten'), None]]),
        battleBoosters=Collector([[None]]),
        shells=Collector([[artefact(41, '_88mm_PzGr_39_43', 'Pzgr. 39/43', type='ARMOR_PIERCING', count=60),
                           artefact(42, '_88mm_PzGr_40_43', 'Pzgr. 40/43', type='ARMOR_PIERCING_CR', count=20)]]),
        descriptor=Obj(type=Obj(crewRoles=[('commander', 'radioman'), ('gunner',), ('driver',), ('loader',)])),
        crew=[(0, commander), (1, gunner), (2, None), (3, None)],
        postProgression=PostProgression(), getState=lambda: ('undamaged', 'info'),
        isXPToTman=True, isAutoRepair=True, isAutoLoad=True, isAutoEquip=False, repairCost=0,
        isInBattle=False, isBroken=False, isAmmoFull=True, isFullyElite=True, dailyXPFactor=2,
        sellPrices=Obj(itemPrice=Obj(price=Obj(credits=695000, gold=0))))


def broken_vehicle():
    """What an item looks like after a patch renamed half of its attributes."""
    return Obj(intCD=1, userName='T-34', level=5)


class Dossier(object):
    def getRandomStats(self):
        stats = Obj()
        stats.getBattlesCount = lambda: 200
        stats.getWinsCount = lambda: 110
        stats.getLossesCount = lambda: 85
        stats.getSurvivedBattlesCount = lambda: 70
        stats.getDamageDealt = lambda: 246900
        stats.getAvgDamage = lambda: 1234.5
        stats.getAvgXP = lambda: 678.9
        stats.getMaxDamage = lambda: 4321
        return stats

    def getTotalStats(self):
        return Obj()


class Step(object):
    def __init__(self, received):
        self._received = received

    def isReceived(self):
        return self._received


class PostProgression(object):
    """Like PostProgressionItem: field modifications of one vehicle."""

    def __init__(self, received=3, total=8):
        self._steps = [Step(i < received) for i in range(total)]

    def isExists(self):
        return True

    def iterUnorderedSteps(self):
        return iter(self._steps)

    def getCompletion(self):
        return Obj(value='partial')


class Inventory(object):
    def __init__(self, counts):
        self._counts = counts

    def getItems(self, type_id, int_cd=None):
        return self._counts.get(type_id)


class Items(object):
    """Like ItemsRequester, as far as the mod uses it."""
    SHELLS = 10

    def __init__(self):
        self.inventory = Inventory({self.SHELLS: {41: 120, 42: 0, 777: 5}})
        self._by_cd = {41: artefact(41, '_88mm_PzGr_39_43', 'Pzgr. 39/43', type='ARMOR_PIERCING', count=0, level=8)}

    def getVehicleDossier(self, int_cd):
        return Dossier()

    def getItemByCD(self, int_cd):
        return self._by_cd.get(int_cd)


def t34():
    """A second vehicle: no turret module data, one seat filled, nothing mounted."""
    driver = tankman(21, 'Iwan Petrow', 'driver', skills=[skill('driver_virtuoso', 'Kupplungsmeister', 12)],
                     native_cd=1, native_name='T-34', nation_id=0, efficiency=0.75)
    return Obj(
        intCD=1, invID=3, name='ussr:R04_T-34', userName='T-34', shortUserName='T-34',
        nationName='ussr', level=5, type='mediumTank', roleLabel='role_MT_universal',
        isPremium=False, isElite=False, isFavorite=False, isRented=False, isCrewFull=False, xp=0,
        hasTurrets=True,
        gun=module(51, '_76mm_S-54', '76 mm S-54', 5), turret=module(52, 'T-34_mod_1942', 'T-34 mod. 1942', 5),
        engine=module(53, 'V-2-34', 'W-2-34', 6), chassis=module(54, 'T-34_mod_1943', 'T-34 mod. 1943', 5),
        radio=module(55, '_9R', '9R', 4),
        optDevices=Collector([[None, None]], slots=[Obj(categories=set()), Obj(categories=set())]),
        consumables=Collector([[None, None, None]]),
        battleBoosters=Collector([[None]]),
        shells=Collector([[]]),
        descriptor=Obj(type=Obj(crewRoles=[('commander',), ('gunner',), ('driver',), ('loader', 'radioman')])),
        crew=[(0, None), (1, None), (2, driver), (3, None)])


def sample_export():
    """A complete export document as the mod would write it."""
    import mod_garage_export as mod
    book = Obj(intCD=61, userName='Ausbildungshandbuch (Deutschland)')
    book.getFreeCount = lambda: 4
    book.getBookType = lambda: 'crewBook'
    book.getNation = lambda: 'germany'
    book.getXP = lambda: 100000
    reserve = Obj(boosterID=5031, userName='+50 % Erfahrung', count=7, effectValue=50, effectTime=3600)
    reserve.getTypeAsString = lambda: 'booster_xp'
    blueprints = Obj()
    blueprints.getIntelligenceCount = lambda: 42
    blueprints.getAllNationalFragmentsData = lambda: {'germany': 12, 'ussr': 3}
    depot = {
        'equipment': mod.dump_depot_items({1: opt_device(5, 'camouflageNet', 'Tarnnetz', count=3)}),
        'consumables': mod.dump_depot_items({1: artefact(33, 'handExtinguishers', 'Handfeuerlöscher', inventoryCount=12)}),
        'directives': [],
        'shells': mod.dump_inventory_counts(Items(), Items.SHELLS, mod.dump_shell),
        'modules': [],
        'crewBooks': mod.dump_crew_books({1: book}),
        'reserves': mod.dump_reserves({1: reserve}),
        'blueprints': mod.dump_blueprints(blueprints),
    }
    balances = mod.dump_balances(Obj(credits=12345678, gold=2500, crystal=9100, freeXP=345678, equipCoin=12,
                                     isPremium=True, activePremiumExpiryTime=1800000000, vehicleSlots=180,
                                     tankmenBerthsCount=60, globalRating=7890))
    return mod.build_export(
        [tiger(), t34()],
        barracks=[tankman(99, 'Hans Müller', 'loader', in_tank=False,
                          skills=[skill('loader_pedant', 'Sicheres Verstauen')])],
        depot=depot, items=Items(),
        meta={'account': {'name': 'Tester', 'databaseID': 500123},
              'client': {'realm': 'EU', 'version': 'v.2.4.2.1 #1011', 'language': 'de'},
              'balances': balances,
              'dismissed': [mod.dump_tankman(tankman(77, 'Fritz Lang', 'gunner', in_tank=False))]})
