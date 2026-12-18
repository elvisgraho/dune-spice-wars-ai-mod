"""Strategic director (AI-POLICY §5b): one bird's-eye look per faction every START s decides the posture, and while
pressing, which weak enemy village the spare armies take.

Vanilla never weighs a weak enemy village next door against a far neutral one (enemy villages only as the daily target,
desiredStatus >= 1, above aggressiveness 50; each "no candidate" shrinks the Annexation gauge x0.85, so armies idled).

Picture: S = spare power (our armies free for an offensive: raid-ready, not fighting) minus the home need (ENTER x
hostile armies within HOME_R of our land / OWN_T); T = our total army power. Postures, first match wins:
1 defend (our structure besieged), 3 press (a running press is judged first: its armies aren't spare any more),
2 hold (no spare force for a new target: busy, healing or needed at home), 3 press (a new soft target), 4 expand
(vanilla has neutral Annex candidates), 5 harass (none: raid / hunt are the tools).
Press: an at-war faction's village within FRONT_R of our land, not a main base, not besieged, without our own
Underworld HQ, whose owner's army power <= ours (never poke the stronger side), and soft: the spare armies within
PRESS_R x terrain have PRESS x (armies in reach + enemy cover + militia). Nearest soft village wins (utility ranking
is a later step). Mode annex if the village is in supply range, Annex is available and we can pay it, else pillage
if available. The press holds until: the village changes owner (done / gone) or can't be
attacked any more (done: pillaged = Devastated), truce, PRESS_MAX s (`slow`, only while no Military order of ours with armies stands on it), or our
power there (any task, + cover) x terrain < PRESS_KEEP x their side (`weak`; while our occupation of it progresses
only at-war armies arriving before it ends count: aimod_threat (horizon 0, any heading) within max(LOCAL,
(_cap_rem + CONTEST_SLACK) x CONTEST_SPD)); a dropped target is skipped for
PRESS_RETRY s and our Military orders on it are cancelled (vanilla would keep a lost siege going).
The levers (strat_levers, scores in siege.build_scoring, raid) read the press maps: spv faction -> village,
spf -> its owner, spa -> annex mode, spt -> start time. Annex mode also lifts the Annexation gauge to GAUGE_FIRE so
vanilla tries it now.
Logs `strat` on every posture / target change and at least every STRAT_LOG s: post, S, need, T, tgt, mode, hold,
reach, war = [{f, ds (desiredStatus toward it), pw (its army power)}] per at-war faction; `strat` act drop on a
dropped press (why done | gone | truce | camp | vs | slow | weak; + hn = raiders at it, the keep test's forecast fields,
pr = our occupation progress, rem = its remaining s, -1 when not occupying). Fails safe: in a trap."""
from rules.commands import _order_change
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.armyclaims import _bk_target
from rules.crumbs import _crumb_begin, _crumb_end
from rules import bkstate as bks
from rules.vgate import gate_site
from rules.joint import joint_clear, joint_post, JCN
from rules.intel import _rec_get, _rec_of, _seen_map
from rules.bkcamp.shared import _arrive_gate
from rules.bkcamp.vstrike import vs_yield
from rules.pressready import _camp_holds, _press_reach, _launch_ready, _army_ready  # noqa: F401  raid.py imports some via strat

POSTURES = ('', 'defend', 'hold', 'press', 'expand', 'harass', 'recover')  # index RECOVER_POST = recover

PRESS_FC_T = 60  # s: the press keep's forecast window before our occupation of it runs


def _press_why(fb, b, cx, fac, why):
    """Raid's verdict on the pressed village this pass, map `prw` faction -> String, read by the press's drop row
    (`rw`): gap | def | dfn | gauge | await (faction gates before any candidate), annex (vanilla's siege takes it),
    nolist (not in vanilla's Pillage list: peace, supply range, unreconned, devastated, sandstorm, no Pillage action) | own (not listed because
    our own order already targets it) | pre (listed, then filtered: besieged, left < RAID_RETRY ago, our HQ),
    far (no army of ours within the press reach), ready | weak | home (candidate refused), late (passed the candidate
    tests: the raid refuse row on that target says why) | start (raid launched it)."""
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'prw'), fb.dyn(fac), fb.dyn(fb.string(why)))


def _press_force(fb, b, cx, helpers, fac, ve, orders, my_armies, mlen, raidable, land):
    """Array of the armies the press keep counts for us at village ve, in full wherever they stand (the forecast's
    `units` path): the armies of our Military orders on ve, plus the spare armies the selection counted (raidable, not
    fighting, within PRESS_R, BK_PRESS_R for the base-kill leader's village). One definition for the pick and the
    keep: the null-units forecast drops an army on a Military mission farther than RALLY_HERE and one whose walk
    exceeds PRESS_FC_T, so a freshly assigned or still-walking press force read 0 and the press was dropped `weak` 9-10 s
    after it began (170 drops in 5 matches 2026-12-16; Fremen's Sha-dud, archive 141526 g950-960, 10 armies 338 out)."""
    u = _uid('pfo')
    arr = _new_array(fb, b, cx)
    i, idx, j = (fb.reg(cx.t('i32')) for _ in range(3))
    fb.op('Mov', dst=i, src=b.field(orders, 'length'))
    b.loop_head(u + 'o')
    fb.op('JSLte', a=i, b=b.const('i32', 0), offset=u + 'od')
    fb.op('Sub', dst=i, a=i, b=b.const('i32', 1))
    o = b.as_a(b.call('hl.types.ArrayObj.getDyn', orders, i), 'logic.ai.AIOrder', u + 'o')
    fb.op('EnumIndex', dst=idx, value=b.field(o, 'type'))
    fb.op('JNotEq', a=idx, b=b.const('i32', MILITARY), offset=u + 'o')
    ott = b.field(o, 'targetType')
    fb.op('JNull', reg=ott, offset=u + 'o')
    fb.op('EnumIndex', dst=idx, value=ott)
    fb.op('JNotEq', a=idx, b=b.const('i32', T_STRUCT), offset=u + 'o')
    fb.op('JNotEq', a=b.call('logic.ai.AIOrder.getTarget', o), b=ve, offset=u + 'o')
    ou = b.field(o, 'units')
    fb.op('JNull', reg=ou, offset=u + 'o')
    a = _army_loop(fb, b, ou, b.field(ou, 'length'), j, u + 'u', u + 'o')
    fb.op('JNotNull', reg=b.field(a, 'harvestComponent'), offset=u + 'u')
    b.call('hl.types.ArrayObj.push', arr, fb.dyn(a))
    fb.op('JAlways', offset=u + 'u')
    fb.label(u + 'od')
    prr = fb.reg(cx.t('f64'))
    _press_reach(fb, b, cx, fac, ve, prr)
    sd = fb.reg(cx.t('f64'))
    fb.op('Call2', dst=sd, fun=land, arg0=fac, arg1=ve)
    y = _army_loop(fb, b, my_armies, mlen, j, u + 'a', u + 'ad')
    fb.op('JNotNull', reg=b.field(y, 'harvestComponent'), offset=u + 'a')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', y, ve), b=prr, offset=u + 'a')
    _army_ready(fb, b, cx, helpers, y, ve, sd, orders, raidable, u + 'a')
    b.call('hl.types.ArrayObj.push', arr, fb.dyn(y))
    fb.op('JAlways', offset=u + 'a')
    fb.label(u + 'ad')
    return arr

