"""Pair decisions (docs/AI-POLICY.md): producers propose, one local dispatcher decides per directed pair.

Producers write proposals (`propose`, pair map `pp<kind>`: other faction -> time): PK_DMZ (rules/dmz.py `aimod_dmz`),
PK_GUARD (rules/dmz.py `aimod_pguard`), PK_BKWAR / PK_TRUCE (rules/bkill.py `aimod_bkprop`),
PK_FORCE / PK_BREAK (rules/peace.py `aimod_fpeace`), PK_STAND (rules/standpact.py `aimod_spact`).

`aimod_pdec` (build_pair_decide, every PD_T s per faction) reads proposals within PD_TTL, stance (`aimod_pstance`:
0 none, 1 target leader, 2 coalition partner; side records `psh` held siege and `pbs` besieged own structure), and runs
ONE legal action in priority BKWAR > TRUCE > BREAK > FORCE > GUARD > DMZ > STAND (consuming all proposals). Vanilla's
order war (`build_order_war`) uses the same gates. All reads are public state or our own maps.

Wake records (`aimod_pwake`, per pair & class WAR/TRUCE/FORCE, maps `pw<c>` / `pf<c>`): PeaceGracePeriod/WarGracePeriod
wait until the pair's exact grace deadline; WAR MissingResources requotes `_war_quote` live (bounded `PD_WAR_RETRY` on invalid);
TRUCE/FORCE wait `_pact_quote` / +PD_FUNDS; UnitsInEnemyTerritory checks `_armies_hold` (`pa0`) each pass. Rows:
producer action rows plus `pdec` (act executed / blocked / wait, why, stance, live/lost masks, power, inf, reserve)."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.armyclaims import _bk_target, _bk_target2
from rules import bkstate as bks
from rules.bkstate import heg_contender, plan_did
from rules.council.obj import inf_reserve, _pair_map  # noqa: F401  (_pair_map: defined there, re-exported to dmz / strat / peace)
from rules.commands import HOSTILE_ACTIONS, _treason_target, _treason_log
from rules.paircost import (  # noqa: F401  re-exported to bkill / peace / standpact / trade / warready
    PD_WAR_RETRY, _add_qty, _pact_quote, _skip_trade_draft, _war_cost, _war_funds_payable, _war_quote, _war_wake_ok,
)
from rules.stratframe import emit_camp_stalled

PK_DMZ, PK_GUARD, PK_BKWAR, PK_TRUCE, PK_FORCE, PK_BREAK, PK_STAND, PK_PLEDGE, PK_CONSOL = 1, 2, 3, 4, 5, 6, 7, 8, 9
SITE_KINDS = (PK_DMZ, PK_GUARD, PK_FORCE)
PK_NAME = {PK_DMZ: 'dmz', PK_GUARD: 'pguard', PK_BKWAR: 'bk', PK_TRUCE: 'coalition', PK_FORCE: 'force', PK_BREAK: 'break',
           PK_STAND: 'stand', PK_PLEDGE: 'pledge', PK_CONSOL: 'consol'}
SP_FLOOR = 'spfl'  # faction -> the Influence its Standing pact proposal keeps (rules/standpact.py writes it, the dispatcher reads it)
PD_EVICT_T = 20    # s: evict a blocking army from a peace partner's zone at most this often per army
PW_STALL_S = 300.0       # s: primary campaign stall age (PHASE != 2) allowing war on a Hegemony-leading rival despite plan_wait
PW_OVERMATCH = 1.8       # combat power ratio (mp >= ep * PW_OVERMATCH) bypassing stalled plan_wait on a Hegemony-leading rival
R2_PARTNER_IMMINENT_D = 15.0  # days: imminent finish horizon where a coalition partner >= leader threat may still be warred
R2_PARTNER_CRISIS_D = 8.0     # days: solo crisis horizon where a coalition partner about to win may be warred (matches bkill.R2_WAR_CRISIS_D)
CONSOL_PREV_T = 600.0         # s: recent campaign target cooldown blocking voluntary truce offers unless own Main Base is dying
WAR, TRUCE, FORCE = 0, 1, 2      # action classes: one wake record per pair and class
ST_NONE, ST_LEADER, ST_PARTNER = 0, 1, 2
ENGAGE = REGROUP + 1  # AIOrder.phase Engage; Action = ACTION


def _rpblk_row(fb, b, cx, helpers, fac, victim, src, s, mp, ep, stc, live, inf):
    """One `rpblk` row (docs/LOG-CONTRACT.md): the roleplay ban refused a voluntary war of fac on victim. The runtime
    table entry of fac on the victim's kind (rules/roleplay.py `rptab`, the one `aimod_rpban` read) gives `by` (its src,
    `scn` or `adv`) and `until` (integer second, null = the whole match); `rule` is the scenario rule's index for a `scn`
    entry (read from the build's policy constants) and -1 otherwise; `s` the structure the opportunity is about
    (register, may be null)."""
    from rules.roleplay import _arr, _rules, _scan
    from rules.peacepledge import emit_peace_rpblk_fill
    rule, until, by = fb.reg(cx.t('i32')), fb.reg(cx.t('dyn')), fb.reg(cx.t('dyn'))
    fb.op('Mov', dst=rule, src=b.const('i32', -1))
    fb.op('Null', dst=until)
    fb.op('Null', dst=by)
    done, pfill = _uid('rpd'), _uid('rpp')
    arr = _arr(fb, b, cx, fac, False)
    fb.op('JNull', reg=arr, offset=pfill)
    fk, vk = b.field(fac, 'kind'), b.field(victim, 'kind')
    fb.op('JNull', reg=fk, offset=pfill)
    fb.op('JNull', reg=vk, offset=pfill)
    e = _scan(fb, b, cx, arr, vk)
    fb.op('JNull', reg=e, offset=pfill)
    fb.op('Mov', dst=by, src=fb.get(e, 'src'))
    eu = fb.get(e, 'until')
    skip = _uid('rpu')
    fb.op('JNull', reg=eu, offset=skip)
    fb.op('Mov', dst=until, src=fb.dyn(b.to_int(b.cast(eu, 'f64'))))
    fb.label(skip)
    rules = _rules(helpers)
    if rules:
        fb.op('JNotEq', a=b.call('String.__compare', fb.string('scn'), by), b=b.const('i32', 0), offset=done)
        for actor, vic, _u, idx in rules:
            nxt = _uid('rpn')
            fb.op('JNotEq', a=b.call('String.__compare', fk, fb.dyn(fb.string(actor))), b=b.const('i32', 0), offset=nxt)
            fb.op('JNotEq', a=b.call('String.__compare', vk, fb.dyn(fb.string(vic))), b=b.const('i32', 0), offset=nxt)
            fb.op('Mov', dst=rule, src=b.const('i32', idx))
            fb.op('JAlways', offset=done)
            fb.label(nxt)
    fb.op('JAlways', offset=done)
    fb.label(pfill)
    emit_peace_rpblk_fill(fb, b, cx, fac, victim, by, until)
    fb.label(done)
    _log_ev(fb, b, cx, helpers, 'rpblk', [('f', fb.get(fac, 'kind')), ('to', fb.get(victim, 'kind')), ('src', src),
                                          ('by', by), ('rule', rule), ('until', until), ('s', s), ('M', mp), ('E', ep),
                                          ('st', stc), ('live', live), ('inf', inf)])


def _bought_hold(fb, b, cx, kept, fac, e, hold):
    """Jump to `hold` while the peace we bought with `e` keeps its purpose: pair map `kept` (`pbk`, e -> the structure our
    ForcePeace saved) names a structure that is still ours. A record whose structure is gone or taken is removed and
    the code falls through (the purpose is over). Written by the force act of `aimod_pdec`."""
    free = _uid('bhf')
    v = b.call('haxe.ds.ObjectMap.get', kept, fb.dyn(e))
    fb.op('JNull', reg=v, offset=free)
    s = b.cast(v, 'ent.Structure')
    fb.op('JNull', reg=s, offset=free)
    fb.op('JEq', a=b.call('ent.Entity.get_owner', s), b=fac, offset=hold)
    b.call('haxe.ds.ObjectMap.remove', kept, fb.dyn(e))
    fb.label(free)


def _armies_hold(fb, b, cx, kept, fac, e, hold):
    """Jump to `hold` while the war wait on `e` is the engine's UnitsInEnemyTerritory (pair map `kept`, `pa0`, e -> time of
    the refusal) and the condition still holds: `checkDeclareWar` tests every army of ours (`Faction.armies`, militia and
    transported included) for `army.get_zone().owner == victim`. The record is removed and the code falls through
    when no army of ours stands in a zone `e` owns (the same test, so the next ask is not refused for it)."""
    free, head, done = _uid('ahf'), _uid('ahl'), _uid('ahd')
    v = b.call('haxe.ds.ObjectMap.get', kept, fb.dyn(e))
    fb.op('JNull', reg=v, offset=free)
    arr, alen = _my_armies(fb, b, fac, done)
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head(head)
    fb.op('JSGte', a=k, b=alen, offset=done)
    a = b.cast(b.call('hl.types.ArrayObj.getDyn', arr, k), 'ent.Army')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=a, offset=head)
    z = b.call('ent.Entity.get_zone', a)
    fb.op('JNull', reg=z, offset=head)
    fb.op('JEq', a=b.field(z, 'owner'), b=e, offset=hold)
    fb.op('JAlways', offset=head)
    fb.label(done)
    b.call('haxe.ds.ObjectMap.remove', kept, fb.dyn(e))
    fb.label(free)


def _phase0_stall_bypass(fb, b, cx, fac, ld, e, t, mp, ep, allow, helpers=None, st=None):
    """Jump to `allow` when primary campaign on `ld` is stalled in Phase 0 or Phase 1 muster (shared
    `stratframe.hl_camp_stalled`, >= CAMP_STALL_S), `mp >= ep * PW_OVERMATCH`, and `e` leads `fac` in Hegemony —
    never bypassing when `active_wars >= 2` or `e` is fighting `ld` / a `coop_ally`."""
    del t  # hl_camp_stalled reads live State.time inside its own trap
    no = _uid('psn')
    fb.op('JSLte', a=mp, b=b.const('f64', 0), offset=no)
    pw = fb.reg(cx.t('f64'))
    fb.op('Mul', dst=pw, a=ep, b=b.const('f64', PW_OVERMATCH))
    fb.op('JSLt', a=mp, b=pw, offset=no)
    fb.op('JSLte', a=b.call('ent.Faction.getResource', e, b.const('i32', 7)),
          b=b.call('ent.Faction.getResource', fac, b.const('i32', 7)), offset=no)
    st_r = st if st is not None else _state(fb, b, cx)
    fb.op('JNull', reg=st_r, offset=no)
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', st_r, e, ld), offset=no)
    if helpers is not None and 'war_active' in helpers:
        wa = fb.reg(cx.t('bool'))
        fb.op('Call2', dst=wa, fun=helpers['war_active'], arg0=e, arg1=ld)
        fb.op('JTrue', cond=wa, offset=no)
    if helpers is not None and 'coop_ally' in helpers:
        ca = fb.reg(cx.t('bool'))
        fb.op('Call2', dst=ca, fun=helpers['coop_ally'], arg0=fac, arg1=e)
        fb.op('JTrue', cond=ca, offset=no)
    facs = b.cast(fb.get(st_r, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=facs, offset=no)
    wi, nw = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    wf = fb.reg(cx.t('ent.Faction'))
    wlp, wnx, wdn = _uid('pswl'), _uid('pswn'), _uid('pswd')
    fb.op('Mov', dst=wi, src=b.const('i32', 0))
    fb.op('Mov', dst=nw, src=b.const('i32', 0))
    b.loop_head(wlp)
    fb.op('JSGte', a=wi, b=b.field(facs, 'length'), offset=wdn)
    fb.op('Mov', dst=wf, src=b.as_a(b.call('hl.types.ArrayObj.getDyn', facs, wi), 'ent.Faction', wnx))
    fb.op('JEq', a=wf, b=fac, offset=wnx)
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', wf), offset=wnx)
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st_r, fac, wf), offset=wnx)
    fb.op('Incr', dst=nw)
    fb.op('JSGte', a=nw, b=b.const('i32', 2), offset=no)
    fb.label(wnx)
    fb.op('Incr', dst=wi)
    fb.op('JAlways', offset=wlp)
    fb.label(wdn)
    emit_camp_stalled(fb, b, cx, fac, ld, yes=allow)
    fb.label(no)


def _coalition_partner_war_block(fb, b, cx, st, fac, x, prim_f, block):
    """Jump to `block` when `fac` is in a non-voluntary Level-2 coalition campaign against `prim_f` (`x != prim_f`)
    and `x` is a fellow coalition partner (publicly at war with `prim_f`), unless `x` is itself an imminent
    equal-or-greater deadline threat (`REAL_ETA[x] <= R2_PARTNER_CRISIS_D`, or `<= R2_PARTNER_IMMINENT_D` and
    `<= REAL_ETA[prim_f]`)."""
    ok, nv, lmiss = _uid('cpw_ok'), _uid('cpw_nv'), _uid('cpw_lm')
    fb.op('JNull', reg=prim_f, offset=ok)
    fb.op('JEq', a=x, b=prim_f, offset=ok)
    bks.plan_level_below(fb, b, cx, fac, 2, ok)
    bks.plan_voluntary(fb, b, cx, fac, nv)
    fb.op('JAlways', offset=ok)
    fb.label(nv)
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, x, prim_f), offset=ok)
    eta_m = _global_map(fb, b, cx, bks.REAL_ETA)
    x_eta, l_eta = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    _map_val(fb, b, cx, eta_m, x, block, dst=x_eta)
    fb.op('JSLte', a=x_eta, b=b.const('f64', R2_PARTNER_CRISIS_D), offset=ok)
    fb.op('JSGt', a=x_eta, b=b.const('f64', R2_PARTNER_IMMINENT_D), offset=block)
    fb.op('Mov', dst=l_eta, src=b.const('f64', bks.ETA_MAX))
    _map_val(fb, b, cx, eta_m, prim_f, lmiss, dst=l_eta)
    fb.label(lmiss)
    fb.op('JSGt', a=x_eta, b=l_eta, offset=block)
    fb.label(ok)


def _voluntary_truce_target_block(fb, b, cx, st, fac, x, t, block):
    """Jump to `block` when a voluntary truce (`PK_CONSOL`, `PK_TRUCE`, `PK_STAND`) targets the owner of `fac`'s
    active Level-2 campaign base (`CAMP_BASE[fac]`) or a recent campaign target (`PREV_TGT` / `bktg <= CONSOL_PREV_T`),
    unless ALL living MainBases of `fac` are actively besieged by an at-war enemy and taking damage (`mb_dmg`)."""
    from rules.peace import _main_base_siege_counts
    ok, chk, no_cb, no_pf, no_bt = (_uid(p) for p in ('vtb_ok', 'vtb_ck', 'vtb_cb', 'vtb_pf', 'vtb_bt'))
    mb_tot, mb_unb = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    mb_dmg = fb.reg(cx.t('bool'))
    _main_base_siege_counts(fb, b, cx, fac, st, mb_tot, mb_unb, mb_dmg)
    fb.op('JSLte', a=mb_tot, b=b.const('i32', 0), offset=chk)
    fb.op('JSGt', a=mb_unb, b=b.const('i32', 0), offset=chk)
    fb.op('JTrue', cond=mb_dmg, offset=ok)
    fb.label(chk)
    cbv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.CAMP_BASE), fb.dyn(fac))
    fb.op('JNull', reg=cbv, offset=no_cb)
    cbe = b.as_a(cbv, 'ent.Entity', no_cb)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', cbe), offset=no_cb)
    fb.op('JEq', a=b.call('ent.Entity.get_owner', cbe), b=x, offset=block)
    fb.label(no_cb)
    age = fb.reg(cx.t('f64'))
    f0 = b.const('f64', 0)
    pfv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PREV_TGT), fb.dyn(fac))
    fb.op('JNull', reg=pfv, offset=no_pf)
    fb.op('JNotEq', a=b.as_a(pfv, 'ent.Faction', no_pf), b=x, offset=no_pf)
    _age(fb, b, cx, _global_map(fb, b, cx, bks.PREV_T), fac, t, no_pf, dst=age)
    fb.op('JSLt', a=age, b=f0, offset=no_pf)
    fb.op('JSLte', a=age, b=b.const('f64', CONSOL_PREV_T), offset=block)
    fb.label(no_pf)
    _age(fb, b, cx, _pair_map(fb, b, cx, 'bktg', fac), x, t, no_bt, dst=age)
    fb.op('JSLt', a=age, b=f0, offset=no_bt)
    fb.op('JSLte', a=age, b=b.const('f64', CONSOL_PREV_T), offset=block)
    fb.label(no_bt)
    fb.label(ok)


def _plan_hold(fb, b, cx, fac, e, hold, t=None, mp=None, ep=None, helpers=None, st=None):
    """Jump to `hold` when our victory response targets another faction (`_bk_target`, real or voluntary) and `e` != it.
    At `PLAN_LEVEL >= 2` (all-in base-kill), non-target wars are always held (agreeing with `PK_TRUCE` and keeping
    voluntary campaigns 1-front); at `PLAN_LEVEL == 1`, `_phase0_stall_bypass` may release stalled Phase-0 holds."""
    free = _uid('phf')
    ld = _bk_target(fb, b, cx, fac, free)
    fb.op('JEq', a=ld, b=e, offset=free)
    if t is not None and mp is not None and ep is not None:
        byp = _uid('phb')
        bks.plan_level_below(fb, b, cx, fac, 2, byp)
        fb.op('JAlways', offset=hold)
        fb.label(byp)
        _phase0_stall_bypass(fb, b, cx, fac, ld, e, t, mp, ep, free, helpers=helpers, st=st)
    fb.op('JAlways', offset=hold)
    fb.label(free)


def propose(fb, b, cx, fac, e, kind, t, village=None):
    """The producers' one write: faction `fac` proposes action `kind` against / to faction `e` at game time `t`
    (`village`: the structure the proposal is about, read back by the dispatcher's row)."""
    b.call('haxe.ds.ObjectMap.set', _pair_map(fb, b, cx, f'pp{kind}', fac), fb.dyn(e), fb.dyn(t))
    if kind in SITE_KINDS:
        sites = _pair_map(fb, b, cx, f'pps{kind}', fac)
        if village is None:  # a coalition break can replace a village rescue on the same pair
            b.call('haxe.ds.ObjectMap.remove', sites, fb.dyn(e))
        else:
            b.call('haxe.ds.ObjectMap.set', sites, fb.dyn(e), fb.dyn(village))
    elif village is not None:
        raise ValueError(f'No site map for proposal {kind}')


def invalid_reason(fb, cx, dst):
    """Load the game's EReason.Invalid singleton for a failed order or trade callback."""
    from boot import enum_singletons
    if not hasattr(cx, 'ereason_globals'):
        cx.ereason_globals = enum_singletons(cx.code, 'EReason')[1]
    fb.op('GetGlobal', dst=dst, **{'global': cx.ereason_globals['Invalid']})


def _reasons(cx):
    """EReason construct names (the enum sendTrade returns; checkDeclareWar and declareWar return the same)."""
    sendt = cx.fn('logic.TradeManager.sendTrade')
    return [c.name.resolve(cx.code) for c in
            cx.code.types[cx.code.types[sendt.type.value].definition.ret.value].definition.constructs]


def build_pair_stance(cx):
    """aimod_pstance(fac, e) -> 0 none | 1 e is the leader our response targets | 2 e is a coalition member (see the
    module doc); pair map `psh` e -> the structure we hold a siege on, rewritten each call (removed when none)."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Faction')], cx.t('i32'))
    b = B(fb)
    res = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=res, src=b.const('i32', ST_NONE))
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    fb.op('JEq', a=0, b=1, offset='end')
    hold = _pair_map(fb, b, cx, 'psh', 0)
    b.call('haxe.ds.ObjectMap.remove', hold, fb.dyn(1))
    bsg = _pair_map(fb, b, cx, 'pbs', 0)  # e -> one of our structures that is besieged now (peace may save it), see below
    b.call('haxe.ds.ObjectMap.remove', bsg, fb.dyn(1))
    bkt = _bk_target(fb, b, cx, 0, 'nobk')
    fb.op('JNotEq', a=1, b=bkt, offset='notl')
    fb.op('Mov', dst=res, src=b.const('i32', ST_LEADER))
    fb.op('JAlways', offset='nobk')
    fb.label('notl')
    # our second racer (map `vtg2`, rules/victory.py): the other half of the race to 30k is no partner and no peace either; it reads as the
    # leader (war proposal, no truce, the peace gate's refusal), though the base campaign stays on `bkt`
    st2 = _uid('st2')
    r2 = _bk_target2(fb, b, cx, 0, st2)
    fb.op('JNotEq', a=1, b=r2, offset=st2)
    fb.op('Mov', dst=res, src=b.const('i32', ST_LEADER))
    fb.op('JAlways', offset='nobk')
    fb.label(st2)
    # Voluntary proactive pick: never classify third parties as coalition partners (`ST_PARTNER`).
    stp = _uid('stp')
    bks.plan_voluntary(fb, b, cx, 0, stp)
    fb.op('JAlways', offset='nobk')
    fb.label(stp)
    # a coalition member is a faction PUBLICLY at war with the leader our plan names (a shared enemy now). Its own plan
    # level (`bkv`) is its private decision: it does not say whom it targets (it may name another leader, or us), so it is
    # no evidence of a common target and is never read here
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', _state(fb, b, cx), 1, bkt), offset='nobk')
    # ... but not a hegemony contender of that leader (rules/bkstate.py `heg_contender`: the other half of the race to 30k is no
    # partner, the same reading as the coalition truce proposal in rules/bkill.py)
    heg_contender(fb, b, cx, 1, bkt, 'nobk')
    fb.op('Mov', dst=res, src=b.const('i32', ST_PARTNER))
    fb.label('nobk')
    # Only peace with the actual besieger can rescue a structure. The military defense pick
    # can instead be a neutral village, raiders, or another faction's siege on a different front.
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', _state(fb, b, cx), 0, 1), offset='end')
    own = b.cast(fb.get(0, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=own, offset='nbsg')
    si = b.const('i32', 0)
    b.loop_head('sieges')
    fb.op('JSGte', a=si, b=b.field(own, 'length'), offset='siege_done')
    raw = b.call('hl.types.ArrayObj.getDyn', own, si)
    fb.op('Incr', dst=si)
    dfs = b.as_a(raw, 'ent.Structure', 'sieges')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', dfs), offset='sieges')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', dfs), b=0, offset='sieges')
    sg = b.field(dfs, 'siege')
    fb.op('JNull', reg=sg, offset='sieges')
    fb.op('JEq', a=b.field(sg, 'besiegingFaction'), b=1, offset='besieged')
    fb.op('JNotEq', a=b.call('ent.comp.SiegeComponent.getOccupierFaction', sg), b=1, offset='sieges')
    fb.label('besieged')
    b.call('haxe.ds.ObjectMap.set', bsg, fb.dyn(1), fb.dyn(dfs))
    fb.op('JFalse', cond=b.call('ent.Structure.get_isMainBase', dfs), offset='sieges')
    fb.op('JAlways', offset='end')
    fb.label('siege_done')
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', bsg, fb.dyn(1)), offset='end')
    fb.label('nbsg')
    # Direct campaign commands can occupy a village without a Military order.
    armies, count = _my_armies(fb, b, 0, 'orders')
    army = _army_loop(fb, b, armies, count, fb.reg(cx.t('i32')), 'occ', 'orders')
    occupied = b.field(army, 'occupiedStructure')
    fb.op('JNull', reg=occupied, offset='occ')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', occupied), b=1, offset='occ')
    b.call('haxe.ds.ObjectMap.set', hold, fb.dyn(1), fb.dyn(occupied))
    fb.op('JAlways', offset='end')
    fb.label('orders')
    ctl = b.field(0, 'aiController')  # as army.py / common._defends reach our orders from a faction
    fb.op('JNull', reg=ctl, offset='end')
    orders = b.field(b.field(ctl, 'aiOrders'), 'orders')
    fb.op('JNull', reg=orders, offset='end')
    on = b.field(orders, 'length')
    i, idx, ph = (fb.reg(cx.t('i32')) for _ in range(3))
    fb.op('Int', dst=i, ptr=cx.code.add_i32(0).value)
    b.loop_head('ord')
    fb.op('JSGte', a=i, b=on, offset='end')
    o = b.cast(b.call('hl.types.ArrayObj.getDyn', orders, i), 'logic.ai.AIOrder')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=o, offset='ord')
    fb.op('EnumIndex', dst=idx, value=b.field(o, 'type'))
    fb.op('JNotEq', a=idx, b=b.const('i32', MILITARY), offset='ord')
    tt = b.field(o, 'targetType')
    fb.op('JNull', reg=tt, offset='ord')
    fb.op('EnumIndex', dst=idx, value=tt)
    fb.op('JNotEq', a=idx, b=b.const('i32', T_STRUCT), offset='ord')
    fb.op('Mov', dst=ph, src=b.field(o, 'phase'))
    fb.op('JSLt', a=ph, b=b.const('i32', ENGAGE), offset='ord')
    fb.op('JSGt', a=ph, b=b.const('i32', ACTION), offset='ord')
    s = b.as_a(b.call('logic.ai.AIOrder.getTarget', o), 'ent.Structure', 'ord')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', s), b=1, offset='ord')
    b.call('haxe.ds.ObjectMap.set', hold, fb.dyn(1), fb.dyn(s))
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    return fb.build()


def _grace_deadline(fb, b, cx, st, fac, victim, stamp, missing):
    """Absolute game seconds, before the UI's convertToDays rounding. Call only on a live grace refusal."""
    data = b.call('logic.state.State.getRelationshipData', st, fac, victim)
    fb.op('JNull', reg=data, offset=missing)
    start = b.field(data, stamp)
    fb.op('JNull', reg=start, offset=missing)
    end = fb.reg(cx.t('f64'))
    fb.op('ToSFloat', dst=end, src=b.call('$HDiplomacy.getGracingPeriodTime'))
    fb.op('Add', dst=end, a=end, b=b.cast(start, 'f64'))
    return end


def build_pair_wake(cx):
    """aimod_pwake(fac, e, cls, r): record the wake condition of a refused (or sent) action of class cls against e
    (see the module doc): maps `pw<cls>` (wake time) and `pf<cls>` (Influence needed, removed when not a funds wait)."""
    names = _reasons(cx)
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Faction'), cx.t('i32'), cx.t('i32')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    t = fb.reg(cx.t('f64'))
    st = _state(fb, b, cx)
    fb.op('Mov', dst=t, src=b.field(st, 'time'))
    wt, need = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Add', dst=wt, a=t, b=b.const('f64', PD_OTHER))
    fb.op('Mov', dst=need, src=b.const('f64', -1))
    ua = fb.reg(cx.t('bool'))  # an army wait (UnitsInEnemyTerritory): the condition is read at the retry, no time wait
    fb.op('Bool', dst=ua, value=False)
    fb.op('JEq', a=3, b=b.const('i32', names.index('UnitsInEnemyTerritory')), offset='army')
    fb.op('JEq', a=3, b=b.const('i32', names.index('MissingResources')), offset='funds')
    fb.op('JEq', a=3, b=b.const('i32', names.index('PeaceGracePeriod')), offset='pg')
    fb.op('JEq', a=3, b=b.const('i32', names.index('WarGracePeriod')), offset='wg')
    fb.op('JEq', a=3, b=b.const('i32', names.index('IsAlly')), offset='status')
    fb.op('JEq', a=3, b=b.const('i32', names.index('NoDeclareWarAsTributeLiege')), offset='status')
    fb.op('JAlways', offset='save')
    for label, stamp in (('pg', 'lastPeaceOfferingTime'), ('wg', 'lastDeclareWarTime')):
        fb.label(label)
        deadline = _grace_deadline(fb, b, cx, st, 0, 1, stamp, 'save')
        fb.op('JSLte', a=deadline, b=t, offset='save')  # inconsistent stamp: keep the bounded retry
        fb.op('Mov', dst=wt, src=deadline)
        fb.op('JAlways', offset='save')
    fb.label('status')
    fb.op('Add', dst=wt, a=t, b=b.const('f64', PD_STATUS))
    fb.op('JAlways', offset='save')
    fb.label('army')  # `_armies_hold` (WAR class only; the other classes keep the PD_OTHER wait)
    fb.op('Mov', dst=wt, src=t)
    fb.op('Bool', dst=ua, value=True)
    fb.op('JNotEq', a=2, b=b.const('i32', WAR), offset='other')
    fb.op('JAlways', offset='save')
    fb.label('other')
    fb.op('Add', dst=wt, a=t, b=b.const('f64', PD_OTHER))
    fb.op('Bool', dst=ua, value=False)
    fb.op('JAlways', offset='save')
    fb.label('funds')  # WAR: live `_war_funds_payable` (bounded retry on unreadable quote / apparent funds); TRUCE/FORCE: +PD_FUNDS
    inf = b.call('ent.Faction.getResource', 0, b.const('i32', RES_INFLUENCE))
    fb.op('JEq', a=2, b=b.const('i32', WAR), offset='wfunds')
    fb.op('Mov', dst=wt, src=t)
    fb.op('Add', dst=need, a=inf, b=b.const('f64', PD_FUNDS))
    fb.op('JAlways', offset='save')
    fb.label('wfunds')
    wq = _war_funds_payable(fb, b, cx, 0, 1, inf, unpayable='wshort', invalid='wretry')
    fb.label('wretry')  # unreadable quote, or engine refused MissingResources despite apparent funds -> bounded retry
    fb.op('Add', dst=wt, a=t, b=b.const('f64', PD_WAR_RETRY))
    fb.op('Mov', dst=need, src=b.const('f64', -1))
    fb.op('JAlways', offset='save')
    fb.label('wshort')  # genuine shortfall against current quote: wake as soon as payable (requoted live)
    fb.op('Mov', dst=wt, src=t)
    fb.op('Mov', dst=need, src=wq)
    fb.label('save')
    for c in (WAR, TRUCE, FORCE):
        nx = _uid('pwc')
        fb.op('JNotEq', a=2, b=b.const('i32', c), offset=nx)
        wm, fm = _pair_map(fb, b, cx, f'pw{c}', 0), _pair_map(fb, b, cx, f'pf{c}', 0)
        b.call('haxe.ds.ObjectMap.set', wm, fb.dyn(1), fb.dyn(wt))
        b.call('haxe.ds.ObjectMap.remove', fm, fb.dyn(1))
        if c == WAR:
            am = _pair_map(fb, b, cx, 'pa0', 0)
            b.call('haxe.ds.ObjectMap.remove', am, fb.dyn(1))
            no_a = _uid('pna')
            fb.op('JFalse', cond=ua, offset=no_a)
            b.call('haxe.ds.ObjectMap.set', am, fb.dyn(1), fb.dyn(t))
            fb.label(no_a)
        fb.op('JSLt', a=need, b=b.const('f64', 0), offset='end')
        b.call('haxe.ds.ObjectMap.set', fm, fb.dyn(1), fb.dyn(need))
        fb.op('JAlways', offset='end')
        fb.label(nx)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()


def build_pair_decide(cx, helpers, fpow, stance, wake):
    """aimod_pdec(mil, dt): two-pass global-priority pair diplomacy scheduler (Arch Step 4).
    - Pass 1: Scan all living non-self peers, consume live proposals (`pp1..pp9` + waiting `PK_PLEDGE`), compute
      stance/DMZ/power/siege snapshots, and collect active peers into `peers`.
    - Pass 2: Dispatch proposals globally across ALL collected peers in strict priority order:
        PK_PLEDGE > PK_BKWAR(V_TGT) > PK_BREAK > PK_FORCE > PK_BKWAR(V_TGT2) >
        PK_TRUCE > PK_CONSOL > PK_GUARD > PK_DMZ > PK_STAND
      re-reading live `Influence` and `areAtWar` at dispatch time so lower-priority actions on earlier faction
      indices can never starve `PK_BKWAR` or capital-saving `PK_BREAK`/`PK_FORCE`.
    - Pass 3: Emit throttled `pdec` `wait`/`none` for any active peer where no proposal ran or logged."""
    from rules.pairsched import build_pair_exec_pact, build_pair_exec_war
    from rules.peacepledge import emit_peace_find_waiting
    names = _reasons(cx)
    succ = names.index('Success')
    sendt = cx.fn('logic.TradeManager.sendTrade')
    style_t = cx.code.types[sendt.type.value].definition.args[2].value
    snames = [c_.name.resolve(cx.code) for c_ in cx.code.types[style_t].definition.constructs]
    exec_war = build_pair_exec_war(cx, helpers, wake, succ)
    exec_pact = build_pair_exec_pact(cx, helpers, wake, succ, style_t, snames)
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    fac = b.field(b.field(0, 'controller'), 'owner')
    fb.op('JNull', reg=fac, offset='end')
    st = _state(fb, b, cx)
    t = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=t, src=b.field(st, 'time'))
    _tick(fb, b, cx, t, PD_T, 'end')
    fb.op('Call1', dst=void, fun=helpers['rpon'], arg0=fac)  # rules/roleplay.py: the policy's `rpon` rows, once per faction
    facs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=facs, offset='end')
    dm = b.field(st, 'diplomacy')
    fb.op('JNull', reg=dm, offset='end')
    mp = fb.reg(cx.t('f64'))
    fb.op('Call2', dst=mp, fun=fpow, arg0=fac, arg1=fac)
    rsv = inf_reserve(fb, b, cx, fac, fb.reg(cx.t('f64')))  # council reserve (0: none), read once per pass
    vd = plan_did(fb, b, cx, fac)
    prim_f = b.var_null('ent.Faction')
    p1_r = _bk_target(fb, b, cx, fac, 'no_p1')
    fb.op('Mov', dst=prim_f, src=p1_r)
    fb.label('no_p1')
    kinds = (PK_DMZ, PK_GUARD, PK_BKWAR, PK_TRUCE, PK_FORCE, PK_BREAK, PK_STAND, PK_CONSOL)
    pp = {k: _pair_map(fb, b, cx, f'pp{k}', fac) for k in kinds}
    pw0 = _pair_map(fb, b, cx, f'pw{WAR}', fac)
    pf0 = _pair_map(fb, b, cx, f'pf{WAR}', fac)
    pa0 = _pair_map(fb, b, cx, 'pa0', fac)
    pto, psh, lgm, pbk = (_pair_map(fb, b, cx, nm, fac) for nm in ('pto', 'psh', 'pdl', 'pbk'))
    dmn, dmc, dmo = (_pair_map(fb, b, cx, nm, fac) for nm in ('dmzn', 'dmzc', 'dmzo'))
    peers = _new_array(fb, b, cx)

    # ---- Pass 1: Collect active peer snapshots across all living non-self factions
    x = fb.reg(cx.t('ent.Faction'))
    i, live, stc, n, cap, is_p, zero = (fb.reg(cx.t('i32')) for _ in range(7))
    q, oa, ep = (fb.reg(cx.t('f64')) for _ in range(3))
    pcmd_c = fb.reg(cx.t('dyn'))
    aw, offer = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    fb.op('Mov', dst=zero, src=b.const('i32', 0))
    fb.op('Mov', dst=i, src=zero)
    b.loop_head('pf')
    fb.op('JSGte', a=i, b=b.field(facs, 'length'), offset='pass2')
    fb.op('Mov', dst=x, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, i), 'ent.Faction'))
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=x, offset='pf')
    fb.op('JEq', a=x, b=fac, offset='pf')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', x), offset='pf')
    fb.op('Mov', dst=live, src=zero)
    for k in kinds:
        miss = _uid('pk')
        _age(fb, b, cx, pp[k], x, t, miss, dst=q)
        fb.op('JSGt', a=q, b=b.const('f64', PD_TTL), offset=miss)
        fb.op('Add', dst=live, a=live, b=b.const('i32', 1 << (k - 1)))
        fb.label(miss)
        b.call('haxe.ds.ObjectMap.remove', pp[k], fb.dyn(x))
    fb.op('Null', dst=pcmd_c)
    no_pcmd = _uid('npc')
    emit_peace_find_waiting(fb, b, cx, fac, x, t, pcmd_c, no_pcmd)
    fb.op('Add', dst=live, a=live, b=b.const('i32', 1 << (PK_PLEDGE - 1)))
    fb.label(no_pcmd)
    fb.op('JEq', a=live, b=zero, offset='pf')
    fb.op('Mov', dst=aw, src=b.call('logic.state.State.areAtWar', st, fac, x))
    skip_b = _uid('nbk')
    fb.op('JFalse', cond=aw, offset=skip_b)  # war ended bought peace and pending WAR wake holds
    for wm_ in (pbk, pw0, pf0, pa0):
        b.call('haxe.ds.ObjectMap.remove', wm_, fb.dyn(x))
    fb.label(skip_b)
    fb.op('Call2', dst=stc, fun=stance, arg0=fac, arg1=x)
    fb.op('Bool', dst=offer, value=False)
    nof = _uid('nof')
    _age(fb, b, cx, pto, x, t, nof, dst=q)
    fb.op('JSGt', a=q, b=b.const('f64', PD_HOLD), offset=nof)
    fb.op('Bool', dst=offer, value=True)
    fb.label(nof)
    fb.op('Mov', dst=n, src=b.const('i32', -1))
    fb.op('Mov', dst=cap, src=b.const('i32', -1))
    fb.op('Mov', dst=oa, src=b.const('f64', -1))
    for m, dst, tp in ((dmn, n, 'i32'), (dmc, cap, 'i32')):
        no = _uid('ob')
        _map_val(fb, b, cx, m, x, no, dst=dst, typ=tp)
        fb.label(no)
    no = _uid('ob')
    _age(fb, b, cx, dmo, x, t, no, dst=oa)
    fb.label(no)
    fb.op('Call2', dst=ep, fun=fpow, arg0=x, arg1=fac)
    hv = b.cast(b.call('haxe.ds.ObjectMap.get', psh, fb.dyn(x)), 'ent.Structure')
    fb.op('Mov', dst=is_p, src=zero)
    np1 = _uid('np1')
    fb.op('JNull', reg=prim_f, offset=np1)
    fb.op('JNotEq', a=x, b=prim_f, offset=np1)
    fb.op('Mov', dst=is_p, src=b.const('i32', 1))
    fb.label(np1)
    rec = fb.reg(cx.t('dynobj'))
    fb.op('New', dst=rec)
    for key_, reg_ in (('x', x), ('live', live), ('stc', stc), ('offer', offer), ('n', n), ('cap', cap),
                       ('oa', oa), ('ep', ep), ('hv', hv), ('pcmd', pcmd_c), ('prim', is_p),
                       ('acted', zero), ('rowed', zero)):
        b.put(rec, key_, reg_)
    b.call('hl.types.ArrayObj.push', peers, fb.dyn(rec))
    fb.op('JAlways', offset='pf')

    # ---- Pass 2: Global-priority dispatch across ALL collected peers
    fb.label('pass2')
    plen = b.field(peers, 'length')
    fb.op('JSLte', a=plen, b=zero, offset='end')
    pi, r_act, r_lv, r_pr, r_bit = (fb.reg(cx.t('i32')) for _ in range(5))
    r_ok = fb.reg(cx.t('bool'))
    rdyn = fb.reg(cx.t('dyn'))
    # Strict global priority order:
    # PK_PLEDGE > PK_BKWAR(V_TGT) > PK_BREAK > PK_TRUCE > PK_FORCE > PK_BKWAR(V_TGT2) > PK_CONSOL > PK_GUARD > PK_DMZ > PK_STAND
    slots = (
        (PK_PLEDGE, None, exec_pact),
        (PK_BKWAR,  1,    exec_war),
        (PK_BREAK,  None, exec_pact),
        (PK_TRUCE,  None, exec_pact),
        (PK_FORCE,  None, exec_pact),
        (PK_BKWAR,  0,    exec_war),
        (PK_CONSOL, None, exec_pact),
        (PK_GUARD,  None, exec_war),
        (PK_DMZ,    None, exec_war),
        (PK_STAND,  None, exec_pact),
    )
    for s_idx, (sk, want_prim, fn_id) in enumerate(slots):
        sl_lp, sl_dn = f's2l_{s_idx}', f's2d_{s_idx}'
        fb.op('Mov', dst=pi, src=zero)
        b.loop_head(sl_lp)
        fb.op('JSGte', a=pi, b=plen, offset=sl_dn)
        fb.op('Mov', dst=rdyn, src=b.call('hl.types.ArrayObj.getDyn', peers, pi))
        fb.op('Incr', dst=pi)
        fb.op('JNull', reg=rdyn, offset=sl_lp)
        fb.op('SafeCast', dst=r_act, src=fb.get(rdyn, 'acted'))
        fb.op('JNotEq', a=r_act, b=zero, offset=sl_lp)
        fb.op('SafeCast', dst=r_lv, src=fb.get(rdyn, 'live'))
        fb.op('And', dst=r_bit, a=r_lv, b=b.const('i32', 1 << (sk - 1)))
        fb.op('JEq', a=r_bit, b=zero, offset=sl_lp)
        if want_prim is not None:
            fb.op('SafeCast', dst=r_pr, src=fb.get(rdyn, 'prim'))
            fb.op('JNotEq', a=r_pr, b=b.const('i32', want_prim), offset=sl_lp)
        if sk == PK_BKWAR and want_prim == 0:
            fb.op('Mov', dst=x, src=b.cast(fb.get(rdyn, 'x'), 'ent.Faction'))
            fb.op('JNull', reg=x, offset=sl_lp)
            _coalition_partner_war_block(fb, b, cx, st, fac, x, prim_f, sl_lp)
        elif sk in (PK_CONSOL, PK_TRUCE, PK_STAND):
            fb.op('Mov', dst=x, src=b.cast(fb.get(rdyn, 'x'), 'ent.Faction'))
            fb.op('JNull', reg=x, offset=sl_lp)
            _voluntary_truce_target_block(fb, b, cx, st, fac, x, t, sl_lp)
        fb.op('CallN', dst=r_ok, fun=fn_id, args=[0, st, fac, rdyn, b.const('i32', sk), t, mp, rsv, vd])
        fb.op('JAlways', offset=sl_lp)
        fb.label(sl_dn)

    # ---- Pass 3: Throttled `pdec` `wait` / `none` for peers where nothing executed or logged
    r_row = fb.reg(cx.t('i32'))
    ri_m1 = b.const('i32', -1)
    sv_nil = b.var_null('ent.Structure')
    inf = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=pi, src=zero)
    b.loop_head('p3l')
    fb.op('JSGte', a=pi, b=plen, offset='end')
    fb.op('Mov', dst=rdyn, src=b.call('hl.types.ArrayObj.getDyn', peers, pi))
    fb.op('Incr', dst=pi)
    fb.op('JNull', reg=rdyn, offset='p3l')
    fb.op('SafeCast', dst=r_act, src=fb.get(rdyn, 'acted'))
    fb.op('JNotEq', a=r_act, b=zero, offset='p3l')
    fb.op('SafeCast', dst=r_row, src=fb.get(rdyn, 'rowed'))
    fb.op('JNotEq', a=r_row, b=zero, offset='p3l')
    fb.op('Mov', dst=x, src=b.cast(fb.get(rdyn, 'x'), 'ent.Faction'))
    fb.op('JNull', reg=x, offset='p3l')
    wgo = _uid('wgo')
    _age(fb, b, cx, lgm, x, t, wgo, dst=q)
    fb.op('JSLt', a=q, b=b.const('f64', PD_LOG), offset='p3l')
    fb.label(wgo)
    b.call('haxe.ds.ObjectMap.set', lgm, fb.dyn(x), fb.dyn(t))
    fb.op('SafeCast', dst=stc, src=fb.get(rdyn, 'stc'))
    fb.op('SafeCast', dst=live, src=fb.get(rdyn, 'live'))
    fb.op('SafeCast', dst=n, src=fb.get(rdyn, 'n'))
    fb.op('SafeCast', dst=cap, src=fb.get(rdyn, 'cap'))
    fb.op('SafeCast', dst=oa, src=fb.get(rdyn, 'oa'))
    fb.op('SafeCast', dst=ep, src=fb.get(rdyn, 'ep'))
    hv_w = b.cast(fb.get(rdyn, 'hv'), 'ent.Structure')
    fb.op('Mov', dst=inf, src=b.call('ent.Faction.getResource', fac, b.const('i32', RES_INFLUENCE)))
    _log_ev(fb, b, cx, helpers, 'pdec', [('f', fb.get(fac, 'kind')), ('to', fb.get(x, 'kind')), ('act', 'wait'),
                                         ('why', 'none'), ('r', ri_m1), ('st', stc), ('live', live), ('lost', live),
                                         ('n', n), ('cap', cap), ('oa', oa), ('s', sv_nil), ('hold', hv_w),
                                         ('M', mp), ('E', ep), ('inf', inf), ('res', rsv), ('vd', vd)])
    fb.op('JAlways', offset='p3l')
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()


