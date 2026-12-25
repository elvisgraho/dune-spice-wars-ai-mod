"""Pair decisions (docs/AI-POLICY.md): producers propose, one local dispatcher decides per directed pair.

The diplomatic producers no longer call the engine themselves. Each only reads its own facts and writes a proposal
(`propose`, pair map `pp<kind>`: other faction -> game time of the proposal):

- PK_DMZ    rules/dmz.py `aimod_dmz`: a truce partner holds the border villages that break the truce (observation maps
            `dmzn` / `dmzc` / `dmze` / `dmzo` keep the counts and when they were read);
- PK_GUARD  rules/dmz.py `aimod_pguard`: a truce partner sieges or occupies our next Annex and we are stronger there
            (`pps`: the village);
- PK_BKWAR  rules/bkill.py `aimod_bkprop`: war on the leader our victory response names;
- PK_TRUCE  rules/bkill.py `aimod_bkprop`: a Non-aggression Pact offer to a coalition member at war with us;
- PK_FORCE  rules/peace.py `aimod_fpeace`: ForcePeace over a structure we gave up (`pps`: the structure), or over the
            attacker of our besieged main base once a Normal offer to it went unanswered (a force-capable faction);
- PK_STAND  rules/standpact.py `aimod_spact`: a Normal Non-aggression Pact offer to the cheapest at-war faction that is no target and no
            fight of ours, bought with Influence above the surplus floor by a faction whose Standing no charter admits (+4 per council);
- PK_BREAK  rules/peace.py `aimod_fpeace`: a Normal Non-aggression Pact offer to the cheapest, least threatening faction
            besieging our main base (the coalition break, AI-POLICY "Own base under a coalition"); no stance condition
            but the leader we target (we are the besieged one, usually the leader itself).

`aimod_pdec` (build_pair_decide, last in the chain after every producer, every PD_T s per faction) takes every other
living faction in turn: our facts (at war, outstanding offer of ours, the pair's wake records), the proposals no older
than PD_TTL (a dead one is simply not read), the stance (`aimod_pstance`), then ONE action: the first proposal in
priority BKWAR > TRUCE > BREAK > FORCE > GUARD > DMZ > STAND that is legal now. A proposal is consumed whatever happens; a producer
that still holds writes it again. Only one engine mutation per pair per pass: declareWar, or one sendTrade. The other
live proposals are the forgone ones (`lost`). Vanilla's own war on a new order's peace target (`build_order_war`) is decided the same way. Every decision reads only public state and our own maps: another
faction's proposals, plans and wake records are never read (every map is `faction -> pair map`).

Stance (`aimod_pstance(fac, e)`, the one directed reading, shared with the peace gate in rules/peace.py): 0 none, 1
`e` is the leader our own victory response targets (level >= 1), 2 `e` is a coalition member (publicly at war with the
leader ours names; its own plan level is its private decision and is never read), and, as a side record `psh` (e -> structure), the siege we hold on `e` (one of our Military
orders on a structure of `e` in Engage / Action, not while one of our structures is besieged: peace may save it) and `pbs`
(e -> the structure of ours that is besieged now; the peace gate's defensive exception, which outranks its refusal of the leader).
Contradictions are removed here, not by ordering: a partner is never a war target, the leader never gets a truce or
a ForcePeace offer, a war is not declared within PD_HOLD s of our own offer to the pair. A coalition pact is not
offered while their equivalent offer waits in our requests (the peace gate answers it). A war on a faction other than the leader our response targets (intervene / disrupt / deny, `_bk_target`) waits, `pdec` act wait
why `plan` (dmz, pguard and the order war; the plan's own war does not ask). A kept peace keeps its purpose:
the force act records `pbk` (e -> the structure it saved) and a dmz / guard / order war on `e` waits (`pdec` act wait why
`bought`) while that structure is ours and we are at peace; the base-kill war on the leader does not wait. A guard / DMZ war waits (`pdec` act wait why `afford`) while the Annex of the village it is about (Liberate of E's) costs more Authority than we hold. The pact act
records `ppt` (e -> the leader our plan targeted); the stance stays 2 for `e` while our `vtgt` is still that leader, until
war or an unanswered offer older than PD_HOLD s.

Wake conditions instead of retries (`aimod_pwake`, per pair and action class WAR / TRUCE / FORCE, maps `pw<c>` wake
time and `pf<c>` Influence needed): a refusal is recorded with its EReason and the pair waits for what the reason
needs: PeaceGracePeriod / WarGracePeriod the remaining legal window (`HDiplomacy.getRemaining*GracePeriod`, days,
read rounded down: the wait is the read plus one day from 2 days up, plus a tenth below, so it never ends early),
MissingResources: for WAR, the pair's live `_war_quote` against current Influence (waking as soon as payable, even on
a truce-count price drop or < PD_FUNDS stock gain; unreadable quote or refusal despite apparent funds uses a bounded
`PD_WAR_RETRY` retry); for TRUCE / FORCE, Influence grown by PD_FUNDS (a fallback only: a pact / ForcePeace offer is
never sent below the engine's whole price, `_pact_quote`: treaty cost + the force cost, read afresh each pass, `pdec`
act wait why `quote`), UnitsInEnemyTerritory (war only) no time
but the engine's own test, read each pass (map `pa0`, `_armies_hold`: any army of ours in a zone the victim owns; `pdec`
act wait why `armies`, PD_LOG throttle), IsAlly / tribute PD_STATUS s, any other PD_OTHER s. A sent offer waits PD_HOLD s for its answer (a refusal or expiry both end by then). A success clears the
records. Rows: the executed action keeps its producer's old row (`dmz` / `pguard` / `bkill` act war, `bkill` act truce,
`fpeace`: r = the engine result), and `pdec` carries the pair decision itself, one per executed action or engine-predicate
refusal (act blocked, r = the reason) and `act` wait (throttled PD_LOG) when proposals were live and none could run:
why = the winning proposal, st the stance, live / lost the bit masks of the live and the forgone proposals (bit k-1 of
kind k), n / cap / oa the dmz observation and its age, s the proposal's village, hold the structure we hold a siege on
(the occupation a truce or war would have cost), M / E the army powers, inf our Influence, res the council reserve (rules/council.py `inf_reserve`: a war other than
the base-kill war waits, act wait why `reserve`, while inf - the engine's own quote (`_war_cost`) < res; vanilla's order war is refused the same way)."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.armyclaims import _bk_target, _bk_target2
from rules import bkstate as bks
from rules.bkstate import DAY, T_BUSY, V_TGT, heg_contender, plan_did
from rules.councilobj import inf_reserve, _pair_map  # noqa: F401  (_pair_map: defined there, re-exported to dmz / strat / peace)
from rules.commands import HOSTILE_ACTIONS, _move_to, _treason_target, _treason_log

PK_DMZ, PK_GUARD, PK_BKWAR, PK_TRUCE, PK_FORCE, PK_BREAK, PK_STAND, PK_PLEDGE = 1, 2, 3, 4, 5, 6, 7, 8
PK_NAME = {PK_DMZ: 'dmz', PK_GUARD: 'pguard', PK_BKWAR: 'bk', PK_TRUCE: 'coalition', PK_FORCE: 'force', PK_BREAK: 'break',
           PK_STAND: 'stand', PK_PLEDGE: 'pledge'}
SP_FLOOR = 'spfl'  # faction -> the Influence its Standing pact proposal keeps (rules/standpact.py writes it, the dispatcher reads it)
PD_EVICT_T = 20    # s: evict a blocking army from a peace partner's zone at most this often per army
PD_WAR_RETRY = PD_OTHER  # s: bounded retry for a WAR MissingResources refusal with an unreadable quote or apparent funds
PK_BK2_ETA = 45.0        # days: max finish ETA for a secondary target (`V_TGT2`) war during an all-in PLAN_LEVEL >= 2 campaign
PK_BK2_MIN_ARMIES = 10   # min living combat armies to open a secondary-target (`V_TGT2`) war during PLAN_LEVEL >= 2
PK_BK2_SPARE = 3         # min living combat armies with fresh SPARE_ARMY stamp to open a 2nd-front war during PLAN_LEVEL >= 2
WAR, TRUCE, FORCE = 0, 1, 2      # action classes: one wake record per pair and class
ST_NONE, ST_LEADER, ST_PARTNER = 0, 1, 2
ENGAGE = REGROUP + 1  # AIOrder.phase Engage; Action = ACTION


def _war_quote(fb, b, cx, fac, victim):
    """(cost: f64, valid: bool) registers for `HDiplomacy.getWarDeclaringCosts(fac, victim)` (base x (1 + attributes) x
    truces held; empty array = free declaration, e.g. tribute subject or attr 1176). Carries validity separately:
    `valid` is True with `cost >= 0` for a readable array (including empty -> 0.0), and False with `cost = -1.0` when
    the array is null, an entry is null or missing `qty`, or any `qty` is negative."""
    dst, q = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    valid = fb.reg(cx.t('bool'))
    bad, done, head = _uid('wcb'), _uid('wcd'), _uid('wcl')
    fb.op('Mov', dst=dst, src=b.const('f64', -1))
    fb.op('Bool', dst=valid, value=False)
    fb.op('JNull', reg=fac, offset=done)
    fb.op('JNull', reg=victim, offset=done)
    arr = b.call('$HDiplomacy.getWarDeclaringCosts', fac, victim)
    fb.op('JNull', reg=arr, offset=done)
    fb.op('Mov', dst=dst, src=b.const('f64', 0))
    fb.op('Bool', dst=valid, value=True)
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head(head)
    fb.op('JSGte', a=k, b=b.field(arr, 'length'), offset=done)
    el = b.call('hl.types.ArrayObj.getDyn', arr, k)
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=el, offset=bad)
    qd = fb.get(el, 'qty')
    fb.op('JNull', reg=qd, offset=bad)
    fb.op('SafeCast', dst=q, src=qd)
    fb.op('JSLt', a=q, b=b.const('f64', 0), offset=bad)
    fb.op('Add', dst=dst, a=dst, b=q)
    fb.op('JAlways', offset=head)
    fb.label(bad)
    fb.op('Mov', dst=dst, src=b.const('f64', -1))
    fb.op('Bool', dst=valid, value=False)
    fb.label(done)
    return dst, valid


def _war_cost(fb, b, cx, fac, victim, valid=None):
    """f64 register: the Influence `HDiplomacy.getWarDeclaringCosts(fac, victim)` quotes for a war declaration
    (0.0 for a valid empty/free quote, -1.0 when unreadable/null). Writes `valid` (bool register) when given."""
    cost, ok = _war_quote(fb, b, cx, fac, victim)
    if valid is not None:
        fb.op('Mov', dst=valid, src=ok)
    return cost


def _war_funds_payable(fb, b, cx, fac, victim, inf, unpayable, invalid, rsv=None):
    """Shared WAR-only funds predicate: evaluates live `_war_quote(fac, victim)` against Influence `inf` (plus positive
    `rsv` when given). Jumps to `invalid` on an unreadable quote, `unpayable` when `inf < required`, and falls through
    when payable (including a valid free quote). Returns the `cost` f64 register (valid on fallthrough / `unpayable`)."""
    cost, valid = _war_quote(fb, b, cx, fac, victim)
    fb.op('JFalse', cond=valid, offset=invalid)
    if rsv is None:
        fb.op('JSLt', a=inf, b=cost, offset=unpayable)
    else:
        req = fb.reg(cx.t('f64'))
        nr = _uid('wfn')
        fb.op('Mov', dst=req, src=cost)
        fb.op('JSLte', a=rsv, b=b.const('f64', 0), offset=nr)
        fb.op('Add', dst=req, a=req, b=rsv)
        fb.label(nr)
        fb.op('JSLt', a=inf, b=req, offset=unpayable)
    return cost


def _war_wake_ok(fb, b, cx, fac, victim, t, inf, pw0, pf0, skip, q=None):
    """Shared WAR wake check (used by `wake_ok` and `_war_ask`): honours `pw0` (grace / status / bounded retry), and on
    a known funds refusal (`pf0` present) requotes `_war_funds_payable` live so a price drop or < PD_FUNDS gain wakes
    immediately, with a bounded `PD_WAR_RETRY` retry if the live quote becomes unreadable."""
    if q is None:
        q = fb.reg(cx.t('f64'))
    wt = fb.reg(cx.t('f64'))
    no_wt, no_fn, bad_q = _uid('wwn'), _uid('wwf'), _uid('wwb')
    fb.op('Mov', dst=wt, src=b.const('f64', -1))
    _map_val(fb, b, cx, pw0, victim, no_wt, dst=wt)
    fb.op('JSLt', a=t, b=wt, offset=skip)
    fb.label(no_wt)
    _map_val(fb, b, cx, pf0, victim, no_fn, dst=q)
    _war_funds_payable(fb, b, cx, fac, victim, inf, unpayable=skip, invalid=bad_q)
    fb.op('JAlways', offset=no_fn)
    fb.label(bad_q)
    fb.op('JSLt', a=wt, b=b.const('f64', 0), offset=no_fn)
    fb.op('Add', dst=q, a=wt, b=b.const('f64', PD_WAR_RETRY))
    fb.op('JSLt', a=t, b=q, offset=skip)
    fb.label(no_fn)


def _add_qty(fb, b, cx, dst, arr):
    """dst (f64 register) += the sum of the `qty` entries of arr (an Array<{res, qty}>, null = none)."""
    done, head = _uid('aqd'), _uid('aql')
    fb.op('JNull', reg=arr, offset=done)
    k, q = fb.reg(cx.t('i32')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head(head)
    fb.op('JSGte', a=k, b=b.field(arr, 'length'), offset=done)
    qd = fb.get(b.call('hl.types.ArrayObj.getDyn', arr, k), 'qty')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=qd, offset=head)
    fb.op('SafeCast', dst=q, src=qd)
    fb.op('Add', dst=dst, a=dst, b=q)
    fb.op('JAlways', offset=head)
    fb.label(done)


def _pact_quote(fb, b, cx, tm, fac, x, forced):
    """f64 register: the Influence the engine will take for a Non-aggression Pact offer of fac to x, as
    `implInlineSendTrade` totals it (docs/REVERSING.md "Send refusals"): `HDiplomacy.getTreatyCosts("ImproveRelations",
    fac, x)` (the data cost 150 decayed by the war's age to a floor, times the attribute factors) plus, for a ForcePeace,
    `getProposeCost` = `TradeManager.getForceTreatyRes(_, "ImproveRelations")` (the data `forceCost`, 100; the player
    argument is never read). The offer's own resource list is empty. `dsend` `cost` shows only the force part."""
    dst = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=dst, src=b.const('f64', 0))
    _add_qty(fb, b, cx, dst, b.call('$HDiplomacy.getTreatyCosts', fb.string('ImproveRelations'), fac, x))
    if forced:
        pn = fb.reg(cx.t('ent.Player'))
        fb.op('Null', dst=pn)
        _add_qty(fb, b, cx, dst, b.call('logic.TradeManager.getForceTreatyRes', tm, pn, fb.string('ImproveRelations')))
    return dst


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


