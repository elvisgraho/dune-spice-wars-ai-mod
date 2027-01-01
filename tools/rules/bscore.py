"""Flat sequential dispatcher for `$HScoring.getBuildingStructureScore` (eliminates the 9-frame nested wrapper stack).

Previously, 9 wrappers (`uhq-ext` -> `spice-first` -> `econ-score` -> `auth-build` -> `wonder-steer` -> `main-rank`
-> `airfield-steer` -> `turret-steer` -> `reserve-hold`) nested recursively on the HL stack (~160 KB live at once,
right against `CHAIN_BUDGET = 160 KB` / silent crash at 197 KB).

Now each rule builds a leaf stage `(pair, Faction, context, noStocks, score: f64) -> f64` via `stage_fb(cx)`, and
`build_bscore` emits one flat dispatcher that calls vanilla `getBuildingStructureScore` once (outside any trap) and
then invokes every stage sequentially as a sibling, keeping peak HL stack at `dispatch + max(stage)` (~30-40 KB).
Execution order, NaN short-circuiting (preserving `wonder-steer` -> `main-rank`'s `sgfull` handoff on NaN), per-stage
fail-safe traps, `vgate` gating, and report keys stay 100% identical."""
from aware import B
from inject import FB
from rules.econ_util import _call_nulls, _nan_f
from rules.vgate import gate_site


def stage_fb(cx):
    """Build a leaf building-score stage `(pair, Faction, context, noStocks, score: f64) -> f64`.
    Returns `(fb, b, res)` with `res` initialized to incoming arg 4 (`score`), keeping arg indices 0..3 unchanged."""
    orig = cx.fn('logic.ai.$HScoring.getBuildingStructureScore')
    ft = cx.code.types[orig.type.value].definition
    args = [a.value for a in ft.args]
    if args[1] != cx.t('ent.Faction') or ft.ret.value != cx.t('f64'):
        raise ValueError('bscore: getBuildingStructureScore(pair, Faction, context, noStocks) -> f64 expected')
    fb = FB(cx, args + [cx.t('f64')], ft.ret.value)
    b = B(fb)
    res = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=res, src=4)
    return fb, b, res


def _skip_busy_village(fb, b, cx, score):
    """Mirror checkAnyAddUpgrade's pending gate after all steers have recorded their holds.

    checkBuildings gets no second draw on ConstructionInProgress. Only villages have
    a district-independent gate. The main base needs findBestDistrict after the draw.
    """
    guard = fb.try_()
    s = b.cast(fb.get(0, 's'), 'ent.Structure')
    fb.op('JNull', reg=s, offset='ready')
    up = b.field(s, 'upgrades')
    fb.op('JNull', reg=up, offset='ready')
    pending = b.field(up, 'pending')
    fb.op('JNull', reg=pending, offset='ready')
    arr = b.cast(b.field(pending, 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=arr, offset='ready')
    fb.op('JSLte', a=b.field(arr, 'length'), b=b.const('i32', 0), offset='ready')
    fb.op('JFalse', cond=b.call('ent.Structure.isVillage', s), offset='ready')
    multiple = _call_nulls(fb, cx, 'logic.Upgrades.allowMultipleUpgradeSlots', [up])
    fb.op('JTrue', cond=multiple, offset='ready')
    fb.op('Mov', dst=score, src=_nan_f(fb, b, cx))
    fb.label('ready')
    fb.end_try(guard)


def build_bscore(cx, helpers, new_ids, stages):
    """Emit the flat `$HScoring.getBuildingStructureScore` dispatcher calling `stages` in order and patch the single
    scoring-closure call site (gated by `vgate`). `stages`: list of `(report_key, stage_fid, pass_nan_to_next)`."""
    orig = cx.fn('logic.ai.$HScoring.getBuildingStructureScore')
    oid = orig.findex.value
    ft = cx.code.types[orig.type.value].definition
    args = [a.value for a in ft.args]
    if args[1] != cx.t('ent.Faction') or ft.ret.value != cx.t('f64'):
        raise ValueError('bscore: getBuildingStructureScore(pair, Faction, context, noStocks) -> f64 expected')
    fb = FB(cx, args, ft.ret.value, fun_type=orig.type.value)
    b = B(fb)
    res = fb.reg(cx.t('f64'))
    floor = b.const('f64', -(1 << 30))
    fb.op('Call4', dst=res, fun=oid, arg0=0, arg1=1, arg2=2, arg3=3)  # vanilla score, outside any trap
    if stages:
        fb.op('JSGte', a=res, b=floor, offset='s0')
        fb.op('JAlways', offset='ret')
        for idx, (_key, fid, pass_nan) in enumerate(stages):
            fb.label(f's{idx}')
            fb.op('CallN', dst=res, fun=fid, args=[0, 1, 2, 3, res])
            if idx + 1 < len(stages) and not pass_nan:
                fb.op('JSGte', a=res, b=floor, offset=f's{idx + 1}')
                fb.op('JAlways', offset='ret')
    _skip_busy_village(fb, b, cx, res)
    fb.label('ret')
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    # Only the pick's scoring closure (scoring_logic_ai_AIStructureBuilding): checkBuildings re-scores the pick and
    # existing buildings for VillageUpgradesLimitReached replace comparisons and must keep vanilla's score.
    skip = set(new_ids) | {w, cx.fn('logic.ai.BuildingManager.checkBuildings').findex.value}
    sites = [op for g in cx.code.functions if g.findex.value not in skip for op in g.ops
             if op.op.startswith('Call') and op.df.get('fun') is not None and op.df['fun'].value == oid]
    if len(sites) != 1:
        raise ValueError(f'bscore: expected 1 scoring-closure call of getBuildingStructureScore, found {len(sites)}')
    gate_site(cx, sites[0], w, new_ids, 1, ())
    return {key: 1 for key, _, _ in stages}
