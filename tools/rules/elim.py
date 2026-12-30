"""A faction's elimination in a testbed match: the `elim` row, and no result screen, so the match plays on.

Engine facts (docs/REVERSING.md "Faction elimination"): the last main base's death goes `Faction.loseMainBase` ->
`State.losePlayer` (wrapper; host: `losePlayer__impl`) -> `Player.loseGame` -> `Player.loseGameFeedback` ->
`loseGameFeedback__impl` -> `GameUI.displayLoseOutro`, which opens a `ResultScreen`. The screen's `get_partialPause`
is true from its first update on, and `Game.update` runs `gameTick` only while `get_paused()` and `get_partialPaused()`
are both false, so an open result screen stops game time (2026-12-17 21:18 killplan: Atreides' base fell, game time
froze at g 2318.68 with the window still answering). Nothing in the testbed ever clicks it away.

Hooks, only at those call sites (every other caller is unchanged; the whole file is part of the testbed-only `ai-log`
patch, a real game never has it):
- `aimod_lose(state, player, reason, fromWin)` replaces the `losePlayer__impl` call of `State.losePlayer`: logs `elim`
  once per player (f = the faction's kind, v = the LossReason constructor: Destroyed, Assassinated, Forfeited,
  DestroyedNeutral, or Dominated / Governed / Economy / Objective for the losers of a win), then calls vanilla.
- `aimod_outro(ui, player)` replaces the `displayLoseOutro` call of `loseGameFeedback__impl`: logs `outro` (f = the
  faction whose result screen was skipped) and opens nothing. The loss itself is untouched (structures, units, zones,
  alerts, events); only the screen is skipped, for the local seat as for any AI seat.
- `aimod_council_ended(ls)` replaces the `LandsraadState.isEnded` call of `LandsraadManager.serverFrameUpdate`: when
  `outro-skip` lets a solo non-timed match continue after `Game.me` is eliminated, `canEnter()` still tests
  `hasAction(Game.me)` and enters a council-time action phase even when no living faction in `state.players` has an
  action (`getPlayersWithAction().length == 0`), where vanilla `isEnded()` returns `false` forever. Returns `true` in
  that exact dead-`Game.me`, empty-living-action, non-timed council phase so `serverFrameUpdate` advances via
  `nextState()`.
Fails safe: on any error the row is skipped and vanilla runs (`aimod_lose`) / nothing opens (`aimod_outro`) / vanilla
`isEnded()` result stands (`aimod_council_ended`).
Readers: tools/match.ps1 (logs the elimination, goes on), tools/aireport.py (`elim` marks when a faction ended)."""
from rules.common import *  # noqa: F401,F403  bytecode helpers
from rules.winend import _sites

ELIM_MAP = 'elimlog'  # Player -> record: the player's elim row has been logged


def build_lose_row(cx, helpers, new_ids):
    """aimod_lose(state, player, reason, fromWin): the `elim` row, then vanilla `State.losePlayer__impl`."""
    lp = cx.fn('logic.state.State.losePlayer__impl')
    ft = cx.code.types[lp.type.value].definition
    fb = FB(cx, [a.value for a in ft.args], cx.t('void'), fun_type=lp.type.value)
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    for r in (0, 1, 2):
        fb.op('JNull', reg=r, offset='orig')
    em = _global_map(fb, b, cx, ELIM_MAP)
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', em, fb.dyn(1)), offset='orig')  # once per player
    rec = fb.reg(cx.t('dynobj'))
    fb.op('New', dst=rec)
    b.call('haxe.ds.ObjectMap.set', em, fb.dyn(1), fb.dyn(rec))
    name = b.call('$Type.enumConstructor', fb.dyn(2))
    _log_ev(fb, b, cx, helpers, 'elim', [('f', fb.get(1, 'kind')), ('v', name)])
    fb.label('orig')
    fb.end_try(guard)
    fb.op('Call4', dst=void, fun=lp.findex.value, arg0=0, arg1=1, arg2=2, arg3=3)
    fb.label('ret')
    fb.op('Ret', ret=void)
    fid = fb.build()
    new_ids.add(fid)
    return fid


