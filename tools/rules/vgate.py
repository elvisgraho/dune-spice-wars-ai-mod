"""Vanilla factions: a faction listed in `VANILLA_FACTIONS` (rules/thresholds.py)
runs none of our decisions, so one match can hold our AI and the vanilla AI.

The data pack stays global: 16 data edits (AI constants, CommandPoint prodGoals, MSupplyDrop aiWeights, unit AI-recruit
flags) reach a listed faction too, so its results read "vanilla code on our
data pack".

- `vanilla_gate(fb, b, fac, label)`: the one helper every wrapper calls. Emits a jump to `label` (the wrapper's own
  pass-through to vanilla) when `fac` is a listed faction. The list is baked into the build; with it empty the helper
  emits nothing, so the default build is byte-identical.
- `vanilla_gate_path`: the same for a faction behind a field path (layers B and C, written inside the wrapper).
- `gated` / `gate_site`: layer D. A redirected call site calls a small trampoline instead of the wrapper: a listed faction
  (read from an argument by a field path) reaches the vanilla target, anything else (null link, error) the wrapper.
  `rules.common._redirect` takes the same arguments (new_ids, arg, path). With the list empty `gated` returns the wrapper
  itself, so nothing is added.
- `gate_tick`: layer A. The per-faction tick chain (behave.py) returns at once for a listed faction.

Never gated: crash and null fixes (fix_busy_siege, fix_shuttle_null, ops-keep, isai-guard), the diagnostics and `ai-log`
hooks (buyx, bpick, gear, opick, oterm, weaten, the `aw` scan): vanilla crashes without the fixes, and a vanilla faction's
`snap` / `order` / `end` / `aw` rows are the benchmark data."""
from rules.common import *  # noqa: F401,F403


def vanilla_gate(fb, b, fac, label):
    """Jump to `label` when the ent.Faction in register `fac` has a kind in VANILLA_FACTIONS. `fac` must not be null.
    Call it inside the wrapper's trap region, with `label` inside it too (a jump out of a trap leaves the handler
    pushed)."""
    if not VANILLA_FACTIONS:
        return
    kind = b.field(fac, 'kind')
    for name in VANILLA_FACTIONS:
        fb.op('JEq', a=b.call('String.__compare', kind, fb.dyn(fb.string(name))), b=b.const('i32', 0), offset=label)


def vanilla_gate_path(fb, b, obj, path, label, null_label=None):
    """`vanilla_gate` for a faction behind a field path of register `obj`. A null link jumps to `null_label` (default
    `label`), so the wrapper's own null handling is unchanged. Emits nothing when the list is empty."""
    if not VANILLA_FACTIONS:
        return
    null_label = null_label or label
    cur = obj
    fb.op('JNull', reg=cur, offset=null_label)
    for name in path:
        if name == '@owner':
            ent = cur if fb.regs[cur] == fb.cx.t('ent.Entity') else b.cast(cur, 'ent.Entity')
            cur = b.call('ent.Entity.get_owner', ent)
        elif name == '@ai':  # an AIModule's faction
            cur = b.call('logic.ai.AIModule.get_aiOwner', cur)
        else:
            cur = b.field(cur, name)  # reg-rebind: the chain walk: each step reads the previous cur
        fb.op('JNull', reg=cur, offset=null_label)
    if fb.regs[cur] != fb.cx.t('ent.Faction'):  # the field is typed wider than the faction (as the wrappers cast it)
        cur = b.as_a(cur, 'ent.Faction', null_label)  # not a raw cast: the orni crew redirect reaches here with an ent.Object  # reg-rebind: the chain walk: each step reads the previous cur
    vanilla_gate(fb, b, cur, label)


def gated(cx, orig, w, new_ids, arg=0, path=()):
    """Layer D: the function a redirected call site should call. `orig` is the function the site called before the
    redirect, `w` our wrapper (same signature). A listed faction (register `arg`, then field `path`; '@owner' = the
    entity's owner, '@ai' = an AIModule's; an ent.Faction)
    reaches `orig`; every other call, a null link and any error reach `w`. Returns `w` itself when the list is empty:
    no function, register or label is added, so the default build is byte-identical. Use it only for wrappers that
    carry a decision; crash and null fixes stay on the plain `w`."""
    if not VANILLA_FACTIONS:
        return w
    cache = cx.__dict__.setdefault('_vgate', {})
    key = (orig, w, arg, path)
    if key not in cache:
        of, wf = cx.code.fn(orig), cx.code.fn(w)
        ft = cx.code.types[wf.type.value].definition  # the wrapper's signature (it may take more arguments than vanilla)
        args = [a.value for a in ft.args]
        n_orig = len(cx.code.types[of.type.value].definition.args)
        fb = FB(cx, args, ft.ret.value, fun_type=wf.type.value)
        b = B(fb)
        van = fb.reg(cx.t('bool'))
        res = fb.reg(ft.ret.value)
        fb.op('Bool', dst=van, value=False)
        guard = fb.try_()
        vanilla_gate_path(fb, b, arg, path, 'vg', 'end')
        fb.op('JAlways', offset='end')
        fb.label('vg')
        fb.op('Bool', dst=van, value=True)
        fb.label('end')
        fb.end_try(guard)
        fb.op('JTrue', cond=van, offset='van')
        _call(fb, res, w, len(args))
        fb.op('Ret', ret=res)
        fb.label('van')
        clo = fb.reg(of.type.value)  # a closure call: no `Call orig` op for another rule's call-site scan to redirect back here
        fb.op('StaticClosure', dst=clo, fun=orig)
        fb.op('CallClosure', dst=res, fun=clo, args=list(range(n_orig)))
        fb.op('Ret', ret=res)
        cache[key] = fb.build()
        if new_ids is not None:
            new_ids.update({w, cache[key]})
    return cache[key]


def gate_site(cx, op, w, new_ids, arg=0, path=()):
    """Redirect the call op `op` to wrapper `w`, through `gated` (the one pattern of layer D)."""
    op.df['fun'].value = gated(cx, op.df['fun'].value, w, new_ids, arg, path)


def gate_tick(cx, tick, new_ids):
    """Layer A: wrap the tick chain (AIMilitary, dt) so a listed faction skips it. A null controller or owner, and any
    error, run the chain. Returns the function to hook (`tick` itself when the list is empty)."""
    if not VANILLA_FACTIONS:
        return tick
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    skip = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=skip, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    ctrl = b.field(0, 'controller')
    fb.op('JNull', reg=ctrl, offset='end')
    fac = b.field(ctrl, 'owner')
    fb.op('JNull', reg=fac, offset='end')
    vanilla_gate(fb, b, fac, 'vg')
    fb.op('JAlways', offset='end')
    fb.label('vg')
    fb.op('Bool', dst=skip, value=True)
    fb.label('end')
    fb.end_try(guard)
    fb.op('JTrue', cond=skip, offset='ret')
    fb.op('Call2', dst=void, fun=tick, arg0=0, arg1=1)
    fb.label('ret')
    fb.op('Ret', ret=void)
    w = fb.build()
    new_ids.update({tick, w})
    return w


def _call(fb, dst, fun, n):
    if n <= 4:
        fb.op(f'Call{n}', dst=dst, fun=fun, **{f'arg{i}': i for i in range(n)})
    else:
        fb.op('CallN', dst=dst, fun=fun, args=list(range(n)))


__all__ = ['vanilla_gate', 'vanilla_gate_path', 'gated', 'gate_site', 'gate_tick']
