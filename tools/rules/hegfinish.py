"""The Hegemony finish forecast (split out of rules/victory.py, no change): `emit_heg_finish` is called by rules/bkill.py in
its observation pass per faction. Passive net production + the next payable spice taxes + the captures that can land in time
(`_scan_captures`, `_live_annex`, `_tail`, `_bisect`); writes the faction's `fin`, the maps `vhfin0` / `vhtx` / `vhc1`.. /
`vhu1`.. / `vhs1`.. (VH_* below, read by rules/annex/focus.py, rules/annex/scoring.py, rules/capcontest.py) and logs `vheg`
(docs/AI-POLICY.md "Hegemony finish", docs/LOG-CONTRACT.md)."""
from rules.common import *  # noqa: F401,F403  thresholds and bytecode helpers
from rules.bkstate import DAY, ETA_MAX

# ---- the Hegemony finish: passive rate + the next payable spice taxes + the captures that can land in time ----------
def _heg_data():
    """(hegemony per village, per tax paid, days between spice reports) from this build's data; GENERAL's figures if the
    rows are unreadable (medium map village 600, `ImperialTaxPaid` 1000, `CCT_Spice_Report_Frequency` 25). The village and tax
    here are only the FALLBACK of `_heg_val`: the amount depends on the match's map size (`ControlledRegions`: Small 800 /
    Medium 600 / Large 430 / ..., and the engine's own fallback `amount[0]` = 800 for a map type the list lacks: the testbed's
    `AllFactions`, killplan 125641 read w1 600 where every village landed +800), so the running match's own value is read."""
    try:
        rows = {r['id']: r for r in game_rows('hegemony')}
        vil = next(a['val'] for a in rows['ControlledRegions']['amount'] if a.get('mapType') == 'Medium')
        tax = rows['ImperialTaxPaid']['amount'][0]['val']
        per = next(r['value'] for r in game_rows('constant') if r['id'] == 'CCT_Spice_Report_Frequency')
        return int(vil), int(tax), int(per)
    except (KeyError, StopIteration, IndexError, TypeError):
        return 600, 1000, 25


VH_VILLAGE, VH_TAX, VH_PERIOD = _heg_data()


def _heg_val(fb, b, cx, x, key, fallback):
    """f64 register = faction `x`'s hegemony amount for source `key` as the engine reads it (`HegemonyData.getValue`: the amount
    row of the running map size, then the faction's modifiers); `fallback` when the data is unreachable or reads 0."""
    out = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=out, src=b.const('f64', fallback))
    ok = _uid('vhq')
    hd = b.call('ent.Faction.get_hegemonyData', x)
    fb.op('JNull', reg=hd, offset=ok)
    nd = fb.reg(cx.t('dyn'))
    fb.op('Null', dst=nd)
    v = b.call('ent.HegemonyData.getValue', hd, fb.string(key), nd)
    fb.op('JSLte', a=v, b=b.const('f64', 0), offset=ok)
    fb.op('Mov', dst=out, src=v)
    fb.label(ok)
    return out


def _village_value(fb, b, cx, ve, vv):
    """f64 register = the Hegemony village `ve` (ent.Entity register) adds when it lands: the map's village amount `vv`, plus VH_SPECIAL
    when it lies in a special region (its region's props.aiWeight >= 20, as rules/annex/valuation.py)."""
    val, spd = fb.reg(cx.t('f64')), _uid('vhsp')
    fb.op('Mov', dst=val, src=vv)
    zb = b.call('ent.Entity.get_zone', ve)
    fb.op('JNull', reg=zb, offset=spd)
    awd = fb.get(zb, 'inf', 'props', 'aiWeight')
    fb.op('JNull', reg=awd, offset=spd)
    awf = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=awf, src=awd)
    fb.op('JSLt', a=awf, b=b.const('f64', 20), offset=spd)
    fb.op('Add', dst=val, a=val, b=b.const('f64', VH_SPECIAL))
    fb.label(spd)
    return val


def _pa_auth_cost(fb, b, cx, x, s, ability='PeacefullyAnnex'):
    """f64 register = the Authority x really pays to Peaceful-Annex structure `s` (ent.Structure register): the Authority entry of the
    engine's own `AbilityManager.getCost(PeacefullyAnnex, DisplayTarget.Structure(s))` (the Annex Authority x `VAnnexCostFactor`
    x the faction's ability cost modifiers: Cultural Assimilation -20%), not `_annex_cost`. Killplan 20261218-100309: Marnit read
    264 (`acand` c) against the 212 `pstart` took (0.803), so the public ledger fell 20-42 under `econ` `au` after every
    purchase. 0 when the ability or its cost cannot be read (the caller keeps the Annex cost). `ability`: another ability id
    (`_charge_uhq` prices `InstallUWHeadquarter` so)."""
    fn = cx.fn('logic.faction.AbilityManager.getCost')
    ft = cx.code.types[fn.type.value].definition
    out, q = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=out, src=b.const('f64', 0))
    done, head = _uid('vpd'), _uid('vpl')
    abm = b.call('ent.Faction.get_abilities', x)
    fb.op('JNull', reg=abm, offset=done)
    data = fb.reg(cx.t('$Data'))
    fb.op('GetGlobal', dst=data, **{'global': cx.global_of('$Data')})
    inf = b.call('haxe.ds.StringMap.get', b.field(b.field(data, 'ability'), 'byId'), fb.string(ability))
    fb.op('JNull', reg=inf, offset=done)
    vinf = fb.reg(ft.args[1].value)  # the map's Dyn as getCost's virtual parameter (as orders.py reads a unit path)
    fb.op('ToVirtual', dst=vinf, src=inf)
    dt_t = cx.t('DisplayTarget')
    names = [c.name.resolve(cx.code) for c in cx.code.types[dt_t].definition.constructs]
    pdt = fb.reg(dt_t)
    fb.op('MakeEnum', dst=pdt, construct=names.index('Structure'), args=[s])
    nref = fb.reg(ft.args[3].value)
    fb.op('Null', dst=nref)
    arr = fb.reg(ft.ret.value)
    fb.op('CallN', dst=arr, fun=fn.findex.value, args=[abm, vinf, pdt, nref])
    fb.op('JNull', reg=arr, offset=done)
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head(head)
    fb.op('JSGte', a=k, b=b.field(arr, 'length'), offset=done)
    e = b.call('hl.types.ArrayObj.getDyn', arr, k)
    fb.op('Incr', dst=k)
    rs = b.cast(fb.get(e, 'res'), 'String')
    fb.op('JNull', reg=rs, offset=head)
    fb.op('JNotEq', a=b.call('String.__compare', rs, fb.dyn(fb.string('Authority'))), b=b.const('i32', 0), offset=head)
    qd = fb.get(e, 'qty')
    fb.op('JNull', reg=qd, offset=head)
    fb.op('SafeCast', dst=q, src=qd)
    fb.op('Add', dst=out, a=out, b=q)
    fb.op('JAlways', offset=head)
    fb.label(done)
    return out
def _paid_annex(fb, b, cx, x, s):
    """f64 register = the Authority faction `x` paid to START the Annex occupation of structure `s` (ent.Structure register): the engine
    records it per village and faction when the siege starts (`SiegeComponent.implInlineStartOccupationAction`:
    `Structure.factionData.map[x].lastCaptureCost` = the cost less its no-refund part, `lastCaptureNoRefund`; replicated state like
    `Structure.capture`). The price at the START, not `_annex_cost` read when the occupation is first seen (it moves with the villages
    the faction owns by then). 0 when there is no record (the caller keeps `_annex_cost`)."""
    out, nr = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=out, src=b.const('f64', 0))
    done = _uid('vpa')
    fd = b.field(s, 'factionData')
    fb.op('JNull', reg=fd, offset=done)
    mp = b.field(fd, 'map')
    fb.op('JNull', reg=mp, offset=done)
    rec = b.cast(b.call('haxe.ds.ObjectMap.get', b.cast(mp, 'haxe.ds.ObjectMap'), fb.dyn(x)), 'ent.FactionData')
    fb.op('JNull', reg=rec, offset=done)
    fb.op('Mov', dst=out, src=b.field(rec, 'lastCaptureCost'))
    fb.op('Mov', dst=nr, src=b.field(rec, 'lastCaptureNoRefund'))
    fb.op('Add', dst=out, a=out, b=nr)
    fb.label(done)
    return out


def _charge_uhq(fb, b, cx, x, st):
    """Every pass: debit the public Authority ledger (VH_STK) with the Underworld Headquarters `x` installed since the last pass. The
    HQ stands on a village (`Structure.headquarter`, owner x: `hasUWHeadquarters`), so the count of villages hosting x's HQ is public,
    and a rise is an install (killplan/match 20261218-140258 Smugglers: ~1000 Authority in 15 installs, none in the ledger, which sat
    at 500 while `econ` `au` was 6-250: the ledger read every guess capture as affordable). The install of the n-th HQ (n - 1 exist) costs
    the ability's base 5 + 5 per existing HQ (`InstallUWHeadquarter` x `RCostPerExistingHQ`, Smugglers.md), with the faction's cost
    modifiers (Criminal Barons: ~0.68, killplan 091121): the engine's own `getCost` at the host village, read after the install (the
    count includes it) and scaled back to the HQs it was paid for: per HQ = cost / (count + 1) x (HQs before + 1). No ledger yet, or
    no earlier count (the first pass): nothing is charged, the count is stored. Floors the ledger at 0."""
    u = _uid('vhq')
    cnt, pf, per, sj, kk = (fb.reg(cx.t('f64')) for _ in range(5))
    hv = fb.reg(cx.t('ent.Structure'))
    j = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=cnt, src=b.const('f64', 0))
    fb.op('Null', dst=hv)
    vl = b.field(st, 'villages')
    fb.op('JNull', reg=vl, offset=u + 'e')
    fb.op('Mov', dst=j, src=b.const('i32', 0))
    b.loop_head(u + 'l')
    fb.op('JSGte', a=j, b=b.field(vl, 'length'), offset=u + 'd')
    w = b.cast(b.call('hl.types.ArrayObj.getDyn', vl, j), 'ent.Structure')
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=w, offset=u + 'l')
    fb.op('JFalse', cond=b.call('ent.Structure.hasUWHeadquarters', w, x), offset=u + 'l')
    fb.op('Add', dst=cnt, a=cnt, b=b.const('f64', 1))
    fb.op('Mov', dst=hv, src=w)
    fb.op('JAlways', offset=u + 'l')
    fb.label(u + 'd')
    omap = _global_map(fb, b, cx, VH_UHQ)
    pv = b.call('haxe.ds.ObjectMap.get', omap, fb.dyn(x))
    b.call('haxe.ds.ObjectMap.set', omap, fb.dyn(x), fb.dyn(cnt))
    fb.op('JNull', reg=pv, offset=u + 'e')  # the first pass: the count is the start
    fb.op('SafeCast', dst=pf, src=pv)
    fb.op('JSLte', a=cnt, b=pf, offset=u + 'e')  # no rise: no install
    fb.op('JNull', reg=hv, offset=u + 'e')
    sv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, VH_STK), fb.dyn(x))
    fb.op('JNull', reg=sv, offset=u + 'e')  # no ledger yet: the first public scan reads the start stock
    fb.op('Mov', dst=per, src=_pa_auth_cost(fb, b, cx, x, hv, 'InstallUWHeadquarter'))
    fb.op('JSLte', a=per, b=b.const('f64', 0), offset=u + 'f')  # the engine's price read: its count + 1 HQs of it
    fb.op('Add', dst=sj, a=cnt, b=b.const('f64', 1))
    fb.op('SDiv', dst=per, a=per, b=sj)
    fb.op('JAlways', offset=u + 'g')
    fb.label(u + 'f')
    fb.op('Mov', dst=per, src=b.const('f64', UHQ_AUTH))  # the face price
    fb.label(u + 'g')
    fb.op('Sub', dst=kk, a=cnt, b=pf)  # installs this pass; the j-th of them was priced at (HQs before + j) x per
    fb.op('Add', dst=sj, a=cnt, b=pf)
    fb.op('Add', dst=sj, a=sj, b=b.const('f64', 1))
    fb.op('Mul', dst=sj, a=sj, b=kk)
    fb.op('SDiv', dst=sj, a=sj, b=b.const('f64', 2))  # sum of (pf + 1 .. cnt)
    fb.op('Mul', dst=sj, a=sj, b=per)
    stk = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=stk, src=sv)
    fb.op('Sub', dst=stk, a=stk, b=sj)
    fb.op('JSGte', a=stk, b=b.const('f64', 0), offset=u + 'z')
    fb.op('Mov', dst=stk, src=b.const('f64', 0))
    fb.label(u + 'z')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, VH_STK), fb.dyn(x), fb.dyn(stk))
    fb.label(u + 'e')


