# -*- coding: utf-8 -*-
"""
mod_garage_export -- World of Tanks client mod (Python 2.7).

Writes a JSON snapshot of the player's garage whenever the hangar is shown and
whenever the client finishes syncing its inventory:

    * every vehicle in the garage with modules, equipment (all loadouts),
      consumables, directives, ammunition and per-vehicle statistics
    * the crew of every vehicle with perks and their training level
    * crew members in the barracks and recently dismissed ones
    * the depot: equipment, consumables, directives, ammunition, modules,
      crew books, personal reserves and blueprint fragments
    * account balances (credits, gold, bonds, free experience, premium)

The mod only READS data the client already has and writes one local file.
It does not send anything anywhere and it does not touch battle code.

Output: <preferences dir>/wot_toolset/garage_export_<accountDBID>.json
        (usually %APPDATA%\\Wargaming.net\\WorldOfTanks\\wot_toolset\\)

The data extraction functions below are plain functions that take game
objects, so they can be unit-tested outside the client with stand-ins
(see tests/test_mod_export.py). Everything that imports game modules is
resolved lazily, at call time.
"""
import json
import os
import time
import traceback

MOD_NAME = 'wot_toolset.garage_export'
MOD_VERSION = '1.1.0'
SCHEMA_VERSION = 1

OUTPUT_DIR_NAME = 'wot_toolset'
OUTPUT_FILE_PATTERN = 'garage_export_%s.json'

# Seconds to wait after a sync event before exporting, so that a burst of
# sync events (they come in groups) produces one export, not ten.
EXPORT_DEBOUNCE = 3.0
# How often / how many times to retry while the inventory is not synced yet.
SYNC_RETRY_DELAY = 2.0
SYNC_RETRY_LIMIT = 30
MAX_ERRORS = 50

try:
    text_type = unicode  # noqa: F821  (Python 2)
except NameError:  # Python 3, only used by the unit tests
    text_type = str


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------

def _text(value):
    """Return ``value`` as unicode text. The client hands out UTF-8 byte strings."""
    if value is None:
        return None
    if isinstance(value, text_type):
        return value
    if isinstance(value, bytes):
        return value.decode('utf-8', 'replace')
    try:
        return text_type(value)
    except Exception:
        return None


def _get(obj, path, default=None):
    """``getattr`` along a dotted path; any failure yields ``default``.

    Client internals move between patches. Reading through this helper means a
    renamed attribute costs one missing field instead of the whole export.
    """
    current = obj
    try:
        for name in path.split('.'):
            current = getattr(current, name)
    except Exception:
        return default
    return default if current is None else current


def _call(obj, name, *args):
    """Call ``obj.name(*args)``; any failure yields ``None``."""
    try:
        return getattr(obj, name)(*args)
    except Exception:
        return None


def _num(value):
    """Keep ints and floats, drop everything else (JSON friendly)."""
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (int, float)):
        return value
    try:
        return int(value)
    except Exception:
        return None


def _sorted_texts(values):
    try:
        return sorted(_text(v) for v in values if v)
    except Exception:
        return []


# ---------------------------------------------------------------------------
# artefacts: equipment (optional devices), consumables, directives, shells
# ---------------------------------------------------------------------------

def _device_kind(item):
    if _get(item, 'isModernized', False):
        return 'modernized'
    if _get(item, 'isTrophy', False):
        return 'trophy'
    if _get(item, 'isDeluxe', False):
        return 'deluxe'
    return 'regular'


def dump_artefact(item):
    """Common fields of anything that sits in a vehicle slot."""
    if not item:
        return None
    return {
        'intCD': _num(_get(item, 'intCD')),
        'tag': _text(_get(item, 'name')),
        'name': _text(_get(item, 'userName')),
    }


def dump_opt_device(item):
    data = dump_artefact(item)
    if data is None:
        return None
    data['kind'] = _device_kind(item)
    data['level'] = _num(_get(item, 'level'))
    data['categories'] = _sorted_texts(_get(item, 'descriptor.categories', ()))
    return data


def dump_shell(item):
    data = dump_artefact(item)
    if data is None:
        return None
    data['type'] = _text(_get(item, 'type'))
    data['count'] = _num(_get(item, 'count', 0))
    return data


