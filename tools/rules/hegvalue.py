"""Shared Hegemony resource index, CastleDB fallbacks, and runtime value lookup."""
from rules.common import _uid
from rules.game_data import game_rows

RES_HEGEMONY = 7          # resource sheet index of Hegemony (ent.Faction.getResource)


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