VH_T = 30        # s between capture scans per faction (the heavy part; the estimate itself runs every pass)
VH_N = 3           # captures kept: the nearest neutral or enemy villages to the main base, in that order
VH_TAXES = 3       # spice taxes projected (one per report, the next payable one and the two after it)
ANNEX_DAYS = 1.5   # GENERAL "Siege actions": a neutral village's Annex siege (units in the circle)
OCCUPY_DAYS = 6    # ... an enemy village's (GENERAL "Siege actions" table: Annex 1.5 days neutral / 6 days enemy)
VH_SPECIAL = 1000  # hegemony of a special region on top of the village's own (GENERAL "Hegemony sources"); a village
#                    counts as special like rules/annex/valuation.py does: its region's props.aiWeight >= 20
VH_ITER = 18       # bisection steps over [0, ETA_MAX] days: 999 / 2^18 days
VH_BIG = 1000000  # days: no such tax / capture
VH_LOG = 60        # s between `vheg` rows per faction
VH_CAPS = ('vhc1', 'vhc2', 'vhc3')  # faction -> game time its k-th capture lands (absent: none); written by the scan
VH_UIDS = ('vhu1', 'vhu2', 'vhu3')   # faction -> `__uid` (i32) of that k-th village; written by the scan
VH_VIL = ('vhv1', 'vhv2', 'vhv3')    # faction -> the k-th village itself (Entity): a slot whose village is now x's has landed (`_drop_landed`)
VH_STAT = ('vhs1', 'vhs2', 'vhs3')   # faction -> the k-th capture's verdict (absent: none): 1 counted and saves days, 2 dropped
#                                      (lands after the finish), 3 counted without a saving; rewritten every pass; read by annex/focus.py
VH_VALS = ('vhw1', 'vhw2', 'vhw3')   # faction -> hegemony the k-th capture adds (village, + VH_SPECIAL in a special region)
VH_LIVE = ('vhl1', 'vhl2', 'vhl3')   # faction -> 1 when the k-th capture has a live Annex behind it (an order of the faction in
#                                      Preparation..Action on that village, or its own Annex occupation running there); absent: a guess
VH_AUTH_CAP = 500    # the Authority stock's cap (GENERAL "Authority": sitting at the 500 cap wastes income; every faction's `econ au` tops out there)
VH_STK = 'vhstk'   # faction -> the PUBLIC ledger of its Authority stock (the stock itself is intel: information AuthorityStock). Public bookkeeping:
#                    it starts at the stock the faction holds at its FIRST scan (the start stock, nothing spent yet: 60 in a normal match
#                    (data `faction.startResources`), 500 in a killplan; normal match 20261218-125938: it started at VH_AUTH_CAP always, 440 over the real
#                    stock at g10 and 112 over it at g7370, so every guess capture read as affordable and Atreides fin 4 read 22.8 d early), grows by the
#                    faction's income (`getCachedResNetProd`, public, as `_tail` reads it) capped at VH_AUTH_CAP, and pays the Annex cost
#                    (`_annex_cost`, the engine's own with the faction's modifiers; a Peaceful Annexation's is `_pa_auth_cost`, the ability's own
#                    price: Cultural Assimilation -20%, killplan 100309 Marnit 212 paid vs 264 read, the ledger 17-42 under `econ` `au`)
#                    of every capture first SEEN running (a Peaceful
#                    Annexation's cost is paid at its start, an Annex occupation's at its siege) and of every Underworld Headquarters
#                    install (`_charge_uhq`: match 140258 Smugglers, ledger 500 against `au` 6-250 for want of them). A guess slot's Authority wait is then
#                    (cumulative cost - ledger) / income. It replaces `S = min(cap, 200 + income x idle days)` (Built (80), 464f793): a
#                    prior of 200 after a purchase read the second village of an income-bound faction as free, and the finish landed three
#                    guess slots together (killplan 20261218-091121 Atreides, `econ` `au` 3 / 19 / 36 / 51 right after its four purchases, 8-9
#                    Authority a day, Annex ~120-185: `fin` 1-7 against 14-39 real days, the kill rejected for a leader that was 20 days out)
VH_STT = 'vhstt'   # faction -> game time the ledger was last brought forward
VH_PAID = 'vhpd'   # faction -> ObjectMap village -> game time its running capture was charged to the ledger (removed when it is the faction's)
VH_UHQ = 'vhuq'    # faction -> number of villages hosting its Underworld Headquarters at the last pass (a rise is an install, `_charge_uhq`)
VH_ORDER_GAP = 10.7  # days between one faction's Annex orders (8 orders over 4 factions in 641 s of
#                      killplan 20261217-223720; Atreides' five villages g2761-3693 of killplan 20261218-000633 came every 10.4 days).
#                      Past the listed capture slots the faction goes on taking one village (the map's village amount) per this (`_tail`)
VH_FREE = 'vhfr'   # faction -> number of villages not its own and not a main base (the captures that can still be taken); the tail stops with them
VH_COST = 'vhcs'   # faction (+ 'p' public) -> the dearest Annex cost (engine `getOccupationActionCost`, its faction modifiers in) among its slots
VH_DUE = 'vhdue'   # faction -> ObjectMap village -> earliest game time its capture was forecast to land (the overdue clock)
VH_SEEN = 'vhseen'  # faction -> ObjectMap village -> game time the capture was last seen executing (the overdue clock only runs on a capture
#                    executed without a break: an order cancelled and given again later starts a new clock; killplan 20261218-003120 Atreides'
#                    Sha-dud read 77 d at its Annex order, 2300 s after a first landing forecast that nobody executed)
VH_WEAK = 'vhweak'  # faction -> ObjectMap village -> the scan time (game s) at which the power test judged it too weak (`_scan_captures`)
VH_SEEN_GAP = 3 * VH_T  # s: a capture not seen executing for this long (scans come every VH_T) lost its clock
VH_CKM, VH_UAM = 'vhck', 'vhua'  # faction (+ 'p') -> mask (1 / 2 / 4) of the slots whose day the overdue clock / the Authority wait of an unpaid executing Annex decided (`vheg` `ck` / `ua`)
VH_PKM = 'vhpk'    # faction (+ 'p' public) -> mask (1 / 2 / 4) of the capture slots that are a PEACEFUL Annex (running, or the likely next one)
PA_DAYS = 5        # D ability `PeacefullyAnnex` otherEffects `CaptureDuration` (days; x `Capture_Duration_MRatio` of Embrace Culture, ignored)
PA_KIND = 'PeacefullyAnnex'  # `CaptureComponent.captures` entry kind (`Structure.capture`; REVERSING "Peaceful annexation")
VH_TAXT = 'vhtx'   # faction -> game time of its next payable spice tax (absent: none is payable); read by annex/focus.py
VH_ACT = 'vhact'   # faction -> game time of its last PUBLIC capture activity: a village gained (`VH_OWN` count rose) or an Annex occupation / Peaceful
#                    Annexation of its running (public scan). The days since are logged as `vheg` `ix`.
VH_OWN = 'vhown'   # faction -> number of villages it owned at the last public scan (a rise is a capture landed)


def _tail_start(fb, b, cx, caps):
    """f64 register = the latest landing day among the present capture slots `caps` (absent: ETA_MAX or more); VH_BIG when none is
    present (no village left to take: no continuing captures)."""
    ts = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=ts, src=b.const('f64', -1))
    for r_ in caps:
        skip = _uid('vhts')
        fb.op('JSGte', a=r_, b=b.const('f64', ETA_MAX), offset=skip)
        fb.op('JSLte', a=r_, b=ts, offset=skip)
        fb.op('Mov', dst=ts, src=r_)
        fb.label(skip)
    ok = _uid('vhto')
    fb.op('JSGte', a=ts, b=b.const('f64', 0), offset=ok)
    fb.op('Mov', dst=ts, src=b.const('f64', VH_BIG))
    fb.label(ok)
    return ts


def _tail(fb, b, cx, x, caps, vv, sfx):
    """(start, rate, cap) f64 registers of the captures past the slots `caps` of faction `x` (picture `sfx`): from the last slot's
    landing on, villages of `vv` Hegemony at the SLOWER of two rates: one per VH_ORDER_GAP days (the pace of a faction's
    orders) and what its Authority pays for, aprod / the dearest slot's Annex cost (the engine's own cost with the faction's
    modifiers: Smugglers' +50% per village, Atreides' +10%, Local Dialect, Outpost Logistics; an Annex is how every faction takes a
    village, a Fremen Liberate aside; the Authority STOCK was spent by the slots' own waits, so it counts once). cap = the villages
    left (not ours, not a main base) beyond the slots x vv: the tail ends when none remain."""
    ts = _tail_start(fb, b, cx, caps)
    rate, cst, ap, cap, q = (fb.reg(cx.t('f64')) for _ in range(5))
    fb.op('SDiv', dst=rate, a=vv, b=b.const('f64', VH_ORDER_GAP))
    fb.op('Mov', dst=cst, src=b.const('f64', 0))
    v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, VH_COST + sfx), fb.dyn(x))
    nc = _uid('vtc')
    fb.op('JNull', reg=v, offset=nc)
    fb.op('SafeCast', dst=cst, src=v)
    fb.label(nc)
    fb.op('JSLte', a=cst, b=b.const('f64', 0), offset=nc + 'e')  # no cost read: the order gap alone
    fb.op('Mov', dst=ap, src=b.call('ent.Faction.getCachedResNetProd', x, b.const('i32', 6)))
    fb.op('Mul', dst=ap, a=ap, b=vv)
    fb.op('SDiv', dst=ap, a=ap, b=cst)  # Hegemony per day the Authority income buys
    fb.op('JSGte', a=ap, b=rate, offset=nc + 'e')
    fb.op('Mov', dst=rate, src=ap)
    fb.label(nc + 'e')
    fb.op('Mov', dst=cap, src=b.const('f64', 0))
    v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, VH_FREE + sfx), fb.dyn(x))
    nf = _uid('vtf')
    fb.op('JNull', reg=v, offset=nf)
    fb.op('SafeCast', dst=cap, src=v)
    for r_ in caps:
        sk = _uid('vts')
        fb.op('JSGte', a=r_, b=b.const('f64', ETA_MAX), offset=sk)
        fb.op('Sub', dst=cap, a=cap, b=b.const('f64', 1))
        fb.label(sk)
    fb.op('JSGte', a=cap, b=b.const('f64', 0), offset=nf)
    fb.op('Mov', dst=cap, src=b.const('f64', 0))
    fb.label(nf)
    fb.op('Mul', dst=cap, a=cap, b=vv)
    return ts, rate, cap


