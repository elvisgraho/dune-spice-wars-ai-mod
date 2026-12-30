"""Ecaz Annex valuation helpers (Sanya Ecaz Sanctuary-enclosure bonus)."""
from rules.common import _uid
from rules.factions.common import jump_unless_councillor

SANYA_SANCTUARY_ADD = 25.0  # SanyaPassive: +15 Solari/d & -40% Masterpiece cost per Ecaz_Sanctuary on the map


def emit_sanya_sanctuary_bonus(fb, b, cx, fac, s2, z, sc):
    """Sanya Ecaz: add `+SANYA_SANCTUARY_ADD` for each neutral neighbor village that annexing `z` encloses into a Sanctuary."""
    done, lp1, lp2, enc = _uid('snd'), _uid('sn1'), _uid('sn2'), _uid('sne')
    jump_unless_councillor(fb, b, cx, fac, 'sanya', done)
    fb.op('JTrue', cond=b.call('ent.Structure.isSanctuary', s2), offset=done)
    zn = b.field(z, 'neighbors')
    fb.op('JNull', reg=zn, offset=done)
    i, j = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head(lp1)
    fb.op('JSGte', a=i, b=b.field(zn, 'length'), offset=done)
    nz = b.cast(b.call('hl.types.ArrayObj.getDyn', zn, i), 'ent.Zone')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=nz, offset=lp1)
    fb.op('JNotNull', reg=b.field(nz, 'owner'), offset=lp1)
    nv = b.call('ent.Zone.getVillage', nz)
    fb.op('JNull', reg=nv, offset=lp1)
    fb.op('JTrue', cond=b.call('ent.Structure.isSanctuary', nv), offset=lp1)
    nn = b.field(nz, 'neighbors')
    fb.op('JNull', reg=nn, offset=lp1)
    fb.op('Mov', dst=j, src=b.const('i32', 0))
    b.loop_head(lp2)
    fb.op('JSGte', a=j, b=b.field(nn, 'length'), offset=enc)
    mz = b.cast(b.call('hl.types.ArrayObj.getDyn', nn, j), 'ent.Zone')
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=mz, offset=lp2)
    fb.op('JEq', a=mz, b=z, offset=lp2)
    mo = b.field(mz, 'owner')
    fb.op('JEq', a=mo, b=fac, offset=lp2)
    fb.op('JNotNull', reg=mo, offset=lp1)
    fb.op('JNotNull', reg=b.call('ent.Zone.getVillage', mz), offset=lp1)
    fb.op('JAlways', offset=lp2)
    fb.label(enc)
    fb.op('Add', dst=sc, a=sc, b=b.const('f64', SANYA_SANCTUARY_ADD))
    fb.op('JAlways', offset=lp1)
    fb.label(done)


def hook_pre_cost(ctx):
    """Annex valuation hook (`pre_cost` stage): Sanya Sanctuary-enclosure bonus."""
    emit_sanya_sanctuary_bonus(ctx.fb, ctx.b, ctx.cx, ctx.fac, ctx.s2, ctx.z, ctx.sc)