def _dump_slots(equipment, dumper):
    """One entry per slot; empty slots stay in the list as ``None``."""
    result = []
    if equipment is None:
        return result
    try:
        for item in equipment:
            result.append(dumper(item) if item else None)
    except Exception:
        pass
    return result


def dump_layouts(collector, dumper):
    """Installed items plus every stored loadout of an equipment collector.

    Vehicles with field modifications can hold several loadouts per group;
    ``active`` is the index of the one that is currently mounted.
    """
    result = {'installed': [], 'active': 0, 'setups': []}
    if collector is None:
        return result
    result['installed'] = _dump_slots(_get(collector, 'installed'), dumper)
    layouts = _get(collector, 'setupLayouts')
    result['active'] = _num(_get(layouts, 'layoutIndex', 0)) or 0
    setups = _get(layouts, 'setups', {})
    try:
        for idx in sorted(setups.keys()):
            result['setups'].append(_dump_slots(setups[idx], dumper))
    except Exception:
        pass
    return result


def dump_opt_device_slots(collector):
    """Slot specialisation (firepower, survivability, ...) of each equipment slot."""
    result = []
    slots = _get(collector, 'slots', ())
    try:
        count = len(slots)
    except Exception:
        return result
    for idx in range(count):
        slot = _call(collector, 'getSlot', idx)
        if slot is None:
            result.append({'categories': [], 'isDynamic': False})
            continue
        result.append({
            'categories': _sorted_texts(_get(slot, 'item.categories', ())),
            'isDynamic': bool(_get(slot, 'isDynamic', False)),
        })
    return result


# ---------------------------------------------------------------------------
# crew
# ---------------------------------------------------------------------------

def dump_skill(skill, is_free=False):
    if not skill:
        return None
    return {
        'tag': _text(_get(skill, 'name')),
        'name': _text(_get(skill, 'userName')),
        'level': _num(_get(skill, 'level', 0)),
        'isFree': bool(is_free),
        'isActive': bool(_get(skill, 'isSkillActive', True)),
        'isRelevant': bool(_get(skill, 'isRelevant', True)),
    }


def _nation_name(nation_id):
    try:
        import nations
        return _text(nations.NAMES[nation_id])
    except Exception:
        return None


def dump_tankman(tankman):
    if tankman is None:
        return None
    free_count = _num(_get(tankman, 'selectedFreeSkillsCount', 0)) or 0
    skills = []
    for idx, skill in enumerate(_get(tankman, 'skills', ())):
        dumped = dump_skill(skill, is_free=idx < free_count)
        if dumped is not None:
            skills.append(dumped)

    # Perks of the additional roles a crew member covers (e.g. a commander
    # who is also the radio operator), grouped by that role.
    bonus_skills = {}
    bonus = _get(tankman, 'bonusSkills', {})
    try:
        for role, role_skills in bonus.items():
            bonus_skills[_text(role)] = [dump_skill(s) for s in role_skills]
    except Exception:
        pass

    new_skills = _get(tankman, 'newSkillsCount', (0, 0))
    try:
        new_count, new_last_level = new_skills
    except Exception:
        new_count, new_last_level = 0, 0

    native = _get(tankman, 'vehicleNativeDescr.type')
    return {
        'invID': _num(_get(tankman, 'invID')),
        'name': _text(_get(tankman, 'fullUserName')),
        'rank': _text(_get(tankman, 'rankUserName')),
        'role': _text(_get(tankman, 'role')),
        'roleName': _text(_get(tankman, 'roleUserName')),
        'roleLevel': _num(_get(tankman, 'roleLevel')),
        'nation': _nation_name(_get(tankman, 'nationID')),
        'isFemale': bool(_get(tankman, 'isFemale', False)),
        'isInTank': bool(_get(tankman, 'isInTank', False)),
        'vehicleInvID': _num(_get(tankman, 'vehicleInvID', -1)),
        'nativeVehicle': {
            'intCD': _num(_get(native, 'compactDescr')),
            'name': _text(_get(native, 'userString')),
            'shortName': _text(_get(native, 'shortUserString')),
        },
        # 0.0 .. 1.0, how well the perks work at all
        'skillsEfficiency': _get(tankman, 'skillsEfficiency'),
        # same, but taking into account the vehicle the tankman sits in
        'currentVehicleSkillsEfficiency': _get(tankman, 'currentVehicleSkillsEfficiency'),
        'totalXP': _num(_call(_get(tankman, 'descriptor'), 'totalXP')),
        'freeXP': _num(_get(tankman, 'descriptor.freeXP')),
        'newSkillsCount': _num(new_count) or 0,
        'newSkillLastLevel': _num(new_last_level) or 0,
        'skills': skills,
        'bonusSkills': bonus_skills,
    }