def _bisect(fb, b, cx, h, pr, taxes, caps, amts, win, out, tax, tail=None):
    """out = the smallest days d in [0, ETA_MAX] with h + pr x d + the taxes and captures landed by d >= win (ETA_MAX when
    none): bisection, the sum is non-decreasing in d. taxes / caps: f64 registers of days (VH_BIG: absent); amts: per
    capture the f64 register of its hegemony (0 counts none); tax: the f64 register of one tax's hegemony; tail: None or
    (start, rate, cap) f64 registers (`_tail`): past the listed captures the faction goes on taking villages, `rate` Hegemony per
    day from day `start` on, at most `cap` in all (like the spice taxes past the listed three)."""
    lo, hi, mid, tot, trate = (fb.reg(cx.t('f64')) for _ in range(5))
    it = fb.reg(cx.t('i32'))
    fb.op('SDiv', dst=trate, a=tax, b=b.const('f64', VH_PERIOD))  # a tax per report as a rate
    fb.op('Mov', dst=lo, src=b.const('f64', 0))
    fb.op('Mov', dst=hi, src=b.const('f64', ETA_MAX))
    fb.op('Mov', dst=it, src=b.const('i32', 0))
    head, below, nxt = _uid('vhb'), _uid('vhl'), _uid('vhn')
    b.loop_head(head)
    fb.op('Add', dst=mid, a=lo, b=hi)
    fb.op('Mul', dst=mid, a=mid, b=_ratio(fb, b, 0.5))
    fb.op('Mul', dst=tot, a=pr, b=mid)
    fb.op('Add', dst=tot, a=tot, b=h)
    for r_, am in [(r, tax) for r in taxes] + list(zip(caps, amts)):
        skip = _uid('vhs')
        fb.op('JSGt', a=r_, b=mid, offset=skip)
        fb.op('Add', dst=tot, a=tot, b=am)
        fb.label(skip)
    # the reports go on every VH_PERIOD days past the listed taxes: from the last listed one on, the tax is a rate (a short list
    # made every finish > VH_TAXES x VH_PERIOD days read as none, and the caller fell back to a window rate of the land grabs)
    tl, tk = _uid('vhtl'), fb.reg(cx.t('f64'))
    fb.op('Sub', dst=tk, a=mid, b=taxes[-1])
    fb.op('JSLte', a=tk, b=b.const('f64', 0), offset=tl)  # (an absent tax is VH_BIG days: never reached)
    fb.op('Mul', dst=tk, a=tk, b=trate)
    fb.op('Add', dst=tot, a=tot, b=tk)
    fb.label(tl)
    if tail is not None:
        tc, tcl = fb.reg(cx.t('f64')), _uid('vhcl')
        fb.op('Sub', dst=tc, a=mid, b=tail[0])
        fb.op('JSLte', a=tc, b=b.const('f64', 0), offset=tcl)
        fb.op('Mul', dst=tc, a=tc, b=tail[1])
        tcc = _uid('vhcc')
        fb.op('JSLte', a=tc, b=tail[2], offset=tcc)
        fb.op('Mov', dst=tc, src=tail[2])
        fb.label(tcc)
        fb.op('Add', dst=tot, a=tot, b=tc)
        fb.label(tcl)
    fb.op('JSLt', a=tot, b=b.const('f64', win), offset=below)
    fb.op('Mov', dst=hi, src=mid)
    fb.op('JAlways', offset=nxt)
    fb.label(below)
    fb.op('Mov', dst=lo, src=mid)
    fb.label(nxt)
    fb.op('Incr', dst=it)
    fb.op('JSLt', a=it, b=b.const('i32', VH_ITER), offset=head)
    fb.op('Mov', dst=out, src=hi)


def _peace_ok(fb, b, cx, x, w, no):
    """Fall through when faction `x` can take village `w` (ent.Structure register) by a Peaceful Annexation (ability
    `PeacefullyAnnex`, holder checked via `_pannex_holder`) in the near future; else jump to `no`: target/method
    eligibility (`emit_peace_block`: neutral, no TARGET_BLOCK_TRAITS / PEACE_BLOCK_TRAITS) and our own launch gate
    (`_pannex_ok`: villages, Influence, zone hops)."""
    from rules.annex.eligibility import emit_peace_block  # lazy: rules/annex/__init__.py imports scoring -> capcontest -> hegfinish
    _pannex_holder(fb, b, cx, x, no)
    we = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=we, src=w)
    emit_peace_block(fb, b, cx, we, no, check_owner=True)
    _pannex_ok(fb, b, cx, x, we, no)


def _exec_public(fb, b, cx, x, w, yes):
    """Jump to `yes` when faction `x` already has a public executing Annex on Structure `w`: a running Peaceful
    Annexation (`Structure.capture.get(x, PA_KIND)`) or an Annex occupation (`siege.getOccupierFaction == x` and
    `getOccupationActionKind == 'Annex'`). Public-safe: reads no AI order."""
    chk_occ, done = _uid('veo'), _uid('ved')
    pcc = b.cast(fb.get(w, 'capture'), 'ent.comp.CaptureComponent')
    fb.op('JNull', reg=pcc, offset=chk_occ)
    fb.op('JNotNull', reg=b.call('ent.comp.CaptureComponent.get', pcc, x, fb.string(PA_KIND)), offset=yes)
    fb.label(chk_occ)
    wg = b.field(w, 'siege')
    fb.op('JNull', reg=wg, offset=done)
    fb.op('JNotEq', a=b.call('ent.comp.SiegeComponent.getOccupierFaction', wg), b=x, offset=done)
    kd = b.call('ent.comp.SiegeComponent.getOccupationActionKind', wg)
    fb.op('JNull', reg=kd, offset=done)
    fb.op('JEq', a=b.call('String.__compare', kd, fb.dyn(fb.string('Annex'))), b=b.const('i32', 0), offset=yes)
    fb.label(done)


def _live_annex(fb, b, cx, helpers, x, st, picked, lbest, lbd, lpk, t, orders=True):
    """lbest (ent.Structure register) = the village of a capture x is EXECUTING that lands soonest and is not in `picked` (null:
    none); lbd (f64) = its days from now (10**9: none). Two readings of what a player sees on the map, never a plan map:
    - x's own Military orders in Preparation .. Action with `siegeAction` "Annex" on a structure not x's (a human has no
      `aiController`): days = the slowest order unit's walk (`aimod_eta`, none in Action) + (1 - `getOccupationActionProgress`)
      x the siege days (ANNEX_DAYS neutral / OCCUPY_DAYS owned, GENERAL "Siege actions");
    - any village whose `SiegeComponent.getOccupierFaction` is x with occupation action kind "Annex" running (its progress is
      replicated component state; for a rival it is seen only with vision of the village: the finish is one global value, so
      it is read here without that gate, as the order is).
    - any neutral village with a running Peaceful Annexation of x (`Structure.capture.get(x, PA_KIND)`: replicated state of every
      village, no vision gate in the code; the HUD shows it only to its capturer and allies): days = (startTime + duration - now) / DAY.
      lpk (i32) = 1 when lbest is such a village (its cost is paid up front: no Authority wait, nothing added to the cumulative cost).
      The engine aborts it (refund) when the village turns Devastated (a Pillage) or changes owner (an Annex by anyone).
    A capture nobody orders and nobody occupies is not live: the caller's nearest-village guess."""
    fb.op('Mov', dst=lpk, src=b.const('i32', 0))
    fb.op('Null', dst=lbest)
    fb.op('Mov', dst=lbd, src=b.const('f64', 10 ** 9))
    sp, done = _uid('vlsp'), _uid('vld')
    sd, p, rem, arr, d = (fb.reg(cx.t('f64')) for _ in range(5))
    ve, ae = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('ent.Entity'))
    ph, k, ix, j = (fb.reg(cx.t('i32')) for _ in range(4))
    annex = fb.dyn(fb.string('Annex'))

    def land(s, sg, units, nxt):
        """days for village s (siege sg) into rem; keep it as lbest when nearer than lbd; then jump to nxt. units: the order's
        units array (walk counted while the order is not yet in Action), None for an occupation already running"""
        fb.op('Mov', dst=ve, src=s)
        fb.op('JEq', a=b.call('ent.Entity.get_owner', ve), b=x, offset=nxt)
        for ex in picked:
            fb.op('JEq', a=s, b=ex, offset=nxt)
        occ = _uid('vlo')
        fb.op('Mov', dst=sd, src=_ratio(fb, b, ANNEX_DAYS))
        fb.op('JNull', reg=b.call('ent.Entity.get_owner', ve), offset=occ)
        fb.op('Mov', dst=sd, src=_ratio(fb, b, OCCUPY_DAYS))
        fb.label(occ)
        fb.op('Mov', dst=p, src=b.call('ent.comp.SiegeComponent.getOccupationActionProgress', sg))
        fb.op('Sub', dst=rem, a=b.const('f64', 1), b=p)
        fb.op('Mul', dst=rem, a=rem, b=sd)
        fb.op('Mov', dst=arr, src=b.const('f64', 0))
        if units is not None:
            nowalk, wl, wd = _uid('vlnw'), _uid('vlw'), _uid('vlwd')
            fb.op('JEq', a=ph, b=b.const('i32', ACTION), offset=nowalk)
            a = _army_loop(fb, b, units, b.field(units, 'length'), j, wl, wd)
            fb.op('Mov', dst=ae, src=a)
            fb.op('Call3', dst=d, fun=helpers['eta'], arg0=x, arg1=ae, arg2=ve)
            fb.op('SDiv', dst=d, a=d, b=b.const('f64', DAY))
            fb.op('JSLte', a=d, b=arr, offset=wl)
            fb.op('Mov', dst=arr, src=d)
            fb.op('JAlways', offset=wl)
            fb.label(wd)
            fb.label(nowalk)
        fb.op('Add', dst=rem, a=rem, b=arr)
        fb.op('JSGte', a=rem, b=lbd, offset=nxt)
        fb.op('Mov', dst=lbd, src=rem)
        fb.op('Mov', dst=lbest, src=s)
        fb.op('Mov', dst=lpk, src=b.const('i32', 0))
        fb.op('JAlways', offset=nxt)

    ctl = b.field(x, 'aiController')  # null for a human player
    if not orders:
        fb.op('JAlways', offset=sp)  # the public picture reads no order
    fb.op('JNull', reg=ctl, offset=sp)
    aio = b.field(ctl, 'aiOrders')
    fb.op('JNull', reg=aio, offset=sp)
    ords = b.field(aio, 'orders')
    fb.op('JNull', reg=ords, offset=sp)
    fb.op('Mov', dst=k, src=b.field(ords, 'length'))
    lo = _uid('vlo')
    b.loop_head(lo)
    fb.op('JSLte', a=k, b=b.const('i32', 0), offset=sp)
    fb.op('Sub', dst=k, a=k, b=b.const('i32', 1))
    o = b.as_a(b.call('hl.types.ArrayObj.getDyn', ords, k), 'logic.ai.AIOrder', lo)
    fb.op('EnumIndex', dst=ix, value=b.field(o, 'type'))
    fb.op('JNotEq', a=ix, b=b.const('i32', MILITARY), offset=lo)
    fb.op('Mov', dst=ph, src=b.field(o, 'phase'))
    fb.op('JSLt', a=ph, b=b.const('i32', 2), offset=lo)  # Paused / Waiting: nobody is executing it
    fb.op('JSGt', a=ph, b=b.const('i32', ACTION), offset=lo)  # Retreat: it is over
    tt = b.field(o, 'targetType')
    fb.op('JNull', reg=tt, offset=lo)
    fb.op('EnumIndex', dst=ix, value=tt)
    fb.op('JNotEq', a=ix, b=b.const('i32', T_STRUCT), offset=lo)
    units = b.field(o, 'units')
    fb.op('JNull', reg=units, offset=lo)
    fb.op('JSLte', a=b.field(units, 'length'), b=b.const('i32', 0), offset=lo)
    sa = b.cast(fb.get(o, 'siegeAction'), 'String')
    fb.op('JNull', reg=sa, offset=lo)
    fb.op('JNotEq', a=b.call('String.__compare', sa, annex), b=b.const('i32', 0), offset=lo)
    s = b.as_a(b.call('logic.ai.AIOrder.getTarget', o), 'ent.Structure', lo)
    sg = b.field(s, 'siege')
    fb.op('JNull', reg=sg, offset=lo)
    land(s, sg, units, lo)
    # an Annex occupation of x's running on a village: any faction, orders or not
    fb.label(sp)
    vl = b.field(st, 'villages')
    fb.op('JNull', reg=vl, offset=done)
    fb.op('Mov', dst=j, src=b.const('i32', 0))
    vlp = _uid('vlp')
    b.loop_head(vlp)
    fb.op('JSGte', a=j, b=b.field(vl, 'length'), offset=done)
    w = b.cast(b.call('hl.types.ArrayObj.getDyn', vl, j), 'ent.Structure')
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=w, offset=vlp)
    pcc = b.cast(fb.get(w, 'capture'), 'ent.comp.CaptureComponent')
    vpo = _uid('vlpo')
    fb.op('JNull', reg=pcc, offset=vpo)
    pcap = b.call('ent.comp.CaptureComponent.get', pcc, x, fb.string(PA_KIND))
    fb.op('JNull', reg=pcap, offset=vpo)
    fb.op('Mov', dst=ve, src=w)
    fb.op('JNotNull', reg=b.call('ent.Entity.get_owner', ve), offset=vpo)
    for ex in picked:
        fb.op('JEq', a=w, b=ex, offset=vpo)
    pst, pdu = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    pv = fb.get(pcap, 'startTime')
    fb.op('JNull', reg=pv, offset=vpo)
    fb.op('SafeCast', dst=pst, src=pv)
    pv = fb.get(pcap, 'duration')
    fb.op('JNull', reg=pv, offset=vpo)
    fb.op('SafeCast', dst=pdu, src=pv)
    fb.op('Add', dst=rem, a=pst, b=pdu)
    fb.op('Sub', dst=rem, a=rem, b=t)
    fb.op('SDiv', dst=rem, a=rem, b=b.const('f64', DAY))
    pz = _uid('vlpz')
    fb.op('JSGte', a=rem, b=b.const('f64', 0), offset=pz)
    fb.op('Mov', dst=rem, src=b.const('f64', 0))
    fb.label(pz)
    fb.op('JSGte', a=rem, b=lbd, offset=vpo)
    fb.op('Mov', dst=lbd, src=rem)
    fb.op('Mov', dst=lbest, src=w)
    fb.op('Mov', dst=lpk, src=b.const('i32', 1))
    fb.label(vpo)
    wg = b.field(w, 'siege')
    fb.op('JNull', reg=wg, offset=vlp)
    fb.op('JNotEq', a=b.call('ent.comp.SiegeComponent.getOccupierFaction', wg), b=x, offset=vlp)
    kd = b.call('ent.comp.SiegeComponent.getOccupationActionKind', wg)
    fb.op('JNull', reg=kd, offset=vlp)
    fb.op('JNotEq', a=b.call('String.__compare', kd, annex), b=b.const('i32', 0), offset=vlp)
    land(w, wg, None, vlp)
    fb.label(done)


