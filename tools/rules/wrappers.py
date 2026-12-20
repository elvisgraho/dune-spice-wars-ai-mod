"""Shared engine-wrapper shell and register-initialization helpers."""
from aware import B
from inject import FB


def _shell(cx, name):
    """(original id, its arg types, its return type, FB, B) of a wrapper with the original's exact signature."""
    orig = cx.fn(name)
    ft = cx.code.types[orig.type.value].definition
    args = [a.value for a in ft.args]
    fb = FB(cx, args, ft.ret.value, fun_type=orig.type.value)
    return orig.findex.value, args, ft.ret.value, fb, B(fb)


def _call_orig(fb, res, tid, n):
    """res = original(arg0 .. arg n-1), outside any trap: its result and its throws are the caller's."""
    if n <= 4:
        fb.op(f'Call{n}', dst=res, fun=tid, **{f'arg{i}': i for i in range(n)})
    else:
        fb.op('CallN', dst=res, fun=tid, args=list(range(n)))


def _nul(fb, t):
    r = fb.reg(t)
    fb.op('Null', dst=r)
    return r


def _false(fb, cx):
    r = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=r, value=False)
    return r


def _zero(fb, b, cx, t='f64'):
    r = fb.reg(cx.t(t))
    fb.op('Mov', dst=r, src=b.const(t, 0))
    return r