def _order_row(fb, b, cx, helpers, fpow, fac, victim, tgt, stc, ri, inf, rsv, psh, act, why):
    """One `pdec` row of an order's war on `victim` (rows `order` and `assassin`; `tgt` the order's target structure)."""
    mp, ep, lv, nn, oa = (fb.reg(cx.t(x)) for x in ('f64', 'f64', 'i32', 'i32', 'f64'))
    fb.op('Call2', dst=mp, fun=fpow, arg0=fac, arg1=fac)
    fb.op('Call2', dst=ep, fun=fpow, arg0=victim, arg1=fac)
    fb.op('Mov', dst=lv, src=b.const('i32', 0))
    fb.op('Mov', dst=nn, src=b.const('i32', -1))
    fb.op('Mov', dst=oa, src=b.const('f64', -1))
    hv = b.cast(b.call('haxe.ds.ObjectMap.get', psh, fb.dyn(victim)), 'ent.Structure')
    _log_ev(fb, b, cx, helpers, 'pdec', [('f', fb.get(fac, 'kind')), ('to', fb.get(victim, 'kind')), ('act', act),
                                         ('why', why), ('r', ri), ('st', stc), ('live', lv), ('lost', lv),
                                         ('n', nn), ('cap', nn), ('oa', oa), ('s', tgt), ('hold', hv),
                                         ('M', mp), ('E', ep), ('inf', inf), ('res', rsv),
                                         ('vd', plan_did(fb, b, cx, fac))])