def _clear_slot(fb, b, cx, x, k, sfx):
    """Forget capture slot k of faction register `x` (own picture, or the public one for sfx 'p'): its landing, village, value, live flag."""
    for nm_ in (VH_CAPS[k], VH_UIDS[k], VH_VIL[k], VH_VALS[k], VH_LIVE[k]):
        b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, nm_ + sfx), fb.dyn(x))


def _drop_landed(fb, b, cx, x):
    """Every pass: a forecast slot whose village is now `x`'s has landed, so its Hegemony is in `x`'s stock already (the jump when
    the Annex completes) and must not be counted again as a pending gain. The scan only runs every VH_T s and leaves the slot in its
    maps until then; the landing day read as 0 (overdue) and the village's value counted twice: killplan 20261218-043714 Atreides'
    village landed between g1910 and g1970 (h 23500 -> 25300) and Harkonnen read `elr` 17 for one pass between 36 and 35."""
    for sfx in ('', 'p'):
        for k in range(len(VH_CAPS)):
            nxt = _uid('vhdl')
            v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, VH_VIL[k] + sfx), fb.dyn(x))
            fb.op('JNull', reg=v, offset=nxt)
            ve = b.cast(v, 'ent.Entity')
            fb.op('JNotEq', a=b.call('ent.Entity.get_owner', ve), b=x, offset=nxt)
            _clear_slot(fb, b, cx, x, k, sfx)
            # rescan in this very pass: a cleared slot left the finish with one capture fewer until the next scan (up to VH_T s), and
            # a forecast that lost a slot read 53 days for one pass between 5 and 6 (killplan 20261218-071904, Atreides g2160: elr 54
            # then 6, the plan went intervene -> disrupt in 10 g)
            b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, 'vhscan'), fb.dyn(x))
            fb.label(nxt)


def _guess_queue(fb, b, cx, x, t, stk, aprod, pkm, sfx, q_g, q_pe, q_c, q_v, q_w, q_s):
    """The public picture's Authority queue over its guess slots, read as a SET: slot i waits for its own cost plus the cost of every
    other guess slot that outranks it (more Hegemony; the same Hegemony and an earlier pick), against the ledger after every running
    capture's debit, `(cum - stk) / aprod`; then lands at max(wait, walk) + siege, or wait + PA_DAYS by Peaceful Annexation when that
    is sooner. A faction that can buy one village with its Authority buys the one worth most (a special region's 1800 before a plain
    800), whatever order the slots were picked in: killplan 20261218-100309 Atreides g2710 -> 2770 moved Marnit from slot 1 to 3 as
    the armies moved and `fin` read 13 -> 31 (real 12.6 -> 10.6; it bought Marnit first at g2934). Rewrites the landing time of each
    guess slot in map VH_CAPS[k] + sfx (the slot code wrote it with the pick-order cumulative cost) and marks the Peaceful ones."""
    n = len(q_g)
    for i in range(n):
        skip = _uid('vhqs')
        fb.op('JEq', a=q_g[i], b=b.const('i32', 0), offset=skip)
        cum, w, d, pd = (fb.reg(cx.t('f64')) for _ in range(4))
        fb.op('Mov', dst=cum, src=q_c[i])
        for j in range(n):
            if j == i:
                continue
            nx, ad = _uid('vhqn'), _uid('vhqa')
            fb.op('JEq', a=q_g[j], b=b.const('i32', 0), offset=nx)
            fb.op('JSGt', a=q_v[j], b=q_v[i], offset=ad)
            fb.op('JSLt', a=q_v[j], b=q_v[i], offset=nx)
            if j > i:
                fb.op('JAlways', offset=nx)  # the same Hegemony: the earlier pick first
            fb.label(ad)
            fb.op('Add', dst=cum, a=cum, b=q_c[j])
            fb.label(nx)
        fb.op('Sub', dst=w, a=cum, b=stk)
        fb.op('SDiv', dst=w, a=w, b=aprod)
        g1 = _uid('vhqg')
        fb.op('Mov', dst=d, src=w)
        fb.op('JSGte', a=d, b=q_w[i], offset=g1)
        fb.op('Mov', dst=d, src=q_w[i])
        fb.label(g1)
        fb.op('Add', dst=d, a=d, b=q_s[i])
        pn, pz = _uid('vhqp'), _uid('vhqz')
        fb.op('JEq', a=q_pe[i], b=b.const('i32', 0), offset=pn)
        fb.op('Mov', dst=pd, src=w)
        fb.op('JSGte', a=pd, b=b.const('f64', 0), offset=pz)
        fb.op('Mov', dst=pd, src=b.const('f64', 0))
        fb.label(pz)
        fb.op('Add', dst=pd, a=pd, b=b.const('f64', PA_DAYS))
        fb.op('JSGte', a=pd, b=d, offset=pn)
        fb.op('Mov', dst=d, src=pd)
        fb.op('Add', dst=pkm, a=pkm, b=b.const('i32', 1 << i))
        fb.label(pn)
        fb.op('Mul', dst=d, a=d, b=b.const('f64', DAY))
        fb.op('Add', dst=d, a=d, b=t)
        b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, VH_CAPS[i] + sfx), fb.dyn(x), fb.dyn(d))
        fb.label(skip)