def dump_crew(vehicle):
    """Crew slots of a vehicle in display order; an empty seat has no tankman."""
    result = []
    crew_roles = _get(vehicle, 'descriptor.type.crewRoles', ())
    for entry in _get(vehicle, 'crew', ()):
        try:
            slot_idx, tankman = entry
        except Exception:
            continue
        try:
            roles = [_text(r) for r in crew_roles[slot_idx]]
        except Exception:
            roles = []
        result.append({
            'slot': _num(slot_idx),
            'roles': roles,
            'tankman': dump_tankman(tankman),
        })
    return result


# ---------------------------------------------------------------------------
# vehicles
# ---------------------------------------------------------------------------

def dump_module(module):
    if module is None:
        return None
    return {
        'intCD': _num(_get(module, 'intCD')),
        'tag': _text(_get(module, 'name')),
        'name': _text(_get(module, 'userName')),
        'level': _num(_get(module, 'level')),
    }


# Getters of the client's random-battle statistics block -> key in the export.
STAT_GETTERS = (
    ('battles', 'getBattlesCount'),
    ('wins', 'getWinsCount'),
    ('losses', 'getLossesCount'),
    ('draws', 'getDrawsCount'),
    ('survived', 'getSurvivedBattlesCount'),
    ('xp', 'getXP'),
    ('frags', 'getFragsCount'),
    ('shots', 'getShotsCount'),
    ('hits', 'getHitsCount'),
    ('spotted', 'getSpottedEnemiesCount'),
    ('damageDealt', 'getDamageDealt'),
    ('damageReceived', 'getDamageReceived'),
    ('capturePoints', 'getCapturePoints'),
    ('droppedCapturePoints', 'getDroppedCapturePoints'),
    ('damageAssistedTrack', 'getDamageAssistedTrack'),
    ('damageAssistedRadio', 'getDamageAssistedRadio'),
    ('damageBlockedByArmor', 'getDamageBlockedByArmor'),
    ('avgDamage', 'getAvgDamage'),
    ('avgXP', 'getAvgXP'),
    ('avgFrags', 'getAvgFrags'),
    ('avgDamageReceived', 'getAvgDamageReceived'),
    ('avgDamageBlocked', 'getAvgDamageBlocked'),
    ('hitsEfficiency', 'getHitsEfficiency'),
    ('survivalEfficiency', 'getSurvivalEfficiency'),
    ('maxXP', 'getMaxXp'),
    ('maxFrags', 'getMaxFrags'),
    ('maxDamage', 'getMaxDamage'),
)


def _stat(value):
    """Counts stay whole numbers, averages and rates keep their fraction."""
    if isinstance(value, float):
        return value
    return _num(value)


def dump_stats(items, vehicle):
    """Random battle statistics of one vehicle from the local dossier cache."""
    int_cd = _get(vehicle, 'intCD')
    dossier = _call(items, 'getVehicleDossier', int_cd)
    if dossier is None:
        return None
    random_stats = _call(dossier, 'getRandomStats')
    total_stats = _call(dossier, 'getTotalStats')
    stats = {'markOfMastery': None, 'marksOnGun': None}
    for key, getter in STAT_GETTERS:
        stats[key] = _stat(_call(random_stats, getter))
    try:
        from dossiers2.ui.achievements import MARK_OF_MASTERY_RECORD, MARK_ON_GUN_RECORD
        stats['markOfMastery'] = _num(_call(_call(total_stats, 'getAchievement', MARK_OF_MASTERY_RECORD), 'getValue'))
        stats['marksOnGun'] = _num(_call(_call(random_stats, 'getAchievement', MARK_ON_GUN_RECORD), 'getValue'))
    except Exception:
        pass
    return stats