def build_fpow(cx, pw):
    """aimod_fpow(f, obs) -> power of faction f's combat armies (no militia, harvesters, transported, dead) as obs
    knows it (fog of war, rules/intel.py): obs null or f itself: the truth; else each army at its power when obs
    last saw it (any age: the stack still exists somewhere), armies obs never saw not at all."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Faction')], cx.t('f64'))
    b = B(fb)
    tot = b.const('f64', 0)
    fb.op('JNull', reg=0, offset='end')
    mp = _seen_map(fb, b, cx, 1)
    arr, alen = _my_armies(fb, b, 0, 'end')
    i, p = fb.reg(cx.t('i32')), fb.reg(cx.t('f64'))
    x = _army_loop(fb, b, arr, alen, i, 'loop', 'end')
    fb.op('JNotNull', reg=b.field(x, 'harvestComponent'), offset='loop')
    fb.op('JNull', reg=1, offset='live')
    fb.op('JEq', a=1, b=0, offset='live')
    fb.op('JTrue', cond=b.call('ent.Entity.isVisibleForFaction', x, 1), offset='live')
    rec = _rec_of(fb, b, cx, mp, x, 'loop')
    fb.op('Add', dst=tot, a=tot, b=_rec_get(fb, b, cx, rec, 'p'))
    fb.op('JAlways', offset='loop')
    fb.label('live')
    fb.op('Call1', dst=p, fun=pw, arg0=x)
    fb.op('Add', dst=tot, a=tot, b=p)
    fb.op('JAlways', offset='loop')
    fb.label('end')
    fb.op('Ret', ret=tot)
    return fb.build()


def _has_action(fb, b, cx, s, fac, name, yes, no):
    """Jump to `yes` if `name` is among s.siege.getAvailableOccupationActions(fac), else to `no`."""
    sg = b.field(s, 'siege')
    fb.op('JNull', reg=sg, offset=no)
    acts = b.call('ent.comp.SiegeComponent.getAvailableOccupationActions', sg, fac)
    fb.op('JNull', reg=acts, offset=no)
    n = b.field(acts, 'length')
    i = b.const('i32', 0)
    key = fb.dyn(fb.string(name))
    lbl = _uid('act')
    b.loop_head(lbl)
    fb.op('JSGte', a=i, b=n, offset=no)
    a_s = b.cast(b.call('hl.types.ArrayObj.getDyn', acts, i), 'String')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=a_s, offset=lbl)
    fb.op('JNotEq', a=b.call('String.__compare', a_s, key), b=b.const('i32', 0), offset=lbl)
    fb.op('JAlways', offset=yes)


def build_strat(cx, helpers, pw, fpow, raidable, land, terrain, cover, defend, home, short, neutral, threat):
    """aimod_strat(mil, dt) (see module doc)."""
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    _crumb_begin(fb, b, cx, helpers, 'strat')  # step probe: `rfail` names a run that died silently
    ctrl = b.field(0, 'controller')
    fac = b.field(ctrl, 'owner')
    fb.op('JNull', reg=fac, offset='end')
    state = _state(fb, b, cx)
    t = b.field(state, 'time')
    _tick(fb, b, cx, t, START, 'end')
    orders = b.field(b.field(ctrl, 'aiOrders'), 'orders')
    fb.op('JNull', reg=orders, offset='end')
    villages = b.field(state, 'villages')
    fb.op('JNull', reg=villages, offset='end')
    vn = b.field(villages, 'length')
    my_armies, mlen = _my_armies(fb, b, fac, 'end')
    spv, spf, spa, spt = (_global_map(fb, b, cx, n) for n in ('spv', 'spf', 'spa', 'spt'))
    sfail, spost, stgt = (_global_map(fb, b, cx, n) for n in ('sfail', 'spost', 'stgt'))

    zi, zero, big, one = b.const('i32', 0), b.const('f64', 0), b.const('f64', 1 << 30), b.const('i32', 1)
    local, front_r = b.const('f64', LOCAL), b.const('f64', FRONT_R)
    enter, own_t = _ratio(fb, b, ENTER), _ratio(fb, b, OWN_T)
    press, keep = _ratio(fb, b, PRESS), _ratio(fb, b, PRESS_KEEP)
    t_false, t_true = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    fb.op('Bool', dst=t_false, value=False)
    fb.op('Bool', dst=t_true, value=True)
    no_arr = fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('Null', dst=no_arr)
    i, j, idx, post = (fb.reg(cx.t('i32')) for _ in range(4))
    S, T, need, p, q, r, h, m, tf, d, dm, et, age = (fb.reg(cx.t('f64')) for _ in range(13))
    hold, reach = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    ok, annex = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    ve, tgt = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('ent.Entity'))
    pv = fb.reg(cx.t('ent.Structure'))
    pf = fb.reg(cx.t('ent.Faction'))
    why = fb.reg(cx.t('String'))
    fb.op('Null', dst=tgt)
    fb.op('Mov', dst=hold, src=zero)
    fb.op('Mov', dst=reach, src=zero)
    fb.op('Mov', dst=age, src=zero)
    fb.op('Bool', dst=annex, value=False)
    # keep-test parts for the drop log: their armies / cover / militia / raiders, terrain, our occupation progress and
    # its remaining s (-1: not occupying, the full test)
    hn, kpr, krem = (fb.reg(cx.t('f64')) for _ in range(3))
    for _r in (hn, kpr, tf):
        fb.op('Mov', dst=_r, src=zero)
    fb.op('Mov', dst=krem, src=b.const('f64', -1))
    # joint press (rules/joint.py): the other plan members' power credited at the target (logged `jp`), the credit of
    # the village being scanned, and for `bkpress` how many leader villages had one and the largest
    jpw, jq, kjm, bj = (fb.reg(cx.t('f64')) for _ in range(4))
    for _r in (jpw, jq, kjm, bj):
        fb.op('Mov', dst=_r, src=zero)
    kjn = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=kjn, src=zi)

    def cover_at(dst, at, own, atk=False):
        """atk: our cover at a press target counts x OWN_COVER_ATK."""
        fb.op('CallN', dst=dst, fun=cover, args=[fac, at, at, t_true if own else t_false, no_arr])
        if atk:
            _atk_cover(fb, b, dst)

    def their_side(dst, s):
        """dst = the forecast's their side at structure s (entity in ve; common._fc_theirs: who can come, the owner's
        known armies, enemy turret cover incl. the target's own, militia) + other raiders at it."""
        _fc_theirs(fb, b, cx, helpers, fac, ve, dst)
        fb.op('Call3', dst=q, fun=neutral, arg0=fac, arg1=ve, arg2=local)  # other raiders at it fight us too
        fb.op('Add', dst=dst, a=dst, b=q)

    def clear_press():
        for mp in (spv, spf, spa, spt, _global_map(fb, b, cx, 'spn'), _global_map(fb, b, cx, 'prw')):
            b.call('haxe.ds.ObjectMap.remove', mp, fb.dyn(fac))
        joint_clear(fb, b, cx, fac)  # the press is over: its power is not on offer

    # ---- picture: spare power (free for an offensive, minus the home need) and our total
    fb.op('Mov', dst=S, src=zero)
    fb.op('Mov', dst=T, src=zero)
    W = fb.reg(cx.t('f64'))  # worn power: life < RAID_LIFE or short of supply for the way home (RECOVER)
    fb.op('Mov', dst=W, src=zero)
    y = _army_loop(fb, b, my_armies, mlen, j, 'sp', 'spdone')
    fb.op('JNotNull', reg=b.field(y, 'harvestComponent'), offset='sp')
    fb.op('Call1', dst=p, fun=pw, arg0=y)
    fb.op('Add', dst=T, a=T, b=p)
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', y), b=_ratio(fb, b, RAID_LIFE), offset='worn')
    fb.op('Call2', dst=ok, fun=short, arg0=fac, arg1=y)
    fb.op('JFalse', cond=ok, offset='notworn')
    fb.label('worn')
    fb.op('Add', dst=W, a=W, b=p)
    fb.label('notworn')
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', y), offset='sp')
    fb.op('Call2', dst=ok, fun=raidable, arg0=y, arg1=orders)
    fb.op('JFalse', cond=ok, offset='sp')
    fb.op('Add', dst=S, a=S, b=p)
    fb.op('JAlways', offset='sp')
    fb.label('spdone')
    fb.op('Call2', dst=need, fun=home, arg0=fac, arg1=b.const('f64', HOME_R))
    fb.op('Mul', dst=need, a=need, b=enter)
    fb.op('SDiv', dst=need, a=need, b=own_t)
    # turrets hold too: at each structure of ours on our land with at-war power standing within STAND_R, our cover
    # there (its own guns included) replaces guard armies, min(cover, ENTER x that power) / OWN_T (the standoff
    # guard (stack x ENTER - cover) / OWN_T). A battery built by turret-steer frees armies here
    cvc = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=cvc, src=zero)
    sts = b.cast(fb.get(fac, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=sts, offset='cvdone')
    nul_e = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=nul_e)
    se_ = fb.reg(cx.t('ent.Entity'))
    cvs = _new_array(fb, b, cx)  # structures credited so far
    k_ = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k_, src=zi)
    b.loop_head('cvl')
    fb.op('JSGte', a=k_, b=b.field(sts, 'length'), offset='cvdone')
    s_ = b.cast(b.call('hl.types.ArrayObj.getDyn', sts, k_), 'ent.Structure')
    fb.op('Incr', dst=k_)
    fb.op('JNull', reg=s_, offset='cvl')
    z_ = b.call('ent.Entity.get_zone', s_)
    fb.op('JNull', reg=z_, offset='cvl')
    fb.op('JNotEq', a=b.field(z_, 'owner'), b=fac, offset='cvl')
    fb.op('Mov', dst=se_, src=s_)
    fb.op('Call3', dst=h, fun=threat, arg0=fac, arg1=se_, arg2=b.const('f64', STAND_R))
    fb.op('JSLte', a=h, b=zero, offset='cvl')
    # one credit per turret cluster: a structure within COVER_R of one already credited shares its batteries (a
    # bunker pair would count the same battery twice)
    ck = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=ck, src=zi)
    b.loop_head('cvd')
    fb.op('JSGte', a=ck, b=b.field(cvs, 'length'), offset='cvnew')
    ce_ = b.cast(b.call('hl.types.ArrayObj.getDyn', cvs, ck), 'ent.Entity')
    fb.op('Incr', dst=ck)
    fb.op('JNull', reg=ce_, offset='cvd')
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', se_, ce_), b=b.const('f64', COVER_R), offset='cvl')
    fb.op('JAlways', offset='cvd')
    fb.label('cvnew')
    b.call('hl.types.ArrayObj.push', cvs, fb.dyn(se_))
    fb.op('CallN', dst=q, fun=cover, args=[fac, se_, nul_e, t_true, no_arr])
    fb.op('Mul', dst=h, a=h, b=enter)
    fb.op('JSLte', a=q, b=h, offset='cvmin')
    fb.op('Mov', dst=q, src=h)
    fb.label('cvmin')
    fb.op('SDiv', dst=q, a=q, b=own_t)
    fb.op('Add', dst=cvc, a=cvc, b=q)
    fb.op('JAlways', offset='cvl')
    fb.label('cvdone')
    fb.op('Sub', dst=need, a=need, b=cvc)
    fb.op('JSGte', a=need, b=zero, offset='cvpos')
    fb.op('Mov', dst=need, src=zero)
    fb.label('cvpos')
    fb.op('Sub', dst=S, a=S, b=need)

    # ---- 1 defend: no press
    fb.op('Mov', dst=post, src=one)
    dfs = fb.reg(cx.t('ent.Structure'))
    fb.op('Call1', dst=dfs, fun=defend, arg0=fac)
    fb.op('JNotNull', reg=dfs, offset='nopress')

    # ---- 3 press: keep the current target while it holds (before the spare test: its armies are busy now)
    fb.op('Mov', dst=post, src=b.const('i32', 3))
    cur = b.call('haxe.ds.ObjectMap.get', spv, fb.dyn(fac))
    fb.op('JNull', reg=cur, offset='find')
    fb.op('Mov', dst=pv, src=b.cast(cur, 'ent.Structure'))
    fb.op('Mov', dst=pf, src=b.cast(b.call('haxe.ds.ObjectMap.get', spf, fb.dyn(fac)), 'ent.Faction'))
    fb.op('JNull', reg=pv, offset='find')
    fb.op('Mov', dst=ve, src=pv)
    fb.op('Mov', dst=tgt, src=pv)
    fb.op('SafeCast', dst=annex, src=b.call('haxe.ds.ObjectMap.get', spa, fb.dyn(fac)))
    po = b.call('ent.Entity.get_owner', ve)
    fb.op('Mov', dst=why, src=fb.string('done'))
    fb.op('JEq', a=po, b=fac, offset='drop_quiet')  # ours now
    fb.op('Mov', dst=why, src=fb.string('gone'))
    fb.op('JNotEq', a=po, b=pf, offset='drop_quiet')  # someone else took it
    fb.op('JNull', reg=pf, offset='drop_quiet')
    fb.op('Mov', dst=why, src=fb.string('truce'))
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', state, fac, pf), offset='drop')
    fb.op('Mov', dst=why, src=fb.string('gone'))
    psg = b.field(pv, 'siege')
    fb.op('JNull', reg=psg, offset='drop_quiet')
    bf = b.field(psg, 'besiegingFaction')
    fb.op('JNull', reg=bf, offset='pfree')
    fb.op('JNotEq', a=bf, b=fac, offset='drop_quiet')  # another faction besieges it
    fb.label('pfree')
    fb.op('Mov', dst=why, src=fb.string('done'))
    fb.op('JFalse', cond=b.call('ent.Entity.canBeAttacked', ve, fac), offset='drop_quiet')  # pillaged: Devastated
    fb.op('SafeCast', dst=age, src=b.call('haxe.ds.ObjectMap.get', spt, fb.dyn(fac)))
    fb.op('Sub', dst=age, a=t, b=age)
    # our occupation of it under way (besieged by us, progress > 0): remaining s (krem; -1 otherwise)
    kocc = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=kocc, value=False)
    ksg = b.field(pv, 'siege')
    fb.op('JNull', reg=ksg, offset='knocc')
    fb.op('JNotEq', a=b.field(ksg, 'besiegingFaction'), b=fac, offset='knocc')
    fb.op('JSLte', a=b.call('ent.comp.SiegeComponent.getOccupationActionProgress', ksg), b=zero, offset='knocc')
    krr, kpp = _cap_rem(fb, b, cx, pv, t, 'knocc')
    fb.op('Mov', dst=kpr, src=kpp)
    fb.op('Mov', dst=krem, src=krr)
    fb.op('Bool', dst=kocc, value=True)
    fb.label('knocc')
    # slow: never while our occupation progresses (a capture near its end isn't stale)
    # ... nor while one of our Military orders with armies stands on it: the clock starts at the pick, so a siege that
    # launched at once and walks 300+ away (208 s) was cancelled mid-march or on arrival (Smugglers' Liberate of Marnit,
    # `105315` g4890: launched with the pick, Regroup ph 4, `slow` cancelled it at age 250 before the first blow). A live
    # order ends by its own rules (the weak test below, drain, the fight retreat, vanilla's regroup / supply checks);
    # `slow` is for a press that never became one
    klive = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=klive, value=False)
    kact = fb.reg(cx.t('bool'))  # one of those orders is in Action (the keep below leaves it to the fight rules while nobody is near)
    fb.op('Bool', dst=kact, value=False)
    fb.op('Mov', dst=i, src=b.field(orders, 'length'))
    b.loop_head('kl')
    fb.op('JSLte', a=i, b=zi, offset='kld')
    fb.op('Sub', dst=i, a=i, b=one)
    klo = b.as_a(b.call('hl.types.ArrayObj.getDyn', orders, i), 'logic.ai.AIOrder', 'kl')
    fb.op('EnumIndex', dst=idx, value=b.field(klo, 'type'))
    fb.op('JNotEq', a=idx, b=b.const('i32', MILITARY), offset='kl')
    klt = b.field(klo, 'targetType')
    fb.op('JNull', reg=klt, offset='kl')
    fb.op('EnumIndex', dst=idx, value=klt)
    fb.op('JNotEq', a=idx, b=b.const('i32', T_STRUCT), offset='kl')
    fb.op('JNotEq', a=b.call('logic.ai.AIOrder.getTarget', klo), b=ve, offset='kl')
    klu = b.field(klo, 'units')
    fb.op('JNull', reg=klu, offset='kl')
    fb.op('JSLte', a=b.field(klu, 'length'), b=zi, offset='kl')
    fb.op('Bool', dst=klive, value=True)
    fb.op('JNotEq', a=b.field(klo, 'phase'), b=b.const('i32', ACTION), offset='kl')
    fb.op('Bool', dst=kact, value=True)
    fb.op('JAlways', offset='kl')
    fb.label('kld')
    # the base outranks the village: a leader-village press still walking when the campaign holds the armies (muster / go /
    # regroup) is released to it; an occupation under way finishes (it is the part of the leader's hegemony this press cuts)
    kch = fb.reg(cx.t('bool'))
    kcb = fb.reg(cx.t('ent.Entity'))
    _camp_holds(fb, b, cx, fac, ve, kch, kcb)
    fb.op('JTrue', cond=kocc, offset='kcamp_ok')
    fb.op('JFalse', cond=kch, offset='kcamp_ok')
    # ... only once the go is on (phase 2) or the base's strike is committed: in muster / regroup the campaign's spare armies
    # (muster.py) are the press's, and a walking press must not be recalled by the quota moving with `M`; the phase changes
    # discretely, so the recall does not flip-flop (`bcp` base -> phase, kcb = the campaign's base)
    kph = fb.reg(cx.t('i32'))
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.STRIKE), fb.dyn(kcb)), offset='kc_ns')
    fb.op('JAlways', offset='kc_go')
    fb.label('kc_ns')
    kpv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(kcb))
    fb.op('JNull', reg=kpv, offset='kcamp_ok')
    fb.op('SafeCast', dst=kph, src=kpv)
    fb.op('JNotEq', a=kph, b=b.const('i32', 2), offset='kcamp_ok')
    fb.label('kc_go')
    ku = _uid('kcm')
    ki, kj = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    kix = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=ki, src=b.field(orders, 'length'))
    b.loop_head(ku + 'o')
    fb.op('JSLte', a=ki, b=zi, offset=ku + 'od')
    fb.op('Sub', dst=ki, a=ki, b=one)
    kmo = b.as_a(b.call('hl.types.ArrayObj.getDyn', orders, ki), 'logic.ai.AIOrder', ku + 'o')
    fb.op('EnumIndex', dst=kix, value=b.field(kmo, 'type'))
    fb.op('JNotEq', a=kix, b=b.const('i32', MILITARY), offset=ku + 'o')
    kmt = b.field(kmo, 'targetType')
    fb.op('JNull', reg=kmt, offset=ku + 'o')
    fb.op('EnumIndex', dst=kix, value=kmt)
    fb.op('JNotEq', a=kix, b=b.const('i32', T_STRUCT), offset=ku + 'o')
    fb.op('JNotEq', a=b.call('logic.ai.AIOrder.getTarget', kmo), b=ve, offset=ku + 'o')
    kmu = b.field(kmo, 'units')
    fb.op('JNull', reg=kmu, offset=ku + 'o')
    kma = _army_loop(fb, b, kmu, b.field(kmu, 'length'), kj, ku + 'u', ku + 'o')
    bks.press_late(fb, b, cx, fac, kcb, kma, ku + 'pl')  # released by a `press` response past the go's due: the press keeps it (bkstate)
    fb.op('JAlways', offset=ku + 'u')
    fb.label(ku + 'pl')
    _arrive_gate(fb, b, cx, helpers, kma, kcb, ku + 'u', ku + 'k')  # the gate refuses it: the press may keep it
    fb.op('Mov', dst=why, src=fb.string('camp'))
    fb.op('JAlways', offset='drop')  # the campaign counts this army: it goes to the muster
    fb.label(ku + 'od')
    fb.label('kcamp_ok')
    fb.op('Mov', dst=why, src=fb.string('slow'))
    fb.op('JTrue', cond=kocc, offset='kslow')
    fb.op('JTrue', cond=klive, offset='kslow')
    fb.op('JSGt', a=age, b=b.const('f64', PRESS_MAX), offset='drop')
    fb.label('kslow')
    # keep: the battle forecast at the village (rules/forecast.py): our armies that can be
    # there (any task: the siege armies stand at it) + our cover (attack), x terrain, vs what can be there within the
    # window + cover + militia, + neutral raiders at it; window: while our occupation progresses its remaining s +
    # CONTEST_SLACK (a nearly done capture fights on: Smugglers dropped Ash-bat 16 s before the pillage ended for a
    # Fremen stack 400 away that never came), else PRESS_FC_T; capped at REACT_R / CONTEST_SPD (a 204 s Annex counted
    # Atreides' armies within 1284 and dropped Fremen's Tablab `weak` at 354:1, user)
    kt = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=kt, src=b.const('f64', PRESS_FC_T))
    fb.op('JFalse', cond=kocc, offset='kfull')
    fb.op('Add', dst=kt, a=krem, b=b.const('f64', CONTEST_SLACK))
    fb.op('JSLte', a=kt, b=b.const('f64', REACT_R // CONTEST_SPD), offset='kfull')
    fb.op('Mov', dst=kt, src=b.const('f64', REACT_R // CONTEST_SPD))
    fb.label('kfull')
    kfc = fb.reg(cx.t('f64'))
    kfu = _press_force(fb, b, cx, helpers, fac, ve, orders, my_armies, mlen, raidable, land)
    fb.op('CallN', dst=kfc, fun=helpers['forecast'], args=[fac, ve, kt, t_true, kfu])
    _fc_sides(fb, b, cx, fac, reach, hold, 'pressing')
    fb.op('Call3', dst=hn, fun=neutral, arg0=fac, arg1=ve, arg2=local)
    fb.op('Add', dst=hold, a=hold, b=hn)
    vs_yield(fb, b, cx, fac, t, po, ve, 'drop', hold=kocc, why=why, own=reach, their=hold)  # released to the strike's V unless our own armies there are sure (vstrike.py)
    # joint press: what we hold there goes on offer to the other members; theirs pressing the same village counts here
    joint_post(fb, b, cx, fac, ve, reach, t)
    fb.op('Call3', dst=jq, fun=helpers['joint'], arg0=fac, arg1=ve, arg2=t_true)
    fb.op('Add', dst=reach, a=reach, b=jq)
    fb.op('Mov', dst=jpw, src=jq)
    fb.op('Mov', dst=q, src=reach)
    fb.op('Mul', dst=r, a=hold, b=keep)
    fb.op('Mov', dst=why, src=fb.string('weak'))
    # in Action with no at-war army within LOCAL of the village: the forecast judged a stack that may never come (134810 and
    # 59 earlier `weak` drops in Action: 42 with no owner army near, 29 with progress > 0, armies at 92% life); the fight
    # retreat / drain / heal judge an arrival that happens. A threat near: the forecast test below runs as before. camp and
    # slow are decided above and unchanged (the base outranks the village); history: ad53a48 (joint reach), 50cb50c (forecast)
    fb.op('JFalse', cond=kact, offset='kact_no')
    kth = fb.reg(cx.t('f64'))
    fb.op('Call3', dst=kth, fun=threat, arg0=fac, arg1=ve, arg2=local)
    fb.op('JSGt', a=kth, b=zero, offset='kact_no')
    fb.op('JSGte', a=q, b=r, offset='pressing')
    _throttle(fb, b, cx, 'keepact', ve, 30, 'pressing')
    _log_ev(fb, b, cx, helpers, 'strat', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'keep'), ('why', 'keepact'), ('tgt', ve),
                                          ('age', age), ('hold', hold), ('reach', reach), ('hn', hn), ('pr%', kpr),
                                          ('rem', krem), ('rw', fb.string('-')), ('jp', jpw)])
    fb.op('JAlways', offset='pressing')
    fb.label('kact_no')
    fb.op('JSLt', a=q, b=r, offset='drop')
    fb.op('JAlways', offset='pressing')

    # drop: cancel our Military orders on it (a lost / stale siege), skip it for PRESS_RETRY s, log
    fb.label('drop')
    reason = cx.code.types[cx.fn('logic.ai.AIOrder.stop').type.value].definition.args[1].value
    cancel = fb.reg(reason)
    fb.op('MakeEnum', dst=cancel, construct=CANCEL, args=[])
    fb.op('Mov', dst=i, src=b.field(orders, 'length'))
    b.loop_head('co')
    fb.op('JSLte', a=i, b=zi, offset='codone')
    fb.op('Sub', dst=i, a=i, b=one)
    o = b.as_a(b.call('hl.types.ArrayObj.getDyn', orders, i), 'logic.ai.AIOrder', 'co')
    fb.op('EnumIndex', dst=idx, value=b.field(o, 'type'))
    fb.op('JNotEq', a=idx, b=b.const('i32', MILITARY), offset='co')
    ott = b.field(o, 'targetType')
    fb.op('JNull', reg=ott, offset='co')
    fb.op('EnumIndex', dst=idx, value=ott)
    fb.op('JNotEq', a=idx, b=b.const('i32', T_STRUCT), offset='co')
    fb.op('JNotEq', a=b.call('logic.ai.AIOrder.getTarget', o), b=ve, offset='co')
    _order_change(fb, b, cx, o, 'stop', cancel)
    fb.op('JAlways', offset='co')
    fb.label('codone')
    b.call('haxe.ds.ObjectMap.set', sfail, fb.dyn(ve), fb.dyn(t))
    fb.label('drop_quiet')
    # raid's last verdict on the pressed village (`prw`, rules/raid.py): why it never became an order
    rw = fb.reg(cx.t('String'))
    fb.op('Mov', dst=rw, src=fb.string('-'))
    rwv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'prw'), fb.dyn(fac))
    fb.op('JNull', reg=rwv, offset='rwnone')
    fb.op('Mov', dst=rw, src=b.cast(rwv, 'String'))
    fb.label('rwnone')
    clear_press()
    _log_ev(fb, b, cx, helpers, 'strat', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'drop'), ('why', why), ('tgt', ve),
                                          ('age', age), ('hold', hold), ('reach', reach), ('hn', hn), ('pr%', kpr),
                                          ('rem', krem), ('rw', rw), ('jp', jpw)])
    fb.op('Null', dst=tgt)
    fb.op('Mov', dst=hold, src=zero)
    fb.op('Mov', dst=reach, src=zero)
    fb.op('Mov', dst=jpw, src=zero)

    # find: the nearest soft enemy village on the front, with spare force only (2 hold: none)
    fb.label('find')
    # 2 recover: most of our power is worn (hysteresis: leave only below RECOVER_OUT)
    fb.op('Mov', dst=post, src=b.const('i32', RECOVER_POST))
    rthr = _ratio(fb, b, RECOVER_IN)
    lastp = b.call('haxe.ds.ObjectMap.get', spost, fb.dyn(fac))
    fb.op('JNull', reg=lastp, offset='rthr')
    lpost = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=lpost, src=lastp)
    fb.op('JNotEq', a=lpost, b=b.const('i32', RECOVER_POST), offset='rthr')
    fb.op('Mov', dst=rthr, src=_ratio(fb, b, RECOVER_OUT))
    fb.label('rthr')
    fb.op('Mul', dst=q, a=T, b=rthr)
    fb.op('JSGt', a=W, b=q, offset='nopress')
    fb.op('Mov', dst=post, src=b.const('i32', 2))
    fb.op('JSLte', a=S, b=zero, offset='nopress')
    fb.op('Mov', dst=post, src=b.const('i32', 3))
    joint_clear(fb, b, cx, fac)  # this pass posts anew for every leader village in reach
    best = fb.reg(cx.t('ent.Structure'))
    best_f = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=best)
    fb.op('Null', dst=best_f)
    best_d, best_h, best_m = b.const('f64', 1 << 30), b.const('f64', 0), b.const('f64', 0)
    fb.op('Mov', dst=i, src=zi)
    # base-kill diagnostics (log `bkpress` per faction per 60 s while in the plan): the leader's villages seen, how
    # many fail the front / reach / soft gates, the best our-power / their-side ratio among them
    kn, kf, kr, ks = (fb.reg(cx.t('i32')) for _ in range(4))
    for r_ in (kn, kf, kr, ks):
        fb.op('Mov', dst=r_, src=zi)
    kbr = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=kbr, src=b.const('f64', 0))
    krr = fb.reg(cx.t('f64'))  # the reach in effect for the leader's villages (logged `rr`)
    fb.op('Mov', dst=krr, src=b.const('f64', 0))
    # which gate empties the reach (`bkpress` `ar` / `ay`: our armies within the reach of a leader village, then those passing
    # `_launch_ready`, summed over the leader's villages) and what the best village read (`bq` ours x terrain + joint, `bh` their side)
    kar, kay = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=kar, src=zi)
    fb.op('Mov', dst=kay, src=zi)
    # of the armies in reach that fail only the supply budget now (`as`), those whose max supply would walk the leg from our
    # land at the engine's cost (`am`: SD_VAN_K x max supply >= sd x SUP_U x VSUP_PATH, the filters' own lower bound): a refill,
    # not the geometry, is their gate; `as` - `am` are out of reach even full
    kas, kam, kah = fb.reg(cx.t('i32')), fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=kas, src=zi)
    fb.op('Mov', dst=kam, src=zi)
    fb.op('Mov', dst=kah, src=zi)  # armies in reach the live campaign holds (admitted by its gate, not spare)
    kwr = fb.reg(cx.t('i32'))  # leader villages out of Annex supply range whose ready force is short of raid's bar (`wr`: waiting)
    fb.op('Mov', dst=kwr, src=zi)
    # why the supply budget refuses (live check of the leader-village press): `sdm` = the nearest leader village's distance to our land
    # (the leg the engine prices off our land), `ad` = the refused armies a free Supply Drop would carry at max supply (cap max supply -
    # SUP_RESERVE against the straight leg x SUP_U x VSUP_PATH; an upper bound: it needs a free drop and a target beyond the engine's reach)
    kad = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=kad, src=zi)
    ksd = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=ksd, src=b.const('f64', 100000))
    kdu = _uid('ksd')
    kbq, kbh = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=kbq, src=b.const('f64', 0))
    # the cheapest leader village the coalition's armies reach: its need (their side x BK_PRESS), posted as `spn` at the scan's end for the
    # base campaign's muster share (bkcamp/phase.py), 0 = none reachable. Computed for a village with an army of ours in reach even when
    # none is free, which is the case the campaign's claim creates (a pick needs a free army, so no target could post its need)
    kmn, kab = fb.reg(cx.t('f64')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=kmn, src=b.const('f64', 0))
    fb.op('Mov', dst=kab, src=zi)
    kmq = fb.reg(cx.t('f64'))

    def need_min():
        u = _uid('nmn')
        fb.op('Mul', dst=kmq, a=h, b=_ratio(fb, b, BK_PRESS))
        fb.op('JSLte', a=kmq, b=b.const('f64', 0), offset=u + 'nm')
        fb.op('JSLte', a=kmn, b=b.const('f64', 0), offset=u + 'sm')
        fb.op('JSGte', a=kmq, b=kmn, offset=u + 'nm')
        fb.label(u + 'sm')
        fb.op('Mov', dst=kmn, src=kmq)
        fb.label(u + 'nm')
    fb.op('Mov', dst=kbh, src=b.const('f64', 0))
    # Hegemony weight of the leader village (rules/vheg.py: special region, working Crafts Workshops), its divisor and the best one's (`hw`)
    vhw, vhd, best_hw = (fb.reg(cx.t('f64')) for _ in range(3))
    fb.op('Mov', dst=vhw, src=zero)
    fb.op('Mov', dst=best_hw, src=zero)
    b.loop_head('v')
    fb.op('JSGte', a=i, b=vn, offset='vdone')
    v = b.cast(b.call('hl.types.ArrayObj.getDyn', villages, i), 'ent.Structure')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=v, offset='v')
    fb.op('Mov', dst=ve, src=v)
    vo = b.call('ent.Entity.get_owner', ve)
    fb.op('JNull', reg=vo, offset='v')
    fb.op('JEq', a=vo, b=fac, offset='v')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', state, fac, vo), offset='v')
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', v), offset='v')
    # base-kill plan (level >= 1): the coalition presses the leader only (user: partner up; liberate a few of its
    # villages to keep it in check); its strength isn't a veto (the others share the load), softness still decides
    bkp = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=bkp, value=False)
    bkt = _bk_target(fb, b, cx, fac, 'bkp_d')
    fb.op('JNotEq', a=vo, b=bkt, offset='v')
    fb.op('Bool', dst=bkp, value=True)
    fb.op('Incr', dst=kn)
    fb.label('bkp_d')
    vsg = b.field(v, 'siege')
    fb.op('JNull', reg=vsg, offset='v')
    fb.op('JNotNull', reg=b.field(vsg, 'besiegingFaction'), offset='v')
    fb.op('JTrue', cond=b.call('ent.Structure.hasUWHeadquarters', v, fac), offset='v')
    fb.op('JFalse', cond=b.call('ent.Entity.canBeAttacked', ve, fac), offset='v')  # Devastated (pillaged) etc.
    fl = b.call('haxe.ds.ObjectMap.get', sfail, fb.dyn(ve))
    fb.op('JNull', reg=fl, offset='fresh')
    fb.op('SafeCast', dst=q, src=fl)
    fb.op('Sub', dst=q, a=t, b=q)
    fb.op('JSLt', a=q, b=b.const('f64', PRESS_RETRY), offset='v')
    fb.label('fresh')
    fb.op('Call2', dst=d, fun=land, arg0=fac, arg1=ve)
    fb.op('JSLte', a=d, b=front_r, offset='frok')
    # the leader's village needs no front: the reach test below (a spare army within BK_PRESS_R) decides (5-7 of 10
    # leader villages failed FRONT_R, match 2026-10-24 15:20)
    fb.op('JTrue', cond=bkp, offset='frok')
    fb.op('JAlways', offset='v')
    fb.label('frok')
    # never poke the stronger side, except an enclave of its between our regions (aimod_encl, rules/dmz.py: user,
    # Atreides 492k never pressed Harkonnen 756k, Harkonnen's Wal-po sat between Tuodalus and Aynnit): the local
    # softness test below still decides
    fb.op('JTrue', cond=bkp, offset='encok')
    fb.op('Call2', dst=ok, fun=helpers['encl'], arg0=fac, arg1=v)
    fb.op('JTrue', cond=ok, offset='encok')
    fb.op('Call2', dst=et, fun=fpow, arg0=vo, arg1=fac)
    fb.op('JSLt', a=T, b=et, offset='v')
    fb.label('encok')
    # our spare armies in reach (+ our cover) vs their side
    cover_at(m, ve, True, atk=True)
    fb.op('Mov', dst=dm, src=big)
    prr = fb.reg(cx.t('f64'))  # reach: PRESS_R, BK_PRESS_R for the leader's villages
    _press_reach(fb, b, cx, fac, ve, prr)
    fb.op('JFalse', cond=bkp, offset='krr_n')
    fb.op('Mov', dst=krr, src=prr)
    fb.label('krr_n')
    psd = fb.reg(cx.t('f64'))  # our land's distance to it: the launch's supply budget
    fb.op('Call2', dst=psd, fun=land, arg0=fac, arg1=ve)
    fb.op('JFalse', cond=bkp, offset=kdu + 'n')
    fb.op('JSGte', a=psd, b=ksd, offset=kdu + 'n')
    fb.op('Mov', dst=ksd, src=psd)
    fb.label(kdu + 'n')
    fb.op('Mov', dst=kab, src=kar)
    y = _army_loop(fb, b, my_armies, mlen, j, 'rc', 'rcdone')
    fb.op('JNotNull', reg=b.field(y, 'harvestComponent'), offset='rc')
    fb.op('Mov', dst=d, src=b.call('ent.Entity.getDistTo', y, ve))
    fb.op('JSGt', a=d, b=prr, offset='rc')
    fb.op('JFalse', cond=bkp, offset='kar_n')
    fb.op('Incr', dst=kar)
    fb.label('kar_n')
    _army_ready(fb, b, cx, helpers, y, ve, psd, orders, raidable, 'rc', 'kas', 'kah')
    fb.op('JFalse', cond=bkp, offset='kay_n')
    fb.op('Incr', dst=kay)
    fb.label('kay_n')
    fb.op('Call1', dst=p, fun=pw, arg0=y)
    fb.op('Add', dst=m, a=m, b=p)
    fb.op('JSGte', a=d, b=dm, offset='rc')
    fb.op('Mov', dst=dm, src=d)
    fb.op('JAlways', offset='rc')
    fb.label('kah')  # the live campaign holds it (`ah`)
    fb.op('JFalse', cond=bkp, offset='rc')
    fb.op('Incr', dst=kah)
    fb.op('JAlways', offset='rc')
    fb.label('kas')  # the supply budget refused it (the other gates are `ar` - `ay` - `as` - `ah`)
    fb.op('JFalse', cond=bkp, offset='rc')
    fb.op('Incr', dst=kas)
    fb.op('Mul', dst=q, a=psd, b=_ratio(fb, b, SUP_U * VSUP_PATH))
    fb.op('Mul', dst=p, a=b.call('ent.Army.get_maxSupply', y), b=_ratio(fb, b, SD_VAN_K))
    kdp = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=kdp, a=b.call('ent.Army.get_maxSupply', y), b=_ratio(fb, b, SUP_RESERVE))
    fb.op('JSLt', a=kdp, b=q, offset=kdu + 'a')
    fb.op('Incr', dst=kad)
    fb.label(kdu + 'a')
    fb.op('JSLt', a=p, b=q, offset='rc')
    fb.op('Incr', dst=kam)
    fb.op('JAlways', offset='rc')
    fb.label('rcdone')
    fb.op('JSLt', a=dm, b=big, offset='rcok')  # none of our spare armies in reach
    fb.op('JFalse', cond=bkp, offset='v')
    fb.op('JSLte', a=kar, b=kab, offset='kn_nr')  # an army of ours (held or not) in reach: this village's need counts for the base's share
    their_side(h, v)
    need_min()
    fb.label('kn_nr')
    fb.op('Incr', dst=kr)
    fb.op('JAlways', offset='v')
    fb.label('rcok')
    their_side(h, v)
    fb.op('JFalse', cond=bkp, offset='kn_nb')
    need_min()
    fb.label('kn_nb')
    fb.op('Call2', dst=tf, fun=terrain, arg0=fac, arg1=b.call('ent.Entity.get_zone', ve))
    fb.op('Mul', dst=q, a=m, b=tf)
    vs_yield(fb, b, cx, fac, t, vo, ve, 'v', own=q, their=h, gate=bkp)  # a strike member presses only V, unless its own power alone is sure (bkcamp/vstrike.py)
    # joint press (rules/joint.py): a leader village's power in reach goes on offer to the other plan members, and theirs
    # (pressing nothing or this village, fresh) counts here: the softness no longer rests on one member's armies
    fb.op('Mov', dst=jq, src=zero)
    jtot = fb.reg(cx.t('f64'))  # the coalition's posted power at this village, unweighted: every member reads the same sum
    fb.op('Mov', dst=jtot, src=zero)
    fb.op('JFalse', cond=bkp, offset='jn_x')
    joint_post(fb, b, cx, fac, ve, q, t)
    fb.op('Call3', dst=jq, fun=helpers['joint'], arg0=fac, arg1=ve, arg2=t_false)
    fb.op('SDiv', dst=jtot, a=jq, b=b.const('f64', JOINT_W))
    fb.op('Add', dst=jtot, a=jtot, b=q)  # own post + the others' (joint returns JOINT_W x their sum)
    fb.op('Add', dst=q, a=q, b=jq)
    fb.op('JSLte', a=jq, b=zero, offset='jn_x')
    fb.op('Incr', dst=kjn)
    fb.op('JSLte', a=jq, b=kjm, offset='jn_x')
    fb.op('Mov', dst=kjm, src=jq)
    fb.label('jn_x')
    # contact tension (AI-POLICY §5c step 2): softness PRESS -> ENTER as T goes 0 -> 1
    prx, tq = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Call2', dst=tq, fun=helpers['tension'], arg0=fac, arg1=ve)
    fb.op('Mul', dst=tq, a=tq, b=_ratio(fb, b, PRESS - ENTER))
    fb.op('Sub', dst=prx, a=press, b=tq)
    fb.op('JFalse', cond=bkp, offset='bkp_x')  # the leader's village: soft at BK_PRESS at most
    fb.op('JSLte', a=prx, b=_ratio(fb, b, BK_PRESS), offset='bkp_x')
    fb.op('Mov', dst=prx, src=_ratio(fb, b, BK_PRESS))
    fb.label('bkp_x')
    fb.op('Mul', dst=r, a=h, b=prx)
    fb.op('JFalse', cond=bkp, offset='kb_n')
    kq = fb.reg(cx.t('f64'))
    fb.op('JSLte', a=h, b=b.const('f64', 0), offset='kb_n')
    fb.op('SDiv', dst=kq, a=q, b=h)
    fb.op('JSLte', a=kq, b=kbr, offset='kb_n')
    fb.op('Mov', dst=kbr, src=kq)
    fb.op('Mov', dst=kbq, src=q)
    fb.op('Mov', dst=kbh, src=h)
    fb.label('kb_n')
    fb.op('JSGte', a=q, b=r, offset='softok')  # not soft: not worth the time
    fb.op('JFalse', cond=bkp, offset='v')
    fb.op('Incr', dst=ks)
    fb.op('JAlways', offset='v')
    fb.label('softok')
    # readiness (killplan 20261217-231522: Harkonnen pressed Tuo-Al'mah x4, each dropped 10 s later `weak`: the pick credited a partner's
    # POSTED power (jp 249702, t_false: a member pressing nothing counts) that never pressed, while raid launches on our READY armies
    # (`_launch_ready`, `raidsup`: m 79587, 1 of 13) + the members pressing this very village (t_true), against the same forecast side
    # at RAID_OWNED_FAR / terrain). A leader village out of Annex supply range can only be pressed through raid (Liberate), so it is
    # a target only when raid's whole-side test can pass: m + the pressing partners' credit >= h x RAID_OWNED_FAR / tf (raid's local
    # gate is stricter, so this only removes what raid certainly refuses). Otherwise it waits (count `wr`, no retry block) on the
    # ready armies (supply refill, life, the campaign's release) or on a partner starting a press on it, whose credit then counts
    fb.op('JFalse', cond=bkp, offset='rdy_ok')
    fb.op('JTrue', cond=b.call('logic.ai.AIMilitary.isInSupplyRange', 0, ve), offset='rdy_ok')
    rdq, rdn = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Call3', dst=rdq, fun=helpers['joint'], arg0=fac, arg1=ve, arg2=t_true)
    fb.op('Add', dst=rdq, a=rdq, b=m)
    fb.op('Mul', dst=rdn, a=h, b=_ratio(fb, b, RAID_OWNED_FAR))
    fb.op('SDiv', dst=rdn, a=rdn, b=tf)
    fb.op('JSGte', a=rdq, b=rdn, offset='rdy_ok')
    fb.op('Incr', dst=kwr)
    fb.op('JAlways', offset='v')
    fb.label('rdy_ok')
    # a village an ally presses or has power posted in reach of (jcn > 0) is in the shared set: it ranks before every other
    # village, in the order every member reads alike (the highest posted total first; the leader's village list order breaks a
    # tie), so members picking in one window converge; own nearest army / softness rank only outside the shared set
    fb.op('JFalse', cond=bkp, offset='jp_n')
    jcv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, JCN), fb.dyn(fac))
    fb.op('JNull', reg=jcv, offset='jp_n')
    jcc = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=jcc, src=jcv)
    fb.op('JSLte', a=jcc, b=zero, offset='jp_n')
    fb.op('Add', dst=dm, a=jtot, b=b.const('f64', 1))
    fb.op('SDiv', dst=dm, a=_ratio(fb, b, JOINT_PREF), b=dm)  # in (0, 1): under any distance
    fb.label('jp_n')
    # the leader's village that feeds its Hegemony most ranks first (rules/vheg.py: a special region's level, a working Crafts
    # Workshop's passive 8 / day: an Annex / Liberate ends them for the leader): its distance (or shared rank) / (1 + HEG_PREF x
    # weight). A function of the village's own state, so members reading alike still converge; the gates above are unchanged
    fb.op('Mov', dst=vhw, src=zero)
    fb.op('JFalse', cond=bkp, offset='hw_n')
    fb.op('Call1', dst=vhw, fun=helpers['vheg'], arg0=v)
    fb.op('Mul', dst=vhd, a=vhw, b=_ratio(fb, b, HEG_PREF))
    fb.op('Add', dst=vhd, a=vhd, b=b.const('f64', 1))
    fb.op('SDiv', dst=dm, a=dm, b=vhd)
    fb.label('hw_n')
    # DMZ (rules/dmz.py): a border village of an at-war neighbour holding >= DMZ_WAR of them ranks first
    fb.op('Call2', dst=ok, fun=helpers['dmzv'], arg0=fac, arg1=v)
    fb.op('JFalse', cond=ok, offset='nodmz')
    fb.op('Mul', dst=dm, a=dm, b=_ratio(fb, b, DMZ_PREF))
    fb.label('nodmz')
    fb.op('JSGte', a=dm, b=best_d, offset='v')
    for dst, src in ((best, v), (best_f, vo), (best_d, dm), (best_h, h), (best_m, m), (bj, jq), (best_hw, vhw)):
        fb.op('Mov', dst=dst, src=src)
    fb.op('JAlways', offset='v')
    fb.label('vdone')
    # the scan's cheapest reachable leader village: the need the base campaign leaves its pool for (a held target posts its own below)
    fb.op('JSLte', a=kmn, b=b.const('f64', 0), offset='kmn_no')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'spn'), fb.dyn(fac), fb.dyn(kmn))
    fb.op('JAlways', offset='kmn_d')
    fb.label('kmn_no')
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, 'spn'), fb.dyn(fac))
    fb.label('kmn_d')
    fb.op('JSLte', a=kn, b=zi, offset='kb_nolog')
    _throttle(fb, b, cx, 'bkpress', fac, 60, 'kb_nolog')
    _log_ev(fb, b, cx, helpers, 'bkpress', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('n', fb.dyn(kn)), ('front', fb.dyn(kf)),
                                            ('reach', fb.dyn(kr)), ('soft', fb.dyn(ks)), ('best%', kbr), ('rr', krr), ('S', S),
                                            ('jn', fb.dyn(kjn)), ('jp', kjm), ('ar', fb.dyn(kar)),
                                            ('ay', fb.dyn(kay)), ('as', fb.dyn(kas)), ('am', fb.dyn(kam)), ('ad', fb.dyn(kad)), ('sdm', ksd), ('ah', fb.dyn(kah)), ('wr', fb.dyn(kwr)), ('bq', kbq), ('bh', kbh), ('hw', best_hw)])
    fb.label('kb_nolog')
    fb.op('JNull', reg=best, offset='nopress')
    # mode: annex if in supply range, Annex available and affordable; else pillage if available; else skip it
    fb.op('Mov', dst=ve, src=best)
    fb.op('Bool', dst=annex, value=False)
    fb.op('JFalse', cond=b.call('logic.ai.AIMilitary.isInSupplyRange', 0, ve), offset='trypil')
    # a DMZ village outside our side (aimod_dmzin false) is liberated, not annexed (user): `raid` liberates it below
    fb.op('Call2', dst=ok, fun=helpers['dmzv'], arg0=fac, arg1=best)
    fb.op('JFalse', cond=ok, offset='dmzann')
    fb.op('Call2', dst=ok, fun=helpers['dmzin'], arg0=fac, arg1=best)
    fb.op('JFalse', cond=ok, offset='trypil')
    fb.label('dmzann')
    _has_action(fb, b, cx, best, fac, 'Annex', 'annexok', 'trypil')
    fb.label('annexok')
    cfn = cx.fn('ent.comp.SiegeComponent.getOccupationActionCost')
    carg = cx.code.types[cfn.type.value].definition.args[2].value
    cnull = fb.reg(carg)
    fb.op('Null', dst=cnull)
    costs = fb.reg(cx.code.types[cfn.type.value].definition.ret.value)
    fb.op('Call4', dst=costs, fun=cfn.findex.value, arg0=b.field(best, 'siege'), arg1=fb.string('Annex'),
          arg2=cnull, arg3=fac)
    hfn = cx.fn('logic.ai.AIController.hasResources')
    hnull = fb.reg(cx.code.types[hfn.type.value].definition.args[2].value)
    fb.op('Null', dst=hnull)
    fb.op('Call3', dst=ok, fun=hfn.findex.value, arg0=ctrl, arg1=costs, arg2=hnull)
    fb.op('JFalse', cond=ok, offset='trypil')
    fb.op('Bool', dst=annex, value=True)
    fb.op('JAlways', offset='setpress')
    fb.label('trypil')
    # never pillage a village on an uncontested deep-desert ring we are closing (aimod_ddclean: Devastated = no Annex)
    pz = b.call('ent.Entity.get_zone', ve)
    fb.op('JNull', reg=pz, offset='pring')
    prc = fb.reg(cx.t('bool'))
    fb.op('Call2', dst=prc, fun=helpers['ddclean'], arg0=fac, arg1=pz)
    fb.op('JTrue', cond=prc, offset='nomode')
    fb.label('pring')
    # ... nor one of our next Annex choices (map `akeep`, rules/raid.py annex-keep) we just can't pay yet: a pillage
    # doubles our cost there, a liberation makes it untargetable for 20 days; vanilla annexes it once affordable
    akt = b.call('haxe.ds.ObjectMap.get', _fac_map(fb, b, cx, 'akeep', fac), fb.dyn(ve))
    fb.op('JNull', reg=akt, offset='pnokeep')
    akq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=akq, src=akt)
    fb.op('Sub', dst=akq, a=t, b=akq)
    fb.op('JSLt', a=akq, b=b.const('f64', AKEEP_T), offset='nomode')
    fb.label('pnokeep')
    # a DMZ village: `raid` liberates it (rules/dmz.py), so Liberate available is enough
    fb.op('Call2', dst=ok, fun=helpers['dmzv'], arg0=fac, arg1=best)
    fb.op('JFalse', cond=ok, offset='pmpil')
    _has_action(fb, b, cx, best, fac, 'Liberate', 'setpress', 'pmpil')
    fb.label('pmpil')
    # the base-kill leader's village out of Annex reach: Liberate (it leaves the leader's ControlledRegions / SpecialRegions level
    # and its workshop, REVERSING "How Hegemony is gained"), never Pillage (the village stays owned, its Crafts Workshop keeps
    # accruing, and the Devastation blocks our partners' Annex / Liberate 20 days: killplan 20261217-231522, Harkonnen pressed
    # Tuo-Al'mah in `mode pillage` x4, g3860-4370). No Liberate available or payable: no press (`nomode`, look elsewhere)
    pldr = _bk_target(fb, b, cx, fac, 'pmplp')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', ve), b=pldr, offset='pmplp')
    _has_action(fb, b, cx, best, fac, 'Liberate', 'pmlib', 'nomode')
    fb.label('pmlib')
    cfl = cx.fn('ent.comp.SiegeComponent.getOccupationActionCost')
    lcn_ = fb.reg(cx.code.types[cfl.type.value].definition.args[2].value)
    fb.op('Null', dst=lcn_)
    lcs_ = fb.reg(cx.code.types[cfl.type.value].definition.ret.value)
    fb.op('Call4', dst=lcs_, fun=cfl.findex.value, arg0=b.field(best, 'siege'), arg1=fb.string('Liberate'),
          arg2=lcn_, arg3=fac)
    hfl = cx.fn('logic.ai.AIController.hasResources')
    lhn_ = fb.reg(cx.code.types[hfl.type.value].definition.args[2].value)
    fb.op('Null', dst=lhn_)
    fb.op('Call3', dst=ok, fun=hfl.findex.value, arg0=ctrl, arg1=lcs_, arg2=lhn_)
    fb.op('JFalse', cond=ok, offset='nomode')
    fb.op('JAlways', offset='setpress')
    fb.label('pmplp')
    _has_action(fb, b, cx, best, fac, 'Pillage', 'setpress', 'nomode')
    fb.label('nomode')
    b.call('haxe.ds.ObjectMap.set', sfail, fb.dyn(ve), fb.dyn(t))  # can't act on it: look elsewhere next scan
    fb.op('JAlways', offset='nopress')
    fb.label('setpress')
    b.call('haxe.ds.ObjectMap.set', spv, fb.dyn(fac), fb.dyn(best))
    b.call('haxe.ds.ObjectMap.set', spf, fb.dyn(fac), fb.dyn(best_f))
    b.call('haxe.ds.ObjectMap.set', spa, fb.dyn(fac), fb.dyn(annex))
    b.call('haxe.ds.ObjectMap.set', spt, fb.dyn(fac), fb.dyn(t))
    fb.op('Mov', dst=tgt, src=best)
    fb.op('Mov', dst=hold, src=best_h)
    fb.op('Mov', dst=reach, src=best_m)
    fb.op('Mov', dst=jpw, src=bj)

    # pressing: the force this target needs, posted for the base campaign's muster share (map `spn`, bkcamp/phase.py: the villages' share
    # of the pool is this, the base gets the rest up to its go bar). Their side x BK_PRESS, the leader's soft ratio; every press pass
    fb.label('pressing')
    spnr = fb.reg(cx.t('f64'))
    fb.op('Mul', dst=spnr, a=hold, b=_ratio(fb, b, BK_PRESS))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'spn'), fb.dyn(fac), fb.dyn(spnr))
    # pressing: annex mode lifts the Annexation gauge so vanilla tries the (score-boosted) village now
    fb.op('JFalse', cond=annex, offset='log')
    gauges = b.cast(fb.get(0, 'gauges'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=gauges, offset='log')
    gn = b.field(gauges, 'length')
    annexation = fb.dyn(fb.string('Annexation'))
    fire = b.const('f64', GAUGE_FIRE)
    gk = fb.reg(cx.t('String'))
    fb.op('Mov', dst=j, src=zi)
    b.loop_head('gl')
    fb.op('JSGte', a=j, b=gn, offset='log')
    g = b.call('hl.types.ArrayObj.getDyn', gauges, j)
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=g, offset='gl')
    fb.op('DynGet', dst=gk, obj=g, field=cx.s('kind'))
    fb.op('JNull', reg=gk, offset='gl')
    fb.op('JNotEq', a=b.call('String.__compare', gk, annexation), b=zi, offset='gl')
    fb.op('DynGet', dst=q, obj=g, field=cx.s('value'))
    fb.op('JSGte', a=q, b=fire, offset='log')
    fb.op('DynSet', obj=g, field=cx.s('value'), src=fire)
    fb.op('JAlways', offset='log')

    # 1 defend / 2 hold / 6 recover / 4 expand / 5 harass: no press
    fb.label('nopress')
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', spv, fb.dyn(fac)), offset='noclear')
    clear_press()  # defend ends a press (its siege runs on under vanilla and the fight retreat)
    fb.label('noclear')
    fb.op('JSLte', a=post, b=b.const('i32', 2), offset='log')
    fb.op('JEq', a=post, b=b.const('i32', RECOVER_POST), offset='log')
    # expand if vanilla has neutral Annex candidates, else harass
    aargs = b.call('$HAI.getDefaultStructureArgs', fb.string('Annex'))
    fb.op('SetField', obj=aargs, field=cx.field(fb.regs[aargs], 'allowEnemy'), src=t_false)
    ann = _new_array(fb, b, cx)
    # vanilla's Annex reach (map `ascan`, annex-reach below): expand iff vanilla's Annex has a candidate
    ascan = _global_map(fb, b, cx, 'ascan')
    b.call('haxe.ds.ObjectMap.set', ascan, fb.dyn(fac), fb.dyn(b.field(_state(fb, b, cx), 'time')))
    b.call('logic.ai.$AIMilitary.getSiegeableVillages', ann, fb.string('Annex'), fac, aargs)
    asnul = fb.reg(cx.t('dyn'))
    fb.op('Null', dst=asnul)
    b.call('haxe.ds.ObjectMap.set', ascan, fb.dyn(fac), asnul)
    fb.op('Mov', dst=post, src=b.const('i32', 4))
    fb.op('JSGt', a=b.field(ann, 'length'), b=zi, offset='log')
    fb.op('Mov', dst=post, src=b.const('i32', 5))

    # log on a posture / target change, else at most every STRAT_LOG s
    fb.label('log')
    lp = b.call('haxe.ds.ObjectMap.get', spost, fb.dyn(fac))
    fb.op('JNull', reg=lp, offset='changed')
    lpi = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=lpi, src=lp)
    fb.op('JNotEq', a=lpi, b=post, offset='changed')
    fb.op('JNotEq', a=b.call('haxe.ds.ObjectMap.get', stgt, fb.dyn(fac)), b=fb.dyn(tgt), offset='changed')
    _throttle(fb, b, cx, 'stratx', fac, STRAT_LOG, 'end')
    fb.op('JAlways', offset='emit')
    fb.label('changed')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'stratx'), fb.dyn(fac), fb.dyn(t))
    fb.label('emit')
    b.call('haxe.ds.ObjectMap.set', spost, fb.dyn(fac), fb.dyn(post))
    b.call('haxe.ds.ObjectMap.set', stgt, fb.dyn(fac), fb.dyn(tgt))
    # per at-war faction: our diplomatic wish toward it (desiredStatus) and its army power
    war = _new_array(fb, b, cx)
    facs = b.cast(fb.get(state, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=facs, offset='wdone')
    fnn = b.field(facs, 'length')
    dip = b.field(ctrl, 'diplomacy')
    ds = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=j, src=zi)
    b.loop_head('wf')
    fb.op('JSGte', a=j, b=fnn, offset='wdone')
    ef = b.cast(b.call('hl.types.ArrayObj.getDyn', facs, j), 'ent.Faction')
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=ef, offset='wf')
    fb.op('JEq', a=ef, b=fac, offset='wf')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', state, fac, ef), offset='wf')
    fb.op('Int', dst=ds, ptr=cx.code.add_i32(-1).value)
    gd = fb.try_()  # desiredStatus lookup throws for a faction the diplomacy module doesn't track
    fb.op('JNull', reg=dip, offset='nods')
    fb.op('Mov', dst=ds, src=b.call('logic.ai.Diplomacy.getTargetStatus', dip, ef))
    fb.label('nods')
    fb.end_try(gd)
    fb.op('Call2', dst=et, fun=fpow, arg0=ef, arg1=fac)
    wd = fb.reg(cx.t('dynobj'))
    fb.op('New', dst=wd)
    b.put(wd, 'f', fb.get(ef, 'kind'))
    b.put(wd, 'ds', ds)
    b.put(wd, 'pw', b.to_int(et))
    b.call('hl.types.ArrayObj.push', war, fb.dyn(wd))
    fb.op('JAlways', offset='wf')
    fb.label('wdone')
    ps = fb.reg(cx.t('String'))
    for n, name in enumerate(POSTURES):
        if not name:
            continue
        lbl = f'pn{n}'
        fb.op('JNotEq', a=post, b=b.const('i32', n), offset=lbl)
        fb.op('Mov', dst=ps, src=fb.string(name))
        fb.label(lbl)
    mode = fb.reg(cx.t('String'))
    fb.op('Mov', dst=mode, src=fb.string('-'))
    fb.op('JNull', reg=tgt, offset='mset')
    fb.op('Mov', dst=mode, src=fb.string('pillage'))
    fb.op('JFalse', cond=annex, offset='mset')
    fb.op('Mov', dst=mode, src=fb.string('annex'))
    fb.label('mset')
    shw = fb.reg(cx.t('f64'))  # the Hegemony weight of the target village (rules/vheg.py)
    fb.op('Mov', dst=shw, src=zero)
    fb.op('JNull', reg=tgt, offset='shw_n')
    fb.op('Call1', dst=shw, fun=helpers['vheg'], arg0=b.cast(tgt, 'ent.Structure'))
    fb.label('shw_n')
    _log_ev(fb, b, cx, helpers, 'strat', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('post', ps), ('S', S), ('need', need), ('cv', cvc),
                                          ('T', T), ('tgt', tgt), ('mode', mode), ('hold', hold),
                                          ('reach', reach), ('jp', jpw), ('war', war), ('hw', shw)])
    fb.label('end')
    _crumb_end(fb, b, cx, 'strat')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()