def _scan_captures(fb, b, cx, helpers, x, st, t, skip, vv, pub=False):
    """The VH_N neutral or enemy villages (not ours) that land soonest for x (each pick the soonest of the rest; was: nearest to the main base): for each the days until it is ours = max(the nearest army's
    arrival (aimod_eta, walking or by airfield), the Authority wait for the cumulative Annex cost of it and the ones
    before it) + the siege (ANNEX_DAYS neutral, OCCUPY_DAYS enemy). Writes the landing game time into map VH_CAPS[k], its hegemony into VH_VALS[k] (removed when there is no such village).
    The chosen force is checked here, not through the army-array forecast (which counts every supplied unit). A candidate x's power
    cannot take (the launch gate's forecast ratio under its bar, `sfc`; a neutral one under the siege keep's) is no capture: it is skipped, so
    a village held by 1-2M against a 0.4M stack does not land in days (killplan 20261218-164535). A live order is kept."""
    sfx = 'p' if pub else ''  # pub: the PUBLIC picture (no own orders), separate maps; the default one is x's own picture
    me = fb.reg(cx.t('ent.Entity'))
    mb = b.call('ent.Faction.get_mainBase', x)
    fb.op('JNull', reg=mb, offset=skip)
    fb.op('Mov', dst=me, src=mb)
    vl = b.field(st, 'villages')
    fb.op('JNull', reg=vl, offset=skip)
    stock, aprod, cum, bd, d, cost, tmin, days = (fb.reg(cx.t('f64')) for _ in range(8))
    fb.op('Mov', dst=stock, src=b.call('ent.Faction.getResource', x, b.const('i32', 6)))
    fb.op('Mov', dst=aprod, src=b.call('ent.Faction.getCachedResNetProd', x, b.const('i32', 6)))
    ok = _uid('vha')
    fb.op('JSGte', a=aprod, b=_ratio(fb, b, 0.01), offset=ok)
    fb.op('Mov', dst=aprod, src=_ratio(fb, b, 0.01))
    fb.label(ok)
    stk = fb.reg(cx.t('f64'))  # the public Authority ledger (VH_STK), brought forward by the income since the last scan
    if pub:
        sn_ = _uid('vhsn')
        fb.op('Mov', dst=stk, src=stock)  # the first scan: the match's START stock (60 in a normal match, 500 in a killplan; nothing is spent yet)
        sv_ = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, VH_STK), fb.dyn(x))
        fb.op('JNull', reg=sv_, offset=sn_)
        fb.op('SafeCast', dst=stk, src=sv_)
        tv_, dt_ = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, VH_STT), fb.dyn(x)), fb.reg(cx.t('f64'))
        fb.op('JNull', reg=tv_, offset=sn_)
        fb.op('SafeCast', dst=dt_, src=tv_)
        fb.op('Sub', dst=dt_, a=t, b=dt_)
        fb.op('SDiv', dst=dt_, a=dt_, b=b.const('f64', DAY))
        fb.op('Mul', dst=dt_, a=dt_, b=aprod)
        fb.op('Add', dst=stk, a=stk, b=dt_)
        fb.op('JSLte', a=stk, b=b.const('f64', VH_AUTH_CAP), offset=sn_)
        fb.op('Mov', dst=stk, src=b.const('f64', VH_AUTH_CAP))
        fb.label(sn_)
    fb.op('Mov', dst=cum, src=b.const('f64', 0))
    j, i2 = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    we, ae, ve = (fb.reg(cx.t('ent.Entity')) for _ in range(3))
    picked = []
    due = _fac_map(fb, b, cx, VH_DUE + sfx, x)  # village -> the earliest landing game time forecast for x (the overdue clock below)
    seen = _fac_map(fb, b, cx, VH_SEEN + sfx, x)  # village -> game time x's capture of it was last seen executing
    paid = _fac_map(fb, b, cx, VH_PAID, x) if pub else None  # village -> game time its running capture was charged to the ledger
    ckm, uam, pkm = fb.reg(cx.t('i32')), fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))  # what decided each slot's day; the Peaceful slots (logged by `vheg`)
    fb.op('Mov', dst=pkm, src=b.const('i32', 0))
    fb.op('Mov', dst=ckm, src=b.const('i32', 0))
    fb.op('Mov', dst=uam, src=b.const('i32', 0))
    # the villages still to take (not ours, not a main base): the continuing captures past the slots stop when none remain
    nfree, cmax = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=nfree, src=b.const('f64', 0))
    nown = fb.reg(cx.t('f64'))  # the villages x owns (public scan: a rise is a landed capture)
    fb.op('Mov', dst=nown, src=b.const('f64', 0))
    fb.op('Mov', dst=cmax, src=b.const('f64', 0))
    fb.op('Mov', dst=j, src=b.const('i32', 0))
    fl, fd = _uid('vhfl'), _uid('vhfd')
    from rules.annex.eligibility import emit_peace_block, emit_target_block  # lazy: annex/__init__ imports hegfinish
    b.loop_head(fl)
    fb.op('JSGte', a=j, b=b.field(vl, 'length'), offset=fd)
    fw = b.cast(b.call('hl.types.ArrayObj.getDyn', vl, j), 'ent.Structure')
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=fw, offset=fl)
    fb.op('Mov', dst=we, src=fw)
    if pub:
        own_n = _uid('vhow')
        fb.op('JNotEq', a=b.call('ent.Entity.get_owner', we), b=x, offset=own_n)
        fb.op('Add', dst=nown, a=nown, b=b.const('f64', 1))
        fb.op('JAlways', offset=fl)
        fb.label(own_n)
    else:
        fb.op('JEq', a=b.call('ent.Entity.get_owner', we), b=x, offset=fl)
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', fw), offset=fl)
    vf_cnt, vf_mb = _uid('vhfc'), _uid('vhfm')
    _exec_public(fb, b, cx, x, fw, vf_cnt)  # keep public executing captures so _tail subtracts their slot accurately
    emit_target_block(fb, b, cx, we, vf_mb, fac=x)
    fb.op('JAlways', offset=vf_cnt)
    fb.label(vf_mb)
    _pannex_holder(fb, b, cx, x, fl)
    emit_peace_block(fb, b, cx, we, fl, check_owner=True)  # blocked for both routes: must not reappear in _tail
    fb.label(vf_cnt)
    fb.op('Add', dst=nfree, a=nfree, b=b.const('f64', 1))
    fb.op('JAlways', offset=fl)
    fb.label(fd)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, VH_FREE + sfx), fb.dyn(x), fb.dyn(nfree))
    if pub:  # a village gained since the last public scan is a capture: the faction's pace is read off what it really landed
        ow1, pf = _uid('vhwn'), fb.reg(cx.t('f64'))
        omap = _global_map(fb, b, cx, VH_OWN)
        pv = b.call('haxe.ds.ObjectMap.get', omap, fb.dyn(x))
        fb.op('JNull', reg=pv, offset=ow1)
        fb.op('SafeCast', dst=pf, src=pv)
        fb.op('JSLte', a=nown, b=pf, offset=ow1)
        b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, VH_ACT), fb.dyn(x), fb.dyn(t))
        fb.label(ow1)
        b.call('haxe.ds.ObjectMap.set', omap, fb.dyn(x), fb.dyn(nown))
    # per slot, what the public Authority queue below reads (`_guess_queue`): a guess slot's flag, cost, Hegemony, the walk and the siege
    # days, whether it is taken Peacefully; all 0 for a live slot and an empty one
    q_g, q_pe = ([fb.reg(cx.t('i32')) for _ in VH_CAPS] for _ in range(2))
    q_c, q_v, q_w, q_s = ([fb.reg(cx.t('f64')) for _ in VH_CAPS] for _ in range(4))
    for r_ in q_g + q_pe:
        fb.op('Mov', dst=r_, src=b.const('i32', 0))
    for r_ in q_c + q_v + q_w + q_s:
        fb.op('Mov', dst=r_, src=b.const('f64', 0))
    bv = fb.reg(cx.t('f64'))  # Hegemony of the slot's current best candidate (a tie on the day goes to the dearer village)
    from rules.siege import emit_besieged, emit_fc_bar, emit_fc_ratio, siege_window  # here: rules/siege.py imports this module
    pw_bar, pw_r, pw_o, pw_h, pw_t, pw_c = (fb.reg(cx.t('f64')) for _ in range(6))  # the power test of a candidate (below)
    pwf = _fac_map(fb, b, cx, VH_WEAK, x)  # village -> game time of the scan that judged it too weak for x
    fb.op('Mov', dst=pw_t, src=b.const('f64', siege_window('Annex')))
    for k, name in enumerate(VH_CAPS):
        name = name + sfx
        best = fb.reg(cx.t('ent.Structure'))
        fb.op('Null', dst=best)
        fb.op('Mov', dst=bd, src=b.const('f64', 10 ** 9))
        fb.op('Mov', dst=bv, src=b.const('f64', 0))
        fb.op('Mov', dst=j, src=b.const('i32', 0))
        lp, sdone, none, adone, have, mine = (_uid(p) for p in ('vhj', 'vhd', 'vhx', 'vhz', 'vhh', 'vhmi'))
        b.loop_head(lp)
        fb.op('JSGte', a=j, b=b.field(vl, 'length'), offset=sdone)
        w = b.cast(b.call('hl.types.ArrayObj.getDyn', vl, j), 'ent.Structure')
        fb.op('Incr', dst=j)
        fb.op('JNull', reg=w, offset=lp)
        fb.op('Mov', dst=we, src=w)
        fb.op('JEq', a=b.call('ent.Entity.get_owner', we), b=x, offset=mine)  # neutral and enemy villages, not our own
        fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', w), offset=lp)
        for ex in picked:
            fb.op('JEq', a=w, b=ex, offset=lp)
        mil_ok = fb.reg(cx.t('bool'))
        fb.op('Bool', dst=mil_ok, value=True)
        vmb, vmd, vmok, vmp = (_uid(p_) for p_ in ('vhmb', 'vhmd', 'vhmo', 'vhmp'))
        emit_target_block(fb, b, cx, we, vmb, fac=x)
        fb.op('JAlways', offset=vmd)
        fb.label(vmb)
        fb.op('Bool', dst=mil_ok, value=False)
        _peace_ok(fb, b, cx, x, w, lp)  # blocked militarily and peacefully: skip before ranking
        fb.label(vmd)
        # the candidate with the soonest landing, not the nearest to the main base (that missed Rab-mur: a cheap neutral village 384
        # from the army that Fremen took in 3.8 days while the three nearest were costly enemy villages, c 38 / 19 / 37): days =
        # max(the nearest army's straight walk, the Authority wait for its own cost on top of the picks before it) + the siege.
        # The public picture's candidate choice has no Authority term (a rival's stock is intel: information AuthorityStock); the
        # slot's own days below do (income-based, the stock is the public ledger VH_STK)
        vnoa, vh2, nm_, ok2, occ2 = (_uid(p_) for p_ in ('vhna', 'vhn2', 'vhnm', 'vhok', 'vhoc'))
        fb.op('Mov', dst=d, src=b.const('f64', 10 ** 9))
        fb.op('JFalse', cond=mil_ok, offset=vmp)
        arr_, alen_ = _my_armies(fb, b, x, vnoa)
        ap_ = _army_loop(fb, b, arr_, alen_, i2, nm_, vnoa)
        fb.op('Mov', dst=ae, src=ap_)
        fb.op('Mov', dst=days, src=b.call('ent.Entity.getDistTo', ae, we))
        fb.op('JSGte', a=days, b=d, offset=nm_)
        fb.op('Mov', dst=d, src=days)
        fb.op('JAlways', offset=nm_)
        fb.label(vnoa)
        fb.op('JSLt', a=d, b=b.const('f64', 10 ** 8), offset=vh2)
        fb.op('Mov', dst=d, src=b.call('ent.Entity.getDistTo', me, we))  # no army: from the main base
        fb.label(vh2)
        fb.op('SDiv', dst=d, a=d, b=b.const('f64', CONTEST_SPD * DAY))
        if not pub:
            fb.op('Mov', dst=cost, src=_annex_cost(fb, b, cx, w, x))
            fb.op('Add', dst=cost, a=cost, b=cum)
            fb.op('Sub', dst=cost, a=cost, b=stock)
            fb.op('SDiv', dst=cost, a=cost, b=aprod)
            fb.op('JSGte', a=d, b=cost, offset=ok2)
            fb.op('Mov', dst=d, src=cost)
            fb.label(ok2)
        fb.op('Mov', dst=days, src=_ratio(fb, b, ANNEX_DAYS))
        fb.op('JNull', reg=b.call('ent.Entity.get_owner', we), offset=occ2)
        fb.op('Mov', dst=days, src=_ratio(fb, b, OCCUPY_DAYS))
        fb.label(occ2)
        fb.op('Add', dst=d, a=d, b=days)
        fb.label(vmp)
        if not pub:
            fb.op('JTrue', cond=mil_ok, offset=vmok)
            fb.op('Mov', dst=cost, src=_annex_cost(fb, b, cx, w, x))
            fb.op('Add', dst=cost, a=cost, b=cum)
            fb.op('Sub', dst=cost, a=cost, b=stock)
            fb.op('SDiv', dst=cost, a=cost, b=aprod)
            fb.label(vmok)
        # a faction with the Peaceful Annexation (Atreides) takes a neutral village with no army: the Authority wait (`cost`, the
        # own picture only) + PA_DAYS, whichever lands sooner than the army route (killplan 20261218-005819: Kul-Al'nin, Qadram,
        # Aldalus, Damwahad, Aranin were taken so, 5 ArmySiege in the whole match)
        pn_ = _uid('vhpn')
        _peace_ok(fb, b, cx, x, w, pn_)
        fb.op('Mov', dst=days, src=b.const('f64', 0))
        if not pub:
            fb.op('JSLt', a=cost, b=b.const('f64', 0), offset=pn_ + 'z')
            fb.op('Mov', dst=days, src=cost)
            fb.label(pn_ + 'z')
        fb.op('Add', dst=days, a=days, b=b.const('f64', PA_DAYS))
        fb.op('JSGte', a=days, b=d, offset=pn_)
        fb.op('Mov', dst=d, src=days)
        fb.label(pn_)
        # the soonest landing; a tie on the day (every Peaceful candidate lands PA_DAYS out in the public picture) goes to the village
        # worth more Hegemony, so a special region's village is in the slots, not whichever village comes first in the array
        # (killplan 100309 g2640-2830: Marnit's slot moved 1 -> 3 as the armies moved, `fin` 13 -> 31)
        tk_ = _uid('vhtk')
        fb.op('JSGt', a=d, b=bd, offset=lp)
        # the power test the launch uses: a village x's armies cannot take is no capture that lands in days (match 20261218-164535:
        # Fremen's slots sat on enemy villages held by 1.1-1.9M against its 0.3-0.5M, c1 1 day for ~1100 s, `fin` 6 against the real
        # 63, and the others read the phantom race). A Peaceful Annexation takes no siege, so it needs no test; an enemy village is
        # judged at the launch gate's bar (`sfc`, siege.emit_fc_bar), a neutral one at the siege keep's (`sinc`), a village another
        # faction besieges is refused, as the Annex pick's power drop reads them (rules/annex/powerdrop.py)
        pw_no, pw_ok, pw_nb, pw_fc = (_uid(p_) for p_ in ('vhpn', 'vhpo', 'vhpb', 'vhpf'))
        _peace_ok(fb, b, cx, x, w, pw_no)
        fb.op('JAlways', offset=pw_ok)
        fb.label(pw_no)
        pw_ow = b.call('ent.Entity.get_owner', we)
        fb.op('JNull', reg=pw_ow, offset=pw_nb + 'n')
        # judged too weak at this scan already (an earlier slot, or the other picture of the same scan: one answer per village per scan)
        pw_pv, pw_cn = b.call('haxe.ds.ObjectMap.get', pwf, fb.dyn(we)), _uid('vhpc')
        fb.op('JNull', reg=pw_pv, offset=pw_cn)
        fb.op('SafeCast', dst=pw_c, src=pw_pv)
        fb.op('JSGte', a=pw_c, b=t, offset=lp)
        fb.label(pw_cn)
        emit_besieged(fb, b, cx, x, w, pw_nb)
        fb.op('JAlways', offset=lp)  # besieged by another faction: the launch gate refuses it
        fb.label(pw_nb)
        emit_fc_bar(fb, b, cx, x, None, pw_bar)
        fb.op('JAlways', offset=pw_fc)
        fb.label(pw_nb + 'n')
        fb.op('Mov', dst=pw_bar, src=_ratio(fb, b, SIEGE_KEEP_BAR))
        fb.label(pw_fc)
        emit_fc_ratio(fb, b, cx, helpers, x, we, pw_t, pw_r, pw_o, pw_h, pw_ok)  # no reading: it stays
        fb.op('JSGte', a=pw_r, b=pw_bar, offset=pw_ok)
        b.call('haxe.ds.ObjectMap.set', pwf, fb.dyn(we), fb.dyn(t))
        fb.op('JAlways', offset=lp)
        fb.label(pw_ok)
        fb.op('JSLt', a=d, b=bd, offset=tk_)
        cv_ = _village_value(fb, b, cx, we, vv)
        fb.op('JSLte', a=cv_, b=bv, offset=lp)
        fb.op('Mov', dst=bv, src=cv_)
        fb.op('JAlways', offset=tk_ + 'e')
        fb.label(tk_)
        fb.op('Mov', dst=bv, src=_village_value(fb, b, cx, we, vv))
        fb.label(tk_ + 'e')
        fb.op('Mov', dst=bd, src=d)
        fb.op('Mov', dst=best, src=w)
        fb.op('JAlways', offset=lp)
        fb.label(mine)  # ours: the capture landed, its overdue clock ends (a village lost again starts a new one)
        b.call('haxe.ds.ObjectMap.remove', due, fb.dyn(we))
        b.call('haxe.ds.ObjectMap.remove', seen, fb.dyn(we))
        if pub:
            b.call('haxe.ds.ObjectMap.remove', paid, fb.dyn(we))
        fb.op('JAlways', offset=lp)
        fb.label(sdone)
        # a capture x is executing (a live Annex order, or its Annex occupation running) comes first, whatever the village's
        # distance: its days are the order's walk + the rest of the siege, not the model's (a guess 18 days off while the
        # Annex landed 0.8 days later: killplan 20261217-223720 Fremen on Rab-mur)
        lbest, lbd = fb.reg(cx.t('ent.Structure')), fb.reg(cx.t('f64'))
        lpk, pw, pd = fb.reg(cx.t('i32')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
        _live_annex(fb, b, cx, helpers, x, st, picked, lbest, lbd, lpk, t, orders=not pub)
        guess, tail, lpaid, nodue = _uid('vhgs'), _uid('vhtl'), _uid('vhlp'), _uid('vhnd')
        fb.op('JNull', reg=lbest, offset=guess)
        fb.op('Mov', dst=best, src=lbest)
        fb.op('Mov', dst=ve, src=lbest)
        fb.op('Mov', dst=cost, src=_annex_cost(fb, b, cx, lbest, x))
        lpc_, lpa_ = _uid('vhlc'), _uid('vhla')
        fb.op('JNotEq', a=lpk, b=b.const('i32', 0), offset=lpa_)  # an Annex occupation: what its start paid (`_paid_annex`)
        pdl_ = _paid_annex(fb, b, cx, x, lbest)
        fb.op('JSLte', a=pdl_, b=b.const('f64', 0), offset=lpc_)
        fb.op('Mov', dst=cost, src=pdl_)
        fb.op('JAlways', offset=lpc_)
        fb.label(lpa_)
        fb.op('JEq', a=lpk, b=b.const('i32', 0), offset=lpc_)  # a running Peaceful Annexation paid its own price (the ability's, not the Annex cost)
        pcl_ = _pa_auth_cost(fb, b, cx, x, lbest)
        fb.op('JSLte', a=pcl_, b=b.const('f64', 0), offset=lpc_)
        fb.op('Mov', dst=cost, src=pcl_)
        fb.label(lpc_)
        if pub:  # the capture's cost leaves the public ledger the first time it is seen running (never twice; a landed village's mark goes at `mine`)
            pj_ = _uid('vhpj')
            fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', paid, fb.dyn(ve)), offset=pj_)
            b.call('haxe.ds.ObjectMap.set', paid, fb.dyn(ve), fb.dyn(t))
            fb.op('Sub', dst=stk, a=stk, b=cost)
            fb.op('JSGte', a=stk, b=b.const('f64', 0), offset=pj_)
            fb.op('Mov', dst=stk, src=b.const('f64', 0))
            fb.label(pj_)
        lpe = _uid('vhpe')
        fb.op('JNotEq', a=lpk, b=b.const('i32', 0), offset=lpe)  # a running Peaceful Annexation: paid when it started
        if not pub:  # its Authority is spent (or about to be): the guesses behind it wait for the rest (public: a running occupation is paid, and idle restarts there)
            fb.op('Add', dst=cum, a=cum, b=cost)
        lsg = b.field(lbest, 'siege')
        fb.op('JNull', reg=lsg, offset=lpaid)
        fb.op('JSGt', a=b.call('ent.comp.SiegeComponent.getOccupationActionProgress', lsg), b=b.const('f64', 0), offset=lpaid)
        fb.op('Sub', dst=days, a=cost, b=stock)  # nothing paid yet: the Authority wait of its own cost
        fb.op('SDiv', dst=days, a=days, b=aprod)
        fb.op('JSLte', a=days, b=lbd, offset=lpaid)
        fb.op('Mov', dst=lbd, src=days)
        fb.op('Add', dst=uam, a=uam, b=b.const('i32', 1 << k))
        fb.op('JAlways', offset=lpaid)
        fb.label(lpe)
        fb.op('Add', dst=pkm, a=pkm, b=b.const('i32', 1 << k))
        fb.label(lpaid)
        fb.op('Mul', dst=days, a=lbd, b=b.const('f64', DAY))
        fb.op('Add', dst=days, a=days, b=t)
        lvk = fb.reg(cx.t('i32'))
        fb.op('Mov', dst=lvk, src=b.const('i32', 1))
        b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, VH_LIVE[k] + sfx), fb.dyn(x), fb.dyn(lvk))
        if pub:  # an Annex occupation / Peaceful Annexation of x is running: it is capturing now
            b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, VH_ACT), fb.dyn(x), fb.dyn(t))
        fb.op('JAlways', offset=tail)
        fb.label(guess)
        b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, VH_LIVE[k] + sfx), fb.dyn(x))
        fb.op('JNull', reg=best, offset=none)
        # Authority wait for the cumulative cost, the nearest army's arrival, the Annex siege itself
        fb.op('Mov', dst=q_g[k], src=b.const('i32', 1))
        fb.op('Mov', dst=cost, src=_annex_cost(fb, b, cx, best, x))
        pcn_ = _uid('vhgc')  # a village the faction can take Peacefully is bought at the ability's price (Atreides takes villages so)
        _peace_ok(fb, b, cx, x, best, pcn_)
        pcg_ = _pa_auth_cost(fb, b, cx, x, best)
        fb.op('JSLte', a=pcg_, b=b.const('f64', 0), offset=pcn_)
        fb.op('Mov', dst=cost, src=pcg_)
        fb.label(pcn_)
        fb.op('Add', dst=cum, a=cum, b=cost)
        fb.op('Mov', dst=q_c[k], src=cost)
        fb.op('Sub', dst=days, a=cum, b=stock)
        fb.op('SDiv', dst=days, a=days, b=aprod)
        if pub:
            # the public picture's Authority term: the faction's INCOME is public (`getCachedResNetProd`, as `_tail` reads it) and its
            # stock is the public ledger `stk` (VH_STK: income in, the Annex cost of every capture seen running out), so the wait is
            # (cumulative cost - ledger) / income. An income-bound faction (Atreides killplan 20261218-091121: 8-9 Authority a day, a
            # village per ~16-20 days, the stock 3-50 right after each purchase) lands its guesses one after the other, not together
            fb.op('Sub', dst=days, a=cum, b=stk)
            fb.op('SDiv', dst=days, a=days, b=aprod)
        fb.op('Mov', dst=pw, src=days)
        fb.op('Mov', dst=ve, src=best)
        fb.op('Mov', dst=tmin, src=b.const('f64', 10 ** 9))
        arr, alen = _my_armies(fb, b, x, adone)
        nm = _uid('vhm')
        ap = _army_loop(fb, b, arr, alen, i2, nm, adone)
        fb.op('Mov', dst=ae, src=ap)
        fb.op('Call3', dst=d, fun=helpers['eta'], arg0=x, arg1=ae, arg2=ve)
        fb.op('JSGte', a=d, b=tmin, offset=nm)
        fb.op('Mov', dst=tmin, src=d)
        fb.op('JAlways', offset=nm)
        fb.label(adone)
        fb.op('JSLt', a=tmin, b=b.const('f64', 10 ** 8), offset=have)
        fb.op('Call3', dst=tmin, fun=helpers['eta'], arg0=x, arg1=me, arg2=ve)  # no army: from the main base
        fb.label(have)
        fb.op('SDiv', dst=tmin, a=tmin, b=b.const('f64', DAY))
        fb.op('Mov', dst=q_w[k], src=tmin)
        gate = _uid('vhg')
        fb.op('JSGte', a=days, b=tmin, offset=gate)
        fb.op('Mov', dst=days, src=tmin)
        fb.label(gate)
        # the siege itself: an enemy village's Annex takes OCCUPY_DAYS, a neutral one's ANNEX_DAYS
        sd, occ = fb.reg(cx.t('f64')), _uid('vhoc')
        fb.op('Mov', dst=sd, src=_ratio(fb, b, ANNEX_DAYS))
        fb.op('JNull', reg=b.call('ent.Entity.get_owner', ve), offset=occ)
        fb.op('Mov', dst=sd, src=_ratio(fb, b, OCCUPY_DAYS))
        fb.label(occ)
        fb.op('Add', dst=days, a=days, b=sd)
        fb.op('Mov', dst=q_s[k], src=sd)
        gmb, gmd = _uid('vhgb'), _uid('vhgd')
        emit_target_block(fb, b, cx, ve, gmb, fac=x)
        fb.op('JAlways', offset=gmd)
        fb.label(gmb)
        fb.op('Mov', dst=days, src=b.const('f64', 10 ** 9))
        fb.op('Mov', dst=q_w[k], src=b.const('f64', 10 ** 9))  # military blocked: _guess_queue must take peaceful route
        fb.label(gmd)
        pn2 = _uid('vhq')  # the Peaceful route (Atreides): the Authority wait + PA_DAYS, no army walk; the sooner of the two
        _peace_ok(fb, b, cx, x, best, pn2)
        fb.op('Mov', dst=q_pe[k], src=b.const('i32', 1))
        fb.op('Mov', dst=pd, src=pw)
        fb.op('JSGte', a=pd, b=b.const('f64', 0), offset=pn2 + 'z')
        fb.op('Mov', dst=pd, src=b.const('f64', 0))
        fb.label(pn2 + 'z')
        fb.op('Add', dst=pd, a=pd, b=b.const('f64', PA_DAYS))
        fb.op('JSGte', a=pd, b=days, offset=pn2)
        fb.op('Mov', dst=days, src=pd)
        if not pub:  # the public picture marks it in `_guess_queue`, from the days it recomputes
            fb.op('Add', dst=pkm, a=pkm, b=b.const('i32', 1 << k))
        fb.label(pn2)
        fb.op('Mul', dst=days, a=days, b=b.const('f64', DAY))
        fb.op('Add', dst=days, a=days, b=t)
        fb.op('JAlways', offset=nodue)  # a guess has no overdue clock (see below)
        fb.label(tail)
        # a landing time is a lower bound (the model sees no defender, no retake): one that has passed without the village
        # turning ours shows an opposition, so the capture is no nearer than the time it is already overdue. Only for a capture
        # that is EXECUTING (a live order or a running occupation that has not succeeded: that is the opposition). A guess is a
        # village nobody is taking yet: its landing passing says the faction has not picked it, not that it is blocked, and the
        # clock made every unpicked guess recede at 1 day per day (Atreides c1 21 -> 29 d and c2 52 -> 62 d over g2030-2280 with no
        # live slot, so the finish counted taxes only and read 105 d at g2100 for a real 53: killplan 20261218-000633)
        # ... and only one executed without a break: a capture not seen executing for VH_SEEN_GAP (its order was cancelled, the
        # village is still not ours) starts a new clock, else the old forecast reads as days overdue the moment it is ordered again
        l0, od = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
        ls = b.call('haxe.ds.ObjectMap.get', seen, fb.dyn(ve))
        fresh, stamp = _uid('vhfs'), _uid('vhst')
        fb.op('JNull', reg=ls, offset=fresh)
        fb.op('SafeCast', dst=l0, src=ls)
        fb.op('Sub', dst=od, a=t, b=l0)
        fb.op('JSLte', a=od, b=b.const('f64', VH_SEEN_GAP), offset=stamp)
        fb.label(fresh)
        b.call('haxe.ds.ObjectMap.remove', due, fb.dyn(ve))
        fb.label(stamp)
        b.call('haxe.ds.ObjectMap.set', seen, fb.dyn(ve), fb.dyn(t))
        dcur = b.call('haxe.ds.ObjectMap.get', due, fb.dyn(ve))
        setn, dn = _uid('vhdn'), _uid('vhdd')
        fb.op('JNull', reg=dcur, offset=setn)
        fb.op('SafeCast', dst=l0, src=dcur)
        fb.op('JSGt', a=l0, b=days, offset=setn)  # forecast earlier than any before: the clock restarts there
        fb.op('Sub', dst=od, a=t, b=l0)
        fb.op('JSLte', a=od, b=b.const('f64', 0), offset=dn)
        fb.op('Add', dst=od, a=od, b=t)
        fb.op('JSGte', a=days, b=od, offset=dn)
        fb.op('Mov', dst=days, src=od)
        fb.op('Add', dst=ckm, a=ckm, b=b.const('i32', 1 << k))
        fb.op('JAlways', offset=dn)
        fb.label(setn)
        b.call('haxe.ds.ObjectMap.set', due, fb.dyn(ve), fb.dyn(days))
        fb.label(dn)
        fb.label(nodue)
        cmk = _uid('vhcm')
        fb.op('JSLte', a=cost, b=cmax, offset=cmk)  # the dearest slot's cost: what the next village past the slots costs at least
        fb.op('Mov', dst=cmax, src=cost)
        fb.label(cmk)
        # what it adds: the village, plus a special region's bonus (its region's aiWeight, as rules/annex/valuation.py)
        val = _village_value(fb, b, cx, ve, vv)
        fb.op('Mov', dst=q_v[k], src=val)
        b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, name), fb.dyn(x), fb.dyn(days))
        b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, VH_UIDS[k] + sfx), fb.dyn(x),
               fb.dyn(b.cast(fb.get(ve, '__uid'), 'i32')))
        b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, VH_VIL[k] + sfx), fb.dyn(x), fb.dyn(ve))
        b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, VH_VALS[k] + sfx), fb.dyn(x), fb.dyn(val))
        picked.append(best)
        nxt = _uid('vhk')
        fb.op('JAlways', offset=nxt)
        fb.label(none)
        _clear_slot(fb, b, cx, x, k, sfx)
        fb.label(nxt)
    if pub:
        _guess_queue(fb, b, cx, x, t, stk, aprod, pkm, sfx, q_g, q_pe, q_c, q_v, q_w, q_s)
        b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, VH_STK), fb.dyn(x), fb.dyn(stk))
        b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, VH_STT), fb.dyn(x), fb.dyn(t))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, VH_CKM + sfx), fb.dyn(x), fb.dyn(ckm))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, VH_UAM + sfx), fb.dyn(x), fb.dyn(uam))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, VH_PKM + sfx), fb.dyn(x), fb.dyn(pkm))
    cm0 = _uid('vhcz')
    cmap = _global_map(fb, b, cx, VH_COST + sfx)
    fb.op('JSGt', a=cmax, b=b.const('f64', 0), offset=cm0)
    b.call('haxe.ds.ObjectMap.remove', cmap, fb.dyn(x))
    fb.op('JAlways', offset=cm0 + 'e')
    fb.label(cm0)
    b.call('haxe.ds.ObjectMap.set', cmap, fb.dyn(x), fb.dyn(cmax))
    fb.label(cm0 + 'e')