def dump_post_progression(vehicle):
    """Field modifications: whether the vehicle has them and how far they are."""
    progression = _get(vehicle, 'postProgression')
    if progression is None or not _call(progression, 'isExists'):
        return {'exists': False, 'completion': None, 'receivedSteps': 0, 'totalSteps': 0}
    received = total = 0
    try:
        for step in progression.iterUnorderedSteps():
            total += 1
            if _call(step, 'isReceived'):
                received += 1
    except Exception:
        pass
    completion = _call(progression, 'getCompletion')
    return {
        'exists': True,
        'completion': _text(_get(completion, 'value', completion)),
        'receivedSteps': received,
        'totalSteps': total,
    }


def dump_vehicle_state(vehicle):
    """Settings and condition of a vehicle that are not part of its loadout."""
    state = _call(vehicle, 'getState')
    if isinstance(state, (tuple, list)):
        state = state[0] if state else None
    sell_price = _get(vehicle, 'sellPrices.itemPrice.price')
    return {
        'state': _text(state),
        'isInBattle': bool(_get(vehicle, 'isInBattle', False)),
        'isBroken': bool(_get(vehicle, 'isBroken', False)),
        'isAmmoFull': bool(_get(vehicle, 'isAmmoFull', False)),
        'isFullyElite': bool(_get(vehicle, 'isFullyElite', False)),
        'acceleratedCrewTraining': bool(_get(vehicle, 'isXPToTman', False)),
        'autoRepair': bool(_get(vehicle, 'isAutoRepair', False)),
        'autoLoad': bool(_get(vehicle, 'isAutoLoad', False)),
        'autoEquip': bool(_get(vehicle, 'isAutoEquip', False)),
        'repairCost': _num(_get(vehicle, 'repairCost')),
        'dailyXPFactor': _num(_get(vehicle, 'dailyXPFactor')),
        'rentLeftTime': _num(_get(vehicle, 'rentLeftTime')) if _get(vehicle, 'isRented', False) else None,
        'sellPriceCredits': _num(_get(sell_price, 'credits')),
        'sellPriceGold': _num(_get(sell_price, 'gold')),
    }


def dump_vehicle(vehicle, items=None):
    opt_devices = _get(vehicle, 'optDevices')
    data = {
        'intCD': _num(_get(vehicle, 'intCD')),
        'invID': _num(_get(vehicle, 'invID')),
        'tag': _text(_get(vehicle, 'name')),
        'name': _text(_get(vehicle, 'userName')),
        'shortName': _text(_get(vehicle, 'shortUserName')),
        'nation': _text(_get(vehicle, 'nationName')),
        'tier': _num(_get(vehicle, 'level')),
        'type': _text(_get(vehicle, 'type')),
        'role': _text(_get(vehicle, 'roleLabel')),
        'isPremium': bool(_get(vehicle, 'isPremium', False)),
        'isElite': bool(_get(vehicle, 'isElite', False)),
        'isFavorite': bool(_get(vehicle, 'isFavorite', False)),
        'isRented': bool(_get(vehicle, 'isRented', False)),
        'isCrewFull': bool(_get(vehicle, 'isCrewFull', False)),
        'xp': _num(_get(vehicle, 'xp', 0)),
        'modules': {
            'gun': dump_module(_get(vehicle, 'gun')),
            'turret': dump_module(_get(vehicle, 'turret')) if _get(vehicle, 'hasTurrets', True) else None,
            'engine': dump_module(_get(vehicle, 'engine')),
            'chassis': dump_module(_get(vehicle, 'chassis')),
            'radio': dump_module(_get(vehicle, 'radio')),
        },
        'equipment': dump_layouts(opt_devices, dump_opt_device),
        'equipmentSlots': dump_opt_device_slots(opt_devices),
        'consumables': dump_layouts(_get(vehicle, 'consumables'), dump_artefact),
        'directives': dump_layouts(_get(vehicle, 'battleBoosters'), dump_artefact),
        'shells': dump_layouts(_get(vehicle, 'shells'), dump_shell),
        'crew': dump_crew(vehicle),
        'stats': dump_stats(items, vehicle) if items is not None else None,
        'fieldModifications': dump_post_progression(vehicle),
        'condition': dump_vehicle_state(vehicle),
    }
    return data


