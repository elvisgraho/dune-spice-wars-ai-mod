"""`aimod_cgwar(fac, x)`: what a war of faction `fac` with faction `x` is worth to it, read by the Diplomatic Congresses vote
(rules/ballotviews.py `_judge_congress`, docs/AI-POLICY.md "Diplomatic Congresses"). The vote's winner is forced into peace
with every player it is not at peace with (`Faction_ForceTruce`, docs/REVERSING.md), so a faction asks which of its own wars
a candidate's win would end and whether it wants them ended:

- +1 a war worth keeping: `x` is the leader our victory response targets (pair stance 1: `vtgt` or `vtg2` with `bkv >= 1`),
  or `x` is a racer (the public leader or in the late Hegemony band, rules/racewar.py) and we are not one (race pressure;
  only our own besieged main base unwinds it), or we hold a siege on `x` (pair map `psh`: one of our Military orders on a
  structure of `x` in Engage / Action, set by `aimod_pstance` while none of our structures is besieged), or our field army
  power (`fpow`) exceeds `x`'s, or our DMZ border trigger holds against a non-partner `x` (`dmzn >= DMZ_PEACE`, enclave
  `dmze > 0`, or `dmzn >= DMZ_PEACE - 1` with `dmzc > 0`) at `fpow(fac) >= DMZ_B(_FREMEN) x fpow(x)` (DMZ would re-declare
  at grace end);
- -1 a war we genuinely want ended: our own main base is besieged (`pbs` is a main base: survival overrides all), or `x`
  itself is besieging one of our villages (`pbs.siege.besiegingFaction == x`, when `x` is neither `ST_LEADER` nor a racer),
  or we are genuinely outmatched (`fpow(x) >= CG_OUTMATCH x fpow(fac)` and `fpow(x) > 0`) by a non-leader, non-racer,
  non-partner enemy without live DMZ border pressure;
- 0 not at war with `x` (or `x` is us, gone, or without a main base), OR an ephemeral / non-urgent war where peace earns no
  vote credit (active DMZ border pressure `dmz >= DMZ_WAR` / `dmzn >= DMZ_PEACE` / `dmze > 0`, racer-vs-racer without a
  besieged main base, a coalition partner war handled by `PK_TRUCE`, or an unbesieged even war).

The stance is called first, so `psh` / `pbs` are as fresh as this call. Public facts and our own state only: `x`'s plans are
never read."""
from rules.common import *  # noqa: F401,F403
from rules.pairs import _pair_map, ST_LEADER, ST_PARTNER
from rules.racewar import emit_racer

CG_OUTMATCH = ENTER  # ep >= this x mp (and ep > 0) for an unbesieged non-DMZ/non-racer/non-partner war to earn peace credit


