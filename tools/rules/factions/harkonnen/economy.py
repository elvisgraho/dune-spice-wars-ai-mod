"""Budget Harkonnen Manpower for the army, manual Oppression and Offices of Order."""
from rules.common import DEN_RES_MP, RES_CP, RES_SOLARI, RES_WATER, _uid, game_rows
from rules.econ_util import _call_nulls
from rules.factions.common import is_faction

OFFICE = 'OppressionHeadquarter'
OO_MIN_MP_NET, OO_MIN_WAT_NET, OO_FIRST_W = 6.0, 4.0, 50.0  # MP after upkeep, Water before upkeep, first-copy bonus
OO_MP_UPKEEP = next(cost['qty'] for row in game_rows('building', False) if row['id'] == OFFICE
                    for cost in row['states'][0]['upkeep'] if cost['res'] == 'Manpower')
MP_REBUILD = 75.0  # enough stock for a manual cast and a heavy replacement
MP_REBUILD_CPF = 12  # protect the rebuild reserve from both manual casts and new upkeep
MP_TARGET_NET = 18.0  # a 20 MP cast every three days still leaves ~11/day for troops and healing


def needs_manpower(fb, b, cx, fac, stock, net):
    """Keep recruiting infrastructure competitive between losses, even at the CP cap."""
    done = _uid('hmp')
    need = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=need, value=False)
    is_faction(fb, b, cx, fac, 'Harkonnen', done)
    fb.op('JSGte', a=stock, b=b.const('f64', MP_REBUILD), offset=done)
    fb.op('JSGte', a=net, b=b.const('f64', MP_TARGET_NET), offset=done)
    fb.op('Bool', dst=need, value=True)
    fb.label(done)
    return need


def check_rebuild_capacity(fb, b, cx, fac, recruitment_count, base_limit, reject):
    """During a shortage, extend the late recruitment bonus only for an army rebuild."""
    cpf = b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_CP))
    fb.op('JSLt', a=cpf, b=b.const('f64', MP_REBUILD_CPF), offset=reject)
    # One extra Recruitment Office (+3 base, before village bonuses) per Office of Order (-6).
    offices = _call_nulls(fb, cx, 'ent.Faction.getUpgradeFactionCount', [fac, fb.string(OFFICE)])
    limit = fb.reg(cx.t('i32'))
    fb.op('Add', dst=limit, a=offices, b=b.const('i32', base_limit))
    fb.op('JSGte', a=recruitment_count, b=limit, offset=reject)


def check_office_budget(fb, b, cx, fac, ks, why, reject):
    """Apply the upkeep floors before either a free-slot pick or a replacement."""
    done, pending_check = _uid('oob'), _uid('oor')
    fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string(OFFICE))), b=b.const('i32', 0), offset=done)
    fb.op('Mov', dst=why, src=fb.string('office'))
    water = b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_WATER))
    fb.op('JSLt', a=water, b=b.const('f64', OO_MIN_WAT_NET), offset=reject)
    net = b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', DEN_RES_MP))
    fb.op('JSLt', a=net, b=b.const('f64', OO_MIN_MP_NET + OO_MP_UPKEEP), offset=reject)
    stock = b.call('ent.Faction.getResource', fac, b.const('i32', DEN_RES_MP))
    fb.op('JSGte', a=stock, b=b.const('f64', MP_REBUILD), offset=pending_check)
    # Don't create a production shortfall while saving up, or add upkeep mid-rebuild.
    fb.op('JSLt', a=net, b=b.const('f64', MP_TARGET_NET + OO_MP_UPKEEP), offset=reject)
    cpf = b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_CP))
    fb.op('JSGte', a=cpf, b=b.const('f64', MP_REBUILD_CPF), offset=reject)
    fb.label(pending_check)
    # Cached income doesn't pay pending upkeep yet. Reassess after the first Office activates.
    villages = b.call('ent.Faction.getVillages', fac)
    fb.op('JNull', reg=villages, offset=done)
    i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    loop = _uid('oop')
    b.loop_head(loop)
    fb.op('JSGte', a=i, b=b.field(villages, 'length'), offset=done)
    village = b.cast(b.call('hl.types.ArrayObj.getDyn', villages, i), 'ent.Structure')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=village, offset=loop)
    upgrades = b.field(village, 'upgrades')
    fb.op('JNull', reg=upgrades, offset=loop)
    pending = _call_nulls(fb, cx, 'logic.Upgrades.getAllInProgress', [upgrades])
    fb.op('JTrue', cond=b.call('hl.types.ArrayObj.contains', pending, fb.dyn(ks)), offset=reject)
    fb.op('JAlways', offset=loop)
    fb.label(done)


def score_office(fb, b, cx, fac, up, zone, ks, res, weight, why, *, skip, nan, log):
    """Favor Spice and special regions; drop to NaN on full villages to avoid bstall r=157."""
    from rules.building_policy import READY_RESULTS, emit_check_add_idx

    open_slot, repeat, ordinary, prime, site, full_drop = (_uid('oos') for _ in range(6))
    ri, rnames = emit_check_add_idx(fb, b, cx, up, ks)
    for nm in READY_RESULTS:
        fb.op('JEq', a=ri, b=b.const('i32', rnames.index(nm)), offset=open_slot)
    fb.op('JEq', a=ri, b=b.const('i32', rnames.index('VillageUpgradesLimitReached')), offset=full_drop)
    fb.op('JAlways', offset=skip)

    fb.label(full_drop)
    fb.op('Mov', dst=why, src=fb.string('full'))
    fb.op('JAlways', offset=nan)

    fb.label(open_slot)
    fb.op('JNull', reg=zone, offset=skip)
    fb.op('JTrue', cond=b.call('ent.Zone.hasSpice', zone), offset=prime)
    oaw = fb.get(zone, 'inf', 'props', 'aiWeight')
    fb.op('JNull', reg=oaw, offset=ordinary)
    oawf = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=oawf, src=oaw)
    fb.op('JSGte', a=oawf, b=b.const('f64', 20), offset=prime)
    fb.label(ordinary)
    income = b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_SOLARI))
    fb.op('JSLte', a=income, b=b.const('f64', 0), offset=skip)
    fb.op('JAlways', offset=site)
    fb.label(prime)
    fb.op('Add', dst=res, a=res, b=b.const('f64', weight))
    fb.label(site)
    count = _call_nulls(fb, cx, 'ent.Faction.getUpgradeFactionCount', [fac, ks])
    fb.op('JNotEq', a=count, b=b.const('i32', 0), offset=repeat)
    fb.op('Add', dst=res, a=res, b=b.const('f64', OO_FIRST_W))
    fb.op('JAlways', offset=log)
    fb.label(repeat)
    fb.op('Add', dst=res, a=res, b=b.const('f64', weight))
    fb.op('JAlways', offset=log)