def dump_depot_items(collection):
    """Unmounted items of one kind lying in the depot, with their amount."""
    result = []
    if collection is None:
        return result
    try:
        values = list(collection.values())
    except Exception:
        return result
    for item in values:
        count = _num(_get(item, 'inventoryCount', 0)) or 0
        if count <= 0:
            continue
        entry = dump_opt_device(item) if _get(item, 'isRegular') is not None else dump_artefact(item)
        if entry is None:
            continue
        entry['count'] = count
        result.append(entry)
    result.sort(key=lambda e: e.get('name') or u'')
    return result


def dump_inventory_counts(items, type_id, dumper=None):
    """Depot stock of a simple item type (shells, modules), read from the
    inventory itself so that only owned items are turned into objects."""
    result = []
    counts = _call(_get(items, 'inventory'), 'getItems', type_id)
    if not isinstance(counts, dict):
        return result
    for int_cd, count in counts.items():
        count = _num(count) or 0
        if count <= 0:
            continue
        item = _call(items, 'getItemByCD', int_cd)
        entry = (dumper or dump_artefact)(item) if item is not None else None
        if entry is None:
            entry = {'intCD': _num(int_cd), 'tag': None, 'name': None}
        entry['count'] = count
        entry['level'] = _num(_get(item, 'level'))
        result.append(entry)
    result.sort(key=lambda e: e.get('name') or u'')
    return result


def dump_crew_books(collection):
    result = []
    try:
        values = list(collection.values())
    except Exception:
        return result
    for book in values:
        count = _num(_call(book, 'getFreeCount')) or 0
        if count <= 0:
            continue
        result.append({
            'intCD': _num(_get(book, 'intCD')),
            'name': _text(_get(book, 'userName')),
            'type': _text(_call(book, 'getBookType')),
            'nation': _text(_call(book, 'getNation')),
            'xp': _num(_call(book, 'getXP')),
            'count': count,
        })
    result.sort(key=lambda e: e.get('name') or u'')
    return result


def dump_reserves(boosters):
    """Personal reserves on the account."""
    result = []
    try:
        values = list(boosters.values())
    except Exception:
        return result
    for booster in values:
        count = _num(_get(booster, 'count', 0)) or 0
        if count <= 0:
            continue
        result.append({
            'id': _num(_get(booster, 'boosterID')),
            'name': _text(_get(booster, 'userName')),
            'type': _text(_call(booster, 'getTypeAsString')),
            'effectValue': _num(_get(booster, 'effectValue')),
            'effectTime': _num(_get(booster, 'effectTime')),
            'count': count,
        })
    result.sort(key=lambda e: e.get('name') or u'')
    return result


def dump_blueprints(blueprints):
    national = {}
    data = _call(blueprints, 'getAllNationalFragmentsData') or {}
    try:
        for nation_id, count in data.items():
            national[_nation_name(nation_id) or _text(nation_id)] = _num(count)
    except Exception:
        pass
    return {'universal': _num(_call(blueprints, 'getIntelligenceCount')), 'national': national}


def dump_balances(stats):
    """Currencies and account-wide numbers from the client's stats requester."""
    return {
        'credits': _num(_get(stats, 'credits')),
        'gold': _num(_get(stats, 'gold')),
        'bonds': _num(_get(stats, 'crystal')),
        'freeXP': _num(_get(stats, 'freeXP')),
        'equipCoin': _num(_get(stats, 'equipCoin')),
        'isPremium': bool(_get(stats, 'isPremium', False)),
        'premiumExpiresAt': _num(_get(stats, 'activePremiumExpiryTime')),
        'vehicleSlots': _num(_get(stats, 'vehicleSlots')),
        'barracksBerths': _num(_get(stats, 'tankmenBerthsCount')),
        'globalRating': _num(_get(stats, 'globalRating')),
    }


