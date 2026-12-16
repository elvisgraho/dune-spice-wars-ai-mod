"""Research steering (docs/AI-POLICY.md "Research steering"; user, 2026-12-16: players who decide a clear leader must
be eliminated pivot to Siege Incentives, `SupportStructures`, +50% damage vs main bases; research time scales with the
tree and the game, so it is no blanket choice).

Vanilla (`AIController.startDevelopment`, only when nothing is being researched) scores every unresearched development
with `HScoring.developments` and picks among the best few by weight; it queues the pick's `requires` chain. Siege
Incentives scores for Statecraft AIs only. `rsteer` wraps that one call (the doctrine gear-pick pattern: vanilla runs
first, the wrapper edits its score map) and, when all of these hold, adds RS_W to the Siege Incentives score so the
pick is it and vanilla's own loop queues the prerequisites:
- our base-kill plan level is 2 (assault: `victory.py` intervene or the leader inside ASSAULT_ETA; `bkv`), the leader
  is another faction, and its win ETA `bke` is known (days);
- the faction's tree reaches it: `chains()` walks the original tree's `requires` from Siege Incentives and maps each
  node to the faction's replacement (data `development.faction` / `replaces`). A faction whose Siege Incentives is
  replaced (Atreides: Proud Liberator, no main-base bonus) has no chain: why `tree`, vanilla stands. Siege Incentives
  or a prerequisite missing from the score map is already researched: why `have`;
- the research finishes in time to matter: T, the days to research the unresearched chain, must leave the kill
  VP_KILL_D / gain days before the leader wins (gain 1 + the development's own Unit_DamageVsMainBases_ARatio, 1.5): T
  <= el - VP_KILL_D / gain. Before the research completes the campaign runs at normal speed, so only the time after
  it counts. Else why `late`.
Research time (decompiled, `Developments.getDevelopmentDuration`): days = cost / speed. cost = floor(Development_BaseCost
x 1.036^S x (1.036^(steps x stepFactor) - 1) / 0.036), S = total steps researched so far, steps = Development_StepsPerTier
[tier] = 2 / 3 / 4 / 5. speed = the faction's net Knowledge production per day x (1 + completion-speed bonuses) x
(1.2 when a Research Agreement boosts it); 0 stops research. The chain is researched one at a time, so each
later item costs 1.036^steps more (`chains()` growth, two decimals): T = sum of duration_i x prod(growth_j, j < i), the
durations at today's speed; a speed of 0 reads why `nospeed`. The AI's own queue drains before the next score
pass, so a chain started once runs to its end; the test runs at each pick.
Log `rsteer` (f, why, pick, n, rt%, el%, win%): n chain items still to research, rt% T in days x100, el% the leader's ETA,
win% the latest T that still counts (el - VP_KILL_D / gain), pick 1 when the score was raised; per faction per RS_LOG
s, only while the level is 2. Fails safe: vanilla's score map is returned unchanged from a trap."""
from rules.common import *  # noqa: F401,F403  thresholds and bytecode helpers
from rules.bkstate import plan_level_below
from rules.common import _bk_target, _global_map, _log_ev, _map_val, _ratio, _throttle, _uid
from rules.doctrine import _is_fac
from rules.game_data import game_rows
from rules.victory import VP_KILL_D
from rules.vgate import gate_site

GOAL = 'SupportStructures'
BONUS = 'Unit_DamageVsMainBases_ARatio'
RS_W = 1000   # added to the score: vanilla's scores sit within a few tens of 0 (mean-centered + 20), so the pick is it
RS_LOG = 30   # s between `rsteer` rows per faction


def _const(cid):
    return next(r for r in game_rows('constant', False) if r['id'] == cid)


def chains():
    """(faction -> [(development id, growth)] root first, ending in GOAL; gain). growth = Development_ScalePerStep ^
    Development_StepsPerTier[tier]: how much later research costs more once the item is researched."""
    rows = {r['id']: r for r in game_rows('development', False)}
    goal = rows.get(GOAL)
    bonus = next((a.get('val') for a in (goal or {}).get('attributes', []) if a.get('ref') == BONUS), None)
    if bonus is None:
        return {}, 1.0
    scale = _const('Development_ScalePerStep')['value']
    steps = [v['val'] for v in _const('Development_StepsPerTier')['values']]
    repl = {}
    for r in rows.values():
        if r.get('faction') and r.get('replaces'):
            repl.setdefault(r['faction'], {})[r['replaces']] = r['id']
    out = {}
    for fac, rp in repl.items():  # the playable factions: each has its own development rows
        ids, x = [], GOAL
        while x:
            ids.append(rp.get(x, x))
            x = rows[x].get('requires')
        if ids[0] == GOAL:
            out[fac] = [(i, scale ** steps[rows[i]['tier']]) for i in reversed(ids)]
    return out, 1 + bonus


