"""Execute bounded sections of emitted campaign bytecode with explicit engine fixtures.

WARNING — DO NOT WRITE NEW TESTS AGAINST `campaign_probe.py`.
This harness is frozen for a small allowlisted set of legacy/contract checks only.
Adding any new `test_*.py` file that imports `campaign_probe` is forbidden by the
repository Testing Policy (CLAUDE.md, ai-mod/README.md) and fails `tools/check_test_policy.py`.
Bytecode/section validity across both boots is checked automatically by `tools/bcheck.py`
and `tools/namecheck.py`; live matches (`mod.cmd match`) are the ONLY judge of AI play.
"""
import contextlib
import copy
import math
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import bcheck
import boot
import logschema
from crashlink.core import Enum as HlEnum
from inject import FB
from rules import common


class Obj(dict):
    __hash__ = object.__hash__
    __eq__ = object.__eq__
    __ne__ = object.__ne__


class ClassRef(str):
    """A class object read with GetGlobal. $Std.isOfType(obj, it) is obj's `_cls` (default: it, so a fixture that
    names no class passes as the class the code asks about)."""


class Throw(Exception):
    """A handler raises it to throw `value` from the called function: the innermost open Trap catches it."""

    def __init__(self, value=None):
        super().__init__(value)
        self.value = value


@contextlib.contextmanager
def _capture(wanted, frames):
    """frames[name] = the locals of each `wanted` function at its (last) return (build_agate: one per build, see below). sys.monitoring, not sys.setprofile: a
    profile hook runs on every Python call and made one build 13 -> 22 s; here every other function's return location
    is disabled at its first return."""
    mon = sys.monitoring
    tool = next(i for i in (mon.PROFILER_ID, 3, 4) if mon.get_tool(i) is None)
    mon.use_tool_id(tool, 'campaign_probe')

    def on_return(code, offset, retval):
        if code.co_name not in wanted:
            return mon.DISABLE
        # build_agate runs once per flag set: each frame is kept under ('agate', findex of the function it built)
        loc = dict(sys._getframe(1).f_locals)
        if code.co_name == '_pick_life_wrapper':  # one per getUnits caller: kept under ('pick_life', tag)
            frames[('pick_life', loc['tag'])] = loc
            return
        if code.co_name == '_redirect':  # strat_levers builds 4 wrappers; keep press-target's locals at its redirect
            if loc.get('target') == 'logic.ai.Diplomacy.getTargetStatus':
                frames['press-target'] = dict(sys._getframe(2).f_locals)
            return
        frames[('agate', retval) if code.co_name == 'build_agate' else code.co_name] = loc

    try:
        mon.register_callback(tool, mon.events.PY_RETURN, on_return)
        mon.restart_events()  # locations an earlier build disabled (it may have wanted other names)
        mon.set_events(tool, mon.events.PY_RETURN)
        yield
    finally:
        mon.set_events(tool, mon.events.NO_EVENTS)
        mon.register_callback(tool, mon.events.PY_RETURN, None)
        mon.free_tool_id(tool)


_SHARED = {}  # (AIMOD_TEST_BOOT, 'default' | 'worm') -> the build (or the exception it failed with)


def _boot_path():
    return Path(__file__).resolve().parents[1] / 'backup' / os.environ.get('AIMOD_TEST_BOOT', 'hlboot.dat')


def pristine():
    """The one unbuilt parse of the boot, for the tests that build their own helpers on a vanilla image (microtrace,
    order_trace, mod_callers): a parse is ~10 s and ~1.1 GB, and these only read or add isolated functions to it.
    The Probe builds never use it (inject.apply edits a parse in place)."""
    return boot.pristine(_boot_path())

WORMTEST_CONFIG = {'every': 40, 'max': 3, 'orders': ['Regroup', 'Engage', 'Resupply']}
OPTEST_CONFIG = {'every': 30, 'max': 2, 'op': 'TToxicVapors'}  # the worm build also emits rules/optest.py


ROLEPLAY_CONFIG = {'Ecaz': [{'kind': 'forbidDeclaration', 'faction': 'Vernius', 'untilGameS': 2400},
                            {'kind': 'forbidDeclaration', 'faction': 'Corrino'}]}  # the worm build also emits rules/roleplay.py