def strat_levers(cx, new_ids):
    """Vanilla gates opened for the pressed faction only (policy §5b levers):
    - `Diplomacy.getTargetStatus` in getSiegeableVillages -> >= 1 for the pressed village's owner (vanilla lists an
      enemy's villages only for its daily diplomatic target); also for an at-war owner one of whose villages is our
      contact partner at tension >= TEN_GATE (the target scores keep only such partner villages of it);
    - `isInSupplyRange` in getSiegeableVillages -> + FAR_ZONES zones for a faction without Annex distance cost, + RAID_ZONES
      during raid's own pillage scan (`rscan`); for an at-war owner with the DMZ on (rules/dmz.py cache `dmz`);
    - `get_aggressiveness` in tryAnnexation -> GAUGE_FIRE-scale max (100) while pressing in annex mode (enemy
      villages need aggressiveness >= 50).
    The target scores (siege.build_scoring) then keep only the pressed village among that faction's."""
    report = {}
    # desiredStatus gate
    orig = cx.fn('logic.ai.Diplomacy.getTargetStatus')
    args = [a.value for a in cx.code.types[orig.type.value].definition.args]
    fb = FB(cx, args, cx.t('i32'), fun_type=orig.type.value)
    b = B(fb)
    res = fb.reg(cx.t('i32'))
    fb.op('Call2', dst=res, fun=orig.findex.value, arg0=0, arg1=1)
    guard = fb.try_()
    fb.op('JSGte', a=res, b=b.const('i32', 1), offset='end')
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    owner = b.call('logic.ai.AIModule.get_aiOwner', 0)
    fb.op('JNull', reg=owner, offset='end')
    fb.op('JEq', a=owner, b=1, offset='end')  # our own villages: vanilla's answer (areAtWar(us, us) logs a warning)
    # raid's own pillage scan (rules/raid.py, map `rscan` = the game time it started): every at-war owner
    rs = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rscan'), fb.dyn(owner))
    fb.op('JNull', reg=rs, offset='press')
    rt = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=rt, src=rs)
    state = _state(fb, b, cx)
    fb.op('JNotEq', a=rt, b=b.field(state, 'time'), offset='press')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', state, owner, 1), offset='press')
    fb.op('JAlways', offset='lift')
    fb.label('press')
    # base-kill plan (rules/bkill.py, level >= 1): the leader's villages are listed when we're at war with it
    bkt = _bk_target(fb, b, cx, 1, 'bk_no')  # OUR target (its own victory decision), not the owner's: no read of another AI's plan
    fb.op('JNotEq', a=bkt, b=owner, offset='bk_no')
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', _state(fb, b, cx), owner, 1), offset='lift')
    fb.label('bk_no')
    pf = b.as_a(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'spf'), fb.dyn(owner)), 'ent.Faction', 'dmzg')
    fb.op('JEq', a=pf, b=1, offset='lift')
    # DMZ on against this at-war owner (rules/dmz.py: it holds >= DMZ_WAR regions next to ours): listed, so vanilla
    # can annex / liberate its border villages (the target scores keep only those and drop them from Pillage)
    fb.label('dmzg')
    from rules.dmz import _pair_map
    dcv = b.call('haxe.ds.ObjectMap.get', _pair_map(fb, b, cx, 'dmz', owner), fb.dyn(1))
    fb.op('JNull', reg=dcv, offset='tens')
    dcn = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=dcn, src=dcv)
    fb.op('JSLt', a=dcn, b=b.const('i32', DMZ_WAR), offset='tens')
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', _state(fb, b, cx), owner, 1), offset='lift')
    # contact tension at the cap (rules/tension.py, AI-POLICY §5c): one of our villages rubs a village of this at-war
    # owner at T >= TEN_GATE: its villages are listed; the target scores keep only the partner ones (annex.py)
    fb.label('tens')
    st2 = _state(fb, b, cx)
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st2, owner, 1), offset='end')
    tenw, tenv = _global_map(fb, b, cx, 'tenw'), _global_map(fb, b, cx, 'tenv')
    mine = b.cast(fb.get(owner, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=mine, offset='end')
    ti = fb.reg(cx.t('i32'))
    tq = fb.reg(cx.t('f64'))
    twe = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ti, src=b.const('i32', 0))
    b.loop_head('tl')
    fb.op('JSGte', a=ti, b=b.field(mine, 'length'), offset='end')
    tsv = b.call('hl.types.ArrayObj.getDyn', mine, ti)
    fb.op('Incr', dst=ti)
    fb.op('JNull', reg=tsv, offset='tl')
    tw = b.call('haxe.ds.ObjectMap.get', tenw, tsv)
    fb.op('JNull', reg=tw, offset='tl')
    fb.op('Mov', dst=twe, src=b.cast(tw, 'ent.Entity'))
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', twe), b=1, offset='tl')
    tvv = b.call('haxe.ds.ObjectMap.get', tenv, tsv)
    fb.op('JNull', reg=tvv, offset='tl')
    fb.op('SafeCast', dst=tq, src=tvv)
    fb.op('JSLt', a=tq, b=_ratio(fb, b, TEN_GATE), offset='tl')
    fb.label('lift')
    fb.op('Int', dst=res, ptr=cx.code.add_i32(1).value)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    report['press-target'] = _redirect(cx, 'logic.ai.Diplomacy.getTargetStatus',
                                       ['logic.ai.$AIMilitary.getSiegeableVillages'], w, new_ids, 0, ('@ai',))
    # supply range of siege targets: vanilla lists villages within maxSupplyDistZones of our territory, 1 zone in
    # practice (+1 per AI_SupplyEstimation_MaxDistance_BonusesCount 3 / 5 / 15 reached by Recycling Vats + Spectral
    # Imaging, at most 2). A faction whose Annex cost doesn't grow with distance (attribute 952
    # Outpost_DistanceCost_MRatio <= 0: Smugglers) gets FAR_ZONES more: far villages cost them the same (Smugglers
    # saw 1-8 candidates all match and annexed 8 villages in 69 min). Vanilla's -10 / zone score keeps near ones first
    orig = cx.fn('logic.ai.AIMilitary.isInSupplyRange')
    args = [a.value for a in cx.code.types[orig.type.value].definition.args]
    fb = FB(cx, args, cx.t('bool'), fun_type=orig.type.value)
    b = B(fb)
    res = fb.reg(cx.t('bool'))  # reg-rebind: a separate builder function with its own fb
    fb.op('Call2', dst=res, fun=orig.findex.value, arg0=0, arg1=1)
    guard = fb.try_()
    fb.op('JTrue', cond=res, offset='end')
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    owner = b.call('logic.ai.AIModule.get_aiOwner', 0)
    fb.op('JNull', reg=owner, offset='end')
    gav = cx.fn('ent.Object.getAtbVal')
    gat = [a.value for a in cx.code.types[gav.type.value].definition.args]
    gobj, gref, gfac = fb.reg(gat[0]), fb.reg(gat[2]), fb.reg(gat[3])
    fb.op('Mov', dst=gobj, src=owner)
    fb.op('Null', dst=gref)
    fb.op('Null', dst=gfac)
    dcr = fb.reg(cx.t('f64'))
    fb.op('Call4', dst=dcr, fun=gav.findex.value, arg0=gobj, arg1=b.const('i32', DIST_COST_ATB), arg2=gref, arg3=gfac)
    # extra zones: FAR_ZONES without Annex distance cost; + RAID_ZONES during raid's own pillage scan (map `rscan`,
    # set around that one call): Smugglers raided the same 5 neutral villages in reach and sat 8-11 min between
    # waves while they were Devastated (no candidate, no row); the raid's supply budget, relief and home tests still
    # judge the farther ones
    ext = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=ext, src=b.const('i32', 0))
    fb.op('JSGt', a=dcr, b=b.const('f64', 0), offset='nofar')
    fb.op('Mov', dst=ext, src=b.const('i32', FAR_ZONES))
    fb.label('nofar')
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rscan'), fb.dyn(owner)), offset='noraid')
    fb.op('Add', dst=ext, a=ext, b=b.const('i32', RAID_ZONES))
    fb.label('noraid')
    # the plan leader's counted slot villages at its HS_HEG Hegemony are in reach of a member's Annex / Pillage scan whatever their distance
    # (rules/hegsrc.py: Marnit of killplan 100309 sat 170 from the leader's land and in no member's list for 170 days)
    from rules.hegsrc import source_reach  # lazy: hegsrc imports the chain that imports strat
    source_reach(fb, b, cx, owner, 1, 'hs_no')
    fb.op('Bool', dst=res, value=True)
    fb.op('JAlways', offset='end')
    fb.label('hs_no')
    # vanilla's Annex scan (map `ascan` faction -> the game time of the call, set by the getSiegeableVillages wrapper
    # below; stale next frame): + ANNEX_ZONES for every faction (1-2 candidates per pick gave the Annex value nothing
    # to choose; far ones still pay vanilla's per-zone score, the cost ratio and compactness)
    fb.op('JSLte', a=dcr, b=b.const('f64', 0), offset='noann')  # no distance cost: FAR_ZONES already (not both)
    asv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'ascan'), fb.dyn(owner))
    fb.op('JNull', reg=asv, offset='noann')
    asq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=asq, src=asv)
    fb.op('JNotEq', a=asq, b=b.field(_state(fb, b, cx), 'time'), offset='noann')
    fb.op('Add', dst=ext, a=ext, b=b.const('i32', ANNEX_ZONES))
    fb.label('noann')
    # a free Supply Drop (rules/sdrop.py map `sdfree`, refreshed every SD_CHECK s while held and unlocked): + SD_ZONES
    # for every siege kind, in military target scans only (vanilla's pickers: `mscan` / Annex `ascan` == now; raid's
    # own scan: `rscan`); the first far order locks it (sdrop-trip) and the reach shrinks back
    now_t = b.field(_state(fb, b, cx), 'time')
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rscan'), fb.dyn(owner)), offset='sdmil')
    # denial reading (bkstate `denial_need`: our foothold capture is bound by Authority, the base is out of our reach): the
    # drop's reach goes to raid.py's scan (the leader's villages; `rscan` above) and the campaign, not to vanilla's Annex /
    # Pillage pickers, whose far trips went to neutral villages (killplan 132825: `sdrop lock sa` Annex / Pillage)
    bks.denial_need(fb, b, cx, owner, 'sd_nd')
    fb.op('JAlways', offset='nosd')
    fb.label('sd_nd')
    for mp in ('mscan', 'ascan'):
        mv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, mp), fb.dyn(owner))
        nx = mp + '_no'
        fb.op('JNull', reg=mv, offset=nx)
        mq = fb.reg(cx.t('f64'))
        fb.op('SafeCast', dst=mq, src=mv)
        fb.op('JEq', a=mq, b=now_t, offset='sdmil')
        fb.label(nx)
    fb.op('JAlways', offset='nosd')
    fb.label('sdmil')
    sdv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'sdfree'), fb.dyn(owner))
    fb.op('JNull', reg=sdv, offset='nosd')
    sdq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=sdq, src=sdv)
    fb.op('Sub', dst=sdq, a=b.field(_state(fb, b, cx), 'time'), b=sdq)
    fb.op('JSGt', a=sdq, b=b.const('f64', SD_FRESH), offset='nosd')
    fb.op('Add', dst=ext, a=ext, b=b.const('i32', SD_ZONES))
    fb.label('nosd')
    # a worm ride available (rules/ride.py map `wfree`: a thumper no order has claimed): + RIDE_ZONES, the same military
    # scans as the drop (user: Fremen reach farther by worm); the ride covers RIDE_LEG of the trip at no supply and
    # vanilla's worm plan has no supply check. Stacks with the drop (the ride gets there, the drop keeps it there)
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rscan'), fb.dyn(owner)), offset='wrmil')
    for mp in ('mscan', 'ascan'):
        mv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, mp), fb.dyn(owner))
        nx = mp + '_wno'
        fb.op('JNull', reg=mv, offset=nx)
        mq = fb.reg(cx.t('f64'))
        fb.op('SafeCast', dst=mq, src=mv)
        fb.op('JEq', a=mq, b=now_t, offset='wrmil')
        fb.label(nx)
    fb.op('JAlways', offset='nowr')
    fb.label('wrmil')
    _ride_free(fb, b, cx, owner, now_t, 'nowr')
    fb.op('Add', dst=ext, a=ext, b=b.const('i32', RIDE_ZONES))
    fb.label('nowr')
    # ring progress (Fremen / DeepDesert_Surounded_GainControl, Annex scan only): a village bordering an unowned deep
    # desert that one of our zones already borders is in reach. Vanilla counts the desert as foreign ground (zones to
    # our territory), but closing its ring makes it ours: the far side of a half-closed ring stayed out of the list
    # (user: reach doesn't account for the ring closure; Fremen's focus desert kept 3 neutral villages missing that
    # were never candidates, match 2026-10-04 20:2x, and Fremen expanded to Pel-anim instead)
    rzv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'ascan'), fb.dyn(owner))
    fb.op('JNull', reg=rzv, offset='rg_no')
    rzq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=rzq, src=rzv)
    fb.op('JNotEq', a=rzq, b=now_t, offset='rg_no')
    rkd = b.field(owner, 'kind')
    fb.op('JNull', reg=rkd, offset='rg_atb')
    fb.op('JEq', a=b.call('String.__compare', rkd, fb.dyn(fb.string('Fremen'))), b=b.const('i32', 0), offset='rg_go')
    fb.label('rg_atb')
    rhas = cx.fn('ent.Object.hasAttribute')
    rhat = [a_.value for a_ in cx.code.types[rhas.type.value].definition.args]
    robj, rref, rfac = fb.reg(rhat[0]), fb.reg(rhat[2]), fb.reg(rhat[3])
    fb.op('Mov', dst=robj, src=owner)
    fb.op('Null', dst=rref)
    fb.op('Null', dst=rfac)
    rhr = fb.reg(cx.t('bool'))
    fb.op('Call4', dst=rhr, fun=rhas.findex.value, arg0=robj, arg1=b.const('i32', DD_ATB), arg2=rref, arg3=rfac)
    fb.op('JFalse', cond=rhr, offset='rg_no')
    fb.label('rg_go')
    rz = b.call('ent.Entity.get_zone', 1)
    fb.op('JNull', reg=rz, offset='rg_no')
    rzn = b.field(rz, 'neighbors')
    fb.op('JNull', reg=rzn, offset='rg_no')
    ri, rj = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=ri, src=b.const('i32', 0))
    b.loop_head('rg_d')
    fb.op('JSGte', a=ri, b=b.field(rzn, 'length'), offset='rg_no')
    rdz = b.cast(b.call('hl.types.ArrayObj.getDyn', rzn, ri), 'ent.Zone')
    fb.op('Incr', dst=ri)
    fb.op('JNull', reg=rdz, offset='rg_d')
    fb.op('JFalse', cond=b.call('ent.Zone.isDeepDesert', rdz), offset='rg_d')
    fb.op('JNotNull', reg=b.field(rdz, 'owner'), offset='rg_d')
    rdn = b.field(rdz, 'neighbors')
    fb.op('JNull', reg=rdn, offset='rg_d')
    fb.op('Mov', dst=rj, src=b.const('i32', 0))
    b.loop_head('rg_e')
    fb.op('JSGte', a=rj, b=b.field(rdn, 'length'), offset='rg_d')
    rmz = b.cast(b.call('hl.types.ArrayObj.getDyn', rdn, rj), 'ent.Zone')
    fb.op('Incr', dst=rj)
    fb.op('JNull', reg=rmz, offset='rg_e')
    fb.op('JNotEq', a=b.field(rmz, 'owner'), b=owner, offset='rg_e')
    fb.op('Bool', dst=res, value=True)  # we already hold a village on this desert's ring
    fb.op('JAlways', offset='end')
    fb.label('rg_no')
    fb.op('JSLte', a=ext, b=b.const('i32', 0), offset='end')
    z = b.call('ent.Entity.get_zone', 1)
    fb.op('JNull', reg=z, offset='end')
    gd = cx.fn('ent.Zone.getDistanceToPlayerTerritory')
    gdt = [a.value for a in cx.code.types[gd.type.value].definition.args]
    pf2, tr = fb.reg(gdt[1]), fb.reg(gdt[2])
    fb.op('Mov', dst=pf2, src=owner)
    _box_true(fb, cx, tr)  # considerAirfields is Null<Bool>: box it (a raw Bool there threw in the trap)
    zd = fb.reg(cx.t('i32'))
    fb.op('Call3', dst=zd, fun=gd.findex.value, arg0=z, arg1=pf2, arg2=tr)
    mx = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=mx, src=b.field(0, 'maxSupplyDistZones'))
    fb.op('Add', dst=mx, a=mx, b=ext)
    fb.op('JSGt', a=zd, b=mx, offset='end')
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    report['far-annex'] = _redirect(cx, 'logic.ai.AIMilitary.isInSupplyRange',
                                    ['logic.ai.$AIMilitary.getSiegeableVillages'], w, new_ids, 0, ('@ai',))
    # Annex scan marker: vanilla's getSiegeableVillages(out, k, faction, args) calls with k "Annex" (target choice in
    # tryAction / forceAction, the gauge's target test in increaseGauges, peaceful annex) set map `ascan`
    # faction -> now around the call, read by the supply-range wrapper above
    orig = cx.fn('logic.ai.$AIMilitary.getSiegeableVillages')
    ft = cx.code.types[orig.type.value].definition
    args = [a.value for a in ft.args]
    fb = FB(cx, args, ft.ret.value, fun_type=orig.type.value)
    b = B(fb)
    res = fb.reg(ft.ret.value)  # reg-rebind: a separate builder function with its own fb
    g0 = fb.try_()
    fb.op('JNull', reg=1, offset='mk')
    fb.op('JNull', reg=2, offset='mk')
    # any siege kind from these callers: map `mscan` (a military target scan: the Supply Drop reach applies, not to
    # Underworld HQ placement or building scores, which call getSiegeableVillages too)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'mscan'), fb.dyn(2), fb.dyn(b.field(_state(fb, b, cx), 'time')))
    fb.op('JNotEq', a=b.call('String.__compare', 1, fb.dyn(fb.string('Annex'))), b=b.const('i32', 0), offset='mk')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'ascan'), fb.dyn(2), fb.dyn(b.field(_state(fb, b, cx), 'time')))
    fb.label('mk')
    fb.end_try(g0)
    fb.op('CallN', dst=res, fun=orig.findex.value, args=list(range(len(args))))
    g1 = fb.try_()
    fb.op('JNull', reg=2, offset='um')
    nd = fb.reg(cx.t('dyn'))
    fb.op('Null', dst=nd)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'ascan'), fb.dyn(2), nd)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'mscan'), fb.dyn(2), nd)
    fb.label('um')
    fb.end_try(g1)
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    tid = orig.findex.value
    nr = 0
    for caller, want in (('logic.ai.AIMilitary.tryAction', 1), ('logic.ai.AIMilitary.forceAction', 1),
                         ('logic.ai.AIMilitary.increaseGauges', 0),  # 0: any number (one per gauge kind)
                         ('logic.ai.ResourceManager.checkPeacefulAnnexation', 1)):
        sites = [op for op in cx.fn(caller).ops if op.op.startswith('Call') and op.df.get('fun') is not None
                 and op.df['fun'].value == tid]
        if (want and len(sites) != want) or not sites:
            raise ValueError(f'annex-reach: expected {want} getSiegeableVillages calls in {caller}, found {len(sites)}')
        for op in sites:
            gate_site(cx, op, w, new_ids, 2, ())  # rules/vgate.py
        nr += len(sites)
    report['annex-reach'] = nr
    # aggressiveness gate (tryAnnexation only)
    orig = cx.fn('logic.ai.AIMilitary.get_aggressiveness')
    fb = FB(cx, [cx.t('logic.ai.AIMilitary')], cx.t('f64'), fun_type=orig.type.value)
    b = B(fb)
    res = fb.reg(cx.t('f64'))  # reg-rebind: a separate builder function with its own fb
    fb.op('Call1', dst=res, fun=orig.findex.value, arg0=0)
    guard = fb.try_()
    fac = b.field(b.field(0, 'controller'), 'owner')
    fb.op('JNull', reg=fac, offset='end')
    pa = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'spa'), fb.dyn(fac))
    fb.op('JNull', reg=pa, offset='end')
    ab = fb.reg(cx.t('bool'))
    fb.op('SafeCast', dst=ab, src=pa)
    fb.op('JFalse', cond=ab, offset='end')
    fb.op('Mov', dst=res, src=b.const('f64', 100))
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    report['press-aggr'] = _redirect(cx, 'logic.ai.AIMilitary.get_aggressiveness',
                                     ['logic.ai.AIMilitary.tryAnnexation'], w, new_ids, 0, ('controller', 'owner'))
    return report