def build_outro_skip(cx, helpers, new_ids):
    """aimod_outro(ui, player): the `outro` row; the result screen of `GameUI.displayLoseOutro` is not opened."""
    dlo = cx.fn('ui.GameUI.displayLoseOutro')
    ft = cx.code.types[dlo.type.value].definition
    fb = FB(cx, [a.value for a in ft.args], cx.t('void'), fun_type=dlo.type.value)
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    fb.op('JNull', reg=1, offset='orig')
    _log_ev(fb, b, cx, helpers, 'outro', [('f', fb.get(1, 'kind'))])
    fb.label('orig')
    fb.end_try(guard)
    fb.label('ret')
    fb.op('Ret', ret=void)
    fid = fb.build()
    new_ids.add(fid)
    return fid


def build_council_unfreeze(cx, new_ids):
    """aimod_council_ended(ls) -> bool: vanilla `LandsraadState.isEnded`, plus dead-`Game.me` council deadlock escape."""
    ie = cx.fn('logic.state.LandsraadState.isEnded')
    ft = cx.code.types[ie.type.value].definition
    fb = FB(cx, [a.value for a in ft.args], ft.ret.value, fun_type=ie.type.value)
    b = B(fb)
    res = fb.reg(cx.t('bool'))
    fb.op('Call1', dst=res, fun=ie.findex.value, arg0=0)
    fb.op('JTrue', cond=res, offset='ret')
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='orig')
    fb.op('JFalse', cond=b.call('logic.state.LandsraadState.usesCouncilTime', 0), offset='orig')
    mgr = b.field(0, 'manager')
    fb.op('JNull', reg=mgr, offset='orig')
    fb.op('JTrue', cond=b.call('logic.state.LandsraadManager.get_isCouncilTimedMode', mgr), offset='orig')
    gm = fb.reg(cx.t('$Game'))
    fb.op('GetGlobal', dst=gm, **{'global': cx.global_of('$Game')})
    gi = b.field(gm, 'inst')
    fb.op('JNull', reg=gi, offset='orig')
    me = b.field(gi, 'me')
    fb.op('JNull', reg=me, offset='check_empty')
    fb.op('JFalse', cond=b.call('ent.Faction.isDead', me), offset='orig')
    fb.label('check_empty')
    pwa = b.call('logic.state.LandsraadState.getPlayersWithAction', 0)
    fb.op('JNull', reg=pwa, offset='orig')
    fb.op('JSGt', a=b.field(pwa, 'length'), b=b.const('i32', 0), offset='orig')
    fb.op('Bool', dst=res, value=True)
    fb.label('orig')
    fb.end_try(guard)
    fb.label('ret')
    fb.op('Ret', ret=res)
    fid = fb.build()
    new_ids.add(fid)
    return fid


def build_elim(cx, helpers, new_ids):
    """Redirect the three call sites (see module doc)."""
    lose = _sites(cx, 'logic.state.State.losePlayer', 'logic.state.State.losePlayer__impl', 1)
    outro = _sites(cx, 'ent.Player.loseGameFeedback__impl', 'ui.GameUI.displayLoseOutro', 1)
    council = _sites(cx, 'logic.state.LandsraadManager.serverFrameUpdate', 'logic.state.LandsraadState.isEnded', 1)
    wl, wo = build_lose_row(cx, helpers, new_ids), build_outro_skip(cx, helpers, new_ids)
    wc = build_council_unfreeze(cx, new_ids)
    for ops, w in ((lose, wl), (outro, wo), (council, wc)):
        for op in ops:
            op.df['fun'].value = w
    return {'elim': len(lose), 'outro-skip': len(outro), 'council-unfreeze': len(council)}