class Probe:
    # Every builder any test module reads a frame of, so the default build (Probe.shared) serves them all.
    WANTED = frozenset({'build_agate', 'build_gobasis', '_pick_life_wrapper', '_defkeep_wrapper', 'build_black_market', 'build_force_peace', 'build_stand_pact', 'build_uhq_cap', 'build_uhq_value', 'build_uhq_goal', 'build_uhq_try', 'build_ndland', 'build_denwait', 'build_rlen', 'build_rhop', 'build_route_scr', 'build_leave', 'build_unsafe', 'build_vheg', 'build_stake', '_emit_numbers', '_emit_phase', '_emit_cfhold', '_emit_member', '_emit_capmode', '_emit_vstrike', '_emit_muster', '_emit_go', '_emit_raze',
                        'build_bk_campaign', '_emit_npstage', 'build_forecast', 'build_field', 'build_worm_release', 'build_worm_flee', 'build_claim', 'build_defdiv',
                        '_observe_capture', 'build_worm_test', 'build_rsguard', 'build_rally', 'build_strike', 'build_focus', '_micro_site',
                        'build_retreat', 'build_base_alarm', 'build_ops', 'build_ops_block', 'build_ops_keep', '_bk_kit_sabotage', 'build_sdrop', 'build_sdrop_buy',
                        'build_striking', 'build_empty_resupply', 'build_goals', 'build_goal_weight',
                        'build_goal_hold', 'build_goal_lead', 'build_vsup_core', 'build_vsup', 'build_raidsup', 'build_opzone',
                        'build_op_test', '_vapors', 'build_cfire', 'build_cfdec', 'build_cfocc', 'build_cfspare', 'build_occhold', '_build_steal_cancel', 'build_bkill_tick', 'build_victory_tick',
                        'build_bkill_propose', 'build_dip_send', 'build_dip_answer', 'build_dip_war',
                        'build_dip_treaty', 'build_dip_end', 'build_dip_break', 'build_dip_stat', 'build_research_steer', 'build_auth_build', 'build_main_rank', 'build_sol_recruit', 'build_sol_buy', 'build_sol_balance', 'build_reserve_wait', 'build_reserve_hold', 'build_sval', 'build_research_start', 'build_research_done', 'build_build_start', 'build_build_done', 'build_rdem', 'build_heg_add', 'build_research_cut', 'build_annex_focus', 'build_power_drop', 'build_choam_tick', 'build_siege_choam', 'build_spice_hold', 'build_quest_hold', 'build_tax_settle',
                        'build_council_tick', 'build_council_close', 'build_council_vote', 'build_council_commit', 'build_council_speaker', 'build_pledge_cmd',
                        'build_peace_hold', 'build_peace_activate', 'build_seek_truce_cmd', 'build_keep_peace_cmd', 'build_revise_cmd', 'build_peace_tick',
                        'build_pair_decide', 'build_pair_stance', 'build_cg_war', 'build_pair_wake', 'build_peace_gate', 'build_order_war', 'build_order_nowar',
                        'build_pannex_gate', 'build_discovery', 'build_defense_truce', '_peace_filter', 'build_peace_targets', 'build_treason_action',
                        'build_roleplay_ban', 'build_roleplay_on', 'build_roleplay_adv', 'build_joint', 'build_jsync',
                        'build_win_avail', 'build_win_gated', 'build_win_plain', 'build_lose_row', 'build_outro_skip', 'build_assassin_rows', 'build_agent_steer', 'build_agent_kick', 'build_asn_update', 'build_asn_start', 'build_asn_end', 'build_asn_target', 'build_asn_investigate', 'build_cell_filter', 'build_trade_gap', 'build_trade_give', 'build_trade_exec', 'build_trade_incoming', 'build_trade_tick', 'build_trade_goods', 'build_trade_request', 'build_quote_trade_cmd', 'build_commit_trade_cmd', 'build_trade_cmd_tick', 'build_airfield',
                        '_redirect', 'strat_levers', 'build_raid_why', 'build_press_mode', 'build_lib_listed', 'build_oppcost', 'build_asnrace', 'build_strat', 'build_raid', 'raid_launch'})

    def __init__(self, wormtest=None, wanted=WANTED, optest=None, roleplay=None, track_src=True):
        """wormtest / optest: scenario `wormTest` / `opTest` configs, so the build also emits rules/wormtest.py /
        rules/optest.py. wanted: the builders whose locals `frames` keeps. track_src: record each op's rule source line
        and wrapped-original metadata (only `Probe.shared()` is linted by `test_bcheck.py`)."""
        self.frames = {}
        prev_track = FB.TRACK_SRC
        FB.TRACK_SRC = track_src  # the baseline of tools/bcheck.py keys on each op's rule source line
        try:
            self.code = boot.load(_boot_path())
            self.n0 = len(self.code.functions)  # the appended functions are code.functions[n0:n1]
            before = bcheck.call_targets(self.code) if track_src else None
            with _capture(wanted, self.frames):
                boot._ai_log(self.code, wormtest, None, optest, roleplay)
            if track_src:
                bcheck.mark_wrapped(self.code, before, self.n0)  # tools/bcheck.py untrapped: calls of wrapped originals
            self.n1 = len(self.code.functions)
            self.built = dict(FB.BUILT)  # findex -> emitter source and labels as of this build (a later build rewrites it)
        finally:
            FB.TRACK_SRC = prev_track
        self.log_schema, self.log_declared = logschema.snapshot(), list(logschema.DECLARED)  # this build's log contract
        self.names = {f.findex.value: boot._name(self.code, f) for f in self.code.functions}
        self.map_ids = common.globals_of(self.code)
        # common._new_array: Type; native alloc_array (a fresh list here); the static ArrayObj.alloc (unnamed) wraps it
        self.array_native, self.array_alloc, _ = common._alloc_fn(next(f['cx'] for f in self.frames.values() if 'cx' in f))
        self.maps = {i: {} for i in self.map_ids.values()}
        self.calls = []
        self.handlers = {}
        self.logs = []  # AIMOD events the emitted code logged (helpers['log']), shared with `claim`'s child
        self._field_names = {}  # (type_idx, field_idx) -> field name, shared across shallow copies of this Probe

    @classmethod
    def _cached(cls, variant, **build):
        key = (os.environ.get('AIMOD_TEST_BOOT', 'hlboot.dat'), variant)
        if key not in _SHARED:
            try:
                _SHARED[key] = cls(**build)
            except Exception as e:  # a build that fails fails the same way for every later module: kept, not redone
                _SHARED[key] = e
        if isinstance(_SHARED[key], Exception):
            raise _SHARED[key]
        p = copy.copy(_SHARED[key])
        p.maps = {i: {} for i in p.map_ids.values()}
        p.calls, p.handlers, p.logs, p.wars = [], {}, [], set()
        return p

    @classmethod
    def shared(cls):
        """The one default build (no wormtest), made once per process and boot file: a build is ~25 s
        and ~1.1 GB, and most test modules run on this same one. Each caller gets its own fixture state."""
        return cls._cached('default')

    @classmethod
    def worm(cls):
        """The default build with the worm test lever (a scenario `wormTest` config, rules/wormtest.py) configured: the
        only other build. Once per process and boot file."""
        return cls._cached('worm', wormtest=WORMTEST_CONFIG, optest=OPTEST_CONFIG, roleplay=ROLEPLAY_CONFIG,
                           track_src=False)

    def setup(self, section, **values):
        self.frame = self.frames[section]
        self.fb = self.frame['fb']
        self.regs = {}
        self.traps = []  # open Traps, innermost last: (handler pc, exception register)
        for name, value in values.items():
            self.regs[self.frame[name]] = value
        self.calls = []
        return self

    def enum_global_index(self, etype, glob):
        """Constructor index of the argument-less constructor whose game object is global `glob` (boot.enum_singletons)."""
        cache = self.__dict__.setdefault('_enum_globals', {})
        if etype not in cache:
            name = self.code.types[etype].definition.name.resolve(self.code)
            names = [c.name.resolve(self.code) for c in self.code.types[etype].definition.constructs]
            cache[etype] = {g: names.index(n) for n, g in boot.enum_singletons(self.code, name)[1].items()}
        return cache[etype][glob]

    def field_name(self, reg, index):
        cache = self.__dict__.setdefault('_field_names', {})
        key = (self.fb.regs[reg], index)
        name = cache.get(key)
        if name is None:
            t = self.code.types[key[0]]
            fields = t.definition.fields if t.kind.value == 15 else t.definition.resolve_fields(self.code)
            name = fields[index].name.resolve(self.code)
            cache[key] = name
        return name

    def claim(self, army, priority, now):
        """Run the actual claim emitter against the caller's maps, with a fixture game clock."""
        from copy import copy
        child = copy(self).setup('build_claim')
        child.regs.update({0: army, 1: priority})
        child.maps = dict(self.maps)
        child.maps[child.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=now)))
        child.run(0, {'end'})
        return child.regs[child.frame['r']]

    @staticmethod
    def hegemony_amount(key, map_type='Medium'):
        """Amount of hegemony source `key` for `map_type` from this build's data (work/data.original.cdb): the row's entry for
        the map type, else its first (the engine's `amount[0]` fallback). The fixture names a map size, never a number."""
        from rules.game_data import game_rows
        amounts = next(r for r in game_rows('hegemony') if r['id'] == key)['amount']
        return float(next((a['val'] for a in amounts if a.get('mapType') == map_type), amounts[0]['val']))

    def agate(self, fid, army, base):
        """Run the emitted arrival gate `fid` (rules/bkcamp/shared.py build_agate) on (army, base) in a child sharing this probe's
        maps, handlers and call log: True = it passes (label `yes`), False = it refuses (label `no`)."""
        from copy import copy
        child = copy(self)
        child.frame = self.frames[('agate', fid)]
        child.fb = child.frame['fb']
        child.regs, child.traps = {0: army, 1: base}, []
        return child.run(0, {'yes', 'no'}) == 'yes'

    def call(self, fid, args):
        name = self.names.get(fid, str(fid))
        self.calls.append((name, args))
        if fid in self.handlers:
            return self.handlers[fid](*args)
        if ('agate', fid) in self.frames:
            return self.agate(fid, *args)
        for pfn, has_ret in (('build_pledge_cmd', True), ('build_quote_trade_cmd', True), ('build_commit_trade_cmd', True),
                             ('build_seek_truce_cmd', True), ('build_keep_peace_cmd', True), ('build_revise_cmd', True),
                             ('build_peace_hold', True), ('build_peace_activate', False), ('build_peace_tick', False)):
            if self.built.get(fid, ('',))[0].endswith(pfn) and pfn in self.frames:
                child = copy.copy(self)
                child.frame = self.frames[pfn]
                child.fb = child.frame['fb']
                child.regs, child.traps = {i: a for i, a in enumerate(args)}, []
                child.run(0, {'ret'})
                return child.regs[child.frame['res']] if has_ret else None
        if fid == self.array_native:
            return []
        if fid == self.array_alloc:
            return args[0]
        if name.endswith('ObjectMap.__constructor__'):
            return None
        if name.endswith('ObjectMap.get'):
            return args[0].get(args[1])
        if name.endswith('ObjectMap.set'):
            args[0][args[1]] = args[2]
            return None
        if name.endswith('ObjectMap.remove'):
            return args[0].pop(args[1], None) is not None
        if name.endswith('ObjectMap.clear'):
            return args[0].clear()
        if name.endswith('StringMap.__constructor__'):   # the reservation ledger (rules/reserve.py `held`) is read by every spender: a map of its own, empty by default
            return None
        if name.endswith('StringMap.get'):
            return args[0].get(args[1])
        if name.endswith('StringMap.set'):
            args[0][args[1]] = args[2]
            return None
        if name.endswith('StringMap.remove'):
            return args[0].pop(args[1], None) is not None
        if name.endswith('ArrayObj.getDyn'):
            return args[0][args[1]]
        if name.endswith('ArrayObj.contains'):
            return args[1] in args[0]
        if name.endswith('ArrayObj.push'):
            return args[0].append(args[1])
        if name.endswith('getDistTo'):
            return math.hypot(args[0].get('posx', 0)-args[1].get('posx', 0),
                              args[0].get('posy', 0)-args[1].get('posy', 0))
        if name.endswith('getOccupationActionProgress'):  # (siege component): a fixture's `progress` (the structure stands in for its siege)
            return args[0].get('progress', 0.0)
        if name.endswith('getOccupationActionKind'):  # (siege component): a fixture's `occKind` ('Annex' / 'Pillage' / 'Liberate'), none by default
            return args[0].get('occKind')
        if name.endswith('Unit.getSpeed'):  # (unit, ref): a fixture army walks at its `speed` (default the plan's 6)
            return args[0].get('speed', 6.0)
        if name.endswith(('isDead', 'isTransported', 'isFighting', 'isMoving', 'isWormTarget', 'canBeWormTarget')):
            return args[0].get(name.split('.')[-1], False)
        if name.endswith('hasControl'):
            return args[0].get('hasControl', True)
        if name.endswith('getCurrentPathLength'):
            return args[0].get('pathLength')
        if name.endswith('getCurrentWormActivity'):
            return args[0].get('wormActivity', 1)
        if name.endswith('WorldEventComponent.canStartOrContinueAction'):  # (comp, faction, action type, investigator): the fixture's `canBuy` (default: the engine lets it)
            return args[0].get('canBuy', True)
        if name.endswith('WorldEventComponent.startOrContinueAction'):  # (comp, faction, action type, investigator): the EReason index in `buyRs` (default 1 Success); the call is in self.calls
            return args[0].get('buyRs', 1)
        if name.endswith('hasAttribute'):
            return args[1] in args[0].get('attributes', ())
        if name.endswith('AIOrder.getTarget'):
            return args[0].get('target')
        if name.endswith('Faction.get_mainBase'):  # a living faction unless the fixture says otherwise (null: eliminated)
            return args[0].get('base', Obj(posx=0, posy=0, mainBase=True))
        if name.endswith('String.__alloc__'):
            return args[0]
        if name.endswith('Reflect.field'):
            if isinstance(args[0], (list, tuple)) and args[1] == 'length':  # an Array's `length` is a real field of the engine's array class
                return len(args[0])
            if isinstance(args[0], (list, tuple)) and not hasattr(args[0], 'get'):  # a bare list has no other field (an ArrayObj stand-in answers `array` itself)
                return None
            return args[0].get(args[1])
        if name == '$Std.string':  # Haxe's Std.string: an array prints as [a,b] (trade.py reads a treaty list this way)
            v = args[0]
            if isinstance(v, (list, tuple)):
                return '[' + ','.join(str(x) for x in v) + ']'
            return 'null' if v is None else str(v)
        if name.endswith('String.indexOf'):
            return args[0].find(args[1])
        if name.endswith('String.__compare'):
            return (args[0] > args[1]) - (args[0] < args[1])
        if name.endswith('get_lifeRatio'):
            return args[0].get('life', 1)
        if name.endswith('BaseBuilding.get_isWorking'):  # a fixture building works unless it says otherwise
            return args[0].get('working', True)
        if name.endswith('get_isActiveMainBase'):  # a fixture structure is a main base only when it says so
            return args[0].get('mainBase', False)
        if name.endswith('get_maxSupply'):
            return args[0].get('maxSupply', 100)
        if name.endswith('get_supply'):
            return args[0].get('supply', 100)
        if name.endswith('get_owner'):
            return args[0].get('owner')
        if name.endswith('get_diplomaticOwner'):  # the faction answerable for a hostile act on it: the owner unless the fixture says otherwise (a sietch's Fremen player, a militia's village owner)
            return args[0].get('diplomaticOwner', args[0].get('owner'))
        if name.endswith('isMechanical'):
            return args[0].get('mechanical', False)
        if name.endswith('isFlying'):
            return args[0].get('flying', False)
        if name.endswith('get_zone'):
            return args[0].get('zone')
        if name.endswith('getOccupierFaction'):
            return args[0].get('occupier')
        if name.endswith('Structure.hasUWHeadquarters'):  # (structure, faction): a fixture structure hosts the HQ of the faction in its `uhq` (rules/hegfinish.py `_charge_uhq`)
            return args[0].get('uhq') is args[1] if hasattr(args[0], 'get') else False
        if name.endswith('isInOccupationRange'):  # (siege component, army): a fixture army is in range unless it says otherwise
            return args[1].get('inrange', True)
        if name.endswith('Structure.get_isMainBase'):  # a fixture structure is no main base unless it says so
            return args[0].get('mainBase', False)
        if name.endswith('isDeepDesert'):
            return args[0].get('desert', False)
        if name.endswith('isVisibleForFaction'):
            return args[0].get('visible', True)
        if name.endswith('get_traits'):
            return args[0].get('traits')
        if name.endswith('get_abilities'):
            return args[0].get('abilities', {})
        if name.endswith('AbilityManager.getCost'):  # (abilities, ability row, DisplayTarget, ref): a fixture's `abilityCost` [{res, qty}] (rules/hegfinish.py `_pa_auth_cost`)
            return list(args[0].get('abilityCost', [])) if hasattr(args[0], 'get') else []
        if name.endswith('SpyManager.isAssassinating'):
            return bool(args[0].get('assassinating', False)) if hasattr(args[0], 'get') else False
        if name.endswith('TraitsManager.has'):
            return args[1] in args[0]
        if name.endswith('areAtWar'):
            return frozenset(args[1:]) in self.wars
        if name.endswith('getRemainingWarGracePeriod'):
            return 0.0
        if name.endswith('getAtbVal'):  # (obj, attribute id, ref, faction): the fixture's `atb` {id: value}
            return args[0].get('atb', {}).get(args[1], 0.0)
        for key in ('pw', 'free'):
            if fid == self.frame.get(key):
                return args[0].get('power', 100000) if key == 'pw' else args[0].get('free', True)
        helpers = self.frame.get('helpers', {})
        if fid == helpers.get('log'):
            return self.logs.append(args[0])
        if fid == helpers.get('ent'):
            return args[0]
        if fid == helpers.get('claim'):
            return args[0].get('claim_ok', True)
        if self.built.get(fid, ('',))[0].endswith('build_traplog'):  # a rule trap's handler (crumbs.make_trap_hook)
            return self.logs.append({'e': 'trap', 'src': args[0], 'err': args[2]})
        if self.built.get(fid, ('',))[0].endswith(('build_striking', 'build_wormheld')):  # aimod_striking / aimod_wormheld(army): no
            return False
        if self.built.get(fid, ('',))[0].endswith('build_cg_war'):  # aimod_cgwar(fac, x): 0 = no war worth anything (its own smoke test runs the section)
            return 0
        if self.built.get(fid, ('',))[0].endswith('build_cfocc'):  # aimod_cfocc(fac, v): 0 = no Cease Fire on the capture's village (rules/cfire.py)
            return 0
        if self.built.get(fid, ('',))[0].endswith(('build_cfspare', 'build_cfdec', 'build_occhold')):  # aimod_cfspare(fac, army, v): False = claimed as usual; aimod_cfdec: 0; aimod_occhold(army): False = not an occupier
            return False
        if self.built.get(fid, ('',))[0].endswith('build_unsafe'):  # aimod_unsafe(s, self, sticky, fac): 0 = safe
            return 0
        if self.built.get(fid, ('',))[0].endswith('build_threat'):  # aimod_threat(fac, p, r): no hostile army near (bkstate.own_base_siege's near leg)
            return 0.0
        if self.built.get(fid, ('',))[0].endswith(('build_cover', 'build_vheg')):  # aimod_cover(fac, e, exclude, own, res): no turret in reach (muster `vs_turret`); aimod_vheg(v): a plain village
            return 0.0
        if self.built.get(fid, ('',))[0].endswith('build_forecast'):  # aimod_forecast(fac, place, T, attack, units): FC_NONE = their side 0, ours holds (bkstate.own_base_siege reads it after a threat > 0)
            return float(1 << 20)
        if self.built.get(fid, ('',))[0].endswith('build_owner_pw'):  # aimod_owner_pw(fac, s): the owner's armies in reach (0: no floor; siege smoke runs it)
            return 0.0
        if name == '$Std.isOfType':
            v, cls = args
            return v is not None and (v.get('_cls', cls) if isinstance(v, dict) else cls) == cls
        if name.endswith('sqrt'):
            return math.sqrt(args[0])
        if name.endswith('Math.pow'):
            return math.pow(args[0], args[1])
        if name.endswith('Const.get_appTime') or self.built.get(fid, ('',))[0].endswith('build_clock'):
            # the app clock the cost laps read (rules/cost.py; aimod_clock wraps it): a fixture clock
            self.clock = getattr(self, 'clock', 0.0) + 0.001
            return self.clock
        if name.endswith('Faction.get_hegemonyData'):  # the faction's HegemonyData: a stand-in the getValue below reads
            return args[0].get('hegemonyData', {'_hegemony': True})
        if name.endswith('HegemonyData.getValue'):  # (hd, source id, modifier ref): the data row's amount, like the engine's own lookup
            return self.hegemony_amount(args[1])
        if name.endswith('Unit.canUndeploy'):
            return bool(args[0].get('canUndeploy', False)) if hasattr(args[0], 'get') else False
        if name.endswith('Unit.tryUndeploy'):
            return True
        if name.endswith('get_attackRange'):
            return float(args[0].get('attackRange', 10.0)) if hasattr(args[0], 'get') else 10.0
        if name.endswith('getCachedResProd'):
            return float(args[0].get('resProd', {}).get(args[1], 0.0)) if hasattr(args[0], 'get') else 0.0
        if name.endswith('getCachedResNetProd'):
            return float(args[0].get('resNet', {}).get(args[1], 0.0)) if hasattr(args[0], 'get') else 0.0
        if name.endswith('ent.Faction.getResource'):
            return float(args[0].get('res', {}).get(args[1], 0.0)) if hasattr(args[0], 'get') else 0.0
        if name.endswith('Faction.getVillages'):
            arr = (args[0].get('structures') or {}).get('array', []) if hasattr(args[0], 'get') else []
            return [s for s in arr if not (hasattr(s, 'get') and s.get('mainBase'))]
        raise AssertionError(f'unsupported call {name} (function {fid}, emitted by {self.built.get(fid, (None,))[0]}) {args}')

    def run(self, start, stops, limit=40000, before_op=None):
        pc = self.fb.labels[start] if isinstance(start, str) else start
        stop_at = {self.fb.labels[s] if isinstance(s, str) else s: s for s in stops}
        for _ in range(limit):
            if pc in stop_at:
                return stop_at[pc]
            op = self.fb.ops[pc]
            if op.op == before_op:
                return before_op
            d = {k: v.value for k, v in op.df.items()}
            name = op.op
            jump = False
            r = self.regs
            if name == 'Label':
                pass
            elif name == 'Trap':
                self.traps.append((pc + 1 + d['offset'], d['exc']))
            elif name == 'EndTrap':
                if self.traps:  # a run can start inside a Trap's range
                    self.traps.pop()
            elif name == 'Rethrow':
                raise Throw(r[d['exc']])
            elif name in ('Mov', 'SafeCast', 'UnsafeCast', 'ToDyn', 'ToSFloat', 'ToVirtual'):
                r[d['dst']] = r[d['src']]
            elif name == 'Int':
                # crashlink exposes raw bits. HashLink signed comparisons use -1 for no order.
                value = self.code.ints[d['ptr']].value
                r[d['dst']] = value - (1 << 32) if value >= 1 << 31 else value
            elif name == 'EnumIndex':  # an enum is its index, or (index, *params) when its constructor has params
                v = r[d['value']]
                r[d['dst']] = v[0] if isinstance(v, tuple) else v
            elif name == 'EnumField':
                r[d['dst']] = r[d['value']][1 + d['field']]
            elif name == 'MakeEnum':  # (index, *params), the shape EnumIndex / EnumField read
                want = len(self.code.types[self.fb.regs[d['dst']]].definition.constructs[d['construct']].params)
                if len(d['args']) != want:  # the JIT crashes D4X.exe at load on this (bcheck `enum`)
                    raise ValueError(f'MakeEnum construct {d["construct"]}: {len(d["args"])} args, {want} parameters')
                r[d['dst']] = (d['construct'], *(r[x.value] for x in d['args']))
            elif name == 'String':
                r[d['dst']] = self.code.strings.value[d['ptr']]
            elif name == 'Float':
                r[d['dst']] = self.code.floats[d['ptr']].value
            elif name == 'Type':
                r[d['dst']] = d['ty']
            elif name == 'Bool':
                r[d['dst']] = d['value']
            elif name == 'Null':
                r[d['dst']] = None
            elif name == 'GetGlobal':
                if d['global'] in self.maps:
                    r[d['dst']] = self.maps[d['global']]
                elif self.code.types[self.fb.regs[d['dst']]].kind.value == 6:  # an f64 global (rules/cost.py totals): zero until set
                    r[d['dst']] = 0.0
                elif isinstance(self.code.types[self.fb.regs[d['dst']]].definition, HlEnum):
                    # the game's object of an argument-less constructor (boot.enum_singletons): (index,), as MakeEnum builds it
                    r[d['dst']] = (self.enum_global_index(self.fb.regs[d['dst']], d['global']),)
                else:  # a class object (B.is_a): its name without the `$`, `ent.Army`
                    r[d['dst']] = ClassRef(self.code.types[self.fb.regs[d['dst']]].definition.name.resolve(self.code)
                                           .replace('$', ''))
            elif name == 'SetGlobal':
                self.maps[d['global']] = r[d['src']]
            elif name == 'Field':
                obj = r[d['obj']]
                field = self.field_name(d['obj'], d['field'])
                if field == 'length':
                    r[d['dst']] = len(obj)
                elif field == 'lifeLostInCombat':
                    r[d['dst']] = obj.get(field, 0.0)
                else:
                    r[d['dst']] = obj.get(field) if hasattr(obj, 'get') else None
            elif name == 'DynGet':
                r[d['dst']] = r[d['obj']].get(self.code.strings.value[d['field']])
            elif name == 'ToInt':
                r[d['dst']] = int(r[d['src']])
            elif name == 'New':
                r[d['dst']] = Obj()
            elif name == 'DynSet':
                r[d['obj']][self.code.strings.value[d['field']]] = r[d['src']]
            elif name == 'SetField':
                r[d['obj']][self.field_name(d['obj'], d['field'])] = r[d['src']]
            elif name == 'Incr':
                r[d['dst']] += 1
            elif name == 'Decr':
                r[d['dst']] -= 1
            elif name == 'Neg':
                r[d['dst']] = -r[d['src']]
            elif name in ('Ref', 'Unref'):  # a Ref's value stands in for the Ref (the fixture handlers read it as the value)
                r[d['dst']] = r[d['src']]
            elif name in ('Add', 'Sub', 'Mul', 'SDiv'):
                a, b = r[d['a']], r[d['b']]
                if name == 'SDiv' and b == 0 and self.fb.regs[d['dst']] == self.frame['cx'].t('f64'):
                    # f64 division follows IEEE as HashLink's does: 0/0 is NaN (rules/build.py `_nan_f`), x/0 is +-inf; an
                    # integer division by zero stays an error
                    r[d['dst']] = math.nan if a == 0 or a != a else math.copysign(math.inf, a)
                elif name == 'SDiv' and self.fb.regs[d['dst']] == self.frame['cx'].t('i32'):
                    r[d['dst']] = int(a / b)  # HL i32 SDiv truncates toward zero
                else:
                    r[d['dst']] = {'Add': lambda: a+b, 'Sub': lambda: a-b,
                                   'Mul': lambda: a*b, 'SDiv': lambda: a/b}[name]()
            elif name in ('JNull', 'JNotNull'):
                jump = (r[d['reg']] is None) == (name == 'JNull')
            elif name in ('JTrue', 'JFalse'):
                jump = bool(r[d['cond']]) == (name == 'JTrue')
            elif name in ('JEq', 'JNotEq', 'JSLt', 'JSLte', 'JSGt', 'JSGte', 'JNotLt', 'JNotLte', 'JNotGt', 'JNotGte'):
                a, b = r[d['a']], r[d['b']]
                jump = {'JEq': lambda: a == b, 'JNotEq': lambda: a != b, 'JSLt': lambda: a < b,
                        'JSLte': lambda: a <= b, 'JSGt': lambda: a > b, 'JSGte': lambda: a >= b,
                        'JNotLt': lambda: not (a < b), 'JNotLte': lambda: not (a <= b),
                        'JNotGt': lambda: not (a > b), 'JNotGte': lambda: not (a >= b)}[name]()
            elif name == 'JAlways':
                jump = True
            elif name.startswith('Call'):
                argv = [x.value for x in d['args']] if name == 'CallN' else [d[f'arg{i}'] for i in range(int(name[4:]))]
                try:
                    r[d['dst']] = self.call(d['fun'], [r[i] for i in argv])
                except Throw as t:
                    if not self.traps:
                        raise
                    pc, exc = self.traps.pop()
                    r[exc] = t.value
                    continue
            else:
                raise AssertionError(f'unsupported opcode {name} at {pc}')
            pc += 1 + d['offset'] if jump else 1
        raise AssertionError('probe exceeded step limit')


if __name__ == '__main__':
    p = Probe()
    for section, frame in p.frames.items():
        print(section, sorted(k for k, v in frame.items() if isinstance(v, int)))