def build_export(vehicles, barracks=(), depot=None, items=None, meta=None):
    """Assemble the export document from already fetched game objects."""
    errors = []
    dumped = []
    for vehicle in vehicles:
        try:
            dumped.append(dump_vehicle(vehicle, items))
        except Exception:
            if len(errors) < MAX_ERRORS:
                errors.append(u'vehicle %s: %s' % (_text(_get(vehicle, 'name', '?')), _text(traceback.format_exc(limit=3))))
    dumped.sort(key=lambda v: (-(v.get('tier') or 0), v.get('nation') or u'', v.get('name') or u''))

    tankmen = []
    for tankman in barracks:
        try:
            tankmen.append(dump_tankman(tankman))
        except Exception:
            if len(errors) < MAX_ERRORS:
                errors.append(u'tankman: %s' % _text(traceback.format_exc(limit=3)))

    document = {
        'schema': SCHEMA_VERSION,
        'source': 'client',
        'mod': {'name': MOD_NAME, 'version': MOD_VERSION},
        'exportedAt': int(time.time()),
        'vehicles': dumped,
        'barracks': tankmen,
        'depot': depot or {},
        'errors': errors,
    }
    document.update(meta or {})
    return document


def write_export(document, path):
    """Write atomically: a reader never sees a half-written file."""
    directory = os.path.dirname(path)
    if directory and not os.path.isdir(directory):
        os.makedirs(directory)
    payload = json.dumps(document, ensure_ascii=True, indent=1, sort_keys=True)
    if not isinstance(payload, bytes):
        payload = payload.encode('ascii')
    tmp_path = path + '.tmp'
    with open(tmp_path, 'wb') as handle:
        handle.write(payload)
    if os.path.exists(path):
        os.remove(path)  # os.rename does not overwrite on Windows
    os.rename(tmp_path, path)
    return path


# ---------------------------------------------------------------------------
# game glue -- everything below needs the running client
# ---------------------------------------------------------------------------

_state = {
    'callbackID': None,
    'subscribed': False,
    'retries': 0,
    'lastPath': None,
}


def _log(message):
    try:
        from debug_utils import LOG_NOTE
        LOG_NOTE('[%s] %s' % (MOD_NAME, message))
    except Exception:
        pass


def _log_exception():
    try:
        from debug_utils import LOG_CURRENT_EXCEPTION
        LOG_CURRENT_EXCEPTION()
    except Exception:
        pass


def _items_cache():
    from helpers import dependency
    from skeletons.gui.shared import IItemsCache
    return dependency.instance(IItemsCache)


def _output_dir():
    try:
        from helpers import getPreferencesDirPath
        base = getPreferencesDirPath()
    except Exception:
        base = os.path.join('.', 'mods', 'configs')
    return os.path.join(base, OUTPUT_DIR_NAME)


def _client_meta():
    meta = {'account': {}, 'client': {}}
    try:
        import BigWorld
        player = BigWorld.player()
        meta['account']['name'] = _text(getattr(player, 'name', None))
        meta['account']['databaseID'] = _num(getattr(player, 'databaseID', None))
    except Exception:
        pass
    try:
        from constants import AUTH_REALM
        meta['client']['realm'] = _text(AUTH_REALM)
    except Exception:
        pass
    try:
        from helpers import getClientVersion
        meta['client']['version'] = _text(getClientVersion())
    except Exception:
        pass
    try:
        from helpers import getClientLanguage
        meta['client']['language'] = _text(getClientLanguage())
    except Exception:
        pass
    return meta