def build_research_steer(cx, helpers, new_ids):
    """rsteer wrapper on the HScoring.developments call in AIController.startDevelopment (see module doc)."""
    table, gain = chains()
    hs = cx.fn('logic.ai.$HScoring.developments')
    sd = cx.fn('logic.ai.AIController.startDevelopment')
    sites = [op for op in sd.ops if op.op.startswith('Call') and op.df.get('fun') is not None
             and op.df['fun'].value == hs.findex.value]
    if len(sites) != 1:
        raise ValueError(f'rsteer: expected 1 HScoring.developments call in startDevelopment, found {len(sites)}')
    ft = cx.code.types[hs.type.value].definition
    fb = FB(cx, [x.value for x in ft.args], ft.ret.value, fun_type=hs.type.value)
    b = B(fb)
    res = fb.reg(ft.ret.value)
    fb.op('CallN', dst=res, fun=hs.findex.value, args=[0, 1, 2, 3])  # vanilla, outside the trap
    guard = fb.try_()
    fb.op('JNull', reg=res, offset='end')
    fb.op('JNull', reg=1, offset='end')
    plan_level_below(fb, b, cx, 1, 2, 'end')
    ld = _bk_target(fb, b, cx, 1, 'end')
    el = _map_val(fb, b, cx, _global_map(fb, b, cx, 'bke'), ld, 'end')
    win, tt, ns, sc = (fb.reg(cx.t('f64')) for _ in range(4))
    pick, bad = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    why = fb.reg(cx.t('String'))
    fb.op('Sub', dst=win, a=el, b=_ratio(fb, b, VP_KILL_D / gain))
    fb.op('Mov', dst=tt, src=b.const('f64', 0))
    fb.op('Mov', dst=ns, src=b.const('f64', 0))
    fb.op('Mov', dst=pick, src=b.const('i32', 0))
    fb.op('Mov', dst=bad, src=b.const('i32', 0))
    fb.op('Mov', dst=why, src=fb.string('tree'))
    dvl = b.call('ent.Faction.get_developments', 1)
    fb.op('JNull', reg=dvl, offset='end')
    for fac, chain in table.items():
        nf = _uid('rf')
        _is_fac(fb, b, cx, 1, fac, nf)
        fb.op('Mov', dst=why, src=fb.string('have'))
        fb.op('JNull', reg=b.call('haxe.ds.StringMap.get', res, fb.string(GOAL)), offset='decide')
        fb.op('Mov', dst=why, src=fb.string('ok'))
        fb.op('Mov', dst=sc, src=b.const('f64', 1))
        for cid, growth in chain:
            skip, good = _uid('ri'), _uid('rg')
            fb.op('JNull', reg=b.call('haxe.ds.StringMap.get', res, fb.string(cid)), offset=skip)
            d = b.call('logic.faction.Developments.getDevelopmentDuration', dvl, fb.string(cid))
            fb.op('JSGt', a=d, b=b.const('f64', 0), offset=good)
            fb.op('Mov', dst=bad, src=b.const('i32', 1))
            fb.label(good)
            fb.op('Mul', dst=d, a=d, b=sc)
            fb.op('Add', dst=tt, a=tt, b=d)
            fb.op('Add', dst=ns, a=ns, b=b.const('f64', 1))
            fb.op('Mul', dst=sc, a=sc, b=_ratio(fb, b, growth))
            fb.label(skip)
        fb.op('JAlways', offset='decide')
        fb.label(nf)
    fb.label('decide')
    ok = b.call('String.__compare', why, fb.dyn(fb.string('ok')))
    fb.op('JNotEq', a=ok, b=b.const('i32', 0), offset='dlog')
    fb.op('JEq', a=bad, b=b.const('i32', 0), offset='nsp')
    fb.op('Mov', dst=why, src=fb.string('nospeed'))
    fb.op('JAlways', offset='dlog')
    fb.label('nsp')
    fb.op('JSLte', a=tt, b=win, offset='dopick')
    fb.op('Mov', dst=why, src=fb.string('late'))
    fb.op('JAlways', offset='dlog')
    fb.label('dopick')
    fb.op('Mov', dst=why, src=fb.string('pick'))
    fb.op('Mov', dst=pick, src=b.const('i32', 1))
    old = b.call('haxe.ds.StringMap.get', res, fb.string(GOAL))
    sc0 = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=sc0, src=old)
    fb.op('Add', dst=sc0, a=sc0, b=b.const('f64', RS_W))
    b.call('haxe.ds.StringMap.set', res, fb.string(GOAL), fb.dyn(sc0))
    fb.label('dlog')
    _throttle(fb, b, cx, 'rsteerl', 1, RS_LOG, 'end')
    _log_ev(fb, b, cx, helpers, 'rsteer', [('f', fb.get(1, 'kind')), ('why', fb.dyn(why)), ('pick', fb.dyn(pick)),
                                           ('n', ns), ('rt%', tt), ('el%', el), ('win%', win)])
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    wf = fb.build()
    gate_site(cx, sites[0], wf, new_ids, 1, ())  # rules/vgate.py: a VANILLA_FACTIONS faction keeps vanilla's map
    new_ids.add(wf)
    return {'rsteer': 1}