def build_cg_war(cx, helpers, stance, fpow, new_ids):
    """Build `aimod_cgwar(fac, x) -> i32` (see the module doc) and publish it as helpers['cgwar']."""
    i32, f64 = cx.t('i32'), cx.t('f64')
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Faction')], i32)
    b = B(fb)
    res = fb.reg(i32)
    fb.op('Mov', dst=res, src=b.const('i32', 0))
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    fb.op('JEq', a=0, b=1, offset='end')
    st = _state(fb, b, cx)
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', 1), offset='end')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, 0, 1), offset='end')
    stc = fb.reg(i32)
    fb.op('Call2', dst=stc, fun=stance, arg0=0, arg1=1)  # also rewrites `psh` / `pbs` for this pair
    # A besieged main base is survival: peace overrides every strategic war. A besieged village only counts below (and only
    # when `x` itself is besieging it, never to relieve our leader / a racer).
    dfs = fb.reg(cx.t('ent.Structure'))
    fb.op('Null', dst=dfs)
    pbv = b.call('haxe.ds.ObjectMap.get', _pair_map(fb, b, cx, 'pbs', 0), fb.dyn(1))
    fb.op('JNull', reg=pbv, offset='npb')
    fb.op('Mov', dst=dfs, src=b.cast(pbv, 'ent.Structure'))
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', dfs), offset='unw')
    fb.label('npb')
    fb.op('JEq', a=stc, b=b.const('i32', ST_LEADER), offset='keep')
    # Track whether `x` is a racer: a trailer's war on a racer is kept regardless of power or village sieges; a racer vs
    # another racer never earns peace credit (-1) unless our main base is under siege (handled above).
    xrc = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=xrc, value=False)
    emit_racer(fb, b, cx, st, 1, 'xry')
    fb.op('JAlways', offset='xrd')
    fb.label('xry')
    fb.op('Bool', dst=xrc, value=True)
    emit_racer(fb, b, cx, st, 0, 'xrd')
    fb.op('JAlways', offset='keep')
    fb.label('xrd')
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _pair_map(fb, b, cx, 'psh', 0), fb.dyn(1)), offset='keep')
    # A besieged village saves only when `x` itself is besieging it (and `x` is not a racer).
    fb.op('JNull', reg=dfs, offset='nvsg')
    fb.op('JTrue', cond=xrc, offset='nvsg')
    vsg = b.field(dfs, 'siege')
    fb.op('JNull', reg=vsg, offset='nvsg')
    fb.op('JEq', a=b.field(vsg, 'besiegingFaction'), b=1, offset='unw')
    fb.label('nvsg')
    mp, ep = fb.reg(f64), fb.reg(f64)
    fb.op('Call2', dst=mp, fun=fpow, arg0=0, arg1=0)
    fb.op('Call2', dst=ep, fun=fpow, arg0=1, arg1=0)
    fb.op('JSGt', a=mp, b=ep, offset='keep')

    def _pair_i32(name, dst):
        u = _uid('pi')
        fb.op('Mov', dst=dst, src=b.const('i32', 0))
        pv = b.call('haxe.ds.ObjectMap.get', _pair_map(fb, b, cx, name, 0), fb.dyn(1))
        fb.op('JNull', reg=pv, offset=u)
        fb.op('SafeCast', dst=dst, src=pv)
        fb.label(u)

    # DMZ / border pressure (our own observation maps from rules/dmz.py): never credit ending a war that DMZ wants or will
    # promptly re-declare at PeaceGracePeriod end.
    fb.op('JEq', a=stc, b=b.const('i32', ST_PARTNER), offset='ndmz')
    dn, dc, de, dz = (fb.reg(i32) for _ in range(4))
    _pair_i32('dmzn', dn)
    _pair_i32('dmzc', dc)
    _pair_i32('dmze', de)
    _pair_i32('dmz', dz)
    fb.op('JSGte', a=dn, b=b.const('i32', DMZ_PEACE), offset='dmzt')
    fb.op('JSGt', a=de, b=b.const('i32', 0), offset='dmzt')
    fb.op('JSLt', a=dn, b=b.const('i32', DMZ_PEACE - 1), offset='dmzw')
    fb.op('JSLte', a=dc, b=b.const('i32', 0), offset='dmzw')
    fb.label('dmzt')
    dq = fb.reg(f64)
    fb.op('Mov', dst=dq, src=_ratio(fb, b, DMZ_B))
    fk = b.field(0, 'kind')
    fb.op('JNull', reg=fk, offset='dmzq')
    fb.op('JNotEq', a=b.call('String.__compare', fk, fb.dyn(fb.string('Fremen'))), b=b.const('i32', 0), offset='dmzq')
    fb.op('Mov', dst=dq, src=_ratio(fb, b, DMZ_B_FREMEN))
    fb.label('dmzq')
    fb.op('Mul', dst=dq, a=dq, b=ep)
    fb.op('JSGte', a=mp, b=dq, offset='keep')
    fb.op('JAlways', offset='end')  # border trigger stands: peace is ephemeral, no peace credit
    fb.label('dmzw')
    fb.op('JSGte', a=dz, b=b.const('i32', DMZ_WAR), offset='end')  # active border war: no peace credit
    fb.label('ndmz')
    # Suppress ephemeral / self-sabotaging peace credit: never reward relieving the other racer, a coalition partner (handled
    # directly by PK_TRUCE), or an unbesieged war that is roughly even / unseen (ep <= 0 or ep < CG_OUTMATCH x mp).
    fb.op('JTrue', cond=xrc, offset='end')
    fb.op('JEq', a=stc, b=b.const('i32', ST_PARTNER), offset='end')
    fb.op('JSLte', a=ep, b=b.const('f64', 0), offset='end')
    om = fb.reg(f64)
    fb.op('Mul', dst=om, a=mp, b=_ratio(fb, b, CG_OUTMATCH))
    fb.op('JSLt', a=ep, b=om, offset='end')
    fb.label('unw')
    fb.op('Mov', dst=res, src=b.const('i32', -1))
    fb.op('JAlways', offset='end')
    fb.label('keep')
    fb.op('Mov', dst=res, src=b.const('i32', 1))
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    fid = fb.build()
    new_ids.add(fid)
    helpers['cgwar'] = fid
    return fid