def _war_ask(fb, b, cx, helpers, wake, dm, succ, fac, victim, stc, t, q, ri, inf, rsv, pto, pw0, pf0, refuse, banned, allow):
    """What `pdec` asks of a war on `victim` (a peace target of `fac`) for an order: stance, roleplay ban, plan, bought
    peace, our offer window, council reserve, WAR wake record, army wait, the engine's checkDeclareWar. Jumps to `banned`
    (roleplay ban), `refuse` (any wait or refusal; the wake record is set for an engine refusal) or `allow` (the engine
    allows it; nothing is declared here). A null answer refuses. Returns (the army wait map, a void register)."""
    fb.op('JEq', a=stc, b=b.const('i32', ST_PARTNER), offset=refuse)  # a partner is never a war target
    ban = fb.reg(cx.t('bool'))  # roleplay ban (rules/roleplay.py): first, ahead of the plan / reserve / wake checks
    fb.op('Call2', dst=ban, fun=helpers['rpban'], arg0=fac, arg1=victim)
    fb.op('JTrue', cond=ban, offset=banned)
    _plan_hold(fb, b, cx, fac, victim, refuse)  # our plan targets another faction
    _bought_hold(fb, b, cx, _pair_map(fb, b, cx, 'pbk', fac), fac, victim, refuse)  # a peace we bought keeps its purpose
    if 'pivot_state' in helpers:
        opiv = fb.reg(cx.t('i32'))
        fb.op('Call2', dst=opiv, fun=helpers['pivot_state'], arg0=fac, arg1=victim)
        fb.op('JEq', a=opiv, b=b.const('i32', 1), offset=refuse)
    if 'front_budget' in helpers:
        ourg, ofc = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
        fb.op('Mov', dst=ourg, src=b.const('i32', 0))
        ou2, oud = _uid('ou2'), _uid('oud')
        fb.op('JNotEq', a=_bk_target(fb, b, cx, fac, ou2), b=victim, offset=ou2)
        fb.op('Mov', dst=ourg, src=b.const('i32', 2))
        fb.op('JAlways', offset=oud)
        fb.label(ou2)
        fb.op('JNotEq', a=_bk_target2(fb, b, cx, fac, oud), b=victim, offset=oud)
        fb.op('Mov', dst=ourg, src=b.const('i32', 1))
        fb.label(oud)
        fb.op('Call3', dst=ofc, fun=helpers['front_budget'], arg0=fac, arg1=victim, arg2=ourg)
        fb.op('JSLte', a=ofc, b=b.const('i32', 0), offset=refuse)
    off = _uid('oo')
    _age(fb, b, cx, pto, victim, t, off, dst=q)  # our own offer to the pair is waiting for its answer
    fb.op('JSLte', a=q, b=b.const('f64', PD_HOLD), offset=refuse)
    fb.label(off)
    rok = _uid('orv')  # the council reserve (read above) is Influence this war must not spend
    fb.op('JSLte', a=rsv, b=b.const('f64', 0), offset=rok)
    _war_funds_payable(fb, b, cx, fac, victim, inf, unpayable=refuse, invalid=refuse, rsv=rsv)
    fb.label(rok)
    _war_wake_ok(fb, b, cx, fac, victim, t, inf, pw0, pf0, refuse, q=q)
    pa0 = _pair_map(fb, b, cx, 'pa0', fac)
    _armies_hold(fb, b, cx, pa0, fac, victim, refuse)  # UnitsInEnemyTerritory: ask again once our armies left their land
    ck = b.call('logic.state.DiplomacyManager.checkDeclareWar', dm, fac, victim)
    fb.op('JNull', reg=ck, offset=refuse)
    fb.op('EnumIndex', dst=ri, value=ck)
    fb.op('JEq', a=ri, b=b.const('i32', succ), offset=allow)
    v = fb.reg(cx.t('void'))
    fb.op('Call4', dst=v, fun=wake, arg0=fac, arg1=victim, arg2=b.const('i32', WAR), arg3=ri)
    fb.op('JAlways', offset=refuse)
    return pa0, v