def emit_heg_finish(fb, b, cx, helpers, x, st, t, h, prod, fin, win):
    """Emit, in the observation pass for faction register `x`: fin (f64 register, set to -1 first by the caller) = days
    until `x` reaches `win` hegemony. The passive part is the cached net production only (no past tax jump in the rate,
    so the next tax is not added twice); steps are the next payable spice taxes (the report date from
    `SpiceReport.getNextReportDate`, then every VH_PERIOD days; payable = the Spice stock covers `Contracts.getOutValue`;
    VH_TAX each; the next VH_TAXES as steps, the reports after them as a rate, `_bisect`) and the captures (neutral 1.5 days, enemy 6; a special region adds VH_SPECIAL) that land by then (`_scan_captures`, every VH_T s): a capture that lands after
    the finish counts for nothing, so a plan that needed it is dropped by construction (its Authority stays unreserved
    here; the Annex focus / goal hold own any reservation). Writes `fin` (-1 stays on any failure: the caller falls back
    to the rate formula), map `vhfin0` (the same without captures), map `vhtx` (game time of the next payable tax) and logs `vheg`
    (c1-c3 landing days, w1-w3 the Hegemony each capture adds, `sk` the public Authority ledger; a slot's verdict is 1 when the finish without that capture
    alone is later; `lv` / `lq` the masks of the own / public slots with a LIVE Annex behind them, `fr` the faction's own finish:
    `fin` is the PUBLIC one, from maps `...p` (`_scan_captures(pub=True)`: occupations running, no order read, the model day on the rest)). A slot is filled first by the captures x is
    executing (`_live_annex`: its Annex orders in Preparation..Action, its Annex occupations running), then by the nearest
    villages (`_scan_captures`' Authority-wait model, a guess).
    Captures go on past the listed slots (`_tail`: from the last slot's landing, the slower of one village per VH_ORDER_GAP and
    what the Authority income pays for at the dearest slot's Annex cost, at most the free villages left; not in `vhfin0`), and a guess slot has no overdue clock (only an executing capture does; see `_scan_captures`).
    Not run at all when the game blocks the Hegemony victory (rules/bkill.py `eh` false, logged `vplan` `en` without bit 1: a
    Political-only scenario): no `vheg` row, no `vhtx` / `vhfin0` / capture-slot maps; every reader treats an absent key as none."""
    guard = fb.try_()
    end = _uid('vhe')
    scan_done = _uid('vhsd')
    vv = _heg_val(fb, b, cx, x, 'ControlledRegions', VH_VILLAGE)  # the running map's village / tax value, not the Medium figure
    tax = _heg_val(fb, b, cx, x, 'ImperialTaxPaid', VH_TAX)
    _drop_landed(fb, b, cx, x)  # before the scan throttle: a landing forces the scan below
    _charge_uhq(fb, b, cx, x, st)  # every pass (the scan below brings the ledger forward by income, then reads it)
    _throttle(fb, b, cx, 'vhscan', x, VH_T, scan_done)
    _scan_captures(fb, b, cx, helpers, x, st, t, scan_done, vv)  # x's own picture (its orders count)
    _scan_captures(fb, b, cx, helpers, x, st, t, scan_done, vv, pub=True)  # the public picture (no order read)
    fb.label(scan_done)
    # days since x last captured (public), logged as `ix`; the public scan's stock estimate reads the same clock (VH_ACT). The first pass starts it.
    idle, ac_ = fb.reg(cx.t('f64')), _uid('vhac')
    fb.op('Mov', dst=idle, src=b.const('f64', 0))
    amap = _global_map(fb, b, cx, VH_ACT)
    av = b.call('haxe.ds.ObjectMap.get', amap, fb.dyn(x))
    fb.op('JNotNull', reg=av, offset=ac_)
    b.call('haxe.ds.ObjectMap.set', amap, fb.dyn(x), fb.dyn(t))
    fb.op('JAlways', offset=ac_ + 'e')
    fb.label(ac_)
    fb.op('SafeCast', dst=idle, src=av)
    fb.op('Sub', dst=idle, a=t, b=idle)
    fb.op('SDiv', dst=idle, a=idle, b=b.const('f64', DAY))
    fb.label(ac_ + 'e')
    pr = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=pr, src=prod)
    pok = _uid('vhp')
    fb.op('JSGte', a=pr, b=_ratio(fb, b, 0.001), offset=pok)
    fb.op('Mov', dst=pr, src=_ratio(fb, b, 0.001))
    fb.label(pok)
    # taxes: days to each (VH_BIG: not payable)
    tt = [fb.reg(cx.t('f64')) for _ in range(VH_TAXES)]
    for r_ in tt:
        fb.op('Mov', dst=r_, src=b.const('f64', VH_BIG))
    pay = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=pay, src=b.const('i32', 0))
    nd, owed, spice, q = (fb.reg(cx.t('f64')) for _ in range(4))
    notax = _uid('vhn')
    sr = b.field(st, 'spiceReport')
    fb.op('JNull', reg=sr, offset=notax)
    cm = b.call('ent.Faction.get_contractManager', x)
    fb.op('JNull', reg=cm, offset=notax)
    fb.op('Mov', dst=nd, src=b.call('logic.state.SpiceReport.getNextReportDate', sr))
    fb.op('Mov', dst=owed, src=b.call('logic.faction.Contracts.getOutValue', cm))
    fb.op('Mov', dst=spice, src=b.call('ent.Faction.getResource', x, b.const('i32', 0)))
    fb.op('JSLte', a=owed, b=b.const('f64', 0), offset=notax)
    fb.op('JSLt', a=spice, b=owed, offset=notax)  # the stock does not cover it now: no tax is counted
    fb.op('Mov', dst=pay, src=b.const('i32', 1))
    fb.op('Sub', dst=q, a=nd, b=t)
    fb.op('SDiv', dst=q, a=q, b=b.const('f64', DAY))
    tok = _uid('vht')
    fb.op('JSGte', a=q, b=b.const('f64', 0), offset=tok)
    fb.op('Mov', dst=q, src=b.const('f64', 0))
    fb.label(tok)
    for k, r_ in enumerate(tt):
        fb.op('Add', dst=r_, a=q, b=b.const('f64', VH_PERIOD * k))
    fb.label(notax)
    # the next payable tax as a game time (map VH_TAXT, read by annex/focus.py: a village landing before it counts for it)
    txm, notx, txd = _global_map(fb, b, cx, VH_TAXT), _uid('vhtn'), _uid('vhtd')
    fb.op('JEq', a=pay, b=b.const('i32', 0), offset=notx)
    fb.op('Mul', dst=q, a=tt[0], b=b.const('f64', DAY))
    fb.op('Add', dst=q, a=q, b=t)
    b.call('haxe.ds.ObjectMap.set', txm, fb.dyn(x), fb.dyn(q))
    fb.op('JAlways', offset=txd)
    fb.label(notx)
    b.call('haxe.ds.ObjectMap.remove', txm, fb.dyn(x))
    fb.label(txd)
    # captures: days to each landing (VH_BIG: none)
    cd = [fb.reg(cx.t('f64')) for _ in VH_CAPS]
    for r_, name in zip(cd, VH_CAPS):
        cdone = _uid('vhq')
        fb.op('Mov', dst=r_, src=b.const('f64', VH_BIG))
        v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, name), fb.dyn(x))
        fb.op('JNull', reg=v, offset=cdone)
        fb.op('SafeCast', dst=r_, src=v)
        fb.op('Sub', dst=r_, a=r_, b=t)
        fb.op('SDiv', dst=r_, a=r_, b=b.const('f64', DAY))
        fb.op('JSGte', a=r_, b=b.const('f64', 0), offset=cdone)
        fb.op('Mov', dst=r_, src=b.const('f64', 0))
        fb.label(cdone)
    # what each capture adds (map VH_VALS: the village, + a special region's bonus)
    am = [fb.reg(cx.t('f64')) for _ in VH_CAPS]
    for r_, name in zip(am, VH_VALS):
        vdone = _uid('vhv')
        fb.op('Mov', dst=r_, src=vv)
        v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, name), fb.dyn(x))
        fb.op('JNull', reg=v, offset=vdone)
        fb.op('SafeCast', dst=r_, src=v)
        fb.label(vdone)
    # the PUBLIC picture's captures (maps `...p`: occupations running only, never an order): what every other faction reads
    cp = [fb.reg(cx.t('f64')) for _ in VH_CAPS]
    for r_, name in zip(cp, VH_CAPS):
        cdone = _uid('vhq')
        fb.op('Mov', dst=r_, src=b.const('f64', VH_BIG))
        v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, name + 'p'), fb.dyn(x))
        fb.op('JNull', reg=v, offset=cdone)
        fb.op('SafeCast', dst=r_, src=v)
        fb.op('Sub', dst=r_, a=r_, b=t)
        fb.op('SDiv', dst=r_, a=r_, b=b.const('f64', DAY))
        fb.op('JSGte', a=r_, b=b.const('f64', 0), offset=cdone)
        fb.op('Mov', dst=r_, src=b.const('f64', 0))
        fb.label(cdone)
    ap = [fb.reg(cx.t('f64')) for _ in VH_CAPS]
    for r_, name in zip(ap, VH_VALS):
        vdone = _uid('vhv')
        fb.op('Mov', dst=r_, src=vv)
        v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, name + 'p'), fb.dyn(x))
        fb.op('JNull', reg=v, offset=vdone)
        fb.op('SafeCast', dst=r_, src=v)
        fb.label(vdone)
    zero = b.const('f64', 0)
    f0, f1 = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    # past the listed slots the captures go on (`_tail`; own picture from its last slot, public below)
    tail_o = _tail(fb, b, cx, x, cd, vv, '')
    _bisect(fb, b, cx, h, pr, tt, cd, [zero] * len(cd), win, f0, tax)  # without any capture
    _bisect(fb, b, cx, h, pr, tt, cd, am, win, f1, tax, tail_o)  # with those that land in time
    # the finish without capture k alone: what that capture saves (its verdict below)
    fm = [fb.reg(cx.t('f64')) for _ in cd]
    for k, r_ in enumerate(fm):
        _bisect(fb, b, cx, h, pr, tt, cd, [zero if j == k else am[j] for j in range(len(cd))], win, r_, tax, tail_o)
    # the PUBLISHED finish (`fin`, read by every AI) is built from public state only: the taxes, and the captures of the public
    # picture (maps `vhc1p`..: no order of any faction is read). A running Annex occupation lands in its remaining siege days; any
    # other slot is a guess at its model day (walk + the Authority wait of the estimated stock + siege), no lag and no spacing: the
    # slots land in parallel when the stock covers them (killplan 061533 Fremen took three in 7 days). A faction that sits on its
    # Authority is an AI defect, not a pace to model (Atreides killplan 082449 g2440-3010: Built (73)), and a leader's finish must
    # read early rather than late. f1 above is x's OWN picture (its orders count): the slot verdicts, annex/focus.py and `fr`.
    lvm, lpm = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=lvm, src=b.const('i32', 0))
    fb.op('Mov', dst=lpm, src=b.const('i32', 0))
    for k in range(len(cp)):
        ons_, pon_ = _uid('vhk'), _uid('vhk')
        fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, VH_LIVE[k] + 'p'), fb.dyn(x)), offset=pon_)
        fb.op('Add', dst=lpm, a=lpm, b=b.const('i32', 1 << k))
        fb.label(pon_)
        fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, VH_LIVE[k]), fb.dyn(x)), offset=ons_)
        fb.op('Add', dst=lvm, a=lvm, b=b.const('i32', 1 << k))
        fb.label(ons_)
    fg = fb.reg(cx.t('f64'))
    _bisect(fb, b, cx, h, pr, tt, cp, ap, win, fg, tax, _tail(fb, b, cx, x, cp, vv, 'p'))
    fb.op('Mov', dst=fin, src=fg)
    # what the finish depends on: the taxes and captures landed by it, the captures it dropped
    tn, cn, cm_ = (fb.reg(cx.t('i32')) for _ in range(3))
    for r_ in (tn, cn, cm_):
        fb.op('Mov', dst=r_, src=b.const('i32', 0))
    for regs, cnt, miss in ((tt, tn, None), (cd, cn, cm_)):
        for r_ in regs:
            skip, late = _uid('vhk'), _uid('vhw')
            fb.op('JSGte', a=r_, b=b.const('f64', ETA_MAX), offset=skip)  # absent
            fb.op('JSGt', a=r_, b=f1, offset=late)
            fb.op('Add', dst=cnt, a=cnt, b=b.const('i32', 1))
            fb.op('JAlways', offset=skip)
            fb.label(late)
            if miss is not None:
                fb.op('Add', dst=miss, a=miss, b=b.const('i32', 1))
            fb.label(skip)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'vhfin0'), fb.dyn(x), fb.dyn(f0))
    sv = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=sv, a=f0, b=fg)
    # the verdict per capture slot, every pass (annex/focus.py reads it): 1 saves days (the finish without this capture alone
    # is later), 3 counted without a saving, 2 dropped (lands after the finish); none at all once the finish is reached
    # without any capture (f0 ~ 0: every capture would read late)
    for r_, stat, fk in zip(cd, VH_STAT, fm):
        absent, late, done_, fin_ = _uid('vva'), _uid('vvl'), _uid('vvd'), _uid('vvf')
        mp = _global_map(fb, b, cx, stat)
        fb.op('JSGte', a=r_, b=b.const('f64', ETA_MAX), offset=absent)
        fb.op('JSLt', a=f0, b=_ratio(fb, b, 0.01), offset=absent)  # the finish is already reached (below the bisection step): no capture is late or saves
        fb.op('JSGt', a=r_, b=f1, offset=late)
        vr = fb.reg(cx.t('i32'))
        fb.op('Mov', dst=vr, src=b.const('i32', 1))
        sk = fb.reg(cx.t('f64'))
        fb.op('Sub', dst=sk, a=fk, b=f1)
        fb.op('JSGt', a=sk, b=_ratio(fb, b, 0.001), offset=done_)
        fb.op('Mov', dst=vr, src=b.const('i32', 3))
        fb.op('JAlways', offset=done_)
        fb.label(late)
        fb.op('Mov', dst=vr, src=b.const('i32', 2))
        fb.label(done_)
        b.call('haxe.ds.ObjectMap.set', mp, fb.dyn(x), fb.dyn(vr))
        fb.op('JAlways', offset=fin_)
        fb.label(absent)
        b.call('haxe.ds.ObjectMap.remove', mp, fb.dyn(x))
        fb.label(fin_)
    _throttle(fb, b, cx, 'vhegl', x, VH_LOG, end)
    row = [('f', fb.get(x, 'kind')), ('h', h), ('p%', pr), ('tx', fb.dyn(pay)), ('td', tt[0]), ('tn', fb.dyn(tn)),
           ('cn', fb.dyn(cn)), ('cm', fb.dyn(cm_)), ('c1', cd[0]), ('c2', cd[1]), ('c3', cd[2]), ('w1', am[0]), ('w2', am[1]), ('w3', am[2]), ('fin', fg),
           ('fin0', f0), ('sv', sv), ('fr', f1), ('lv', fb.dyn(lvm)), ('lq', fb.dyn(lpm)), ('ix', idle)]
    # the slot villages (`__uid`, the `id` of an entity in the log; -1 none) of the own and the public picture: what the leader contest
    # (capcontest.py) reads, so the slot choice can be checked against the captures that landed
    for pre, sf_ in (('u', ''), ('pu', 'p')):
        for k in range(len(VH_UIDS)):
            uk, un = fb.reg(cx.t('i32')), _uid('vhun')
            fb.op('Mov', dst=uk, src=b.const('i32', -1))
            uv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, VH_UIDS[k] + sf_), fb.dyn(x))
            fb.op('JNull', reg=uv, offset=un)
            fb.op('SafeCast', dst=uk, src=uv)
            fb.label(un)
            row.append((f'{pre}{k + 1}', fb.dyn(uk)))
    skr, skn = fb.reg(cx.t('f64')), _uid('vhsk')  # the public Authority ledger (-1: none yet)
    fb.op('Mov', dst=skr, src=b.const('f64', -1))
    skv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, VH_STK), fb.dyn(x))
    fb.op('JNull', reg=skv, offset=skn)
    fb.op('SafeCast', dst=skr, src=skv)
    fb.label(skn)
    row.append(('sk', skr))
    for nm_, r_ in (('ck', VH_CKM), ('ua', VH_UAM), ('pk', VH_PKM), ('pq', VH_PKM + 'p')):  # own / public picture's masks of the last scan (0: no scan yet)
        mk, mn = fb.reg(cx.t('i32')), _uid('vhmk')
        fb.op('Mov', dst=mk, src=b.const('i32', 0))
        mv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, r_), fb.dyn(x))
        fb.op('JNull', reg=mv, offset=mn)
        fb.op('SafeCast', dst=mk, src=mv)
        fb.label(mn)
        row.append((nm_, fb.dyn(mk)))
    _log_ev(fb, b, cx, helpers, 'vheg', row)
    fb.label(end)
    fb.end_try(guard)
