# -*- coding: utf-8 -*-
"""
mod_garage_export -- World of Tanks client mod (Python 2.7).

Writes a JSON snapshot of the player's garage whenever the hangar is shown and
whenever the client finishes syncing its inventory:

    * every vehicle in the garage with modules, equipment (all loadouts),
      consumables, directives, ammunition and per-vehicle statistics
    * the crew of every vehicle with perks and their training level
    * crew members in the barracks
    * unmounted equipment, consumables and directives in the depot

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
MOD_VERSION = '1.0.0'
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


def dump_stats(items, vehicle):
    """Random battle statistics of one vehicle from the local dossier cache."""
    int_cd = _get(vehicle, 'intCD')
    dossier = _call(items, 'getVehicleDossier', int_cd)
    if dossier is None:
        return None
    random_stats = _call(dossier, 'getRandomStats')
    total_stats = _call(dossier, 'getTotalStats')
    stats = {
        'battles': _num(_call(random_stats, 'getBattlesCount')),
        'wins': _num(_call(random_stats, 'getWinsCount')),
        'avgDamage': _call(random_stats, 'getAvgDamage'),
        'avgXP': _call(random_stats, 'getAvgXP'),
        'markOfMastery': None,
        'marksOnGun': None,
    }
    try:
        from dossiers2.ui.achievements import MARK_OF_MASTERY_RECORD, MARK_ON_GUN_RECORD
        stats['markOfMastery'] = _num(_call(_call(total_stats, 'getAchievement', MARK_OF_MASTERY_RECORD), 'getValue'))
        stats['marksOnGun'] = _num(_call(_call(random_stats, 'getAchievement', MARK_ON_GUN_RECORD), 'getValue'))
    except Exception:
        pass
    return stats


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

    return build_export(vehicles, barracks, depot, items, _client_meta())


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