def _plan_hold(fb, b, cx, fac, e, hold):
    """Jump to `hold` when our victory response targets a real threat leader (`_bk_target`: level >= 1, not voluntary)
    and `e` is not that leader: a war on another faction splits the strength the plan needs (the one reading for dmz,
    pguard and the order war; the base-kill war on the leader is the plan itself and never asks)."""
    free, real = _uid('phf'), _uid('phr')
    ld = _bk_target(fb, b, cx, fac, free)
    bks.plan_voluntary(fb, b, cx, fac, real)
    fb.op('JAlways', offset=free)
    fb.label(real)
    fb.op('JNotEq', a=ld, b=e, offset=hold)
    fb.label(free)


def propose(fb, b, cx, fac, e, kind, t, village=None):
    """The producers' one write: faction `fac` proposes action `kind` against / to faction `e` at game time `t`
    (`village`: the structure the proposal is about, read back by the dispatcher's row)."""
    b.call('haxe.ds.ObjectMap.set', _pair_map(fb, b, cx, f'pp{kind}', fac), fb.dyn(e), fb.dyn(t))
    if village is not None:
        b.call('haxe.ds.ObjectMap.set', _pair_map(fb, b, cx, 'pps', fac), fb.dyn(e), fb.dyn(village))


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


def build_pair_stance(cx, defend):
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
    # a pact we offered keeps its partner while the plan it was against still names that leader: record `ppt` (e -> the
    # leader at the offer, written by aimod_pdec); the war, the plan's leader moving on, or an unanswered offer older than
    # PD_HOLD s ends it
    pdone, pdrop = _uid('ptd'), _uid('ptx')
    fb.op('JNotEq', a=res, b=b.const('i32', ST_NONE), offset=pdone)
    pact = _pair_map(fb, b, cx, 'ppt', 0)
    pl = b.cast(b.call('haxe.ds.ObjectMap.get', pact, fb.dyn(1)), 'ent.Faction')
    fb.op('JNull', reg=pl, offset=pdone)
    tg = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, V_TGT), fb.dyn(0))
    fb.op('JNull', reg=tg, offset=pdrop)
    fb.op('JNotEq', a=b.cast(tg, 'ent.Faction'), b=pl, offset=pdrop)
    sst = _state(fb, b, cx)
    # the alignment may be stale: the partner must still be publicly at war with the leader the pact was against (it may
    # have made peace with it since), else the record ends and the stance is read afresh (war target again)
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', sst, 1, pl), offset=pdrop)
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', sst, 0, 1), offset=pdone + 'p')
    pq = fb.reg(cx.t('f64'))
    _age(fb, b, cx, _pair_map(fb, b, cx, 'pto', 0), 1, b.field(sst, 'time'), pdrop, dst=pq)
    fb.op('JSGt', a=pq, b=b.const('f64', PD_HOLD), offset=pdrop)
    fb.label(pdone + 'p')
    fb.op('Mov', dst=res, src=b.const('i32', ST_PARTNER))
    fb.op('JAlways', offset=pdone)
    fb.label(pdrop)
    b.call('haxe.ds.ObjectMap.remove', pact, fb.dyn(1))
    fb.label(pdone)
    # siege protection (policy §3b): not while one of our structures is besieged (peace may save it); else one of our
    # Military orders on a structure of e in Engage or Action (a losing siege retreats by itself, so one still there
    # is one we hold)
    dfs = fb.reg(cx.t('ent.Structure'))
    fb.op('Call1', dst=dfs, fun=defend, arg0=0)
    fb.op('JNull', reg=dfs, offset='nbsg')
    b.call('haxe.ds.ObjectMap.set', bsg, fb.dyn(1), fb.dyn(dfs))  # the peace gate's defensive exception reads it (rules/peace.py)
    fb.op('JAlways', offset='end')
    fb.label('nbsg')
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
    fb.op('Mov', dst=t, src=b.field(_state(fb, b, cx), 'time'))
    wt, need, gq = (fb.reg(cx.t('f64')) for _ in range(3))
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
    fb.label('pg')
    fb.op('Mov', dst=gq, src=b.call('$HDiplomacy.getRemainingPeaceOfferingGracePeriod', 0, 1))
    fb.op('JAlways', offset='window')
    fb.label('wg')
    fb.op('Mov', dst=gq, src=b.call('$HDiplomacy.getRemainingWarGracePeriod', 0, 1))
    fb.label('window')  # the legal window in game days; a window already over leaves the delay of an unread reason
    # the engine reads the window ROUNDED DOWN (HTools.convertToDays: whole days from 2 days up, tenths of a day below):
    # the true remainder is in [gq, gq + step), so wait the upper bound and the retry never lands inside the window
    # (waiting gq itself cost 2-3 refusals per window: 9.7 days -> 9, then 0.4 -> 0.3, then 0.0 -> the unread delay)
    fb.op('JSLt', a=gq, b=b.const('f64', 0), offset='save')
    step = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=step, src=b.const('f64', 1))
    fb.op('JSGte', a=gq, b=b.const('f64', 2), offset='whole')
    fb.op('SDiv', dst=step, a=step, b=b.const('f64', 10))
    fb.label('whole')
    fb.op('Add', dst=gq, a=gq, b=step)
    fb.op('Mul', dst=gq, a=gq, b=b.const('f64', DAY))
    fb.op('Add', dst=wt, a=t, b=gq)
    fb.op('Add', dst=wt, a=wt, b=b.const('f64', PD_SLACK))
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
    """aimod_pdec(mil, dt) (see the module doc)."""
    names = _reasons(cx)
    succ = names.index('Success')
    sendt = cx.fn('logic.TradeManager.sendTrade')
    style_t = cx.code.types[sendt.type.value].definition.args[2].value
    snames = [c_.name.resolve(cx.code) for c_ in cx.code.types[style_t].definition.constructs]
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
    tm = b.field(fac, 'tradeManager')  # null: no offer can be made, wars can
    inf = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=inf, src=b.call('ent.Faction.getResource', fac, b.const('i32', RES_INFLUENCE)))
    mp = fb.reg(cx.t('f64'))
    fb.op('Call2', dst=mp, fun=fpow, arg0=fac, arg1=fac)
    rsv = inf_reserve(fb, b, cx, fac, fb.reg(cx.t('f64')))  # the council reserve (0: none), read once per pass
    kinds = (PK_DMZ, PK_GUARD, PK_BKWAR, PK_TRUCE, PK_FORCE, PK_BREAK, PK_STAND)
    pp = {k: _pair_map(fb, b, cx, f'pp{k}', fac) for k in kinds}
    pwk = {c: _pair_map(fb, b, cx, f'pw{c}', fac) for c in (WAR, TRUCE, FORCE)}
    pfn = {c: _pair_map(fb, b, cx, f'pf{c}', fac) for c in (WAR, TRUCE, FORCE)}
    pa0 = _pair_map(fb, b, cx, 'pa0', fac)  # the war wait on our armies in the victim's land (_armies_hold)
    pto, pps, psh, lgm, pbk, ppt = (_pair_map(fb, b, cx, n, fac) for n in ('pto', 'pps', 'psh', 'pdl', 'pbk', 'ppt'))
    dmn, dmc, dmo = (_pair_map(fb, b, cx, n, fac) for n in ('dmzn', 'dmzc', 'dmzo'))
    rpl = {k: _pair_map(fb, b, cx, f'rpl{k}', fac) for k in (PK_DMZ, PK_GUARD, PK_BKWAR)}  # the `rpblk` throttle per pair and src
    ban = fb.reg(cx.t('bool'))
    vd = plan_did(fb, b, cx, fac)  # the standing victory decision (`vdec` did): the plan these pair decisions serve
    fpb = _global_map(fb, b, cx, 'fpeace')  # the force-peace budget: Influence, one send per FP_RETRY s per faction
    normal, force = fb.reg(style_t), fb.reg(style_t)
    fb.op('MakeEnum', dst=normal, construct=snames.index('Normal'), args=[])
    fb.op('MakeEnum', dst=force, construct=snames.index('ForcePeace'), args=[])
    x = fb.reg(cx.t('ent.Faction'))
    xo = fb.reg(cx.t('ent.Object'))
    i, live, lost, stc, ri, tri, n, cap, acted, zero = (fb.reg(cx.t('i32')) for _ in range(10))
    q, oa, ep = (fb.reg(cx.t('f64')) for _ in range(3))
    from rules.peacepledge import emit_peace_find_waiting, emit_peace_mark_offered
    has = {k: fb.reg(cx.t('bool')) for k in (*kinds, PK_PLEDGE)}
    pcmd_c = fb.reg(cx.t('dyn'))
    aw, offer, rowed = (fb.reg(cx.t('bool')) for _ in range(3))
    fb.op('Mov', dst=zero, src=b.const('i32', 0))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head('pf')
    fb.op('JSGte', a=i, b=b.field(facs, 'length'), offset='end')
    fb.op('Mov', dst=x, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, i), 'ent.Faction'))
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=x, offset='pf')
    fb.op('JEq', a=x, b=fac, offset='pf')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', x), offset='pf')  # eliminated
    # the live proposals (a proposal is consumed whatever happens; its producer writes it again while it holds)
    fb.op('Mov', dst=live, src=zero)
    for k in kinds:
        miss = _uid('pk')
        fb.op('Bool', dst=has[k], value=False)
        _age(fb, b, cx, pp[k], x, t, miss, dst=q)
        fb.op('JSGt', a=q, b=b.const('f64', PD_TTL), offset=miss)
        fb.op('Bool', dst=has[k], value=True)
        fb.op('Add', dst=live, a=live, b=b.const('i32', 1 << (k - 1)))
        fb.label(miss)
        b.call('haxe.ds.ObjectMap.remove', pp[k], fb.dyn(x))
    fb.op('Bool', dst=has[PK_PLEDGE], value=False)
    fb.op('Null', dst=pcmd_c)
    no_pcmd = _uid('npc')
    emit_peace_find_waiting(fb, b, cx, fac, x, t, pcmd_c, no_pcmd)
    fb.op('Bool', dst=has[PK_PLEDGE], value=True)
    fb.op('Add', dst=live, a=live, b=b.const('i32', 1 << (PK_PLEDGE - 1)))
    fb.label(no_pcmd)
    fb.op('JEq', a=live, b=zero, offset='pf')
    # the pair assessment: engine facts, our evidence (provenance: the dmz observation, its age), our stance
    fb.op('Mov', dst=aw, src=b.call('logic.state.State.areAtWar', st, fac, x))
    skip_b = _uid('nbk')
    fb.op('JFalse', cond=aw, offset=skip_b)  # war ended both records: the bought peace and the pact (rules/pairs.py doc)
    b.call('haxe.ds.ObjectMap.remove', pbk, fb.dyn(x))
    fb.label(skip_b)
    fb.op('Call2', dst=stc, fun=stance, arg0=fac, arg1=x)
    fb.op('Bool', dst=offer, value=False)
    nof = _uid('nof')
    _age(fb, b, cx, pto, x, t, nof, dst=q)
    fb.op('JSGt', a=q, b=b.const('f64', PD_HOLD), offset=nof)
    fb.op('Bool', dst=offer, value=True)
    fb.label(nof)
    fb.op('Int', dst=n, ptr=cx.code.add_i32(-1).value)
    fb.op('Int', dst=cap, ptr=cx.code.add_i32(-1).value)
    fb.op('Mov', dst=oa, src=b.const('f64', -1))
    for m, dst, tp in ((dmn, n, 'i32'), (dmc, cap, 'i32')):
        no = _uid('ob')
        _map_val(fb, b, cx, m, x, no, dst=dst, typ=tp)
        fb.label(no)
    no = _uid('ob')
    _age(fb, b, cx, dmo, x, t, no, dst=oa)
    fb.label(no)
    fb.op('Call2', dst=ep, fun=fpow, arg0=x, arg1=fac)
    sv = b.cast(b.call('haxe.ds.ObjectMap.get', pps, fb.dyn(x)), 'ent.Structure')
    hv = b.cast(b.call('haxe.ds.ObjectMap.get', psh, fb.dyn(x)), 'ent.Structure')
    fb.op('Int', dst=ri, ptr=cx.code.add_i32(-1).value)
    fb.op('Bool', dst=rowed, value=False)

    def row(act, why, k=None):
        """One `pdec` row; lost = the live proposals but the executed one (all of them for a wait)."""
        fb.op('Bool', dst=rowed, value=True)
        fb.op('Mov', dst=lost, src=live)
        if k is not None:
            fb.op('Sub', dst=lost, a=live, b=b.const('i32', 1 << (k - 1)))
        _log_ev(fb, b, cx, helpers, 'pdec', [('f', fb.get(fac, 'kind')), ('to', fb.get(x, 'kind')), ('act', act),
                                             ('why', why), ('r', ri), ('st', stc), ('live', live), ('lost', lost),
                                             ('n', n), ('cap', cap), ('oa', oa), ('s', sv), ('hold', hv),
                                             ('M', mp), ('E', ep), ('inf', inf), ('res', rsv), ('vd', vd)])

    def action_row(k):
        """The action attempt in the producer's original format. ri is the engine result, dstat the actual change."""
        f_, to_ = fb.get(fac, 'kind'), fb.get(x, 'kind')
        if k == PK_DMZ:
            _log_ev(fb, b, cx, helpers, 'dmz', [('f', f_), ('act', 'war'), ('vs', to_), ('n', n), ('cap', cap), ('r', ri),
                                                ('M', mp), ('E', ep)])
        elif k == PK_GUARD:
            _log_ev(fb, b, cx, helpers, 'pguard', [('f', f_), ('act', 'war'), ('vs', to_), ('s', sv), ('r', ri),
                                                   ('M', mp), ('E', ep)])
        elif k == PK_BKWAR:
            _log_ev(fb, b, cx, helpers, 'bkill', [('f', f_), ('act', 'war'), ('tgt', to_), ('r', fb.dyn(ri))])
        elif k == PK_TRUCE:
            _log_ev(fb, b, cx, helpers, 'bkill', [('f', f_), ('act', 'truce'), ('to', to_), ('r', fb.dyn(ri))])
        elif k in (PK_BREAK, PK_STAND, PK_PLEDGE):
            pass  # the `pdec` row (act truce, why break / stand / pledge) is the record
        else:
            _log_ev(fb, b, cx, helpers, 'fpeace', [('f', f_), ('to', to_), ('s', sv), ('r', ri)])

    def wake_ok(cls, skip):
        """Fall through when the pair's wake record of class cls says the action may be tried again."""
        if cls == WAR:
            _war_wake_ok(fb, b, cx, fac, x, t, inf, pwk[WAR], pfn[WAR], skip, q=q)
            return
        a, c_ = _uid('wa'), _uid('wf')
        _map_val(fb, b, cx, pwk[cls], x, a, dst=q)
        fb.op('JSLt', a=t, b=q, offset=skip)
        fb.label(a)
        _map_val(fb, b, cx, pfn[cls], x, c_, dst=q)
        fb.op('JSLt', a=inf, b=q, offset=skip)
        fb.label(c_)

    def wake_set(cls):
        v = fb.reg(cx.t('void'))
        fb.op('Call4', dst=v, fun=wake, arg0=fac, arg1=x, arg2=b.const('i32', cls), arg3=ri)

    def wake_clear(cls):
        b.call('haxe.ds.ObjectMap.remove', pwk[cls], fb.dyn(x))
        b.call('haxe.ds.ObjectMap.remove', pfn[cls], fb.dyn(x))
        if cls == WAR:
            b.call('haxe.ds.ObjectMap.remove', pa0, fb.dyn(x))

    def armies_wait(nxt):
        """The last refusal was UnitsInEnemyTerritory and an army of ours still stands in a zone `x` owns: the war waits
        (`pdec` act wait why `armies`, throttled PD_LOG s per pair) and asks the engine again only when no army does.
        Defense-in-depth eviction: walk any living non-militia non-harvester army of ours still in `x`'s territory back
        toward our main base (throttled `PD_EVICT_T` s per army) so a stranded stack cannot deadlock declareWar."""
        free, go, ev_done, ev_l = _uid('awf'), _uid('awg'), _uid('awe'), _uid('awl')
        _armies_hold(fb, b, cx, pa0, fac, x, go)
        fb.op('JAlways', offset=free)
        fb.label(go)
        mb = b.call('ent.Faction.get_mainBase', fac)
        fb.op('JNull', reg=mb, offset=ev_done)
        mbz = b.call('ent.Entity.get_zone', mb)
        fb.op('JNull', reg=mbz, offset=ev_done)
        fb.op('JEq', a=b.field(mbz, 'owner'), b=x, offset=ev_done)
        arr, alen = _my_armies(fb, b, fac, ev_done)
        ek = fb.reg(cx.t('i32'))
        ea = _army_loop(fb, b, arr, alen, ek, ev_l, ev_done)
        fb.op('JNotNull', reg=b.field(ea, 'harvestComponent'), offset=ev_l)
        ez = b.call('ent.Entity.get_zone', ea)
        fb.op('JNull', reg=ez, offset=ev_l)
        fb.op('JNotEq', a=b.field(ez, 'owner'), b=x, offset=ev_l)
        _throttle(fb, b, cx, 'pwev', ea, PD_EVICT_T, ev_l)
        _move_to(fb, b, cx, ea, b.field(mb, 'posx'), b.field(mb, 'posy'), fac)
        fb.op('JAlways', offset=ev_l)
        fb.label(ev_done)
        _age(fb, b, cx, lgm, x, t, go + 'l', dst=q)
        fb.op('JSLt', a=q, b=b.const('f64', PD_LOG), offset=nxt)
        fb.label(go + 'l')
        b.call('haxe.ds.ObjectMap.set', lgm, fb.dyn(x), fb.dyn(t))
        row('wait', 'armies')
        fb.op('JAlways', offset=nxt)
        fb.label(free)

    def reserve_wait(nxt):
        """The council reserve (rules/council.py `inf_reserve`, read once per pass) is Influence a war must not spend
        (docs/AI-POLICY.md council): below reserve + the engine's quote for this war the war waits. The wake condition is the owner's live
        reserve, re-read every pass (a stale record would outlive the reserve): no engine call, one `pdec` act wait why
        `reserve` per PD_LOG s and pair. Not for the base-kill war: that war is the objective itself."""
        ok, wait_r, go = _uid('wrk'), _uid('wrw'), _uid('wrg')
        fb.op('JSLte', a=rsv, b=b.const('f64', 0), offset=ok)
        _war_funds_payable(fb, b, cx, fac, x, inf, unpayable=wait_r, invalid=wait_r, rsv=rsv)
        fb.op('JAlways', offset=ok)
        fb.label(wait_r)
        _age(fb, b, cx, lgm, x, t, go, dst=q)
        fb.op('JSLt', a=q, b=b.const('f64', PD_LOG), offset=nxt)
        fb.label(go)
        b.call('haxe.ds.ObjectMap.set', lgm, fb.dyn(x), fb.dyn(t))
        row('wait', 'reserve')
        fb.op('JAlways', offset=nxt)
        fb.label(ok)

    def plan_wait(nxt):
        """Our response is intervene / disrupt / deny on a leader: a war on any other faction waits (`pdec` act wait why
        `plan`, throttled PD_LOG s per pair); the proposal is written again while its producer holds."""
        free, go = _uid('pwf'), _uid('pwg')
        _plan_hold(fb, b, cx, fac, x, go)
        fb.op('JAlways', offset=free)
        fb.label(go)
        _age(fb, b, cx, lgm, x, t, go + 'l', dst=q)
        fb.op('JSLt', a=q, b=b.const('f64', PD_LOG), offset=nxt)
        fb.label(go + 'l')
        b.call('haxe.ds.ObjectMap.set', lgm, fb.dyn(x), fb.dyn(t))
        row('wait', 'plan')
        fb.op('JAlways', offset=nxt)
        fb.label(free)

    def bought_wait(nxt):
        """A peace we bought (ForcePeace over a structure we gave up) keeps its purpose while that structure is ours:
        the war waits, `pdec` act wait why `bought` (throttled PD_LOG s per pair). The base-kill war on the leader does
        not come here."""
        free, go = _uid('bwf'), _uid('bwg')
        _bought_hold(fb, b, cx, pbk, fac, x, go)
        fb.op('JAlways', offset=free)
        fb.label(go)
        _age(fb, b, cx, lgm, x, t, go + 'l', dst=q)
        fb.op('JSLt', a=q, b=b.const('f64', PD_LOG), offset=nxt)
        fb.label(go + 'l')
        b.call('haxe.ds.ObjectMap.set', lgm, fb.dyn(x), fb.dyn(t))
        row('wait', 'bought')
        fb.op('JAlways', offset=nxt)
        fb.label(free)

    def afford_wait(nxt):
        """A guard / DMZ war is funded only for the action it serves, one we can start now (`sv`, the village the proposal is about:
        the Annex of a neutral one, the Liberate of E's): below its cost in Authority the war waits, `pdec` act wait why `afford`
        (throttled PD_LOG s per pair; the proposal is written again while its producer holds). Atreides' g3405 pguard on Lardah
        broke a pact with 20-36 Authority, bought nothing in 600 s and Harkonnen took the village. No village: no gate."""
        ok, go = _uid('afk'), _uid('afg')
        need = fb.reg(cx.t('f64'))
        fb.op('JNull', reg=sv, offset=ok)
        act_l, act_d = _uid('afl'), _uid('afd')
        fb.op('JNull', reg=b.call('ent.Entity.get_owner', sv), offset=act_l)
        fb.op('Mov', dst=need, src=_annex_cost(fb, b, cx, sv, fac, 'Liberate'))
        fb.op('JAlways', offset=act_d)
        fb.label(act_l)
        fb.op('Mov', dst=need, src=_annex_cost(fb, b, cx, sv, fac, 'Annex'))
        fb.label(act_d)
        fb.op('JSLte', a=need, b=b.call('ent.Faction.getResource', fac, b.const('i32', RES_AUTHORITY)), offset=ok)
        _age(fb, b, cx, lgm, x, t, go, dst=q)
        fb.op('JSLt', a=q, b=b.const('f64', PD_LOG), offset=nxt)
        fb.label(go)
        b.call('haxe.ds.ObjectMap.set', lgm, fb.dyn(x), fb.dyn(t))
        row('wait', 'afford')
        fb.op('JAlways', offset=nxt)
        fb.label(ok)

    def war(k, nxt):
        fb.op('JFalse', cond=has[k], offset=nxt)
        fb.op('JTrue', cond=aw, offset=nxt)  # already at war: the proposal is obsolete
        fb.op('JTrue', cond=offer, offset=nxt)  # our own offer to the pair is waiting for its answer
        fb.op('JEq', a=stc, b=b.const('i32', ST_PARTNER), offset=nxt)  # a partner is never a war target
        # roleplay ban (rules/roleplay.py): ahead of the plan / bought / reserve / wake checks and the engine call, for every
        # kind; no wake record (the policy is re-read every pass, so its expiry needs none); `rpblk` replaces the pdec row
        free, go = _uid('rpf'), _uid('rpg')
        fb.op('Call2', dst=ban, fun=helpers['rpban'], arg0=fac, arg1=x)
        fb.op('JFalse', cond=ban, offset=free)
        fb.op('Bool', dst=rowed, value=True)
        _age(fb, b, cx, rpl[k], x, t, go, dst=q)
        fb.op('JSLt', a=q, b=b.const('f64', PD_LOG), offset=nxt)
        fb.label(go)
        b.call('haxe.ds.ObjectMap.set', rpl[k], fb.dyn(x), fb.dyn(t))
        _rpblk_row(fb, b, cx, helpers, fac, x, PK_NAME[k], sv, mp, ep, stc, live, inf)
        fb.op('JAlways', offset=nxt)
        fb.label(free)
        if k == PK_BKWAR:
            fb.op('JNotEq', a=stc, b=b.const('i32', ST_LEADER), offset=nxt)  # only the leader the plan names
            # Secondary target (`V_TGT2`, x != primary `V_TGT`) during an all-in `PLAN_LEVEL >= 2` campaign: keep the
            # rear peaceful unless x has an urgent finish ETA (<= PK_BK2_ETA) AND fac has genuine spare army capacity.
            b2ok, b2wt, b2lg, b2lp, b2dn = (_uid(p_) for p_ in ('b2k', 'b2w', 'b2l', 'b2s', 'b2d'))
            b2t1 = _bk_target(fb, b, cx, fac, b2ok)
            fb.op('JEq', a=x, b=b2t1, offset=b2ok)
            bks.plan_level_below(fb, b, cx, fac, 2, b2ok)
            fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rly'), fb.dyn(fac)), offset=b2wt)
            b2dv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bkd'), fb.dyn(x))
            fb.op('JNull', reg=b2dv, offset=b2wt)
            fb.op('SafeCast', dst=q, src=b2dv)
            fb.op('JSGt', a=q, b=b.const('f64', PK_BK2_ETA), offset=b2wt)
            b2arr, b2len = _my_armies(fb, b, fac, b2wt)
            b2i, b2tot, b2sp = (fb.reg(cx.t('i32')) for _ in range(3))
            fb.op('Mov', dst=b2tot, src=zero)
            fb.op('Mov', dst=b2sp, src=zero)
            b2spm = _global_map(fb, b, cx, bks.SPARE_ARMY)
            b2a = _army_loop(fb, b, b2arr, b2len, b2i, b2lp, b2dn, transported=True)
            fb.op('JNotNull', reg=b.field(b2a, 'harvestComponent'), offset=b2lp)
            fb.op('Incr', dst=b2tot)
            _age(fb, b, cx, b2spm, b2a, t, b2lp, dst=q)
            fb.op('JSGt', a=q, b=b.const('f64', SPARE_FRESH), offset=b2lp)
            fb.op('Incr', dst=b2sp)
            fb.op('JAlways', offset=b2lp)
            fb.label(b2dn)
            fb.op('JSLt', a=b2tot, b=b.const('i32', PK_BK2_MIN_ARMIES), offset=b2wt)
            fb.op('JSGte', a=b2sp, b=b.const('i32', PK_BK2_SPARE), offset=b2ok)
            fb.label(b2wt)
            _age(fb, b, cx, lgm, x, t, b2lg, dst=q)
            fb.op('JSLt', a=q, b=b.const('f64', PD_LOG), offset=nxt)
            fb.label(b2lg)
            b.call('haxe.ds.ObjectMap.set', lgm, fb.dyn(x), fb.dyn(t))
            row('wait', 'plan')
            fb.op('JAlways', offset=nxt)
            fb.label(b2ok)
        else:
            plan_wait(nxt)
            bought_wait(nxt)
            reserve_wait(nxt)
            afford_wait(nxt)
        wake_ok(WAR, nxt)
        armies_wait(nxt)
        ck =b.call('logic.state.DiplomacyManager.checkDeclareWar', dm, fac, x)
        fb.op('JNull', reg=ck, offset=nxt)
        fb.op('EnumIndex', dst=ri, value=ck)
        ok, failed, logged = _uid('wok'), _uid('wfl'), _uid('wlg')
        fb.op('JEq', a=ri, b=b.const('i32', succ), offset=ok)
        wake_set(WAR)  # refused by the engine's own predicate: no mutation, wait for what the reason needs
        row('blocked', PK_NAME[k])
        fb.op('JAlways', offset=nxt)
        fb.label(ok)
        rr = b.call('logic.state.DiplomacyManager.declareWar', dm, fac, x)
        fb.op('Int', dst=ri, ptr=cx.code.add_i32(-1).value)
        nr = _uid('wnr')
        fb.op('JNull', reg=rr, offset=nr)
        fb.op('EnumIndex', dst=ri, value=rr)
        fb.label(nr)
        fb.op('JNotEq', a=ri, b=b.const('i32', succ), offset=failed)
        wake_clear(WAR)
        fb.op('JAlways', offset=logged)
        fb.label(failed)
        wake_set(WAR)
        fb.label(logged)
        fb.op('Mov', dst=acted, src=b.const('i32', k))
        action_row(k)
        row('war', PK_NAME[k], k)
        fb.op('JAlways', offset='pdone')

    def offer_pact(k, cls, style, nxt):
        fb.op('JFalse', cond=has[k], offset=nxt)
        fb.op('JFalse', cond=aw, offset=nxt)  # at peace already: nothing to offer
        fb.op('JNull', reg=tm, offset=nxt)
        if k == PK_TRUCE:
            # Coalition members (`ST_PARTNER`) at any plan level, or any non-leader side-war enemy during an active
            # base-kill campaign (`PLAN_LEVEL >= 2`; `bkill.py` already filtered threats and active sieges).
            tr_ok = _uid('tro')
            fb.op('JEq', a=stc, b=b.const('i32', ST_PARTNER), offset=tr_ok)
            fb.op('JEq', a=stc, b=b.const('i32', ST_LEADER), offset=nxt)
            bks.plan_level_below(fb, b, cx, fac, 2, nxt)
            fb.label(tr_ok)
        elif k == PK_STAND:
            fb.op('JNotEq', a=stc, b=b.const('i32', ST_NONE), offset=nxt)  # neither the leader we target nor a coalition member (their own pacts)
        elif k == PK_PLEDGE:
            pass  # delegated seekTruce overrides leader/stance heuristics
        else:
            fb.op('JEq', a=stc, b=b.const('i32', ST_LEADER), offset=nxt)  # never peace with the plan's target (force, break)
        wake_ok(cls, nxt)
        if k in (PK_TRUCE, PK_BREAK, PK_STAND, PK_PLEDGE):
            # an equivalent offer of theirs is already waiting in our requests (sendRes.object = them): the peace gate
            # answers it (accepts a member's / preapproved exact pact), so a second offer of ours would be a double response
            il, idn = _uid('inl'), _uid('ind')
            reqs = b.cast(fb.get(tm, 'tradeRequests', 'array'), 'hl.types.ArrayObj')
            fb.op('JNull', reg=reqs, offset=idn)
            ik = fb.reg(cx.t('i32'))
            fb.op('Mov', dst=ik, src=zero)
            fb.label(il)
            fb.op('JSGte', a=ik, b=b.field(reqs, 'length'), offset=idn)
            rq = b.call('hl.types.ArrayObj.getDyn', reqs, ik)
            fb.op('Incr', dst=ik)
            fb.op('JNull', reg=rq, offset=il)
            fb.op('JNotEq', a=b.cast(fb.get(rq, 'sendRes', 'object'), 'ent.Object'), b=x, offset=il)
            if k == PK_PLEDGE:
                for pside in ('sendRes', 'receiveRes'):
                    ptx = b.call('$Std.string', fb.get(rq, pside, 'treaties'))
                    fb.op('JNull', reg=ptx, offset=il)
                    fb.op('JNotEq', a=b.call('String.__compare', ptx, fb.dyn(fb.string('[ImproveRelations]'))),
                          b=zero, offset=il)
            fb.op('JAlways', offset=nxt)
            fb.label(idn)
        if k == PK_FORCE:  # Influence is one budget: one forced send per FP_RETRY s, whichever pair it is for
            fa = _uid('fpa')
            _age(fb, b, cx, fpb, fac, t, fa, dst=q)
            fb.op('JSLt', a=q, b=b.const('f64', FP_RETRY), offset=nxt)
            fb.label(fa)
        # the engine's whole price (a pact: the treaty cost; a ForcePeace: that plus the force cost) against our Influence,
        # read afresh every pass (the treaty cost falls with the war's age): below it the engine would refuse
        # (MissingResources), so nothing is sent; one `pdec` act wait why `quote` per PD_LOG s and pair
        pq, pgo = _uid('pqo'), _uid('pqg')
        pquote = _pact_quote(fb, b, cx, tm, fac, x, k == PK_FORCE)
        if k == PK_PLEDGE:  # delegated seekTruce: enforce maxInfluence cap on actual Normal treaty cost
            pc_ok, pc_go = _uid('pco'), _uid('pcg')
            pc_ci, pc_cf = fb.reg(cx.t('i32')), fb.reg(cx.t('f64'))
            fb.op('DynGet', dst=pc_ci, obj=pcmd_c, field=cx.s('maxInf'))
            fb.op('ToSFloat', dst=pc_cf, src=pc_ci)
            fb.op('JSLte', a=pquote, b=pc_cf, offset=pc_ok)
            _age(fb, b, cx, lgm, x, t, pc_go, dst=q)
            fb.op('JSLt', a=q, b=b.const('f64', PD_LOG), offset=nxt)
            fb.label(pc_go)
            b.call('haxe.ds.ObjectMap.set', lgm, fb.dyn(x), fb.dyn(t))
            row('wait', 'cap')
            fb.op('JAlways', offset=nxt)
            fb.label(pc_ok)
        if k == PK_STAND:  # only the Influence above the floor its producer kept (the surplus path's: reserves, Annex price, keep share of the cap)
            sfl = fb.reg(cx.t('f64'))
            _map_val(fb, b, cx, _global_map(fb, b, cx, SP_FLOOR), fac, nxt, dst=sfl)
            fb.op('Add', dst=pquote, a=pquote, b=sfl)
        fb.op('JSGte', a=inf, b=pquote, offset=pq)
        _age(fb, b, cx, lgm, x, t, pgo, dst=q)
        fb.op('JSLt', a=q, b=b.const('f64', PD_LOG), offset=nxt)
        fb.label(pgo)
        b.call('haxe.ds.ObjectMap.set', lgm, fb.dyn(x), fb.dyn(t))
        row('wait', 'quote')
        fb.op('JAlways', offset=nxt)
        fb.label(pq)
        tbf = _uid('tbf')  # the trade executor (rules/trade.py aimod_texec) marks its attempt before its engine call: its draft is in use
        tb_ = _age(fb, b, cx, _global_map(fb, b, cx, T_BUSY), fac, t, tbf)
        fb.op('JSLt', a=tb_, b=b.const('f64', TR_BUSY), offset=nxt)
        fb.label(tbf)
        fb.op('Mov', dst=xo, src=x)
        fb.op('EnumIndex', dst=tri, value=b.call('logic.TradeManager.checkStartTrade', tm, xo))
        okc, sent, done = _uid('pck'), _uid('psn'), _uid('pdn')
        fb.op('JEq', a=tri, b=b.const('i32', succ), offset=okc)
        fb.op('Mov', dst=ri, src=tri)
        wake_set(cls)
        row('blocked', PK_NAME[k])
        fb.op('JAlways', offset=nxt)
        fb.label(okc)
        b.call('logic.TradeManager.startTrade', tm, xo)
        trade = b.field(tm, 'activeTrade')
        fb.op('JNull', reg=trade, offset=nxt)
        b.call('logic.TradeManager.addTreaty', tm, fb.string('ImproveRelations'), fac)
        fb.op('EnumIndex', dst=ri, value=b.call('logic.TradeManager.sendTrade', tm, trade, style))
        fb.op('JEq', a=ri, b=b.const('i32', succ), offset=sent)
        b.call('logic.TradeManager.resetTrade', tm, trade)
        wake_set(cls)
        fb.op('JAlways', offset=done)
        fb.label(sent)  # on its way: the answer (accept, refuse, expiry) comes within PD_HOLD s
        b.call('haxe.ds.ObjectMap.set', pto, fb.dyn(x), fb.dyn(t))
        fa = fb.reg(cx.t('f64'))
        fb.op('Add', dst=fa, a=t, b=b.const('f64', PD_HOLD))
        b.call('haxe.ds.ObjectMap.set', pwk[cls], fb.dyn(x), fb.dyn(fa))
        b.call('haxe.ds.ObjectMap.remove', pfn[cls], fb.dyn(x))
        if k == PK_FORCE:
            b.call('haxe.ds.ObjectMap.set', fpb, fb.dyn(fac), fb.dyn(t))
            nos = _uid('bks')
            fb.op('JNull', reg=sv, offset=nos)  # the peace's purpose: the structure we gave up, kept while ours
            b.call('haxe.ds.ObjectMap.set', pbk, fb.dyn(x), fb.dyn(sv))
            fb.label(nos)
        elif k == PK_TRUCE:
            nol = _uid('pkl')
            ld = _bk_target(fb, b, cx, fac, nol)  # the pact's purpose: the leader our plan targets now
            b.call('haxe.ds.ObjectMap.set', ppt, fb.dyn(x), fb.dyn(ld))
            fb.label(nol)
        elif k == PK_PLEDGE:
            emit_peace_mark_offered(fb, b, cx, helpers, fac, x, pcmd_c, t, pquote)
        fb.label(done)
        fb.op('Mov', dst=acted, src=b.const('i32', k))
        action_row(k)
        row('force' if k == PK_FORCE else 'truce', PK_NAME[k], k)
        fb.op('JAlways', offset='pdone')

    plan = [(PK_PLEDGE, lambda nx: offer_pact(PK_PLEDGE, TRUCE, normal, nx)),
            (PK_BKWAR, lambda nx: war(PK_BKWAR, nx)),
            (PK_TRUCE, lambda nx: offer_pact(PK_TRUCE, TRUCE, normal, nx)),
            (PK_BREAK, lambda nx: offer_pact(PK_BREAK, TRUCE, normal, nx)),
            (PK_FORCE, lambda nx: offer_pact(PK_FORCE, FORCE, force, nx)),
            (PK_GUARD, lambda nx: war(PK_GUARD, nx)),
            (PK_DMZ, lambda nx: war(PK_DMZ, nx)),
            (PK_STAND, lambda nx: offer_pact(PK_STAND, TRUCE, normal, nx))]
    fb.op('Mov', dst=acted, src=zero)
    for k, emit in plan:
        nx = _uid('nx')
        emit(nx)
        fb.label(nx)
    # nothing could run: wait (logged once per PD_LOG s per pair, and not after a row of this pass)
    fb.op('JTrue', cond=rowed, offset='pdone')
    go = _uid('wgo')
    _age(fb, b, cx, lgm, x, t, go, dst=q)
    fb.op('JSLt', a=q, b=b.const('f64', PD_LOG), offset='pdone')
    fb.label(go)
    b.call('haxe.ds.ObjectMap.set', lgm, fb.dyn(x), fb.dyn(t))
    row('wait', 'none')
    fb.label('pdone')
    fb.op('JAlways', offset='pf')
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