def build_order_war(cx, helpers, fpow, stance, wake):
    """The war vanilla declares when an order it creates targets a faction at peace, decided by the pair decision.

    `AIOrders.addOrder` plans the order's move steps and passes the result to its completion closure (`onOrderComplete`,
    bound at addOrder's first InstanceClosure): on Success, when the target structure's owner is not the AI itself and
    `State.areAtPeace`, vanilla calls `DiplomacyManager.declareWar(us, owner)` and goes on with the order. Orders at
    peace partners are made by vanilla's own selection (AIMilitary.checkStructures / tryArmyAction / forceAction,
    Spying, AIUnits) and by our rules' orders; this closure was a second, unconditional writer of the war status that
    ignored the stance, the wake records and our offer window. Declined it would not have stopped the order: the order
    would walk to a peace partner's village and stall there (siege on a target that cannot be attacked).

    The wrapper (installed on the InstanceClosure op, same signature as the closure) leaves everything but "Success
    against a peace target" to vanilla. For that case it asks what `aimod_pdec` asks of a war proposal: the stance (a
    partner is never a war target), our own offer window `pto`, the WAR wake record, the engine's checkDeclareWar. Allowed:
    it declares the war itself (so the closure sees war and declares nothing), clears the wake record, logs `pdec` act war
    why order, and runs the closure with the result unchanged. Refused: the wake record is set for the engine's reason
    (a refusal by a gate before the engine logs nothing new), `pdec` act blocked why order is logged (throttled PD_LOG
    s per pair), and the closure runs with reason Invalid: vanilla's own failure path, `AIOrder.stop(order, Cancel)` and
    the creator's callback, so the order ends at once and nothing stalls. Once peace is known, only an explicit
    success restores the original result. An interrupted declaration must never be attempted again by the closure.

    Only war actions ask (`action` ArmyFight / ArmySiege). A Move, Investigate* or SendAssassin order at a peace partner
    completes without a war: the wrapper marks the pair (`onw`) for the run of the closure and `build_order_nowar` makes
    the closure's own declareWar a no-op. No refusal, no cancel, no `pdec` row, no roleplay `rpblk` for such an order."""
    from rules.vgate import vanilla_gate
    names = _reasons(cx)
    succ = names.index('Success')
    add = cx.fn('logic.ai.AIOrders.addOrder')
    war_fn = cx.fn('logic.state.DiplomacyManager.declareWar').findex.value
    by_id = {f.findex.value: f for f in cx.code.functions}
    sites = [op for op in add.ops if op.op == 'InstanceClosure' and any(
        o.op.startswith('Call') and o.df.get('fun') is not None and o.df['fun'].value == war_fn
        for o in by_id[op.df['fun'].value].ops)]
    if len(sites) != 1:
        raise ValueError(f'order-war: expected 1 addOrder completion closure that declares war, found {len(sites)}')
    orig = by_id[sites[0].df['fun'].value]
    tid = orig.findex.value
    cx.order_closure = tid
    ft = cx.code.types[orig.type.value].definition
    args = [a.value for a in ft.args]
    if len(args) != 3 or args[2] != cx.code.types[cx.fn('logic.TradeManager.sendTrade').type.value].definition.ret.value:
        raise ValueError('order-war: the completion closure is not (ctx, AIOrder, EReason)')
    fb = FB(cx, args, ft.ret.value, fun_type=orig.type.value)
    b = B(fb)
    void = fb.reg(ft.ret.value)
    rsn = fb.reg(args[2])
    fb.op('Mov', dst=rsn, src=2)
    nwm, nwv = fb.reg(cx.t('haxe.ds.ObjectMap')), fb.reg(cx.t('ent.Faction'))  # the `onw` mark set for the closure's run
    fb.op('Null', dst=nwm)
    fb.op('Null', dst=nwv)
    guard = fb.try_()
    fb.op('JNull', reg=1, offset='end')
    ri, stc = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=ri, value=2)
    fb.op('JNotEq', a=ri, b=b.const('i32', succ), offset='end')
    fac = b.call('logic.ai.AIOrder.get_faction', 1)
    fb.op('JNull', reg=fac, offset='end')
    vanilla_gate(fb, b, fac, 'end')  # rules/vgate.py: a vanilla faction keeps vanilla's declaration
    tgt = b.call('logic.ai.AIOrder.getTarget', 1)
    fb.op('JNull', reg=tgt, offset='end')
    victim = b.call('ent.Entity.get_owner', tgt)
    fb.op('JNotNull', reg=victim, offset='owned')
    # an ownerless target of a war action: a neutral sietch has no owner but the Fremen player is its diplomatic owner
    # (Structure.get_diplomaticOwner), so pillaging it with Fremen not at war is treason (`Faction.attackerImplications`);
    # no war is declared for it (the pair decision knows no such victim): the order ends through the failure path (Invalid)
    oact = b.cast(fb.get(1, 'action'), 'String')
    fb.op('JNull', reg=oact, offset='end')
    for kind in HOSTILE_ACTIONS:
        fb.op('JEq', a=b.call('String.__compare', oact, fb.dyn(fb.string(kind))), b=b.const('i32', 0), offset='ownerless')
    fb.op('JAlways', offset='end')
    fb.label('ownerless')
    otow = _treason_target(fb, b, cx, fac, tgt, 'otreason')
    fb.op('JAlways', offset='end')
    fb.label('otreason')
    invalid_reason(fb, cx, rsn)
    _treason_log(fb, b, cx, helpers, fac, tgt, otow, 'order', fac)
    fb.op('JAlways', offset='end')
    fb.label('owned')
    fb.op('JEq', a=victim, b=fac, offset='end')
    st = _state(fb, b, cx)
    fb.op('JFalse', cond=b.call('logic.state.State.areAtPeace', st, fac, victim), offset='end')  # war or other: vanilla
    act = b.cast(fb.get(1, 'action'), 'String')
    fb.op('JNull', reg=act, offset='end')
    for kind in ('ArmyFight', 'ArmySiege'):  # the only actions that start a war (addOrder's attack steps)
        fb.op('JEq', a=b.call('String.__compare', act, fb.dyn(fb.string(kind))), b=b.const('i32', 0), offset='warask')
    fb.op('Mov', dst=nwm, src=_pair_map(fb, b, cx, 'onw', fac))  # Move / Investigate* / SendAssassin: no war, no ask
    fb.op('Mov', dst=nwv, src=victim)
    b.call('haxe.ds.ObjectMap.set', nwm, fb.dyn(victim), fb.dyn(victim))  # build_order_nowar reads it during the closure
    fb.op('JAlways', offset='end')
    fb.label('warask')
    invalid_reason(fb, cx, rsn)
    dm = b.field(st, 'diplomacy')
    fb.op('JNull', reg=dm, offset='end')
    t = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=t, src=b.field(st, 'time'))
    q = fb.reg(cx.t('f64'))
    pto, pw0, pf0, psh = (_pair_map(fb, b, cx, n, fac) for n in ('pto', 'pw0', 'pf0', 'psh'))
    lgm = _pair_map(fb, b, cx, 'pdlo', fac)
    inf = b.call('ent.Faction.getResource', fac, b.const('i32', RES_INFLUENCE))
    rsv = inf_reserve(fb, b, cx, fac, fb.reg(cx.t('f64')))
    fb.op('Call2', dst=stc, fun=stance, arg0=fac, arg1=victim)
    fb.op('Int', dst=ri, ptr=cx.code.add_i32(-1).value)

    def row(act):
        _order_row(fb, b, cx, helpers, fpow, fac, victim, tgt, stc, ri, inf, rsv, psh, act, 'order')

    def blocked(why_logged):
        """Refused: the order ends through vanilla's failure path (row throttled per pair)."""
        fb.label(why_logged)
        no = _uid('ob')
        _age(fb, b, cx, lgm, victim, t, no, dst=q)
        fb.op('JSLt', a=q, b=b.const('f64', PD_LOG), offset='end')
        fb.label(no)
        b.call('haxe.ds.ObjectMap.set', lgm, fb.dyn(victim), fb.dyn(t))
        row('blocked')
        fb.op('JAlways', offset='end')

    pa0, v = _war_ask(fb, b, cx, helpers, wake, dm, succ, fac, victim, stc, t, q, ri, inf, rsv, pto, pw0, pf0, 'gated', 'banned', 'declare')
    fb.label('declare')
    rr = b.call('logic.state.DiplomacyManager.declareWar', dm, fac, victim)
    fb.op('Int', dst=ri, ptr=cx.code.add_i32(-1).value)
    nr = _uid('onr')
    fb.op('JNull', reg=rr, offset=nr)
    fb.op('EnumIndex', dst=ri, value=rr)
    fb.label(nr)
    fb.op('JEq', a=ri, b=b.const('i32', succ), offset='won')
    fb.op('Call4', dst=v, fun=wake, arg0=fac, arg1=victim, arg2=b.const('i32', WAR), arg3=ri)
    fb.op('JAlways', offset='gated')
    fb.label('won')
    fb.op('Mov', dst=rsn, src=2)
    b.call('haxe.ds.ObjectMap.remove', pw0, fb.dyn(victim))
    b.call('haxe.ds.ObjectMap.remove', pf0, fb.dyn(victim))
    b.call('haxe.ds.ObjectMap.remove', pa0, fb.dyn(victim))
    row('war')
    fb.op('JAlways', offset='end')
    blocked('gated')
    fb.label('banned')  # the order ends through the refused path (reason Invalid); `rpblk` src order, throttled per pair
    rpl = _pair_map(fb, b, cx, 'rpl0', fac)
    go = _uid('rpg')
    _age(fb, b, cx, rpl, victim, t, go, dst=q)
    fb.op('JSLt', a=q, b=b.const('f64', PD_LOG), offset='end')
    fb.label(go)
    b.call('haxe.ds.ObjectMap.set', rpl, fb.dyn(victim), fb.dyn(t))
    mp, ep, lv = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('i32'))
    fb.op('Call2', dst=mp, fun=fpow, arg0=fac, arg1=fac)
    fb.op('Call2', dst=ep, fun=fpow, arg0=victim, arg1=fac)
    fb.op('Mov', dst=lv, src=b.const('i32', 0))
    _rpblk_row(fb, b, cx, helpers, fac, victim, 'order', tgt, mp, ep, stc, lv, inf)
    fb.op('JAlways', offset='end')
    fb.label('end')
    fb.end_try(guard)
    fb.op('Call3', dst=void, fun=tid, arg0=0, arg1=1, arg2=rsn)
    clr = _uid('nwc')
    fb.op('JNull', reg=nwm, offset=clr)
    b.call('haxe.ds.ObjectMap.remove', nwm, fb.dyn(nwv))
    fb.label(clr)
    fb.op('Ret', ret=void)
    w = fb.build()
    sites[0].df['fun'].value = w
    return w


