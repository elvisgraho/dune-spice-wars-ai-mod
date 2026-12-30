"""Peaceful Annexation policy helpers shared by vanilla's gate, the siege fallback, the Hegemony forecast and Annex scoring.

Keeps faction holder checks (`_pannex_holder`), private affordability / reserve / distance policy (`_pannex_ok`,
including the `noreach` exception), and the engine ability call (`_pannex_call`) beside `rules/pannex.py` and
`rules/pannex_fallback.py`, separate from target eligibility (`rules/annex/eligibility.py`) and out of `rules/common.py`.
"""
from rules.common import _uid
from rules.council.obj import inf_reserve
from rules.thresholds import PANNEX_COST, PANNEX_HOPS, PANNEX_INF, PANNEX_MIN_VILLAGES, RES_INFLUENCE


def _pannex_ok(fb, b, cx, fac, s, no, why=None, noreach=False):
    """Jump to `no` unless fac may spend PeacefullyAnnex on structure s (pannex fallback and vanilla's
    checkPeacefulAnnexation, rules/pannex.py): we own >= PANNEX_MIN_VILLAGES villages, hold >= PANNEX_INF Influence
    PLUS the council reserve (rules/councilobj.py `inf_reserve`: the Annex spends Influence the council objective needs)
    and s's zone lies >= PANNEX_HOPS zones from our main base (no main base: any distance). `why` (a String register):
    set to the failed test before the jump ('vil' villages, 'inf' Influence + reserve, 'zone' no zone, 'hop' hops).
    `noreach`: no army of ours reaches s (annex/pannexreach.py), so the ability is the only capture and the opening's
    "idle armies annex for free" premise of the village count and of the PANNEX_INF margin is false: no village count
    test, and the floor is reserve + the ability's own price PANNEX_COST (govopen 073058: Atreides at Authority 500
    for g540-1080 with 11-12 candidates dropped `areach` `pa` vil, then inf; 9 idle armies, max supply 110-135 against
    327-675 away)."""
    stubs = {}

    def fail(code):
        if why is None:
            return no
        return stubs.setdefault(code, _uid('pk' + code))

    if not noreach:
        fb.op('JSLt', a=b.field(b.call('ent.Faction.getVillages', fac), 'length'), b=b.const('i32', PANNEX_MIN_VILLAGES),
              offset=fail('vil'))
    inf = fb.reg(cx.t('f64'))
    fb.op('Call2', dst=inf, fun=cx.fn('ent.Faction.getResource').findex.value, arg0=fac,
          arg1=b.const('i32', RES_INFLUENCE))
    rsv = inf_reserve(fb, b, cx, fac, fb.reg(cx.t('f64')))
    fb.op('Add', dst=rsv, a=rsv, b=b.const('f64', PANNEX_COST if noreach else PANNEX_INF))
    fb.op('JSLt', a=inf, b=rsv, offset=fail('inf'))
    z = b.call('ent.Entity.get_zone', s)
    fb.op('JNull', reg=z, offset=fail('zone'))
    gdb = cx.fn('ent.Zone.getDistanceToPlayerBase')
    gnull = fb.reg(cx.code.types[gdb.type.value].definition.args[2].value)
    fb.op('Null', dst=gnull)
    hops = fb.reg(cx.t('i32'))
    fb.op('Call3', dst=hops, fun=gdb.findex.value, arg0=z, arg1=fac, arg2=gnull)
    fb.op('JSLt', a=hops, b=b.const('i32', PANNEX_HOPS), offset=fail('hop'))
    if stubs:
        ok = _uid('pkok')
        fb.op('JAlways', offset=ok)
        for code, lbl in stubs.items():
            fb.label(lbl)
            fb.op('Mov', dst=why, src=fb.string(code))
            fb.op('JAlways', offset=no)
        fb.label(ok)


def _pannex_holder(fb, b, cx, fac, no):
    """Jump to `no` unless faction register `fac` may hold PeacefullyAnnex: the engine's own test
    `AbilityManager.isAbilityForFaction(Data.ability.byId.get('PeacefullyAnnex'), fac)` (the ability's props
    `onlyForFactions` / `notForFactions` against `fac.kind`; vanilla: Atreides only; checkDisplayable answers `Invalid` to
    everyone else). Read from the data at run time, so a modded faction that gets the ability is probed, one that does
    not is skipped. A missing ability row counts as no holder."""
    data = fb.reg(cx.t('$Data'))
    fb.op('GetGlobal', dst=data, **{'global': cx.global_of('$Data')})
    inf = b.call('haxe.ds.StringMap.get', b.field(b.field(data, 'ability'), 'byId'), fb.string('PeacefullyAnnex'))
    fb.op('JNull', reg=inf, offset=no)
    fb.op('JFalse', cond=b.call('logic.faction.$AbilityManager.isAbilityForFaction', inf, fac), offset=no)


def _pannex_call(fb, b, cx, pabm, st, use=False):
    """EReason register: `AbilityManager.checkUseAbilityOn` (Success is enum index 1; the other constructs are the refusal)
    or, `use`, `useAbilityOn` of 'PeacefullyAnnex' on ent.Structure register `st` (args {src: DisplayTarget.Structure(st),
    struct: st}, forced / query null: what vanilla's checkPeacefulAnnexation passes); `pabm` is the faction's abilities."""
    fn = cx.fn('logic.faction.AbilityManager.' + ('useAbilityOn' if use else 'checkUseAbilityOn'))
    d = cx.code.types[fn.type.value].definition
    dt_t = cx.t('DisplayTarget')
    names = [c.name.resolve(cx.code) for c in cx.code.types[dt_t].definition.constructs]
    pdt = fb.reg(dt_t)
    fb.op('MakeEnum', dst=pdt, construct=names.index('Structure'), args=[st])
    pdo = fb.reg(cx.t('dynobj'))
    fb.op('New', dst=pdo)
    fb.op('DynSet', obj=pdo, field=cx.s('src'), src=fb.dyn(pdt))
    fb.op('DynSet', obj=pdo, field=cx.s('struct'), src=fb.dyn(st))
    pva = fb.reg(d.args[2].value)
    fb.op('ToVirtual', dst=pva, src=pdo)
    n3, n4 = fb.reg(d.args[3].value), fb.reg(d.args[4].value)
    fb.op('Null', dst=n3)
    fb.op('Null', dst=n4)
    res = fb.reg(d.ret.value)
    fb.op('CallN', dst=res, fun=fn.findex.value, args=[pabm, fb.string('PeacefullyAnnex'), pva, n3, n4])
    return res
