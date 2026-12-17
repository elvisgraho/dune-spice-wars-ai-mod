"""Match end (`win` row): the testbed blocks Hegemony, Political and Economy (`blockedVictories`), so a match goes on after
the game would have been won. This marks the first moment any victory would have fired, from the engine's own tests, so
`tools/match.ps1` can stop there.

Where vanilla tests each victory (all three read `Game.isVictoryAvailable(EndReason)` first, then the condition, then
`State.winPlayer(winner, reason)`):
- Hegemony and Political (Governor held its days): `State.checkVictoryConditions` (from `State.regularUpdate`), one
  availability call and one winPlayer call each.
- Economy (CHOAM share over `Game_Victory_Economy_ChoamShare`): `ChoamMarket.checkVictory`, after every `sendShares`. Its
  FIRST availability call (the share alerts' `needsVictoryAvailable`) is not a victory test and stays untouched.
- Supremacy / ConcededSupremacy (last team standing; never blocked): `State.checkWin`, winPlayer calls only.

Hooks, only at those call sites (every other caller of either function, the AI's route reads included, is unchanged):
- `aimod_wavail(game, reason)` replaces the availability call of a victory test: true until the first `win` row of the
  match, so the engine's own condition runs for a blocked victory too; then the real answer.
- `aimod_win(state, winner, reason)` replaces the winPlayer call. It logs `win` once per match (v = the EndReason constructor,
  f = the winner's faction kind, blk 1 = the victory is blocked, so the game goes on; 0 = the game really ends), then calls
  vanilla winPlayer unless the victory is blocked. Without availability gate (checkWin: Supremacy is not tested for
  availability by vanilla) it always calls winPlayer.
Same answers as vanilla for every game, blocked or not; the only differences are the row and a few more engine reads per
update until the row is out. Fails safe: on any error the plain hook calls vanilla winPlayer, the gated one skips it (a blocked victory must not end the match).
Reader: tools/winrow.py (match.ps1 ends the match at the row)."""
from rules.common import *  # noqa: F401,F403  bytecode helpers

WIN_MAP = 'winend'  # State -> record: the match's win row has been logged


def _sites(cx, caller, target, want):
    """The direct call ops of `target` inside function `caller`, in program order; the build fails unless there are `want`."""
    tid = cx.fn(target).findex.value
    ops = [op for op in cx.fn(caller).ops if op.op.startswith('Call') and op.df.get('fun') is not None
           and op.df['fun'].value == tid]
    if len(ops) != want:
        raise ValueError(f'winend: expected {want} calls of {target} in {caller}, found {len(ops)}')
    return ops


def build_win_avail(cx, helpers, new_ids):
    """aimod_wavail(game, reason) -> bool: Game.isVictoryAvailable until the match's win row is out, true before (see module doc)."""
    iva = cx.fn('Game.isVictoryAvailable')
    ft = cx.code.types[iva.type.value].definition
    fb = FB(cx, [a.value for a in ft.args], ft.ret.value, fun_type=iva.type.value)
    b = B(fb)
    res = fb.reg(cx.t('bool'))
    lie = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=lie, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='orig')
    st = b.field(0, 'state')
    fb.op('JNull', reg=st, offset='orig')
    done = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, WIN_MAP), fb.dyn(st))
    fb.op('JNotNull', reg=done, offset='orig')  # the row is out: the real answer
    fb.op('Bool', dst=lie, value=True)
    fb.label('orig')
    fb.end_try(guard)
    fb.op('JFalse', cond=lie, offset='van')
    fb.op('Bool', dst=res, value=True)
    fb.op('JAlways', offset='ret')
    fb.label('van')
    fb.op('Call2', dst=res, fun=iva.findex.value, arg0=0, arg1=1)
    fb.label('ret')
    fb.op('Ret', ret=res)
    fid = fb.build()
    new_ids.add(fid)
    return fid


def _win_row(cx, helpers, new_ids, gated):
    """(function id, FB) of aimod_win; `gated`: a blocked victory is not passed on to winPlayer."""
    wp = cx.fn('logic.state.State.winPlayer')
    ft = cx.code.types[wp.type.value].definition
    fb = FB(cx, [a.value for a in ft.args], cx.t('void'), fun_type=wp.type.value)
    b = B(fb)
    void = fb.reg(cx.t('void'))
    go = fb.reg(cx.t('bool'))  # vanilla winPlayer runs; gated: only once the victory is known to be available
    fb.op('Bool', dst=go, value=not gated)
    blk = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=blk, src=b.const('i32', 0))
    guard = fb.try_()
    for r in (0, 1, 2):
        fb.op('JNull', reg=r, offset='orig')
    if gated:
        gm = fb.reg(cx.t('$Game'))
        fb.op('GetGlobal', dst=gm, **{'global': cx.global_of('$Game')})
        gi = b.field(gm, 'inst')
        fb.op('JNull', reg=gi, offset='orig')
        avail = b.call('Game.isVictoryAvailable', gi, 2)
        fb.op('JFalse', cond=avail, offset='blocked')
        fb.op('Bool', dst=go, value=True)
        fb.op('JAlways', offset='row')
        fb.label('blocked')
        fb.op('Mov', dst=blk, src=b.const('i32', 1))
    fb.label('row')
    wm = _global_map(fb, b, cx, WIN_MAP)
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', wm, fb.dyn(0)), offset='orig')
    rec = fb.reg(cx.t('dynobj'))
    fb.op('New', dst=rec)
    b.call('haxe.ds.ObjectMap.set', wm, fb.dyn(0), fb.dyn(rec))
    name = b.call('$Type.enumConstructor', fb.dyn(2))
    _log_ev(fb, b, cx, helpers, 'win', [('v', name), ('f', fb.get(1, 'kind')), ('blk', blk)])
    fb.label('orig')
    fb.end_try(guard)
    fb.op('JFalse', cond=go, offset='ret')
    fb.op('Call3', dst=void, fun=wp.findex.value, arg0=0, arg1=1, arg2=2)
    fb.label('ret')
    fb.op('Ret', ret=void)
    fid = fb.build()
    new_ids.add(fid)
    return fid, fb


def build_win_gated(cx, helpers, new_ids):
    fid, fb = _win_row(cx, helpers, new_ids, True)
    return fid


def build_win_plain(cx, helpers, new_ids):
    fid, fb = _win_row(cx, helpers, new_ids, False)
    return fid


def build_win_end(cx, helpers, new_ids):
    """Redirect the victory tests' availability and winPlayer calls (see module doc)."""
    cvc, cv, cw = 'logic.state.State.checkVictoryConditions', 'logic.state.ChoamMarket.checkVictory', 'logic.state.State.checkWin'
    iva, wp = 'Game.isVictoryAvailable', 'logic.state.State.winPlayer'
    avail = _sites(cx, cvc, iva, 2) + _sites(cx, cv, iva, 2)[1:]  # checkVictory's first call is the share alert's
    wins_g = _sites(cx, cvc, wp, 2) + _sites(cx, cv, wp, 1)
    wins_p = _sites(cx, cw, wp, 2)
    wa, wg, wpl = build_win_avail(cx, helpers, new_ids), build_win_gated(cx, helpers, new_ids), \
        build_win_plain(cx, helpers, new_ids)
    for ops, w in ((avail, wa), (wins_g, wg), (wins_p, wpl)):
        for op in ops:
            op.df['fun'].value = w
    return {'win-end': len(avail) + len(wins_g) + len(wins_p)}