def _collect():
    from gui.shared.gui_items import GUI_ITEM_TYPE
    from gui.shared.utils.requesters import REQ_CRITERIA

    items = _items_cache().items
    vehicles = list(items.getVehicles(REQ_CRITERIA.INVENTORY).values())

    barracks = []
    try:
        # The read-only variant is a list the client keeps cached; building
        # every tankman anew on each export would stall the hangar briefly.
        getter = getattr(items, 'getInventoryTankmenRO', None) or items.getInventoryTankmen
        for tankman in getter().values():
            if not tankman.isInTank:
                barracks.append(tankman)
    except Exception:
        _log_exception()

    depot = {}
    for key, type_id in (('equipment', GUI_ITEM_TYPE.OPTIONALDEVICE),
                         ('consumables', GUI_ITEM_TYPE.EQUIPMENT),
                         ('directives', GUI_ITEM_TYPE.BATTLE_BOOSTER)):
        try:
            # onlyWithPrices=False: equipment bought for bonds or earned as a
            # reward has no shop price and would be left out otherwise.
            depot[key] = dump_depot_items(items.getItems(type_id, REQ_CRITERIA.INVENTORY, onlyWithPrices=False))
        except Exception:
            _log_exception()
            depot[key] = []

    for key, type_ids in (('shells', (GUI_ITEM_TYPE.SHELL,)),
                          ('modules', (GUI_ITEM_TYPE.GUN, GUI_ITEM_TYPE.TURRET, GUI_ITEM_TYPE.ENGINE,
                                       GUI_ITEM_TYPE.CHASSIS, GUI_ITEM_TYPE.RADIO))):
        depot[key] = []
        for type_id in type_ids:
            try:
                dumper = dump_shell if key == 'shells' else dump_artefact
                depot[key].extend(dump_inventory_counts(items, type_id, dumper))
            except Exception:
                _log_exception()
    try:
        depot['crewBooks'] = dump_crew_books(
            items.getItems(GUI_ITEM_TYPE.CREW_BOOKS, REQ_CRITERIA.CREW_ITEM.IN_ACCOUNT, onlyWithPrices=False))
    except Exception:
        _log_exception()
        depot['crewBooks'] = []
    try:
        from skeletons.gui.goodies import IGoodiesCache
        from helpers import dependency
        goodies = dependency.instance(IGoodiesCache)
        depot['reserves'] = dump_reserves(goodies.getBoosters(REQ_CRITERIA.BOOSTER.IN_ACCOUNT))
    except Exception:
        _log_exception()
        depot['reserves'] = []
    depot['blueprints'] = dump_blueprints(_get(items, 'blueprints'))

    meta = _client_meta()
    meta['balances'] = dump_balances(_get(items, 'stats'))
    try:
        meta['dismissed'] = [dump_tankman(t) for t in items.getDismissedTankmen().values()]
    except Exception:
        _log_exception()
        meta['dismissed'] = []
    return build_export(vehicles, barracks, depot, items, meta)


def _in_hangar():
    try:
        import BigWorld
        from PlayerEvents import g_playerEvents
        return bool(g_playerEvents.isPlayerEntityChanging is False and
                    BigWorld.player().__class__.__name__ == 'PlayerAccount')
    except Exception:
        return False


def _do_export():
    _state['callbackID'] = None
    if not _in_hangar():
        return
    try:
        cache = _items_cache()
        if not cache.isSynced():
            if _state['retries'] < SYNC_RETRY_LIMIT:
                _state['retries'] += 1
                _schedule(SYNC_RETRY_DELAY)
            return
        _state['retries'] = 0
        document = _collect()
        account_id = document.get('account', {}).get('databaseID') or 'unknown'
        path = os.path.join(_output_dir(), OUTPUT_FILE_PATTERN % account_id)
        write_export(document, path)
        if _state['lastPath'] != path:
            _state['lastPath'] = path
            _log('garage export written to %s' % path)
    except Exception:
        _log('garage export failed')
        _log_exception()


def _schedule(delay=EXPORT_DEBOUNCE):
    try:
        import BigWorld
        if _state['callbackID'] is not None:
            BigWorld.cancelCallback(_state['callbackID'])
        _state['callbackID'] = BigWorld.callback(delay, _do_export)
    except Exception:
        _log_exception()


def _on_sync_completed(*_args, **_kwargs):
    _schedule()


def _on_account_show_gui(*_args, **_kwargs):
    if not _state['subscribed']:
        try:
            _items_cache().onSyncCompleted += _on_sync_completed
            _state['subscribed'] = True
        except Exception:
            _log_exception()
    _state['retries'] = 0
    _schedule()


def init():
    """Called by the client's mod loader (gui.mods) once at start-up."""
    try:
        from PlayerEvents import g_playerEvents
        g_playerEvents.onAccountShowGUI += _on_account_show_gui
        _log('v%s loaded' % MOD_VERSION)
    except Exception:
        _log_exception()


def fini():
    """Called by the client's mod loader on shutdown."""
    try:
        from PlayerEvents import g_playerEvents
        g_playerEvents.onAccountShowGUI -= _on_account_show_gui
    except Exception:
        pass
    if _state['subscribed']:
        try:
            _items_cache().onSyncCompleted -= _on_sync_completed
        except Exception:
            pass
        _state['subscribed'] = False
    if _state['callbackID'] is not None:
        try:
            import BigWorld
            BigWorld.cancelCallback(_state['callbackID'])
        except Exception:
            pass
        _state['callbackID'] = None