def build_order_nowar(cx, new_ids):
    """The declareWar call of vanilla's order-completion closure (the one `build_order_war` wraps) for an order that is not
    a war action. The closure is bound for every order `addOrder` makes, and on Success it declares war whenever the
    target's owner is at peace with us: for ArmyFight / ArmySiege that is the war the order needs, but a Move,
    InvestigateVillage / InvestigateEvent or SendAssassin order at a peace partner's village would also break the peace
    (vanilla: an assassin that reaches a village of a peace partner starts a war). Assassination needs no war, so those
    orders must complete without one.

    The call is replaced by a wrapper of declareWar's signature: while `build_order_war` holds the mark `onw` (fac -> the
    victim, set for the run of the closure of a non-war order) for this pair, it answers Success and declares nothing;
    otherwise it is the original call."""
    war = cx.fn('logic.state.DiplomacyManager.declareWar')
    by_id = {f.findex.value: f for f in cx.code.functions}
    orig = by_id[cx.order_closure]  # recorded by build_order_war (run first): vanilla's closure behind its wrapper
    sites = [o for o in orig.ops if o.op.startswith('Call') and o.df.get('fun') is not None
             and o.df['fun'].value == war.findex.value]
    if len(sites) != 1:
        raise ValueError(f'order-nowar: expected 1 declareWar call in the completion closure, found {len(sites)}')
    ft = cx.code.types[war.type.value].definition
    args = [a.value for a in ft.args]  # 0 DiplomacyManager, 1 us, 2 them
    fb = FB(cx, args, ft.ret.value, fun_type=war.type.value)
    b = B(fb)
    res, skip = fb.reg(ft.ret.value), fb.reg(cx.t('bool'))
    fb.op('Null', dst=res)
    fb.op('Bool', dst=skip, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=1, offset='end')
    fb.op('JNull', reg=2, offset='end')
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _pair_map(fb, b, cx, 'onw', 1), fb.dyn(2)), offset='end')
    if not hasattr(cx, 'ereason_globals'):
        from boot import enum_singletons
        cx.ereason_globals = enum_singletons(cx.code, 'EReason')[1]
    fb.op('GetGlobal', dst=res, **{'global': cx.ereason_globals['Success']})
    fb.op('Bool', dst=skip, value=True)
    fb.label('end')
    fb.end_try(guard)
    fb.op('JTrue', cond=skip, offset='ret')
    fb.op('CallN', dst=res, fun=war.findex.value, args=list(range(len(args))))
    fb.label('ret')
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    sites[0].df['fun'].value = w
    return w
