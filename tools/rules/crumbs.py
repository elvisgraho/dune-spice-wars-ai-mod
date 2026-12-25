"""Rule failure logging: the step crumbs behind `rfail` rows and the `trap` log of a rule's caught exception.
Split out of common.py (rule size limit)."""
from inject import FB  # noqa: F401
from aware import B  # noqa: F401
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
import sys
from pathlib import Path


CRUMBS = []        # step id -> 'module.py:line' (_crumb_begin), reset per build, returned in the build report
CRUMB_LOG_T = 30   # s: `rfail` at most this often per rule and faction

_CRUMB_MOD_CACHE = {}


def _crumb_src():
    f = sys._getframe(2)
    while f is not None:
        fn = f.f_code.co_filename
        stem = _CRUMB_MOD_CACHE.get(fn)
        if stem is None:
            p = Path(fn)
            stem = p.parent.name if p.stem == '__init__' else p.stem
            _CRUMB_MOD_CACHE[fn] = stem
        if stem not in ('inject', 'aware', 'common'):
            return f'{stem}.py:{f.f_lineno}'
        f = f.f_back
    return 'unknown'


def _crumb_begin(fb, b, cx, helpers, rule):
    """Step probe for a tick rule (reg 0 = AIMilitary), no exception handler involved (logging trap handlers
    crashed the game): map `crumb_<rule>` faction module -> step. A run sets 0, then before every Call op the step
    id of that call (CRUMBS: its source line), and _crumb_end sets -1. A run that finds a step >= 0 knows the last run
    died there (an exception its trap swallowed) and logs `rfail` {r, f, at = step id; mod log maps it to the line}."""
    name = 'crumb_' + rule
    m = _global_map(fb, b, cx, name)
    prev = b.call('haxe.ds.ObjectMap.get', m, fb.dyn(0))
    go = _uid('cbg')
    fb.op('JNull', reg=prev, offset=go)
    pi = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=pi, src=prev)
    fb.op('JSLt', a=pi, b=b.const('i32', 0), offset=go)
    _throttle(fb, b, cx, 'rfail_' + rule, 0, CRUMB_LOG_T, go)
    _log_ev(fb, b, cx, helpers, 'rfail', [('r', rule), ('f', fb.get(0, 'controller', 'owner', 'kind')),
                                          ('at', fb.dyn(pi))])
    fb.label(go)
    b.call('haxe.ds.ObjectMap.set', m, fb.dyn(0), fb.dyn(b.const('i32', 0)))
    gidx = GLOBALS[name][1]
    om_t = cx.t('haxe.ds.ObjectMap')

    def hook(fb_):
        cid = len(CRUMBS)
        CRUMBS.append(_crumb_src())
        bb = B(fb_)
        r = fb_.reg(om_t)
        fb_.op('GetGlobal', dst=r, **{'global': gidx})
        bb.call('haxe.ds.ObjectMap.set', r, fb_.dyn(0), fb_.dyn(bb.const('i32', cid)))
    fb.crumb = hook


def _crumb_end(fb, b, cx, rule):
    """Normal end of the probed run (after the rule's 'end' label, inside its trap): step -1."""
    fb.crumb = None
    r = fb.reg(cx.t('haxe.ds.ObjectMap'))
    fb.op('GetGlobal', dst=r, **{'global': GLOBALS['crumb_' + rule][1]})
    b.call('haxe.ds.ObjectMap.set', r, fb.dyn(0), fb.dyn(b.const('i32', -1)))


TRAP_LOG = True   # rule trap handlers log `trap` (aimod_traplog; the first version crashed the game: see make_trap_hook)
TRAP_LOG_T = 30    # s: a rule's caught exception is logged (`trap` src, err) at most this often per rule


def build_traplog(cx, helpers):
    """aimod_traplog(src bytes, src length, exc): logs `trap` {src: the rule's building function, err: the exception}
    at most every TRAP_LOG_T game s per src and match (map `trapm`: the State -> StringMap src -> time), inside its own
    trap so the log can't throw into vanilla. Built before FB.trap_hook is set: its own trap has no logging handler."""
    fb = FB(cx, [cx.t('bytes'), cx.t('i32'), cx.t('dyn')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    st = _state(fb, b, cx)
    t = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=t, src=b.field(st, 'time'))
    per_match = _global_map(fb, b, cx, 'trapm')
    sm = fb.reg(cx.t('haxe.ds.StringMap'))
    fb.op('Mov', dst=sm, src=b.cast(b.call('haxe.ds.ObjectMap.get', per_match, fb.dyn(st)), 'haxe.ds.StringMap'))
    fb.op('JNotNull', reg=sm, offset='have')
    fb.op('New', dst=sm)
    fb.op('Call1', dst=void, fun=cx.fn('haxe.ds.$StringMap.__constructor__').findex.value, arg0=sm)
    b.call('haxe.ds.ObjectMap.set', per_match, fb.dyn(st), fb.dyn(sm))
    fb.label('have')
    src = fb.reg(cx.t('String'))
    fb.op('Call2', dst=src, fun=cx.fn('$String.__alloc__').findex.value, arg0=0, arg1=1)
    last = b.call('haxe.ds.StringMap.get', sm, src)
    fb.op('JNull', reg=last, offset='log')
    q = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=q, src=last)
    fb.op('Sub', dst=q, a=t, b=q)
    fb.op('JSLt', a=q, b=b.const('f64', TRAP_LOG_T), offset='end')
    fb.label('log')
    b.call('haxe.ds.StringMap.set', sm, src, fb.dyn(t))
    err = fb.reg(cx.t('String'))
    fb.op('Call1', dst=err, fun=cx.fn('$Std.string').findex.value, arg0=2)
    _log_ev(fb, b, cx, helpers, 'trap', [('src', src), ('err', err)])
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()


def make_trap_hook(traplog):
    """FB.trap_hook for the rule builds (behave.install): a trap's handler calls aimod_traplog(src, exc). Rule traps
    were silent: Atreides' strat and every rally stopped logging mid-match with no trace. The handler adds no register
    (three per function, shared by its handlers): the first version inlined the throttle and the log, ~15 registers per
    handler, and grew the function with 1324 traps from an 82 KB to a 528 KB frame; the game quit at the first AI frame
    from 209 KB on (148 KB ran; bisect 2026-12-16, a stack overflow by all appearances)."""
    def hook(fb, exc, src):
        cx = fb.cx
        regs = fb.__dict__.get('_traplog_regs')
        if regs is None:
            regs = fb._traplog_regs = (fb.reg(cx.t('bytes')), fb.reg(cx.t('i32')), fb.reg(cx.t('void')))
        sb, sn, v = regs
        fb.op('String', dst=sb, ptr=cx.s(src))
        fb.op('Int', dst=sn, ptr=fb.code.add_i32(len(src.encode('utf-16-le')) // 2).value)
        fb.op('Call3', dst=v, fun=traplog, arg0=sb, arg1=sn, arg2=exc)
    return hook
